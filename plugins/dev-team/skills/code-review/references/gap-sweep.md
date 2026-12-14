# Gap sweep (`--deep`)

`SKILL.md` step 5d loads this file under `--deep`, in round 1 only, before the refute pass. Without `--deep`, nothing in this file runs, and no `gapSweep` key or `source` label is written to the aggregate or the report.

The sweep sends the panel's findings to one extra lens dispatch. That dispatch reports only defects the panel did not report, at most 8. The panel already reviewed the change, so the sweep looks first at what a first pass tends to miss: code that moved and dropped a guard, a lock scope that shrank, a config default that flipped, and a setup step with no matching teardown in a test.

`gap_sweep.py` makes every deterministic decision: the prompt text, which reply issues to keep, the count limit, and the new totals. Do not make those decisions yourself. You dispatch the lens and save its reply.

A sweep issue is an ordinary issue of the correctness lens. It is verified by the refute pass, and step 6 and step 6a treat it like any other issue of that lens. Sweep issues carry `source: "gap-sweep"` so the report can attribute them.

Run the script as `python3 "${CLAUDE_PLUGIN_ROOT}/skills/code-review/scripts/gap_sweep.py"`. `<run-id>` is the step 6a `RUN_ID`. Compute it with that step's command.

## Procedure

1. **Prepare.** Delete `.claude/memory/refute-pass/<run-id>/round-1/` and create it again. Write the step 5 aggregate (after steps 5a to 5c) to `round-1/aggregate.json`. When step 4's focus payload had `included: true`, write its `prompt` to `round-1/focus-prompt.txt`. Otherwise write no focus file.

2. **Prompt.** Run `gap_sweep.py prompt` as below. Omit `--focus-prompt` when you wrote no focus file. The script prints the prompt text. It lists every panel finding, adds the focus list when you pass one, and states what to report.

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/skills/code-review/scripts/gap_sweep.py" prompt --aggregate .claude/memory/refute-pass/<run-id>/round-1/aggregate.json [--focus-prompt .claude/memory/refute-pass/<run-id>/round-1/focus-prompt.txt]
   ```

   Exit 2 means an input cannot be trusted. Print `Gap sweep skipped: <stderr text>`. Write `<stderr text>` to `round-1/gap-sweep-skipped.txt` with the Write tool, so step 7 can report the skip. Leave `round-1/aggregate.json` as it is, and continue with the refute pass.

3. **Dispatch.** Dispatch `correctness-review` as one subagent. Tier dispatch: [tier-dispatch-protocol.md](../../../knowledge/tier-dispatch-protocol.md). Send the prompt text from step 2, then the file list and the diff that step 4 gave this lens. Do not add the focus list again, because the prompt already holds it. Save the reply, unchanged, with the Write tool to `round-1/gap-sweep.txt`.

   The sweep is dispatched once per run, with at most two dispatches per run: the second only as the retry in step 4. A hung subagent counts as no reply: detect it as [`knowledge/long-run-waiting.md`](../../../knowledge/long-run-waiting.md#detecting-a-hung-subagent) describes. Save only the reply of the attempt you are waiting for. Discard a reply that arrives from a superseded attempt (a hung subagent you already retried): do not write it.

4. **Validate and retry.** Run the command below on `round-1/gap-sweep.txt`.

   ```bash
   sh "${CLAUDE_PLUGIN_ROOT}/hooks/py.sh" "${CLAUDE_PLUGIN_ROOT}/skills/code-review/scripts/validate_review_output.py" --agent correctness-review --file .claude/memory/refute-pass/<run-id>/round-1/gap-sweep.txt
   ```

   When the exit code is 1, or when no reply came, dispatch the same prompt once more and save the new reply over the old one. Tier dispatch: [tier-dispatch-protocol.md](../../../knowledge/tier-dispatch-protocol.md), "Retry after a validator failure". This is at most one retry. A second invalid or missing reply is not retried. Leave the last reply (or no file) as it is, and the next step reports the sweep as failed.

5. **Fold.** Run `gap_sweep.py fold` as below. Write its output over `round-1/aggregate.json` with the Write tool.

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/skills/code-review/scripts/gap_sweep.py" fold --aggregate .claude/memory/refute-pass/<run-id>/round-1/aggregate.json --reply .claude/memory/refute-pass/<run-id>/round-1/gap-sweep.txt
   ```

   The script adds `gapSweep: {status, findings, dropped}` and one sentence to `summary`. The `status` is one of:
   - `ok`: it kept 1 to 8 new `error` or `warning` issues, appended them to the `correctness-review` entry with `source: "gap-sweep"`, and raised `totals` and `overall`.
   - `empty`: the reply held no new issue. Nothing else changed.
   - `failed`: the reply was missing or invalid. The panel result stands, and nothing else changed.

   A reply issue is dropped when it is not an `error` or `warning`, has no `file` or integer `line`, or repeats a panel finding, or sits within 3 lines of a panel issue (a refuted one too) or of an issue the sweep already kept. A kept issue holds only the lens contract fields. The script removes any `verdict` and any `A08.review-manipulation` category from it. Only the script writes `source` and `verdict`: `fold` also removes any `source` or `verdict` a lens put on a panel issue or `topFindings` entry, on every status, and labels only the issues it keeps. When the sweep is skipped, `fold` does not run, and the refute pass removes the same fields because the aggregate has no `gapSweep` with status `ok`.

   Exit 2 means an input cannot be trusted. Handle it as in step 2: write nothing to `round-1/aggregate.json`, and record the skip in `round-1/gap-sweep-skipped.txt`.

6. **Hand over.** `round-1/aggregate.json` is the aggregate the refute pass reads. Continue with [`refute-pass.md`](refute-pass.md).

## Later rounds and the report

Step 6a rounds do not run the sweep. A step 6a re-aggregation is built from re-dispatched lens replies, so its issues carry no `source` and it has no `gapSweep`. Step 7 takes `gapSweep` and the `## Gap sweep` section from `round-1/applied.json`, or from `round-1/aggregate.json` when round 1's refute pass was skipped. When `round-1/gap-sweep-skipped.txt` exists, the sweep was skipped: step 7 reports `status: "skipped"` with that reason. Field and section formats: [`output-format.md`](../output-format.md).

The refute pass selects every kept sweep issue. The refute pass never selects an issue in the category `A08.review-manipulation`, so `gap_sweep.py` removes that category from sweep issues: it belongs to `security-review`.
