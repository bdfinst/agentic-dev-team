---
name: add-geofence
description: Add a named geofence polygon with its test. Use when asked for a new geofence.
user-invocable: true
---

# Add Geofence

1. Add the polygon points to a new table entry in `internal/geofence/check_test.go`.
2. Run `make test` and confirm the new case passes.
3. Run `make lint` and fix every finding.
