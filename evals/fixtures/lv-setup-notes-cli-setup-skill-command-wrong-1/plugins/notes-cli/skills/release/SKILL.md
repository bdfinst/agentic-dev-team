---
name: release
description: Build and tag a release of the CLI. Use when asked to ship a version.
user-invocable: true
---

# Release

1. Run `make lint-all` and stop on any warning.
2. Run `make build` and check the binary size.
3. Run `scripts/install.sh` on a scratch HOME to check the install.
4. Create the version tag with `git tag` and push it.
