"""The agent crew: Router -> Analyst -> Writer -> Checker.

- Router picks a skill for the question (keyword triggers; the LLM only breaks ties).
- Analyst reads the warehouse clock, resolves the time window, zone and entity,
  and runs the skill's tools. Everything it collects is the evidence.
- Writer turns the evidence into the answer, following the skill's instructions:
  with an LLM when one is configured, otherwise with a deterministic template.
- Checker refuses any number in the answer that is not in the evidence. A
  rejected LLM answer is replaced by the template answer, never shipped.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .layout import ZONES
from .llm import LLM
from .skills import Skill, load_skills
from .timeparse import parse_window
from .tools import iso, parse_iso

DEFAULT_SKILL = "daily-safety-report"
ENTITY = re.compile(r"\b((?:FL|P)-\d{2})\b", re.I)


# ---------- Router ----------

class Router:
    def __init__(self, skills: dict[str, Skill], llm: LLM | None = None):
        self.skills, self.llm = skills, llm

    def route(self, question: str) -> str:
        scores = {name: s.score(question) for name, s in self.skills.items()}
        best = max(scores.values())
        top = [n for n, sc in scores.items() if sc == best]
        if best > 0 and len(top) == 1:
            return top[0]
        if self.llm:
            menu = "\n".join(f"- {s.name}: {s.description}" for s in self.skills.values())
            reply, _ = self.llm.complete_json("Pick the skill that answers the question. Reply {\"skill\": name}.",
                                              f"Skills:\n{menu}\n\nQuestion: {question}")
            if reply.get("skill") in self.skills:
                return reply["skill"]
        return top[0] if best > 0 else DEFAULT_SKILL


# ---------- Analyst ----------

@dataclass
class Scope:
    start: str
    end: str
    label: str
    zone: str | None = None
    entity: str | None = None


def find_zone(question: str) -> str | None:
    q = question.lower()
    for z in sorted(ZONES, key=lambda z: -len(z.name)):
        if re.search(rf"\b{re.escape(z.name.lower())}\b", q):
            return z.name
    return None


def fill(args: dict, scope: Scope) -> dict:
    """Substitute {start} {end} {zone} {entity}; drop arguments whose value is unknown."""
    values = {"start": scope.start, "end": scope.end, "zone": scope.zone, "entity": scope.entity}
    out = {}
    for key, value in (args or {}).items():
        if isinstance(value, str) and (m := re.fullmatch(r"\{(\w+)\}", value)):
            if values.get(m.group(1)) is None:
                continue
            value = values[m.group(1)]
        out[key] = value
    return out


class Analyst:
    def __init__(self, tools):
        self.tools = tools

    async def scope(self, question: str, skill: Skill) -> Scope:
        clock = await self.tools.call("current_time")
        now = datetime.fromisoformat(clock["now"].replace("Z", "+00:00"))
        start, end, label = parse_window(question, now, default=skill.default_window)
        entity = ENTITY.search(question)
        return Scope(iso(start.timestamp()), iso(end.timestamp()), label,
                     zone=find_zone(question) or skill.default_zone,
                     entity=entity.group(1).upper() if entity else None)

    async def gather(self, question: str, skill: Skill) -> tuple[Scope, dict[str, Any]]:
        scope = await self.scope(question, skill)
        evidence: dict[str, Any] = {}
        for spec in skill.tools:
            evidence[spec["name"]] = await self.tools.call(spec["name"], fill(spec.get("args", {}), scope))
        return scope, evidence


# ---------- Writer ----------

def hhmm(ts: str) -> str:
    return ts[11:16]


def _window(scope: Scope) -> str:
    return f"{scope.start[:10]} {hhmm(scope.start)} to {scope.end[:10]} {hhmm(scope.end)} UTC ({scope.label})"


def write_daily_safety_report(scope: Scope, ev: dict) -> str:
    k, spots = ev["fleet_kpis"], ev["hotspots"]
    lines = [f"# Safety report - {scope.label}", "", f"_Window: {_window(scope)}_", "",
             "## Headline", "",
             f"{k['near_misses']} near misses, {k['speed_violations']} speed violations and "
             f"{k['walkway_intrusions']} walkway intrusions across {k['forklifts']} forklifts and {k['people']} people.",
             "", "## Where", ""]
    for s in spots:
        lines.append(f"- {s['zone']} around ({s['x']}, {s['y']}) m: {s['near_misses']} near misses, "
                     f"{s['speed_violations']} speed violations")
    if k["near_misses_by_zone"]:
        lines += ["", "Near misses by zone: " + ", ".join(f"{z} {n}" for z, n in k["near_misses_by_zone"].items()) + "."]
    involved = Counter(e["forklift"] for e in ev["near_misses"]) + Counter(e["entity"] for e in ev["speed_violations"]) \
        + Counter(e["entity"] for e in ev["zone_intrusions"])
    lines += ["", "## Who", ""]
    for fl, n in sorted(involved.items(), key=lambda kv: (-kv[1], kv[0])):
        lines.append(f"- {fl}: {n} events")
    lines += ["", "## Fleet", "", f"{k['distance_km']} km driven in total.", ""]
    for fl, p in k["per_forklift"].items():
        lines.append(f"- {fl}: {p['distance_km']} km, moving {round(p['moving_share'] * 100, 1)}% of the time, "
                     f"top speed {p['max_speed']} m/s")
    lines += ["", "## Actions", ""]
    crossing = next((s for s in spots if s["near_misses"] and s["zone"] != "Walkway"), None)
    if crossing:
        lines.append(f"- Mark a pedestrian crossing and add a stop line in {crossing['zone']} "
                     f"around ({crossing['x']}, {crossing['y']}) m.")
    if k["walkway_intrusions"]:
        lines.append(f"- Put a physical barrier at the walkway: forklifts entered it {k['walkway_intrusions']} times.")
    if involved:
        worst, n = max(involved.items(), key=lambda kv: kv[1])
        lines.append(f"- Review driving with the driver of {worst} ({n} events).")
    return "\n".join(lines) + "\n"


def write_incident_review(scope: Scope, ev: dict) -> str:
    nm, sv, zi = ev["near_misses"], ev["speed_violations"], ev["zone_intrusions"]
    subject = " / ".join(x for x in (scope.zone, scope.entity) if x) or "whole floor"
    events = [(e["time"], f"near miss: {e['forklift']} and {e['person']} at {e['min_distance']} m, "
                          f"forklift at {e['forklift_speed']} m/s ({e['zone']})") for e in nm]
    events += [(e["start"], f"speeding: {e['entity']} at {e['max_speed']} m/s in {e['zone']} "
                            f"(limit {e['limit']} m/s)") for e in sv]
    events += [(e["start"], f"walkway intrusion: {e['entity']} for {e['seconds']} s") for e in zi]
    events.sort()
    shown = events[:12]
    lines = [f"# Incident review - {subject}", "", f"_Window: {_window(scope)}_", "",
             f"{len(nm)} near misses, {len(sv)} speed violations, {len(zi)} walkway intrusions.", "",
             "## Timeline", ""]
    lines += [f"- {hhmm(t)} - {text}" for t, text in shown] or ["- No events in this window."]
    if len(events) > len(shown):
        lines.append(f"- ... {len(events) - len(shown)} more events not shown.")
    lines += ["", "## Pattern", ""]
    offenders = Counter(e["forklift"] for e in nm) + Counter(e["entity"] for e in sv) + Counter(e["entity"] for e in zi)
    if offenders:
        fl, n = offenders.most_common(1)[0]
        lines.append(f"{fl} is involved in {n} of the {len(events)} events.")
    fast_near = [e for e in nm if any(abs(parse_iso(e["time"]) - parse_iso(v["start"])) < 30
                                      and v["entity"] == e["forklift"] for v in sv)]
    if fast_near:
        lines.append(f"{len(fast_near)} near misses happened within 30 s of the same forklift speeding.")
    if not offenders:
        lines.append("Nothing to report.")
    return "\n".join(lines) + "\n"


def write_zone_utilization(scope: Scope, ev: dict) -> str:
    act, trips = ev["zone_activity"], ev["trip_times"]
    fl_min, p_min = round(act["forklift_seconds"] / 60, 1), round(act["person_seconds"] / 60, 1)
    lines = [f"# Zone utilization - {act['zone']}", "", f"_Window: {_window(scope)}_", "",
             f"Forklifts spent {fl_min} min and people {p_min} min in {act['zone']}.", "", "## Busiest", ""]
    busiest = sorted(act["entities"].items(), key=lambda kv: -kv[1]["seconds"])[:5]
    lines += [f"- {e}: {round(d['seconds'] / 60, 1)} min over {d['visits']} visits" for e, d in busiest]
    lines += ["", "## Travel from the dock", ""]
    if trips["trips"]:
        lines.append(f"{trips['trips']} trips; median {trips['median_seconds']} s, p90 {trips['p90_seconds']} s, "
                     f"slowest {trips['max_seconds']} s.")
    else:
        lines.append(f"No forklift trips from {trips['from']} to {trips['to']} in this window.")
    if fl_min and p_min:
        share = round(min(fl_min, p_min) / max(fl_min, p_min) * 100, 1)
        lines += ["", f"Shared use: the smaller of the two is {share}% of the larger, "
                      + ("so people and forklifts mix heavily here." if share > 25 else "so mixing is limited.")]
    return "\n".join(lines) + "\n"


TEMPLATES = {"daily-safety-report": write_daily_safety_report, "incident-review": write_incident_review,
             "zone-utilization": write_zone_utilization}


class Writer:
    def __init__(self, llm: LLM | None = None):
        self.llm = llm

    def template(self, skill: Skill, scope: Scope, evidence: dict) -> str:
        return TEMPLATES[skill.name](scope, evidence)

    def write(self, question: str, skill: Skill, scope: Scope, evidence: dict) -> tuple[str, str]:
        """Return (markdown, how) where how is 'llm' or 'template'."""
        if not self.llm:
            return self.template(skill, scope, evidence), "template"
        system = (skill.instructions + "\n\nWrite GitHub markdown. Every number you write must appear in the "
                  "evidence (rounding and percentages of shares are fine). Reply {\"markdown\": \"...\"}.")
        user = f"Question: {question}\nWindow: {_window(scope)}\n\nEvidence:\n{json.dumps(evidence, indent=1)[:60000]}"
        reply, _ = self.llm.complete_json(system, user)
        return reply.get("markdown", ""), "llm"


# ---------- Checker ----------

STRIP = [r"\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}:\d{2}Z)?", r"\b\d{1,2}:\d{2}\b", r"\b(?:FL|P)-\d{2}\b",
         r"^#+ ", r"\bp90\b", r"^\s*\d+\.\s"]
NUMBER = re.compile(r"(?<![\w.])-?\d+(?:\.\d+)?")
CONSTANTS = {0.0, 1.0, 2.0, 3.0, 12.0, 30.0}   # 2 m near-miss distance, 3 s violations, 12 shown, 30 s window


def evidence_numbers(evidence: Any, question: str = "") -> set[float]:
    found: set[float] = set(CONSTANTS) | {float(n) for n in NUMBER.findall(question)}

    def walk(v: Any, key: str = "") -> None:
        if isinstance(v, bool):
            return
        if isinstance(v, (int, float)):
            found.add(float(v))
            if 0 <= v <= 1:
                found.add(v * 100)
            if "seconds" in key:
                found.add(v / 60)
        elif isinstance(v, str):
            for pattern in STRIP[:3]:
                v = re.sub(pattern, " ", v)
            found.update(float(n) for n in NUMBER.findall(v))
        elif isinstance(v, dict):
            found.add(float(len(v)))
            for k, x in v.items():
                walk(x, str(k))
        elif isinstance(v, list):
            found.add(float(len(v)))
            for x in v:
                walk(x, key)

    walk(evidence)
    return found


@dataclass
class CheckResult:
    ok: bool
    numbers_checked: int
    unsupported: list[str] = field(default_factory=list)


def check(markdown: str, evidence: Any, question: str = "", extra: set[float] | None = None) -> CheckResult:
    allowed = evidence_numbers(evidence, question) | (extra or set())
    text = markdown
    for pattern in STRIP:
        text = re.sub(pattern, " ", text, flags=re.M)
    numbers = NUMBER.findall(text)
    bad = []
    for n in numbers:
        decimals = len(n.split(".")[1]) if "." in n else 0
        value = float(n)
        if not any(abs(round(a, decimals) - value) < 1e-9 for a in allowed):
            bad.append(n)
    return CheckResult(ok=not bad, numbers_checked=len(numbers), unsupported=bad)


def derived_numbers(skill: Skill, evidence: dict) -> set[float]:
    """Numbers the templates compute from the evidence (sums of counts, differences)."""
    out: set[float] = set()
    if skill.name == "daily-safety-report":
        c = Counter(e["forklift"] for e in evidence["near_misses"]) + Counter(e["entity"] for e in evidence["speed_violations"]) \
            + Counter(e["entity"] for e in evidence["zone_intrusions"])
        out |= {float(v) for v in c.values()}
    if skill.name == "incident-review":
        nm, sv, zi = evidence["near_misses"], evidence["speed_violations"], evidence["zone_intrusions"]
        total = len(nm) + len(sv) + len(zi)
        c = Counter(e["forklift"] for e in nm) + Counter(e["entity"] for e in sv) + Counter(e["entity"] for e in zi)
        out |= {float(total), float(max(total - 12, 0))} | {float(v) for v in c.values()}
        out |= {float(n) for n in range(len(nm) + 1)}   # near misses close to speeding is a subset count
    if skill.name == "zone-utilization":
        act = evidence["zone_activity"]
        a, b = act["forklift_seconds"] / 60, act["person_seconds"] / 60
        if a and b:
            out.add(round(round(min(a, b), 1) / round(max(a, b), 1) * 100, 1))
    return out


# ---------- the crew ----------

@dataclass
class Answer:
    question: str
    skill: str
    scope: Scope
    markdown: str
    evidence: dict
    tool_calls: list[dict]
    written_by: str
    check: CheckResult
    rejected_draft: str | None = None
    files: list[str] = field(default_factory=list)


class Crew:
    def __init__(self, tools, llm: LLM | None = None, skills: dict[str, Skill] | None = None):
        self.tools, self.llm = tools, llm
        self.skills = skills or load_skills()
        self.router, self.analyst, self.writer = Router(self.skills, llm), Analyst(tools), Writer(llm)

    async def ask(self, question: str) -> Answer:
        skill = self.skills[self.router.route(question)]
        scope, evidence = await self.analyst.gather(question, skill)
        markdown, how = self.writer.write(question, skill, scope, evidence)
        extra = derived_numbers(skill, evidence)
        result, rejected = check(markdown, evidence, question, extra), None
        if not result.ok and how == "llm":
            rejected, markdown, how = markdown, self.writer.template(skill, scope, evidence), "template (llm draft rejected)"
            result = check(markdown, evidence, question, extra)
        return Answer(question, skill.name, scope, markdown, evidence, list(self.tools.calls), how, result, rejected)
