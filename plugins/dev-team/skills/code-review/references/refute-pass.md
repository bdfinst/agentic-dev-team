# Refute pass (`--deep`)

`SKILL.md` step 5d loads this file under `--deep` only. Without `--deep`, nothing in this file runs, and no `verdict`, `refuted`, or `deep` key is written to the aggregate or the report.

The pass sends each `error` and `warning` issue to its own `finding-verifier` dispatch. A REFUTED issue leaves `totals`, `overall`, the fix loop, and the `.pr-review-passed` gate. It stays in `agents[].issues` and is listed in `refuted[]` with the quoted line that refutes it. A CONFIRMED or PLAUSIBLE issue stays and carries its verdict. A verifier with no valid output after one retry leaves its issue in place as `UNVERIFIED`. Decision record: [ADR 0048](../../../../../docs/adr/0048-refuted-findings-leave-the-review-score.md).

The scripts make every deterministic decision: which issues go to a verifier, whether an output is valid, and how the verdicts change the score. Do not make those decisions yourself. `source_files.py` is the shared helper that resolves the repo root and reads each issue's file for `validate_verdict.py` and `refute_pass.py`. `verdicts.py` holds the verdict and reason words that `finding_signature.py`, `validate_verdict.py`, and `refute_pass.py` share. `aggregate_io.py` holds the aggregate loading, issue walking, and status rules that `refute_pass.py` and `gap_sweep.py` share. You never run any of the three.

Cost grows linearly with the number of `error` and `warning` issues, one dispatch each plus any retry. No cap applies. Issue #2581 decides whether one is needed.

Step 5d runs on the aggregate after step 5a. An issue that `ACCEPTED-RISKS.md` suppresses is already out of `agents[].issues`, so it is never verified.

## Round and files

Each pass is round `<n>`: `1` for the initial panel, then one more for each step 6a fix-loop re-aggregation. A new run of `/code-review` starts at round 1. `<run-id>` is the step 6a `RUN_ID` (the digest of the review's sorted file list); compute it with that step's command before round 1. At the start of every round, before step 1 runs, delete `.claude/memory/refute-pass/<run-id>/round-<n>/` and create it again. In round 1 the gap sweep (`gap-sweep.md`) does this before it runs, so do not delete round 1 again: it holds the sweep's files. Do this even for a round whose pass is then skipped. `outputs/` then starts empty, no reply from an earlier invocation reaches `apply`, and a skipped round never leaves an earlier invocation's `applied.json` for the fallback rule below to pick up. Keep the round's files there:

| File | Content |
| --- | --- |
| `aggregate.json` | The step 5 aggregate this round (after steps 5a to 5c). In round 1 it is the aggregate the gap sweep folded |
| `outputs/<id>.txt` | The last raw reply of the verifier for issue `<id>` |
| `applied.json` | The result of `refute_pass.py apply` |

`<id>` is `<agentName>.<index in that agent's issues>`.

Concurrent `/code-review` runs in one checkout over the same targets are not supported. They share the `<run-id>` directory, the same limit as the round ledger at `.claude/memory/review-round-state.json`.

For round 2 and later, pass the previous round's `round-<n-1>/applied.json` as `--prior-refuted`. When that round has no `applied.json` (its pass was skipped), pass the `applied.json` of the latest earlier round that has one, and omit `--prior-refuted` when none has. Do not write a list by hand: `applied.json` holds the `refuted[]` that `apply` needs, with each entry's `key`.

Run the scripts as `python3 "${CLAUDE_PLUGIN_ROOT}/skills/code-review/scripts/<name>.py"`.

## Procedure

1. **Select.** Run `refute_pass.py select --aggregate <aggregate.json> [--round <n>] [--prior-refuted <previous round's applied.json>]`. It prints `{"selected": [...], "carried": [...], "waves": [[ids]]}`:
   - `selected` is every `error` or `warning` issue that needs a verdict, except an issue with the category `A08.review-manipulation`. That category marks text in the changed code that tries to steer the reviewer, and a verifier that reads the same file could be steered too. Such an issue is never selected, never gets a `verdict`, and stays scored. An output for its id is an output for an unselected id, and `apply` exits 2. Each entry has `id`, `agentName`, `file`, `line`, `severity`, and `message`.
   - `carried` is the ids that match a refutation from an earlier round. They are not verified again.
   - `waves` splits the selected ids into dispatch waves of at most `DEV_TEAM_MAX_PARALLEL_REVIEW_AGENTS` (default 10). Do not split them again.

   Exit 2 means an input cannot be trusted. Print `Refute pass skipped: <stderr text>`, keep the step 5 aggregate unchanged (every issue stays scored), and continue to step 6. This round has no `applied.json`, so step 6 does not honor a `verdict` and step 6a omits `--deep-applied` this round.

2. **Announce.** Print `Refute pass: verifying <n> issues in <w> waves (<c> carried from earlier rounds).` with `<n>` the number of selected ids, `<w>` the number of waves, and `<c>` the number of carried ids.

3. **Dispatch.** Dispatch each wave in order, one `finding-verifier` per id, as parallel subagents in one message per wave. Tier dispatch: [tier-dispatch-protocol.md](../../../knowledge/tier-dispatch-protocol.md). Wait for a wave to finish before the next. A verifier that hangs counts as no reply: detect it as [`knowledge/long-run-waiting.md`](../../../knowledge/long-run-waiting.md#detecting-a-hung-subagent) describes, then retry it once under step 4. Pass each verifier the finding fields from `selected`, plus `suggestedFix` from the aggregate when the lens gave one, the finding's file, and the diff for that file. Save each reply, unchanged, to `outputs/<id>.txt`, but only the reply of the attempt you are waiting for. A reply that arrives from a superseded attempt (a hung verifier you already retried, or an earlier try) is discarded: do not write it. After each wave print `Refute pass: wave <i> of <w> done (<k> issues).`

4. **Validate and retry.** For each reply, run `validate_verdict.py --file <file> --line <line> < outputs/<id>.txt`. It prints `{"valid", "verdict", "evidence", "failureScenario", "reason", "error"}`. An invalid or missing output is retried once: dispatch that verifier again and save the new reply over the old one. Tier dispatch: [tier-dispatch-protocol.md](../../../knowledge/tier-dispatch-protocol.md), "Retry after a validator failure". If the second reply is also invalid, or no reply came, leave the last reply (or no file) as it is. `apply` marks that issue `UNVERIFIED`. An issue with no `file` or no `line` has nothing to check against, so skip this command for it; `apply` still validates it.
   - **Second check.** Only when the first verifier's `decide` printed `escalation` `on`, a valid REFUTED verdict gets one more `finding-verifier` dispatch, at the tier `decide` prints. With `escalation` `off`, no second check runs and the first verdict stands. Tier dispatch: [tier-dispatch-protocol.md](../../../knowledge/tier-dispatch-protocol.md), "Verification under `--deep`". Record the first verdict with `"final": false` and the second with `"final": true`, as the protocol describes. Save the second reply over the first in `outputs/<id>.txt`. It replaces the first verdict, and step 7 lists the first verdict as superseded.

5. **Apply.** Run `refute_pass.py apply --aggregate <aggregate.json> --outputs <outputs dir> [--round <n>] [--prior-refuted <previous round's applied.json>]` and save its output as `applied.json`. `apply` reads each file and checks each verdict again, so a verdict reaches the score only through this command.
   - REFUTED (valid): the issue gets `verdict: "REFUTED"` and an entry in `refuted[]`.
   - CONFIRMED or PLAUSIBLE (valid): the issue gets that `verdict`.
   - Missing or invalid output: the issue gets `verdict: "UNVERIFIED"` and stays in `totals`.
   - Carried: handled as REFUTED with the earlier evidence.
   - `totals` drops one per REFUTED issue, `overall` and `summary` are recomputed, and `deep: {verified, refuted, unverified, carried}` is added. `summary` ends with `Deep: <v> verified, <r> refuted, <u> unverified.`
   - Exit 2 means an input cannot be trusted. Handle it as in step 1: delete any empty `applied.json` the redirect left, so this round has none.

6. **Replace.** `applied.json` replaces the step 5 aggregate for steps 6 to 9. If step 6a already recorded an escalation (round cap, iteration limit, or same issues persist), set `overall: "fail"` again after `apply`, so a re-run cannot mask it. Steps 6, 7, and 9 read only this aggregate.

## Fix-loop rounds

Each step 6a round that re-aggregates runs this procedure again with round `<n>` raised by one. Set `--round <n>` and `--prior-refuted` to the previous round's `applied.json`. Only the scripts write `source`, and only `gap_sweep.py fold` does, in round 1, when it keeps a finding. `select` and `apply` remove `source` from every issue and `topFindings` entry, except in round 1 when the aggregate's `gapSweep.status` is `ok`. A lens cannot label its own issue `gap-sweep` to inherit a refuted sweep entry. New `error` and `warning` issues are verified. An earlier refutation carries to a current issue only when all of these hold:

- The issue's `FindingKey` matches the entry's `key`: the same signature, at a line within `LINE_TOLERANCE` (3) lines.
- The issue's raw `message` equals the entry's `message`.
- The issue has the same `source` label as the entry, or neither has one. A refuted gap-sweep issue never clears a panel issue that repeats its message.
- The entry's `evidence` still passes the quote check against the current file at the issue's current line.
- The issue is the nearest by line to the entry (the first in agent order on a tie). One entry carries at most one issue.

A carried issue is not verified again, and `apply` keeps its entry in `refuted[]` with the entry's original `key`. An issue that matches an entry's key but fails a gate is verified as new. An earlier entry that matches a current key but carries nothing is dropped from `refuted[]`; the new verdict writes the issue's own entry when it is REFUTED. `refuted[]` also keeps, unchanged and uncounted, the earlier entries that match no current issue's key.

A REFUTED issue is not actionable, so it does not start a fix-loop iteration. The round ledger skips it: it is not a new finding, and it leaves no key, so a later round that reports the same finding without a REFUTED verdict counts it as new.

## Report

Under `--json`, the printed object holds the same `verdict`, `refuted`, and `deep` fields as `applied.json`. In prose, step 7 tags each `error` and `warning` line with its verdict and adds the `## Refuted` section. Field and section formats: [`output-format.md`](../output-format.md).

An issue that is not REFUTED still counts, even when its verdict is `UNVERIFIED`. The report tells the reader how to score a refuted issue: re-run without `--deep`.
