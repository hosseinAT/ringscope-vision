"""Procedural inspection targets. No real factory footage or annotations are needed."""

from dataclasses import dataclass
from pathlib import Path

import av
import cv2
import numpy as np
from PIL import Image

WIDTH = 800
HEIGHT = 320
FPS = 12
GAP = 12
STEP = 21
SPRITE = 192
DEFECTS = ("scratch", "pit", "stain", "hairline")
BATCH = (
    "normal",
    "scratch",
    "normal",
    "pit",
    "normal",
    "stain",
    "normal",
    "hairline",
    "normal",
    "scratch",
    "normal",
    "normal",
)


@dataclass(frozen=True)
class Part:
    diameter: float
    pixels: np.ndarray
    alpha: np.ndarray
    target: np.ndarray


def machine(seed: int, fault: str = "normal") -> Part:
    """A ring with brushed finish, machined shoulders and an optional surface defect."""
    if fault not in ("normal", *DEFECTS):
        raise ValueError("Unknown fault class")
    rng = np.random.default_rng(seed)
    outer = rng.uniform(76, 84)
    inner = outer * rng.uniform(0.485, 0.52)
    y, x = np.mgrid[:SPRITE, :SPRITE].astype(np.float32) - SPRITE // 2
    distance = np.hypot(x, y)
    angle = np.arctan2(y, x)
    alpha = ((distance <= outer) & (distance >= inner)).astype(np.float32)
    light = rng.uniform(-np.pi, np.pi)
    grain = rng.normal(size=alpha.shape)
    base = rng.uniform(158, 174) + 17 * np.cos(2 * angle + light) + 8 * np.cos(5 * angle - light)
    base += 8 * np.sin(distance * rng.uniform(1.7, 2.4) + 0.16 * grain) + 3.6 * grain
    base += 14 * np.exp(-(((distance - outer * 0.81) / 1.2) ** 2))
    base += 36 * np.exp(-(((distance - outer + 3) / 1.8) ** 2))
    base -= 38 * np.exp(-(((distance - outer + 7) / 1.18) ** 2))
    base += 26 * np.exp(-(((distance - inner - 5) / 1.8) ** 2))
    base -= 47 * np.exp(-(((distance - inner - 1.6) / 1.6) ** 2))
    base += 13 * np.cos(angle + light) * np.exp(-(((distance - outer + 2) / 2.0) ** 2))
    defect = np.zeros(alpha.shape, np.uint8)
    theta = rng.uniform(-np.pi, np.pi)
    radial = rng.uniform(0.66, 0.80) * outer

    def point(r: float, a: float) -> tuple[int, int]:
        return int(round(96 + r * np.cos(a))), int(round(96 + r * np.sin(a)))

    if fault in ("scratch", "hairline"):
        width = 2 if fault == "scratch" else 1
        line = [
            point(outer * r, theta + shift)
            for r, shift in ((0.59, -0.19), (0.69, -0.035), (0.74, 0.03), (0.88, 0.16))
        ]
        cv2.polylines(defect, [np.array(line)], False, 255, width, cv2.LINE_AA)
        depth = 121 if fault == "scratch" else 40
        base += np.roll(defect, 2, axis=1) * (0.13 if fault == "scratch" else 0.05)
    elif fault == "pit":
        for j in range(3):
            center = point(radial + rng.uniform(-3, 3), theta + j * 0.12)
            cv2.circle(defect, center, int(rng.integers(3, 6)), 255, -1, cv2.LINE_AA)
        depth = 116
        base += np.roll(defect, 2, axis=0) * 0.10
    elif fault == "stain":
        cv2.ellipse(
            defect, point(radial, theta), (8, 15), np.degrees(theta), 0, 360, 255, -1, cv2.LINE_AA
        )
        defect = cv2.GaussianBlur(defect, (9, 9), 2.6)
        depth = 70
    else:
        depth = 0
    base = base - depth * defect.astype(np.float32) / 255
    pixels = np.stack((base * 0.97, base, base * 1.03), axis=-1).clip(0, 255).astype(np.uint8)
    return Part(outer * 2, pixels, alpha, (defect > 80).astype(np.uint8))


def conveyor(width: int, height: int, shift: int = 0) -> np.ndarray:
    y, x = np.mgrid[:height, :width]
    surface = 32 + 3 * np.cos(0.24 * (x - shift)) + 3 * np.cos(0.56 * y) + 1.2 * np.sin(x + y * 0.41)
    surface[(x - shift) % 250 < 3] -= 10
    surface[(y < 14) | (y > height - 15)] = 56
    return np.stack((surface * 0.7, surface, surface * 1.16), axis=-1).astype(np.uint8)


def place(canvas: np.ndarray, part: Part, cx: int, cy: int, delta: float = 0) -> None:
    h, w = canvas.shape[:2]
    x, y = cx - 96, cy - 96
    ix, iy = max(0, x), max(0, y)
    ox, oy = min(w, x + SPRITE), min(h, y + SPRITE)
    if ix >= ox or iy >= oy:
        return
    region = canvas[iy:oy, ix:ox]
    idx = np.s_[iy - y : oy - y, ix - x : ox - x]
    shade = np.roll(part.alpha, (5, 3), axis=(0, 1))[idx][..., None]
    opacity = part.alpha[idx][..., None]
    region[:] = np.clip(
        opacity * (part.pixels[idx].astype(np.float32) + delta)
        + (1 - opacity) * region * (1 - 0.46 * shade),
        0,
        255,
    )


def still(seed: int, fault: str = "normal") -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(900000 + seed)
    mat = conveyor(256, 256, seed % 250)
    part = machine(seed, fault)
    cx, cy = rng.integers(111, 146, 2)
    place(mat, part, int(cx), int(cy))
    mask = np.zeros(mat.shape[:2], np.uint8)
    mask[cy - 96 : cy + 96, cx - 96 : cx + 96] = part.target
    noise = rng.normal(0, 1.6, mat.shape[:2])
    raw = (mat.astype(np.float32) + noise[..., None]).clip(0, 255).astype(np.uint8)
    return cv2.GaussianBlur(raw, (3, 3), 0.65), mask


def sequence(
    path: Path, seed: int = 84000, labels: tuple[str, ...] = BATCH, glare: bool = False
) -> int:
    """Draw physical motion between frames and encode H.264. No labels enter the media."""
    path.parent.mkdir(parents=True, exist_ok=True)
    parts = [machine(seed + i, d) for i, d in enumerate(labels)]
    length = (len(parts) - 1) * GAP + (WIDTH + 192) // STEP + 2
    with av.open(str(path), mode="w", format="mp4") as output:
        stream = output.add_stream("libx264", rate=FPS)
        stream.width, stream.height = WIDTH, HEIGHT
        stream.pix_fmt = "yuv420p"
        stream.options = {"crf": "17", "preset": "veryfast", "threads": "2"}
        for k in range(length):
            frame = conveyor(WIDTH, HEIGHT, k * STEP)
            for i, part in enumerate(parts):
                x = -96 + (k - i * GAP) * STEP
                y = int(HEIGHT // 2 + 8 * np.sin(i * 2.7) + 2 * np.sin(k / 9))
                if -96 < x < WIDTH + 96:
                    place(frame, part, x, y, 5 * np.sin(k * 0.22) + (19 if glare else 0))
                    if glare and k == i * GAP + 24:
                        cv2.circle(frame, (x + 59, y), 11, (250, 250, 250), -1)
            raw = cv2.GaussianBlur(frame, (3, 3), 0.66)
            for packet in stream.encode(av.VideoFrame.from_ndarray(raw, format="rgb24")):
                output.mux(packet)
        for packet in stream.encode():
            output.mux(packet)
    return length


def fixtures(root: Path) -> None:
    root.mkdir(exist_ok=True, parents=True)
    for i, defect in enumerate(("normal", *DEFECTS)):
        Image.fromarray(still(76000 + i, defect)[0]).save(root / f"{defect}.png")
    sequence(root / "line.mp4")
