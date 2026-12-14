---
name: release
description: Build and tag a release of the app. Use when asked to ship a version.
user-invocable: true
---

# Release

1. Run `npm run typecheck` and stop on any error.
2. Run `npm run test:ci` and stop on any failure.
3. Run `npm run build` and stop on any error.
4. Create the version tag with `git tag` and push it.
