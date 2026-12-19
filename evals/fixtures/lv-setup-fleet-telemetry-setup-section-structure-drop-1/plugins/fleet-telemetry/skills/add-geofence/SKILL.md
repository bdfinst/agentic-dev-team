---
name: add-geofence
description: Add a named geofence polygon with its test. Use when asked for a new geofence.
user-invocable: true
---

# Add Geofence

1. Add a new test for the polygon in `internal/geofence/check_test.go`.
2. Run `make test` and confirm the new case passes.
3. Run `make lint` and fix every finding.
