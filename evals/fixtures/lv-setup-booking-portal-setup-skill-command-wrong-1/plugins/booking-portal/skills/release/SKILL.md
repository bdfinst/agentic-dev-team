---
name: release
description: Build and tag a release of the portal. Use when asked to ship a version.
user-invocable: true
---

# Release

1. Run `npm run lint:all` and stop on any error.
2. Run `npm run build` and stop on any error.
3. Create the version tag with `git tag` and push it.
