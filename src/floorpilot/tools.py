"""The tools agents use, as plain functions over a position database.

Times cross this boundary as ISO-8601 strings in UTC, so the same calls work
in-process (`LocalTools`) and over MCP (`MCPTools`, through mcp_server.py).
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from contextlib import AsyncExitStack
from datetime import datetime, timezone
from typing import Any

from . import analytics as A
from .layout import FLOOR, ZONES
from .store import Store

PACKAGE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # so the server imports this copy


def iso(ts: float) -> str:
    return datetime.fromtimestamp(round(ts), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(text: str) -> float:
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(timezone.utc).timestamp()


def _isoify(events: list[dict]) -> list[dict]:
    for e in events:
        for key in ("time", "start", "end"):
            if key in e:
                e[key] = iso(e[key])
    return events


def _filter(events: list[dict], zone: str | None, entity: str | None) -> list[dict]:
    if zone:
        events = [e for e in events if e.get("zone", "").lower() == zone.lower()]
    if entity:
        events = [e for e in events if entity.upper() in (e.get("entity"), e.get("forklift"), e.get("person"))]
    return events


# ---------- plain functions: (db, ...) -> JSON-able ----------

def current_time(db: str) -> dict:
    """The warehouse clock: time of the latest position received, and the data range."""
    lo, hi = Store(db).time_range()
    return {"now": iso(hi), "data_from": iso(lo), "data_to": iso(hi)}


def list_zones(db: str) -> dict:
    return {"floor_m": list(FLOOR), "zones": [
        {"name": z.name, "kind": z.kind, "speed_limit": z.speed_limit, "forklifts_allowed": z.forklifts_allowed,
         "polygon": [list(p) for p in z.polygon]} for z in ZONES]}


def list_entities(db: str) -> list[dict]:
    return [{"entity": e, "kind": k} for e, k in Store(db).entities()]


def fleet_kpis(db: str, start: str, end: str) -> dict:
    return A.fleet_kpis(Store(db), parse_iso(start), parse_iso(end))


def speed_violations(db: str, start: str, end: str, zone: str | None = None, entity: str | None = None) -> list[dict]:
    return _isoify(_filter(A.speed_violations(Store(db), parse_iso(start), parse_iso(end)), zone, entity))


def near_misses(db: str, start: str, end: str, zone: str | None = None, entity: str | None = None) -> list[dict]:
    return _isoify(_filter(A.near_misses(Store(db), parse_iso(start), parse_iso(end)), zone, entity))


def zone_intrusions(db: str, start: str, end: str, entity: str | None = None) -> list[dict]:
    return _isoify(_filter(A.zone_intrusions(Store(db), parse_iso(start), parse_iso(end)), None, entity))


def zone_activity(db: str, start: str, end: str, zone: str) -> dict:
    return A.zone_activity(Store(db), parse_iso(start), parse_iso(end), zone)


def trip_times(db: str, start: str, end: str, from_zone: str = "Dock", to_zone: str = "Aisle A") -> dict:
    return A.trip_times(Store(db), parse_iso(start), parse_iso(end), from_zone, to_zone)


def hotspots(db: str, start: str, end: str, top: int = 5) -> list[dict]:
    return A.hotspots(Store(db), parse_iso(start), parse_iso(end), top=top)


FUNCTIONS = {f.__name__: f for f in (current_time, list_zones, list_entities, fleet_kpis, speed_violations,
                                     near_misses, zone_intrusions, zone_activity, trip_times, hotspots)}


# ---------- toolboxes ----------

class LocalTools:
    """Calls the functions in-process. Records every call for the run log."""

    def __init__(self, db: str):
        self.db = db
        self.calls: list[dict[str, Any]] = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def call(self, name: str, args: dict[str, Any] | None = None) -> Any:
        args = args or {}
        self.calls.append({"tool": name, "args": args})
        return await asyncio.to_thread(FUNCTIONS[name], self.db, **args)


class MCPTools(LocalTools):
    """Same interface; every call goes through the FloorPilot MCP server over stdio."""

    async def __aenter__(self) -> "MCPTools":
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        self._stack = AsyncExitStack()
        read, write = await self._stack.enter_async_context(stdio_client(StdioServerParameters(
            command=sys.executable, args=["-m", "floorpilot.mcp_server", "--db", self.db],
            env={**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, [PACKAGE_ROOT, os.environ.get("PYTHONPATH")]))})))
        self.session = await self._stack.enter_async_context(ClientSession(read, write))
        await self.session.initialize()
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._stack.aclose()

    async def list_tools(self) -> list[str]:
        return [t.name for t in (await self.session.list_tools()).tools]

    async def call(self, name: str, args: dict[str, Any] | None = None) -> Any:
        args = args or {}
        self.calls.append({"tool": name, "args": args})
        result = await self.session.call_tool(name, args)
        if result.isError:
            raise RuntimeError(f"{name} failed: {result.content}")
        return json.loads(result.content[0].text)
