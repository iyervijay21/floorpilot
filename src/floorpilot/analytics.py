"""Spatial safety analytics over the position store.

Every function takes a time window [start, end) in unix seconds and returns
plain dicts, so the results can go straight into MCP tool responses.
"""
from __future__ import annotations

from collections import defaultdict

import numpy as np

from .layout import ZONES, zone, zone_of
from .store import Store, Track

NEAR_MISS_DISTANCE = 2.0     # metres between a moving forklift and a person
NEAR_MISS_MIN_SPEED = 1.0    # m/s: a parked forklift next to a person is not a near miss
MOVING = 0.3                 # m/s


def speeds(track: Track, smooth: int = 3) -> np.ndarray:
    """Speed per sample (m/s), smoothed over a few samples to suppress tag jitter."""
    if len(track.ts) < 2:
        return np.zeros(len(track.ts))
    k = np.ones(smooth) / smooth
    x = np.convolve(track.x, k, mode="same")
    y = np.convolve(track.y, k, mode="same")
    dt = np.diff(track.ts)
    v = np.hypot(np.diff(x), np.diff(y)) / np.where(dt > 0, dt, 1)
    v = np.concatenate([[v[0]], v])
    v[:smooth] = v[smooth]
    v[-smooth:] = v[-smooth - 1]
    return v


def _runs(mask: np.ndarray) -> list[tuple[int, int]]:
    """Index ranges [a, b] of consecutive True values."""
    idx = np.flatnonzero(np.diff(np.concatenate([[0], mask.astype(int), [0]])))
    return [(a, b - 1) for a, b in zip(idx[::2], idx[1::2])]


def speed_violations(store: Store, start: float, end: float, zone_name: str | None = None,
                     min_seconds: float = 3.0) -> list[dict]:
    """Forklift runs above the zone's speed limit lasting at least `min_seconds`.

    Requiring a few seconds filters out tag jitter and the moment a forklift
    crosses from a fast zone into a slower one.
    """
    out = []
    for tr in store.tracks(start, end, kind="forklift"):
        v = speeds(tr)
        zones = zone_of(tr.x, tr.y)
        limits = np.array([zone(z).speed_limit if z and zone(z).speed_limit else np.inf for z in zones])
        over = v > limits
        if zone_name:
            over &= zones == zone(zone_name).name
        for a, b in _runs(over):
            if tr.ts[b] - tr.ts[a] + 1 < min_seconds:
                continue
            seg_zone = zones[a]
            out.append({"entity": tr.entity, "zone": seg_zone, "start": float(tr.ts[a]), "end": float(tr.ts[b]),
                        "max_speed": round(float(v[a:b + 1].max()), 2), "limit": zone(seg_zone).speed_limit,
                        "x": round(float(tr.x[a]), 1), "y": round(float(tr.y[a]), 1)})
    return sorted(out, key=lambda e: e["start"])


def zone_intrusions(store: Store, start: float, end: float) -> list[dict]:
    """Forklifts inside zones where forklifts are not allowed (e.g. the pedestrian walkway)."""
    banned = [z for z in ZONES if not z.forklifts_allowed]
    out = []
    for tr in store.tracks(start, end, kind="forklift"):
        for z in banned:
            for a, b in _runs(z.contains(tr.x, tr.y)):
                if b - a < 1:
                    continue
                out.append({"entity": tr.entity, "zone": z.name, "start": float(tr.ts[a]), "end": float(tr.ts[b]),
                            "seconds": round(float(tr.ts[b] - tr.ts[a] + 1), 1)})
    return sorted(out, key=lambda e: e["start"])


def near_misses(store: Store, start: float, end: float, distance: float = NEAR_MISS_DISTANCE,
                min_speed: float = NEAR_MISS_MIN_SPEED, merge_seconds: float = 5.0) -> list[dict]:
    """Moments where a moving forklift came within `distance` metres of a person."""
    forklifts = store.tracks(start, end, kind="forklift")
    people = store.tracks(start, end, kind="person")
    out = []
    for fl in forklifts:
        v = speeds(fl)
        f_index = {round(t): i for i, t in enumerate(fl.ts)}
        for p in people:
            common = [(f_index[round(t)], j) for j, t in enumerate(p.ts) if round(t) in f_index]
            if not common:
                continue
            fi, pj = np.array(common).T
            d = np.hypot(fl.x[fi] - p.x[pj], fl.y[fi] - p.y[pj])
            hit = (d < distance) & (v[fi] > min_speed)
            for a, b in _runs(hit):
                event = {"forklift": fl.entity, "person": p.entity, "time": float(fl.ts[fi[a]]),
                         "min_distance": round(float(d[a:b + 1].min()), 2),
                         "forklift_speed": round(float(v[fi[a:b + 1]].max()), 2),
                         "x": round(float(fl.x[fi[a]]), 1), "y": round(float(fl.y[fi[a]]), 1)}
                event["zone"] = zone_of(np.array([event["x"]]), np.array([event["y"]]))[0] or "outside zones"
                if out and out[-1]["forklift"] == fl.entity and out[-1]["person"] == p.entity \
                        and event["time"] - out[-1]["time"] < merge_seconds:
                    continue
                out.append(event)
    return sorted(out, key=lambda e: e["time"])


def zone_activity(store: Store, start: float, end: float, zone_name: str) -> dict:
    """Seconds each entity spent in a zone, and how many separate visits."""
    z = zone(zone_name)
    per = {}
    for tr in store.tracks(start, end):
        runs = _runs(z.contains(tr.x, tr.y))
        if runs:
            per[tr.entity] = {"kind": tr.kind, "visits": len(runs),
                              "seconds": round(float(sum(tr.ts[b] - tr.ts[a] + 1 for a, b in runs)), 1)}
    return {"zone": z.name, "kind": z.kind, "entities": per,
            "forklift_seconds": round(sum(e["seconds"] for e in per.values() if e["kind"] == "forklift"), 1),
            "person_seconds": round(sum(e["seconds"] for e in per.values() if e["kind"] == "person"), 1)}


def trip_times(store: Store, start: float, end: float, from_zone: str = "Dock", to_zone: str = "Aisle A") -> dict:
    """Forklift travel times from leaving `from_zone` to entering `to_zone`."""
    a_name, b_name = zone(from_zone).name, zone(to_zone).name
    durations = []
    for tr in store.tracks(start, end, kind="forklift"):
        zones = zone_of(tr.x, tr.y)
        left_at = None
        for i in range(1, len(zones)):
            if zones[i - 1] == a_name and zones[i] != a_name:
                left_at = tr.ts[i]
            elif left_at is not None and zones[i] == b_name and zones[i - 1] != b_name:
                durations.append(float(tr.ts[i] - left_at))
                left_at = None
    if not durations:
        return {"from": a_name, "to": b_name, "trips": 0}
    d = np.array(durations)
    return {"from": a_name, "to": b_name, "trips": len(d), "median_seconds": round(float(np.median(d)), 1),
            "p90_seconds": round(float(np.percentile(d, 90)), 1), "max_seconds": round(float(d.max()), 1)}


def fleet_kpis(store: Store, start: float, end: float) -> dict:
    """Headline numbers for the window."""
    per = {}
    for tr in store.tracks(start, end, kind="forklift"):
        v = speeds(tr)
        dt = np.diff(tr.ts, prepend=tr.ts[0])
        per[tr.entity] = {"distance_km": round(float(np.sum(v * np.minimum(dt, 2))) / 1000, 2),
                          "moving_share": round(float(np.mean(v > MOVING)), 3),
                          "max_speed": round(float(v.max()), 2)}
    sv = speed_violations(store, start, end)
    nm = near_misses(store, start, end)
    zi = zone_intrusions(store, start, end)
    by_zone = defaultdict(int)
    for e in nm:
        by_zone[e["zone"]] += 1
    return {"forklifts": len(per), "people": len(store.tracks(start, end, kind="person")),
            "near_misses": len(nm), "speed_violations": len(sv), "walkway_intrusions": len(zi),
            "distance_km": round(sum(p["distance_km"] for p in per.values()), 2),
            "near_misses_by_zone": dict(sorted(by_zone.items(), key=lambda kv: -kv[1])),
            "per_forklift": per}


def hotspots(store: Store, start: float, end: float, cell: float = 5.0, top: int = 5) -> list[dict]:
    """Grid cells with the most near misses and speed violations."""
    counts: dict[tuple[int, int], dict] = {}
    for kind, events in (("near_misses", near_misses(store, start, end)),
                         ("speed_violations", speed_violations(store, start, end))):
        for e in events:
            key = (int(e["x"] // cell), int(e["y"] // cell))
            c = counts.setdefault(key, {"near_misses": 0, "speed_violations": 0})
            c[kind] += 1
    ranked = sorted(counts.items(), key=lambda kv: -(kv[1]["near_misses"] * 3 + kv[1]["speed_violations"]))
    out = []
    for (cx, cy), c in ranked[:top]:
        x, y = (cx + 0.5) * cell, (cy + 0.5) * cell
        out.append({"x": x, "y": y, "zone": zone_of(np.array([x]), np.array([y]))[0] or "outside zones", **c})
    return out
