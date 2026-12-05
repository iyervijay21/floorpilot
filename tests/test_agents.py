from datetime import datetime, timezone

import pytest

from floorpilot.agents import Crew, Router, check, fill, Scope
from floorpilot.llm import ScriptedLLM
from floorpilot.skills import load_skills
from floorpilot.timeparse import parse_window
from floorpilot.tools import LocalTools

NOW = datetime(2026, 12, 2, 9, 30, tzinfo=timezone.utc)


@pytest.mark.parametrize("text, start, end", [
    ("report for yesterday", "2026-12-01 00:00", "2026-12-02 00:00"),
    ("last shift please", "2026-12-02 06:00", "2026-12-02 09:30"),
    ("what happened on 2026-11-30", "2026-11-30 00:00", "2026-12-01 00:00"),
    ("the last 3 hours", "2026-12-02 06:30", "2026-12-02 09:30"),
])
def test_time_windows(text, start, end):
    s, e, _ = parse_window(text, NOW)
    assert s.strftime("%Y-%m-%d %H:%M") == start and e.strftime("%Y-%m-%d %H:%M") == end


def test_skills_load_with_their_tools():
    skills = load_skills()
    assert set(skills) == {"daily-safety-report", "incident-review", "zone-utilization"}
    assert all(s.tools and s.instructions for s in skills.values())


@pytest.mark.parametrize("question, skill", [
    ("Email me the safety report for yesterday", "daily-safety-report"),
    ("What happened in the walkway this morning?", "incident-review"),
    ("Review FL-02 near misses", "incident-review"),
    ("How busy was Aisle A in the last shift?", "zone-utilization"),
    ("hello", "daily-safety-report"),
])
def test_router(question, skill):
    assert Router(load_skills()).route(question) == skill


def test_llm_only_breaks_ties():
    llm = ScriptedLLM([{"skill": "zone-utilization"}])
    assert Router(load_skills(), llm).route("hmm?") == "zone-utilization"
    assert Router(load_skills(), ScriptedLLM([{"skill": "zone-utilization"}])).route("safety report") == "daily-safety-report"


def test_fill_drops_unknown_placeholders():
    scope = Scope("a", "b", "x", zone="Dock")
    assert fill({"start": "{start}", "zone": "{zone}", "entity": "{entity}", "top": 3}, scope) == \
        {"start": "a", "zone": "Dock", "top": 3}


def test_checker_rejects_a_number_not_in_the_evidence():
    evidence = {"fleet_kpis": {"near_misses": 7, "moving_share": 0.342, "distance_km": 16.02}}
    assert check("7 near misses, moving 34.2% of the time, 16.02 km.", evidence).ok
    result = check("7 near misses and 19 speed violations.", evidence)
    assert not result.ok and result.unsupported == ["19"]


async def test_offline_crew_answers_with_checked_numbers(floor_db):
    async with LocalTools(floor_db) as tools:
        answer = await Crew(tools).ask("Safety report for the last shift")
    assert answer.skill == "daily-safety-report" and answer.check.ok and answer.written_by == "template"
    assert [c["tool"] for c in answer.tool_calls][0] == "current_time"
    k = answer.evidence["fleet_kpis"]
    assert f"{k['near_misses']} near misses" in answer.markdown


async def test_llm_draft_with_an_invented_number_is_replaced(floor_db):
    llm = ScriptedLLM([{"markdown": "# Report\n\n4321 near misses happened."}])
    async with LocalTools(floor_db) as tools:
        answer = await Crew(tools, llm).ask("Safety report for the last shift")
    assert answer.written_by == "template (llm draft rejected)"
    assert "4321" in answer.rejected_draft and "4321" not in answer.markdown and answer.check.ok


async def test_llm_draft_with_evidence_numbers_is_kept(floor_db):
    async with LocalTools(floor_db) as tools:
        k = (await Crew(tools).ask("Safety report for the last shift")).evidence["fleet_kpis"]
    llm = ScriptedLLM([{"markdown": f"# Shift\n\n{k['near_misses']} near misses over {k['distance_km']} km."}])
    async with LocalTools(floor_db) as tools:
        answer = await Crew(tools, llm).ask("Safety report for the last shift")
    assert answer.written_by == "llm" and answer.check.ok
