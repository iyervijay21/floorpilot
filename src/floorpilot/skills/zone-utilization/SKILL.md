---
name: zone-utilization
description: How busy a zone is - time spent and visits by forklifts and people - plus forklift travel times to it.
triggers: [utilization, utilisation, busy, busiest, congestion, traffic, how long, time spent, trip, trips, travel, activity, occupancy]
default_window: last shift
default_zone: Main aisle
output: markdown
tools:
  - name: zone_activity
    args: {start: "{start}", end: "{end}", zone: "{zone}"}
  - name: trip_times
    args: {start: "{start}", end: "{end}", from_zone: Dock, to_zone: "{zone}"}
  - name: fleet_kpis
    args: {start: "{start}", end: "{end}"}
---
Write a short utilization note for an operations planner.

- Forklift and people time in the zone, in minutes, and the busiest entities.
- Travel times from the dock to the zone (median and p90), when there were trips.
- One line on whether people and forklifts share the zone heavily, which is a safety signal.
