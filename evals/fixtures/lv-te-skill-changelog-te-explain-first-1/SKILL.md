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

A changelog is read by people who did not write the code, so each line has to stand alone. A shared convention also keeps reviews short, because nobody has to relearn the local habits. With that background in mind, the rules below apply.

- Start each line with a verb.
- Keep each line under 100 characters.
- Omit internal refactors.
- List breaking changes first.
- Do not invent changes the log does not show.

## Output

- Return the entry as a Markdown block.
- Return the skipped pull requests below the block.
