---
name: release
description: Build, document and tag a release of the library. Use when asked to ship a version.
user-invocable: true
---

# Release

1. Run `npm run lint` and stop on any error.
2. Run `npm run build` and stop on any error.
3. Run `npm run docs:all` and check the output for warnings.
4. Create the version tag with `git tag` and push it.
