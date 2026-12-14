# 48. Refuted findings leave the review score

Date: 2026-12-08

## Status

Accepted

## Context

`/code-review --deep` sends each `error` and `warning` issue to its own `finding-verifier`, which tries to prove from the code that the issue cannot happen. The epic left one question open: when a verifier returns `REFUTED`, does that issue still count toward `totals`, `overall`, the fix loop, and the `.pr-review-passed` gate?

If it still counts, `--deep` filters nothing that matters: the status, the gate, and the fix loop stay the same, and a user pays for extra dispatches to read a longer report.

[Step 5a](../../plugins/dev-team/skills/code-review/SKILL.md) already removes issues that `ACCEPTED-RISKS.md` suppresses from scoring and the fix loop, and lists them in the report. A refuted issue can follow that precedent.

## Decision

A `REFUTED` issue does not count toward `totals`, `overall`, the fix loop, or the gate. It stays in `agents[].issues` with `verdict: "REFUTED"` and is listed in `refuted[]` with the verifier's evidence. The report ends with a `## Refuted` section that says how to score those issues: re-run without `--deep`.

- The unit is one issue in `agents[].issues`, not a merged `topFindings` entry. Refuting one issue never drops another agent's issue at the same `file:line`.
- A verdict reaches the score only through `refute_pass.py apply`, which checks it again with `validate_verdict.py`. A `REFUTED` verdict must quote a code line of at least 8 characters within 10 lines of the issue. A comment line does not count, nor does a line inside, or the line that opens, a multi-line docstring, `/* ... */`, or `<!-- ... -->` span. A verifier with no valid output after one retry leaves its issue in place as `UNVERIFIED`.
- An issue in the `A08.review-manipulation` category is never sent to a verifier and never refuted. That category marks text in the changed code that tries to steer the reviewer, and a verifier that reads the same file could be steered by it. The issue stays scored, and a verifier output for its id is rejected as an output for an unselected id.
- Step 9 needs no change. It writes the gate from `overall`, and `overall` is recomputed from the new `totals`. A dispatch failure still forces `overall: "fail"`.
- `agents[].status` stays as the lens returned it, before refutation.

## Consequences

- A wrong `REFUTED` hides a real issue from the status, the fix loop, and the gate. Four limits bound the harm:
  - The per-issue unit: a refutation removes one issue and no other.
  - The quote check: a refutation without a matching quoted line is rejected.
  - The report: every refuted issue is listed with its evidence and the re-run instruction.
  - A planned measurement: issue #2581, blocked on #2545, will measure the share of labeled true findings the pass marks REFUTED. The epic's decision rule keeps the pass only if that share is under 5%. Until #2581 lands, this limit is unmeasured.
- The quote check bounds fabrication, not planted text. It skips comment lines and lines inside multi-line comment or docstring spans, because a comment is the easiest text for a change to plant. A change can still plant a code line, such as a dead guard that never runs, and a verifier can quote it. The quote check cannot tell a planted guard from a real one. Only the report listing, the `A08.review-manipulation` exclusion when `security-review` flags the plant, and #2581 once it lands, limit that case.
- The quote check bounds fabrication, not misattribution. It proves the quoted line exists near the issue. It does not prove that the line refutes the issue. A verifier can quote a real line and draw the wrong conclusion from it. Only the report listing, and #2581 once it lands, catch that case.
- Evidence length is not capped. A cap would cut the verifier's reasoning, which is the part a reader needs to contest a refutation. The cost is a longer report when many issues are refuted.
- The word "refuted" names this removal only. An issue that `ACCEPTED-RISKS.md` removes stays "suppressed".
- Without `--deep` nothing changes: no `verdict`, `refuted`, or `deep` field is written, and every issue counts as before.
