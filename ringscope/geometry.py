"""Extract a normalized annular inspection area without consulting labels."""

from dataclasses import dataclass

import cv2
import numpy as np

from .settings import RADIUS, SIZE


@dataclass(frozen=True)
class Ring:
    x: float
    y: float
    r: float

    def transform(self) -> np.ndarray:
        scale = RADIUS / self.r
        return np.array(
            [[scale, 0, SIZE / 2 - scale * self.x], [0, scale, SIZE / 2 - scale * self.y]],
            dtype=np.float32,
        )

    def crop(self, plane: np.ndarray, mask: bool = False) -> np.ndarray:
        return cv2.warpAffine(
            plane, self.transform(), (SIZE, SIZE), flags=cv2.INTER_NEAREST if mask else cv2.INTER_LINEAR
        )

    def box(self) -> list[int]:
        return [round(v) for v in (self.x - self.r, self.y - self.r, self.x + self.r, self.y + self.r)]


def locate(rgb: np.ndarray) -> list[Ring]:
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    h, w = gray.shape
    binary = cv2.threshold(gray, 85, 255, cv2.THRESH_BINARY)[1]
    shapes, tree = cv2.findContours(binary, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    found = []
    if tree is None:
        return []
    for shape, node in zip(shapes, tree[0], strict=True):
        if node[3] != -1 or node[2] < 0 or len(shape) < 12:
            continue
        (x, y), r = cv2.minEnclosingCircle(shape)
        if r < 30 or min(x, y, w - x, h - y) < r + 1:
            continue
        if cv2.contourArea(shape) < 0.89 * np.pi * r * r:
            continue
        # The largest enclosed region must be a concentric bore.
        child = node[2]
        holes = []
        while child != -1:
            holes.append(shapes[child])
            child = tree[0, child, 0]
        (hx, hy), hr = cv2.minEnclosingCircle(max(holes, key=cv2.contourArea))
        if not 0.40 < hr / r < 0.61 or np.hypot(hx - x, hy - y) > 0.1 * r:
            continue
        found.append(Ring(float(x), float(y), float(r)))
    return sorted(found, key=lambda d: d.x)


def region(rgb: np.ndarray, ring: Ring) -> np.ndarray:
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    return ring.crop(gray)


def annulus(size: int = SIZE) -> np.ndarray:
    y, x = np.mgrid[:size, :size].astype(np.float32)
    offset = 0.5 if size != SIZE else 0.0
    radii = np.hypot(x + offset - size / 2, y + offset - size / 2) * SIZE / size
    return (radii >= 0.57 * RADIUS) & (radii <= 0.905 * RADIUS)
