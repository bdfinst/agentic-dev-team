# /code-review Benchmark Harness (#821)

Checks out real, known-defect commits from Defects4J (Java) and BugsJS
(JavaScript), runs `/dev-team:code-review` against the buggy revision, and scores
whether the review's findings actually cover the real defect location.

Built after #885 (a `correctness-review` agent) closed the recall gap that
had blocked this harness: the #852 stress test found the roster scored 0/4
on functional-correctness bugs (missing assignments, non-interpolated
literals, missing guards, boundary omissions) — exactly the defect class
Defects4J/BugsJS inject.

## Status

The harness (adapters, runner, scorer, report generator) is implemented and
unit-tested against **real** fixture data (a real Defects4J patch, a real
`active-bugs.csv`, a real BugsJS `Projects.csv`/`<Project>_bugs.csv`) — see
`tests/scripts/test_code_review_benchmark_*.py`. **A live end-to-end sweep
against the actual datasets has not been run** — both dataset homes are
now auto-provisioned (#949) rather than requiring a pre-existing checkout,
but running that first live sweep in an environment with real network
access and reporting the real recall number back on #821 is still the
natural next step.

**#2051 extended the harness with per-lens attribution, a recorded-diff
adapter, and harness/live population separation — all three are code-only
and shipped; the live sweep itself still has not run, and here is exactly
what's missing.** Checked directly in the environment this extension was
built in (not assumed):

- **Available, confirmed by direct probe:** `git`, `wget`, `perl`, and a
  JDK (OpenJDK 21) are all on `PATH`; `subversion` installed cleanly via
  `apt-get install subversion` (not preinstalled, but a live sweep
  environment with package-manager access gets it in one command); and a
  real `git clone` of a GitHub repo over HTTPS succeeded, confirming
  network egress to GitHub — this environment is closer to sweep-ready
  than "no network access" would suggest.
- **Missing: Java 11 specifically.** Defects4J's `init.sh` needs Java 11 to
  compile the era of projects it ships (Lang, Chart, etc.), and
  `adapters/bootstrap.build_defects4j_env()`'s Java-11 resolution is
  macOS-only today (`/usr/libexec/java_home -v 11`, then `brew --prefix
  openjdk@11`) — neither resolves on Linux, so a `defects4j` subprocess
  call here would silently inherit the ambient Java 21 instead (see that
  function's fallback comment). Whether Java 21 can actually compile the
  older Defects4J-era checkouts is untested — running `init.sh` and a real
  checkout to find out is itself a multi-minute, network-heavy operation,
  and guessing the answer without running it would be exactly the
  "guess that looks like a result" this repo's own CLAUDE.md warns
  against. Extending `bootstrap.py` to also probe common Linux JDK
  locations (e.g. `update-alternatives --list java`,
  `/usr/lib/jvm/java-11-openjdk*`) is a plausible fix, but is execution
  environment work, not something a code-only extension should guess at.
- **Missing: real, uncapped-by-default spend authorization.** Every case
  is a real, metered `claude -p` dispatch — $1.29-$4.48 each, per #974's
  measurements below — and this harness has no default cost ceiling
  (`--max-cost-usd` is opt-in). Running even a small `--sample` sweep from
  an unattended session, without a human present to see and approve the
  real subscription spend first, is the same category of judgment call
  this plugin's own `mutation-testing` skill hard-gates behind an explicit
  confirmation prompt ("always ask the user before running... never
  surprise the user"). That confirmation has not been sought here.

Net: this extension is a Java 11 install plus a human's spend approval away
from running for real, not a rebuild.

## Prerequisites

Both dataset homes are **auto-provisioned** (#949) into a gitignored,
repo-local `.cache/` on first use — no manual cloning required:

- **Defects4J**: cloned from <https://github.com/rjust/defects4j> into
  `.cache/defects4j`, then its `./init.sh` is run once (downloads the Major
  mutation tool + supporting libraries — slow and network-heavy; a
  `.cache/defects4j/.d4j-init-complete` marker file means later runs skip
  straight to using it). The resolved `framework/bin/defects4j` binary is
  used directly — it's never required on `PATH`.
- **BugsJS**: cloned from <https://github.com/BugsJS/bug-dataset> into
  `.cache/bugsjs-bug-dataset`.
- Pass `--defects4j-home`/`DEFECTS4J_HOME` or `--bugsjs-home`/`BUGSJS_HOME`
  to use an existing checkout instead (skips auto-provisioning entirely —
  an explicit-but-broken path still fails loudly rather than being
  silently overridden).

Auto-provisioning does **not** remove every system-level prerequisite:
Defects4J's `init.sh` still needs `wget`, Perl (+ its cpan modules), a
Java 11 JDK, `git`, and `svn` on the machine; `git` itself is needed for
both clones. Confirmed live on a real machine: `brew install wget
openjdk@11 cpanminus` + `cpanm --local-lib=~/perl5 --installdeps .` (run
inside `.cache/defects4j`) covers all of it on macOS.

Two of those (Java 11, the Perl CPAN modules) are resolved **inside the
harness itself** (#951), not via your shell profile — every `defects4j`
subprocess call gets a scoped `env` override, built by
`adapters/bootstrap.build_defects4j_env()`:

- **Java 11**: tries `/usr/libexec/java_home -v 11` (macOS), then `brew
  --prefix openjdk@11` (the common case for a keg-only Homebrew install).
- **Perl CPAN deps**: `~/perl5/lib/perl5` if present (the `cpanm
  --local-lib=~/perl5` convention above).

This never touches your actual `JAVA_HOME`/`PATH`/`PERL5LIB` or `~/.zshrc`
— only the subprocess environment `defects4j` itself runs under. If
neither resolves, `defects4j` calls fall back to your inherited
environment unchanged (today's behavior, and where you'd see the Perl/Java
errors this was built to avoid).

- The `claude` CLI available on `PATH` (used headlessly via
  `plugins/dev-team/skills/headless-run/scripts/isolated_dispatch.py`'s
  session-isolation approach — see #842), authenticated via `claude login`
  (a subscription). Each dispatch runs in a fresh, isolated `HOME` — but
  `~/.claude.json` alone isn't enough to keep that dispatch logged in
  (confirmed empirically), so `copy_auth_state()` (#957) also carries over
  most of `~/.claude/` itself (settings, `projects/`, `sessions/`,
  `mcpServers`, `plugins/`) so it doesn't need `ANTHROPIC_API_KEY`. The
  clearly bulky, clearly-not-auth-related pieces (`history.jsonl`,
  `file-history/`, `session-env/`, `paste-cache/`, `shell-snapshots/`,
  `debug/`, `telemetry/`, `downloads/`) are excluded — see
  `_CLAUDE_DIR_EXCLUDE` in `isolated_dispatch.py` — but this is still a
  real departure from the "clean isolated HOME" the underlying script was
  built for; there's no confirmed narrower answer for exactly which single
  piece under `~/.claude/` gates the login check.

### Trap: dispatches load the globally cached plugin install, not this checkout (#1010)

Because `copy_auth_state()` carries over `plugins/` from your real
`~/.claude/`, every dispatch loads the dev-team plugin from
`~/.claude/plugins/cache/bfinster/dev-team/<version>/` — the plugin
manager's version-keyed cache — **never** from this repo's working tree.
That cache only refreshes when the plugin's `version` string in
`.claude-plugin/plugin.json` bumps; a local branch with unreleased commits
(e.g. release-please batching several `fix:`/`feat:` commits before
cutting a release) can be many commits stale even with the marketplace's
`autoUpdate: true`, and nothing in the harness surfaces this on its own.
This bit a live verification sweep during #1003: the first baseline run
silently tested a cache 11 commits behind `main`, caught only by diffing
the cached agent file against the branch byte-for-byte.

Compare what the harness will actually load vs. what your branch has:

```bash
diff ~/.claude/plugins/cache/bfinster/dev-team/<version>/agents/<agent>.md \
     <worktree>/plugins/dev-team/agents/<agent>.md
# installed_plugins.json shows the exact cached path in use:
python3 -c "import json; d=json.load(open('$HOME/.claude/plugins/installed_plugins.json')); print(d['plugins']['dev-team@bfinster'])"
```

Fix it by pointing dispatches at your checkout instead of the cache:

```bash
python3 cli.py --dataset defects4j --project Lang --bug-ids 36,44 \
  --dev-team-plugin-path /path/to/your/worktree/plugins/dev-team
# or: export DEV_TEAM_PLUGIN_PATH=/path/to/your/worktree/plugins/dev-team
```

`--dev-team-plugin-path` rewrites the cell home's copied
`installed_plugins.json` so `dev-team@bfinster`'s `installPath` points at
the given directory instead of the cache — see
`runner._override_dev_team_plugin_path()`. It never touches your real
`~/.claude/`, since each dispatch's `copy_auth_state()` copy already lands
in a fresh, throwaway cell home. If left unset, dispatches keep loading
the cache exactly as before — this is opt-in, not a default behavior
change.

## Invocation contract (confirmed against the real skill, not assumed)

`/dev-team:code-review --path <dir> --json` prints one aggregated JSON object to
stdout and nothing else:

```json
{
  "overall": "pass|warn|fail",
  "agents": [
    {
      "agentName": "correctness-review",
      "status": "warn",
      "issues": [
        {"severity": "error", "confidence": "high", "file": "...", "line": 42, "message": "..."}
      ],
      "summary": "..."
    }
  ],
  "totals": {"errors": 0, "warnings": 1, "suggestions": 0},
  "topFindings": ["..."],
  "summary": "..."
}
```

`--json` is contractually non-interactive and never writes files (see
`plugins/dev-team/skills/code-review/SKILL.md` / `output-format.md`). When
run headlessly via `claude -p ... --output-format json`, this payload is
the model's final text, nested in the wrapper JSON's `result` field —
`runner._extract_review_json()` extracts it. In practice the model often
narrates before the fence despite the contract (e.g. "Emitting the
required aggregated JSON per contract:\n\n```json\n{...}"), confirmed live
in a real sweep where this cost 40% recall (#963) — the extractor
searches for a fenced```json block anywhere in the text (last one first,
falling back to earlier ones) rather than requiring the whole response to
be just the fence. If the model's final text has no JSON at all (not just
a formatting quirk — the payload was never actually emitted in that
turn), the harness retries once via the same-session `--resume` backstop
(see "Narration instead of JSON" below, #999/#1002) before giving up; only
if that retry also fails does it show up as "unparseable --json output
(after retry)".

## Usage

```bash
# Smoke test: a handful of Lang bugs
python3 cli.py --dataset defects4j --project Lang --sample 5

# One BugsJS project, resumable across a long run
python3 cli.py --dataset bugsjs --project Bower --resume

# Everything Defects4J has, capped to the first 2 projects, full-repo scope
python3 cli.py --dataset defects4j --limit-projects 2 --full-repo

# Full sweep: every project in both datasets (same --results-dir, so
# results.jsonl accumulates across both runs and report.md covers both).
# --workers left at its default (2) here deliberately — see #974 below on
# why a higher value multiplies concurrent nested `claude -p` dispatches.
python3 cli.py --dataset defects4j
python3 cli.py --dataset bugsjs

# Regenerate report.md from existing results.jsonl without re-dispatching
python3 cli.py --report-only

# Deterministic verification sweep pinned to specific, known bug IDs —
# e.g. re-running the exact cases a prior sweep flagged, for a reproducible
# regression check (#970) instead of --sample's unseeded random selection
python3 cli.py --dataset defects4j --project Lang --bug-ids 36,44,7,23,56

# Cap real spend on a long unattended sweep — stops dispatching NEW cases
# once the running total meets/exceeds $50 (already in-flight cases still
# finish; nothing is silently dropped, see Cost tracking below)
python3 cli.py --dataset defects4j --max-cost-usd 50

# Recorded-diff dataset (#2051): dispatch against saved diffs instead of a
# real-defect dataset — no recall scoring, only review-value.jsonl rows
# (see "Per-lens review-value.jsonl rows" and "Recorded-diff adapter" below)
python3 cli.py --dataset recorded-diff --diffs-dir fixtures/recorded-diffs
```

### Flags

| Flag | Meaning |
| --- | --- |
| `--dataset {defects4j,bugsjs,recorded-diff}` | Required (unless `--report-only`); `recorded-diff` needs `--diffs-dir` too, see below |
| `--diffs-dir <dir>` | Directory of recorded-diff cases (`--dataset recorded-diff` only) — see "Recorded-diff adapter" below |
| `--project <name>` | Filter to a single project |
| `--sample N` | Random sample of N bugs per project |
| `--bug-ids <id,id,...>` | Explicit, comma-separated bug IDs — deterministic, takes precedence over `--sample` |
| `--resume` | Skip cases already recorded in `results.jsonl`/`skipped.jsonl` |
| `--full-repo` | Review the whole checkout instead of just the fix's files (cost control is on by default: only ground-truth files are copied into scope) |
| `--limit-projects N` | Cap the number of projects processed |
| `--tolerance N` | Line-range tolerance for hit scoring (default 3). Also applies to flagging fixed-revision findings on the fix's new lines |
| `--model` | Model tier passed to the `/dev-team:code-review` dispatch (default `sonnet`) |
| `--timeout` | Per-case dispatch timeout in seconds (default 1800 — raised from 900 after #974: a "single file" review still fans out to the full ~14-agent roster, not a lightweight pass; see `runner.make_isolated_dispatch_fn`'s docstring for the measured evidence) |
| `--workers` | Number of bug cases run concurrently, thread pool (default 2 — lowered from 4 after #974 to bound how many ~14-20-way agent fan-outs run concurrently on one host) |
| `--max-cost-usd N` | Fail-safe spend cutoff in USD (#1000, default: no cap) — see Cost tracking below |
| `--no-fixed-review` | Review only the buggy revision. By default each case also reviews the fixed revision, which doubles the dispatches per case |
| `--no-verify-tests` | Skip building/installing deps and running the project's own test suite per case (on by default; diagnostic only — see below) |
| `--no-json-retry` | Disable the #999/#1002 retry-once backstop for narration-instead-of-JSON dispatches (on by default — see "Narration instead of JSON" below) |
| `--json-retry-timeout N` | Subprocess timeout, seconds, for the retry-once follow-up specifically (default: unset, falls back to `min(--timeout, 300)` — deliberately smaller than `--timeout`, since the retry is meant to be a cheap same-session re-emission, not a fresh review) |
| `--defects4j-home`, `--bugsjs-home` | Dataset home dirs (or the matching env vars) |
| `--results-dir` | Where `results.jsonl`/`skipped.jsonl`/`report.md`/`raw/` are written (default `./results`) |
| `--report-only` | Only (re)generate `report.md` from existing results. Exits 1 when only one escalation arm has records (see "Tier escalation on and off") |
| `--escalation-arm {on,off}` | Run one arm of the tier-escalation comparison: `on` exports `DEV_TEAM_TIER_ESCALATION=on` to each dispatch, `off` removes it. Stamps each record with its arm. Not valid with `recorded-diff` |
| `--dev-team-plugin-path` | Point dispatches at a local checkout's `plugins/dev-team` instead of the globally cached plugin install (or `DEV_TEAM_PLUGIN_PATH`) — see [the trap section above](#trap-dispatches-load-the-globally-cached-plugin-install-not-this-checkout-1010) (#1010) |

## Cost tracking (#1000)

Real per-case dispatch cost is real money — #974 measured $1.29 (a
deliberately trivial single file) to $4.48 (a real Defects4J case) per
`/dev-team:code-review --json` dispatch. Three things make spend visible and
boundable instead of a surprise at the end of a long sweep:

- **A running total on every progress line**: `[3/10] defects4j:Lang:23:
  HIT ($6.12 total)` — sourced from `total_cost_usd` in the underlying
  `claude -p --output-format json` wrapper.
- **A pre-sweep estimate**, printed to stderr before any dispatch begins:
  `case_count * dispatches_per_case * $4.50` (a conservative hardcoded
  per-dispatch constant, not extrapolated from live cases — see the plan's
  Decisions & Assumptions for why). The estimate doubles when the fixed review is on, because each
  case dispatches twice; `--no-fixed-review` returns it to one dispatch per
  case. Skipped when there's nothing to dispatch (`--report-only`, or
  a `--resume` run that already covers every case).
- **`--max-cost-usd <N>`**, a fail-safe cutoff, not an exact ceiling: it's
  checked only *after* a case completes — never before the initial
  `--workers`-sized batch is primed — so realized spend can exceed `N` by
  up to `workers - 1` extra in-flight cases' cost. Once the running total
  meets/exceeds `N`, no further case is submitted; cases already in flight
  are never cancelled and always finish normally. Cases that never got to
  start are recorded to `skipped.jsonl` with a reason naming
  `--max-cost-usd` (never silently dropped), and a stderr message
  explains the stop. `report.md`'s summary line also sums the total spent
  across `results.jsonl` + `skipped.jsonl` (a case skipped for
  "unparseable --json output" still paid for a real dispatch).

The scheduling itself lives in `scheduler.py`, not `cli.py` — see Layout
below.

## Per-lens `review-value.jsonl` rows (#2051)

Every case that successfully dispatches `/dev-team:code-review --json` also appends
one `review-value.jsonl` row **per lens the panel actually ran** — written
straight from the parsed `agents[]` list (`runner.emit_review_value_rows()`),
not by agent instruction. This is the fix for the collection bias #2019/
#1512 documented in the live `/build`/`/code-review` writers of the same
schema: those are triggered by *agent instruction* ("record if you found
something"), so a round that finds nothing is markedly less likely to be
logged at all. Here, every dispatched lens gets a row regardless of outcome
— including a lens whose `issues` list is empty, the exact no-op case the
live writers under-record.

Same field names as the live schema (`agents_run`, `issues_found`,
`severity_breakdown`, `outcome`, `diff_shape`, `source` —
`knowledge/telemetry-schema.md`), with `source: "harness"` — a value
distinct from the live writers' `build-checkpoint` / `build-backstop` /
`code-review` — so harness rows are never pooled with live-session rows
unlabelled. They land in `results_dir/review-value.jsonl` (this harness's
own results directory, never `.claude/metrics/`), which is itself a second,
structural guarantee against pooling. `/harness-audit` reads this stream as
a separate, explicitly-labelled population — see its SKILL.md §4b.

## Recorded-diff adapter (#2051)

Defects4J/BugsJS are real production bug fixes — they structurally cannot
produce a `diff_shape: "test-only"` case (#1964's blocker: its
`TEST_ONLY_SKIP_LENSES` gate needs measured per-lens outcomes on test-only
diffs, and neither dataset can ever supply one). `adapters/
recorded_diff_adapter.py` instead loads a directory of **saved diffs** —
most usefully real `/test-improve` Phase-5 diffs, which are test-only by
construction under the default `refactor-mode: no-refactor` — and dispatches
`/dev-team:code-review --json` against them purely to emit real `diff_shape:
"test-only"` `review-value.jsonl` rows. It has no ground-truth defect
location, so it never scores recall (`runner.run_recorded_diff_case()`, not
`runner.run_case()` — never written to `results.jsonl`/`skipped.jsonl`).

Each case is `<diffs-dir>/<case-id>/files/` (the post-diff file tree to
review) plus an optional `meta.json`. `diff_shape` is never taken from
`meta.json` on faith — it's always (re)computed from the `files/` tree via
`skills/code-review/scripts/change_shape.py`'s `is_test_only()`, the same
classifier `/code-review` itself uses.

**Seed data status, stated plainly:** `fixtures/recorded-diffs/
phase5-example/` is a **synthetic** fixture (test-only + `.feature`-only
files, matching `refactor-mode: no-refactor`'s real shape) — this repo's own
history and `.claude/memory/` were checked for a real `/test-improve`
Phase-5 diff to seed with and none was found. Real seed data from an actual
`/test-improve` run is still needed; the fixture's own `meta.json` says so
too, so this status can't silently go stale.

## Output artifacts (`results/`, gitignored)

- `results.jsonl` — one record per attempted bug: `{dataset, project, bug_id,
  hit, ground_truth_hunks, findings, unmatched_findings, raw_output_path,
  test_verification, cost_usd, fixed_review}`. `fixed_review` is `{findings,
  false_positive, cost_usd, skipped, reason, error}`. `skipped` and `reason`
  appear only when the fixed review did not complete. `reason` is a stable
  category, so the report tallies equal causes together: `fixed checkout
  failed`, `fix leaves no ground-truth file on the fixed revision`, `fix has
  no new-side lines (deletion-only or no hunks)`, `fixed setup error`,
  `fixed dispatch timed out`, `fixed dispatch error`, `fixed dispatch failed
  (timeout or error)`, `unparseable --json output` (with the `(after retry)`
  form), or `fixed scoring error`. `error` appears only for the three error
  categories (`fixed setup error`, `fixed dispatch error`, `fixed scoring
  error`) and holds the exception type and message. A skipped fixed review
  never discards the buggy-side result. The key is absent under
  `--no-fixed-review`, and for recorded-diff cases, which have no fixed
  revision.
- `skipped.jsonl` — one record per bug that couldn't be checked out or
  scored: `{dataset, project, bug_id, reason, cost_usd}`. `reason` is one
  of: `checkout failed`, `no ground-truth hunks`, `no ground-truth file on
  the buggy revision` (every ground-truth file is missing, a symlink, or
  outside the checkout, so there is nothing to review; no dispatch is made),
  `unparseable --json
  output` (or `unparseable --json output (after retry)` — see "Narration
  instead of JSON" below), `ground truth touches no recognized source
  files` (the fix's own commit bundled with its tests touched nothing but
  a changelog/manifest/CI-config file — e.g. `History.md`, `package.json`,
  `.travis.yml` — so there was no source change for `/code-review` to have
  found; scored as a skip, not a recall miss), or a message naming
  `--max-cost-usd` (#1000 — the sweep's budget was reached before this
  case could be dispatched).
- `cost_usd` (#1000, both files above) — the case total: the `total_cost_usd`
  from the underlying `claude -p --output-format json` wrapper for the
  buggy review plus the fixed review, each including its retry when the
  #999/#1002 retry-once backstop fired. `fixed_review.cost_usd` is the fixed
  review's share. The value is `None` when no dispatch happened (checkout
  failure, no ground truth, budget cut off before this case started) or the
  wrapper never reported one (e.g. a timeout).
- `raw/<dataset>-<project>-<bug_id>.txt` — the dispatch's raw stdout,
  verbatim, saved before any parsing (so a parser bug never loses data). If
  the #999/#1002 retry-once backstop fired, this file has BOTH attempts:
  the primary dispatch's raw stdout, then a `--- #999/#1002 JSON-retry
  follow-up (--resume) ---` delimiter, then the retry's raw stdout (or a
  placeholder noting the retry subprocess itself failed/timed out).
- `raw/<dataset>-<project>-<bug_id>-fixed.txt` — the same raw stdout for the
  fixed-revision review. It exists only when the fixed review dispatched.
- `report.md` — overall/per-dataset/per-project recall, a findings-per-case
  and fixed-revision false-positive section (see below), a **Missed
  Defects** section (the actionable part; an addition-only hunk shows as an
  insertion point, for example `lib/c.js:10/11 (insertion)`), a **Test
  verification** section
  (when any case ran verification), a noise summary (average unmatched
  findings per hit run — "unmatched," not "false positive": the review may
  have found a real, different issue), a **Skipped** section (when
  `skipped.jsonl` has rows), and a total-cost line (#1000) summed across
  `results.jsonl` + `skipped.jsonl`.

### Findings per case and the fixed-revision false-positive rate

Recall is unchanged: hits over attempted runs on the buggy revision.

- **Findings per case, per side.** The total findings on one side, divided
  by the runs with a scored review of that side. The buggy side counts every
  record in `results.jsonl`. The fixed side counts only records whose fixed
  review completed.
- **Fixed-revision false-positive rate, labelled "fix-hunk proxy".** A fixed
  review counts as a false positive when at least one finding is in a file
  the fix edits, on a line of that file's new-side hunks, within
  `--tolerance` lines. The rate is
  those cases over cases with a completed fixed review. It shows `n/a` when
  none completed.

The report counts records with a skipped fixed review, and records with no
`fixed_review` key, as two separate lines. Neither enters the denominator.
Failures and by-design skips both leave the rate's denominator. The
per-reason breakdown under `Fixed review skipped` shows which is which.
When no record has a fixed review (for example under `--no-fixed-review`, or
a recorded-diff-only result set), the report omits the fixed-revision metrics
and states `No fixed review was run.`

**Proxy caveat.** The rate is a proxy, not a measured false-positive rate.
The fixed revision is the maintainers' correction, so a finding on a line the
fix just wrote is likely wrong. A finding elsewhere is not counted, even when
it is wrong, and a finding on a fix hunk can still be a real issue. Read the
rate as a relative signal between runs, not as precision.

### Tier escalation on and off

To measure model-tier escalation, run the same cases twice into one
`--results-dir`, once with `--escalation-arm off` and once with
`--escalation-arm on`, then run `--report-only`. Each record carries an
`escalation_arm` field. `--resume` counts only the requested arm's records.
Each dispatch's tier decisions are saved to `<results-dir>/model-tiers.jsonl`,
tagged with `case` and `arm`. A harness artifact: `tier_report.py` cannot read
it. Both arms pin the signals' clock to the review directory's HEAD commit date
(`DEV_TEAM_TIER_CLOCK`), so the history signals see a historical case's own
history; a dispatch with no arm leaves it unset. `signal_preflight.py --dataset bugsjs --project Express` reports,
at no model cost, which signals fire for each case on the live clock and as of
the buggy commit.

When any record names an arm, `report.md` gains a "Tier escalation: on vs off"
section:

- **Off-arm baseline and on-arm figures.** Each gives the catch rate (hits over
  attempted runs), the fixed-revision false-positive rate, and the total cost
  (the same sum as the headline total, so skipped dispatches count).
- **Delta (on - off).** Rates show as percentage points, cost as a signed
  dollar amount. A rate shows `n/a` when either arm has no value for it.
- **Fire rate per signal.** The reviews in which the signal appeared in at
  least one `escalations[]` entry, over the arm's scored reviews (each record's
  buggy review plus each completed fixed review). The off arm shows 0 for
  every signal because the flag keeps `decide` from escalating.

The comparison assumes both arms ran the same cases. If only one arm has
records, the report says which arm is missing and `--report-only` (or
`python3 report.py <results-dir>`) exits 1. The end-of-run report after a
single arm names the missing arm on stderr but exits 0, so the first arm's own
run is not a failure. A directory with no `escalation_arm` field reports as
before.

### Narration instead of JSON (#967, #975, #999, #1002)

A completed, otherwise-successful `/dev-team:code-review --json` dispatch
occasionally narrates having emitted its JSON payload instead of actually
emitting it (e.g. "Aggregated JSON emitted to stdout per `--json` contract;
run stops here" — no `{...}` object anywhere in the text). PR #975 hardened
the skill's step-7 wording specifically to forbid this, but #999 and #1002
each independently reproduced it again afterward, on cases at opposite ends
of the harness's turn-count range (58 turns and 15 turns) — evidence that a
wording-only fix doesn't reliably close the gap; see
`plans/issue-999-1002-json-narration.md` for the full investigation.

`make_isolated_dispatch_fn` (this is where `--no-json-retry` and
`--json-retry-timeout` apply) now retries exactly once when this happens:
it resumes the SAME session (`claude -p --resume <session_id>`, not a fresh
dispatch) with a short instruction to re-emit only the JSON, since the
review's findings are already in that session's context and don't need to
be redone. If the retry succeeds, the case scores normally. If it also
fails, the case is skipped with reason `unparseable --json output (after
retry)` so it's distinguishable in `skipped.jsonl`/`report.md` from a case
where no retry was ever attempted (e.g. the first dispatch itself errored
or timed out — retrying a broken run's session isn't expected to help).

## Test verification (diagnostic, not a gate)

By default, before dispatching `/dev-team:code-review`, each case configures and runs
the checked-out project's own test suite against the full checkout (not the
`fix-only` scoped copy, which won't have build files):

- **Defects4J**: `defects4j compile` then `defects4j test`, reading
  `<checkout>/failing_tests` for the reproduced trigger test(s).
- **BugsJS**: `npm ci` (if `package-lock.json` exists) or `npm install`,
  then `npm test`; a non-zero exit is the expected "bug reproduces" signal.

The result lands on the record as `test_verification: {configured, ran,
reproduced, ...}` (`None` when disabled). It is **never** used to skip or
exclude a case from scoring — Defects4J/BugsJS checkouts can fail to build
for reasons unrelated to the actual bug (JDK mismatch, npm registry
hiccup), and the harness's actual purpose (`/code-review` recall) must not
be silently distorted by environment noise. Disable it with
`--no-verify-tests` for a faster, cheaper smoke run. `report.md` summarizes
reproduced-vs-not when any case ran verification.

## Parallel execution

Cases run concurrently across a thread pool (`--workers`, default 2 (#974))
— each case does its own checkout into a private temp dir and its own
subprocess calls (git/defects4j/npm/`claude`), so cases don't share mutable
state. Raise `--workers` for a faster full sweep; keep it low if you're
worried about hitting rate limits on the underlying `claude -p` dispatches:
each "case" is itself a ~14-20-way parallel agent fan-out (see
`runner.make_isolated_dispatch_fn`'s docstring), so `--workers 4` means up
to ~60-80 concurrent nested `claude -p` dispatches, not 4.

## Layout

```
adapters/
  common.py              # BenchmarkCase, unified_diff_hunks(), Hunk (+ Hunk.swapped()), Revision + pick_revision(), run_with_timeout
  bootstrap.py            # auto-clone/init both dataset homes into .cache/ (#949); resolves Java 11 + Perl CPAN env for defects4j subprocess calls (#951)
  defects4j_adapter.py    # active-bugs.csv + .src.patch -> BenchmarkCase; run_tests() = compile+test
  bugsjs_adapter.py       # Projects.csv + <Project>_bugs.csv + git tags -> BenchmarkCase; run_tests() = npm install+test
  recorded_diff_adapter.py # #2051: <diffs-dir>/<case-id>/files/ -> BenchmarkCase; diff_shape via change_shape.py
runner.py                 # checkout -> scope -> dispatch -> parse -> score -> JSONL; reviews the fixed revision with the same scope; emit_review_value_rows() (#2051)
scorer.py                 # hit/miss/tolerance/unmatched-findings; score_fixed() flags findings on the fix's new-side lines; has_new_side_lines()
report.py                 # results.jsonl + skipped.jsonl -> report.md
scheduler.py              # #1000: budget-aware, submit-as-you-go case scheduling (--max-cost-usd)
cli.py                    # argparse entry point
fixtures/                 # real (trimmed) sample data used by the unit tests
  recorded-diffs/          # #2051: synthetic seed case for the recorded-diff adapter (see meta.json)
```

## Known limitations

- The diff parser drops the hunks of a file that the diff deletes outright.
  That file gives no ground truth on one side. The two datasets lose opposite
  cases. The BugsJS diff runs buggy to fixed, so it loses files the fix
  deletes. The Defects4J patch runs fixed to buggy, so it loses files the fix
  adds.
- The fixed-side false-positive flag is a fix-hunk proxy. It marks a finding
  on a line the fix wrote. It does not measure true false positives.
