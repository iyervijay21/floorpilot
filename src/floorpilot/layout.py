"""The warehouse floor: zones with a kind and, for driving areas, a speed limit.

Coordinates are metres. The floor is 60 m x 30 m with x to the east and y to the north.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

Point = tuple[float, float]


@dataclass(frozen=True)
class Zone:
    name: str
    kind: str                 # aisle | walkway | dock | storage | charging
    polygon: tuple[Point, ...]
    speed_limit: float | None = None   # m/s for forklifts; None = no limit
    forklifts_allowed: bool = True

    def contains(self, x: np.ndarray, y: np.ndarray) -> np.ndarray:
        """Vectorised point-in-polygon (ray casting)."""
        x, y = np.asarray(x, float), np.asarray(y, float)
        inside = np.zeros(x.shape, dtype=bool)
        pts = self.polygon
        j = len(pts) - 1
        for i in range(len(pts)):
            xi, yi = pts[i]
            xj, yj = pts[j]
            crosses = ((yi > y) != (yj > y)) & (x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-12) + xi)
            inside ^= crosses
            j = i
        return inside

    def centre(self) -> Point:
        xs, ys = zip(*self.polygon)
        return (sum(xs) / len(xs), sum(ys) / len(ys))


def rect(x0: float, y0: float, x1: float, y1: float) -> tuple[Point, ...]:
    return ((x0, y0), (x1, y0), (x1, y1), (x0, y1))


FLOOR = (60.0, 30.0)

ZONES: list[Zone] = [
    Zone("Dock", "dock", rect(0, 0, 12, 30), speed_limit=1.5),
    Zone("Main aisle", "aisle", rect(12, 12, 60, 18), speed_limit=3.0),
    Zone("Aisle A", "aisle", rect(24, 18, 28, 30), speed_limit=2.0),
    Zone("Aisle B", "aisle", rect(40, 18, 44, 30), speed_limit=2.0),
    Zone("Aisle C", "aisle", rect(24, 0, 28, 12), speed_limit=2.0),
    Zone("Aisle D", "aisle", rect(40, 0, 44, 12), speed_limit=2.0),
    Zone("Storage north", "storage", rect(12, 18, 24, 30), speed_limit=1.0),
    Zone("Storage south", "storage", rect(12, 0, 24, 12), speed_limit=1.0),
    Zone("Walkway", "walkway", rect(54, 0, 60, 12), forklifts_allowed=False),
    Zone("Charging", "charging", rect(48, 22, 60, 30), speed_limit=0.8),
]


def zone(name: str) -> Zone:
    for z in ZONES:
        if z.name.lower() == name.lower():
            return z
    raise KeyError(f"unknown zone {name!r}; zones: {', '.join(z.name for z in ZONES)}")


def zone_of(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Name of the first zone containing each point, or '' when outside all zones."""
    out = np.full(np.shape(x), "", dtype=object)
    for z in ZONES:
        mask = z.contains(x, y) & (out == "")
        out[mask] = z.name
    return out
