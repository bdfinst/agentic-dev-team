# Code review process

How `/code-review` (and its alias `/review`) works end-to-end, from invocation to final report. This page includes the auto-fix loop and the artifacts it produces.

> **Authoritative source**: the skill spec at [`skills/code-review/SKILL.md`](https://github.com/bdfinst/agentic-dev-team/blob/main/plugins/dev-team/skills/code-review/SKILL.md). This document is a reader-friendly walkthrough. It links to the spec, rubric, template, and output format for details.

**On this page**: [What it does](#what-it-does) · [Invocation](#invocation) · [Options](#options) · [Pipeline](#pipeline) · [Artifacts](#artifacts) · [Customization points](#customization-points) · [Relationship to other workflows](#relationship-to-other-workflows) · [Concurrent use](#concurrent-use) · [References](#references)

## What it does

`/code-review` is an **orchestrator-only** workflow. It does not review code itself. It dispatches a suite of focused review agents in parallel and aggregates their structured findings. It optionally auto-fixes actionable issues in a bounded loop. It produces a health-scored report.

It follows the [Minimum CD agent configuration](https://migration.minimumcd.org/docs/agentic-cd/agent-configuration/) pattern. The pattern delegates all semantic analysis and minimizes the context passed to each agent. It runs cheap deterministic checks before spending tokens on AI. It returns structured results.

## Invocation

```bash
/code-review                    # auto-scope
/code-review --path src/auth    # targeted directory
/code-review --since main       # everything changed since ref
/code-review --all              # full repository
/code-review --agent test-review  # single agent (delegates to /review-agent)
/code-review --json             # machine-readable output (CI)
/code-review --background       # drift review (no gates, structural agents only)
/code-review --deep             # verify each error/warning issue; refuted issues leave the score
/code-review --force --reason "release freeze"  # skip gates, logged
```

See [Options](#options) for each flag's default and when to use it. The [skill spec](https://github.com/bdfinst/agentic-dev-team/blob/main/plugins/dev-team/skills/code-review/SKILL.md#parse-arguments) has the full argument list.

## Options

Each row gives the behavior when the option is absent. Flags go on the command line. Variables go in the environment Claude Code starts in.

| Option | Default | Use it when |
| --- | --- | --- |
| `--agent <name>` | All enabled agents | You want one named agent, not the whole panel. It delegates to `/review-agent`. |
| `--since <ref>` | Off (auto-scope) | You want every file changed since a ref, such as `main`. A ref other than the default branch skips the [branch update](#1a-bring-the-branch-up-to-date). |
| `--path <dir>` | Off (auto-scope) | You want one directory, not the changed files. It wins over `--since` and `--all`. |
| `--all` | Off (auto-scope) | You want the full repository although uncommitted changes exist. A repository over 500 files engages sliced mode. |
| `--slice <N>` | Off (sliced mode auto-engages on a full-repository scope over 500 files, 50 files per slice). | You want sliced review at any repository size, or a cap other than 50 files per slice. Each slice is module-aligned. |
| `--resume` | Off | A sliced run stopped part way and you want to skip the slices whose section artifact is on disk. It applies to sliced runs only. |
| `--no-slice` | Off | You want the single-pass review of a full repository over 500 files. Without it, that size engages sliced mode. |
| `--json` | Off (prose report) | A CI job or script reads the result. It never prompts and changes no code. |
| `--expand <finding-id>\|all` | Off (Tier-1 report only) | You know a finding id from this same run and want its full message and fix. A separate later run repeats the full dispatch, and its ids can differ. |
| `--pdf` | Off | You want a PDF copy of the durable report. It does nothing when no report file is written (`--json` or `--internal`). |
| `--internal` | Off (the report is written to `.dev-team-reports/code-review.md`) | Another workflow, such as `/build` or `/test-improve`, calls the review and needs no report file. Do not use it by hand. |
| `--init-risks` | Off | You want a starter `ACCEPTED-RISKS.md`. It exits non-zero and changes nothing when the file exists. |
| `--force` | Off (gates run) | A gate blocks a review that you must run, such as in a release freeze. It also forces a full review of a documentation-only change, and it needs `--reason`. |
| `--reason "<text>"` | None | You pass `--force`, which requires it. The text goes to `.claude/metrics/override-audit.jsonl`. |
| `--static-analysis` / `--no-static-analysis` | Auto (on when tools are detected) | You want to force the [static analysis pre-pass](#2b-static-analysis-pre-pass) on, or off although tools exist. Pre-pass findings reach each agent as issues already reported. |
| `--background` | Off | You want a drift review of the default branch: `doc-review`, `arch-review`, `naming-review`, and `structure-review` only. It skips pre-flight gates and cannot combine with `--deep`. |
| `--deep` | Off | You suspect false alarms or missed defects and accept the extra dispatches (see [step 5d](#5d-refute-pass---deep)). It adds a gap sweep (one `correctness-review` dispatch) and one verifier dispatch per `error` or `warning` issue, except review-manipulation issues and issues refuted in an earlier round; a sliced review ignores it, and `--background` rejects it. |
| `DEV_TEAM_MAX_PARALLEL_REVIEW_AGENTS` | `10` | You want a different ceiling on how many agents run in one wave. A value that is empty, too long, or not a positive integer falls back to 10. |
| `DEV_TEAM_REVIEW_CONTEXT_PACK` | Off (unset) | You want one shared context pack for the panel, not a file read by each agent. Set it to `on`; it is off by default because the measured saving is small. |
| `DEV_TEAM_REVIEW_FOCUS` | Off (unset) | You want `correctness-review` to get a focus list of removed hunks and changed-symbol call sites (see [step 4](#4-dispatch-agents-in-parallel)). Set it to `on` in the environment Claude Code starts in, because a prefix on the slash command does not set it. |
| `PR_GATE_BYPASS_REASON` | Unset (the pre-PR gate applies) | You must open a PR without a passing review, such as for a hotfix. Any non-empty value lets `gh pr create` run and logs the reason, as [Reasoned bypass](#reasoned-bypass-pr_gate_bypass_reason) describes. |

## Pipeline

```mermaid
%%{init: {'theme': 'base', 'themeVariables': {'primaryColor': '#dbeafe', 'primaryTextColor': '#1e3a5f', 'primaryBorderColor': '#3b82f6', 'lineColor': '#64748b', 'secondaryColor': '#f1f5f9', 'tertiaryColor': '#e0f2fe', 'background': '#ffffff', 'mainBkg': '#dbeafe', 'nodeBorder': '#2563eb', 'clusterBkg': '#eff6ff', 'clusterBorder': '#bfdbfe', 'titleColor': '#1e3a5f', 'edgeLabelBackground': '#f8fafc'}}}%%
flowchart TD
    A[/code-review invoked/] --> U[1a. Bring the branch up to date]
    U -->|updated, skipped, or up to date| B[1. Determine target files]
    U -->|cannot update| XU[Stop — no review]
    B --> C{Auto-scope}
    C -->|dirty tree| D1[Uncommitted files]
    C -->|clean tree| D2[Full repo]
    D1 --> DC{1d. All files docs-only?}
    D2 --> DC
    DC -->|yes — no --force/--agent/--background| SC[Short-circuit: notice +<br/>call write_pr_review_gate.py + stop]
    DC -->|no| E[1b. REVIEW-CONTEXT.md]
    E --> F[1c. Probe MCP tools]
    F --> G[2. Pre-flight gates]
    G -->|fail| X1[Stop — no agents run]
    G -->|pass| H[2b. Static analysis pre-pass]
    H --> I[3. Select enabled agents]
    I --> J[4. Dispatch agents in parallel]
    J --> K[5. Apply ACCEPTED-RISKS suppression]
    K --> L[5b. Compute health score]
    L --> M{Actionable issues?}
    M -->|no| R[7. Generate report]
    M -->|yes| N[6. Ask: fix or report only?]
    N -->|report only| R
    N -->|fix| O[6a. Review-fix loop<br/>max 5 iterations]
    O --> P{Converged?}
    P -->|yes| R
    P -->|no| Q[Escalate remaining to human]
    Q --> R
    R --> S[8. Save correction prompts]
    S --> T[9. Call write_pr_review_gate.py if applicable]
```

### 1a. Bring the branch up to date

Before it lists or stages any file, `/code-review` updates the branch from `origin/<default>`. A stale base makes reviewers report findings the default branch already fixed. The review-fix loop edits the real branch, so the branch must contain the current base.

- A local-only branch (no upstream, no remote branch, no open PR) is rebased.
- A published branch gets `origin/<default>` merged in, so nothing is force-pushed.
- The step never pushes and never stashes. A dirty tree stops the step and asks you to review without updating or stop.
- A failed fetch or an unfinished earlier update stops the review with a fixed message that names the next action.
- Conflicts are resolved, and the detected tests and lint must then pass before any agent runs. A conflict that needs a judgment call, or a failing test or lint, aborts the update, restores the branch, and stops the review.
- `--background`, `--json`, `--internal`, `--path`, `--all`, and `--since` with a ref other than the default branch skip the update.

After a rebase or merge the report prints an undo line, `git reset --hard <pre_sha>`. It is valid only before the review adds commits. The procedure and the result table are in [`base-sync.md`](https://github.com/bdfinst/agentic-dev-team/blob/main/plugins/dev-team/skills/code-review/base-sync.md).

### 1. Determine target files

File scope is resolved with this priority: `--path` → `--since` → `--all` → **auto-scope**.

Auto-scope (the default) runs `git diff --name-only` plus `git diff --cached --name-only`. If either shows changes, the target set is only those files. If the working tree is clean, the target set is the full repository.

| File count (full-repo mode) | Behavior |
| ----------------------------- | ---------- |
| ≤ 200 | Proceed |
| 201–500 | Warn, proceed |
| > 500 | Engage sliced mode, unless `--no-slice` is set |

Sliced mode reviews the repository in module-aligned slices and is report-only. [`sliced-mode.md`](https://github.com/bdfinst/agentic-dev-team/blob/main/plugins/dev-team/skills/code-review/sliced-mode.md) describes it. Scopes other than a full repository never engage it, whatever their file count.

### 1d. Documentation-only short-circuit

After the target set is known, if **every** file is documentation, `/code-review` short-circuits. It emits `Documentation-only changeset — skipping code review`. When the review is auto-scoped to uncommitted changes or scoped with `--since <base>`, it records a `doc-only` boundary event, so the gate has an audit entry for the skipped agent dispatch. It then calls `write_pr_review_gate.py --overall pass`, which writes the `.pr-review-passed` gate file so the eventual `gh pr create` is not blocked. The writer skips the round ledger only when it accepts the doc-only exemption for the whole branch diff, so an earlier review's round cap cannot refuse the gate. Otherwise it reads the ledger as usual. It then stops before any gate or agent runs. In `--json` mode it emits `{"status": "skipped", "reason": "documentation-only"}`.

Documentation = `.md`/`.mdx`/`.rst`/`.txt`/`.adoc`, `docs/**`, and root docs (`README*`, `CHANGELOG*`, `LICENSE*`, …). The exception is **functional Claude-config markdown** (`.claude/**`, `agents/`, `skills/`, `prompts/`, `knowledge/`, `templates/agents/`, `CLAUDE.md`, `AGENTS.md`). `/code-review` always reviews that markdown. `--force --reason`, `--agent`, and `--background` bypass the short-circuit.

### 1b. Institutional context

If `REVIEW-CONTEXT.md` exists at the repo root, the orchestrator reads its contents and passes them to every agent as "Institutional context provided for this review". A team records domain knowledge, related services, known quirks, or architectural history here that agents cannot discover from code alone. The file is optional.

### 1c. Optional MCP tools

The orchestrator probes for enhanced analysis tools (RoslynMCP, CodeGraph, Repowise, documentation MCP, Semgrep) and records availability. Agents fall back to Glob/Grep/Read when a tool is unavailable. All agents work without these tools. Tool availability appears in the final report.

### 2. Pre-flight gates (fail fast, fail cheap)

Deterministic checks run before any AI agent is invoked. Cheaper checks block expensive ones.

| # | Gate | Tool | Stops on |
| --- | ------ | ------ | ---------- |
| 1 | Lint | `npx eslint` (or project's lint) | errors |
| 2 | Type check | `npx tsc --noEmit` (if `tsconfig.json` exists) | errors |
| 3 | Secret scan | `gitleaks` when installed; otherwise a grep for a hardcoded-key pattern | any match |
| 4 | Semgrep SAST | `semgrep scan --config auto` | ERROR-severity findings |
| 5 | Pipeline-red check | `gh run list` on current branch | failing CI (warn only) |

The pipeline skips missing tools silently. Gate failures stop the pipeline, and no agents run. `--force --reason "<text>"` skips all gates (and the step-1d documentation-only short-circuit) and logs an entry to `.claude/metrics/override-audit.jsonl`. `--background` skips gates entirely.

### 2b. Static analysis pre-pass

If static analysis tools are available (Semgrep, ESLint, TypeScript, Ruff, mypy), they run against the target files and collect structured findings. Three repository scripts also run:

- `repo_invariants.py` checks the repository's own "every X has one matching Y" rules.
- `internal_double_detector.py` finds test doubles of the project's own classes that have no waiver.
- `test_review_mechanics.py` runs once per test file, and only when `test-review` is in the panel. Its result goes to `test-review` alone.

The pipeline **deduplicates results across tools** and injects the findings from the first two scripts into each agent's prompt as pre-confirmed context:

> "These issues were detected by static analysis tools. Do not re-report them. Focus on semantic and architectural concerns."

Unlike pre-flight gates, the pre-pass never stops the pipeline. Its purpose is to give agents a head start. If Semgrep or `gitleaks` already ran in the pre-flight gates, the pre-pass reuses those findings rather than running them again. See [`skills/static-analysis-integration/SKILL.md`](https://github.com/bdfinst/agentic-dev-team/blob/main/plugins/dev-team/skills/static-analysis-integration/SKILL.md) for detection, execution, and deduplication rules.

### 3. Select enabled agents

The roster is the Review Agents list in `knowledge/agent-registry.md`. All listed agents are enabled by default. Five deterministic steps then narrow it:

1. **Scope resolver.** `select_lenses.py` reads the `Scope:` line in each agent file and keeps the agents that match the changed files. Its warnings, such as an agent with no `Scope:` line, appear in the report.
2. **Change-shape gate.** `change_shape.py` drops lenses that cannot apply, such as `performance-review` and `correctness-review` on documentation and configuration changes.
3. **Change-size gate.** For a small diff, `change_size.py` keeps only `security-review`, `correctness-review`, `spec-compliance-review`, and `doc-review` among the agents that have `Scope: always`.
4. **Diff-signal gate.** `change_impact.py` drops `arch-review` when the diff has no architectural signal. It drops `concurrency-review` when the diff has no concurrency primitive.
5. **SQL detector.** `sql_review_roster.py` adds `sql-review` only when the change includes SQL.

`--force` and `--agent` bypass the three gates. A project that lists a React, Vue, or Angular dependency also gets that framework's reactivity agent. No gate drops `doc-review`, which checks README files, API docs, inline comments, and ADRs.

`claude-setup-review`, `token-efficiency-review`, and `ai-provenance-review` are deliberately absent (#1733).

- `claude-setup-review` reviews the **harness** rather than the changeset, so it had nothing to say about a diff. `Scope: always` put it in an 18-lens panel for a two-file JavaScript change in a project with no Claude configuration at all.
- `token-efficiency-review` (CLAUDE.md/rule verbosity, file-size drift) and `ai-provenance-review` (AI-provenance verification debt) review properties of the whole tree, not any single diff. This is the same reason.

The whole-tree `/repo-review` command now dispatches all three. `claude-setup-review` also stays reachable on demand via `/claude-setup-review`.

A project-local `review-config.json` can disable specific agents. `--background` mode restricts the run to `doc-review`, `arch-review`, `naming-review`, and `structure-review`.

### 4. Dispatch agents in parallel

The orchestrator spawns each enabled agent as a sub-agent via the Agent tool. `dispatch_waves.py` splits the roster into waves of at most `DEV_TEAM_MAX_PARALLEL_REVIEW_AGENTS` agents. Each wave goes out in one message, and the next wave starts when the last one returns. Before it builds a prompt, the orchestrator checks the verdict ledger. It skips any file that this agent already passed with the same content, and the report names each skipped pair. Each sub-agent:

- Runs in isolation (context is **not** shared with the parent).
- Receives only the files matching its declared scope (for example, `js-fp-review` gets JS/TS only).
- Receives the minimum context its `Context needs` field requires.

| `Context needs` | Input | When to use |
| ----------------- | ------- | ------------- |
| `diff-only` | Git diff output only | Pattern-matching agents (naming, FP) |
| `full-file` | Complete file contents | Agents needing function-level context |
| `project-structure` | Full files + directory tree | Agents reasoning about architecture |

When the target is the full repository (`--all`, `--path`, or clean auto-scope), agents always receive full files regardless of `Context needs`.

**Model selection** is per agent, not orchestrator-controlled. Each
agent declares `model:` (an alias, a full model ID, or `inherit`) and
`effort:` directly in its frontmatter. This is the native Claude Code sub-agent
contract, and the harness resolves it before dispatch (ADR 0026).

**Focus list for `correctness-review` (opt-in).** With `DEV_TEAM_REVIEW_FOCUS=on`, the orchestrator runs `skills/code-review/scripts/focus_payload.py` and appends its focus list to the `correctness-review` prompt only. The list names each removed hunk and each call site of a changed symbol, so the lens can check what the new code no longer enforces. It is off by default and stays opt-in until the measurement slice decides. It applies to auto-scoped and `--since` runs only, and only when `correctness-review` runs. If the focus script fails, times out, or returns an oversized list, the lens runs without it and the report says `Focus list unavailable: <detail>; correctness-review ran without it.` The verdict ledger does not record the setting: a file that already passed `correctness-review` without the focus list is ledger-skipped on a later focus-on run, so it gets no focus list.

Each agent returns a JSON result: `{agentName, status, modelTier, issues[], summary}`. See [`skills/code-review/output-format.md`](https://github.com/bdfinst/agentic-dev-team/blob/main/plugins/dev-team/skills/code-review/output-format.md).

### 5. Aggregate results

**5a. ACCEPTED-RISKS suppression.** If `ACCEPTED-RISKS.md` exists at the repo root, the orchestrator applies its YAML rules in declaration order. The first matching rule suppresses a finding and emits a one-line audit entry. Expired rules become inert and emit a WARN. Broad rules (wildcard `rule_id` or multi-file globs) emit an informational notice. Schema-invalid rules fail the run. Suppressed findings bypass the fix loop. They appear in a dedicated report section grouped by rule id. See [`knowledge/accepted-risks-schema.md`](https://github.com/bdfinst/agentic-dev-team/blob/main/plugins/dev-team/knowledge/accepted-risks-schema.md).

**5b. Health scoring** per [`knowledge/review-rubric.md`](https://github.com/bdfinst/agentic-dev-team/blob/main/plugins/dev-team/knowledge/review-rubric.md):

| Score | Condition |
| ------- | ----------- |
| 🟢 HEALTHY | 0 fail AND ≤ 2 warn |
| 🟠 NEEDS ATTENTION | 1–2 fail OR 3+ warn |
| 🔴 CRITICAL | 3+ fail OR any `security-review` fail |

**Actionability classification** determines what the fix loop touches.
The loop auto-applies error/warning findings at high or medium confidence.
Everything else (any `confidence: none`, and all suggestions) is report-only.
The canonical rubric (severity × confidence → actionable) lives in the
[review-corrections flow](triage-workflow.md#4-the-review-corrections-flow).

### 5d. Refute pass (`--deep`)

Runs only with `--deep`; without it nothing here runs and no `verdict`, `refuted`, `deep`, or `gapSweep` field appears.

In round 1, a gap sweep runs first. One `correctness-review` dispatch gets the panel's findings and reports only defects they do not hold, at most 8. Its findings join the aggregate as `correctness-review` issues labelled `source: "gap-sweep"`, so the steps below verify them with the rest. The script, files, and wording are in [`references/gap-sweep.md`](../skills/code-review/references/gap-sweep.md).

1. `refute_pass.py select` picks the `error` and `warning` issues to verify and splits them into dispatch waves of at most `DEV_TEAM_MAX_PARALLEL_REVIEW_AGENTS` (default 10). It skips two kinds of issue. Review-manipulation issues (category `A08.review-manipulation`, text in the changed code that tries to steer the reviewer) are never verified and stay scored. Issues carried as refuted from an earlier round are not verified again.
2. Each wave dispatches one `finding-verifier` per issue. The verifier is read-only. It returns a verdict: `CONFIRMED`, `PLAUSIBLE`, or `REFUTED`. It answers `PLAUSIBLE` when it cannot decide.
3. `validate_verdict.py` checks each reply. A `REFUTED` reply must quote a source line of at least 8 characters within 10 lines of the issue. An invalid or missing reply is retried once. If it fails again, the issue stays in the review as `UNVERIFIED`.
4. `refute_pass.py apply` folds the verdicts into the aggregate. A `REFUTED` issue leaves `totals`, `overall`, the fix loop, and the `.pr-review-passed` gate. It stays in `agents[]` and is listed in `refuted[]` with its evidence. The report ends with a `## Refuted` section that says how to score those issues: re-run without `--deep`.

In the fix loop, each round runs the pass again. An issue refuted in an earlier round carries forward and is not verified again. The scripts, files, and wording are in [`references/refute-pass.md`](https://github.com/bdfinst/agentic-dev-team/blob/main/plugins/dev-team/skills/code-review/references/refute-pass.md). The decision to drop refuted issues from the score is in [ADR 0048](https://github.com/bdfinst/agentic-dev-team/blob/main/docs/adr/0048-refuted-findings-leave-the-review-score.md).

### 6. Fix or report only?

If there are zero actionable issues, skip to report generation. Otherwise the orchestrator presents a summary and asks the user:

> **"Fix these issues automatically, or save as report only?"**

- **Fix** → enter the review-fix loop.
- **Report only** → skip to report generation with all findings intact.

**Exception — non-interactive mode**: when `/code-review` runs inside `/build` or `/pr`, `/code-review` skips the prompt and the fix loop runs automatically. The caller already owns the human gate: the Orchestrator's Phase 3 approval for `/build`, and the pre-PR confirmation for `/pr`.

### 6a. Review-fix loop

```
iteration = 1
while actionable_issues > 0 and iteration ≤ 5:
    1. Apply fixes (file-by-file, top-to-bottom by line number)
    2. Run tests; if tests fail, revert the last fix and mark it human-required
    3. Auto-scoped runs only: stage the fixes with git add
    4. Close any fix that lint, type check, tests, and a targeted grep already prove
    5. Re-run only the agents whose issues stay open, against the fix hunks only
    6. Re-aggregate: merge new results with carry-forward passes
    7. Classify the round against the round ledger
    8. iteration += 1
```

Step 3 keeps the staged diff, and so the dispatch evidence for the gate, in step with the fixes. Step 4 is the deterministic-first triage: it spends no agent dispatch on what a tool already proved. After the loop, a closing pass re-dispatches the agents whose findings were fixed, so each one checks the final content.

**Exit conditions**:

| Condition | Outcome |
| ----------- | --------- |
| Zero actionable issues | Converged → generate report |
| From round 2, no new `error` or `warning` finding at high or medium confidence | Converged → generate report. Lower-severity findings go to `corrections/` and the report, and the loop does not chase them |
| Round cap (4 dispatch rounds, counting the first panel) reached with an actionable finding | Escalate remaining issues to human with the round ledger |
| Iteration limit (5) reached | Escalate remaining issues to human |
| Same issues persist after fix attempt | Not converging → exit and escalate |
| Test failure after fix + revert | Mark issue human-required, continue |

The round cap normally binds before the iteration limit. The final report includes a loop table showing iterations, issues fixed, and agents re-run.

### 7. Generate report

Output format depends on the `--json` flag:

- **JSON** — a single aggregated object. It holds `overall`, `agents[]`, `totals`, `topFindings`, `tokenEstimate`, `dispatchFailures`, `escalations`, and `ledgerSkipped`. A non-empty `dispatchFailures`, or a fix loop that exits by escalation, forces `overall` to `fail`. CI can consume it. The object is the only stdout output. The run writes no report file and skips step 8.
- **Prose** — a markdown report following [`knowledge/review-template.md`](https://github.com/bdfinst/agentic-dev-team/blob/main/plugins/dev-team/knowledge/review-template.md). The run also writes it to `.dev-team-reports/code-review.md` unless `--internal` is set. It contains a summary table, pre-flight status, institutional context, issues by file (sorted by severity), a loop iteration table, recommendations, and tool availability.

The report renders each remaining issue (not auto-fixed) as one line with its `severity/confidence`, such as `warning/none`. The fix-loop log marks a fix that broke the tests as `[auto-fix failed — human review required]`.

### 8. Correction prompts

Under `--json`, this step is skipped. Otherwise, for every unfixed actionable issue, plus suggestions worth addressing, the orchestrator writes a correction prompt JSON to `corrections/`. Each prompt includes priority, confidence, category, instruction, context, affected files, and `autoFixResult`. You can address these manually or with [`/apply-fixes`](https://github.com/bdfinst/agentic-dev-team/blob/main/plugins/dev-team/skills/apply-fixes/SKILL.md).

[triage-workflow.md](triage-workflow.md) documents the full lifecycle of these files, from discovery to applied fix. It includes who owns a `corrections/*.json` after its branch merges.

### 9. Pre-PR gate file

The orchestrator never writes `.claude/memory/.pr-review-passed` itself. It calls `skills/code-review/scripts/write_pr_review_gate.py --overall <pass|warn|fail> [--escalated]`, which writes the gate only when the evidence passes:

- The review supplies its own outcome: `overall` (`fail` refuses) and whether step 6a escalated (any escalation refuses). `--json` does not skip this step.
- The script computes the branch-diff hash (`git diff <base>...HEAD`), the same way the PR hook does. An edit or commit after review changes this hash and invalidates the gate.
- The script reads the dispatch ledger through the evidence check it shares with the PR hook (`hooks/lib/pr_review_evidence.py`): no outstanding dispatch failure, and a recent dispatch, for this content, of every lens in the roster it recomputes from the diff. The orchestrator's own choice of lenses is never the roster. A lens that never ran is a coverage gap, so it blocks the gate.

On a refusal it exits 1, names the reason, and removes any gate file an earlier review left. A refusal covers an evidence module that fails to import. In that state the PR hook also blocks every `gh pr create`. A `--agent <name>` review is a partial panel and never opens the gate.

**#1886: the gate moved from `git commit` to `gh pr create`.** `hooks/pre_pr_review.py` reads `.claude/memory/.pr-review-passed` at PR-creation time. The hash binds to the branch's diff vs. its base (`branch_diff_gate_hash()`), not the staged-patch hash (`review_gate_hash()`) that the retired `.review-passed` used. `hooks/pre_commit_review.py` (the former reader of `.review-passed`) is now a documented no-op. This step no longer writes `.review-passed`, and nothing reads it.

**Dependency-only exemption.** `gh pr create` passes without a gate file when the branch diff changes only dependency manifests, lockfiles, and documentation, with at least one dependency file. The set is a closed list in `hooks/lib/dependency_file_classifier.py` (npm, yarn, pnpm, pip, Pipenv, Poetry, uv, Maven, Gradle, Go, Cargo, Bundler, and Composer files, plus `requirements*.txt`). The hook matches by file name at any directory depth and never reads file contents. One other file in the diff applies the full gate. An exempt pass records a `record` boundary event with rule `dependency-only-exempt` and writes no bypass-audit line.

When the gate cannot read its own state, the block message ends with `Failed check (<reason>)`, and the boundary event rule is `gate-setup-failure-<reason>`. The reasons are `base-ref` (no base ref resolves), `diff-hash` (the branch diff is empty or cannot be hashed), `file-list` (git cannot list the changed files), and `gate-path` (the gate-file path cannot be resolved).

**Known limitation.** `agent_dispatch_ledger.py` still stamps every dispatch's corroborating evidence with the staged-patch hash, never the branch-diff hash. The two are identical only in the common single-commit-then-PR shape: branch cut from base, reviewed once while staged, committed, then a PR opened immediately. A branch with multiple separate review-and-commit cycles correctly fails this gate at `gh pr create` time. It needs a fresh `/code-review` run against its current diff. A follow-up tracks closing this for every shape. This release does not fix it.

### Reasoned bypass (`PR_GATE_BYPASS_REASON`)

**#1886:** `git commit --no-verify`/`-n` + `GATE_BYPASS_REASON` was the
historical bypass for the commit-time gate. Both still work as ordinary git
flags/env vars. However, `hooks/pre_commit_review.py` no longer reads either, so
they no longer gate anything at commit time.

The current gate (`hooks/pre_pr_review.py`, triggered by `gh pr create`)
requires a non-empty `PR_GATE_BYPASS_REASON` environment variable to bypass it.
`gh` has no native `--no-verify`-shaped flag, so the env var alone is both
the trigger and the reason.

The variable must be in the environment of Claude Code itself, because the hook is a separate process that reads it before the Bash command runs. Set it in one of these ways:

- Start Claude Code with it set: `PR_GATE_BYPASS_REASON="hotfix, review to follow" claude`.
- Add it to the `env` key of `settings.json`.

An `export` inside a Bash call, or an inline `PR_GATE_BYPASS_REASON=<reason> gh pr create ...` prefix, is not visible to the hook and has no effect. An agent session therefore cannot bypass the gate by itself.

With the variable set, the hook allows the PR to open. It appends an accountability
line to `.claude/metrics/gate-bypass-audit.jsonl`, unconditionally. The line contains the timestamp, branch, triggering mechanism, reason,
branch-diff file count, and plugin version. `DEV_TEAM_TELEMETRY` does not gate this log. The accountability posture matches the original
commit-time bypass (#709), relocated to the new trigger point (#1886).

## Artifacts

| Artifact | When | Purpose |
| ---------- | ------ | --------- |
| Stdout report (markdown or JSON) | Every run | Human or CI consumption |
| `.dev-team-reports/code-review.md` | Prose runs, unless `--internal`. A sibling PDF with `--pdf`. | Durable copy of the report; each run replaces the last |
| `corrections/*.json` | When unfixed actionable or suggestion issues remain | Feeds `/apply-fixes` |
| `.pr-review-passed` | Auto-scoped or `--since` clean/warn runs | Read by `hooks/pre_pr_review.py` at `gh pr create` time (#1886 — see § 9 above) |
| `.claude/metrics/override-audit.jsonl` | `--force --reason ...` | Audit trail for skipped gates |
| `.claude/metrics/gate-bypass-audit.jsonl` | `gh pr create` with `PR_GATE_BYPASS_REASON` set (#1886) | Audit trail for reasoned pre-PR-gate bypasses |

## Customization points

| File | Location | Effect |
| ------ | ---------- | -------- |
| `review-config.json` | Project root | Disables specific agents per project |
| `REVIEW-CONTEXT.md` | Project root | Injects institutional knowledge into every agent's prompt |
| `ACCEPTED-RISKS.md` | Project root | Suppresses known findings with audit trail and expiry |

All three are optional and project-local. They are not part of the plugin.

## Relationship to other workflows

- **Inline review checkpoints** (Phase 3 of `/build`) use the same review-fix loop mechanics. The orchestrator selects a **targeted** subset of agents based on what changed in the unit of work. `/code-review` is the **final gate** before commit and runs the full enabled suite.
- **[`/review-agent`](https://github.com/bdfinst/agentic-dev-team/blob/main/plugins/dev-team/skills/review-agent/SKILL.md)** runs a single agent. Use it for targeted checks. It is also the worker for inline checkpoints.
- **[`/apply-fixes`](https://github.com/bdfinst/agentic-dev-team/blob/main/plugins/dev-team/skills/apply-fixes/SKILL.md)** consumes the `corrections/` directory produced here.
- **[`/pr`](https://github.com/bdfinst/agentic-dev-team/blob/main/plugins/dev-team/skills/pr/SKILL.md)** runs `/code-review --json` as part of its pre-PR quality gate. It runs non-interactively (the fix loop auto-applies, with no "fix or report?" prompt). `/pr` branches on the returned status. `overall: pass/warn` or `status: skipped` proceeds. `overall: fail` re-engages the user.

## Concurrent use

The `.pr-review-passed` gate is a single, gitignored file per working tree. Two
agents sharing **one** checkout therefore overwrite each other's gate. Give each
concurrent agent its own git worktree. [concurrent-use.md](concurrent-use.md) has the full rationale and setup.

## References

- [Skill spec](https://github.com/bdfinst/agentic-dev-team/blob/main/plugins/dev-team/skills/code-review/SKILL.md) — operational detail for the orchestrator
- [Triage workflow](triage-workflow.md) — the discovery-to-applied-fix lifecycle: `/triage`, correction prompts, `/apply-fixes`, and leftover-corrections ownership
- [Concurrent use](concurrent-use.md) — one worktree per agent; why the gate is per-checkout
- [Output format](https://github.com/bdfinst/agentic-dev-team/blob/main/plugins/dev-team/skills/code-review/output-format.md) — per-agent JSON, aggregated JSON, correction prompts
- [Report template](https://github.com/bdfinst/agentic-dev-team/blob/main/plugins/dev-team/knowledge/review-template.md) — prose report structure
- [Scoring rubric](https://github.com/bdfinst/agentic-dev-team/blob/main/plugins/dev-team/knowledge/review-rubric.md) — health scoring and severity mapping
- [Agent catalog](agent_info.md) — list of review agents and what each checks
- [Architecture](agent-architecture.md) — where `/code-review` fits in the three-phase workflow
