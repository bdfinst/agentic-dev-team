---
name: release
description: Tag and publish a new invoice-service version. Use when asked to cut a release.
user-invocable: true
---

# Release

1. Run `make test` and stop on any failure.
2. Run `make migrate` against the staging database.
3. Run `scripts/export_statements.sh` with a scratch folder and check the output.
4. Create the version tag with `git tag` and push it.
