"""Analytics on hand-built tracks where the right answer is known."""
import numpy as np

from floorpilot import analytics as A
from floorpilot.store import Store

T0 = 1_764_568_800.0  # 2025-12-01 06:00 UTC


def store_with(tmp_path, tracks):
    s = Store(tmp_path / "t.db")
    for entity, kind, xs, ys in tracks:
        s.insert([(T0 + i, entity, kind, float(x), float(y)) for i, (x, y) in enumerate(zip(xs, ys))])
    return s


def test_forklift_passing_a_person_is_one_near_miss(tmp_path):
    n = 30
    fl_x = np.linspace(14, 14 + 2.5 * (n - 1), n)            # 2.5 m/s along the main aisle
    s = store_with(tmp_path, [("FL-01", "forklift", fl_x, np.full(n, 15.0)),
                              ("P-01", "person", np.full(n, 30.0), np.full(n, 16.0))])   # standing 1 m off its path
    events = A.near_misses(s, T0, T0 + n)
    assert len(events) == 1
    assert events[0]["min_distance"] < 1.5 and events[0]["zone"] == "Main aisle"


def test_parked_forklift_next_to_a_person_is_not_a_near_miss(tmp_path):
    n = 20
    s = store_with(tmp_path, [("FL-01", "forklift", np.full(n, 30.0), np.full(n, 15.0)),
                              ("P-01", "person", np.full(n, 30.5), np.full(n, 15.5))])
    assert A.near_misses(s, T0, T0 + n) == []


def test_speeding_in_the_dock_is_reported_once_with_its_limit(tmp_path):
    n = 12
    s = store_with(tmp_path, [("FL-01", "forklift", np.full(n, 6.0), np.linspace(2, 2 + 2.5 * (n - 1), n))])
    events = A.speed_violations(s, T0, T0 + n)
    assert len(events) == 1
    assert events[0]["zone"] == "Dock" and events[0]["limit"] == 1.5 and events[0]["max_speed"] > 2.3


def test_short_blip_over_the_limit_is_ignored(tmp_path):
    xs = [20, 21, 22, 25.5, 26.5, 27.5, 28.5]  # one 3.5 m jump in an otherwise 1 m/s drive
    s = store_with(tmp_path, [("FL-01", "forklift", xs, [15] * len(xs))])
    assert A.speed_violations(s, T0, T0 + 10) == []


def test_forklift_in_the_walkway_is_an_intrusion(tmp_path):
    xs = [50, 52, 54.5, 56, 57, 57, 56, 54.5, 52]
    s = store_with(tmp_path, [("FL-01", "forklift", xs, [6] * len(xs))])
    events = A.zone_intrusions(s, T0, T0 + 20)
    assert [e["zone"] for e in events] == ["Walkway"] and events[0]["seconds"] == 6.0


def test_simulated_shift_has_plausible_counts(floor_db):
    s = Store(floor_db)
    lo, hi = s.time_range()
    k = A.fleet_kpis(s, lo, hi + 1)
    assert k["forklifts"] == 4 and k["people"] == 8
    assert 0 < k["near_misses"] < 60 and 0 < k["speed_violations"] < 60
    assert 10 < k["distance_km"] < 25
