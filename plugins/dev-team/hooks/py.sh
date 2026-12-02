#!/bin/sh
# py.sh — resolve a working Python 3 interpreter and exec it with the given args.
#
# Ships as .sh (not .py) by necessity: it runs BEFORE a Python interpreter is
# guaranteed on PATH, so it cannot itself be Python. This is the same
# pre-Python bootstrap carve-out ADR 0015 grants install.sh — not a regression
# on the "shipped scripts are Python" rule.
#
# Why it exists: every hook command in settings.json and the /version skill
# route their Python invocations through this shim so the plugin works on
# machines where Python 3 exists under a name other than `python3`. Notably
# Windows, where python.org installs `python.exe`/`py.exe` but NOT
# `python3.exe`, and the only `python3` on PATH is the WindowsApps
# app-execution-alias stub that refuses to run non-interactively. Many
# locked-down corporate users cannot install packages to fix this themselves
# but do have Python 3 as `python`/`py`.
#
# Resolution order: $DEV_TEAM_PYTHON override, then python3, py -3, python.
# Each candidate is *executed* (not just located with `command -v`) so the
# Store stub and Python 2 are rejected on behavior, not name. Discovery wants
# Python >= 3.10 (the shipped floor, ADR 0031). When only an older Python 3
# exists, py.sh warns on stderr and runs it anyway: a hook must not block on
# that, and /doctor must start so it can report `fail python-floor`.
#
# The winner is cached with its major.minor tag (`<command><TAB><tag>`), so a
# later call trusts a tagged cache entry at or above the floor without
# probing again. An untagged or below-floor entry is probed afresh. The cache file name carries a format version (-v2) so an older
# py.sh never misreads the tagged format. The below-floor warning prints once.
#
# Usage:  sh hooks/py.sh <script.py> [args...]
# Exit 2 (environment error) only when no Python 3 at all is found.

set -u

# Match version_check.py's cache convention: a bare /tmp literal is portable to
# Windows Git Bash (MSYS mounts it), so no ${TMPDIR:-/tmp} dance is needed.
# $DEV_TEAM_PY_CACHE overrides the path (used by tests for isolation).
CACHE="${DEV_TEAM_PY_CACHE:-/tmp/.dev-team-python-v2}"

# probe MIN "$@": succeeds when the command runs AND reports a version >= MIN,
# a Python tuple body such as "3, 10". All output is discarded so the Store
# stub's "not found" banner never surfaces and a candidate that prints nothing
# is judged purely on exit status.
probe() {
    min="$1"
    shift
    command -v "$1" >/dev/null 2>&1 || return 1
    "$@" -c "import sys; raise SystemExit(0 if sys.version_info >= ($min) else 1)" \
        >/dev/null 2>&1
}
valid() { probe "3, 10" "$@"; }
# An explicit DEV_TEAM_PYTHON only has to be a Python 3: the owner chose it,
# and `doctor` passes an old one on purpose so its python-floor check can
# report it.
override_valid() { probe "3, 0" "$@"; }

# Fast path: reuse a cached interpreter without probing when its tag is at or
# above the floor. Skipped when DEV_TEAM_PYTHON is set so an explicit override
# always wins over a stale cache.
TAB="$(printf '\t')"
if [ -z "${DEV_TEAM_PYTHON:-}" ] && [ -f "$CACHE" ]; then
    IFS="$TAB" read -r PY TAG <"$CACHE" 2>/dev/null || PY=""
    if [ -n "$PY" ] && command -v "${PY%% *}" >/dev/null 2>&1; then
        case "${TAG:-}" in
        3.1[0-9] | 3.[2-9][0-9] | [4-9].* | [1-9][0-9].*) exec $PY "$@" ;;
        esac
        # An untagged (older py.sh) or below-floor entry: probe it. The
        # word-split is intentional, as for DEV_TEAM_PYTHON.
        # shellcheck disable=SC2086
        if valid $PY; then
            exec $PY "$@"
        fi
    fi
fi

PY=""
FALLBACK=""
CACHEABLE=1
# Intentional word-split: DEV_TEAM_PYTHON may be a multi-word command like "py -3".
# shellcheck disable=SC2086
if [ -n "${DEV_TEAM_PYTHON:-}" ] && override_valid ${DEV_TEAM_PYTHON}; then
    PY="${DEV_TEAM_PYTHON}"
    CACHEABLE=0
else
    for CANDIDATE in "python3" "py -3" "python"; do
        # shellcheck disable=SC2086
        if valid $CANDIDATE; then
            PY="$CANDIDATE"
            break
        fi
        # shellcheck disable=SC2086
        if [ -z "$FALLBACK" ] && override_valid $CANDIDATE; then
            FALLBACK="$CANDIDATE"
        fi
    done
fi

if [ -z "$PY" ] && [ -n "$FALLBACK" ]; then
    # Only a Python 3 below the floor exists. Run it anyway (see the header).
    # shellcheck disable=SC2086
    FOUND="$($FALLBACK -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null)"
    # Warn once per cache path, not on every hook call.
    if [ ! -f "$CACHE.warned" ]; then
        echo "dev-team: Python 3.10+ is required (ADR 0031) but only '$FALLBACK' ${FOUND:+($FOUND) }was found; continuing with it. Install Python 3.10+ or set DEV_TEAM_PYTHON; run /doctor for detail." >&2
        : >"$CACHE.warned" 2>/dev/null || true
    fi
    PY="$FALLBACK"
    CACHEABLE=0
fi

if [ -z "$PY" ]; then
    echo "dev-team: no Python 3 interpreter found (tried \$DEV_TEAM_PYTHON, python3, py -3, python)." >&2
    echo "dev-team: install Python 3.10+ or set DEV_TEAM_PYTHON to a working interpreter." >&2
    exit 2
fi

# Best-effort cache; a read-only /tmp is non-fatal. Only a discovered
# interpreter at the floor is cached, with its major.minor tag.
if [ "$CACHEABLE" = 1 ]; then
    # shellcheck disable=SC2086
    TAG="$($PY -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null)"
    printf '%s\t%s\n' "$PY" "$TAG" >"$CACHE" 2>/dev/null || true
fi

exec $PY "$@"
