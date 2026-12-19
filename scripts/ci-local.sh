#!/usr/bin/env bash
# ci-local.sh — run the same deterministic checks GitHub CI runs, locally.
#
# Mirrors the free/hermetic jobs in .github/workflows/plugin-tests.yml and the
# structural + semver gates in .github/workflows/agent-eval.yml. The paid live
# agent-eval is NOT here — it is opt-in and lives in scripts/eval-changed.sh.
#
# Usage:
#   bash scripts/ci-local.sh [--changed-only] [--impact-select] [BASE HEAD]
#
# BASE/HEAD (optional) enable the eval-corpus semver-contract check, which needs
# a commit range (the pre-push hook passes the push range). Without them that one
# check is skipped; everything else always runs.
#
# --changed-only (optional, developer convenience) skips any suite whose watched
# paths have no changed files in `git diff`, logging each skip. It is NEVER the
# default and the pre-push hook does not pass it. The changed-file set is the
# BASE..HEAD range when supplied, otherwise the working tree vs HEAD plus
# untracked files. If `git diff` fails or the set is empty, all suites run.
#
# --impact-select (passed by the pre-push hook only) narrows chk_hook_units to
# the test files that scripts/impact_tests.py maps to BASE..HEAD, the files
# changed since the map's build commit, and uncommitted edits. Any refusal, a
# missing map, a missing range, or CI_LOCAL_FULL=1 runs the full directory
# list. The output names the mode and the reason. CI never passes it, so CI
# still runs every test. Map lookup (impact_tests.py locate-map):
# CI_LOCAL_IMPACT_MAP, else .cache/impact-map.json, else the copy dev-setup.sh
# fetches. The map misses tests that reach a file only through a subprocess or
# by reading it as text; CI's full run is the backstop for those.
#
# Parallelism: the independent gates run concurrently in a bounded pool capped at
# the core count (portable across Linux + macOS, no bash-4 features). Output is
# buffered per check and replayed in declared order, so the log stays readable
# and the pass/fail summary is deterministic — same "run everything, collect all
# failures" contract as the old serial runner, just faster.
#
# Exit codes: 0 = all checks passed, 1 = one or more failed, 2 = missing tool.

set -uo pipefail

# --- git env scrub (issue #546) -------------------------------------------
# Git exports GIT_DIR / GIT_INDEX_FILE / GIT_WORK_TREE / GIT_PREFIX /
# GIT_REFLOG_ACTION into the pre-push hook's environment. Left in place,
# fixture tests that run `git init` / `git commit` / `git push` inherit
# them and target the parent worktree's gitdir instead of their tempdirs,
# silently rewriting refs/heads/*. Scrub at the boundary so no child
# process can see them.
unset GIT_DIR GIT_INDEX_FILE GIT_WORK_TREE GIT_PREFIX GIT_REFLOG_ACTION

# CI_LOCAL_PROBE_ENV=1 short-circuits ci-local to report the state of the
# five scrubbed vars and exit 0. Used by tests/scripts/test_ci_local_hermetic.py
# to assert the scrub happened without running the full suite. Deliberately
# NARROW — only reports the exact names the unset targeted so the probe
# cannot exfiltrate unrelated GIT_* secrets (GIT_HTTP_EXTRAHEADER carries
# bearer tokens, GIT_ASKPASS carries credential-helper paths, etc.).
if [ "${CI_LOCAL_PROBE_ENV:-}" = "1" ]; then
  for _v in GIT_DIR GIT_INDEX_FILE GIT_WORK_TREE GIT_PREFIX GIT_REFLOG_ACTION; do
    eval "_val=\${$_v-__unset__}"
    printf '%s=%s\n' "$_v" "$_val"
  done
  exit 0
fi

cd "$(git rev-parse --show-toplevel)" || exit 2

# --- argument parsing ------------------------------------------------------
# --changed-only is a position-independent flag; BASE/HEAD are positional and
# keep their existing meaning so the pre-push hook's `ci-local.sh BASE HEAD`
# invocation is unaffected.
CHANGED_ONLY=0
IMPACT_SELECT=0
# --only=fn[,fn...] runs just the named checks. CI calls it so each gate job
# invokes the same definitions this script owns (single source of truth),
# keeping the required-status-check job names stable. The per-job tool installs
# live in the workflow, so the global prereq gate below is skipped under --only.
ONLY=""
positional=()
for arg in "$@"; do
  case "$arg" in
    --changed-only) CHANGED_ONLY=1 ;;
    --impact-select) IMPACT_SELECT=1 ;;
    --only=*) ONLY="${arg#--only=}" ;;
    *) positional+=("$arg") ;;
  esac
done
set -- ${positional[@]+"${positional[@]}"}

BASE="${1:-}"
HEAD="${2:-}"

# --- output helpers --------------------------------------------------------
bold=$(tput bold 2>/dev/null || true)
red=$(tput setaf 1 2>/dev/null || true)
green=$(tput setaf 2 2>/dev/null || true)
yellow=$(tput setaf 3 2>/dev/null || true)
reset=$(tput sgr0 2>/dev/null || true)

section() { printf '\n%s== %s ==%s\n' "$bold" "$1" "$reset"; }

# --- tool prerequisites (CI installs these; require them locally too) -------
# Skipped under --only: CI invokes a subset and installs exactly that subset's
# tools per job, so a full-toolchain gate here would false-fail those jobs.
if [ -z "$ONLY" ]; then
  missing=()
  # shellcheck is deliberately absent: it is version-PINNED, not merely
  # required, so `command -v shellcheck` would pass on a machine whose only
  # shellcheck disagrees with CI's. _resolve_shellcheck resolves the pinned
  # one (downloading it if needed) — same reasoning as the ruff module probe
  # immediately below.
  for t in jq python3 semgrep uv; do
    command -v "$t" >/dev/null 2>&1 || missing+=("$t")
  done
  # ruff is probed as a MODULE, matching how chk_ruff invokes it (#1676). A
  # `command -v ruff` here would pass on a machine whose only ruff is a stray
  # PATH binary at a different version from the pinned one the gate runs.
  python3 -m ruff --version >/dev/null 2>&1 || missing+=("ruff (python3 -m ruff)")
  if [ "${#missing[@]}" -gt 0 ]; then
    printf '%s%sMissing required tools: %s%s\n' "$bold" "$red" "${missing[*]}" "$reset" >&2
    printf 'Install everything the dev gates need: bash scripts/dev-setup.sh\n' >&2
    printf '  (or, macOS only: brew install %s)\n' "${missing[*]}" >&2
    exit 2
  fi

  # --- python module prerequisites (declared in requirements-dev.txt) -------
  # Binaries alone aren't enough: several gates shell out to Python scripts that
  # import third-party modules. Check them up front so a missing dep fails
  # loudly here instead of as a cryptic ModuleNotFoundError mid-suite.
  py_missing=()
  for m in yaml httpx; do
    python3 -c "import $m" >/dev/null 2>&1 || py_missing+=("$m")
  done
  if [ "${#py_missing[@]}" -gt 0 ]; then
    printf '%s%sMissing required Python modules: %s%s\n' "$bold" "$red" "${py_missing[*]}" "$reset" >&2
    printf 'Install the dev dependencies: python3 -m pip install -r requirements-dev.txt\n' >&2
    printf '  (or run the one-shot setup: bash scripts/dev-setup.sh)\n' >&2
    exit 2
  fi
fi

# --- concurrency setup -----------------------------------------------------
# Bound the parallel pool to the online core count (portable on Linux + macOS).
JOBS="$(getconf _NPROCESSORS_ONLN 2>/dev/null || echo 2)"
case "$JOBS" in ''|*[!0-9]*) JOBS=2 ;; esac
[ "$JOBS" -ge 1 ] || JOBS=2

# --- timing helper (opt-in per-step timing; pure renderer, sourced) ---------
# shellcheck source=scripts/lib/ci-timing.sh
. scripts/lib/ci-timing.sh

# --- --changed-only resolution ---------------------------------------------
# Source the suite->path mapping + matcher (pure logic, unit-tested separately),
# then resolve the changed-file set once. Any failure or an empty set disables
# the flag so all suites run — the safe direction.
CHANGED_LIST=""
if [ "$CHANGED_ONLY" = "1" ]; then
  # shellcheck source=scripts/lib/ci-changed-only.sh
  . scripts/lib/ci-changed-only.sh
  # The trailing `--` ends option parsing so a BASE/HEAD value beginning with
  # `-` can't be misread as a git flag (defense-in-depth; matches the sibling
  # eval_semver_classify.sh).
  get_changed_files() {
    if [ -n "$BASE" ] && [ -n "$HEAD" ]; then
      git diff --name-only "$BASE" "$HEAD" --
    else
      git diff --name-only HEAD -- || return 1
      git ls-files --others --exclude-standard
    fi
  }
  # Guard: any failure or an empty changeset disables the flag so all suites run.
  if ! CHANGED_LIST="$(get_changed_files 2>/dev/null)" || [ -z "$CHANGED_LIST" ]; then
    printf '%s∼ --changed-only: no usable git diff (failed or empty) — running all suites%s\n' \
      "$yellow" "$reset"
    CHANGED_ONLY=0
  fi
fi

# --- check definitions -----------------------------------------------------
# Each gate is a function returning its exit code. They are dispatched
# concurrently (bounded pool below); the dev-team content suite is split into
# tests/repo (the long pole) + the rest so the pole overlaps the other gates
# instead of running after them.

# The ONE shellcheck version this repo is checked against (issue #1993
# follow-up). Same rationale as PYTHON_CEILING above: declared in one place, so
# neither a runner-image bump nor a developer's `brew upgrade` can move it
# silently.
#
# It moved here because this file's whole promise — "CI and the local pre-push
# gate run identical checks" — was not true for shellcheck. The workflow
# apt-installed whatever Ubuntu shipped (0.9.0) while developers ran whatever
# Homebrew shipped (0.11.0), two majors apart, and the two disagree on real
# findings: 0.9.0 reports SC2015 on `A && B || C` where 0.11.0 stays silent. A
# change passed the local gate and failed CI on exactly that, which is the
# "gate bounds only the case it can observe" pattern CLAUDE.md records for
# Python versions and macOS, arriving a third time through the linter.
# Why 0.10.0 and not the newest: 0.11.0 RETIRED SC2015 ("A && B || C is not
# if-then-else"), and cannot emit it at any severity — verified by running all
# three of `shellcheck`, `-S style`, and `--enable=all` against a known
# offender. That check is not academic here: CI's 0.9.0 caught a real SC2015 in
# the #1993 fix that a developer's 0.11.0 had passed. Pinning forward would
# have made the local gate agree with CI by making BOTH blind to it.
# 0.9.0 (what Ubuntu ships) is not an option either — it publishes no
# darwin/aarch64 build, and every maintainer here is on Apple Silicon.
# 0.10.0 is the newest release that both keeps SC2015 and runs natively
# everywhere, and it passes the repo's existing shell clean.
SHELLCHECK_VERSION="0.10.0"

# Resolve the pinned shellcheck, downloading it if the local one differs.
# Mirrors _resolve_python310's posture: use the version the gate declares
# rather than whatever happens to be on PATH, and do not silently downgrade to
# "close enough" — a linter that disagrees with CI is worse than no local
# linter, because it manufactures false confidence.
_resolve_shellcheck() {
  # Explicit override, checked first. Two real needs: an offline or
  # distro-packaged machine that cannot fetch the release binary, and tests
  # that must stub the exact binary the gate runs (a PATH stub no longer
  # works, by design — that is the whole point of the pin).
  if [ -n "${SHELLCHECK_BIN:-}" ]; then
    if [ -x "${SHELLCHECK_BIN}" ]; then
      printf '%s\n' "${SHELLCHECK_BIN}"
      return 0
    fi
    printf 'SHELLCHECK_BIN is set but not executable: %s\n' "${SHELLCHECK_BIN}" >&2
    return 1
  fi

  if command -v shellcheck >/dev/null 2>&1 &&
     shellcheck --version 2>/dev/null | grep -q "^version: ${SHELLCHECK_VERSION}$"; then
    command -v shellcheck
    return 0
  fi

  local cache="${XDG_CACHE_HOME:-$HOME/.cache}/agentic-dev-team/shellcheck-v${SHELLCHECK_VERSION}"
  if [ -x "$cache/shellcheck" ]; then
    printf '%s\n' "$cache/shellcheck"
    return 0
  fi

  local os arch url tmp staged
  case "$(uname -s)" in
    Darwin) os=darwin ;;
    Linux)  os=linux ;;
    *) return 1 ;;
  esac
  case "$(uname -m)" in
    arm64|aarch64) arch=aarch64 ;;
    x86_64|amd64)  arch=x86_64 ;;
    *) return 1 ;;
  esac
  url="https://github.com/koalaman/shellcheck/releases/download/v${SHELLCHECK_VERSION}/shellcheck-v${SHELLCHECK_VERSION}.${os}.${arch}.tar.xz"

  # The gates that need this run CONCURRENTLY in the pool below, so two
  # processes can reach here at once. Stage into a unique name and rename into
  # place: rename(2) within one directory is atomic, where a plain copy would
  # overwrite the very binary the other process is executing — which is
  # ETXTBSY ("Text file busy") on Linux, and is exactly how this failed in CI
  # while passing locally, where the cache was already warm.
  tmp="$(mktemp -d -- "${TMPDIR:-/tmp}/shellcheck-dl-XXXXXX")" || return 1
  if curl -fsSL --retry 3 -o "$tmp/sc.tar.xz" "$url" &&
     tar -xJf "$tmp/sc.tar.xz" -C "$tmp" &&
     mkdir -p "$cache" &&
     staged="$(mktemp -- "$cache/.shellcheck-XXXXXX")" &&
     cp "$tmp/shellcheck-v${SHELLCHECK_VERSION}/shellcheck" "$staged" &&
     chmod +x "$staged" &&
     mv -f "$staged" "$cache/shellcheck" 2>/dev/null; then
    rm -rf "$tmp"
    printf '%s\n' "$cache/shellcheck"
    return 0
  fi
  [ -n "${staged:-}" ] && rm -f "$staged"
  rm -rf "$tmp"
  # A concurrent resolver may have won the race and finished the install while
  # this one was failing; prefer its result over reporting an error.
  if [ -x "$cache/shellcheck" ]; then
    printf '%s\n' "$cache/shellcheck"
    return 0
  fi
  return 1
}

_shellcheck_or_fail() {
  local sc
  if ! sc="$(_resolve_shellcheck)" || [ -z "$sc" ]; then
    printf 'Could not resolve shellcheck %s.\n' "$SHELLCHECK_VERSION" >&2
    printf 'Install it, or allow the download:  bash scripts/dev-setup.sh\n' >&2
    return 1
  fi
  printf '%s\n' "$sc"
}

chk_shellcheck_helpers() {
  local sc; sc="$(_shellcheck_or_fail)" || return 1
  "$sc" -x plugins/security-assessment/scripts/*.sh
}
chk_shellcheck_tests() {
  local sc; sc="$(_shellcheck_or_fail)" || return 1
  "$sc" tests/security-assessment/scripts/*.sh scripts/audit-rules-vs-prompts.sh
}
chk_sa_shell_suite()     { bash tests/security-assessment/scripts/run-all.sh; }
# chk_model_routing (formerly ran 4 bats files) — retired in #618. The bash
# hooks under test have been ported to Python (#585 / #577 / #609), and their
# unit tests now live in plugins/dev-team/tests/hooks/test_*.py (invoked via
# chk_hook_units below).
chk_cost_regression() { bash scripts/cost-regression-check.sh; }
chk_eval_corpus()     { python3 scripts/eval_grade.py --check-corpus; }
chk_lens_validation() { python3 scripts/eval_fixture_coverage.py --lens-validation; }
chk_oe_staleness()    { python3 scripts/oe_scoring_staleness.py --warn-only; }
chk_citation_lint()   { python3 scripts/citation_lint.py --all; }  # advisory (#312)
chk_md_references()   { python3 scripts/check_md_references.py; }
chk_registry_drift()  { python3 scripts/measure_tokens.py --verify; }
chk_specs_skill_size() { python3 scripts/specs_skill_delta.py --check; }
chk_sa_mcp_tools()    { python3 plugins/dev-team/scripts/check_security_assessment_mcp_tools.py; }
chk_skills_index() {
  local script=plugins/dev-team/hooks/lib/build_skills_index.py
  python3 "$script" --check || return 1
  for plugin_dir in plugins/security-assessment plugins/marketplace-dev; do
    python3 "$script" --plugin-dir "$plugin_dir" --check || return 1
  done
}
chk_rules_vs_prompts() { bash scripts/audit-rules-vs-prompts.sh; }
chk_python_only() {
  if [ -n "$BASE" ]; then
    python3 scripts/check-python-only.py --base "$BASE"
  else
    python3 scripts/check-python-only.py  # defaults to origin/main, blocking
  fi
}
# Blocks tests a diff adds or changes that only pin prose in a markdown file
# or only assert callable/isinstance/is-not-None. Compares against origin/main
# and fails when that ref is missing, so it needs full history (fetch-depth: 0).
chk_test_shape() {
  python3 scripts/test_audit.py --gate
}
# ADR 0014 puts shipped plugin code on Python, stdlib only; ADR 0031 pins the
# floor at 3.10. This check proves that floor by
# asking a real 3.10 interpreter, never by pattern-matching source for
# "APIs newer than the floor" — the first version of this gate was exactly
# such a denylist, and it reported the shipped tree clean while
# hooks/lib/cost_meter.py used PEP 584's `dict | dict`, which the then-floor
# 3.8 rejected. The floor has since moved to 3.10 (ADR 0031); the lesson that
# the interpreter is the oracle has not.
#
# Byte-compile catches syntax; the import probe catches evaluation (a PEP 585
# generic in a module-level type alias compiles everywhere and raises below
# the floor). Neither executes a function BODY, so a runtime-only API used
# only inside one stays invisible to both — closed by also actually running
# the shipped-tree test slice under the floor interpreter (#1650; see
# scripts/import_probe_shipped.py's docstring and this function's own
# comments below for the current three-stage shape: compile, import, run).
#
# Fails — never skips — when no 3.10 can be obtained. A gate that quietly
# downgrades to "skipped" on the machines least likely to have the floor
# interpreter is the failure mode this whole check exists to prevent.
_resolve_python310() {
  if command -v python3.10 >/dev/null 2>&1; then
    command -v python3.10
    return 0
  fi
  if command -v uv >/dev/null 2>&1; then
    uv python find 3.10 2>/dev/null && return 0
    uv python install 3.10 >/dev/null 2>&1 && uv python find 3.10 2>/dev/null && return 0
  fi
  return 1
}

# The NEWEST interpreter the suite is asserted to work on (issue #1837). The
# floor (3.10) and this ceiling bracket the supported range; nothing else in
# CI pins a version, so raising support to a new Python is a deliberate
# one-line edit here rather than a side effect of a runner-image bump.
PYTHON_CEILING="3.14"

_resolve_python_ceiling() {
  if command -v "python${PYTHON_CEILING}" >/dev/null 2>&1; then
    command -v "python${PYTHON_CEILING}"
    return 0
  fi
  if command -v uv >/dev/null 2>&1; then
    uv python find "$PYTHON_CEILING" 2>/dev/null && return 0
    uv python install "$PYTHON_CEILING" >/dev/null 2>&1 &&
      uv python find "$PYTHON_CEILING" 2>/dev/null && return 0
  fi
  return 1
}

# Interpreters BELOW the floor that /doctor must still run on: its modules keep
# a top level that parses and runs there, so a too-old interpreter reports its
# version (--probe) and the python-floor row names the floor in the full report,
# instead of a SyntaxError or traceback. Parse-only tests cannot show either RUNS
# there, so run both.
PROBE_BELOW_FLOOR_PYTHONS="3.8 3.9"

_resolve_below_floor_python() {
  if command -v uv >/dev/null 2>&1; then
    uv python find "$1" 2>/dev/null && return 0
    uv python install "$1" >/dev/null 2>&1 && uv python find "$1" 2>/dev/null && return 0
  fi
  return 1
}

# Reads doctor.py --json on stdin. Passes when the report is valid JSON, its
# python-floor row is a fail (the old interpreter was seen and named), and no
# check ended as an internal error.
DOCTOR_FLOOR_REPORT_CHECK='
import json, sys
checks = json.load(sys.stdin)["checks"]
floor = [c for c in checks if c["id"] == "python-floor"]
internal = [c["id"] for c in checks if c["summary"].startswith("internal error")]
sys.exit(0 if floor and floor[0]["status"] == "fail" and not internal else 1)
'

# The full report under `$2` (version `$1`), judged by `$3`. Exit 0 or 1 is
# judged as a report (the JSON check rejects a traceback that exits 1); exit 2
# or higher, or a signal, is a crash. DEV_TEAM_PYTHON makes py.sh hand the probe
# the same old interpreter, so the python-floor row sees it. CLAUDE_PLUGIN_ROOT
# pins the run to this checkout, and CLAUDE_CONFIG_DIR points at a config
# directory that does not exist under the scratch project, so the run never
# reads the installed plugin cache or the real ~/.claude. GIT_CEILING_DIRECTORIES
# stops git's upward search at the scratch project, so the run never finds the
# checkout's own repository.
_check_doctor_report_below_floor() {
  local version="$1" interpreter="$2" validator="$3" project report code
  project="$(mktemp -d "${RUNDIR:-${TMPDIR:-/tmp}}/doctor-floor-XXXXXX")" || return 1
  # This function owns the RETURN trap for its lifetime and clears it on exit
  # (a RETURN trap outlives the function that set it). A caller that sets its
  # own RETURN trap must save and restore it around this call.
  trap 'rm -rf "$project"; trap - RETURN' RETURN
  report="$(CLAUDE_PLUGIN_ROOT="$PWD/plugins/dev-team" CLAUDE_CONFIG_DIR="$project/config" \
    GIT_CEILING_DIRECTORIES="$project" \
    DEV_TEAM_PYTHON="$interpreter" "$interpreter" plugins/dev-team/scripts/doctor.py --json --project "$project")"
  code=$?
  if [ "$code" -gt 1 ]; then
    printf 'doctor.py --json exited %s under Python %s (%s).\n' "$code" "$version" "$interpreter" >&2
    return 1
  fi
  if ! printf '%s\n' "$report" | "$validator" -c "$DOCTOR_FLOOR_REPORT_CHECK"; then
    printf 'doctor.py --json under Python %s: no python-floor fail row, or an internal error:\n%s\n' \
      "$version" "$report" >&2
    return 1
  fi
}

# Unlike the floor interpreter, a below-floor one is not required locally: a
# machine that cannot resolve it prints a visible note and the rest of the gate
# runs. In CI (`CI` or `GITHUB_ACTIONS` set) it is required, so a runner that
# cannot resolve one fails instead of passing on nothing. `$1` is the
# interpreter that judges the JSON report (the old one need not be trusted to).
_check_doctor_probe_below_floor() {
  local validator="$1" version interpreter output
  for version in $PROBE_BELOW_FLOOR_PYTHONS; do
    if ! interpreter="$(_resolve_below_floor_python "$version")" || [ -z "$interpreter" ]; then
      if [ -n "${CI:-}${GITHUB_ACTIONS:-}" ]; then
        printf 'No Python %s available in CI, and this gate does not skip there.\n' "$version" >&2
        return 1
      fi
      printf 'note: no Python %s available; not checking doctor.py under it.\n' "$version" >&2
      continue
    fi
    if ! output="$("$interpreter" plugins/dev-team/scripts/doctor.py --probe)"; then
      printf 'doctor.py --probe exited non-zero under Python %s (%s).\n' "$version" "$interpreter" >&2
      return 1
    fi
    if [ "${output//$'\n'/}" != "$output" ] ||
      ! printf '%s\n' "$output" | grep -Eqx ".+ ${version//./\\.}\\.[0-9]+"; then
      printf 'doctor.py --probe under Python %s printed %s, not one "<path> %s.<micro>" line.\n' \
        "$version" "$output" "$version" >&2
      return 1
    fi
    printf 'doctor.py --probe under Python %s: %s\n' "$version" "$output"
    _check_doctor_report_below_floor "$version" "$interpreter" "$validator" || return 1
    printf 'doctor.py --json under Python %s: python-floor fails, no internal error\n' "$version"
  done
}

# The pytest directory list every full run uses, and the test files it
# excludes (the csharp stryker wrapper suites are timing/signal sensitive and
# run on wrapper-windows.yml). Defined once: the --ignore flags, the shard
# list, the impact-map build, and the impact selection all derive from it.
PYTEST_DIRS=(
  plugins/dev-team/tests tests/repo tests/agents tests/commands
  tests/docs tests/knowledge tests/stack_aware tests/skills tests/scripts tests/hooks
)
PYTEST_EXCLUDES=(
  tests/scripts/test_csharp_stryker_net_wrapper.py
  tests/scripts/test_csharp_stryker_net_status_loop.py
)

# Prints "<flag>=<path>" (or "<flag> <path>" with a second arg) per exclude.
_pytest_exclude_flags() {
  local path
  for path in "${PYTEST_EXCLUDES[@]}"; do
    if [ -n "${2:-}" ]; then printf '%s\n%s\n' "$1" "$path"; else printf '%s=%s\n' "$1" "$path"; fi
  done
}

# CI_LOCAL_SHARD=i/N (CI matrix jobs) runs one slice of the full pytest
# directory list, chosen by scripts/pytest_shard.py; unset runs every test.
# Fills the global PYTEST_TARGETS array. A shard that cannot be resolved fails
# the check: running zero files and exiting 0 would be a silent green.
_pytest_targets() {
  local listed line flags=()
  while IFS= read -r line; do flags+=("$line"); done <<EOT
$(_pytest_exclude_flags --ignore)
EOT
  PYTEST_TARGETS=("${PYTEST_DIRS[@]}" "${flags[@]}")
  [ -n "${CI_LOCAL_SHARD:-}" ] || return 0
  flags=()
  while IFS= read -r line; do flags+=("$line"); done <<EOT
$(_pytest_exclude_flags --ignore separate)
EOT
  listed="$(python3 scripts/pytest_shard.py --shard "$CI_LOCAL_SHARD" \
    "${PYTEST_DIRS[@]}" "${flags[@]}")" || return 1
  PYTEST_TARGETS=()
  while IFS= read -r line; do PYTEST_TARGETS+=("$line"); done <<EOT
$listed
EOT
}

# Why the impact selection cannot run, or nothing when it can.
_impact_precondition() {
  if [ "${CI_LOCAL_FULL:-0}" = "1" ]; then
    echo "CI_LOCAL_FULL=1"
  elif [ -n "${CI_LOCAL_SHARD:-}" ]; then
    echo "CI_LOCAL_SHARD is set"
  elif [ -z "$BASE" ] || [ -z "$HEAD" ]; then
    echo "no push range supplied"
  fi
}

# Narrow PYTEST_TARGETS to the impact-selected test files and set
# IMPACT_NARROWED=1, or keep the full list and print why. impact_tests.py owns
# every refusal; this only reads its exit code and output.
_impact_select_targets() {
  local reason map selected errfile line rc
  local excludes=() files=()
  IMPACT_NARROWED=0
  reason="$(_impact_precondition)"
  if [ -z "$reason" ] && ! map="$(python3 scripts/impact_tests.py locate-map \
    ${CI_LOCAL_IMPACT_MAP:+--prefer "$CI_LOCAL_IMPACT_MAP"})"; then
    reason="no impact map (run: bash scripts/dev-setup.sh)"
  fi
  if [ -n "$reason" ]; then
    printf 'pytest: full suite — %s\n' "$reason"
    return 0
  fi
  while IFS= read -r line; do excludes+=("$line"); done <<EOT
$(_pytest_exclude_flags --exclude separate)
EOT
  errfile="$RUNDIR/impact-select.err"
  selected="$(python3 scripts/impact_tests.py select --map "$map" \
    --changed-from-range "$BASE" "$HEAD" --changed-since-map --changed-from-git \
    "${excludes[@]}" 2>"$errfile")"
  rc=$?
  if [ "$rc" -ne 0 ]; then
    reason="$(tail -n 1 "$errfile")"
    reason="${reason#impact_tests: }"
    printf 'pytest: full suite — %s\n' "${reason:-impact_tests.py exited $rc}"
    return 0
  fi
  while IFS= read -r line; do [ -n "$line" ] && files+=("$line"); done <<EOT
$selected
EOT
  PYTEST_TARGETS=("${files[@]}")
  IMPACT_NARROWED=1
  printf 'pytest: impact-selected %d test file(s) from %s (CI_LOCAL_FULL=1 runs all)\n' \
    "${#files[@]}" "$map"
}

chk_python_floor() {
  local py310
  if ! py310="$(_resolve_python310)" || [ -z "$py310" ]; then
    printf 'No Python 3.10 interpreter available, and this gate does not skip.\n' >&2
    printf 'Install one:  uv python install 3.10   (or apt/brew a python3.10)\n' >&2
    printf 'ADR 0031 sets the shipped floor at 3.10; see tests/repo/test_python_floor.py.\n' >&2
    return 1
  fi
  printf 'floor interpreter: %s (%s)\n' "$py310" "$("$py310" -V 2>&1)"

  find plugins/dev-team -name '*.py' \
    -not -path '*/tests/*' \
    -not -path '*rule-fixtures*' \
    -print0 | xargs -0 -n1 "$py310" -m py_compile || return 1

  "$py310" scripts/import_probe_shipped.py || return 1

  _check_doctor_probe_below_floor "$py310" || return 1

  # Byte-compile + import prove the shipped tree PARSES and LOADS on the floor
  # interpreter, but neither executes a function BODY — a runtime-only API used
  # only inside a function (e.g. asyncio.to_thread, 3.9+) stays invisible to
  # both (issue #1650; the real incident was orchestrator.py, caught only by
  # manual review, not this gate). Actually EXERCISE a representative slice of
  # the suite under the floor interpreter to close that gap, per this repo's
  # own "verify a runtime property by exercising it at runtime" rule.
  #
  # Scoped to the test files that exercise the shipped
  # plugins/dev-team/scripts/*.py modules whose function bodies carry
  # floor-sensitive runtime behavior:
  #   - the five agent scripts (progress_guardian, token_efficiency_review,
  #     codebase_recon, orchestrator, claude_setup_review) — six test files for
  #     five scripts, since orchestrator alone has two (test_orchestrator.py +
  #     test_orchestrator_cli.py);
  #   - the three coverage-discovery modules (coverage_config,
  #     coverage_discovery_dotnet, coverage_discovery_js), because
  #     coverage_config's parse_iso8601 carries an explicit 3.10-vs-3.11
  #     compatibility shim (`datetime.fromisoformat` rejects a trailing `Z`
  #     before 3.11) — the #1650 shape exactly, one paragraph up;
  #   - examination_gate.py, whose parse_timestamp reads a trailing `Z` as
  #     `+00:00` for the same 3.10 reason;
  #   - doctor.py, whose `--probe` mode and 3.8-parseable top level are the one
  #     property of that script that is floor-sensitive by design: the test module
  #     runs `doctor.py --probe` under the interpreter that runs pytest. The
  #     below-floor half of that claim is run above, by
  #     `_check_doctor_probe_below_floor` (--probe and the full --json report).
  #
  # Every OTHER shipped, tested plugins/dev-team/scripts/*.py module is
  # accounted for in tests/repo/test_python_floor.py's SLICE_EXCLUSIONS, with
  # a reason — never silently absent from both (issue #1829).
  #
  # NOTE the two test roots — the agent-script tests live under repo-root
  # tests/scripts/ while the coverage ones live under
  # plugins/dev-team/tests/scripts/. One invocation spans both safely for the
  # reason pytest.ini's own --import-mode=importlib comment gives (#1120); the
  # args' common ancestor is the repo root, so that pytest.ini is the one in
  # effect. A path listed here that later disappears fails the gate loudly
  # (pytest exits 4, "file or directory not found") rather than silently
  # shrinking the slice — and tests/repo/test_python_floor.py's FLOOR_TEST_SLICE
  # holds this list to that file's declaration in both directions.
  #
  # This is NOT all of tests/scripts/, which also covers non-shipped repo-root dev
  # tooling (mutation-testing harnesses, stryker wrappers, etc.) that isn't
  # bound by the shipped-tree floor and legitimately uses newer stdlib APIs
  # (confirmed live: scripts/experiment_install_harness.py's `from datetime
  # import UTC` needs 3.11+ and correctly has no business running on 3.10).
  # jsonschema/pytest-asyncio are the two extra runtime deps some of these
  # files need beyond pytest itself — pinned to requirements-dev.txt's exact
  # specifiers (the single declaration point for these versions) so this
  # slice can never resolve a different toolchain than the rest of the gate
  # is pinned to (#1676's lesson: an unbounded --with spec makes the gate's
  # verdict depend on the day a contributor last resolved their environment).
  # Provisioned into an ephemeral uv-managed venv so this gate never touches
  # the system/dev interpreter's own site-packages.
  if ! command -v uv >/dev/null 2>&1; then
    printf 'uv not found — cannot provision pytest for the floor interpreter.\n' >&2
    printf 'Install uv (https://docs.astral.sh/uv/) so this gate can run the floor-interpreter test slice under %s.\n' "$py310" >&2
    return 1
  fi
  # PYTEST_ADDOPTS/PYTEST_DISABLE_PLUGIN_AUTOLOAD are cleared, not inherited: an
  # ambient `PYTEST_ADDOPTS=--collect-only` in a contributor's shell (or a future
  # `env:` block in the CI job) would otherwise make this gate execute zero
  # function bodies and still exit 0 — a green gate proving exactly nothing.
  # `|| return 1` makes the verdict explicit rather than positional: a bash
  # function returns its LAST command's status, and ci-local.sh runs without
  # `set -e`, so any line appended after this one would otherwise silently
  # become the gate's answer. The compile and import stages above already do
  # this; the stage that matters most did not.
  PYTEST_ADDOPTS= PYTEST_DISABLE_PLUGIN_AUTOLOAD= uv run --python "$py310" \
    --with 'pytest>=7.0' --with 'pytest-asyncio>=0.23' --with 'jsonschema>=4.0' \
    -m pytest \
    tests/scripts/test_codebase_recon.py \
    tests/scripts/test_orchestrator.py \
    tests/scripts/test_orchestrator_cli.py \
    tests/scripts/test_progress_guardian.py \
    tests/scripts/test_token_efficiency_review_script.py \
    tests/scripts/test_claude_setup_review.py \
    tests/scripts/test_extract_session_report.py \
    tests/scripts/test_session_report_golden.py \
    plugins/dev-team/tests/scripts/test_coverage_config.py \
    plugins/dev-team/tests/scripts/test_coverage_discovery_dotnet.py \
    plugins/dev-team/tests/scripts/test_coverage_discovery_js.py \
    tests/scripts/test_examination_gate.py \
    tests/scripts/test_doctor.py \
    plugins/dev-team/tests/scripts/test_sql_detector_core.py \
    plugins/dev-team/tests/scripts/test_sql_rules_correctness.py \
    plugins/dev-team/tests/scripts/test_sql_extract.py \
    plugins/dev-team/tests/scripts/test_sql_rules_ddl.py \
    -q || return 1
}

# Opt-in locally (OPTIONAL_CHECKS), always-run in CI as its own `Python
# ceiling` job. Two reasons it must not join the default local pool, both
# observed rather than assumed:
#   1. It runs the SAME full suite as chk_hook_units. Concurrently, the two
#      processes race on hooks/careful-state.json — a fixed real path several
#      test files write by design (see their own docstrings). The xdist_group
#      mark pins those tests to one worker WITHIN a pytest run; it cannot
#      protect against two separate pytest processes. Measured: 3 failures
#      (test_code_intelligence_nudge, test_destructive_guard) that vanish when
#      either check runs alone.
#   2. Same wall-clock argument chk_coverage_report already makes above —
#      duplicating the long-pole suite for every push buys little locally when
#      CI shards each gate into its own job.
# CI is where this gate has teeth, and there it is the sole check in its job.
chk_python_ceiling() {
  local pyceil
  if ! pyceil="$(_resolve_python_ceiling)" || [ -z "$pyceil" ]; then
    printf 'No Python %s interpreter available, and this gate does not skip.\n' "$PYTHON_CEILING" >&2
    printf 'Install one:  uv python install %s   (or apt/brew a python%s)\n' "$PYTHON_CEILING" "$PYTHON_CEILING" >&2
    printf 'See issue #1837: the floor gate says nothing about the newest supported interpreter.\n' >&2
    return 1
  fi
  printf 'ceiling interpreter: %s (%s)\n' "$pyceil" "$("$pyceil" -V 2>&1)"

  if ! command -v uv >/dev/null 2>&1; then
    printf 'uv not found — cannot provision pytest for the ceiling interpreter.\n' >&2
    printf 'Install uv (https://docs.astral.sh/uv/) so this gate can run the suite under %s.\n' "$pyceil" >&2
    return 1
  fi

  # Deliberately the FULL pytest directory list, not chk_python_floor's narrow
  # slice. The incident that motivated this gate (#1832, fixed in #1833) was a
  # `Path.glob` contract change in CPython 3.13 that broke
  # plugins/dev-team/tests/scripts/test_coverage_discovery_js.py — a file the
  # floor slice does not include. A ceiling gate running only that slice would
  # have reported green on the exact regression it exists to catch, which is
  # this repo's own "a gate that cannot fail is worse than no gate" rule.
  #
  # Same --ignore pair as chk_hook_units (the csharp stryker wrapper suites are
  # timing/signal sensitive and live on wrapper-windows.yml), and the same
  # loadgroup rationale. Deps are provisioned into an ephemeral uv-managed venv
  # so this gate never touches the system interpreter's site-packages, and are
  # pinned to requirements-dev.txt's specifiers so the gate's verdict cannot
  # drift with a contributor's environment (#1676's lesson).
  #
  # PYTEST_ADDOPTS/PYTEST_DISABLE_PLUGIN_AUTOLOAD are cleared, not inherited —
  # same rationale as chk_python_floor above: an ambient
  # `PYTEST_ADDOPTS=--collect-only` in a contributor's shell (or a future CI
  # `env:` block) would otherwise make this gate execute zero function bodies
  # and still exit 0. This gate is this repo's designated backstop for the
  # #1832 class of regression and is `exempt` (advisory-only) in
  # .github/required-status-checks.json, so nothing else catches a silently
  # neutralized run of it (#1876).
  _pytest_targets || return 1
  PYTEST_ADDOPTS= PYTEST_DISABLE_PLUGIN_AUTOLOAD= uv run --python "$pyceil" \
    --with 'pytest>=7.0' --with 'pytest-asyncio>=0.23' --with 'pytest-xdist>=3.0' \
    --with 'jsonschema>=4.0' --with 'PyYAML>=6.0' --with 'hypothesis>=6.0' \
    -m pytest \
    "${PYTEST_TARGETS[@]}" \
    -q -n auto --dist loadgroup
}

chk_semgrep_fixtures() { python3 scripts/audit-semgrep-fixtures.py; }
chk_harness_smoke()    { python3 tests/security-assessment/harness/smoke_test.py; }
chk_harness_scope()    { python3 tests/security-assessment/harness/scope_enforcement_test.py; }
# Lightweight nav gate: assemble the docs tree, then assert every mkdocs nav
# entry resolves to a file (the breakage a deleted/renamed doc leaves behind).
# The full mkdocs build + lychee body-link scan stay CI-only (link-check.yml) so
# mkdocs/lychee never become local prereqs.
chk_nav_integrity() {
  bash scripts/assemble-docs.sh >/dev/null 2>&1 || return 1
  python3 scripts/check_nav_integrity.py
}
chk_eval_semver() {
  if [ -n "$BASE" ] && [ -n "$HEAD" ]; then
    bash scripts/eval_semver_classify.sh "$BASE" "$HEAD"
  else
    printf '%s∼ skipped (no BASE/HEAD range supplied)%s\n' "$yellow" "$reset"
  fi
}
chk_eslint() {
  if command -v npx >/dev/null 2>&1; then
    npx --no-install eslint
  else
    printf '%s∼ skipped (npx not found)%s\n' "$yellow" "$reset"
  fi
}
# Node tests for the ESLint template that /setup scaffolds into user projects
# (plugins/dev-team/templates/eslint), run under ESLint 10 (the repo-root
# install, pinned by package-lock.json) and ESLint 9 (pinned in
# templates/eslint/dev/package.json). Then the post-edit hook's real-ESLint
# pytest tests, and the test that proves this gate fails on a broken fixture;
# DEVTEAM_REQUIRE_REAL_ESLINT=1 makes both fail instead of skip when ESLint is
# missing, and this gate fails when that nested run skips or passes nothing.
# Covers Node on the host OS only (ubuntu in CI, macOS locally), not Windows.
# Locally a missing node/npm skips; under CI it fails.
#
# This gate never runs `npm ci`: it deletes node_modules, and chk_hook_units
# reads templates/eslint/dev/node_modules concurrently in the same pool. It
# verifies both installs instead and tells you to run `npm ci` there.
# scripts/dev-setup.sh and the `eslint-templates` CI job provision them.
#
# DEVTEAM_ESLINT_TEMPLATES_DIR points the gate at another copy of the template
# tree (the broken-fixture test does this). DEVTEAM_ESLINT_GATE_NESTED=1 skips
# the pytest stage, so that test's inner gate run cannot recurse into itself.
chk_eslint_templates() {
  local tpl="${DEVTEAM_ESLINT_TEMPLATES_DIR:-plugins/dev-team/templates/eslint}"
  # DEVTEAM_ESLINT_REPO_DIR replaces the repo root for the ESLint 10 install
  # check and the ESLint 10 test run; the gate's own tests use it so they need
  # no host install.
  local root="${DEVTEAM_ESLINT_REPO_DIR:-$PWD}" rc=0 dev version expected target out
  if ! command -v node >/dev/null 2>&1 || ! command -v npm >/dev/null 2>&1; then
    if [ -n "${CI:-}" ]; then
      printf '%s✗ node and npm are required in CI%s\n' "$red" "$reset"
      return 1
    fi
    printf '%s∼ skipped (node or npm not found; install Node, then: npm ci)%s\n' "$yellow" "$reset"
    return 0
  fi
  dev="$(cd "$tpl/dev" && pwd)" || return 1
  # Preflight both installs before any slow test runs.
  for expected in 10 9; do
    if [ "$expected" = "10" ]; then target="$root"; else target="$dev"; fi
    version="$(node -p 'require(process.argv[1]).version' "$target/node_modules/eslint/package.json" 2>/dev/null)" || {
      printf '%s✗ ESLint is not installed under %s; run npm ci in %s%s\n' "$red" "$target" "$target" "$reset"
      return 1
    }
    if [ "${version%%.*}" != "$expected" ]; then
      printf '%s✗ ESLint %s found under %s; this gate needs ESLint %s (run npm ci in %s)%s\n' \
        "$red" "$version" "$target" "$expected" "$target" "$reset"
      return 1
    fi
    if ! python3 scripts/npm_lock_current.py "$target"; then
      printf '%s✗ node_modules under %s differ from its package-lock.json; run npm ci in %s%s\n' \
        "$red" "$target" "$target" "$reset"
      return 1
    fi
  done
  for expected in 10 9; do
    if [ "$expected" = "10" ]; then target="$root"; else target="$dev"; fi
    version="$(node -p 'require(process.argv[1]).version' "$target/node_modules/eslint/package.json")"
    printf 'ESLint major %s (%s): node --test in %s\n' "$expected" "$version" "${dev#"$root"/}"
    (cd "$dev" && DEVTEAM_ESLINT_ROOT="$target" node --test "tests/**/*.test.js") || rc=1
  done
  if [ -z "${DEVTEAM_ESLINT_GATE_NESTED:-}" ]; then
    out="$(mktemp "${TMPDIR:-/tmp}/eslint-templates-XXXXXX")"
    env -u DEVTEAM_ESLINT_ROOT DEVTEAM_REQUIRE_REAL_ESLINT=1 \
      python3 -m pytest -q -rs plugins/dev-team/tests/hooks/test_post_lint.py \
      tests/scripts/test_ci_eslint_templates_gate.py >"$out" 2>&1 || rc=1
    cat "$out"
    if ! python3 scripts/pytest_ran_all.py "$out"; then
      printf '%s✗ the real-ESLint pytest stage skipped tests or passed none; it must run them all%s\n' "$red" "$reset"
      rc=1
    fi
    rm -f "$out"
  fi
  return "$rc"
}
# Python lint (ruff.toml at repo root excludes fixture/eval-corpus snippet
# dirs — see that file's header comment for why). Same tool /code-review and
# /build's self-heal dispatch on Python files (plugins/dev-team/skills/
# static-analysis-integration/SKILL.md); this gate keeps the repo's own
# Python at the bar those skills hold contributor changes to.
#
# Invoked as `python3 -m ruff`, never the bare `ruff` binary (#1676). Both can
# be present at once and disagree — this repo's own container carried a uv-
# installed 0.15.8 on PATH alongside requirements-dev.txt's 0.16.1, which
# reported 21 findings the binary called clean. The module form resolves to
# the version this repo PINS, so the gate means the same thing here, in CI,
# and on every contributor machine.
# `ruff format --check` runs here too, so formatter drift fails the same gate
# as a lint finding.
chk_ruff() { python3 -m ruff check . && python3 -m ruff format --check .; }
# plugins/dev-team/tests/hooks/parity/ (the .sh↔.py parity harness) was retired
# in #618 (epic #572) once every shipped hook + script became Python-only. The
# going-forward coverage lives in plugins/dev-team/tests/hooks/test_*.py and
# tests/repo/test_*.py (pytest, both invoked here via chk_hook_units). Every
# content-guard *.bats fixture suite has now been ported to pytest (epic
# #668) and bats-core itself is retired (#677) — chk_hook_units is the sole
# content-guard gate; there is no separate bats check left to fold in.
chk_hook_units() {
  if ! python3 -c 'import pytest' >/dev/null 2>&1; then
    printf '%s∼ skipped (pytest not installed — see requirements-dev.txt)%s\n' "$yellow" "$reset"
    return 0
  fi
  # Tree-hash cache (#2002). This suite ran 1,029 times in 30 days (27% of all
  # pytest invocations), including 35 sessions that re-ran the identical
  # command >= 8 times and one that ran it 34 times. The waste is re-running an
  # UNCHANGED tree, which a content hash detects exactly.
  #
  # The key covers the whole working tree, not a per-check subset: hashing
  # everything costs ~0.1s against a ~90s suite, so a subset buys nothing and
  # would reintroduce the superset problem #2003 documents (a path the suite
  # reads but the hash forgot = a silent false skip). ci_tree_cache.py answers
  # "not fresh" on every failure path, so an unreadable cache or a git error
  # runs the suite rather than skipping it.
  #
  # Opt out with CI_LOCAL_NO_TREE_CACHE=1.
  if [ "${CI_LOCAL_NO_TREE_CACHE:-0}" != "1" ] && [ -z "${CI_LOCAL_SHARD:-}" ] \
    && python3 scripts/ci_tree_cache.py is-fresh chk_hook_units >/dev/null 2>&1; then
    printf '%s∼ skipped (tree unchanged since this suite last passed; CI_LOCAL_NO_TREE_CACHE=1 to force)%s\n' \
      "$yellow" "$reset"
    return 0
  fi
  # tests/agents/, tests/commands/, tests/docs/, tests/knowledge/, and
  # tests/stack_aware/ (formerly tests/bats/) were ported from bats to pytest under issue #675 (epic
  # #668). tests/repo/'s eval/cost/telemetry/workflow-audit suites were
  # ported under #672 (epic #668) and already ran here. tests/skills/ was
  # ported under issue #674. tests/scripts/ was ported under issue #676 and
  # is folded in here for the first time by #677 (its former bats runner,
  # chk_bats_content_rest, retired with bats-core itself) — excluding the
  # csharp_stryker_net_* wrapper tests, which stay on their own dedicated
  # Windows workflow (wrapper-windows.yml) because they are timing/signal
  # sensitive and not portable to this runner.
  # tests/hooks/ (repo-root, distinct from plugins/dev-team/tests/hooks/)
  # joined this list in #1475: it used to be excluded on the belief its
  # suites needed stryker/pitest or were timing-based. Neither is true of
  # this directory's own *.py test files — the stryker/pitest/mutmut ADAPTER
  # tests that actually shell out to those tools live in
  # plugins/dev-team/tests/hooks/ (already covered by `plugins/dev-team/tests`
  # below); this directory's tests only read static fixture files it hosts at
  # tests/hooks/fixtures/ + tests/hooks/fake-bin/ (consumed cross-tree by
  # plugins/dev-team/tests/hooks/test_mutation_adapters_lib.py), never invoke
  # a real stryker/pitest binary. Repo-root tests/hooks/ is fast,
  # deterministic, and portable. Its exclusion let two hooks.json dispatch-
  # matcher regressions from ADR 0026's retirement of
  # hooks/agent_model_resolve.py go silently red for a full migration.
  # This suite is the wall-clock long pole. Parallelize it across cores when
  # pytest-xdist is installed (declared in requirements-dev.txt); fall back to a
  # serial run when it is absent so the gate never hard-depends on xdist.
  # --dist loadfile keeps every test from one file on a single worker, preserving
  # intra-file execution order — the git-subprocess suites (e.g. progress_guardian)
  # are order-sensitive and race when their tests are split across workers.
  # Worker count (#1129): `-n auto` spawns one worker per core. In a FULL local
  # run (no --only) this check is dispatched inside ci-local.sh's outer parallel
  # pool alongside ~17 other checks, so `auto` oversubscribes every core and
  # starves the co-runners — eslint measured 2.3s solo but 34.7s here while
  # pytest's workers held the cores. This suite is coordination-bound (~2.7 cores
  # of real work even at -n auto), so leaving ~1/3 of the cores for the pool
  # barely moves its own wall-clock while letting the light co-runners finish in
  # the freed headroom. Under --only (CI shards each gate into its own job) pytest
  # is effectively the sole heavy check, so keep -n auto there — no co-runners to
  # protect, and small CI runners want every core.
  parallel=()
  if python3 -c 'import xdist' >/dev/null 2>&1; then
    local workers="auto"
    if [ -z "$ONLY" ]; then
      local cores
      cores="$(getconf _NPROCESSORS_ONLN 2>/dev/null || echo 4)"
      case "$cores" in '' | *[!0-9]*) cores=4 ;; esac
      workers=$(( cores - cores / 3 ))
      [ "$workers" -ge 2 ] || workers=2
    fi
    # loadgroup is a strict superset of loadfile: ungrouped tests still get
    # file-level grouping, but tests carrying an explicit xdist_group mark
    # (e.g. "careful-state-shared-file", test-improve issue-1354 Story 6)
    # are additionally forced onto the SAME worker even across different
    # files — closing a real, observed flakiness source: several test files
    # write to hooks/careful-state.json, a fixed real path (not
    # tmp_path-isolated by design — see those files' own docstrings), and
    # loadfile alone doesn't stop two DIFFERENT files' tests from racing on
    # it when scheduled to different workers concurrently.
    parallel=(-n "$workers" --dist loadgroup)
  fi
  _pytest_targets || return 1
  IMPACT_NARROWED=0
  [ "$IMPACT_SELECT" = "1" ] && _impact_select_targets
  python3 -m pytest "${PYTEST_TARGETS[@]}" \
    ${parallel[@]+"${parallel[@]}"}
  local rc=$?
  # Record ONLY on green (#2002): a red run must never poison the cache into
  # skipping the very failure it just found.
  # A passing shard or impact-selected subset says nothing about the rest of
  # the suite, so neither records.
  if [ "$rc" -eq 0 ] && [ "${CI_LOCAL_NO_TREE_CACHE:-0}" != "1" ] && [ -z "${CI_LOCAL_SHARD:-}" ] \
    && [ "$IMPACT_NARROWED" != "1" ]; then
    python3 scripts/ci_tree_cache.py record chk_hook_units >/dev/null 2>&1 || true
  fi
  return "$rc"
}
# Informational coverage report over the plugin's own source (.coveragerc) —
# a SEPARATE, SERIAL run, deliberately not folded into chk_hook_units above.
# Sharing chk_hook_units's parallel run with an informational, always-slower
# --cov pass was the wrong design regardless of cause: determinism (a hard
# quality target) on the gate every push depends on outranks this report's
# own wall-clock (test-improve issue-1354, Story 1). Always exits 0 —
# informational only, and a coverage-run-only failure (extremely unlikely,
# since it's the same tests) is logged, not gated.
chk_coverage_report() {
  if ! python3 -c 'import pytest_cov' >/dev/null 2>&1; then
    printf '%s∼ skipped (pytest-cov not installed — see requirements-dev.txt)%s\n' "$yellow" "$reset"
    return 0
  fi
  _pytest_targets || return 1
  python3 -m pytest "${PYTEST_TARGETS[@]}" \
    --cov=plugins/dev-team/hooks --cov=scripts --cov-report=term -q \
    || printf '%s∼ coverage-instrumented run reported test failures — informational only, not gating%s\n' "$yellow" "$reset"
  return 0
}

# Builds the impact map (.cache/impact-map.json) that --impact-select reads, over
# the same targets chk_hook_units runs. The impact-map workflow calls this on
# main, so the map and the gate cannot disagree about which tests exist.
chk_impact_map() {
  local line ignores=()
  while IFS= read -r line; do ignores+=("$line"); done <<EOT
$(_pytest_exclude_flags --ignore)
EOT
  python3 scripts/impact_tests.py build --out .cache/impact-map.json -- \
    "${PYTEST_DIRS[@]}" "${ignores[@]}" -n auto --dist loadgroup
}

# Ordered list of "label::function". Order defines both the replay order and the
# summary order (declared order, independent of completion order).
CHECKS=(
  "shellcheck — security-assessment helper scripts::chk_shellcheck_helpers"
  "shellcheck — test scripts::chk_shellcheck_tests"
  "security-assessment shell test suite (run-all.sh)::chk_sa_shell_suite"
  "cost-regression check::chk_cost_regression"
  "semgrep rule fixtures (audit-semgrep-fixtures.py)::chk_semgrep_fixtures"
  "red-team harness smoke (smoke_test.py)::chk_harness_smoke"
  "red-team harness scope enforcement (scope_enforcement_test.py)::chk_harness_scope"
  "rules-vs-prompts audit (audit-rules-vs-prompts.sh)::chk_rules_vs_prompts"
  "prefer-Python-over-bash audit (check-python-only.py)::chk_python_only"
  "test-shape gate: no new prose-pin or trivial-assert tests (test_audit.py --gate)::chk_test_shape"
  "eval corpus integrity (eval_grade.py --check-corpus)::chk_eval_corpus"
  "lens-validation corpus minimums (eval_fixture_coverage.py --lens-validation)::chk_lens_validation"
  "OE scoring staleness (advisory; oe_scoring_staleness.py)::chk_oe_staleness"
  "citation drift lint (citation_lint.py, advisory)::chk_citation_lint"
  "markdown reference integrity (check_md_references.py)::chk_md_references"
  "agent-registry token-drift check (measure_tokens.py --verify)::chk_registry_drift"
  "specs SKILL.md size budget (specs_skill_delta.py --check)::chk_specs_skill_size"
  "security-assessment MCP tool grant drift (check_security_assessment_mcp_tools.py)::chk_sa_mcp_tools"
  "skills catalog freshness (docs/skills.md)::chk_skills_index"
  "nav integrity (mkdocs nav → assembled file)::chk_nav_integrity"
  "eval-corpus semver contract::chk_eval_semver"
  # CI coverage of this array, audited in #1676 (union of every `--only=` list
  # in .github/workflows/ vs. the entries here). Two entries below run ONLY
  # here, and that is deliberate rather than an oversight:
  #   - chk_eval_semver   self-skips unless a BASE/HEAD range is supplied, so
  #                       it is structurally a range-driven check, not a
  #                       standing one.
  #   - chk_oe_staleness  declared advisory in its own label.
  # chk_nav_integrity is the fast local subset of link-check.yml's required
  # `nav-integrity` job (see that workflow's header). Everything else in this
  # array is named by some CI job's --only= list. Re-run that audit when
  # adding an entry: an always-run check that no CI job names is a gate only
  # a correctly-configured contributor machine enforces.
  "eslint::chk_eslint"
  "ESLint template tests under ESLint 9 and 10 (node --test)::chk_eslint_templates"
  "ruff check (Python lint)::chk_ruff"
  "shipped Python 3.10 floor (compile + import + test slice on a real 3.10)::chk_python_floor"
  "plugin hook + script unit tests (pytest plugins/dev-team/tests)::chk_hook_units"
)

# Opt-in-only checks: never run as part of the default (no --only) full gate,
# only reachable via an explicit --only=<fn>. Distinct from the checks above,
# which always run. chk_coverage_report is the first entry — it duplicates
# chk_hook_units's full suite run under coverage instrumentation, so folding
# it into the default gate would roughly double every push's/CI's wall-clock
# for an informational report most invocations don't need. Run it on demand:
# `bash scripts/ci-local.sh --only=chk_coverage_report`.
OPTIONAL_CHECKS=(
  "impact map build (impact_tests.py build; .cache/impact-map.json)::chk_impact_map"
  "coverage report (informational; pytest --cov)::chk_coverage_report"
  "Python ceiling (full suite on a real $PYTHON_CEILING)::chk_python_ceiling"
)

# --only=fn[,fn...] : keep just the named checks (CI invokes per-job subsets;
# developers reach OPTIONAL_CHECKS entries the same way).
if [ -n "$ONLY" ]; then
  filtered=()
  for entry in ${CHECKS[@]+"${CHECKS[@]}"} ${OPTIONAL_CHECKS[@]+"${OPTIONAL_CHECKS[@]}"}; do
    fn="${entry##*::}"
    case ",$ONLY," in *",$fn,"*) filtered+=("$entry") ;; esac
  done
  if [ "${#filtered[@]}" -eq 0 ]; then
    printf '%s%sNo checks matched --only=%s%s\n' "$bold" "$red" "$ONLY" "$reset" >&2
    exit 2
  fi
  CHECKS=(${filtered[@]+"${filtered[@]}"})
fi

# _render_timing_if_enabled — opt-in (CI_LOCAL_TIMING=1 exactly). Renders the
# timing section from the per-index files in $RUNDIR, labels in declared CHECKS
# order (index-aligned with the aggregation loop below). Any other flag value —
# 0, false, empty, unset — returns immediately and prints nothing.
_render_timing_if_enabled() {
  [ "${CI_LOCAL_TIMING:-}" = "1" ] || return 0
  local labels=() e
  for e in ${CHECKS[@]+"${CHECKS[@]}"}; do labels+=("${e%%::*}"); done
  ci_render_timing "$RUNDIR" ${labels[@]+"${labels[@]}"}
}

# --- dispatch (bounded FIFO pool; no `wait -n`, so portable to bash 3.2) ----
RUNDIR="$(mktemp -d)"
trap 'rm -rf "$RUNDIR"' EXIT

printf '%srunning %d checks, up to %d in parallel…%s\n' "$bold" "${#CHECKS[@]}" "$JOBS" "$reset"

# Time the entire concurrent dispatch region for the opt-in timing summary. The
# `time` keyword (TIMEFORMAT='%R' -> bare real seconds) is a shell builtin — no
# subprocess, portable to macOS bash 3.2 — and its report is redirected to a file
# in $RUNDIR, so a run with timing disabled pays only the keyword and prints
# nothing extra. `wait` stays inside the timed block so the total is true
# wall-clock, not the sum of per-check times.
TIMEFORMAT='%R'
{ time {
pids=()
idx=0
for entry in "${CHECKS[@]}"; do
  fn="${entry##*::}"
  # --changed-only: skip suites whose watched paths saw no change. Record the
  # skip as a passing result so the aggregation below logs it in declared order.
  if [ "$CHANGED_ONLY" = "1" ] && ! ci_suite_has_changes "$fn" "$CHANGED_LIST"; then
    printf '%s∼ skipped (no relevant changes)%s\n' "$yellow" "$reset" >"$RUNDIR/$idx.out"
    echo 0 >"$RUNDIR/$idx.rc"
    idx=$((idx + 1))
    continue
  fi
  # Second, independent skip lever (#2003): every changed file is provably
  # inert for this check. Universal quantifier, unlike the existential test
  # above — see the rationale in scripts/lib/ci-changed-only.sh. Reported with
  # its own wording so a reader can tell the two levers apart in the summary.
  if [ "$CHANGED_ONLY" = "1" ] && ci_suite_is_all_inert "$fn" "$CHANGED_LIST"; then
    printf '%s∼ skipped (every changed file is inert for this check)%s\n' \
      "$yellow" "$reset" >"$RUNDIR/$idx.out"
    echo 0 >"$RUNDIR/$idx.rc"
    idx=$((idx + 1))
    continue
  fi
  # Time each check with the `time` keyword (TIMEFORMAT='%R' -> bare real
  # seconds) inside its own subshell, writing the real time to a per-index file
  # alongside .out/.rc. One subshell owns each index, so concurrent checks cannot
  # corrupt each other's timing — the same isolation .out/.rc already rely on.
  # $? after the timed group is the check's own exit status (time is transparent).
  ( TIMEFORMAT='%R'
    { time "$fn" >"$RUNDIR/$idx.out" 2>&1; } 2>"$RUNDIR/$idx.time"
    echo $? >"$RUNDIR/$idx.rc" ) &
  pids+=("$!")
  idx=$((idx + 1))
  # Throttle: once JOBS are in flight, block on the oldest before launching more.
  if [ "${#pids[@]}" -ge "$JOBS" ]; then
    wait "${pids[0]}" 2>/dev/null || true
    pids=("${pids[@]:1}")
  fi
done
wait  # drain the remainder
}; } 2>"$RUNDIR/.total.time"

# --- aggregate in declared order -------------------------------------------
FAILURES=()
idx=0
for entry in "${CHECKS[@]}"; do
  label="${entry%%::*}"
  section "$label"
  cat "$RUNDIR/$idx.out" 2>/dev/null || true
  rc="$(cat "$RUNDIR/$idx.rc" 2>/dev/null || echo 1)"
  if [ "$rc" = "0" ]; then
    printf '%s✓ %s%s\n' "$green" "$label" "$reset"
  else
    printf '%s✗ %s%s\n' "$red" "$label" "$reset"
    FAILURES+=("$label")
  fi
  idx=$((idx + 1))
done

# --- summary ---------------------------------------------------------------
section "summary"
if [ "${#FAILURES[@]}" -eq 0 ]; then
  printf '%s%sAll local CI checks passed.%s\n' "$bold" "$green" "$reset"
  _render_timing_if_enabled
  exit 0
fi
printf '%s%s%d check(s) failed:%s\n' "$bold" "$red" "${#FAILURES[@]}" "$reset" >&2
for f in "${FAILURES[@]}"; do printf '  %s✗ %s%s\n' "$red" "$f" "$reset" >&2; done
_render_timing_if_enabled
exit 1
