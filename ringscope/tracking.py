"""Constant-velocity association for a single lane, left-to-right conveyor."""

from dataclasses import dataclass, field
from math import hypot

import numpy as np
from scipy.optimize import linear_sum_assignment

from .geometry import Ring


@dataclass
class Track:
    uid: int
    ring: Ring
    last: int
    start: int
    velocity: float = 0.0
    hits: int = 1
    samples: list[int] = field(default_factory=list)

    def cost(self, obj: Ring, tick: int) -> float:
        dt = tick - self.last
        if dt < 1 or dt > 3:
            return 1e6
        dx = obj.x - self.ring.x
        delta = abs(obj.r - self.ring.r) / self.ring.r
        predicted = self.ring.x + dt * self.velocity
        gap = hypot(obj.x - predicted, obj.y - self.ring.y) / self.ring.r
        if dx < -0.22 * self.ring.r or delta > 0.20 or gap > 0.85 + 0.12 * (dt - 1):
            return 1e6
        return gap + delta

    def update(self, obj: Ring, tick: int) -> None:
        speed = (obj.x - self.ring.x) / (tick - self.last)
        self.velocity = speed if self.hits == 1 else 0.6 * speed + 0.4 * self.velocity
        self.last = tick
        self.ring = obj
        self.hits += 1


class Tracker:
    def __init__(self):
        self.tracks: list[Track] = []
        self.time = -1

    def step(self, objects: list[Ring], tick: int) -> list[Track]:
        if tick <= self.time:
            raise ValueError("Frame indices must increase")
        self.time = tick
        available = [t for t in self.tracks if tick - t.last <= 3]
        assignments = {}
        if available and objects:
            costs = np.array([[t.cost(obj, tick) for obj in objects] for t in available])
            rows, cols = linear_sum_assignment(costs)
            for i, j in zip(rows, cols, strict=True):
                if costs[i, j] < 1e5:
                    t = available[i]
                    t.update(objects[j], tick)
                    assignments[j] = t
        for num, obj in enumerate(objects):
            if num not in assignments:
                item = Track(len(self.tracks) + 1, obj, tick, tick)
                self.tracks.append(item)
                assignments[num] = item
        return [assignments[j] for j in range(len(objects))]
