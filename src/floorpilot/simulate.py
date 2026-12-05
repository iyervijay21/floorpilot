"""Simulated indoor positioning (RTLS) data for a warehouse shift.

Forklifts drive trips from the dock to the storage aisles and back, now and
then to the charging bay. On some trips the driver rushes (and breaks the
speed limit) or cuts through the pedestrian walkway. Pickers walk inside the
storage areas and cross the main aisle, which is where near misses happen.

Positions are sampled at 1 Hz with ~10 cm of tag jitter, like a UWB system.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

import numpy as np

from .layout import zone_of, ZONES
from .store import Store

RATE_HZ = 1.0
LIMITS = {z.name: z.speed_limit for z in ZONES}


@dataclass
class Leg:
    to: tuple[float, float]
    speed: float          # m/s; 0 = wait
    wait: float = 0.0     # seconds to wait at the end


def _sample(start_xy, legs: list[Leg], t0: float, t_end: float, rng) -> tuple[list[float], list[float], list[float]]:
    """Walk the legs at their speeds and sample at RATE_HZ."""
    ts, xs, ys = [], [], []
    t, (x, y) = t0, start_xy
    for leg in legs:
        dx, dy = leg.to[0] - x, leg.to[1] - y
        dist = float(np.hypot(dx, dy))
        dur = dist / leg.speed if leg.speed > 0 else 0.0
        n = int(np.ceil(dur * RATE_HZ)) if dist > 0 and leg.speed > 0 else 0  # ceil: never faster than asked
        for k in range(n):
            f = (k + 1) / max(n, 1)
            ts.append(t + (k + 1) / RATE_HZ)
            xs.append(x + dx * f)
            ys.append(y + dy * f)
        t += n / RATE_HZ
        x, y = leg.to
        for _ in range(int(leg.wait * RATE_HZ)):
            t += 1 / RATE_HZ
            ts.append(t)
            xs.append(x)
            ys.append(y)
        if t >= t_end:
            break
    jitter = rng.normal(0, 0.1, (2, len(xs)))
    return ts, list(np.array(xs) + jitter[0]), list(np.array(ys) + jitter[1])


def _speed(zone: str, rush: float) -> float:
    limit = LIMITS.get(zone) or 2.0
    return limit * 0.8 * rush


def forklift_legs(rng, start) -> list[Leg]:
    legs: list[Leg] = []
    while len(legs) < 4000:
        rush = rng.uniform(1.3, 1.6) if rng.random() < 0.02 else 1.0
        r = rng.random()
        if r < 0.1:  # charging run
            legs += [Leg((12, 15), _speed("Dock", rush)), Leg((54, 15), _speed("Main aisle", rush)),
                     Leg((54, 26), _speed("Charging", 1.0), wait=rng.uniform(120, 300)),
                     Leg((54, 15), _speed("Charging", 1.0)), Leg((12, 15), _speed("Main aisle", rush)),
                     Leg((6, rng.uniform(3, 27)), _speed("Dock", rush), wait=rng.uniform(20, 60))]
            continue
        aisle_x = rng.choice([26.0, 42.0])
        north = rng.random() < 0.5
        target_y = rng.uniform(21, 29) if north else rng.uniform(1, 9)
        shortcut = (not north) and aisle_x == 42.0 and rng.random() < 0.05
        legs.append(Leg((12, 15), _speed("Dock", rush)))
        if shortcut:  # cuts through the pedestrian walkway to reach Aisle D from the south
            legs += [Leg((57, 15), _speed("Main aisle", rush)), Leg((57, 4), 2.0),
                     Leg((42, 4), _speed("Aisle D", rush)), Leg((42, target_y), _speed("Aisle D", 1.0), wait=rng.uniform(20, 50)),
                     Leg((42, 15), _speed("Aisle D", rush))]
        else:
            legs += [Leg((aisle_x, 15), _speed("Main aisle", rush)),
                     Leg((aisle_x, target_y), _speed("Aisle A", rush), wait=rng.uniform(20, 50)),
                     Leg((aisle_x, 15), _speed("Aisle A", rush))]
        legs += [Leg((12, 15), _speed("Main aisle", rush)),
                 Leg((6, rng.uniform(3, 27)), _speed("Dock", rush), wait=rng.uniform(30, 90))]
    return legs


def person_legs(rng, home: str) -> list[Leg]:
    legs: list[Leg] = []
    walk = lambda: rng.uniform(1.0, 1.5)  # noqa: E731
    while len(legs) < 4000:
        if home == "picker":
            # pick inside storage, cross the main aisle between north and south storage
            legs.append(Leg((rng.uniform(13, 23), rng.uniform(19, 29)), walk(), wait=rng.uniform(10, 60)))
            if rng.random() < 0.03:
                cross_x = rng.uniform(14, 22)
                legs += [Leg((cross_x, 18), walk()), Leg((cross_x, 12), walk()),
                         Leg((rng.uniform(13, 23), rng.uniform(1, 11)), walk(), wait=rng.uniform(10, 60)),
                         Leg((cross_x, 12), walk()), Leg((cross_x, 18), walk())]
        else:
            # walkway and dock staff: walk the walkway, sometimes cross to the charging bay
            legs.append(Leg((rng.uniform(55, 59.5), rng.uniform(1, 11)), walk(), wait=rng.uniform(20, 120)))
            if rng.random() < 0.1:
                legs += [Leg((57, 12), walk()), Leg((57, 18), walk()), Leg((57, 24), walk(), wait=rng.uniform(30, 90)),
                         Leg((57, 18), walk()), Leg((57, 12), walk())]
    return legs


def simulate(store: Store, start: datetime, hours: float = 8.0, forklifts: int = 4, people: int = 8,
             seed: int = 0) -> dict[str, int]:
    rng = np.random.default_rng(seed)
    t0 = start.replace(tzinfo=start.tzinfo or timezone.utc).timestamp()
    t_end = t0 + hours * 3600
    counts = {}
    for i in range(forklifts):
        start_xy = (6.0, float(rng.uniform(3, 27)))
        ts, xs, ys = _sample(start_xy, forklift_legs(rng, start_xy), t0 + rng.uniform(0, 60), t_end, rng)
        rows = [(t, f"FL-{i + 1:02d}", "forklift", x, y) for t, x, y in zip(ts, xs, ys) if t < t_end]
        store.insert(rows)
        counts[f"FL-{i + 1:02d}"] = len(rows)
    for i in range(people):
        role = "picker" if i < people * 0.6 else "walkway"
        start_xy = (18.0, 24.0) if role == "picker" else (57.0, 6.0)
        ts, xs, ys = _sample(start_xy, person_legs(rng, role), t0 + rng.uniform(0, 60), t_end, rng)
        rows = [(t, f"P-{i + 1:02d}", "person", x, y) for t, x, y in zip(ts, xs, ys) if t < t_end]
        store.insert(rows)
        counts[f"P-{i + 1:02d}"] = len(rows)
    store.set_meta("timezone", "UTC")
    return counts


def simulate_days(store: Store, first_day: str, days: int = 2, shift_start_hour: int = 6, hours: float = 8.0,
                  seed: int = 0) -> int:
    """One shift per day, e.g. 06:00-14:00 UTC on each of `days` days."""
    day0 = datetime.fromisoformat(first_day).replace(hour=shift_start_hour, tzinfo=timezone.utc)
    total = 0
    for d in range(days):
        start = datetime.fromtimestamp(day0.timestamp() + d * 86400, tz=timezone.utc)
        total += sum(simulate(store, start, hours=hours, seed=seed + d).values())
    return total


__all__ = ["simulate", "simulate_days", "zone_of"]
