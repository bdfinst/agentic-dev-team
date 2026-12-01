# Telemetry Schema Reference

Every `.claude/metrics/*.jsonl` and `.claude/metrics/*.json` file the dev-team plugin writes,
in one place, so `session-analysis`, `/session-review`, `/harness-audit`,
`/cost-report`, and future cross-machine aggregation (#178) compose against
stable, named schemas instead of reverse-engineering emitters.

**Privacy stance (non-negotiable, all streams):** rule IDs, counts, hashes,
and enums only — never command text, prompt text, file contents, or free-text
reasons beyond what a stream explicitly documents below as human-authored
(e.g. `config-changelog.jsonl`'s `description`, which is a deliberate,
human/agent-reviewed audit note, not incidental free text). Where a stream
predates this doc and already carries a `reason` field with freeform text
(e.g. `refactor-freeze.jsonl`'s internal-error diagnostics), that is existing,
unchanged precedent — not a new exception.

Each section below names: fields, types, emitter, consent gating, and
consumers. A companion test
(`tests/hooks/test_boundary_events.py::test_schema_doc_covers_all_metrics_paths`)
cross-checks every `.claude/metrics/*.jsonl` / `.claude/metrics/*.json` path string referenced
in shipped code against this doc's coverage and fails on omission.

---

## `boundary-events.jsonl`

**Added by #859.** The boundary-level (policy-gateway) channel: every guard
hook's block/warn/bypass decision, plus human-intervention keywords. Extended
by #906 with a fifth decision, `revert`, for hooks that don't warn or block
but actively correct state after the fact. Extended again by #1461 with a
sixth decision, `record` — a **non-verdict, observational** entry: it does
not block, warn, bypass, intervene, or revert anything, it merely notes that
a genuine, registered review-agent dispatch occurred. Emitted by
`hooks/agent_dispatch_ledger.py` on every `Agent`/`Task` dispatch whose
`subagent_type` is a real, registered `agents/*-review.md` name (never a
fabricated/unregistered one — those are never written to the ledger at all).
This is a **high-frequency** entry (one per genuine review-agent dispatch,
not a rare guard trip like the other five decisions) — a consumer counting
"policy decisions" or "guard verdicts" from this stream must explicitly
exclude `record` rows, or it will badly overcount routine dispatch activity
as gate verdicts. `hooks/pre_pr_review.py`'s `.pr-review-passed` gate (#1886;
formerly `hooks/pre_commit_review.py`'s `.review-passed` gate on `git
commit` — that hook is now a documented no-op) reads this stream (via
`hooks/lib/review_gate_corroboration.py`) to corroborate that a
hash-matching gate write was backed by real, independent Agent-tool
dispatch — see that module's own docstring for its fail-**closed** posture,
the deliberate opposite of this stream's own fail-open write side.
Extended again by #1763 with a seventh decision, `dispatch-failure` — also
**non-verdict, observational**, mirroring `record`'s precedent, but the
opposite polarity: it notes that a dispatched review agent still failed to
return a contract-valid result after one retry. Emitted via
`hooks/lib/boundary_events.py`'s CLI (`--event dispatch-failure --agent
<name> --subject-hash <hash>`) from `skills/code-review/SKILL.md` Step 4;
`<name>` is validated against the registered review-agent set at write time
(with the same plugin-prefix normalization as `record`) — an unregistered
name is silently not recorded. Unlike `record`, `dispatch-failure` is
consumed only as NEGATIVE evidence: the gate veto in
`hooks/lib/review_gate_corroboration.py` / `hooks/pre_pr_review.py` (#1886;
`_dispatch_failure_verdict`, #1763) treats it as a reason to reject a
`.pr-review-passed` write, never as corroboration for one. A forged/hand-run
`dispatch-failure` event can only
ever cause a false rejection, never a false pass — the opposite forgery
direction from `record`, which is why this decision (unlike `record`) is
safely reachable from the CLI's closed `--event` vocabulary.

**#2188** adds `SubagentStop` as a `tool` value and `subagent_completion_guard.py`
as an emitter, reusing the existing `record` decision (not a new one) for the
same non-verdict, observational reason #1461 introduced it: this hook never
blocks/warns/bypasses/intervenes/reverts anything — it classifies a
subagent's own transcript tail (`clean` | `empty-final-turn` |
`truncated-final-turn` | `unreadable`) and writes one `record` row only for
the two non-clean, explainable outcomes, with `matched_rule` set to the
classification itself (`empty-final-turn` or `truncated-final-turn`); the
common `clean` case and the unexplainable `unreadable` case write nothing.

**#2166 Fix #3** adds `review_verdict_recorder.py` as a `SubagentStop`
emitter, same `record` decision, same non-verdict posture: once this hook
has confirmed a dispatch's `subagent_type` IS a registered review lens (so
the dispatch SHOULD produce `review-verdicts.jsonl` rows), a degenerate exit
that would otherwise be silently indistinguishable from a legitimate no-op
instead writes one `record` row naming why, via `matched_rule` of
`missing-scope-marker` (the dispatch prompt's Step 2.1 scope marker is
missing or reformatted) or `unparseable-result` (the agent's final JSON
result couldn't be recovered, even by the tolerant extractor). The
PRE-resolution exits (unreadable transcript, unresolvable `subagent_type`,
an unregistered or registered-but-non-review `subagent_type`) stay silent —
those are legitimate no-ops, not degenerate states.

Extended again with an eighth decision, `fail-open` — also **non-verdict,
observational**. It notes that a hook failed and the action went ahead
unchecked: the hook crashed, or an inner catch weakened a gate and carried on.
`hooks/lib/hook_runner.py::guarded` writes one row per failure with the `hook`
name, the `tool` (`unknown` when the payload is unreadable), the `session_id`
when the payload has one, and a `matched_rule` that is the builtin exception
class name (`ZeroDivisionError`), `other` for any other class, or a lowercase
dash-separated token that an inner catch queues with
`hook_runner.queue_fail_open`. The queued tokens are `import-fallback` (a
library failed to import and a stand-in took over), `gate-state-unreadable`
(a gate's state file or HEAD content could not be read), `probe-failed` (a
`git` or detector probe failed), `payload-unreadable` (a hook that can block
could not read its input), and `internal-error` (a catch that already swallows
every error and records its own audit line). A custom exception class always records as
`other`, so a class name cannot carry a path or other free text. The row never
holds an exception message, command text, or a path. A deliberate allow or
block records nothing. Recording is best effort: a failure to write the row
changes no stdout, stderr, or exit code. A consumer counting verdicts must
exclude `fail-open` rows, as for `record`.

| Field | Type | Values / source |
| --- | --- | --- |
| `ts` | string | ISO-8601 UTC `%Y-%m-%dT%H:%M:%SZ` |
| `hook` | string | Emitting hook's module name, e.g. `destructive_guard`, `verify_guard`, `pre_pr_review` (the review-corroboration gate, #1886; `pre_commit_review` is now a documented no-op and emits nothing), `telemetry`, `agent_dispatch_ledger` — or `code-review` for the CLI-emitted events (`--event doc-only`/`single-agent`/`dispatch-failure`), which carry the invoking skill's name rather than a hook module name |
| `tool` | string | Hooked tool/event: `Bash`, `Write`, `Edit`, `MultiEdit`, `Skill`, `Agent`, `UserPromptSubmit`, `SubagentStop` (#2188) |
| `decision` | string enum | `block` \| `warn` \| `bypass` \| `intervention` \| `revert` \| `record` \| `dispatch-failure` \| `fail-open` |
| `matched_rule` | string | Rule ID from a closed vocabulary (pattern ID, hook-defined constant, bypass flag name, intervention keyword, or — for `record`/`dispatch-failure` — the dispatched review-agent's registered name, or — for `subagent_completion_guard.py`'s `record` rows — `empty-final-turn`/`truncated-final-turn`, #2188, or — for `review_verdict_recorder.py`'s `record` rows — `missing-scope-marker`/`unparseable-result`, #2166 Fix #3, or — for `acceptance_examination_recorder.py`'s `record` rows — `missing-plan-marker`/`examiner-forbidden-read`, #2270, or — for `boundary_events_write_guard.py`'s `block` rows — `ledger-write-blocked`, #2171, or — for `feature_record_guard.py`'s `block` rows — `feature-record-violation`, #2275, or — for `post_lint.py`'s rows — `lint-findings` (`block`) / `block-cap` (`warn`), or — for `fail-open` rows — a builtin exception class name such as `ZeroDivisionError`, `other` for any other class, or a lowercase dash-separated token an inner catch queues) — never free text, and never an exception message |
| `plugin_version` | string | From `.claude-plugin/plugin.json` |
| `session_id` | string, optional | Opaque per-session ID, when present in the hook payload — enables joins with `session-digest.jsonl` |
| `subject_hash` | string, optional | `review_gate_hash()` value (#1461) binding this event to the staged content it corroborates. A hex digest, not free text |
| `subject_hash_normalized` | string, optional | `normalized_gate_hash()` value (#1627) — the same binding computed after doc-hunk and indentation normalization. Stamped by `agent_dispatch_ledger.py` alongside `subject_hash`, and read by the gate's cosmetic-delta carry-forward lens. Absent on events written before #1627, which therefore never match on the normalized path. **The digest ALGORITHM has changed twice since** — #1638 (heredoc-body marking plus whole-file `--unified=100000` context) and #1660/#1661/#1662/#1663 (further grammars, a hunk-start guard, and a payload cap), each of which changes the computed VALUE for any changeset touching an affected extension. An event recorded by an earlier plugin version therefore never matches after an upgrade. This fails closed — one lost carry-forward, one extra dispatch — and is not a correctness bug, but it is why a version bump can look like a spurious re-review |

**`cosmetic-delta-carry-forward` (#1627, historical).** `pre_commit_review.py`
used to emit this `bypass`-decision event every time the OLD commit-time gate
passed a commit whose raw staged hash mismatched but whose normalized hash
matched. #1886 moved the gate to `gh pr create` and deliberately did NOT
carry this lens forward — the friction it existed to relieve (a whitespace-only
re-stage forcing a fresh review-agent dispatch before the NEXT commit) was a
direct consequence of gating every commit; a gate that fires once, at
PR-creation time, against the branch's cumulative diff, does not have that
problem. `hooks/pre_pr_review.py` never emits this event. Existing rows in
`boundary-events.jsonl` from before the migration remain valid history.

- **Emitter:** `hooks/lib/boundary_events.py::emit_boundary_event()`, called from `destructive_guard.py`, `verify_guard.py`, `pre_pr_review.py` (#1886), `telemetry.py` (intervention keywords), `agent_dispatch_ledger.py` (decision `record`, #1461), `subagent_completion_guard.py` (decision `record`, `tool` `SubagentStop`, #2188), `review_verdict_recorder.py` (decision `record`, `tool` `SubagentStop`, `matched_rule` `missing-scope-marker`\|`unparseable-result`, #2166 Fix #3), `acceptance_examination_recorder.py` (decision `record`, `tool` `SubagentStop`, `matched_rule` `missing-plan-marker`\|`examiner-forbidden-read`, #2270; neither event carries path or command text), `boundary_events_write_guard.py` (decision `block`, `tool` `Write`\|`Edit`\|`Bash`, `matched_rule` `ledger-write-blocked` — the PreToolUse guard blocking a direct Write/Edit/Bash write to this same ledger, #2171), `feature_record_guard.py` (decision `block`, `tool` `Write`\|`Edit`, `matched_rule` `feature-record-violation` — the PreToolUse guard refusing a plan or spec write that introduces a feature-record violation, #2275), `post_lint.py` (opt-in, `DEVTEAM_POST_LINT=1`; decision `block`, `matched_rule` `lint-findings` when it blocks an edit on ESLint findings, or decision `warn`, `matched_rule` `block-cap` when the 3-block cap releases the run; `tool` `Edit`\|`Write`\|`MultiEdit`; carries no path or finding text), the mechanically-adopted guards (`pre_tool_guard.py`, `bash_retry_guard.py`, `refactor_test_freeze_guard.py`, `refactor_test_bash_guard.py`, `refactor_test_revert_guard.py` (decision `revert`, #906), `contract_version_guard.py`, `mutation_testing_smoke_gate.py`, `mutation_gate.py`, `tdd_guard.py`), `hook_runner.py` (decision `fail-open`, any registered hook that crashes or weakens a gate; carries no message, command text, or path), and `boundary_events.py`'s own CLI (`--event dispatch-failure`, decision `dispatch-failure`, #1763) invoked from `skills/code-review/SKILL.md` Step 4. `--event gate-ran --verdict {allow,block,errored}` (decision `record`, `matched_rule` of `gate-ran-<verdict>`, #2037) is invoked from the repo-root `.husky/pre-commit` git hook — the real, git-native pre-commit gate (distinct from `pre_pr_review.py`, a Claude-Code-level PreToolUse hook gating `gh pr create`) — at every exit point, success or failure alike, so `${CLAUDE_PLUGIN_ROOT}/scripts/session_report.py --profile maintainer` can correlate a commit-attempt Bash record against a nearby `gate_ran` event and classify the previously-unmeasured "the gate silently never ran" population (`gate_ran_absent`) apart from a genuine internal failure (`gate_ran_errored`). This event carries no `session_id` in practice — a real git hook has no Claude Code session_id to attach — so correlation is by time proximity, not session join; see `session_report.py`'s "gate-run correlation (#2037)" section.
- **Consent:** ALWAYS-ON — not gated by `DEV_TEAM_TELEMETRY`. Local-only, rule-IDs-only safety/accountability channel; no observability holes by design.
- **Fail-open:** every exception in the emit helper is swallowed — never changes the calling hook's exit code, stdout, or stderr.
- **Consumers:** `skills/session-review/SKILL.md`, `skills/harness-audit/SKILL.md`, `agents/session-analysis.md`, `skills/cost-report/`, `skills/run-report/SKILL.md` (#1167), `hooks/lib/review_gate_corroboration.py` (#1461 `record` rows; #1763 also reads `dispatch-failure` rows as negative evidence for the gate veto), future `agent-telemetry` cross-machine aggregation (#178).

---

## `review-verdicts.jsonl`

**Added by #2166** (plan: `plans/2164-verdict-ledger-writer.md`, Slice 2). A
**new, separate** store from `boundary-events.jsonl` (Decision 1) — not an
overload of that stream's `record` decision — because a per-file verdict
needs a real `file_path`, which `boundary_events.py`'s own "never write free
text ... file paths ... must never appear" invariant forbids. Records, per
genuine review-agent dispatch, an outcome (`pass` \| `findings`) bound to
`(lens, file_path, file_content_hash)` — a verdict about *this exact file
content*, not about any one diff, so it can be looked up again the next time
the same content recurs regardless of which diff produced it.

The recorder identifies which lens dispatched via the native
`attributionAgent` field the harness stamps on the subagent's own transcript
records (`hooks/lib/cost_meter.py`'s "Attribution dimensions" mechanism,
reused via `scripts/lib/session_log.records`), falling back to the
documented Task/Agent-dispatch join only when that field is absent. It reads
the in-scope file list from a structured marker
(`skills/code-review/SKILL.md` step 4: `Files in scope for this review:
<path>, ...`) in the dispatch prompt — the subagent transcript's own first
turn — and cross-references it against the agent's final JSON result's
`issues[].file` list (`knowledge/review-agent-output-contract.md`).
**Disclosed trust boundary (Decision 4a):** the in-scope list is the
orchestrating session's own declared scope, not independently re-verified
against any diff — the property this store adds is that a *real*
`SubagentStop` event occurred for a *registered* review agent, not
omniscient verification of review depth.

| Field | Type | Values / source |
| --- | --- | --- |
| `ts` | string | ISO-8601 UTC `%Y-%m-%dT%H:%M:%SZ` |
| `lens` | string | The dispatched review agent's registered name (e.g. `structure-review`), plugin-prefix-stripped |
| `file_path` | string | One file the dispatch prompt's scope marker declared in scope, in its canonical form: `cwd`-relative POSIX (forward-slash) path, not the raw form the scope marker carried — falls back to an absolute resolved POSIX path only when the file can't be expressed relative to `cwd` |
| `file_content_hash` | string | sha256 hex digest of `file_path`'s content at the time the recorder ran (current content, not the content at dispatch time) |
| `outcome` | string enum | `pass` \| `findings` — whether `file_path` appears in the agent's final `issues[]` |
| `plugin_version` | string | From `.claude-plugin/plugin.json` |
| `session_id` | string, optional | Opaque per-session ID, when present in the hook payload |

- **Emitter:** `hooks/review_verdict_recorder.py` (a `SubagentStop` hook) via `hooks/lib/review_verdicts.emit_review_verdict()`. No-op (zero rows) for any `subagent_type` outside `hooks/lib/review_agent_registry`'s closed set of registered `agents/*-review.md` names, and fail-open throughout (missing/unreadable transcript, unresolved `subagent_type`, a missing/reformatted scope marker, or an unparseable final JSON result all degrade to zero rows, never an exception); a single deleted/unreadable in-scope file is skipped without affecting the other rows.
- **Consent:** ALWAYS-ON — same posture as `boundary-events.jsonl` (Decision 2), not gated by `DEV_TEAM_TELEMETRY`/`~/.claude/telemetry.json`. Local-only, mechanical accountability data (lens/path/hash/outcome), no prose.
- **Fail-open:** every exception in `emit_review_verdict()` is swallowed — never changes the calling hook's exit code, stdout, or stderr. `hooks/lib/review_verdicts.load_verdicts()` mirrors this on the read side: an absent file, a corrupted line, or a stale `plugin_version` row all degrade to "no usable rows", never an exception.
- **Consumers:** none yet — this slice is deliberately writer-only (#2167 is the queued consumer slice).

---

## `telemetry.jsonl`

Opt-in usage beacon: which slash commands / skills get invoked, and whether
the pre-commit review gate fired or was bypassed.

| Field | Type | Values / source |
| --- | --- | --- |
| `ts` | string | ISO-8601 UTC |
| `event` | string enum | `command` \| `skill` \| `gate` |
| `name` | string | Grammar-matched slash-command name, skill name, or `pre-pr-review` (#1886 — the gate moved from `git commit` to `gh pr create`) |
| `outcome` | string | `invoked` \| `fired` \| `bypassed` |
| `plugin_version` | string | From `.claude-plugin/plugin.json` |

- **Emitter:** `hooks/telemetry.py::_emit()`. Written to `~/.claude/metrics/telemetry.jsonl` — home-scoped, out of the project entirely (#1405/#1406), never a project's own `metrics/`.
- **Consent:** opt-in — `~/.claude/telemetry.json` `{"enabled": true}`, home-scoped only. `DEV_TEAM_TELEMETRY` and a project-scoped `<cwd>/.claude/telemetry.json` are now inert (one-time-per-session stderr notice only, no effect on consent). Off by default; nothing recorded, nothing leaves the machine.
- **Consumers:** `skills/telemetry/SKILL.md`, `plugins/dev-team/scripts/session_report.py`.

---

## `cost-metering.jsonl`

Per-session token/cost summary, incrementally accumulated from the
transcript on each `Stop` hook fire.

| Field | Type | Values / source |
| --- | --- | --- |
| `timestamp` | string | ISO-8601 UTC |
| `transcript` | string | Transcript file basename (not full path) |
| `total` | object | Aggregated token counts + `cost_usd` + `messages` across the session |
| `by_model` | object | Per-model slim breakdown: `cost_usd`, `input_tokens`, `output_tokens` |
| `by_thread` | object | Per-thread slim breakdown, same shape as `by_model` |
| `by_agent_type` | object | Per-agent-type slim breakdown, same shape as `by_model`: `main` for main-loop turns; sidechain turns keyed by subagent type via `attributionAgent` or the Task-dispatch join; honest `unattributed` bucket when neither signal exists (#1094) |

- **Emitter:** `hooks/cost_meter.py` (wrapper) → `hooks/lib/cost_meter.py::cmd_record()`.
- **Consent:** gated by `telemetry_consent.is_enabled()` (`~/.claude/telemetry.json` `{"enabled": true}`, home-scoped) — no longer unconditional as of Slice 2 (#1406).
- **Consumers:** `skills/cost-report/SKILL.md`, `skills/harness-audit/SKILL.md`, `cmd_regression`/`cmd_pace` in the same library, `skills/run-report/SKILL.md` (#1167, best-effort only — see that skill's Join limitations section: this stream has no `session_id` field).

---

## `phase-markers.jsonl`

Per-phase context-pollution markers (#1520), one row appended at each `/handoff`
(a phase boundary). Distinct stream from `cost-metering.jsonl` — deliberately
kept out of that log's incremental `record` state so this additive dimension
never touches the security-sensitive hot path.

| Field | Type | Values / source |
| --- | --- | --- |
| `timestamp` | string | ISO-8601 UTC |
| `transcript` | string | Transcript file basename (not full path) |
| `phase` | string | Phase label — the first `/handoff` args token when sane, else `handoff` (or `unlabeled` for a direct library call) |
| `resident_tokens` | int | Main-loop context occupancy at the boundary: the most-recent non-sidechain turn's `input + cache_read + cache_creation` |
| `spent_output_cumulative` | int | Cumulative main-loop `output_tokens` across the session up to this boundary (monotonic; `phase-report` deltas it into per-phase spend) |

- **Emitter:** `hooks/phase_marker.py` (PostToolUse:Skill, filters to `handoff`) → `hooks/lib/cost_meter.py::cmd_phase_mark()`.
- **Consent:** gated by `telemetry_consent.is_enabled()`; shares the cost meter's `DEV_TEAM_COST_METER=off` opt-out.
- **Consumers:** `skills/cost-report/SKILL.md` (§ Context pollution, via `phase-report`), `skills/harness-audit/SKILL.md` (§ Analyze orchestration complexity).

---

## `artifact-usage.json`

Not JSONL — a single JSON object keyed by skill/agent name, upserted on
every invocation.

| Field | Type | Values / source |
| --- | --- | --- |
| `<skill_name>.use_count` | integer | Cumulative invocation count |
| `<skill_name>.last_used_at` | string | ISO-8601 UTC of the most recent invocation |
| `<skill_name>.lifecycle` | string | `active` (set on creation; other lifecycle states are assigned externally by `/artifact-lifecycle`) |

- **Emitter:** `hooks/telemetry.py::_upsert_artifact_usage()` (atomic rewrite via tempfile + `os.replace`). Written to `~/.claude/metrics/artifact-usage.json` — home-scoped, out of the project entirely (#1405/#1406), never a project's own `metrics/`.
- **Consent:** follows `telemetry.jsonl`'s opt-in gate (`~/.claude/telemetry.json` `{"enabled": true}`, home-scoped). The project-scoped explicit-off switch this section used to document (a project-level `.claude/telemetry.json` `{"enabled": false}` disabling usage tracking specifically) no longer exists — project-scoped `.claude/telemetry.json` is inert entirely, same as `telemetry.jsonl`'s row above.
- **Consumers:** `skills/artifact-lifecycle/SKILL.md`.

---

## `gate-bypass-audit.jsonl`

Accountability record for a bypass of the review-corroboration gate. #1886
moved the gate from `git commit` to `gh pr create`; this stream now carries
`hooks/pre_pr_review.py`'s `PR_GATE_BYPASS_REASON` bypasses.
`hooks/pre_commit_review.py` is now a documented no-op and no longer writes
to this stream — historical rows from before the migration
(`triggeredBy: "--no-verify"`/`"-n"`) remain valid history but no new ones
are produced.

| Field | Type | Values / source |
| --- | --- | --- |
| `timestamp` | string | ISO-8601 UTC |
| `branch` | string | Current git branch |
| `triggeredBy` | string | `PR_GATE_BYPASS_REASON` (current); `--no-verify`/`-n` (historical, pre-#1886) |
| `reason` | string | Value of `PR_GATE_BYPASS_REASON` (current) / `GATE_BYPASS_REASON` (historical) — human/agent-authored, required to be non-empty |
| `stagedFileCount` | integer | Count of files in the branch diff at bypass time (historical rows: staged files at commit time) |
| `pluginVersion` | string | From `.claude-plugin/plugin.json` |

- **Emitter:** `hooks/pre_pr_review.py::_record_bypass_audit()` (#1886). `hooks/pre_commit_review.py::_record_bypass_audit()` was the historical emitter, now removed along with the rest of that module's gating logic.
- **Consent:** unconditional — accountability record for an actively-chosen bypass, not passive usage telemetry.
- **Consumers:** `skills/code-review/SKILL.md`, `docs/code-review-process.md`.

---

## `gate-bypass.jsonl`

Accountability record for `MUTATION_SMOKE_GATE_SKIP=1` bypasses of the
mutation-testing smoke gate. Distinct stream from `gate-bypass-audit.jsonl`
above (different gate, different hook).

| Field | Type | Values / source |
| --- | --- | --- |
| `timestamp` | string | ISO-8601 UTC (`Z`-suffixed) |
| `hook` | string | Always `mutation-testing-smoke-gate` |
| `command_hash` | string | First 16 hex chars of `sha256(raw_command)` — the raw command is never logged |
| `cwd` | string | Payload cwd |

- **Emitter:** `hooks/mutation_testing_smoke_gate.py::log_bypass_audit()`.
- **Consent:** unconditional.
- **Consumers:** `skills/mutation-testing/SKILL.md`.

---

## `config-changelog.jsonl`

Audit trail for `/feedback-learning` config changes and human-oversight
protocol events (approval / override / pause / stop).

| Field | Type | Values / source |
| --- | --- | --- |
| `timestamp` | string | ISO-8601 UTC |
| `type` | string enum | `amend` \| `approval` \| `override` \| `pause` \| `stop` (feedback-learning change types, or oversight event types) |
| `trigger` | string | `user` (who/what triggered the change) |
| `description` | string | Human/agent-authored summary of what happened and why (deliberate audit note, not incidental free text) |
| `file_modified` | string, optional | Config file touched (feedback-learning changes) |
| `section_modified` | string, optional | Section within the file |
| `previous_value` / `new_value` | string, optional | Before/after values |
| `approved_by` | string, optional | Who approved the change |

- **Emitter:** `/feedback-learning` skill (model-authored append) and `/human-oversight-protocol` skill.
- **Consent:** unconditional (append-only governance record).
- **Consumers:** `skills/feedback-learning/SKILL.md`, `skills/human-oversight-protocol/SKILL.md`, `skills/governance-compliance/SKILL.md`.

---

## `session-digest.jsonl`

Trend digest from `/session-review` (backed by `${CLAUDE_PLUGIN_ROOT}/scripts/session_report.py --profile maintainer`):
aggregate counts only, no file names, prompts, command strings, or code.

| Field | Type | Values / source |
| --- | --- | --- |
| `recorded_at` | string | UTC ISO-8601 of the run |
| `plugin_version` | string | The `dev-team` plugin's `.claude-plugin/plugin.json` version active when this record was produced (`"unknown"` if the manifest couldn't be read), #1471. Lets consumers tell a friction already fixed in a newer version apart from one that's still current — see `--version-scope` below |
| `sessions`, `transcripts` | integer | How many sessions/transcripts the digest covered |
| `tokens` | object | Input/output/cache token totals |
| `cost_usd`, `cache_hit_ratio` | number | Session cost and cache-read efficiency |
| `rework` | object | `failed_edits`, `repeated_file_edits`, `retried_bash_commands`, `retried_bash_commands_by_skill`/`retried_bash_commands_by_agent` (#2110 — each retry attributed, at the moment it's detected, to whichever skill/agent is sticky-active; `retried_bash_commands` is the derived sum, never a second independent count), `repeated_verify_runs`, `permission_denials`, `compaction_events` |
| `accuracy` | object | `tool_calls`, `tool_error_rate`, `user_correction_turns`, `by_skill`/`by_agent` (correction counts, double-bucketed against whichever skill/agent is sticky-active), `correction_rate_by_skill`/`correction_rate_by_agent` (corrections per skill invocation / agent dispatch — absent for a never-invoked name, never a misleading `0.0`), `correction_causes` (#2013, below) |
| `utilization` | object | `skills_invoked`, `agents_invoked` (agent RUNS), `agent_dispatches` (Agent/Task tool calls), `never_observed_skills`, `never_observed_agents` |

**`accuracy.correction_causes` (#2013).** Deterministic cause data for every
detected correction turn — no model call, see
`plugins/dev-team/scripts/lib/session_log/corrections.py`'s module
docstring for the classifier. Present in BOTH `session-digest/v4` and
`downstream-session-report/v4` (a correction's producing component is
exactly the "which components generate the most corrections per dispatch"
question the issue exists to answer, and that question is as live for a
downstream user's own report as for this repo's own trend stream). Shape:

| Field | Type | Values |
| --- | --- | --- |
| `by_what` | object | Counts by `code-edit` \| `plan` \| `review-finding` \| `tool-choice` \| `factual-claim` \| `other` |
| `by_component` | object | Counts by `main-loop` or the single most-recently-dispatched skill/agent name (never double-bucketed, unlike `accuracy.by_skill`/`by_agent`) |
| `by_shape` | object | Counts by `reverted` \| `redirected` \| `narrowed-scope` \| `flagged-wrong` \| `not-what-asked` \| `ambiguous` |
| `ambiguous_share` | number | `by_shape["ambiguous"] / user_correction_turns` — the classifier's honest inference-share statistic, never hidden |

Never the correction text itself — only these four closed-vocabulary labels.
`test_session_log_corrections.py::test_classify_correction_never_leaks_correction_text`
pins this the same way
`test_session_report_golden.py::test_no_sentinel_leaks_in_either_golden`
pins the rest of this stream.

`session-digest/v2` (#1994) counts dispatched agents' own transcripts for the
first time, so token/tool-call/rework totals jump against v1, and
`retried_bash_commands` / `repeated_verify_runs` moved from a session-keyed to
a per-thread basis. Records from the two eras are not comparable; split on
`schema` before trending. `session-digest/v3` (#2046) is a schema-label-only
bump: it is emitted by the new unified `session_report.py --profile
maintainer` entry point, which every real consumer now runs (#2047) instead
of the earlier monorepo-only extractor (retired in #2048). No data-shape
change from v2 — a v2 and a v3 record trend together. `session-digest/v4`
(#2018) changes what `plugin_version` MEANS on the per-session
`session-sync/v4` records `--sync-out` writes (see "Version tagging" below)
— a v3 sync record and a v4 sync record are not comparable on that field,
though every other field is unchanged and they still trend together
otherwise. The single-shot digest/trend record keeps its v2/v3 meaning for
`plugin_version` (extraction-time) even under the v4 label — see below.

- **Emitter:** `/session-review` skill via `${CLAUDE_PLUGIN_ROOT}/scripts/session_report.py --profile maintainer`.
- **Consent:** unconditional (aggregate counts only, no file/prompt/command content).
- **Enforcement (#2045):** every name/label-shaped field this stream (and the
  shipped `session_report.py --profile downstream` report) emits passes
  through `plugins/dev-team/scripts/lib/session_log/redact.redact()` — the
  one function both extractors route file basenames, project labels, skill
  names, agent names, and model ids through before writing them out.
  Previously this line's promise was a convention restated independently at
  each call site; `redact()` is the single enforcement point, pinned by
  `tests/scripts/test_session_report_golden.py::test_no_sentinel_leaks_in_either_golden`
  against a corpus seeding real prompt text, source code, a full shell
  command string, and absolute POSIX/Windows paths.
- **Consumers:** `skills/harness-audit/SKILL.md` (joins with self-reported task logs), `agents/session-analysis.md`.
- **Version tagging (#1471, revised #2018):** `plugin_version` is also carried on the per-session `session-sync/v1`-`v4` records synced by `--sync-out` (used by `--rollup`/`--escalate`/`--correlate`) and on the single-shot digest itself. These are no longer the same value stamped two ways — as of `session-sync/v4` (#2018) the two paths diverge deliberately:
  - **Per-session `--sync-out` records (`session-sync/v4`)** — the path that runs unattended at every `SessionStart` (`.claude/ensure_session_archive.py`) and accumulates into the durable, cross-release archive — carry the SESSION's OWN version, resolved by `resolve_session_plugin_version()` from that project's `<cwd>/.claude/metrics/boundary-events.jsonl` (a stream stamped live, at hook-dispatch time, by `hooks/lib/boundary_events.py`). When a session's boundary-events carry more than one plugin_version (e.g. an in-session `/dev-team:upgrade`), the EARLIEST by `ts` wins — documented, not solved, since a session spanning two releases has no single correct answer. A session with no matching boundary-events record (never dispatched anything through a hook that stamps `session_id`) is tagged the explicit string `"unknown"` — never silently the extractor's own checked-out version, which is the exact mislabeling #2018 was filed to close (5,562 archived records, all `plugin_version: null`, none of them attributable to a release).
  - **The single-shot digest/trend record** (`--transcript`/`--project-dir`, no `--sync-out`) is UNCHANGED behavior: it still reflects the plugin version active on the machine *at extraction time*. It can aggregate many sessions into one record, and a single field cannot honestly attribute a multi-session aggregate to one session's version — this is a deliberate scope limitation, not an oversight. In the common case (`/session-review` run against the current project, right after the session it's summarizing) extraction-time and session-time coincide anyway; the divergence #2018 closes is specific to `--sync-out`'s day/weeks-later, unattended, cross-session runs.
- **Version scoping (#1480):** `session_report.py --profile maintainer --rollup`/`--escalate`/`--correlate` accept `--version-scope {all,current-and-previous}` (default `all`, unbounded history). `current-and-previous` drops any record whose `plugin_version` isn't the currently-installed version or the version immediately before it *as observed in the digests being read* (there is no release-history lookup) — records with no `plugin_version` at all (pre-#1471 data), or tagged the explicit `"unknown"` string (#2018), are dropped too, since neither can be proven current. The result gains a `version_window` field (the concrete versions included; `[]` when unscoped). `/session-review` defaults to local-only; its `--cross-machine` opt-in always applies `current-and-previous` scoping (see its SKILL.md) — the skill itself never exposes an unscoped cross-machine mode. Unbounded history across every version remains available only via a direct `session_report.py --profile maintainer --rollup ... --version-scope all` invocation (the CLI default), outside the skill.
- **Version-filtered downstream report coverage (#2018):** `session_report.py --profile downstream --plugin-version VERSION` scopes the report to sessions whose project recorded `VERSION` in `boundary-events.jsonl` (`sessions_matching_plugin_version`, best-effort, same source as above) — sessions with no matching event are excluded from the report's own counts exactly as before. What's new: the report's top-level `version_filter_coverage` field (present, non-null, only when `--plugin-version` was passed) states `requested_version`, `sessions_considered` (every distinct session in the report's own since/until window, ignoring the version filter), `sessions_attributed` (how many of those matched), `sessions_attributed_other_version` (recorded a DIFFERENT known `plugin_version` — `_sessions_with_known_plugin_version` — the filter correctly excluding them, not a data gap), and `sessions_unattributed` (no resolvable `plugin_version` at all — genuinely missing data) — so an operator can tell "belongs to another release" apart from "this repo's own instrumentation never saw it," instead of one conflated exclusion count. The exclusion behavior itself is unchanged; this only makes it observable and precise.

---

## `review-value.jsonl`

Whether a `/build` inline review checkpoint actually changed anything —
counts and outcomes only, never code or file content.

| Field | Type | Values / source |
| --- | --- | --- |
| `timestamp` | string | ISO-8601 UTC |
| `plan` | string | Plan file path |
| `slice` | string | Slice number |
| `step` | string | Step number (`N.M`) or `all` |
| `checkpoint` | string enum | `step` \| `slice` \| `backstop` (the Step-6 backstop pass, #1962) |
| `complexity` | string enum | `standard` \| `complex` |
| `agents_run` | array of string | Review agents dispatched |
| `issues_found`, `issues_fixed`, `fix_iterations` | integer | Counts |
| `severity_breakdown` | object | `{errors, warnings, suggestions}` counts (same enum as `/code-review`); the three sum to `issues_found`. Lets `/harness-audit` Step 3 flag mostly-minor lenses (#1256). Absent on pre-#1256 rows |
| `source` | string enum | Row provenance: `build-checkpoint` (fix-applying `/build` inline checkpoint) \| `build-backstop` (fix-applying `/build` Step-6 backstop pass, #1962) \| `code-review` (read-only standalone review) \| `harness` (the `evals/code-review-benchmark/` replay harness — #2051, see below). **Absent = `build-checkpoint`** (back-compat). `/harness-audit` Step 4 excludes `code-review` rows from fix-rate drop-candidate logic (#1257); `build-backstop` rows are fix-applying and stay in it |
| `diff_shape` | string enum | Shape of the reviewed diff: `test-only` (every changed file provably a test per `knowledge/test-file-indicators.md`) \| `mixed` (anything else). Classified by `skills/code-review/scripts/change_shape.py`'s `isTestOnly`, never by eye; include-biased, so `test-only` is never over-claimed. Lets `/harness-audit` split per-lens outcomes by diff shape — the evidence a test-only lens gate waits on (#1964). Absent on pre-#1964 rows |
| `outcome` | string enum | `no-op` \| `fixed` \| `escalated` \| `skipped` (backstop only — suppressed by `--backstop-review=skip`; never counted in a rate, #1962) |

- **Emitter:** `/build` skill (model-authored append, sub-step 7) writes `source: "build-checkpoint"` for inline checkpoints and, from Step 6, `source: "build-backstop"` for the backstop pass (#1962). Disable with `DEV_TEAM_REVIEW_VALUE=off`.
- **Consent:** unconditional when enabled (no code/file content recorded).
- **Consumers:** `skills/cost-report/SKILL.md`, `skills/harness-audit/SKILL.md`.
- **Provenance (#1257):** fix-rate ROI is only meaningful for fix-applying rows. A read-only review that never applies fixes (`source: "code-review"`) always has `issues_fixed: 0`; Step 4 must not read that as a zero-value drop candidate — it reports finding-rate for those instead.

### Round rows — `source: "code-review"` with a `round` field (#1624)

`/code-review` appends one row **per dispatch round** (round 1 = the initial
panel; each fix-loop iteration's re-dispatch set is one further round), so

# 1623's "is this agent's dispatch frequency value or churn?" becomes

answerable. Written by `skills/code-review/scripts/review_round_log.py`.

| Field | Type | Values / source |
| --- | --- | --- |
| `timestamp` | string | ISO-8601 UTC |
| `source` | string enum | Always `code-review` for these rows |
| `round` | integer | 1 = initial panel; each fix-loop re-dispatch set increments. **Presence of this field is what distinguishes a round row** from the original whole-run `code-review` row |
| `agents_run` | array of string | Registered review agents dispatched this round (sorted, deduped) |
| `findings_new` | integer | Findings whose signature was not present in a prior round (signature identity: #1625). The round-row analogue of `issues_found` |
| `findings_carried` | integer | Prior-round signatures that survived this round's fix attempt |
| `severity_breakdown` | object | `{errors, warnings, suggestions}` over `findings_new`; same enum as the `/build` rows |
| `fix_provenance_new` | integer | How many of `findings_new` fall inside the line ranges the **previous** round's fix touched — the judgment-free "the fix introduced it" signal. Computed by unified-diff interval math, never by model judgment. Always `0` for `round: 1` (no preceding fix) |
| `dispatch_purpose` | string enum | `discovery` (a panel looking for new problems) \| `verification` (confirming a specific fix, #1628) \| `closing` (the scoped gate-closing pass, #1626) |
| `outcome` | string enum | `no-op` \| `fixed` \| `escalated` — same enum as the `/build` rows |

- **Emitter:** `/code-review` (steps 5b-i and 6a) via `review_round_log.py`.
- **Consent:** **unconditional** — written to `.claude/metrics/` like `boundary-events.jsonl`, *not* gated behind `~/.claude/telemetry.json` the way `/build`'s rows are. Rationale (#1624 design item 2): this is the same class of local, counts-only operational stream the commit gate itself already depends on, and consent-gating it would make #1623's success criteria depend on consent being enabled per dev machine. Rows carry counts, agent names, and enum values only — no file paths, code, or finding text.
- **Consumers:** `skills/harness-audit/SKILL.md` Step 4a (churn ratio, per-agent discovery-vs-verification split, gate recidivism).
- **Backstop rows (#1962).** `source: "build-backstop"` marks `/build`'s Step-6 pass — the one review layer whose files an inline checkpoint already reviewed in the same run. It is fix-applying (the `--internal` panel runs the review-fix loop), so it belongs in fix-rate analysis alongside `build-checkpoint`; what it exists to answer is whether that duplicated layer is ~all `no-op`, which is the evidence `/build`'s `--backstop-review=skip` flag waits on. `outcome: "skipped"` marks a backstop suppressed by that flag: recorded so the suppression is visible in the same stream, and excluded from every rate because it never ran.
- **Reconciling the `source` values.** `build-checkpoint` and `build-backstop` rows are fix-applying and carry `plan`/`slice`/`step`/`checkpoint`/`complexity`/`issues_found`/`issues_fixed`/`fix_iterations`. `code-review` rows are read-only; those with a `round` field use the round schema above. A consumer wanting "how many issues did this row surface" should read `(.issues_found // .findings_new)`, which covers all three shapes.

### Harness rows — `source: "harness"` (#2051)

Written by `evals/code-review-benchmark/runner.emit_review_value_rows()` —
the `/code-review` **replay harness** (#821), not a live session. One row
per lens per dispatch, written straight from the parsed `/code-review
--json` payload's `agents[]` list — by mechanism, not by agent instruction
— so every dispatched lens gets a row regardless of outcome, including a
lens that found nothing. This is the fix for the collection bias #2019/
#1512 documented in the live writers above.

| Field | Type | Values / source |
| --- | --- | --- |
| `agents_run` | array of string | Always exactly one lens name — one row per lens, not per dispatch batch |
| `issues_found` | integer | Count of that lens's issues this dispatch |
| `severity_breakdown` | object | `{errors, warnings, suggestions}`, same enum as the live rows |
| `outcome` | string | Always `"no-op"` — the harness is read-only and never applies a fix |
| `diff_shape` | string enum | `test-only` \| `mixed`, same classifier as the live rows; the recorded-diff adapter (below) is what actually supplies real `test-only` cases |
| `dataset` | string | `defects4j` \| `bugsjs` \| `recorded-diff` |
| `project`, `bug_id` | string | The benchmark case's identifiers (not a `/build` plan/slice/step — a structurally different key space) |

- **Emitter:** `runner.emit_review_value_rows()`, called from `runner.run_case()` and `runner.run_recorded_diff_case()` after a dispatch's `--json` payload parses successfully. Never called for an unparseable dispatch — that failure is already captured by the harness's own `skipped.jsonl`.
- **File location, deliberately not `.claude/metrics/`.** Rows land in the harness's own results directory (`evals/code-review-benchmark/results/review-value.jsonl` by default, `--results-dir` elsewhere) — never the live metrics tree. This is a structural guarantee against pooling, on top of the `source: "harness"` label itself: even a caller reading the wrong file could not accidentally merge harness rows into the live population, because they are not in the same file.
- **Consumers:** `skills/harness-audit/SKILL.md` §4b, which reads this stream as a separate, explicitly-labelled population and must never merge it into Step 3/4's live-row computations.
- **Recorded-diff adapter (#2051).** `evals/code-review-benchmark/adapters/recorded_diff_adapter.py` supplies `dataset: "recorded-diff"` cases from saved diffs (most usefully real `/test-improve` Phase-5 diffs) — the only source that can give this stream a genuine `diff_shape: "test-only"` row, since Defects4J/BugsJS are real production bug fixes and structurally cannot be test-only.

---

## `contract-failures.jsonl`

Diagnostic record for a review-agent output that fails the shared JSON
contract (`knowledge/review-agent-output-contract.md`) — the gap #1998
closes. Session-report analysis found 18.2% of review-agent outputs
discarded silently, with no record of which agent, what it returned, or
why it didn't parse; today's alternative to this stream is nothing.

| Field | Type | Values / source |
| --- | --- | --- |
| `timestamp` | string | ISO-8601 UTC |
| `agent` | string | Name of the review agent whose output failed validation |
| `shape` | string enum | `empty` \| `truncated` \| `malformed-json` \| `schema-drift` \| `not-json` — the closed set `validate_review_output.FAILURE_SHAPES` exports. `validate_review_output.py` also recognizes `clean`/`fenced`/`prose-preamble` (`SUCCESS_SHAPES`), but those three name *successful* extraction (the JSON was found and matched the contract) and so never appear as `shape` in a failure row — a successfully-extracted object that then fails schema validation is logged as `schema-drift`, not the extraction shape that found it. `malformed-json` is distinct from `truncated`: a balanced `{...}` object (unquoted keys, a trailing comma, a Python-repr dict) that still fails to parse is `malformed-json`; a `{` that never balances back to depth zero before EOF is `truncated` |
| `extraction` | string enum, nullable | Set whenever a JSON-shaped candidate was actually recovered before failing — i.e. `shape` is `schema-drift` or `malformed-json` — naming which of `clean`/`fenced`/`prose-preamble` recovered it, so that information survives the downgrade instead of being discarded. `null` for `empty`/`truncated`/`not-json` — no candidate was ever recovered for those |
| `error` | string | The specific validation/parse error (e.g. a `JSONDecodeError` message, or `status='ok' not one of [...]`), after the same secret-redaction pass as `raw_prefix` and capped at 256 characters — `_validate_schema` interpolates agent-controlled values into this string, so it needs the same two controls |
| `raw_prefix` | string | First 200 characters of the agent's raw output, **after** a secret-redaction pass (`validate_review_output._redact()`: this repo's canonical hardcoded-key pattern from `knowledge/owasp-detection.md`, plus common vendor token prefixes). Deliberate, capped exception to this file's "never incidental free text" default (mirroring `gate-bypass-audit.jsonl`'s `reason` field) — without seeing what was actually returned, the failure shapes #1998 exists to classify cannot be told apart. AI-authored review-agent output, which may quote repository source verbatim — including any secret present in the reviewed diff, since a lens's own job is to find and quote such things — so this is a transitive channel for repo content, not a claim that the text is free of it; the redaction pass is the actual control, the 200-char cap only bounds volume |

- **Emitter:** `skills/code-review/scripts/validate_review_output.py::log_failure()`, called once per non-contract-valid agent result during `/code-review` step 4's dispatch-failure handling.
- **Consent:** unconditional, matching `boundary-events.jsonl` — this is the same class of local, counts-and-diagnostics operational stream the commit gate itself already depends on.
- **Consumers:** `skills/code-review/scripts/contract_failure_report.py`, which joins this stream against `boundary-events.jsonl`'s dispatch counts to report a real per-agent failure *rate* (not just a count) for #1980/#1982 to read before citing any `$/finding` figure.

---

## `verify-log.jsonl`

Evidence that the project's own test/verification tooling actually exercised
the change end-to-end (or was legitimately skipped) before a `/build` slice
with a runtime surface was marked complete. Schema modeled on
`review-value.jsonl`.

| Field | Type | Values / source |
| --- | --- | --- |
| `timestamp` | string | ISO-8601 UTC |
| `plan` | string | Plan file path |
| `slice` | string | Slice number |
| `branch` | string | Current git branch |
| `files` | array of string | Changed runtime files in scope |
| `outcome` | string enum | `ran` \| `skipped` \| `failed-then-fixed` |
| `reason` | string, optional | Set when `outcome` is `skipped` (e.g. `"tests-only"`, `"docs-only"`) |

- **Emitter:** `/build` skill (model-authored append, sub-step 4.9).
- **Consent:** unconditional.
- **Consumers:** `${CLAUDE_PLUGIN_ROOT}/scripts/progress_guardian.py --pre-pr` (fails closed on a runtime-surface change with no matching entry), `skills/performance-metrics/SKILL.md`.

---

## `override-audit.jsonl`

Audit trail for `/code-review --force --reason "<text>"`, which skips all
gates and the documentation-only short-circuit.

| Field | Type | Values / source |
| --- | --- | --- |
| `timestamp` | string | ISO-8601 |
| `branch` | string | Current git branch |
| `triggeredBy` | string | Always `--force` |
| `reason` | string | Value of `--reason` (required, human/agent-authored) |
| `targetFiles` | array of string | Files the forced review targeted |
| `gatesSkipped` | array of string | e.g. `["lint", "type-check", "secret-scan", "semgrep", "pipeline-red"]` |

- **Emitter:** `/code-review` skill (model-authored append, step 2).
- **Consent:** unconditional.
- **Consumers:** `skills/code-review/SKILL.md`, `docs/code-review-process.md`.

---

## `eval-variance.jsonl`

Multi-trial pass@k stability trend for `/agent-eval` fixtures.

| Field | Type | Values / source |
| --- | --- | --- |
| `recorded_at` | string | ISO-8601 UTC |
| `schema` | string | `eval-variance/v1` |
| `trials` | integer | Number of trials in this run |
| `pairs_evaluated` | integer | Fixture/agent pairs evaluated |
| `flaky_count` | integer | Pairs that neither always passed nor always failed |
| `mean_pass_at_k` | number | Mean pass@k across evaluated agents |

- **Emitter:** `scripts/eval_variance.py --append`.
- **Consent:** unconditional (eval infra, not user-session telemetry).
- **Consumers:** `skills/agent-eval/SKILL.md`.

---

## `eval-ablation.jsonl`

Causal per-agent ablation evidence from `/agent-eval --ablation <agent>` (#868):
a controlled baseline-vs-ablated integration-tier delta (issues caught,
`testCommands` results, token cost), not accumulated usage data.

| Field | Type | Values / source |
| --- | --- | --- |
| `schema` | string | `eval-ablation/v1` |
| `recorded_at` | string | ISO-8601 UTC |
| `ablated_agent` | string | Target agent name |
| `fixtures` | array of strings | Integration fixtures exercised |
| `model` | string | Model version(s) used for orchestrator/builder dispatch — deltas are model-dependent, always recorded |
| `baseline` | object | `{issues_caught, test_commands: [{command, exit_code}], tokens, grade}` — full roster arm |
| `ablated` | object | Same shape as `baseline` — roster-minus-target-agent arm |
| `delta` | object | `{issues_caught, test_commands_passed, tokens}` (ablated − baseline) |
| `verdict` | string | e.g. `"no measured impact — supports drop"` / `"agent is load-bearing — retain"` / `"baseline failed — inconclusive"` |

- **Emitter:** `plugins/dev-team/scripts/eval_ablation.py --mode agent` (moved from `scripts/` in #1653).
- **Consent:** unconditional (eval infra, not user-session telemetry); opt-in/label-gated dispatch per the live-eval cost policy (#134) — the record is only ever written after an explicit operator-confirmed live run.
- **Consumers:** `skills/harness-audit/SKILL.md` (Step 3 drop-candidate recommendations cite the measured delta/verdict when a record exists).

---

## `refactor-freeze.jsonl`

Audit log for the tests-frozen-during-REFACTOR invariant (`#813`) — both the
enforcement decision and any fail-open diagnostic. Extended by `#906` with
`bash-freeze`, the preventive PreToolUse(Bash) sibling of `freeze`.

| Field | Type | Values / source |
| --- | --- | --- |
| `timestamp` | string | ISO-8601 |
| `hook` | string | `freeze` \| `bash-freeze` \| `revert` |
| `event` | string enum | `block` \| `fail-open` \| `revert` \| `remove` |
| `file` | string, optional | File path involved |
| `step` | string, optional | Plan step label |
| `reason` | string, optional | Fail-open diagnostic (existing precedent — internal-error text, not a rule ID; unchanged by #859) |

- **Emitter:** `hooks/refactor_test_freeze_guard.py::audit()`, `hooks/refactor_test_revert_guard.py` and `hooks/refactor_test_bash_guard.py` (both via the same `audit()` import).
- **Consent:** unconditional (fails open, audits itself).
- **Consumers:** none automated yet; inspected manually when the freeze invariant is investigated.

---

## `contract-version-guard-audit.jsonl`

Audit log for release-please's bypass of the security-primitives-contract
version-bump requirement.

| Field | Type | Values / source |
| --- | --- | --- |
| `ts` | string | ISO-8601 UTC |
| `bypass` | boolean | Always `true` |
| `reason` | string | Always `release-please-actor` |
| `github_actor` | string | `$GITHUB_ACTOR` env value |
| `git_email` | string | `$GIT_AUTHOR_EMAIL` env value |

- **Emitter:** `hooks/contract_version_guard.py::_log_bypass()`.
- **Consent:** unconditional.
- **Consumers:** none automated yet; CI-only diagnostic trail.

---

## `learning-loop-state.json`

Not JSONL — a single current-value JSON file: a counter gating when
`session_learning_trigger.py` dispatches background session analysis.

| Field | Type | Values / source |
|---|---|---|
| `counter` | integer | Turns since the last dispatch |

- **Emitter:** `hooks/session_learning_trigger.py::_write_state()`.
- **Consent:** unconditional (internal scheduling state, no content).
- **Consumers:** `hooks/session_learning_trigger.py` itself (read on next fire).

---

## `pending-review.jsonl`

Queued findings from the background session-analysis dispatch, before
`/session-review` consumes them.

| Field | Type | Values / source |
| --- | --- | --- |
| `queued_at` | string | ISO-8601 UTC |
| `source` | string | Always `session-learning-trigger` |
| `session_id` | string, optional | Session ID when available |
| `findings` | array of object | Each: `lever`, `evidence`, `target_artifact`, `proposed_change`, `route` |

- **Emitter:** background `claude --print` run dispatched by `hooks/session_learning_trigger.py::_dispatch_background_analysis()`, writing via `session-analysis` agent output.
- **Consent:** unconditional (dispatch happens automatically; content is model-authored analysis, not raw session data).
- **Consumers:** `/session-review` skill.

---

## `.claude/metrics/{date}-task-log.jsonl` (e.g. `2026-02-20-task-log.jsonl`)

Self-reported per-task completion log, one file per calendar date.

| Field | Type | Values / source |
| --- | --- | --- |
| `timestamp` | string | ISO-8601 |
| (task-specific fields) | — | Tokens, cost, agents used, rework cycles, hallucination events — see `skills/performance-metrics/SKILL.md` for the full field list |

- **Emitter:** `/performance-metrics` skill (model-authored append at task completion), via `hooks/task_completion_metrics.py`.
- **Consent:** gated by `telemetry_consent.is_enabled()` (`~/.claude/telemetry.json` `{"enabled": true}`, home-scoped) — no longer unconditional as of Slice 2 (#1406).
- **Consumers:** `skills/harness-audit/SKILL.md` (self-reported half of the harness-audit join, alongside `session-digest.jsonl`'s real-session half), `skills/governance-compliance/SKILL.md`.

---

## `gherkin-derive-effectiveness.jsonl`

Per-scenario roll-up correlating a `/gherkin-derive`-discovered surface with
whatever coverage/mutation-delta data the calling workflow already measured,
so there is a signal on whether BDD-derived scenarios track real
coverage/mutation movement (issue #1296). One record per scenario per
roll-up run — not deduplicated across runs, since coverage/mutation deltas
are re-measured every convergence iteration.

| Field | Type | Values / source |
| --- | --- | --- |
| `surface` | string, nullable | The discovered surface name/path from `gherkin.md`'s surface-inventory table |
| `discovery_source` | string, nullable | `openapi` \| `route` \| `test` \| `signature` (per `/gherkin-derive` Step 2), as recorded in the inventory |
| `provenance` | string, nullable | `specification` \| `characterization`, as recorded in the inventory |
| `binding_mode` | string, nullable | `none` \| `xunit-with-annotations` \| `bdd-runner` |
| `bound_story` | number or string, nullable | The Story/issue id from `gherkin-bindings.json`, when that file exists for the run (only produced by `/gherkin-public`) |
| `coverage_delta` | object, nullable | `{line_pct, branch_pct}` — workflow-level delta between the two coverage snapshots passed to the roll-up, not an isolated per-scenario attribution (no finer-grained mapping exists today) |
| `mutation_delta` | object, nullable | `{survivors_after_delta}` — workflow-level survivor-count delta, same caveat as `coverage_delta` |

- **Emitter:** `plugins/dev-team/scripts/gherkin_effectiveness_rollup.py`, invoked from `/quality-targets-converge` Step 6b after each convergence iteration's re-measure, when `gherkin.md` exists for the workflow slug.
- **Consent:** unconditional (derived metrics only; no prompt/file-content capture).
- **Consumers:** none yet — this is the roll-up a future `/harness-audit`-style review reads to compare BDD-derived vs. hand-written test effectiveness.

---

## Benefit-measurement streams (#2201)

**Added by #2201** (epic #2200, slice 0). Observational JSONL streams that
make post-merge benefit numbers for epics #2164 and #2172 exist. Each row is
written fail-open by `hooks/lib/instrument_log.py` (never affects stdout, exit
code, or control flow) and carries `ts`, `plugin_version`, and, when the
emitter has one, `session_id`. Hook emitters read `session_id` from the hook
payload. The CLI emitters (`verdict_scope.py`, `checkpoint_abort.py`, `render_tiered_findings.py`) read it
from `CLAUDE_CODE_SESSION_ID`, then `CLAUDE_SESSION_ID`, and omit the field when
neither is set. They are **separate from `boundary-events.jsonl`**
on purpose: a `record` row there is read by the review-gate corroboration path,
so measurement rows must not share it. Counts, enums and lens/agent names only.

| Stream | Emitter | Fields | Answers |
|---|---|---|---|
| `subagent-stops.jsonl` | `hooks/subagent_completion_guard.py` (every `SubagentStop`) | `classification` (`clean` \| `empty-final-turn` \| `truncated-final-turn` \| `unreadable`), `agent_id` (when the payload carries one) | The completion-guard divergence rate's denominator. `boundary-events.jsonl` only carries the two non-clean classes, so a rate was not computable before. |
| `skill-injection.jsonl` | `hooks/subagent_skill_context.py` (when a hint is injected) | `agent_type`, `skills` (list), `added_chars` | Injection overhead (`added_chars`) and the denominator for uptake; uptake itself is read from `Skill` tool calls in the subagent transcripts (`scripts/lib/session_log`). |
| `ledger-skips.jsonl` | `scripts/verdict_scope.py` (every CLI consult) and `hooks/checkpoint_dispatch_instrument.py` (every scope-marked review-lens dispatch, `source: "dispatch-hook"`) | `candidate_pairs`, `skipped_pairs`, `fully_skipped_lenses` (list), `session_id` | Realized delta-scoping skip rate = `skipped_pairs / candidate_pairs` over `source: "consult"` rows only. `dispatch-hook` rows are written for every scope-marked dispatch, but the marker already lists only the files the consult left to dispatch, so they count pairs the ledger could still have cleared (consult missed or stale); never use them as the skip rate and never sum across sources. Previously only printed to stdout. |
| `checkpoint-aborts.jsonl` | `scripts/checkpoint_abort.py`, and `hooks/review_verdict_recorder.py` (one `source: "stop-hook"` row per parsed lens result: whether that result alone trips the abort rule; `deferred_lenses` is always empty there) | `mode: "abort"`: `aborted`, `triggering_agent`, `deferred_lenses`. `mode: "outcome"`: `aborted`, `redispatched`, `findings`, `blocking_findings`, `outcome`. Both modes: `session_id` | Abort frequency, deferred-lens yield (`outcome` rows with `aborted` and `redispatched`), previously only printed. Filter on `source`: `checkpoint` rows carry the round's real `deferred_lenses`; `stop-hook` rows are per-result with `deferred_lenses` always empty, so use them only for per-result trip frequency. |
| `review-report-sizes.jsonl` | `skills/code-review/scripts/render_tiered_findings.py` (every successful render, `--expand` or not; re-renders of one round write identical rows). `session_id` comes from `--session`, else `$CLAUDE_CODE_SESSION_ID`, else `$CLAUDE_SESSION_ID`; when none is set the row has no `session_id` key and the metric leaves it out. | `findings`, `untiered_bytes`, `tiered_bytes` (UTF-8 bytes of the untiered report, full message and suggested fix inline, and of the Tier-1 report) | Tiered-findings report-size cut = `(untiered_bytes - tiered_bytes) / untiered_bytes` per round, leaving out `findings: 0` rounds. Two rows in one session with identical findings and sizes count once. Previously measured by hand once. |
| `tiered-renders.jsonl` | `skills/code-review/scripts/render_tiered_findings.py` (every successful render of a report with at least one finding; `session_id` from `--session`, else `CLAUDE_CODE_SESSION_ID`, else `CLAUDE_SESSION_ID`) | `report` (12-hex digest of the round's finding ids, no paths or text), `findings`, `expand` (`none` \| `one` \| `all`) | Expand rate = reports with any `expand` other than `none` over distinct (`session_id`, `report`) pairs. Renders of one report share its key, so a report counts once however often it is re-rendered. Confound: the key hashes only finding ids, so two rounds in one session with identical finding sets count as one report. |
| `regulator-decisions.jsonl` | `hooks/bash_regulator.py` (every Bash call while `DEV_TEAM_REGULATOR` is on) | `mode` (`advisory` \| `enforce`), `decision` (`allow` \| `ask` \| `deny` \| `fall-through`), `rules` (deciding rule ids, no command text), `agent_type` (`main` for the main session), `permission_mode` | Share auto-allowed = `allow` rows over all rows. `fall-through` means no rule decided and normal permissions applied. |

### Instrument audit (#2201)

Static audit of each instrument; the per-session confirmation the issue also
asks for (≥ 3 real sessions, IDs listed on #2200) must be run on the
maintainer's machine after these emitters ship.

| Instrument | Finding | Action |
|---|---|---|
| `review-verdicts.jsonl` | Rows are written only when the dispatch prompt carries the scope marker (`review_verdict_recorder.py`; the marker may sit anywhere on its line, and the recorder reads the subagent's own transcript, located from the payload's `agent_id`, because the payload's `transcript_path` is the parent session's); a dispatch without it emits a `boundary-events.jsonl` `record` row with `matched_rule: "missing-scope-marker"`. | None; count those `boundary-events.jsonl` rows as the ledger-coverage gap. |
| `acceptance-examination-<plan>.json` (`.claude/memory/`) | The record is written only when the first user turn of an `acceptance-examiner` transcript carries the plan marker (`acceptance_examination_recorder.py`; the recorder reads the subagent's own transcript, located from the payload's `agent_id`). A dispatch without the marker writes no record and emits a `boundary-events.jsonl` `record` row with `matched_rule: "missing-plan-marker"`. A forbidden read or state-changing command (found by pattern) emits one `record` row with `matched_rule: "examiner-forbidden-read"`. | None; count the `missing-plan-marker` rows as the record-coverage gap. The gate refuses when the record is absent. |
| `ledgerSkipped` / `fullySkippedLenses` | Returned on stdout only; the model-run consult can silently not happen. | New `ledger-skips.jsonl`, also written by the dispatch hook so the stream does not depend on the model. |
| `checkpoint_abort.py` | Outcomes printed only; the model-run check can silently not happen. | New `checkpoint-aborts.jsonl`, also written per lens result by the recorder hook. |
| `subagent_skill_context.py` | No signal of injection or of a skill being loaded. | New `skill-injection.jsonl`; "loaded" is derived from subagent transcripts. |
| `render_tiered_findings.py` | Report sizes printed only; one round measured by hand. | New `review-report-sizes.jsonl`, one row per successful render. |
| `subagent_completion_guard.py` | Emits `empty-final-turn` / `truncated-final-turn` to `boundary-events.jsonl` (`decision: "record"`); `clean`/`unreadable` silent. | New `subagent-stops.jsonl` with every classification. |
| `render_tiered_findings.py --expand` | Expansions printed only; nothing counted how often a reader expanded a Tier-1 line. | New `tiered-renders.jsonl`, one row per render, so the rate has its denominator. |

Consent gating: none beyond the existing per-project `.claude/metrics/`
location; rows are local files and are never transmitted.

---

## `review-findings.jsonl`

One row per review finding recorded at a `/build` inline checkpoint. It ranks
`(lens, category)` by frequency and first-pass-fix rate, and feeds
`scripts/lint_candidates.py`.

| Field | Type | Values / source |
| --- | --- | --- |
| `ts` | string | ISO-8601 UTC |
| `lens` | string | Review agent name |
| `category` | string | Finding category (a taxonomy tag, not message text) |
| `severity` | string | `error` \| `warning` \| `suggestion` \| `unknown` |
| `iteration` | integer | Checkpoint fix-loop iteration, starting at 1 |
| `fixed` | boolean | Whether the finding was fixed in that iteration |

- **Emitter:** `scripts/review_findings_log.py append`, called from `skills/build/SKILL.md`'s checkpoint step. Fail-open: a write error never blocks the phase.
- **Consent:** unconditional (counts and enums only).
- **Consumers:** `scripts/review_findings_log.py report`; `scripts/lint_candidates.py` (see `skills/code-review/SKILL.md`, "Lint candidate finder").

---

## `post-lint.jsonl`

One row per run of the opt-in post-edit lint hook (`DEVTEAM_POST_LINT=1`; see
[`docs/post-edit-lint-hook.md`](../docs/post-edit-lint-hook.md)). A hook that is off writes nothing.

| Field | Type | Values / source |
| --- | --- | --- |
| `ts` | string | ISO-8601 UTC |
| `session` | string | Claude Code session id, or `unknown` when the hook input has none |
| `ext` | string | Lower-case extension of the edited file (for example `.js`), empty when unknown |
| `wall_ms` | integer | Wall time of the whole hook run, in milliseconds |
| `outcome` | string | `blocked`, `clean`, `skipped`, `failed-open`, or `capped` |

- **Emitter:** `hooks/post_lint.py::record_metrics()` (locked append; a write failure never changes the hook verdict).
- **Consent:** unconditional once the hook is enabled. Rows carry no file paths, findings, or messages.
- **Consumers:** none automated yet; the p50/p95 `wall_ms` per `ext` backs the typed-lint latency budget.

---

## Adding a new stream

1. Name it `.claude/metrics/<name>.jsonl` (or `.json` for a single-current-value
   file) — one stream per concern, matching existing precedent.
2. Append-only, compact JSON (`separators=(",", ":")`) + trailing newline for
   JSONL streams.
3. Rule IDs / counts / enums only — never command text, prompt text, file
   contents, or incidental free text.
4. Add a section to this file with the same shape as the ones above
   (fields/types, emitter, consent gating, consumers) in the same PR that
   introduces the emitter — the coverage test in
   `tests/hooks/test_boundary_events.py` enforces this.

---

## `autoship-log.jsonl`

One record per `/autoship` dispatch-unit outcome (a solo issue or a batch),
plus one `round_summary` event per round. Every record is appended via the
shared `hooks/lib/autoship_log.py` appender (its `--json`/`--json-file`
CLI), which stamps `logged_at` regardless of which of the three shapes
below the caller passes it — the library itself is schema-agnostic; the
shape is entirely determined by `/autoship`'s own SKILL.md (Steps 3f/4).

**Solo entry** — one record per solo-dispatched issue:

| Field | Type | Values / source |
| --- | --- | --- |
| `logged_at` | string | ISO-8601 (UTC) — stamped by `autoship_log.py` |
| `round_id` | string | ISO-8601 timestamp generated once at round start (before Step 1) |
| `issue` | integer | The dispatched issue number |
| `status` | string enum | `shipped` \| `failed` \| `unrecognized` \| `blocked` |
| `blocked_reason` | string, nullable | The extracted stakeholder question (`blocked`), the Step-3d.1-synthesized classifier-verdict string (`failed`/`unrecognized`), or `null` for `shipped` |

**Batch entry** — one record per batch dispatch unit, never one per member
issue, applying identically across every outcome (`shipped`, `blocked`,
`failed`, and `unrecognized` alike):

| Field | Type | Values / source |
| --- | --- | --- |
| `logged_at` | string | ISO-8601 (UTC) — stamped by `autoship_log.py` |
| `round_id` | string | Same round-start timestamp as any solo entry logged the same round |
| `batch_id` | string | e.g. `grp-101` — `autoship_group.py`'s deterministic batch id |
| `issues` | array of integer | Every member issue number |
| `status` | string enum | `shipped` \| `failed` \| `unrecognized` \| `blocked` |
| `blocked_reason` | string, nullable | Same convention as the solo entry's field, applied to the whole batch |

**`round_summary` event** — one per round, appended after Step 3's
per-dispatch-unit loop ends (skipped in `--dry-run`):

| Field | Type | Values / source |
| --- | --- | --- |
| `logged_at` | string | ISO-8601 (UTC) — stamped by `autoship_log.py` |
| `round_id` | string | Same round-start timestamp as this round's solo/batch entries |
| `event` | string | Always `"round_summary"` — distinguishes this record from a solo/batch entry above |
| `processed_units` / `processed_issues` | integer | Dispatch units Step 3c actually dispatched this round / their total member-issue count |
| `discovered_units` / `discovered_issues` | integer | Every dispatch unit `autoship_queue.py` produced this round (`queue` + `deferred` combined) / their total member-issue count |
| `deferred_units` / `deferred_issues` | integer | Dispatch units left in `deferred` / their total member-issue count (a solo unit counts as 1) |
| `blocked_pending_confirmation_units` / `blocked_pending_confirmation_issues` | integer | Proposed batches Step 2c actually blocked pending human confirmation this round / their total member-issue count — always present, `0` when Step 2b/2c never ran or blocked nothing |
| `cost_usd` | number | Accumulated round cost |
| `status` | string enum | `complete` \| `cost_cap_reached` \| `dry_run` \| `no_eligible_issues` \| `no_unit_fits_cap` \| `blocked_pending_confirmation` |

- **Emitter:** `hooks/lib/autoship_log.py` called from the `/autoship` skill (Step 3f for solo/batch entries, Step 4 for the `round_summary` event).
- **Consent:** unconditional (cost/count aggregates and enum values only — no prompt text or file contents).
- **Consumers:** `/cost-report`, `/telemetry` (aggregate reporting).

---

## `workflow-states.jsonl`

**Added by #1166.** Event-sourced workflow lifecycle stream for orchestrated
flows (`/ship`, `/autoship`, `/build`): persists only state-*transition*
events. Current state and per-state dwell time are always **derived** by
replaying the stream for a given `session_id` — never stored — per the
event-sourcing discipline in the competitive analysis this issue is drawn
from. Canonical (informational, not enforced) lifecycle: `SPEC -> PLAN ->
BUILD -> REVIEW -> COMMIT -> PR`.

| Field | Type | Values / source |
| --- | --- | --- |
| `ts` | string | ISO-8601 UTC `%Y-%m-%dT%H:%M:%SZ` |
| `workflow` | string | Orchestrated flow name, e.g. `ship`, `autoship`, `build` |
| `prior_state` | string, optional (`null` for the initial transition) | State the workflow was in before this transition |
| `new_state` | string | State the workflow is entering |
| `plugin_version` | string | From `.claude-plugin/plugin.json` |
| `session_id` | string, optional | Opaque per-session ID — enables joins with `boundary-events.jsonl` and `cost-metering.jsonl` |

- **Emitter:** `hooks/lib/workflow_state.py::emit_state_transition()`, invoked via its `record` CLI subcommand as a model-authored append at each phase boundary in `/ship`, `/autoship`, and `/build` (same convention as `review-value.jsonl`/`verify-log.jsonl`).
- **Consent:** unconditional (workflow/state names + counts only — no prompt text or file contents).
- **Derivation:** `hooks/lib/workflow_state.py::derive_current_state()` and `compute_dwell_times()` (also exposed via the `report` CLI subcommand) replay a session's transitions — never a stored snapshot.
- **Consumers:** `skills/run-report/SKILL.md` (#1167), `skills/session-review/SKILL.md`, `skills/harness-audit/SKILL.md`, `skills/cost-report/SKILL.md`.

---

## `iteration-journal.jsonl`

**Added by #1168.** Hard per-iteration decision journal for the autonomous
`/autoship`/`/ship` loops: one entry per round/iteration recording what was
attempted, its outcome, and the next action — the accountability record an
autonomous run needs to be debuggable after the fact. Unlike
`workflow-states.jsonl`'s phase transitions, this stream is not derived; each
entry is a durable, once-written decision note.

| Field | Type | Values / source |
| --- | --- | --- |
| `ts` | string | ISO-8601 UTC `%Y-%m-%dT%H:%M:%SZ` |
| `round_id` | string | Identifier for the current round/iteration (`/autoship`'s round_id, or `/ship`'s issue identifier) |
| `attempted` | string | Short structured note — what was attempted this iteration (deliberate, agent-authored rationale, not incidental free text — same precedent as `config-changelog.jsonl`'s `description`) |
| `outcome` | string | Short structured note — what happened |
| `next_action` | string | Short structured note — what happens next |
| `plugin_version` | string | From `.claude-plugin/plugin.json` |
| `session_id` | string, optional | Opaque per-session ID — enables joins with `boundary-events.jsonl` / `cost-metering.jsonl` |

- **Emitter:** `hooks/lib/iteration_journal_gate.py::record_iteration_entry()`, invoked via its `record` CLI subcommand as a model-authored append in `/autoship`'s per-issue loop (Step 3) and `/ship`'s per-phase loop, before the corresponding `check` subcommand gates advancement.
- **Gate:** `hooks/lib/iteration_journal_gate.py::check_iteration_journal()` (`check` CLI subcommand) hard-blocks advancement to the next issue/iteration — exit 1 — unless >=1 entry exists for the current `round_id`; a block also emits a `boundary-events.jsonl` event (`hook: iteration_journal_gate`, `decision: block`, `matched_rule: iteration-journal-missing`). This is a skill-level check-before-advance (mirroring `verify-log.jsonl`'s `progress_guardian.py --pre-pr` pattern), not a `settings.json` PreToolUse/PostToolUse registration — `/autoship`'s and `/ship`'s loop advancement is model-authored control flow inside a skill, not a tool call the harness intercepts at a distinct boundary. Complements, does not replace, the advisory plan-step-keyed `progress-guardian` agent.
- **Consent:** unconditional (a deliberate per-iteration accountability record, not passive usage telemetry).
- **Consumers:** `skills/autoship/SKILL.md`, `skills/ship/SKILL.md`, joinable with `skills/run-report/SKILL.md` (#1167) via `round_id`/`session_id`.

---

## `xunit-v3-shim-decisions.json`

**Added by #1791.** Not JSONL — a single current-value JSON object keyed by test
project name, holding the operator's chosen remediation when xunit.v3
constructs block the Stryker v2 shim. This is the enforcement record, not
telemetry: `stryker_xunit_shim_guard.py` blocks every `dotnet-stryker` run
against a blocked project until an entry covering the current blocker set
exists, which is what makes the always-ask gate a guarantee rather than hook
stdout an agent may paraphrase or skip.

Each value:

| Field | Type | Values / source |
| --- | --- | --- |
| `project` | string | Test project name (the real test `.csproj` stem) |
| `choice` | string | `port` \| `exclude` \| `skip` \| `degrade` — the four documented remediations; any other value is rejected at write time |
| `fingerprint` | string, required | 16-hex digest over the blocker set's `file::construct` pairs (line numbers deliberately excluded). Scopes the decision to the blockers the operator actually saw; a mismatch — or an absent value, which would make the entry a blanket answer — re-asks |
| `files` | array of string | Flagged files the choice covers, project-relative |
| `note` | string, nullable | Operator rationale, when given |
| `recorded_at` | string | ISO-8601 UTC `%Y-%m-%dT%H:%M:%SZ` |

- **Emitter:** `hooks/lib/xunit_v3_operator_gate.py::record_decision()`, invoked
  via its `record` CLI subcommand after the operator answers the gate.
- **Gate:** `hooks/lib/xunit_v3_operator_gate.py::decision_for()`, read by
  `hooks/stryker_xunit_shim_guard.py` (PreToolUse on `Bash`). No covering entry
  → exit 2 with the operator question as the block body. Fails closed on every
  axis: a fingerprint mismatch, an absent fingerprint, and a stored `choice`
  outside the four all re-ask rather than letting a run proceed unasked.
- **Consent:** unconditional (an explicit operator decision record, not passive
  usage telemetry).
- **Consumers:** `hooks/stryker_xunit_shim_guard.py`,
  `skills/mutation-testing/scripts/mutation_feasibility_gate.py` (same question
  payload), `skills/stryker-xunit-v2-shim/SKILL.md` Step 1a. No path override
  (#1870 dropped `DEV_TEAM_XUNIT3_SHIM_DECISION_FILE` entirely — no legitimate
  caller needs runtime relocation of the store).
- **Audit trail (#1870):** every `record_decision()` write and every
  `decision_for()` honor (a stored decision covering the current question,
  about to drive the guard's outcome) also emits a `boundary-events.jsonl`
  entry — `matched_rule` of `xunit-v3-shim-decision-record-<choice>` or
  `xunit-v3-shim-decision-honor-<choice>`, `subject_hash` bound to the
  question's `fingerprint` — so a self-recorded choice is visible in the same
  stream the review-gate corroboration mechanism is audited from.
