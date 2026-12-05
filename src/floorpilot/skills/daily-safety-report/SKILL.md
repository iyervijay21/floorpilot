---
name: daily-safety-report
description: Safety summary of a shift or day - near misses, speeding, walkway intrusions and the worst spots on the floor - delivered as a PDF, optionally by email.
triggers: [report, summary, safety, daily, overview, kpi, kpis, pdf, email, send]
default_window: last shift
output: pdf
tools:
  - name: fleet_kpis
    args: {start: "{start}", end: "{end}"}
  - name: hotspots
    args: {start: "{start}", end: "{end}", top: 3}
  - name: near_misses
    args: {start: "{start}", end: "{end}"}
  - name: speed_violations
    args: {start: "{start}", end: "{end}"}
  - name: zone_intrusions
    args: {start: "{start}", end: "{end}"}
---
Write a one-page safety report for a warehouse shift lead.

Sections, in this order:
1. **Headline** - one sentence with the three counts: near misses, speed violations, walkway intrusions.
2. **Where** - the top hotspots with their zone and counts, and near misses by zone.
3. **Who** - forklifts involved most often in events.
4. **Fleet** - distance driven and moving share per forklift.
5. **Actions** - at most three concrete suggestions that follow from the numbers above (for example a speed bump or a crossing marking at a hotspot). Do not invent costs or dates.

Use only numbers that appear in the evidence. Times are UTC.
