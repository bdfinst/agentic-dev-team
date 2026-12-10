# Lens-validation pilot

The pilot ran three lenses (correctness-review, security-review and naming-review) on the existing fixtures, 3 trials per arm per case, on 2026-12-09. It checks the harness, the grading and the cost model. It does not check the decision rule: 4–11 cases per lens is too few to decide a lens.

## Run artifacts

- `evals/lens-validation/runs/20261209T200906Z-correctness-review-opus-high-66c9.json`
- `evals/lens-validation/runs/20261209T200908Z-security-review-opus-high-365c.json`
- `evals/lens-validation/runs/20261209T200910Z-naming-review-sonnet-high-d151.json`

The approval records for the three estimates are in `evals/lens-validation/approvals/`. The estimates were posted on #2545.

## Harness and grading

- Harness errors: 0 in all 210 trials. There were no timeouts, CLI errors, tool violations, parse failures or judge errors.
- `scripts/lens_roster_decide.py --runs evals/lens-validation/runs` exits 1, as expected: security-review is `ambiguous` on 4 finding cases.
- The grading separates the arms. On naming-review's cases the lens passed 23 of 24 trials; B-generalist passed 8 and B-correctness passed 9.

| Lens | Corpus | Decision (pilot only) | Unique catches | Unique catch rate (95% interval) | False-positive rate | Stronger baseline false-positive rate |
| --- | --- | --- | --- | --- | --- | --- |
| correctness-review | 8 finding / 3 clean | run-occasionally | 2 | 25.0% (7.1%–59.1%) | 33.3% | 33.3% (B-generalist) |
| naming-review | 5 finding / 3 clean | keep | 4 | 80.0% (37.6%–96.4%) | 0.0% | 33.3% (B-correctness) |
| security-review | 4 finding / 4 clean | ambiguous | 0 | 0.0% (0.0%–49.0%) | 50.0% | 75.0% (B-generalist) |

These decisions are not roster decisions. Slice 8 makes those on the full corpus.

## Cost

The trials ran on a Claude subscription, not on API credit. The costs below are the cost the Claude CLI reports for each trial: what the same tokens cost at API prices.

| Lens | Trials | Estimated | Measured | Measured / estimated | Measured per trial |
| --- | --- | --- | --- | --- | --- |
| correctness-review | 66 | $53.03 | $3.63 | 0.07 | $0.055 |
| security-review | 72 | $57.94 | $7.52 | 0.13 | $0.104 |
| naming-review | 72 | $48.01 | $4.64 | 0.10 | $0.065 |
| Total | 210 | $158.98 | $15.79 | 0.10 | $0.075 |

The estimate is about 10 times too high. The measured cost is not within 2 times of the estimate, but it is lower, not higher. The size model prices each trial at the cost of a full review, and it does not account for prompt caching across the trials of one case.

## Projected full-sweep cost

The full sweep runs 23 lenses on 80 finding and 20 clean cases each, 3 trials per arm. 22 lenses run 3 arms. correctness-review runs 2. That is 20,400 trials.

| Basis | Per trial | Projected cost |
| --- | --- | --- |
| Measured, lowest lens | $0.055 | $1,120 |
| Measured, pilot mean | $0.075 | $1,530 |
| Measured, highest lens | $0.104 | $2,120 |
| Current estimator | about $0.76 | about $15,400 |

Extension rounds for ambiguous lenses (Slice 8, up to 200 cases per lens) add to this.

## Go/no-go

The proposed criteria in the plan are:

- **Go**: no open harness or grading defect, measured cost within 2 times its estimate, and the human accepts the projected full-sweep cost.
- **Re-scope** (fewer lenses or a smaller corpus): the projection is too high.
- **Stop**: the grading cannot separate the arms.

Results:

- No harness or grading defect is open.
- The cost criterion fails, but in the low direction. The estimator over-prices by about 10 times.
- The projection, about $1,500 at API prices, needs the human's acceptance.

Recommendation: **go**. The per-trial costs measured here now price the sweep: `scripts/lens_trial_costs.py` writes them to `evals/lens-validation/trial-costs.json`.

Decision: **go**, in three batches, recorded on [#2545](https://github.com/bdfinst/agentic-dev-team/issues/2545) on 2026-12-09.
