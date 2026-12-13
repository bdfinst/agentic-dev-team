# 49. Leave tier escalation off by default

Date: 2026-12-13

## Status

Accepted

## Context

`DEV_TEAM_TIER_ESCALATION` raises a dispatch's model tier when a deterministic signal fires. It is off by default. This ADR decides whether that changes.

Two instruments exist: the `/code-review` benchmark (`cli.py --escalation-arm off|on`, then `--report-only`) and `plugins/dev-team/scripts/tier_report.py`, which reads `.claude/metrics/model-tiers.jsonl`.

The first live run of the benchmark found two harness defects, both fixed before the measurement below:

- The dispatch sent a bare `/code-review`. That resolves to Claude Code's built-in review, not the plugin's agent roster, so no agent dispatch could escalate. The harness now sends `/dev-team:code-review`.
- A review that reported an agent's `issues` as a count or tally crashed the finding parser. The parser now recovers those findings from `topFindings`.

## Measurement

BugsJS Express, bugs 1, 3, 4, 5, 10, 11, 12, 13, 14, 15, one worker per arm, buggy and fixed revisions reviewed per case. Bugs 11, 12, and 13 touch no recognized source files and were skipped in both arms.

| Arm | Scored cases | Catch rate | Fixed-revision false-positive rate | Cost |
| --- | --- | --- | --- | --- |
| off | 6 | 4/6 (67%) | 5/6 (83%) | $20.49 |
| on | 7 | 5/7 (71%) | 5/7 (71%) | $31.25 |

- Bug 15 scored only in the on arm (the off arm returned unparseable JSON). On the six paired cases the catch rate is identical, 4/6 in each arm, and the same bugs (3 and 4) were missed.
- The false-positive rate differs on one case (bug 1) of six.
- The on arm cost $10.76 more. Most of it is bug 10 ($3.52 off, $7.09 on) and the extra bug 15 ($5.05). The `escalations` field of every on-arm review payload is empty: no signal fired and no dispatch was raised, so this cost difference is run-to-run variance, not an escalation cost.
- The per-signal fire-rate table in the report is empty for the same reason.
- No build-side data exists: no `model-tiers.jsonl` was found on this machine, so `tier_report.py` has nothing to report. Fire rate, escalated-attempt pass rate, and added cost for `/build` are unmeasured.

Change-risk signals, over the 8,438 tracked files of this repository and the last 90 days: 77 files (0.9%) trip at least one of `churn`, `fix-churn`, and `owned-path`, 14 trip two (`churn` and `fix-churn`), and none trip all three. This repository has no CODEOWNERS file, so `owned-path` never fires here.

## Decision

Leave `DEV_TEAM_TIER_ESCALATION` off by default.

The benchmark shows no benefit: the paired catch rate is equal and no tier was raised in the on arm. Ten cases with six scored is too small, and the signals did not fire, so the run can neither support nor rule out a benefit on files that trip them.

Cap the change-risk signals at one tier combined. A file that trips `churn`, `fix-churn`, and `owned-path` can today raise a dispatch three tiers. `churn` and `fix-churn` co-fire on every file that trips two (14 of 14), so the three are not independent evidence. The cap is not implemented by this ADR.

Revisit when a benchmark case set whose files trip a signal, or a `/build` run with escalation on, yields numbers.

## Consequences

- No behavior change for users. Escalation stays opt-in.
- The harness now measures the plugin's review. Earlier benchmark numbers from this harness, if any exist, came from the built-in review.
- The decision rests on absence of evidence. A follow-up needs cases chosen so that at least one signal fires, and a `/build` run with escalation on so `tier_report.py` has a log.
- The one-tier cap needs its own change and test.
