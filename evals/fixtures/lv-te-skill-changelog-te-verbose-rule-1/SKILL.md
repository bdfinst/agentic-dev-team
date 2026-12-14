---
name: changelog
description: Draft a changelog entry from merged pull requests. Use when preparing a release.
---

# Changelog

Draft one changelog entry per release from the merged pull requests.

## Steps

1. Run `git log --merges --since=<last-tag> --format=%s`.
2. Group the subjects by type: feature, fix, docs, other.
3. Write one line per change, in the past tense.
4. Link each line to its pull request.
5. Save the entry to `CHANGELOG.md` under the next version heading.

## Rules

- Start each line with a verb.
- Keep each line under 100 characters, because the changelog is read in a terminal and in release emails, where long lines wrap badly, and shorter lines force the writer to name the user-visible change and leave out the implementation details.
- Omit internal refactors.
- List breaking changes first.
- Do not invent changes the log does not show.

## Output

- Return the entry as a Markdown block.
- Return the skipped pull requests below the block.
