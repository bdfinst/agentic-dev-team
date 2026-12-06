"""#1236 — dev-setup.sh must skip the requirements-dev.txt install when the
deps are already present, and only install what is missing.

The substantive logic is the `dev_deps_satisfied()` probe: it decides whether
the pip install runs at all. These tests assert (1) the guard is wired into a
skip branch, and (2) the probe's module list stays in sync with
requirements-dev.txt — the drift the guard's own comment warns about, which
would otherwise let a newly-declared dep silently escape the "already
satisfied" check and reinstall on every run.
"""

from __future__ import annotations

import re

from _repo_root import REPO_ROOT

DEV_SETUP = REPO_ROOT / "scripts" / "dev-setup.sh"
REQUIREMENTS = REPO_ROOT / "requirements-dev.txt"

# requirements-dev.txt distribution name -> importable module name. `ruff`
# ships only a console script (no importable module), so the probe checks it
# with `shutil.which` instead of `find_spec`; it maps to None here.
DIST_TO_MODULE = {
    "PyYAML": "yaml",
    "semgrep": "semgrep",
    "httpx": "httpx",
    "jsonschema": "jsonschema",
    "pytest": "pytest",
    "pytest-asyncio": "pytest_asyncio",
    "pytest-xdist": "xdist",
    "pytest-cov": "pytest_cov",
    # ruff was mapped to None ("CLI-only, probed via shutil.which") until
    # #1676. It ships an importable package as well as a console script, and
    # chk_ruff now invokes `python3 -m ruff`, so the probe must confirm the
    # MODULE is present — a stray PATH binary at a different version than the
    # pinned one must not satisfy it.
    "ruff": "ruff",
    "mypy": "mypy",
    "hypothesis": "hypothesis",
}


def _dev_setup() -> str:
    return DEV_SETUP.read_text(encoding="utf-8")


def _declared_dists() -> set[str]:
    dists = set()
    for line in REQUIREMENTS.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        # Strip any version specifier (>=, ==, <, ~=, etc.).
        name = re.split(r"[<>=~!]", line, maxsplit=1)[0].strip()
        if name:
            dists.add(name)
    return dists


def test_guard_function_is_wired_into_a_skip_branch():
    body = _dev_setup()
    assert "dev_deps_satisfied()" in body, "probe function must be defined"
    # It must gate the install as a skip branch, not run unconditionally.
    assert re.search(r"elif\s+dev_deps_satisfied", body)
    assert "already satisfied" in body


def test_pip_install_only_runs_in_the_else_arm():
    """The pip install must live in the `else` arm below the satisfied check,
    not merely somewhere after it — a regression that made the install
    unconditional (moved above the `else`) must fail this test."""
    body = _dev_setup()
    assert "elif dev_deps_satisfied" in body, "satisfied guard removed"
    assert "pip install --quiet -r requirements-dev.txt" in body, (
        "requirements-dev install removed"
    )
    sat_idx = body.index("elif dev_deps_satisfied")
    # An `else` must separate the satisfied guard from the install, and the
    # install must fall after that `else` — i.e. inside the else arm.
    else_idx = body.index("else", sat_idx)
    install_idx = body.index("pip install --quiet -r requirements-dev.txt")
    assert sat_idx < else_idx < install_idx, (
        "install must live in the else arm below the satisfied guard"
    )


def test_pip_install_success_message_is_gated_on_exit_status():
    """#1486 — the `ok "installed from requirements-dev.txt"` line must sit
    inside the `if <pip chain>; then` branch, never printed unconditionally
    after the pip attempts run. A regression that hoists it out (or drops the
    `if`) would report success even when every pip attempt failed."""
    body = _dev_setup()
    install_if_idx = body.index(
        "if python3 -m pip install --quiet -r requirements-dev.txt"
    )
    then_idx = body.index("; then", install_if_idx)
    ok_idx = body.index('ok "installed from requirements-dev.txt"')
    else_idx = body.index("else", then_idx)
    # The success message must fall strictly between `then` and the matching
    # `else` — i.e. inside the success branch, not after the whole if/else.
    assert then_idx < ok_idx < else_idx


def test_pip_install_falls_back_through_pep668_escape_hatches():
    """#1486 — a bare `pip install` is rejected outright on a PEP 668
    externally-managed interpreter; the script must retry with `--user` and
    then `--break-system-packages`, in that order, before giving up — both
    anchored inside the same `if <pip chain>; then` this file's sibling tests
    anchor to, not merely present somewhere in the script."""
    body = _dev_setup()
    install_if_idx = body.index(
        "if python3 -m pip install --quiet -r requirements-dev.txt"
    )
    then_idx = body.index("; then", install_if_idx)
    user_idx = body.index("--user -r requirements-dev.txt")
    break_idx = body.index("--break-system-packages -r requirements-dev.txt")
    assert install_if_idx < user_idx < break_idx < then_idx


def test_pip_install_failure_reports_error_and_notes_failure():
    """#1486 — when every pip attempt fails, the else arm must print an
    actionable error and call note_failure(), not silently continue."""
    body = _dev_setup()
    install_if_idx = body.index(
        "if python3 -m pip install --quiet -r requirements-dev.txt"
    )
    else_idx = body.index("else", install_if_idx)
    fi_idx = body.index("\nfi\n", else_idx)
    else_arm = body[else_idx:fi_idx]
    assert "pip install -r requirements-dev.txt failed" in else_arm
    assert "note_failure" in else_arm


def test_probe_module_list_covers_every_requirement():
    """Every requirements-dev.txt dist is checked by the probe, all of them via
    the find_spec module list (#1676 — ruff was the last `shutil.which`
    holdout)."""
    body = _dev_setup()
    # Isolate the embedded Python probe so we don't match module names elsewhere.
    probe = body[body.index("python3 - <<'PY'") : body.index("\nPY\n")]

    declared = _declared_dists()
    # Every declared dist must be known to this test's mapping (forces the test
    # to be updated alongside requirements-dev.txt).
    unknown = declared - set(DIST_TO_MODULE)
    assert not unknown, f"unmapped requirements-dev.txt entries: {sorted(unknown)}"

    for dist in declared:
        module = DIST_TO_MODULE[dist]
        assert module is not None, f"no module mapped for dist {dist!r}"
        assert f'"{module}"' in probe, (
            f"probe omits module {module!r} for dist {dist!r}"
        )

    # No dist may regress to a PATH-binary probe: `which` cannot tell a pinned
    # install from whatever else happens to be on PATH, which is the exact
    # skew #1676 was filed for. Comment lines are stripped first — the probe
    # explains in prose why it no longer uses `shutil.which`, and that
    # explanation must not read as the thing it warns against.
    code = "\n".join(
        line for line in probe.splitlines() if not line.lstrip().startswith("#")
    )
    assert "shutil" not in code, "probe must not fall back to a PATH-binary check"


def test_ruff_is_pinned_exactly():
    """#1676 — ruff gates `main` via chk_ruff, and its rule set broadens every
    minor release, so an unbounded floor makes the gate's verdict depend on
    when a contributor last resolved their environment."""
    for line in REQUIREMENTS.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith("ruff"):
            assert re.match(r"^ruff==\d+\.\d+\.\d+$", stripped), (
                f"ruff must be pinned exactly, found: {stripped!r}"
            )
            return
    raise AssertionError("requirements-dev.txt declares no ruff entry")
