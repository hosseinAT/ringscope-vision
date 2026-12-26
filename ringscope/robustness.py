"""Frozen-model transfer test. Vary feed, exposure and motion blur on three new batches."""

import json
from dataclasses import asdict, dataclass
from pathlib import Path

import av
import cv2
import numpy as np

from ringscope.models.detector import Inspector
from ringscope.pipeline import inspect
from ringscope.settings import HOME
from ringscope.synthetic import DEFECTS, HEIGHT, WIDTH, conveyor, machine, place


@dataclass(frozen=True)
class Scenario:
    name: str
    seed: int
    advance: int
    blur: int
    gain: float
    glare: bool


SCENARIOS = (
    Scenario("slow", 105000, 16, 3, 1.08, False),
    Scenario("fast", 116000, 32, 7, 0.91, False),
    Scenario("sustained_glare", 127000, 25, 5, 1.12, True),
)


def simulate(config: Scenario, path: Path) -> list[dict]:
    """Spacing is matched in physical pixels, not in number of frames."""
    rng = np.random.default_rng(config.seed)
    names = ["normal"] * 8 + list(DEFECTS) * 2
    rng.shuffle(names)
    parts = [machine(config.seed + i, name) for i, name in enumerate(names)]
    interval = round(256 / config.advance)
    expected: list[dict] = [
        dict(
            seed=config.seed + i,
            frame=round((96 + WIDTH / 2) / config.advance + i * interval),
            fault=name,
        )
        for i, name in enumerate(names)
    ]
    kernel = np.ones((1, config.blur), dtype=np.float32) / config.blur
    with av.open(str(path), "w", format="mp4") as output:
        stream = output.add_stream("libx264", rate=15)
        stream.width, stream.height = WIDTH, HEIGHT
        stream.pix_fmt = "yuv420p"
        stream.options = {"crf": "24", "preset": "veryfast", "threads": "2"}
        length = int((len(parts) - 1) * interval + (WIDTH + 192) // config.advance + 3)
        for t in range(length):
            frame = conveyor(WIDTH, HEIGHT, t * config.advance)
            for i, part in enumerate(parts):
                x = -96 + (t - i * interval) * config.advance
                y = int(HEIGHT // 2 + 16 * np.sin(i * 1.7) + rng.uniform(-1.5, 1.5))
                if -96 < x < WIDTH + 96:
                    place(frame, part, x, y, 6 * np.sin(t * 0.15))
                    if config.glare and abs(t - expected[i]["frame"]) <= 1:
                        cv2.ellipse(frame, (x + 55, y - 7), (13, 8), 22, 0, 360, (255, 255, 255), -1)
            raw = cv2.filter2D(frame, -1, kernel)
            raw = np.clip(raw * config.gain, 0, 255).astype(np.uint8)
            for packet in stream.encode(av.VideoFrame.from_ndarray(raw, format="rgb24")):
                output.mux(packet)
        for packet in stream.encode():
            output.mux(packet)
    return expected


def compare(events: list[dict], expected: list[dict], radius: int) -> dict:
    spare = events.copy()
    rows = []
    for label in expected:
        moment = label["frame"]
        best = min(spare, key=lambda e: abs(e["tick"] - moment), default=None)
        if best and abs(best["tick"] - moment) <= radius:
            spare.remove(best)
            rows.append({**label, "id": best["id"], "state": best["state"], "score": best["score"]})
        else:
            rows.append({**label, "state": "unseen"})
    tally = {}
    for category in ("good", "fault"):
        tally[category] = {
            status: sum(
                r["state"] == status and (r["fault"] == "normal") == (category == "good") for r in rows
            )
            for status in ("pass", "review", "reject", "unseen")
        }
    return {"counts": tally, "unmatched_tracks": len(spare), "cases": rows}


def main():
    directory = HOME / "transfer"
    directory.mkdir(exist_ok=True, parents=True)
    model = Inspector()
    summary = []
    for config in SCENARIOS:
        path = directory / (config.name + ".mp4")
        expected = simulate(config, path)
        report = inspect(path.read_bytes(), model, previews=False)
        result = compare(report["events"], expected, round(90 / config.advance))
        summary.append({"scenario": asdict(config), "frames": report["frames"], **result})
        print(config.name, report["frames"], result["counts"], result["unmatched_tracks"], flush=True)
    (directory / "transfer.json").write_text(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    main()
