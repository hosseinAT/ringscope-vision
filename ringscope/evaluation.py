"""Fixed splits and reproducible comparisons, including a changed imaging condition."""

import json
from pathlib import Path

import cv2
import numpy as np
from scipy.stats import rankdata

from .geometry import locate, region
from .models.detector import Inspector
from .pipeline import inspect
from .synthetic import BATCH, DEFECTS, FPS, GAP, STEP, WIDTH, sequence, still


def metrics(outputs: list[float], truth: list[bool], cut: float = 1.1) -> dict:
    values = np.asarray(outputs)
    expected = np.asarray(truth, dtype=bool)
    if values.shape != expected.shape or not len(outputs) or not np.isfinite(values).all():
        raise ValueError("Invalid comparison")
    positives = int(expected.sum())
    negatives = len(expected) - positives
    if not positives or not negatives:
        raise ValueError("Both classes required")
    auc = (rankdata(values)[expected].sum() - positives * (positives + 1) / 2) / (positives * negatives)
    predicted = values >= cut
    tp = int(np.sum(expected & predicted))
    fp = int(np.sum(~expected & predicted))
    fn = positives - tp
    return dict(
        auc=round(float(auc), 4),
        tp=tp,
        fp=fp,
        fn=fn,
        tn=negatives - fp,
        precision=round(tp / max(1, tp + fp), 4),
        recall=round(tp / positives, 4),
        f1=round(2 * tp / max(1, 2 * tp + fp + fn), 4),
    )


def images(model: Inspector, stress: bool = False) -> dict:
    start = 62000 if stress else 51000
    crops = []
    masks = []
    records: list[dict] = []
    missed = []
    labels = ["normal"] * 48 + list(DEFECTS) * 12
    for i, typ in enumerate(labels):
        img, truth = still(start + i, typ)
        if stress:
            # Use four exposures with a shared optical blur and JPEG compression.
            exposure = (1.19, 0.82, 1.0, 1.07)[(i // 4) % 4]
            img = cv2.GaussianBlur(np.clip(img * exposure, 0, 255).astype(np.uint8), (7, 7), 1.6)
            decoded = cv2.imdecode(cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 62])[1], 1)
            if decoded is None:
                raise RuntimeError("Acquisition simulation failed")
            img = decoded
        rings = locate(img)
        if len(rings) != 1:
            missed.append({"seed": start + i, "type": typ})
            continue
        roi = rings[0]
        crops.append(region(img, roi))
        masks.append(roi.crop(truth, mask=True))
        records.append(dict(seed=start + i, fault=typ))
    outputs = []
    for i in range(0, len(crops), 12):
        outputs.extend(model.inspect(np.stack(crops[i : i + 12])))
    for row, pred, mask in zip(records, outputs, masks, strict=True):
        top = np.unravel_index(pred.heatmap.argmax(), mask.shape)
        # One pointing-game hit if the peak is within 3 crop pixels of the defect.
        near = cv2.dilate(mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
        row.update(
            patchcore=round(pred.patchcore, 5),
            autoencoder=round(pred.autoencoder, 5),
            fusion=round(pred.score, 5),
            localized=bool(near[top]) if row["fault"] != "normal" else None,
        )
    truth_labels = [r["fault"] != "normal" for r in records]
    return {
        "count": len(labels),
        "unlocated": missed,
        "decisions": {
            name: metrics([r[name] for r in records], truth_labels)
            for name in ("patchcore", "autoencoder", "fusion")
        },
        "pointing": {"hits": sum(r["localized"] is True for r in records), "tested": sum(truth_labels)},
        "review": sum(0.95 <= r["fusion"] < 1.10 for r in records),
        "cases": records,
    }


def video(model: Inspector, path: Path, stress: bool = False) -> dict:
    sequence(path, seed=91000 if stress else 84000, glare=stress)
    report = inspect(path.read_bytes(), model, previews=False)
    # Match the crossing time to the independent physical schedule.
    matches = []
    claims = set()
    for ev in report["events"]:
        expected = round((ev["seconds"] * FPS - (WIDTH / 2 + 96) / STEP) / GAP)
        if expected in claims or not 0 <= expected < len(BATCH):
            raise ValueError("Invalid detection-to-part assignment")
        if abs(ev["seconds"] * FPS - ((WIDTH / 2 + 96) / STEP + GAP * expected)) > 4:
            raise ValueError("Crossing outside its scheduled window")
        ev["fault"] = BATCH[expected]
        matches.append(ev)
        claims.add(expected)
    if len(claims) != len(BATCH):
        raise ValueError("At least one ring did not cross the measuring gate")
    truth = [e["fault"] != "normal" for e in matches]
    return {
        "frames": report["frames"],
        "measurements": report["measurements"],
        "objects": len(matches),
        "status": report["counts"],
        "median": metrics([e["score"] for e in matches], truth),
        "maximum": metrics([max(p["score"] for p in e["observations"]) for e in matches], truth),
        "cases": matches,
    }


def evaluate(model: Inspector, directory: Path) -> dict:
    directory.mkdir(parents=True, exist_ok=True)
    all_scores = {}
    for name in ["images", "images_shift", "video", "video_shift"]:
        stress = name.endswith("shift")
        report = (
            images(model, stress)
            if name.startswith("images")
            else video(model, directory / f"{name}.mp4", stress)
        )
        (directory / f"{name}.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
        all_scores[name] = {k: v for k, v in report.items() if k != "cases"}
        print(name, all_scores[name], flush=True)
    (directory / "summary.json").write_text(json.dumps(all_scores, indent=2) + "\n")
    return all_scores
