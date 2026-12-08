# Refute pass (`--deep`)

`SKILL.md` step 5d loads this file under `--deep` only. Without `--deep`, nothing in this file runs, and no `verdict`, `refuted`, or `deep` key is written to the aggregate or the report.

The pass sends each `error` and `warning` issue to its own `finding-verifier` dispatch. A REFUTED issue leaves `totals`, `overall`, the fix loop, and the `.pr-review-passed` gate. It stays in `agents[].issues` and is listed in `refuted[]` with the quoted line that refutes it. A CONFIRMED or PLAUSIBLE issue stays and carries its verdict. A verifier with no valid output after one retry leaves its issue in place as `UNVERIFIED`. Decision record: [ADR 0048](../../../../../docs/adr/0048-refuted-findings-leave-the-review-score.md).

The scripts make every deterministic decision: which issues go to a verifier, whether an output is valid, and how the verdicts change the score. Do not make those decisions yourself. `source_files.py` is the shared helper that resolves the repo root and reads each issue's file for `validate_verdict.py` and `refute_pass.py`; you never run it.

## Round and files

Each pass is round `<n>`: `1` for the initial panel, then one more for each step 6a fix-loop re-aggregation. Keep the round's files in `.claude/memory/refute-pass/round-<n>/`:

| File | Content |
| --- | --- |
| `aggregate.json` | The step 5 aggregate this round (after steps 5a to 5c) |
| `prior-refuted.json` | The previous round's `refuted[]`. Write it only for round 2 and later |
| `outputs/<id>.txt` | The last raw reply of the verifier for issue `<id>` |
| `applied.json` | The result of `refute_pass.py apply` |

`<id>` is `<agentName>.<index in that agent's issues>`.

Run the scripts as `python3 "${CLAUDE_PLUGIN_ROOT}/skills/code-review/scripts/<name>.py"`.

## Procedure

1. **Select.** Run `refute_pass.py select --aggregate <aggregate.json> [--prior-refuted <prior-refuted.json>]`. It prints `{"selected": [...], "carried": [...], "waves": [[ids]]}`:
   - `selected` is every `error` or `warning` issue that needs a verdict. Each entry has `id`, `agentName`, `file`, `line`, `severity`, and `message`.
   - `carried` is the ids that match a refutation from an earlier round. They are not verified again.
   - `waves` splits the selected ids into dispatch waves of at most `DEV_TEAM_MAX_PARALLEL_REVIEW_AGENTS` (default 10). Do not split them again.

   Exit 2 means an input cannot be trusted. Print `Refute pass skipped: <stderr text>`, keep the step 5 aggregate unchanged (every issue stays scored), and continue to step 6.

2. **Announce.** Print `Refute pass: verifying <n> issues in <w> waves (<c> carried from earlier rounds).` with `<n>` the number of selected ids, `<w>` the number of waves, and `<c>` the number of carried ids.

3. **Dispatch.** Dispatch each wave in order, one `finding-verifier` per id, as parallel subagents in one message per wave. Wait for a wave to finish before the next. Pass each verifier the finding fields from `selected`, plus `suggestedFix` from the aggregate when the lens gave one, the finding's file, and the diff for that file. Save each reply, unchanged, to `outputs/<id>.txt`. After each wave print `Refute pass: wave <i> of <w> done (<k> issues).`

4. **Validate and retry.** For each reply, run `validate_verdict.py --file <file> --line <line> < outputs/<id>.txt`. It prints `{"valid", "verdict", "evidence", "failureScenario", "reason", "error"}`. An invalid or missing output is retried once: dispatch that verifier again and save the new reply over the old one. If the second reply is also invalid, or no reply came, leave the last reply (or no file) as it is. `apply` marks that issue `UNVERIFIED`. An issue with no `file` or no `line` has nothing to check against, so skip this command for it; `apply` still validates it.

5. **Apply.** Run `refute_pass.py apply --aggregate <aggregate.json> --outputs <outputs dir> [--prior-refuted <prior-refuted.json>]` and save its output as `applied.json`. `apply` reads each file and checks each verdict again, so a verdict reaches the score only through this command.
   - REFUTED (valid): the issue gets `verdict: "REFUTED"` and an entry in `refuted[]`.
   - CONFIRMED or PLAUSIBLE (valid): the issue gets that `verdict`.
   - Missing or invalid output: the issue gets `verdict: "UNVERIFIED"` and stays in `totals`.
   - Carried: handled as REFUTED with the earlier evidence.
   - `totals` drops one per REFUTED issue, `overall` and `summary` are recomputed, and `deep: {verified, refuted, unverified, carried}` is added. `summary` ends with `Deep: <v> verified, <r> refuted, <u> unverified.`
   - Exit 2 means an input cannot be trusted. Handle it as in step 1.

6. **Replace.** `applied.json` replaces the step 5 aggregate for steps 6 to 9. If step 6a already recorded an escalation (round cap, iteration limit, or same issues persist), set `overall: "fail"` again after `apply`, so a re-run cannot mask it. Steps 6, 7, and 9 read only this aggregate.

## Fix-loop rounds

Each step 6a round that re-aggregates runs this procedure again with round `<n>` raised by one. Set `--prior-refuted` to the previous round's `refuted[]`. New `error` and `warning` issues are verified. An issue that matches an earlier refutation carries, and `apply` keeps it in `refuted[]`. `refuted[]` accumulates: it also keeps earlier entries that no current issue matches, unchanged and uncounted.

A REFUTED issue is not actionable, so it does not start a fix-loop iteration and does not count as a new finding in the round ledger.

## Report

Under `--json`, the printed object holds the same `verdict`, `refuted`, and `deep` fields as `applied.json`. In prose, step 7 tags each `error` and `warning` line with its verdict and adds the `## Refuted` section. Field and section formats: [`output-format.md`](../output-format.md).

An issue that is not REFUTED still counts, even when its verdict is `UNVERIFIED`. The report tells the reader how to score a refuted issue: re-run without `--deep`.
