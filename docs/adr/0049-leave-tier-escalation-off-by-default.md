# 49. Leave tier escalation off by default

Date: 2026-12-13

## Status

Accepted

## Context

`DEV_TEAM_TIER_ESCALATION` raises a dispatch's model tier when a deterministic signal fires. It is off by default. This ADR decides whether that changes.

This extends the escalation rules in the [ADR 0026 amendment (2026-12-12)](0026-adopt-native-model-effort-agent-frontmatter-retire-the-band-resolver.md#amendment-2026-12-12). Two instruments exist: the `/code-review` benchmark (`cli.py --escalation-arm off|on`, then `--report-only`) and `plugins/dev-team/scripts/tier_report.py`, which reads `.claude/metrics/model-tiers.jsonl`.

The first live runs of the benchmark found four harness defects, all fixed before the measurement below:

- The dispatch sent a bare `/code-review`. That resolves to Claude Code's built-in review, not the plugin's agent roster, so no agent dispatch could escalate. The harness now sends `/dev-team:code-review`.
- A review that reported an agent's `issues` as a count or tally crashed the finding parser. The parser now recovers those findings from `topFindings`.
- The change-history signals count commits in the 90 days before now, and the review directory was a plain copy with no git. A historical case could never fire `churn` or `fix-churn`. `escalate_tier.py` now reads `DEV_TEAM_TIER_CLOCK` as a fixed now, and the harness builds the review directory as a sparse shared clone and sets that clock to its HEAD commit date.
- The review payload's `escalations` field is not a reliable record: bug 1 raised 9 of 12 agents in a dispatch whose report listed none. The harness now saves the dispatch's own tier log to `model-tiers.jsonl` in the results directory.

`signal_preflight.py` runs the real signals over a case's recognized source files with no model spend.

## Measurement

The raw tables are in [`docs/experiments/tier-escalation-benchmark.md`](../experiments/tier-escalation-benchmark.md).

BugsJS Express, bugs 1, 4, 5, 10, 14, 16, 19, 23, 26, 27, one worker per arm, buggy and fixed revisions reviewed per case. Bugs 16, 19, 23, 26, and 27 touch no recognized source files and were skipped in both arms.

| Arm | Scored cases | Catch rate | Fixed-revision false-positive rate | Cost |
| --- | --- | --- | --- | --- |
| off | 5 | 4/5 (80%) | 5/5 (100%) | $17.53 |
| on | 5 | 4/5 (80%) | 5/5 (100%) | $15.66 |

- Two cases differ: bug 1 (hit off, miss on) and bug 4 (miss off, hit on). Catch rate and false-positive rate are equal. With five cases and run-to-run variance in both directions, neither difference is evidence.
- The preflight, over source files only, finds a signal on 2 of 27 Express cases as of the buggy commit (bug 1: `churn` and `fix-churn`; bug 14: `churn`) and none on the live clock. An earlier preflight that counted every fix file found 22 of 27; a changelog (`History.md`) that every commit touches caused that, and the review never examines it. The 22 is not reproducible from the shipped preflight, which filters to source files.
- One dispatch of bug 1 with escalation on logged both signals firing for 12 of 12 agents, and 9 of 12 agents were raised to opus: the haiku agents by two tiers, the sonnet agents by one. Its cost was $2.92 against $2.44 and $4.11 for the sweep's two bug 1 runs, so the cost of raising is not separable from run-to-run variance at this size.
- `tier_report.py` reports build-side dispatches only, and no `/build` run with escalation on exists on this machine. Fire rate, escalated-attempt pass rate, and added cost for `/build` are unmeasured.

Change-risk signals, over the 8,438 tracked files of this repository and the last 90 days: 77 files (0.9%) trip at least one of `churn`, `fix-churn`, and `owned-path`, 14 trip two (`churn` and `fix-churn`), and none trip all three. This repository has no CODEOWNERS file, so `owned-path` never fires here. The preflight ran the history and path signals over the 27 Express cases: `churn` fired on 2, `fix-churn` on 1, and `owned-path` and `security-path` on none. `large-change` reads a diff summary that the preflight does not supply, and the signals that read the dispatch itself (input size, verification, attempts) need a live dispatch, so the fire rates of those are unmeasured. The count above covers `churn`, `fix-churn` and `owned-path` only.

## Decision

Leave `DEV_TEAM_TIER_ESCALATION` off by default.

The benchmark shows no benefit and no harm, and it cannot show either. BugsJS Express offers two cases (bugs 1 and 14) where a signal fires on the files a reviewer examines, as of the buggy commit and never on the live clock, so five scored cases per arm test almost nothing about escalation.

Do not change how the change-risk signals combine in this ADR. A file that trips `churn`, `fix-churn`, and `owned-path` can today raise a dispatch three tiers. `churn` and `fix-churn` co-fire on every file that trips two (14 of 14), and on bug 1 they raised haiku agents two tiers to opus, so the three are not independent evidence. Capping them at one tier combined is a follow-up recorded on #2685, which stays open for it.

Revisit with cases whose source files carry recent change history, from a dataset other than BugsJS Express, and with a `/build` run with escalation on so `tier_report.py` has a log.

## Consequences

- No behavior change for users. Escalation stays opt-in.
- The harness now measures the plugin's review, and its dispatches can fire the change signals. Earlier numbers from this harness, if any exist, came from the built-in review.
- The decision rests on absence of evidence. A follow-up needs a case source with enough firing cases, found with `signal_preflight.py` before any spend.
- On the fixed side, the review repository's HEAD is the fix commit, so the reviewer can read its message, and the pinned clock counts it as history. This is the revision under review. The false-positive figures carry that caveat.
- `DEV_TEAM_TIER_CLOCK` is a shipped seam used only by the benchmark. Unset, it changes nothing.
- Capping the change-risk signals at one tier combined is not decided or implemented here. It needs its own change and test, tracked on #2685.
