# Tier-escalation benchmark, 2026-12-13

Evidence for [ADR 0049](../adr/0049-leave-tier-escalation-off-by-default.md). Dataset: BugsJS Express. The sweep ran one worker per arm, buggy and fixed revisions per case, with
`python3 evals/code-review-benchmark/cli.py --dataset bugsjs --project Express --bug-ids 1,4,14,16,19,23,26,27,5,10 --escalation-arm <off|on> --max-cost-usd 45 --workers 1`.

## Sweep, per case

Bugs 16, 19, 23, 26, and 27 touch no recognized source files and were skipped in both arms at no cost.

| Bug | Off: caught, cost | On: caught, cost |
| --- | --- | --- |
| 1 | yes, $4.11 | no, $2.44 |
| 4 | no, $4.42 | yes, $2.21 |
| 5 | yes, $2.38 | yes, $1.92 |
| 10 | yes, $3.17 | yes, $3.53 |
| 14 | yes, $3.45 | yes, $5.56 |
| Total | 4 of 5, $17.53 | 4 of 5, $15.66 |

The fixed-revision false-positive rate is 5 of 5 in both arms.

## Signals per case

`python3 evals/code-review-benchmark/signal_preflight.py --dataset bugsjs --project Express` over the 27 Express cases, counting recognized source files only:

| Clock | Cases with a signal | Which |
| --- | --- | --- |
| Live (now) | 0 of 27 | none |
| As of the buggy commit | 2 of 27 | bug 1 (`churn`, `fix-churn`), bug 14 (`churn`) |

The preflight runs `churn`, `fix-churn`, `owned-path` and `security-path`; only `churn` (bugs 1 and 14) and `fix-churn` (bug 1) fired. `large-change` reads a diff summary the preflight does not supply, so it is unmeasured. The signals that read the dispatch itself (input size, verification, attempts) need a live dispatch and are unmeasured.

An earlier preflight that counted every fix file found 22 of 27 cases firing (not reproducible from the shipped preflight, which filters to source files), because `History.md` is touched by nearly every commit and trips `churn` and `fix-churn` alone. The review never examines it.

## One dispatch with escalation on (bug 1)

The dispatch's own tier log: 12 review agents, each with `churn` and `fix-churn` fired.

| Starts at | Agents | Dispatched at |
| --- | --- | --- |
| haiku | `concurrency-review`, `doc-review`, `js-fp-review`, `performance-review`, `spec-compliance-review` | opus |
| sonnet | `domain-review`, `naming-review`, `structure-review`, `test-review` | opus |
| opus | `arch-review`, `correctness-review`, `security-review` | opus (no change) |

The cost was $2.92, against $4.11 (off) and $2.44 (on) in the sweep's two runs of bug 1.

## Change-risk signals in this repository

Over 8,438 tracked files and the 90 days to 2026-12-13: 77 files (0.9%) trip at least one of `churn`, `fix-churn`, and `owned-path`; 14 trip two (`churn` and `fix-churn`); none trip all three. The repository has no CODEOWNERS file, so `owned-path` never fires. The count covers these three signals only; `large-change` and `security-path` are not in it.
