from datetime import datetime, timezone

import pytest

from floorpilot.simulate import simulate
from floorpilot.store import Store


@pytest.fixture(scope="session")
def floor_db(tmp_path_factory):
    """Two hours of simulated floor data, 2026-12-01 06:00-08:00 UTC."""
    path = tmp_path_factory.mktemp("floor") / "floor.db"
    simulate(Store(path), datetime(2026, 12, 1, 6, tzinfo=timezone.utc), hours=2, seed=3)
    return str(path)
