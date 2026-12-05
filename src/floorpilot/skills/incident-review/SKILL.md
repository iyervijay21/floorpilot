---
name: incident-review
description: Reconstructs what happened around near misses, speeding or walkway intrusions in a zone or for one forklift or person, as a timeline.
triggers: [incident, incidents, near miss, near misses, happened, investigate, review, why, collision, close call, timeline, intrusion, intrusions, speeding]
default_window: last shift
output: markdown
tools:
  - name: near_misses
    args: {start: "{start}", end: "{end}", zone: "{zone}", entity: "{entity}"}
  - name: speed_violations
    args: {start: "{start}", end: "{end}", zone: "{zone}", entity: "{entity}"}
  - name: zone_intrusions
    args: {start: "{start}", end: "{end}", entity: "{entity}"}
---
Write an incident review for a safety officer.

- Open with the scope (window, zone or entity asked about) and the event counts.
- Then a timeline: one bullet per event, earliest first, with UTC time, forklift, person or zone, distance or speed against the limit.
  Show at most 12 events and say how many were left out.
- Close with a short **Pattern** paragraph: repeat offenders, repeated places, or speeding that coincides with near misses.

Only state what the evidence shows. Do not guess at causes the data cannot show (fatigue, intent).
