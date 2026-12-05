"""MCP server exposing the floor analytics as read-only tools.

    floorpilot-mcp --db floor.db

Any MCP client (Claude Desktop, an IDE, FloorPilot's own agents) can ask the
same questions. Times are ISO-8601 strings in UTC.
"""
from __future__ import annotations

import argparse
import json
import os

from mcp.server.fastmcp import FastMCP

from . import tools as T

DB = os.environ.get("FLOORPILOT_DB", "floor.db")
mcp = FastMCP("floorpilot")


@mcp.tool()
def current_time() -> str:
    """Warehouse clock: time of the latest position received, plus the range of stored data. Call this before resolving words like 'yesterday'."""
    return json.dumps(T.current_time(DB))


@mcp.tool()
def list_zones() -> str:
    """Zones of the floor with their kind, forklift speed limit (m/s), whether forklifts are allowed, and polygon (metres)."""
    return json.dumps(T.list_zones(DB))


@mcp.tool()
def list_entities() -> str:
    """Tracked forklifts and people."""
    return json.dumps(T.list_entities(DB))


@mcp.tool()
def fleet_kpis(start: str, end: str) -> str:
    """Headline safety and usage numbers for [start, end): near misses, speed violations, walkway intrusions, distance driven, per-forklift usage."""
    return json.dumps(T.fleet_kpis(DB, start, end))


@mcp.tool()
def speed_violations(start: str, end: str, zone: str | None = None, entity: str | None = None) -> str:
    """Forklift runs above the zone speed limit for 3 s or more. Optional zone or forklift filter."""
    return json.dumps(T.speed_violations(DB, start, end, zone, entity))


@mcp.tool()
def near_misses(start: str, end: str, zone: str | None = None, entity: str | None = None) -> str:
    """Moments a moving forklift came within 2 m of a person. Optional zone or entity (forklift or person) filter."""
    return json.dumps(T.near_misses(DB, start, end, zone, entity))


@mcp.tool()
def zone_intrusions(start: str, end: str, entity: str | None = None) -> str:
    """Forklifts inside zones closed to forklifts (the pedestrian walkway)."""
    return json.dumps(T.zone_intrusions(DB, start, end, entity))


@mcp.tool()
def zone_activity(start: str, end: str, zone: str) -> str:
    """Seconds and visits per entity inside one zone."""
    return json.dumps(T.zone_activity(DB, start, end, zone))


@mcp.tool()
def trip_times(start: str, end: str, from_zone: str = "Dock", to_zone: str = "Aisle A") -> str:
    """Forklift travel times from leaving one zone to entering another: count, median, p90, max seconds."""
    return json.dumps(T.trip_times(DB, start, end, from_zone, to_zone))


@mcp.tool()
def hotspots(start: str, end: str, top: int = 5) -> str:
    """5 m grid cells with the most near misses and speed violations."""
    return json.dumps(T.hotspots(DB, start, end, top))


def main() -> None:
    global DB
    parser = argparse.ArgumentParser(description="FloorPilot MCP server (stdio)")
    parser.add_argument("--db", default=DB)
    DB = parser.parse_args().db
    mcp.run()


if __name__ == "__main__":
    main()
