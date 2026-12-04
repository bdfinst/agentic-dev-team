# Consolidation

Loaded by `SKILL.md` step 11. `validate_findings.py` has written `D/validated.json`: the accepted findings, the rejected entries, and the panel statuses. Consolidation records decisions in `D/merges.json`. It never edits `validated.json`.

Consolidation decides. It does not write findings.

The preview panel has one panelist, so a preview run has no overlap groups and no finding awaits completion. The rules below apply once more panelists run and the scripts list groups in `validated.json`. The shape of a `merges.json` entry can still change before then.

## When there is nothing to decide

When `validated.json` lists no overlap groups and no finding awaits completion, write no `merges.json`. A missing `merges.json` reads as no decisions. Go to the render step.

## Overlap groups

An overlap group is a set of findings from different panelists that share a category and cite overlapping text in one source. The scripts compute the groups. Do not compute them yourself.

Every overlap group gets one decision:

- A merge: add an entry to `merges` with `merged_from`, the ids of the findings that describe the same problem.
- A kept-separate decision: add an entry to `kept_separate` with the ids of the group and a reason. Use it when the findings share a quote but describe different problems.

An overlap group with no decision adds the flag `duplicates not reviewed` to the report.

### What a merge may do

A merge only names findings. It never writes new finding text. The render step picks the primary finding and combines the citations and raisers of every merged finding. A merge names at least two findings, and all of them belong to one group.

When unsure whether two findings describe the same problem, keep them separate and say why.

## Completions

Some findings await completion: an adapted `gherkin-quality-critic` finding arrives without some content fields. For each one, add an entry to `completions` that gives every content field of the finding as a completion. Change no citation.

## After consolidation

The render step re-checks every final finding. A finding that fails moves to Rejected findings. Do not wait for that step to catch a mistake.
