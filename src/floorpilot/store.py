"""Position store on SQLite: one row per sample (time, entity, kind, x, y)."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

import numpy as np

SCHEMA = """
CREATE TABLE IF NOT EXISTS positions (
    ts REAL NOT NULL,        -- unix seconds
    entity TEXT NOT NULL,    -- e.g. FL-03, P-12
    kind TEXT NOT NULL,      -- forklift | person
    x REAL NOT NULL,
    y REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS positions_ts ON positions (ts);
CREATE INDEX IF NOT EXISTS positions_entity_ts ON positions (entity, ts);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""


@dataclass
class Track:
    entity: str
    kind: str
    ts: np.ndarray
    x: np.ndarray
    y: np.ndarray


class Store:
    def __init__(self, path: str | Path):
        self.path = str(path)
        self.db = sqlite3.connect(self.path)
        self.db.executescript(SCHEMA)

    def insert(self, rows: list[tuple[float, str, str, float, float]]) -> None:
        self.db.executemany("INSERT INTO positions VALUES (?, ?, ?, ?, ?)", rows)
        self.db.commit()

    def set_meta(self, key: str, value: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, value))
        self.db.commit()

    def meta(self, key: str, default: str | None = None) -> str | None:
        row = self.db.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return row[0] if row else default

    def time_range(self) -> tuple[float, float]:
        lo, hi = self.db.execute("SELECT MIN(ts), MAX(ts) FROM positions").fetchone()
        if lo is None:
            raise ValueError("the store is empty; run `floorpilot simulate` first")
        return lo, hi

    def entities(self) -> list[tuple[str, str]]:
        return self.db.execute("SELECT DISTINCT entity, kind FROM positions ORDER BY entity").fetchall()

    def tracks(self, start: float, end: float, kind: str | None = None) -> list[Track]:
        sql = "SELECT entity, kind, ts, x, y FROM positions WHERE ts >= ? AND ts < ?"
        args: list = [start, end]
        if kind:
            sql += " AND kind = ?"
            args.append(kind)
        rows = self.db.execute(sql + " ORDER BY entity, ts", args).fetchall()
        out: list[Track] = []
        i = 0
        while i < len(rows):
            j = i
            while j < len(rows) and rows[j][0] == rows[i][0]:
                j += 1
            block = np.array([r[2:] for r in rows[i:j]], dtype=float)
            out.append(Track(rows[i][0], rows[i][1], block[:, 0], block[:, 1], block[:, 2]))
            i = j
        return out
