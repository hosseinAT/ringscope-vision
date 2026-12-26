import csv
import io

import cv2
import numpy as np
import pytest

from ringscope.geometry import Ring, annulus, locate
from ringscope.media import frames, image, read_media, validate
from ringscope.models.detector import Evidence
from ringscope.pipeline import export_csv, inspect, verdict
from ringscope.settings import HOME
from ringscope.synthetic import BATCH, DEFECTS, still
from ringscope.tracking import Tracker


@pytest.mark.parametrize("fault", ("normal", *DEFECTS))
def test_round_trip_crop(fault):
    im, mask = still(8008, fault)
    (obj,) = locate(im)
    assert 74 < obj.r < 85
    expected = obj.crop(mask, mask=True)
    assert expected.shape == (128, 128)
    assert bool(expected[annulus()].any()) == (fault != "normal")


def test_shape_constraints():
    frame = np.zeros((200, 200, 3), np.uint8)
    cv2.circle(frame, (100, 100), 70, (255, 255, 255), -1)
    assert not locate(frame)
    cv2.circle(frame, (120, 100), 35, (0, 0, 0), -1)
    assert not locate(frame)


def test_reordered_detections_keep_their_ids():
    tracker = Tracker()

    def ring(x):
        return Ring(x, 128.0, 72.0)

    assert [t.uid for t in tracker.step([ring(50), ring(280)], 0)] == [1, 2]
    assert [t.uid for t in tracker.step([ring(300), ring(70)], 1)] == [2, 1]
    tracker.step([], 2)
    assert tracker.step([ring(110)], 3)[0].uid == 1
    assert tracker.step([ring(200)], 8)[0].uid == 3
    with pytest.raises(ValueError):
        tracker.step([], 8)


def test_temporal_aggregation_ignores_single_glare():
    def event(value):
        return Evidence(value, value, value, np.zeros((2, 2)))

    clean = event(0.7)
    noise = event(2.0)
    assert verdict([clean, noise, clean], True)[0] == "pass"
    assert verdict([clean], True)[0] == "review"
    assert verdict([clean], False)[0] == "pass"
    assert verdict([noise, clean, noise], True)[0] == "reject"
    with pytest.raises(ValueError):
        verdict([], True)


@pytest.mark.parametrize("payload", [b"", b"not an image", b"RIFF", b"GIF89a"])
def test_media_signature(payload):
    with pytest.raises(ValueError):
        validate(payload)
    with pytest.raises(ValueError):
        image(payload)


def test_damaged_media():
    with pytest.raises(ValueError):
        list(frames(b"1234ftypwrong"))
    with pytest.raises(ValueError):
        read_media(HOME / "media" / "missing.png")


def test_video_decodes_and_counts_one_result_per_ring(line, model):
    result = inspect(line, model, previews=False)
    assert result["frames"] == 181 and result["measurements"] == 72
    assert len(result["events"]) == len(BATCH) == 12
    assert not result["timeline"] and result["unmeasured_tracks"] == 0
    assert len({x["id"] for x in result["events"]}) == 12
    assert [e["state"] == "reject" for e in result["events"]] == [item != "normal" for item in BATCH]
    assert all(len(e["observations"]) == 6 for e in result["events"])
    rows = list(csv.DictReader(io.StringIO(export_csv(result))))
    assert len(rows) == 12 and rows[1]["state"] == "reject"
    assert "preview" not in str(rows)


def test_bounded_preview(model):
    result = inspect((HOME / "media" / "pit.png").read_bytes(), model)
    assert result["events"][0]["map"].startswith("data:image/webp;base64,")
    assert result["timeline"][0]["preview"].startswith("data:image/webp;base64,")


def test_bright_impulse_is_suppressed(model, tmp_path):
    from ringscope.evaluation import video

    result = video(model, tmp_path / "impulse.mp4", stress=True)
    assert result["median"]["fp"] == 0 and result["median"]["tp"] == 5
    assert result["maximum"]["fp"] > result["median"]["fp"]


def test_yield_is_not_confused_with_a_missing_ring(model):
    raw = cv2.imencode(".png", np.full((200, 200), 120, dtype=np.uint8))[1].tobytes()
    with pytest.raises(ValueError, match="vollständiger Ring"):
        inspect(raw, model)


def test_mask_is_not_available_to_the_detector(model):
    raw = still(521, "stain")[0]
    upload = cv2.imencode(".png", cv2.cvtColor(raw, cv2.COLOR_RGB2BGR))[1].tobytes()
    out = inspect(upload, model, previews=False)
    assert out["kind"] == "image" and len(out["events"]) == 1
    assert set(out["events"][0]).isdisjoint({"fault", "mask", "label", "crop", "map"})


@pytest.mark.parametrize(
    "good,reject,missing,reason",
    [
        (0, 8, 0, "no_conforming_parts"),
        (1, 8, 0, "none"),
        (0, 7, 0, "none"),
        (3, 0, 1, "missing_measurement"),
    ],
)
def test_review_does_not_change_raw_counts(good, reject, missing, reason):
    from collections import Counter

    from ringscope.pipeline import batch_review

    counts = Counter({"pass": good, "reject": reject})
    assert batch_review(counts, missing) == reason
    assert counts["reject"] == reject


def test_missing_track_is_visible_in_transfer_test():
    from ringscope.robustness import compare

    labels = [dict(frame=11, fault="normal"), dict(frame=23, fault="stain")]
    report = compare(
        [dict(tick=12, id=10, state="pass", score=0.5), dict(tick=90, id=11, state="pass", score=0.5)],
        labels,
        2,
    )
    assert report["unmatched_tracks"] == 1 and report["counts"]["fault"]["unseen"] == 1
