# Tier dispatch protocol

Read this file at every `/code-review` and `/build` dispatch site that points here. The agent's frontmatter `model:` is the starting tier. `escalate_tier.py` can raise it. You pass the tier the script prints and never choose a tier yourself. Decision record: [ADR 0026, amendment 2026-12-12](../../../docs/adr/0026-adopt-native-model-effort-agent-frontmatter-retire-the-band-resolver.md).

Run the script as `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/escalate_tier.py" <subcommand>`.

## One dispatch

1. **Run ID.** Run `start-run` once per review run, or once per step for `/build`. Save the ID it prints. `start-run` also removes evidence directories under `.claude/metrics/tier-evidence/` that no dispatch touched for 14 days. A later Bash call does not keep shell variables, so write the ID into each command.
2. **Collect.** Before each dispatch, run `collect` to write the evidence directory:

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/escalate_tier.py" collect --out <evidence-dir> --base <base> [--input-file <file>]... [--copy <name>=<path>]...
   ```

   - `<evidence-dir>` is `.claude/metrics/tier-evidence/<run-id>/<label>`. Use a new directory for each dispatch, so one dispatch never reads the evidence of another. `<label>` is the agent name, plus `-retry` or `-second-check` for a later dispatch of the same agent, plus the issue id for a verifier.
   - `<base>` is the diff base of the review: `HEAD` for auto-scope, `--path`, and `--all`; `<ref>...HEAD` for `--since <ref>`.
   - Pass each file of the agent's File scope as `--input-file`. `collect` writes the total size to `input.size`.
   - `collect` writes `numstat.txt` itself. On a retry, `--recorder-key <dispatch_key>` also writes `recorder.json` (see [Retry](#retry-after-a-validator-failure)). `--copy` copies a file you saved into the directory under the name `decide` reads: `validator.exit`, `verdict.json`, or `outputs/<n>.json`.
3. **Decide.**

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/escalate_tier.py" decide --run-id <run-id> --agent <agent> --skill <skill> --task-type <agent>:<skill> --dispatch-kind <kind> --scope-file <file>... --evidence-dir <evidence-dir> [--failed-attempt-tier <tier>]
   ```

   Take `<skill>` and `<kind>` from [Values per caller](#values-per-caller). `decide` reads its history by task type, so use the same `--task-type` value in step 5. An outcome recorded under another value never reaches `decide`.

   It prints one JSON object: `start_tier` (the frontmatter tier), `dispatch_tier` (the tier to use), `escalatable`, `mode` (`on` or `off`), `signals` (the signals that fired and took effect, as `{id, evidence}` objects), and `dispatch_key`. Pass `--failed-attempt-tier` only on a retry, and only when `escalatable` is `true` in the first attempt's output. Its value is the `dispatch_tier` of the attempt that failed.
4. **Dispatch.** Add the line `Tier dispatch key: <dispatch_key>` to the dispatch prompt, next to the scope marker. Make the Agent call with `model: <dispatch tier>` only when `dispatch_tier` differs from `start_tier`. When they are equal, pass no `model` and the frontmatter applies. The `<dispatch tier>` is the printed `dispatch_tier` value, never a tier name you wrote.
5. **Record the outcome.**

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/escalate_tier.py" record-outcome --run-id <run-id> --task-type <agent>:<skill> --tier <dispatch tier> --result <pass|fail>
   ```

   The result is `pass` when the reply is contract-valid and `fail` when it is invalid or missing.
6. **Keep the decision.** When `dispatch_tier` differs from `start_tier`, keep `start_tier`, `dispatch_tier`, and the signal ids (the `id` of each `signals` object) for the report. The report names every escalation as an `escalations` entry with the keys `agentName`, `startTier`, `dispatchTier`, and `signals` (a list of signal ids) ([`output-format.md`](../skills/code-review/output-format.md)).

The flag `DEV_TEAM_TIER_ESCALATION` is read by the script only. With the flag off, `decide` prints `dispatch_tier` equal to `start_tier`, so this path is the same with the flag on or off.

`decide` discovers its signals from the directory `scripts/lib/tier_signals/`: it loads every module there that exposes a `SIGNALS` list, so the set of signals is not a compiled list and a new module joins without a registration. A module that fails to load is skipped and logged in `signal_errors`. `DEV_TEAM_TIER_SIGNALS_DIR` names another directory; it exists for tests.

## Values per caller

| Caller | `--skill` | `--task-type` | `--dispatch-kind` |
| --- | --- | --- | --- |
| `/code-review` agent | `code-review` | `<agent>:code-review` | `review` |
| `/build` implementer | `build` | `<agent>:build` | `build` |
| `/build` checkpoint lens | `build` | `<agent>:build` | `review` |

## Exit codes of `decide`

| Exit | Meaning | Action |
| --- | --- | --- |
| 0 | Tier chosen | Dispatch as in step 4. |
| 2 | An input is unreadable or malformed. No row is written. | Dispatch at the frontmatter tier with no `model`. Report `tier-decision-unavailable` (`output-format.md`). Skip `record-outcome` for this dispatch. |
| 3 | The input exceeds the usable context window (every tier has the same window, so no tier holds it) | Do not dispatch. Report the input size, from the `stop:` line on stderr, as a `dispatchFailures` entry (`output-format.md`). |

Treat exit 1 of `decide` or `collect` (an OS error) as exit 2. A `collect` that exits 2 means `decide` has no evidence: handle it as exit 2.

## Retry after a validator failure

A retry follows a first dispatch that failed `validate_review_output.py` or, for `/build`, a failed gate.

1. After a validator failure, save the validator exit status to a file right after the validator call: `printf '%s' "$?" > <exit-file>`.
2. Run `collect` into a new evidence directory with `--copy validator.exit=<exit-file>` (validator failures only) and `--recorder-key <dispatch_key of the attempt that failed>`. The key is the `dispatch_key` that attempt's `decide` printed. `collect` writes `recorder.json` from the SubagentStop recorder's counts for that attempt, so `tool-errors` and `stall` can fire. When the recorder wrote no row, no file is written and neither signal fires.
3. `/build` only: run `next-attempt`. A `/code-review` retry happens once and skips this step.

   ```bash
   python3 "${CLAUDE_PLUGIN_ROOT}/scripts/escalate_tier.py" next-attempt --run-id <run-id> --task-type <agent>:<skill>
   ```

   It prints `{"action": "tier"|"handoff", "tier": <tier>}`, from the tiers recorded by `record-outcome` and the agent's frontmatter tier. On `tier`, dispatch the retry at the higher of that `tier` and the `dispatch_tier` that `decide` prints in step 4. On `handoff`, do not dispatch: the caller takes its dead-end path. With the flag off it prints the failed attempt's tier and never `handoff`. On exit 2 (no outcome row, a run that already passed, or a tier off the ladder such as `inherit`), retry at the failed attempt's tier.
4. Run `decide` with `--failed-attempt-tier <dispatch_tier of the attempt that failed>`, only when `escalatable` is `true`. Exit status 1 of the validator fires `schema-invalid`. With escalation on, the printed `dispatch_tier` is one tier above the failed attempt.
5. Dispatch the retry at the printed `dispatch_tier` (the higher tier, when step 3 ran), with the prompt, context payload, and file scope of the first call.

When no reply came, no `validator.exit` exists, no signal fires, and the retry runs at the tier of the failed attempt. `validate_verdict.py` always exits 0, so a verifier retry follows the same rule: no signal, same tier.

## Verification under `--deep`

- **Second check.** Run it only when the `decide` that chose the first verifier's tier printed `mode` `on`. With `mode` `off`, run no second check: the first verdict stands and the dispatch is the same as without escalation. When `mode` is `on` and a verifier returns a valid REFUTED verdict, save `{"verdict": "REFUTED", "tier": "<dispatch_tier of that verifier>", "final": false}` as a file. Run `collect` with `--copy verdict.json=<file>`, then `decide` for `finding-verifier`. `signals` holds `refuted`, and the printed `dispatch_tier` is one tier above the first verifier. Dispatch the second check at that tier. The second verdict replaces the first and stands. The report lists the first verdict as superseded. Save the second verdict with `"final": true`.
- **Disagreement.** When two reviewer replies cover the same scope, save each as `{"tier": "<dispatch_tier of that reviewer>", "issues": [...]}` with `--copy outputs/<n>.json=<file>` before `decide` for the verifier. When the printed `signals` list holds `disagreement`, the `dispatch_tier` is one tier above the higher reviewer. Dispatch the verifier at that tier.
