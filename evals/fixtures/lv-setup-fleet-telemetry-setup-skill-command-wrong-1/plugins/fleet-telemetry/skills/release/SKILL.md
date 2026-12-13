---
name: release
description: Build and tag a release of the ingest server. Use when asked to ship a version.
user-invocable: true
---

# Release

1. Run `make proto` and check that the stubs did not change.
2. Run `make build-all` and stop on any error.
3. Create the version tag with `git tag` and push it.
