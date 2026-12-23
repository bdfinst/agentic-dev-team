# 50. Adopt vet-pair as the review engine in place of the roster

Date: 2026-12-23

## Status

Accepted

## Context

`dev-team:code-review` runs a roster of lens agents. Each eligible lens reads the diff on its own. Up to 15 lenses run for one review. About 70% of the roster's tokens go to sonnet and haiku.

`/vet` is a companion plugin. It sends the diff to one opus reviewer that carries the knowledge cards for the changed code. `DEV_TEAM_REVIEW_ENGINE=vet` already lets `/vet` open the PR gate.

The goal is review results equal to the roster's, with lower token use. An evaluation compared the two on BugDetectionBench (BDB). BDB has 60 cases. Each case is a real pull request with one human review comment that names a defect. A review catches a case when a finding is in the same file and within 10 lines of that comment. Each arm ran 60 cases with 3 trials, which is 180 trials.

The pass rule was fixed before the runs and was not changed afterward. An arm passes when it catches at least the baseline's cases at a cost per review that is no higher than the baseline's. The exit code of `scripts/vet_compare.py` is the verdict. A paired bootstrap interval is reported beside it and does not change the verdict.

The arms:

- `roster-whole` runs every eligible lens and merges the findings. It is the baseline.
- `vet` is one opus reviewer. `vet-split` is the same reviewer, split by partition.
- `vet-verified` adds one opus verifier for each error or warning finding.
- `vet-focused` adds a sonnet reviewer for the naming and structure cards, then verifies.
- `vet-pair` runs two independent opus reviewers. Reviewer B uses a hunk-by-hunk framing. A finding is agreed when both reviewers raise one in the same file within 3 lines. Only the findings that one reviewer raised alone go to a verifier.

## Measurement

The `vet-pair` run. All four arms ran in one pass over the same 60 cases.

| Arm | Catches (of 60) | Total cost (180 trials) | Cost per review | Tokens per review |
| --- | --- | --- | --- | --- |
| `roster-whole` | 57 | $136.22 | $0.757 | 514,864 |
| `vet-pair` | 54 | $69.49 | $0.386 | 193,124 (0.38x) |
| `vet-split` | 49 | $21.30 | $0.117 | 71,902 (0.14x) |
| `vet` | 48 | $24.31 | $0.134 | 72,222 (0.14x) |

Paired bootstrap, `vet-pair` minus `roster-whole`:

- Pass rate: -5.3 points, interval [-13.1, +1.9]. The interval contains zero.
- Cost per review: -$0.3707, interval [-$0.3977, -$0.3430]. The interval excludes zero.
- Tokens per review: -321,739, interval [-335,768, -307,547]. The interval excludes zero.

The earlier three-way run used a different roster baseline (51 catches in 57 compared cases):

| Arm | Catches | Cost per review | Tokens per review |
| --- | --- | --- | --- |
| `roster-whole` | 51 | $0.7410 | 510,105 |
| `vet-focused` | 47 | $0.3697 | 172,007 (0.34x) |
| `vet-verified` | 46 | $0.3073 | 145,144 (0.28x) |

Findings from the runs:

- Every vet arm failed the pass rule. `vet-pair` is the closest, with 3 fewer catches than the roster.
- Only `vet-pair` has a pass-rate interval that contains zero. The intervals for `vet` (-13.1 points) and `vet-split` (-11.4 points) exclude zero.
- A second independent reviewer recovered more catches than a verifier or a sonnet naming reviewer. `vet` caught 48 cases and `vet-pair` caught 54, for $0.25 more per review.
- `vet-pair` uses 1.33x the roster's opus tokens. The saving comes from dropping the roster's sonnet and haiku runs.
- The roster's own repeat run varies by about 3 cases. The `vet-pair` gap is also 3 cases. One run of `vet-pair` cannot separate the two.
- Harness errors in 180 trials: `vet-pair` had 1 tool violation. The roster had 1 CLI error and 7 tool violations.
- Which cases `vet-pair` missed was not analyzed.
- One benchmark was used. BDB comments favor correctness, naming and structure. The set may not test the `security` and `arch` lenses well. Those two lenses cost $0.15 and $0.13 per trial and caught no case that another lens missed.
- The run artifacts are local and are not committed.

## Decision

Replace the roster with `vet-pair` as the review engine behind `/dev-team:code-review` and the PR gate.

The pass rule failed. This ADR accepts a gap of about 3 catches in 57 for a review that costs 51% as much and uses 0.38x the tokens. The gap is inside the measured run-to-run variation, and the interval contains zero.

Make the change in stages:

1. Build the two-reviewer mode in `/vet`. It must follow the harness arm: two independent opus reviewers, agreement within 3 lines, and verification of the disputed findings only.
2. Measure before the default changes. Run `vet-pair` again to measure its run-to-run variation. Find the cases that `vet-pair` missed and the roster caught.
3. Change the default only when the variation run keeps `vet-pair` within the roster's own run-to-run variation. Otherwise keep the roster as the default and record the result here.
4. Keep the roster as an opt-in engine. Do not delete the lens agents.

Do not apply this decision to the `system` partition. The `vet-pair` arm reviews only the changed-code partition, and the roster also runs its arch, doc and domain lenses. A review that needs those lenses stays on the roster until the system partition has its own measurement.

## Consequences

- A review costs about half as much and uses about 0.38x the tokens. All the tokens are opus.
- Some defects that the roster catches are missed. The count is about 3 in 57 on BDB. The variation run decides whether this is noise.
- The `security` and `arch` lenses no longer run on the default path. BDB gives no evidence that this loses catches. It also gives little evidence that it does not.
- The PR gate and its dispatch ledger must accept a `vet-pair` review. The gate today checks the roster or the `vet` partition reviewers.
- The evaluation harness arm and the product mode are two code paths. They must stay equal, or the harness stops measuring what ships.
- The decision rests on one benchmark and one run per arm. A second benchmark would test it better.
