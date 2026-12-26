"""One code path for batch, HTTP and cloud inspections."""

import csv
import hashlib
import io
from collections import Counter
from dataclasses import dataclass
from time import perf_counter

import cv2
import numpy as np

from . import media
from .geometry import locate, region
from .models.detector import Evidence, Inspector, grade
from .tracking import Tracker


@dataclass(frozen=True)
class Sample:
    tick: int
    pixels: np.ndarray


def verdict(values: list[Evidence], is_video: bool) -> tuple[str, float, int]:
    """Make one decision per object. A single video observation is never sufficient."""
    if not values:
        raise ValueError("No measurements")
    scores = [x.score for x in values]
    score = float(np.median(scores))
    chosen = int(np.argmin(np.abs(np.asarray(scores) - score)))
    state = "review" if is_video and len(values) < 3 else grade(score)
    return state, score, chosen


def batch_review(counts: Counter, unmeasured: int) -> str:
    """Surface suspicious batches for human review, preserving the raw predictions."""
    if unmeasured:
        return "missing_measurement"
    if sum(counts.values()) >= 8 and not counts["pass"]:
        return "no_conforming_parts"
    return "none"


def inspect(data: bytes, model: Inspector, previews: bool = True) -> dict:
    start = perf_counter()
    kind = media.validate(data)
    sequence = media.frames(data) if kind == "video" else iter([(0.0, media.image(data))])
    tracker = Tracker()
    timeline: list[dict] = []
    samples: list[Sample] = []
    for tick, (seconds, rgb) in enumerate(sequence):
        height, width = rgb.shape[:2]
        detections = locate(rgb)
        if len(detections) > 12 or len(tracker.tracks) > 120:
            raise ValueError("Zu viele Bauteile im Prüfbereich.")
        tracks = tracker.step(detections, tick)
        boxes = []
        for t in tracks:
            take = kind == "image" or abs(t.ring.x - width * 0.5) < width * 0.075
            if take and len(t.samples) < 9:
                if len(samples) >= 540:
                    raise ValueError("Zu viele Messungen.")
                t.samples.append(len(samples))
                samples.append(Sample(tick, region(rgb, t.ring)))
            boxes.append([t.uid, *t.ring.box()])
        frame: dict = {"time": seconds, "boxes": boxes}
        if previews and (tick % 2 == 0 or kind == "image"):
            factor = min(1.0, 800 / width, 480 / height)
            thumb = cv2.resize(
                rgb, (round(width * factor), round(height * factor)), interpolation=cv2.INTER_AREA
            )
            frame["preview"] = media.webp(thumb, 65)
        timeline.append(frame)
    if not timeline or not samples:
        raise ValueError("Kein vollständiger Ring im Messbereich erkannt.")
    elapsed_decode = perf_counter() - start
    predictions = []
    for i in range(0, len(samples), 12):
        batch = np.stack([m.pixels for m in samples[i : i + 12]])
        predictions.extend(model.inspect(batch))
    elapsed_score = perf_counter() - start - elapsed_decode
    events = []
    for item in tracker.tracks:
        if not item.samples:
            continue
        observations = [predictions[i] for i in item.samples]
        result, score, ix = verdict(observations, kind == "video")
        picked = samples[item.samples[ix]]
        detail = observations[ix]
        record = {
            "id": item.uid,
            "state": result,
            "start": item.start,
            "end": item.last,
            "tick": picked.tick,
            "seconds": timeline[picked.tick]["time"],
            "score": round(score, 5),
            "patchcore": round(float(np.median([p.patchcore for p in observations])), 5),
            "autoencoder": round(float(np.median([p.autoencoder for p in observations])), 5),
            "observations": [
                {"tick": samples[j].tick, "score": round(predictions[j].score, 5)} for j in item.samples
            ],
        }
        if previews:
            record.update(
                crop=media.webp(picked.pixels, 92),
                map=media.webp(media.overlay(picked.pixels, detail.heatmap), 90),
            )
        events.append(record)
    counts = Counter(event["state"] for event in events)
    return dict(
        schema=1,
        batch_review=batch_review(counts, len(tracker.tracks) - len(events)),
        kind=kind,
        source=hashlib.sha256(data).hexdigest(),
        model=model.version,
        width=width,
        height=height,
        frames=len(timeline),
        measurements=len(samples),
        unmeasured_tracks=len(tracker.tracks) - len(events),
        duration=timeline[-1]["time"] - timeline[0]["time"],
        events=events,
        counts={key: counts[key] for key in ("pass", "review", "reject")},
        decode_ms=round(elapsed_decode * 1000),
        inference_ms=round(elapsed_score * 1000),
        timeline=timeline if previews else [],
    )


def export_csv(report: dict) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    columns = ["id", "state", "tick", "seconds", "score", "patchcore", "autoencoder"]
    writer.writerow([*columns, "samples", "model", "source", "batch_review"])
    for row in report["events"]:
        writer.writerow(
            [
                *[row[k] for k in columns],
                len(row["observations"]),
                report["model"],
                report["source"],
                report["batch_review"],
            ]
        )
    return out.getvalue()
