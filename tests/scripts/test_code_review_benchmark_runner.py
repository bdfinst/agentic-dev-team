"""Unit tests for the #821 benchmark harness's runner.

All dispatch/checkout behavior is injected (no real subprocess, no real
`claude` invocation, no network) — plain dependency injection rather than
patching `subprocess.run` directly.
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import pytest
import runner
from _code_review_benchmark_test_helpers import (
    RetryFakeIsolatedDispatch as _RetryFakeIsolatedDispatch,
)
from _code_review_benchmark_test_helpers import (
    dispatch_result as _dispatch_result,
)
from _code_review_benchmark_test_helpers import (
    make_case as _make_case,
)
from _code_review_benchmark_test_helpers import (
    make_review_json as _make_review_json,
)
from _code_review_benchmark_test_helpers import (
    seed_checkout as _seed_checkout,
)


def test_run_case_hit(tmp_path: Path) -> None:
    def checkout_fn(workdir: str) -> bool:
        _seed_checkout(workdir, ["src/Foo.java"])
        return True

    def dispatch_fn(prompt: str, cwd: str) -> dict[str, Any]:
        assert prompt.startswith("/dev-team:code-review ")
        assert "--json" in prompt
        assert os.path.isdir(cwd)
        # Fix-only scope: only the ground-truth file should be present.
        assert (Path(cwd) / "src" / "Foo.java").is_file()
        return _dispatch_result()

    record = runner.run_case(
        _make_case(),
        checkout_fn=checkout_fn,
        dispatch_fn=dispatch_fn,
        results_dir=tmp_path,
    )
    assert record["hit"] is True
    assert record["skipped"] is False
    assert len(record["findings"]) == 1
    assert record["unmatched_findings"] == []
    assert Path(record["raw_output_path"]).is_file()
    assert record["cost_usd"] == 4.48


def test_run_case_checkout_failure_is_skipped(tmp_path: Path) -> None:
    record = runner.run_case(
        _make_case(),
        checkout_fn=lambda workdir: False,
        dispatch_fn=lambda prompt, cwd: {},
        results_dir=tmp_path,
    )
    assert record["skipped"] is True
    assert record["reason"] == "checkout failed"
    # No dispatch ever happened for this case — nothing was spent (#1000).
    assert record["cost_usd"] is None


def test_run_case_no_ground_truth_is_skipped(tmp_path: Path) -> None:
    case = dict(_make_case(), ground_truth_hunks=[], ground_truth_files=[])
    record = runner.run_case(
        case,
        checkout_fn=lambda workdir: True,
        dispatch_fn=lambda prompt, cwd: {},
        results_dir=tmp_path,
    )
    assert record["skipped"] is True
    assert record["reason"] == "no ground-truth hunks"


def test_run_case_uses_ground_truth_fn_when_case_has_none(tmp_path: Path) -> None:
    case = dict(_make_case(), ground_truth_hunks=[], ground_truth_files=[])

    def checkout_fn(workdir: str) -> bool:
        _seed_checkout(workdir, ["src/Foo.java"])
        return True

    def ground_truth_fn(workdir: str):
        return [{"file": "src/Foo.java", "start_line": 10, "end_line": 12}]

    def dispatch_fn(prompt: str, cwd: str) -> dict[str, Any]:
        return _dispatch_result()

    record = runner.run_case(
        case,
        checkout_fn=checkout_fn,
        ground_truth_fn=ground_truth_fn,
        dispatch_fn=dispatch_fn,
        results_dir=tmp_path,
    )
    assert record["skipped"] is False
    assert record["hit"] is True


@pytest.mark.parametrize(
    "language,files",
    [
        pytest.param(
            "javascript",
            ["History.md", "package.json"],
            id="javascript-changelog-and-manifest",
        ),
        pytest.param(
            "java", ["pom.xml", "CHANGES.md"], id="java-build-file-and-changelog"
        ),
    ],
)
def test_run_case_non_source_ground_truth_is_skipped(
    tmp_path: Path, language: str, files: list[str]
) -> None:
    """#965: ground truth touching only non-source files (a changelog entry
    and a package.json/pom.xml, say) must not be scored as a recall miss —
    for every recognized language, not just one."""
    case = dict(
        _make_case(),
        language=language,
        ground_truth_hunks=[{"file": f, "start_line": 1, "end_line": 1} for f in files],
        ground_truth_files=files,
    )
    dispatched = []

    def dispatch_fn(prompt: str, cwd: str) -> dict[str, Any]:
        dispatched.append(prompt)
        return _dispatch_result()

    record = runner.run_case(
        case,
        checkout_fn=lambda workdir: True,
        dispatch_fn=dispatch_fn,
        results_dir=tmp_path,
    )
    assert record["skipped"] is True
    assert record["reason"] == "ground truth touches no recognized source files"
    assert dispatched == []


@pytest.mark.parametrize(
    "language,files",
    [
        pytest.param(
            "javascript",
            ["History.md", "lib/foo.js"],
            id="mixed-source-and-nonsource",
        ),
        pytest.param(
            "javascript",
            ["History.md", "lib/foo.jsx"],
            id="non-js-recognized-extension",
        ),
        pytest.param("ruby", ["main.rb"], id="unmapped-language-safe-default"),
    ],
)
def test_run_case_is_scored_when_source_is_touched_or_language_unmapped(
    tmp_path: Path, language: str, files: list[str]
) -> None:
    """Must NOT skip: a non-source file alongside a real source file (only
    ZERO recognized extensions triggers the skip), a non-`.js` recognized
    javascript extension (#965 AC: `.jsx`/`.mjs`/`.cjs` are wired in, not
    just declared), and an unmapped language (safe default so a future
    adapter's cases aren't silently lost to this check)."""
    case = dict(
        _make_case(),
        language=language,
        ground_truth_hunks=[{"file": f, "start_line": 1, "end_line": 1} for f in files],
        ground_truth_files=files,
    )
    dispatched = []

    def checkout_fn(workdir: str) -> bool:
        _seed_checkout(workdir, files)
        return True

    def dispatch_fn(prompt: str, cwd: str) -> dict[str, Any]:
        dispatched.append(prompt)
        return _dispatch_result()

    record = runner.run_case(
        case,
        checkout_fn=checkout_fn,
        dispatch_fn=dispatch_fn,
        results_dir=tmp_path,
    )
    assert record["skipped"] is False
    assert len(dispatched) == 1


def test_touches_recognized_source_boundary_cases() -> None:
    """Direct unit coverage of `_touches_recognized_source()`'s own boundary
    matrix — the `run_case`-level tests above prove the check is actually
    wired into the skip/dispatch decision, not that every extension/language
    combination is correct; that's this test's job."""
    assert runner._touches_recognized_source(["main.rb"], "ruby") is True
    assert runner._touches_recognized_source([], "") is True
    assert runner._touches_recognized_source(["History.md"], "javascript") is False
    assert (
        runner._touches_recognized_source(["History.md", "lib/foo.js"], "javascript")
        is True
    )
    assert runner._touches_recognized_source(["src/Foo.java"], "java") is True
    assert runner._touches_recognized_source(["pom.xml"], "java") is False


def test_run_case_unparseable_json_is_skipped(tmp_path: Path) -> None:
    def checkout_fn(workdir: str) -> bool:
        _seed_checkout(workdir, ["src/Foo.java"])
        return True

    def dispatch_fn(prompt: str, cwd: str) -> dict[str, Any]:
        return {
            "raw_stdout": json.dumps({"result": "not json at all"}),
            "result_text": "not json at all",
            "cost_usd": 1.29,
        }

    record = runner.run_case(
        _make_case(),
        checkout_fn=checkout_fn,
        dispatch_fn=dispatch_fn,
        results_dir=tmp_path,
    )
    assert record["skipped"] is True
    assert record["reason"] == "unparseable --json output"
    # Raw output is still saved verbatim even on a parse failure.
    assert Path(record["raw_output_path"]).is_file()
    # #1000: the dispatch happened and cost real money even though its
    # output couldn't be parsed/scored — that cost must not be lost.
    assert record["cost_usd"] == 1.29


def test_skip_record_defaults_cost_usd_to_none() -> None:
    """Direct unit coverage: every skip reason that fires before a dispatch
    (the overwhelming majority of call sites) gets `cost_usd=None` for free
    by simply not passing the keyword — this is the contract that makes
    that safe."""
    record = runner.skip_record(_make_case(), "checkout failed")
    assert record["cost_usd"] is None


def test_skip_record_carries_explicit_cost_usd() -> None:
    record = runner.skip_record(
        _make_case(), "unparseable --json output", "raw.txt", cost_usd=3.33
    )
    assert record["cost_usd"] == 3.33


def test_run_case_full_repo_scope_passes_full_checkout(tmp_path: Path) -> None:
    seen_cwd = {}

    def checkout_fn(workdir: str) -> bool:
        _seed_checkout(workdir, ["src/Foo.java", "src/Unrelated.java"])
        return True

    def dispatch_fn(prompt: str, cwd: str) -> dict[str, Any]:
        seen_cwd["cwd"] = cwd
        assert (Path(cwd) / "src" / "Unrelated.java").is_file()
        return _dispatch_result()

    runner.run_case(
        _make_case(),
        checkout_fn=checkout_fn,
        dispatch_fn=dispatch_fn,
        results_dir=tmp_path,
        scope="full-repo",
    )
    assert seen_cwd["cwd"]


def test_run_case_records_test_verification_against_full_checkout(
    tmp_path: Path,
) -> None:
    seen_checkout_dir = {}

    def checkout_fn(workdir: str) -> bool:
        _seed_checkout(workdir, ["src/Foo.java"])
        return True

    def dispatch_fn(prompt: str, cwd: str) -> dict[str, Any]:
        return _dispatch_result()

    def test_fn(checkout_dir: str) -> dict[str, Any]:
        # Called against the full checkout, not the fix-only scoped copy —
        # assert while the checkout dir still exists (run_case tears it
        # down in its `finally` before returning).
        seen_checkout_dir["found_unrelated_file"] = (
            Path(checkout_dir) / "src" / "Foo.java"
        ).is_file()
        return {"configured": True, "ran": True, "reproduced": True}

    record = runner.run_case(
        _make_case(),
        checkout_fn=checkout_fn,
        dispatch_fn=dispatch_fn,
        test_fn=test_fn,
        results_dir=tmp_path,
    )
    assert record["test_verification"] == {
        "configured": True,
        "ran": True,
        "reproduced": True,
    }
    assert seen_checkout_dir["found_unrelated_file"] is True


def test_run_case_test_fn_exception_does_not_crash_the_case(tmp_path: Path) -> None:
    def checkout_fn(workdir: str) -> bool:
        _seed_checkout(workdir, ["src/Foo.java"])
        return True

    def dispatch_fn(prompt: str, cwd: str) -> dict[str, Any]:
        return _dispatch_result()

    def test_fn(checkout_dir: str) -> dict[str, Any]:
        raise RuntimeError("boom")

    record = runner.run_case(
        _make_case(),
        checkout_fn=checkout_fn,
        dispatch_fn=dispatch_fn,
        test_fn=test_fn,
        results_dir=tmp_path,
    )
    assert record["skipped"] is False
    assert record["test_verification"]["configured"] is False
    assert record["test_verification"]["error"] == "boom"


def test_run_case_test_verification_none_without_test_fn(tmp_path: Path) -> None:
    def checkout_fn(workdir: str) -> bool:
        _seed_checkout(workdir, ["src/Foo.java"])
        return True

    def dispatch_fn(prompt: str, cwd: str) -> dict[str, Any]:
        return _dispatch_result()

    record = runner.run_case(
        _make_case(),
        checkout_fn=checkout_fn,
        dispatch_fn=dispatch_fn,
        results_dir=tmp_path,
    )
    assert record["test_verification"] is None


def test_extract_review_json_handles_markdown_fence() -> None:
    fenced = "```json\n" + json.dumps(_make_review_json()) + "\n```"
    assert runner._extract_review_json(fenced) == _make_review_json()


def test_extract_review_json_none_on_garbage() -> None:
    assert runner._extract_review_json("not json") is None
    assert runner._extract_review_json(None) is None


def test_extract_review_json_handles_preamble_before_fence() -> None:
    """#963: models sometimes narrate before the JSON fence, violating
    the --json contract but not actually losing the payload."""
    narrated = (
        "Emitting the required aggregated JSON per contract "
        "(no file writes, stdout only):\n\n"
        "```json\n" + json.dumps(_make_review_json()) + "\n```"
    )
    assert runner._extract_review_json(narrated) == _make_review_json()


def test_extract_review_json_prefers_last_fence_when_multiple() -> None:
    """If a model emits more than one fenced block, the LAST one is the
    more likely candidate for the real payload."""
    other_json = {"overall": "pass", "agents": []}
    text = (
        "Here's an example of the shape:\n\n"
        "```json\n" + json.dumps(other_json) + "\n```\n\n"
        "Emitting the real result:\n\n"
        "```json\n" + json.dumps(_make_review_json()) + "\n```"
    )
    assert runner._extract_review_json(text) == _make_review_json()


def test_extract_review_json_falls_back_to_earlier_fence_if_last_invalid() -> None:
    """A trailing fence that isn't valid JSON must not shadow an earlier
    valid one."""
    text = (
        "```json\n" + json.dumps(_make_review_json()) + "\n```\n\n"
        "(note: the above is the final answer)\n\n"
        "```\nnot actually json\n```"
    )
    assert runner._extract_review_json(text) == _make_review_json()


def test_extract_review_json_no_fence_parses_raw_json() -> None:
    assert (
        runner._extract_review_json(json.dumps(_make_review_json()))
        == _make_review_json()
    )


def _make_fake_isolated_dispatch(tmp_path: Path, calls: list):
    """Shared fake `isolated_dispatch` module stand-in for
    `make_isolated_dispatch_fn()` tests (#957 auth-carry-over, #1000
    cost extraction) — avoids redefining the same four-method stub per test."""

    class _FakeIsolatedDispatch:
        @staticmethod
        def make_cell_home():
            home = tmp_path / "cell-home"
            home.mkdir(exist_ok=True)
            return home

        @staticmethod
        def copy_auth_state(home):
            calls.append(("copy_auth_state", home))
            return True

        @staticmethod
        def new_session_id():
            return "11111111-1111-1111-1111-111111111111"

        @staticmethod
        def build_env(home):
            return {}

        @staticmethod
        def build_cmd(prompt, session_id, model, cwd=None):
            return ["claude", "-p", prompt]

    return _FakeIsolatedDispatch


def test_make_isolated_dispatch_fn_carries_over_auth_state(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """`make_isolated_dispatch_fn()`'s dispatch closure must call
    `copy_auth_state()` (#957) so the harness's own runs keep the
    operator's real Claude Code login — unlike the standalone
    `isolated_dispatch.py` script/skill, where this is opt-in."""
    calls: list = []
    monkeypatch.setattr(
        runner,
        "_load_isolated_dispatch",
        lambda: _make_fake_isolated_dispatch(tmp_path, calls),
    )

    import subprocess as subprocess_module

    def fake_run(cmd, **kwargs):
        return subprocess_module.CompletedProcess(
            args=cmd, returncode=0, stdout=json.dumps({"result": "{}"})
        )

    monkeypatch.setattr(runner.subprocess, "run", fake_run)

    dispatch_fn = runner.make_isolated_dispatch_fn()
    dispatch_fn("/code-review --json", str(tmp_path))

    assert calls == [("copy_auth_state", tmp_path / "cell-home")]


@pytest.mark.parametrize(
    "run_outcome",
    [
        pytest.param(FileNotFoundError("claude"), id="binary-missing"),
        pytest.param(subprocess.TimeoutExpired(cmd="claude", timeout=1), id="timeout"),
        pytest.param(None, id="normal-return"),
    ],
)
def test_make_isolated_dispatch_fn_removes_the_cell_home_however_the_run_ends(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, run_outcome: Any
) -> None:
    """The cell home holds a copy of the operator's Claude auth state."""
    monkeypatch.setattr(
        runner,
        "_load_isolated_dispatch",
        lambda: _make_fake_isolated_dispatch(tmp_path, []),
    )

    def fake_run(cmd, **kwargs):
        if run_outcome is not None:
            raise run_outcome
        return subprocess.CompletedProcess(
            args=cmd, returncode=0, stdout=json.dumps({"result": "{}"})
        )

    monkeypatch.setattr(runner.subprocess, "run", fake_run)
    dispatch_fn = runner.make_isolated_dispatch_fn(retry_on_unparseable=False)
    with contextlib.suppress(FileNotFoundError):
        dispatch_fn("/code-review --json", str(tmp_path))
    assert not (tmp_path / "cell-home").exists()


def test_make_isolated_dispatch_fn_removes_the_cell_home_when_auth_copy_fails(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake = _make_fake_isolated_dispatch(tmp_path, [])

    def failing_copy(home):
        raise OSError("disk full")

    fake.copy_auth_state = staticmethod(failing_copy)
    monkeypatch.setattr(runner, "_load_isolated_dispatch", lambda: fake)
    dispatch_fn = runner.make_isolated_dispatch_fn()
    with pytest.raises(OSError):
        dispatch_fn("/code-review --json", str(tmp_path))
    assert not (tmp_path / "cell-home").exists()


def test_make_isolated_dispatch_fn_extracts_cost_usd_from_wrapper(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """#1000: the wrapper JSON's `total_cost_usd` (already reported by the
    underlying `claude -p --output-format json` call) must be surfaced as
    `cost_usd` in the dispatch result, so the harness can track real spend."""
    monkeypatch.setattr(
        runner,
        "_load_isolated_dispatch",
        lambda: _make_fake_isolated_dispatch(tmp_path, []),
    )

    import subprocess as subprocess_module

    def fake_run(cmd, **kwargs):
        return subprocess_module.CompletedProcess(
            args=cmd,
            returncode=0,
            stdout=json.dumps({"result": "{}", "total_cost_usd": 2.5}),
        )

    monkeypatch.setattr(runner.subprocess, "run", fake_run)

    dispatch_fn = runner.make_isolated_dispatch_fn()
    result = dispatch_fn("/code-review --json", str(tmp_path))

    assert result["cost_usd"] == 2.5


def test_make_isolated_dispatch_fn_cost_usd_none_when_wrapper_unparseable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A malformed wrapper (or a case where the process was killed before
    printing) must not crash — `cost_usd` is simply `None`, mirroring
    `result_text`'s existing None-on-failure contract."""
    monkeypatch.setattr(
        runner,
        "_load_isolated_dispatch",
        lambda: _make_fake_isolated_dispatch(tmp_path, []),
    )

    import subprocess as subprocess_module

    def fake_run(cmd, **kwargs):
        return subprocess_module.CompletedProcess(
            args=cmd, returncode=0, stdout="not json at all"
        )

    monkeypatch.setattr(runner.subprocess, "run", fake_run)

    dispatch_fn = runner.make_isolated_dispatch_fn()
    result = dispatch_fn("/code-review --json", str(tmp_path))

    assert result["cost_usd"] is None


def _wrapper_stdout(result_text: str | None, is_error: bool = False) -> str:
    return json.dumps({"result": result_text, "is_error": is_error})


def test_make_isolated_dispatch_fn_retries_once_on_unparseable_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """#999/#1002: a completed, non-error dispatch whose result_text has no
    parseable --json payload gets exactly ONE follow-up dispatch, resuming
    the SAME session — not a fresh one — asking it to re-emit the JSON."""
    monkeypatch.setattr(
        runner, "_load_isolated_dispatch", lambda: _RetryFakeIsolatedDispatch
    )

    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        if len(calls) == 1:
            stdout = _wrapper_stdout("Aggregated JSON emitted per contract.")
        else:
            stdout = _wrapper_stdout(json.dumps(_make_review_json()))
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout=stdout)

    monkeypatch.setattr(runner.subprocess, "run", fake_run)

    dispatch_fn = runner.make_isolated_dispatch_fn()
    result = dispatch_fn("/code-review --json", "/tmp/some-dir")

    assert len(calls) == 2
    retry_cmd = calls[1]
    assert "--resume" in retry_cmd
    assert (
        retry_cmd[retry_cmd.index("--resume") + 1]
        == _RetryFakeIsolatedDispatch.SESSION_ID
    )
    assert "--session-id" not in retry_cmd
    # The retry sends the short re-emission instruction, NOT a repeat of the
    # original /code-review prompt (which would defeat the "cheap, no work
    # redone" premise the retry is built on).
    assert retry_cmd[2] == runner._JSON_RETRY_PROMPT
    assert retry_cmd[2] != "/code-review --json"

    assert result["retry_attempted"] is True
    assert json.loads(result["result_text"]) == _make_review_json()
    # doc-review finding: the retry's own raw stdout must be persisted
    # alongside the primary dispatch's, not silently discarded — raw/*.txt
    # exists specifically so a parser bug never loses data, and a retried
    # case is exactly the scenario this feature targets.
    assert "Aggregated JSON emitted per contract." in result["raw_stdout"]
    assert "missing assignment" in result["raw_stdout"]


def test_make_isolated_dispatch_fn_retry_also_fails_keeps_original_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If the retry ALSO comes back unparseable, the ORIGINAL (still
    unparseable) result_text is preserved for raw-output/debugging
    purposes, and retry_attempted is still True."""
    monkeypatch.setattr(
        runner, "_load_isolated_dispatch", lambda: _RetryFakeIsolatedDispatch
    )

    original_text = "Review complete: FAIL overall, no JSON here."
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        text = original_text if len(calls) == 1 else "still just prose"
        return subprocess.CompletedProcess(
            args=cmd, returncode=0, stdout=_wrapper_stdout(text)
        )

    monkeypatch.setattr(runner.subprocess, "run", fake_run)

    dispatch_fn = runner.make_isolated_dispatch_fn()
    result = dispatch_fn("/code-review --json", "/tmp/some-dir")

    assert len(calls) == 2
    assert result["retry_attempted"] is True
    assert result["result_text"] == original_text


def test_make_isolated_dispatch_fn_no_retry_when_first_call_errored(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A first dispatch that itself reports is_error: true is not retried —
    resuming a broken run's session isn't expected to help."""
    monkeypatch.setattr(
        runner, "_load_isolated_dispatch", lambda: _RetryFakeIsolatedDispatch
    )

    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return subprocess.CompletedProcess(
            args=cmd,
            returncode=0,
            stdout=_wrapper_stdout("something went wrong", is_error=True),
        )

    monkeypatch.setattr(runner.subprocess, "run", fake_run)

    dispatch_fn = runner.make_isolated_dispatch_fn()
    result = dispatch_fn("/code-review --json", "/tmp/some-dir")

    assert len(calls) == 1
    assert result["retry_attempted"] is False


def test_make_isolated_dispatch_fn_no_retry_when_first_result_already_parses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A first dispatch whose result_text already parses as the --json
    payload triggers no retry at all — the common, non-failure case."""
    monkeypatch.setattr(
        runner, "_load_isolated_dispatch", lambda: _RetryFakeIsolatedDispatch
    )

    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return subprocess.CompletedProcess(
            args=cmd,
            returncode=0,
            stdout=_wrapper_stdout(json.dumps(_make_review_json())),
        )

    monkeypatch.setattr(runner.subprocess, "run", fake_run)

    dispatch_fn = runner.make_isolated_dispatch_fn()
    result = dispatch_fn("/code-review --json", "/tmp/some-dir")

    assert len(calls) == 1
    assert result["retry_attempted"] is False
    assert json.loads(result["result_text"]) == _make_review_json()


def test_make_isolated_dispatch_fn_no_retry_when_first_dispatch_times_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The FIRST dispatch timing out (subprocess.TimeoutExpired) must not
    attempt a retry — there is no completed session to resume. Explicit
    regression coverage for this path (Acceptance Test Critic finding),
    not just the structural guarantee of an early return."""
    monkeypatch.setattr(
        runner, "_load_isolated_dispatch", lambda: _RetryFakeIsolatedDispatch
    )

    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        raise subprocess.TimeoutExpired(cmd=cmd, timeout=kwargs.get("timeout", 0))

    monkeypatch.setattr(runner.subprocess, "run", fake_run)

    dispatch_fn = runner.make_isolated_dispatch_fn()
    result = dispatch_fn("/code-review --json", "/tmp/some-dir")

    assert len(calls) == 1
    assert result["retry_attempted"] is False
    assert result["is_error"] is True


def test_make_isolated_dispatch_fn_retry_follow_up_times_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The RETRY dispatch itself timing out must not crash the case — the
    original (still-unparseable) result_text is preserved and
    retry_attempted stays True (Acceptance + Design critic finding: AC3's
    'times out' sub-mode had no test)."""
    monkeypatch.setattr(
        runner, "_load_isolated_dispatch", lambda: _RetryFakeIsolatedDispatch
    )

    original_text = (
        "Per the --json contract, that JSON object is the run's only output."
    )
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        if len(calls) == 1:
            return subprocess.CompletedProcess(
                args=cmd, returncode=0, stdout=_wrapper_stdout(original_text)
            )
        raise subprocess.TimeoutExpired(cmd=cmd, timeout=kwargs.get("timeout", 0))

    monkeypatch.setattr(runner.subprocess, "run", fake_run)

    dispatch_fn = runner.make_isolated_dispatch_fn()
    result = dispatch_fn("/code-review --json", "/tmp/some-dir")

    assert len(calls) == 2
    assert result["retry_attempted"] is True
    assert result["result_text"] == original_text
    # The retry subprocess itself never produced usable stdout (it raised),
    # but that must still be visible in the persisted raw output rather
    # than silently vanishing — a debugging-time distinction between "the
    # retry ran and also narrated" and "the retry never completed at all."
    assert original_text in result["raw_stdout"]
    assert "retry subprocess failed" in result["raw_stdout"]


def test_make_isolated_dispatch_fn_retry_follow_up_raises_unexpected_exception(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A retry dispatch that raises something other than TimeoutExpired
    (e.g. an OSError spawning the subprocess) must not propagate and crash
    the case — same "never let a broken retry sink the case" contract as
    the timeout path, and the same contract cli.py already applies at the
    batch level for `run_case` itself."""
    monkeypatch.setattr(
        runner, "_load_isolated_dispatch", lambda: _RetryFakeIsolatedDispatch
    )

    original_text = "Review complete: FAIL overall, no JSON emitted."
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        if len(calls) == 1:
            return subprocess.CompletedProcess(
                args=cmd, returncode=0, stdout=_wrapper_stdout(original_text)
            )
        raise OSError("could not spawn subprocess")

    monkeypatch.setattr(runner.subprocess, "run", fake_run)

    dispatch_fn = runner.make_isolated_dispatch_fn()
    result = dispatch_fn("/code-review --json", "/tmp/some-dir")

    assert len(calls) == 2
    assert result["retry_attempted"] is True
    assert result["result_text"] == original_text


def test_make_isolated_dispatch_fn_retry_follow_up_wrapper_is_error_true(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A retry whose own wrapper JSON reports is_error: true (the resumed
    session itself errored, distinct from merely being unparseable) must
    not be treated as a successful retry — the ORIGINAL text is kept."""
    monkeypatch.setattr(
        runner, "_load_isolated_dispatch", lambda: _RetryFakeIsolatedDispatch
    )

    original_text = (
        "Aggregated JSON emitted to stdout per --json contract; run stops here."
    )
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        if len(calls) == 1:
            stdout = _wrapper_stdout(original_text)
        else:
            stdout = _wrapper_stdout(json.dumps(_make_review_json()), is_error=True)
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout=stdout)

    monkeypatch.setattr(runner.subprocess, "run", fake_run)

    dispatch_fn = runner.make_isolated_dispatch_fn()
    result = dispatch_fn("/code-review --json", "/tmp/some-dir")

    assert len(calls) == 2
    assert result["retry_attempted"] is True
    assert result["result_text"] == original_text


def test_make_isolated_dispatch_fn_retry_on_unparseable_false_suppresses_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`retry_on_unparseable=False` (the `--no-json-retry` path) must
    suppress the retry at the dispatch-closure level, not just at CLI
    argument parsing — proves the flag is actually wired through and
    honored (Acceptance Test Critic finding: AC6 had no end-to-end test)."""
    monkeypatch.setattr(
        runner, "_load_isolated_dispatch", lambda: _RetryFakeIsolatedDispatch
    )

    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return subprocess.CompletedProcess(
            args=cmd,
            returncode=0,
            stdout=_wrapper_stdout("Aggregated JSON emitted per contract."),
        )

    monkeypatch.setattr(runner.subprocess, "run", fake_run)

    dispatch_fn = runner.make_isolated_dispatch_fn(retry_on_unparseable=False)
    result = dispatch_fn("/code-review --json", "/tmp/some-dir")

    assert len(calls) == 1
    assert result["retry_attempted"] is False


def test_make_isolated_dispatch_fn_retry_timeout_override_reaches_subprocess_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """`retry_timeout=` must reach the actual retry `subprocess.run` call's
    `timeout=` kwarg — not just be accepted by argparse (Design &
    Architecture Critic finding on the second review pass). The primary
    dispatch keeps the larger `timeout=` budget; only the retry call uses
    the smaller, independently-overridable `retry_timeout`."""
    monkeypatch.setattr(
        runner, "_load_isolated_dispatch", lambda: _RetryFakeIsolatedDispatch
    )

    seen_timeouts = []

    def fake_run(cmd, **kwargs):
        seen_timeouts.append(kwargs.get("timeout"))
        if len(seen_timeouts) == 1:
            stdout = _wrapper_stdout("Aggregated JSON emitted per contract.")
        else:
            stdout = _wrapper_stdout(json.dumps(_make_review_json()))
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout=stdout)

    monkeypatch.setattr(runner.subprocess, "run", fake_run)

    dispatch_fn = runner.make_isolated_dispatch_fn(timeout=1800, retry_timeout=5)
    dispatch_fn("/code-review --json", "/tmp/some-dir")

    assert seen_timeouts == [1800, 5]


def test_run_case_skip_reason_notes_retry_when_retry_attempted(tmp_path: Path) -> None:
    """`run_case`'s skip reason distinguishes a retried-but-still-failed
    dispatch from one where no retry was ever attempted (#999/#1002)."""

    def checkout_fn(workdir: str) -> bool:
        _seed_checkout(workdir, ["src/Foo.java"])
        return True

    def dispatch_fn(prompt: str, cwd: str) -> dict[str, Any]:
        return {
            "raw_stdout": json.dumps({"result": "still prose"}),
            "result_text": "still prose",
            "retry_attempted": True,
        }

    record = runner.run_case(
        _make_case(),
        checkout_fn=checkout_fn,
        dispatch_fn=dispatch_fn,
        results_dir=tmp_path,
    )
    assert record["skipped"] is True
    assert record["reason"] == "unparseable --json output (after retry)"


def test_override_dev_team_plugin_path_rewrites_install_path(tmp_path: Path) -> None:
    """`_override_dev_team_plugin_path()` (#1010) must rewrite only the
    `dev-team@bfinster` entry's `installPath`, leaving the rest of
    `installed_plugins.json` untouched."""
    plugins_dir = tmp_path / ".claude" / "plugins"
    plugins_dir.mkdir(parents=True)
    installed_path = plugins_dir / "installed_plugins.json"
    installed_path.write_text(
        json.dumps(
            {
                "plugins": {
                    "dev-team@bfinster": [
                        {
                            "scope": "user",
                            "installPath": "/old/cache/path/10.3.2",
                            "version": "10.3.2",
                        }
                    ],
                    "other-plugin@someone": [{"installPath": "/keep/me"}],
                }
            }
        ),
        encoding="utf-8",
    )

    runner._override_dev_team_plugin_path(tmp_path, "/worktree/plugins/dev-team")

    data = json.loads(installed_path.read_text(encoding="utf-8"))
    assert data["plugins"]["dev-team@bfinster"][0]["installPath"] == (
        "/worktree/plugins/dev-team"
    )
    assert data["plugins"]["other-plugin@someone"][0]["installPath"] == "/keep/me"


def test_override_dev_team_plugin_path_noops_when_file_missing(tmp_path: Path) -> None:
    """Best-effort: no `installed_plugins.json` (e.g. a bare test cell home)
    must not raise."""
    runner._override_dev_team_plugin_path(tmp_path, "/worktree/plugins/dev-team")


def test_make_isolated_dispatch_fn_applies_plugin_path_override(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """When `plugin_path` is passed, `make_isolated_dispatch_fn()`'s dispatch
    closure must apply the override (#1010) after `copy_auth_state()`."""
    home = tmp_path / "cell-home"
    home.mkdir()
    plugins_dir = home / ".claude" / "plugins"
    plugins_dir.mkdir(parents=True)
    (plugins_dir / "installed_plugins.json").write_text(
        json.dumps(
            {
                "plugins": {
                    "dev-team@bfinster": [{"installPath": "/old/cache/path/10.3.2"}]
                }
            }
        ),
        encoding="utf-8",
    )

    class _FakeIsolatedDispatch:
        @staticmethod
        def make_cell_home():
            return home

        @staticmethod
        def copy_auth_state(home):
            return True

        @staticmethod
        def new_session_id():
            return "11111111-1111-1111-1111-111111111111"

        @staticmethod
        def build_env(home):
            return {}

        @staticmethod
        def build_cmd(prompt, session_id, model, cwd=None):
            return ["claude", "-p", prompt]

    monkeypatch.setattr(
        runner, "_load_isolated_dispatch", lambda: _FakeIsolatedDispatch
    )

    import subprocess as subprocess_module

    installed_path = plugins_dir / "installed_plugins.json"
    seen: dict[str, Any] = {}

    def fake_run(cmd, **kwargs):
        # home gets rmtree'd in dispatch()'s `finally` right after this
        # call returns, so read the override's effect while it still exists.
        seen["data"] = json.loads(installed_path.read_text(encoding="utf-8"))
        return subprocess_module.CompletedProcess(
            args=cmd, returncode=0, stdout=json.dumps({"result": "{}"})
        )

    monkeypatch.setattr(runner.subprocess, "run", fake_run)

    dispatch_fn = runner.make_isolated_dispatch_fn(
        plugin_path="/worktree/plugins/dev-team"
    )
    dispatch_fn("/code-review --json", str(tmp_path))

    assert seen["data"]["plugins"]["dev-team@bfinster"][0]["installPath"] == (
        "/worktree/plugins/dev-team"
    )


def test_append_and_resume_roundtrip(tmp_path: Path) -> None:
    hit_record = {
        "dataset": "defects4j",
        "project": "Lang",
        "bug_id": "1",
        "skipped": False,
        "hit": True,
    }
    skip_record = {
        "dataset": "bugsjs",
        "project": "Bower",
        "bug_id": "2",
        "skipped": True,
        "reason": "checkout failed",
    }
    runner.append_result(hit_record, tmp_path)
    runner.append_result(skip_record, tmp_path)

    assert (tmp_path / "results.jsonl").is_file()
    assert (tmp_path / "skipped.jsonl").is_file()

    seen = runner.already_processed(tmp_path)
    assert seen == {"defects4j:Lang:1", "bugsjs:Bower:2"}


# --- #2051: review-value.jsonl row emission (by mechanism, not instruction) ---

_REVIEW_JSON_TWO_LENSES = {
    "overall": "warn",
    "agents": [
        {
            "agentName": "correctness-review",
            "status": "warn",
            "issues": [
                {
                    "severity": "error",
                    "confidence": "high",
                    "file": "src/Foo.java",
                    "line": 11,
                    "message": "missing assignment",
                },
                {
                    "severity": "warning",
                    "confidence": "medium",
                    "file": "src/Foo.java",
                    "line": 15,
                    "message": "unused variable",
                },
            ],
            "summary": "2 issues",
        },
        {
            # A lens that ran and found nothing — the exact "no-op" case
            # #2019/#1512 documented as under-recorded by the live,
            # instruction-triggered writers.
            "agentName": "performance-review",
            "status": "pass",
            "issues": [],
            "summary": "no issues",
        },
    ],
}


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def test_run_case_emits_one_review_value_row_per_lens(tmp_path: Path) -> None:
    def checkout_fn(workdir: str) -> bool:
        _seed_checkout(workdir, ["src/Foo.java"])
        return True

    def dispatch_fn(prompt: str, cwd: str) -> dict[str, Any]:
        return _dispatch_result(review_json=_REVIEW_JSON_TWO_LENSES)

    runner.run_case(
        _make_case(),
        checkout_fn=checkout_fn,
        dispatch_fn=dispatch_fn,
        results_dir=tmp_path,
    )

    rows = _read_jsonl(tmp_path / "review-value.jsonl")
    assert len(rows) == 2
    by_agent = {row["agents_run"][0]: row for row in rows}

    correctness = by_agent["correctness-review"]
    assert correctness["source"] == "harness"
    assert correctness["issues_found"] == 2
    assert correctness["severity_breakdown"] == {
        "errors": 1,
        "warnings": 1,
        "suggestions": 0,
    }
    assert correctness["outcome"] == "no-op"
    assert correctness["diff_shape"] == "mixed"
    assert correctness["dataset"] == "defects4j"
    assert correctness["project"] == "Lang"
    assert correctness["bug_id"] == "1"

    # The no-op lens gets its own row too — this is the whole point: a lens
    # that found nothing is recorded BY MECHANISM, not by agent instruction.
    performance = by_agent["performance-review"]
    assert performance["issues_found"] == 0
    assert performance["severity_breakdown"] == {
        "errors": 0,
        "warnings": 0,
        "suggestions": 0,
    }


def test_run_case_review_value_rows_carry_the_diff_shape_param(tmp_path: Path) -> None:
    def checkout_fn(workdir: str) -> bool:
        _seed_checkout(workdir, ["src/Foo.java"])
        return True

    def dispatch_fn(prompt: str, cwd: str) -> dict[str, Any]:
        return _dispatch_result(review_json=_REVIEW_JSON_TWO_LENSES)

    runner.run_case(
        _make_case(),
        checkout_fn=checkout_fn,
        dispatch_fn=dispatch_fn,
        results_dir=tmp_path,
        diff_shape="test-only",
    )

    rows = _read_jsonl(tmp_path / "review-value.jsonl")
    assert rows and all(row["diff_shape"] == "test-only" for row in rows)


def test_run_case_unparseable_json_emits_no_review_value_rows(tmp_path: Path) -> None:
    """An unparseable dispatch can't be attributed to any lens — no rows,
    relying instead on skipped.jsonl's existing "unparseable --json output"
    reason (see `emit_review_value_rows()`'s docstring)."""

    def checkout_fn(workdir: str) -> bool:
        _seed_checkout(workdir, ["src/Foo.java"])
        return True

    def dispatch_fn(prompt: str, cwd: str) -> dict[str, Any]:
        return {
            "raw_stdout": json.dumps({"result": "not json at all"}),
            "result_text": "not json at all",
            "cost_usd": 1.29,
        }

    runner.run_case(
        _make_case(),
        checkout_fn=checkout_fn,
        dispatch_fn=dispatch_fn,
        results_dir=tmp_path,
    )

    assert not (tmp_path / "review-value.jsonl").is_file()


def test_run_case_checkout_failure_emits_no_review_value_rows(tmp_path: Path) -> None:
    runner.run_case(
        _make_case(),
        checkout_fn=lambda workdir: False,
        dispatch_fn=lambda prompt, cwd: {},
        results_dir=tmp_path,
    )
    assert not (tmp_path / "review-value.jsonl").is_file()


def test_emit_review_value_rows_source_is_never_pooled_with_live_values(
    tmp_path: Path,
) -> None:
    """Direct check on the row shape: `source` must be the harness-distinct
    value, never one of the live writers' enum values (#2051 acceptance:
    "Harness rows carry a distinct source ... never pooled with live rows
    unlabelled")."""
    runner.emit_review_value_rows(_make_case(), _REVIEW_JSON_TWO_LENSES, tmp_path)
    rows = _read_jsonl(tmp_path / "review-value.jsonl")
    assert {row["source"] for row in rows} == {"harness"}


# --- #2051: recorded-diff case dispatch (no recall scoring) ---


def test_run_recorded_diff_case_emits_review_value_rows_and_no_recall_fields(
    tmp_path: Path,
) -> None:
    recorded_case = {
        "dataset": "recorded-diff",
        "project": "test-improve-phase-5",
        "bug_id": "phase5-example",
    }

    def checkout_fn(workdir: str) -> bool:
        _seed_checkout(workdir, ["tests/test_widget.py"])
        return True

    def dispatch_fn(prompt: str, cwd: str) -> dict[str, Any]:
        assert "--json" in prompt
        return _dispatch_result(review_json=_REVIEW_JSON_TWO_LENSES)

    record = runner.run_recorded_diff_case(
        recorded_case,
        checkout_fn=checkout_fn,
        dispatch_fn=dispatch_fn,
        results_dir=tmp_path,
        diff_shape="test-only",
    )

    assert record["dispatched"] is True
    assert record["reason"] is None
    assert record["review_value_rows"] == 2
    assert "hit" not in record
    assert "skipped" not in record

    rows = _read_jsonl(tmp_path / "review-value.jsonl")
    assert len(rows) == 2
    assert all(row["diff_shape"] == "test-only" for row in rows)
    assert all(row["source"] == "harness" for row in rows)

    # Never pollutes the recall-scoring files.
    assert not (tmp_path / "results.jsonl").is_file()
    assert not (tmp_path / "skipped.jsonl").is_file()


def test_run_recorded_diff_case_checkout_failure(tmp_path: Path) -> None:
    record = runner.run_recorded_diff_case(
        {"dataset": "recorded-diff", "project": "p", "bug_id": "b"},
        checkout_fn=lambda workdir: False,
        dispatch_fn=lambda prompt, cwd: {},
        results_dir=tmp_path,
    )
    assert record["dispatched"] is False
    assert record["reason"] == "checkout failed"
    assert not (tmp_path / "review-value.jsonl").is_file()


def test_run_recorded_diff_case_unparseable_json(tmp_path: Path) -> None:
    def dispatch_fn(prompt: str, cwd: str) -> dict[str, Any]:
        return {
            "raw_stdout": json.dumps({"result": "not json"}),
            "result_text": "not json",
            "cost_usd": 0.5,
        }

    record = runner.run_recorded_diff_case(
        {"dataset": "recorded-diff", "project": "p", "bug_id": "b"},
        checkout_fn=lambda workdir: True,
        dispatch_fn=dispatch_fn,
        results_dir=tmp_path,
    )
    assert record["dispatched"] is True
    assert record["reason"] == "unparseable --json output"
    assert record["cost_usd"] == 0.5
    assert not (tmp_path / "review-value.jsonl").is_file()


def test_append_recorded_diff_result_writes_dedicated_log(tmp_path: Path) -> None:
    record = {
        "dataset": "recorded-diff",
        "project": "p",
        "bug_id": "b",
        "dispatched": True,
    }
    runner.append_recorded_diff_result(record, tmp_path)
    assert not (tmp_path / "results.jsonl").is_file()
    assert not (tmp_path / "skipped.jsonl").is_file()
    rows = _read_jsonl(tmp_path / "recorded-diff-log.jsonl")
    assert rows == [record]


# --- fixed-revision review ---

_FIXED_CASE: dict[str, Any] = dict(
    _make_case(),
    ground_truth_hunks=[
        {
            "file": "src/Foo.java",
            "start_line": 10,
            "end_line": 12,
            "new_start": 10,
            "new_end": 13,
            "new_count": 4,
        }
    ],
)

_BUGGY_COST_USD = 3.0
_FIXED_COST_USD = 1.5
_LINE_ON_FIX_HUNK = 11
_LINE_FAR_FROM_FIX_HUNK = 90
_LINE_ONE_PAST_FIX_HUNK = 14  # `_FIXED_CASE`'s fix hunk ends at line 13
_DEFAULT_DISPATCH_COST_USD = 4.48  # what `_dispatch_result()` reports by default
_FAILED_FIXED_DISPATCH_COST_USD = 0.5


def _review_with_finding_at(line: int, file: str = "src/Foo.java") -> dict[str, Any]:
    return {
        "agents": [
            {
                "agentName": "correctness-review",
                "issues": [
                    {
                        "severity": "error",
                        "confidence": "high",
                        "file": file,
                        "line": line,
                        "message": "suspect",
                    }
                ],
            }
        ]
    }


def _unparseable_dispatch(cost_usd: float) -> dict[str, Any]:
    return {"raw_stdout": "x", "result_text": "narration", "cost_usd": cost_usd}


def _skipped_fixed(reason: str, cost_usd: float | None = None) -> dict[str, Any]:
    return {
        "findings": [],
        "false_positive": False,
        "cost_usd": cost_usd,
        "skipped": True,
        "reason": reason,
    }


def _seeding_checkout(files: list[str], content: str):
    def checkout_fn(workdir: str) -> bool:
        for rel in files:
            path = Path(workdir) / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        return True

    return checkout_fn


class _RecordingDispatch:
    """A dispatch_fn that records what each call saw: the files under `cwd`
    and the text of each, so a test can tell which revision was reviewed."""

    def __init__(self, results: list[Any]) -> None:
        self._results = list(results)
        self.calls: list[dict[str, str]] = []

    def __call__(self, prompt: str, cwd: str) -> dict[str, Any]:
        root = Path(cwd)
        self.calls.append(
            {
                str(path.relative_to(root)): path.read_text(encoding="utf-8")
                for path in sorted(root.rglob("*"))
                if path.is_file()
            }
        )
        result = self._results.pop(0)
        if isinstance(result, BaseException):
            raise result
        return result


def _run_both_sides(
    tmp_path: Path,
    dispatch_fn: Any,
    case: dict[str, Any] = _FIXED_CASE,
    files: tuple[str, ...] = ("src/Foo.java",),
    fixed_files: tuple[str, ...] | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    return runner.run_case(
        case,
        checkout_fn=_seeding_checkout(list(files), "buggy\n"),
        fixed_checkout_fn=_seeding_checkout(
            list(files if fixed_files is None else fixed_files), "fixed\n"
        ),
        dispatch_fn=dispatch_fn,
        results_dir=tmp_path,
        **kwargs,
    )


def test_run_case_reviews_the_buggy_then_the_fixed_revision(tmp_path: Path) -> None:
    dispatch = _RecordingDispatch(
        [_dispatch_result(_make_review_json()), _dispatch_result(_make_review_json())]
    )
    _run_both_sides(tmp_path, dispatch)
    assert dispatch.calls == [
        {"src/Foo.java": "buggy\n"},
        {"src/Foo.java": "fixed\n"},
    ]


def test_run_case_fixed_review_record_shape(tmp_path: Path) -> None:
    dispatch = _RecordingDispatch(
        [
            _dispatch_result(_make_review_json(), cost_usd=_BUGGY_COST_USD),
            _dispatch_result(
                _review_with_finding_at(_LINE_ON_FIX_HUNK), cost_usd=_FIXED_COST_USD
            ),
        ]
    )
    record = _run_both_sides(tmp_path, dispatch)
    fixed = record["fixed_review"]
    assert set(fixed) == {"findings", "false_positive", "cost_usd"}
    assert [f["line"] for f in fixed["findings"]] == [_LINE_ON_FIX_HUNK]
    assert fixed["false_positive"] is True
    assert fixed["cost_usd"] == _FIXED_COST_USD


def test_run_case_top_level_cost_is_the_total_of_both_dispatches(
    tmp_path: Path,
) -> None:
    dispatch = _RecordingDispatch(
        [
            _dispatch_result(_make_review_json(), cost_usd=_BUGGY_COST_USD),
            _dispatch_result(_make_review_json(), cost_usd=_FIXED_COST_USD),
        ]
    )
    record = _run_both_sides(tmp_path, dispatch)
    assert record["cost_usd"] == _BUGGY_COST_USD + _FIXED_COST_USD


def test_run_case_fixed_finding_away_from_the_fix_hunk_is_not_a_false_positive(
    tmp_path: Path,
) -> None:
    dispatch = _RecordingDispatch(
        [
            _dispatch_result(_make_review_json()),
            _dispatch_result(_review_with_finding_at(_LINE_FAR_FROM_FIX_HUNK)),
        ]
    )
    record = _run_both_sides(tmp_path, dispatch)
    assert record["fixed_review"]["false_positive"] is False
    assert len(record["fixed_review"]["findings"]) == 1


def test_run_case_fixed_scope_is_the_ground_truth_files_the_fix_kept(
    tmp_path: Path,
) -> None:
    case = dict(
        _FIXED_CASE,
        ground_truth_hunks=[
            *_FIXED_CASE["ground_truth_hunks"],
            dict(_FIXED_CASE["ground_truth_hunks"][0], file="src/Gone.java"),
        ],
    )
    dispatch = _RecordingDispatch(
        [_dispatch_result(_make_review_json()), _dispatch_result(_make_review_json())]
    )
    _run_both_sides(
        tmp_path,
        dispatch,
        case=case,
        files=("src/Foo.java", "src/Gone.java"),
        fixed_files=("src/Foo.java", "src/Unrelated.java"),
    )
    assert sorted(dispatch.calls[0]) == ["src/Foo.java", "src/Gone.java"]
    assert sorted(dispatch.calls[1]) == ["src/Foo.java"]


def test_run_case_fixed_side_is_skipped_when_the_fix_deleted_every_scoped_file(
    tmp_path: Path,
) -> None:
    dispatch = _RecordingDispatch([_dispatch_result(_make_review_json())])
    record = _run_both_sides(tmp_path, dispatch, fixed_files=())
    assert len(dispatch.calls) == 1
    assert record["hit"] is True
    assert record["fixed_review"] == _skipped_fixed(
        "fix leaves no ground-truth file on the fixed revision"
    )


def test_run_case_deletion_only_fix_skips_the_fixed_side_with_the_no_new_side_lines_reason(
    tmp_path: Path,
) -> None:
    deletion_only = dict(
        _FIXED_CASE,
        ground_truth_hunks=[
            dict(_FIXED_CASE["ground_truth_hunks"][0], new_end=9, new_count=0)
        ],
    )
    dispatch = _RecordingDispatch([_dispatch_result(_make_review_json())])
    record = _run_both_sides(tmp_path, dispatch, case=deletion_only)
    assert record["hit"] is True
    assert record["fixed_review"]["skipped"] is True
    assert record["fixed_review"]["false_positive"] is False
    assert record["fixed_review"]["reason"] == runner.NO_NEW_SIDE_LINES_REASON


def test_run_case_full_repo_scope_reviews_the_whole_fixed_checkout(
    tmp_path: Path,
) -> None:
    dispatch = _RecordingDispatch(
        [_dispatch_result(_make_review_json()), _dispatch_result(_make_review_json())]
    )
    _run_both_sides(
        tmp_path,
        dispatch,
        files=("src/Foo.java", "src/Other.java"),
        scope="full-repo",
    )
    assert sorted(dispatch.calls[1]) == ["src/Foo.java", "src/Other.java"]


def test_run_case_saves_each_revisions_raw_output_under_its_own_name(
    tmp_path: Path,
) -> None:
    buggy = _dispatch_result(_make_review_json())
    buggy["raw_stdout"] = "buggy raw"
    fixed = _dispatch_result(_make_review_json())
    fixed["raw_stdout"] = "fixed raw"
    record = _run_both_sides(tmp_path, _RecordingDispatch([buggy, fixed]))
    raw_dir = tmp_path / "raw"
    assert sorted(p.name for p in raw_dir.iterdir()) == [
        "defects4j-Lang-1-fixed.txt",
        "defects4j-Lang-1.txt",
    ]
    assert (raw_dir / "defects4j-Lang-1.txt").read_text(encoding="utf-8") == "buggy raw"
    assert (raw_dir / "defects4j-Lang-1-fixed.txt").read_text(
        encoding="utf-8"
    ) == "fixed raw"
    assert record["raw_output_path"] == str(raw_dir / "defects4j-Lang-1.txt")


def test_run_case_writes_review_value_rows_for_the_buggy_review_only(
    tmp_path: Path,
) -> None:
    dispatch = _RecordingDispatch(
        [
            _dispatch_result(_make_review_json()),
            _dispatch_result(_REVIEW_JSON_TWO_LENSES),
        ]
    )
    _run_both_sides(tmp_path, dispatch)
    rows = _read_jsonl(tmp_path / "review-value.jsonl")
    assert [row["agents_run"] for row in rows] == [["correctness-review"]]


def test_run_case_without_a_fixed_checkout_fn_reviews_only_the_buggy_revision(
    tmp_path: Path,
) -> None:
    dispatch = _RecordingDispatch([_dispatch_result(_make_review_json())])
    record = runner.run_case(
        _FIXED_CASE,
        checkout_fn=_seeding_checkout(["src/Foo.java"], "buggy\n"),
        dispatch_fn=dispatch,
        results_dir=tmp_path,
    )
    assert len(dispatch.calls) == 1
    assert "fixed_review" not in record


def test_run_case_with_fixed_review_off_never_checks_out_the_fixed_revision(
    tmp_path: Path,
) -> None:
    dispatch = _RecordingDispatch([_dispatch_result(_make_review_json())])
    fixed_checkouts: list[str] = []

    def fixed_checkout_fn(workdir: str) -> bool:
        fixed_checkouts.append(workdir)
        return True

    record = runner.run_case(
        _FIXED_CASE,
        checkout_fn=_seeding_checkout(["src/Foo.java"], "buggy\n"),
        fixed_checkout_fn=fixed_checkout_fn,
        review_fixed=False,
        dispatch_fn=dispatch,
        results_dir=tmp_path,
    )
    assert len(dispatch.calls) == 1
    assert fixed_checkouts == []
    assert "fixed_review" not in record
    assert record["cost_usd"] == _DEFAULT_DISPATCH_COST_USD


def test_run_recorded_diff_case_has_no_fixed_review(tmp_path: Path) -> None:
    case = dict(_make_case(), dataset="recorded-diff", project="x", bug_id="d1")
    dispatch = _RecordingDispatch([_dispatch_result(_make_review_json())])
    record = runner.run_recorded_diff_case(
        case,
        checkout_fn=_seeding_checkout(["src/Foo.java"], "diff\n"),
        dispatch_fn=dispatch,
        results_dir=tmp_path,
    )
    assert len(dispatch.calls) == 1
    assert "fixed_review" not in record


@pytest.mark.parametrize(
    ("failure", "expected_reason"),
    [
        (
            subprocess.TimeoutExpired(cmd="claude", timeout=1),
            "fixed dispatch timed out",
        ),
        (RuntimeError("boom"), "fixed dispatch error"),
        (
            {"raw_stdout": "", "result_text": None, "is_error": True},
            "fixed dispatch failed (timeout or error)",
        ),
        (
            _unparseable_dispatch(_FAILED_FIXED_DISPATCH_COST_USD),
            "unparseable --json output",
        ),
        (
            {
                **_unparseable_dispatch(_FAILED_FIXED_DISPATCH_COST_USD),
                "retry_attempted": True,
            },
            "unparseable --json output (after retry)",
        ),
    ],
    ids=[
        "timeout-raised",
        "error-raised",
        "error-returned",
        "unparseable",
        "unparseable-after-retry",
    ],
)
def test_run_case_fixed_dispatch_failure_keeps_the_buggy_result(
    tmp_path: Path, failure: Any, expected_reason: str
) -> None:
    dispatch = _RecordingDispatch([_dispatch_result(_make_review_json()), failure])
    record = _run_both_sides(tmp_path, dispatch)
    assert record["skipped"] is False
    assert record["hit"] is True
    assert record["fixed_review"]["skipped"] is True
    assert record["fixed_review"]["reason"] == expected_reason
    assert record["fixed_review"]["false_positive"] is False


def test_run_case_fixed_dispatch_exception_text_goes_in_error_not_in_the_reason(
    tmp_path: Path,
) -> None:
    dispatch = _RecordingDispatch(
        [_dispatch_result(_make_review_json()), RuntimeError("boom at 0x7f3a")]
    )
    fixed = _run_both_sides(tmp_path, dispatch)["fixed_review"]
    assert fixed["reason"] == "fixed dispatch error"
    assert fixed["error"] == "RuntimeError: boom at 0x7f3a"


@pytest.mark.parametrize(
    "malformed_review",
    [
        pytest.param([{"agentName": "x"}], id="top-level-array"),
        pytest.param("just a string", id="top-level-string"),
        pytest.param(_review_with_finding_at("120-125"), id="non-int-line"),
    ],
)
def test_run_case_fixed_side_scoring_error_keeps_the_buggy_result(
    tmp_path: Path, malformed_review: Any
) -> None:
    dispatch = _RecordingDispatch(
        [
            _dispatch_result(_make_review_json(), cost_usd=_BUGGY_COST_USD),
            _dispatch_result(malformed_review, cost_usd=_FIXED_COST_USD),
        ]
    )
    record = _run_both_sides(tmp_path, dispatch)
    assert record["skipped"] is False
    assert record["hit"] is True
    fixed = record["fixed_review"]
    assert fixed["skipped"] is True
    assert fixed["reason"] == "fixed scoring error"
    assert fixed["error"]
    assert fixed["cost_usd"] == _FIXED_COST_USD
    assert record["cost_usd"] == _BUGGY_COST_USD + _FIXED_COST_USD
    rows = _read_jsonl(tmp_path / "review-value.jsonl")
    assert [row["agents_run"] for row in rows] == [["correctness-review"]]


def test_run_case_fixed_side_with_malformed_hunks_is_a_scoring_error_before_dispatch(
    tmp_path: Path,
) -> None:
    """A hunk with no new-side fields cannot be gated or scored; the buggy side
    needs only the old-side lines."""
    case = dict(_make_case())  # its hunk carries old-side lines only
    dispatch = _RecordingDispatch([_dispatch_result(_make_review_json())])
    record = _run_both_sides(tmp_path, dispatch, case=case)
    assert len(dispatch.calls) == 1
    assert record["skipped"] is False
    assert record["fixed_review"]["skipped"] is True
    assert record["fixed_review"]["reason"] == "fixed scoring error"
    assert record["fixed_review"]["cost_usd"] is None


def test_run_case_fixed_checkout_failure_keeps_the_buggy_result(
    tmp_path: Path,
) -> None:
    dispatch = _RecordingDispatch([_dispatch_result(_make_review_json())])
    record = runner.run_case(
        _FIXED_CASE,
        checkout_fn=_seeding_checkout(["src/Foo.java"], "buggy\n"),
        fixed_checkout_fn=lambda workdir: False,
        dispatch_fn=dispatch,
        results_dir=tmp_path,
    )
    assert len(dispatch.calls) == 1
    assert record["hit"] is True
    assert record["cost_usd"] == _DEFAULT_DISPATCH_COST_USD
    assert record["fixed_review"]["skipped"] is True
    assert record["fixed_review"]["reason"] == "fixed checkout failed"
    assert record["fixed_review"]["cost_usd"] is None


def test_run_case_failed_fixed_dispatch_still_counts_its_cost_in_the_total(
    tmp_path: Path,
) -> None:
    dispatch = _RecordingDispatch(
        [
            _dispatch_result(_make_review_json(), cost_usd=_BUGGY_COST_USD),
            _unparseable_dispatch(_FAILED_FIXED_DISPATCH_COST_USD),
        ]
    )
    record = _run_both_sides(tmp_path, dispatch)
    assert record["fixed_review"]["cost_usd"] == _FAILED_FIXED_DISPATCH_COST_USD
    assert record["cost_usd"] == _BUGGY_COST_USD + _FAILED_FIXED_DISPATCH_COST_USD


def test_run_case_unparseable_buggy_review_never_starts_the_fixed_side(
    tmp_path: Path,
) -> None:
    dispatch = _RecordingDispatch([{"raw_stdout": "x", "result_text": "narration"}])
    record = _run_both_sides(tmp_path, dispatch)
    assert record["skipped"] is True
    assert len(dispatch.calls) == 1
    assert "fixed_review" not in record


def test_run_case_fixed_setup_error_keeps_the_buggy_result(tmp_path: Path) -> None:
    def exploding_fixed_checkout(workdir: str) -> bool:
        raise OSError("disk full")

    dispatch = _RecordingDispatch([_dispatch_result(_make_review_json())])
    record = runner.run_case(
        _FIXED_CASE,
        checkout_fn=_seeding_checkout(["src/Foo.java"], "buggy\n"),
        fixed_checkout_fn=exploding_fixed_checkout,
        dispatch_fn=dispatch,
        results_dir=tmp_path,
    )
    assert record["skipped"] is False
    assert record["hit"] is True
    assert record["cost_usd"] == _DEFAULT_DISPATCH_COST_USD
    assert record["fixed_review"] == {
        **_skipped_fixed("fixed setup error"),
        "error": "OSError: disk full",
    }


def test_run_case_writes_no_review_value_rows_when_the_fixed_review_is_interrupted(
    tmp_path: Path,
) -> None:
    """A run killed mid fixed review leaves no record, so `--resume` redoes the
    case; rows already written for its buggy review would then be duplicated."""
    dispatch = _RecordingDispatch(
        [_dispatch_result(_make_review_json()), KeyboardInterrupt()]
    )
    with pytest.raises(KeyboardInterrupt):
        _run_both_sides(tmp_path, dispatch)
    assert not (tmp_path / "review-value.jsonl").exists()


def test_build_scoped_dir_removes_its_dir_when_copying_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    created: list[str] = []
    real_mkdtemp = tempfile.mkdtemp

    def recording_mkdtemp(*args: Any, **kwargs: Any) -> str:
        created.append(real_mkdtemp(*args, **kwargs))
        return created[-1]

    def failing_copy(src: Any, dst: Any) -> None:
        raise OSError("no space")

    monkeypatch.setattr(runner.tempfile, "mkdtemp", recording_mkdtemp)
    monkeypatch.setattr(runner.shutil, "copy2", failing_copy)
    _seeding_checkout(["src/Foo.java"], "x\n")(str(tmp_path))
    with pytest.raises(OSError):
        runner._build_scoped_dir(str(tmp_path), ["src/Foo.java"])
    assert len(created) == 1
    assert not Path(created[0]).exists()


def _checkout_with_outside_file(tmp_path: Path) -> tuple[Path, Path]:
    """A checkout dir plus a secret file that lives beside it, outside it."""
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    outside = tmp_path / "outside-secret.txt"
    outside.write_text("secret\n", encoding="utf-8")
    return checkout, outside


def _files_under(root: str) -> list[str]:
    return sorted(
        str(p.relative_to(root)) for p in Path(root).rglob("*") if p.is_file()
    )


def test_build_scoped_dir_does_not_copy_a_symlink_to_a_file_outside_the_checkout(
    tmp_path: Path,
) -> None:
    checkout, outside = _checkout_with_outside_file(tmp_path)
    (checkout / "Link.java").symlink_to(outside)
    (checkout / "Real.java").write_text("real\n", encoding="utf-8")
    scoped = runner._build_scoped_dir(str(checkout), ["Link.java", "Real.java"])
    try:
        assert _files_under(scoped) == ["Real.java"]
    finally:
        shutil.rmtree(scoped)


def test_build_scoped_dir_does_not_copy_a_symlink_to_a_file_inside_the_checkout(
    tmp_path: Path,
) -> None:
    checkout, _ = _checkout_with_outside_file(tmp_path)
    (checkout / "Real.java").write_text("real\n", encoding="utf-8")
    (checkout / "Alias.java").symlink_to(checkout / "Real.java")
    scoped = runner._build_scoped_dir(str(checkout), ["Alias.java"])
    try:
        assert _files_under(scoped) == []
    finally:
        shutil.rmtree(scoped)


def test_build_scoped_dir_does_not_follow_a_symlinked_directory_out_of_the_checkout(
    tmp_path: Path,
) -> None:
    checkout, outside = _checkout_with_outside_file(tmp_path)
    (checkout / "linked-dir").symlink_to(outside.parent, target_is_directory=True)
    scoped = runner._build_scoped_dir(str(checkout), ["linked-dir/outside-secret.txt"])
    try:
        assert _files_under(scoped) == []
    finally:
        shutil.rmtree(scoped)


def test_build_scoped_dir_skips_a_path_that_climbs_out_of_the_checkout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    checkout, _ = _checkout_with_outside_file(tmp_path)
    scoped_dir = tmp_path / "scopes" / "s"
    scoped_dir.mkdir(parents=True)
    monkeypatch.setattr(runner.tempfile, "mkdtemp", lambda **_: str(scoped_dir))
    runner._build_scoped_dir(str(checkout), ["../outside-secret.txt"])
    assert _files_under(str(scoped_dir.parent)) == []


def test_build_scoped_dir_keeps_every_copy_inside_the_scoped_dir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    checkout, _ = _checkout_with_outside_file(tmp_path)
    (checkout / "Foo.java").write_text("x\n", encoding="utf-8")
    scoped_dir = tmp_path / "deep" / "er" / "scoped"
    scoped_dir.mkdir(parents=True)
    monkeypatch.setattr(runner.tempfile, "mkdtemp", lambda **_: str(scoped_dir))
    # Resolves inside the checkout, but the same relative path from the scoped
    # dir would land in `deep/er/checkout`, outside it.
    runner._build_scoped_dir(str(checkout), ["../checkout/Foo.java"])
    assert not (tmp_path / "deep" / "er" / "checkout").exists()
    assert _files_under(str(scoped_dir)) == []


def test_run_case_fixed_side_ignores_a_ground_truth_file_that_is_a_symlink(
    tmp_path: Path,
) -> None:
    outside = tmp_path / "outside-secret.txt"
    outside.write_text("secret\n", encoding="utf-8")

    def symlinking_checkout(workdir: str) -> bool:
        (Path(workdir) / "src").mkdir()
        (Path(workdir) / "src" / "Foo.java").symlink_to(outside)
        return True

    dispatch = _RecordingDispatch([_dispatch_result(_make_review_json())])
    record = runner.run_case(
        _FIXED_CASE,
        checkout_fn=_seeding_checkout(["src/Foo.java"], "buggy\n"),
        fixed_checkout_fn=symlinking_checkout,
        dispatch_fn=dispatch,
        results_dir=tmp_path,
    )
    assert len(dispatch.calls) == 1
    assert record["fixed_review"] == _skipped_fixed(
        "fix leaves no ground-truth file on the fixed revision"
    )


def test_run_case_buggy_side_with_a_symlinked_ground_truth_file_is_skipped_before_dispatch(
    tmp_path: Path,
) -> None:
    outside = tmp_path / "outside-secret.txt"
    outside.write_text("secret\n", encoding="utf-8")

    def symlinking_checkout(workdir: str) -> bool:
        (Path(workdir) / "src").mkdir()
        (Path(workdir) / "src" / "Foo.java").symlink_to(outside)
        return True

    dispatch = _RecordingDispatch([])
    record = runner.run_case(
        _FIXED_CASE,
        checkout_fn=symlinking_checkout,
        dispatch_fn=dispatch,
        results_dir=tmp_path / "results",
    )
    assert dispatch.calls == []
    assert record["skipped"] is True
    assert record["reason"] == "no ground-truth file on the buggy revision"
    assert record["cost_usd"] is None


def test_run_case_buggy_side_with_an_absent_ground_truth_file_is_skipped_before_dispatch(
    tmp_path: Path,
) -> None:
    dispatch = _RecordingDispatch([])
    record = runner.run_case(
        _FIXED_CASE,
        checkout_fn=_seeding_checkout(["src/Other.java"], "buggy\n"),
        dispatch_fn=dispatch,
        results_dir=tmp_path / "results",
    )
    assert dispatch.calls == []
    assert record["skipped"] is True
    assert record["reason"] == "no ground-truth file on the buggy revision"


def test_run_case_buggy_scope_keeps_only_the_ground_truth_files_that_exist(
    tmp_path: Path,
) -> None:
    case = dict(
        _FIXED_CASE,
        ground_truth_hunks=[
            *_FIXED_CASE["ground_truth_hunks"],
            dict(_FIXED_CASE["ground_truth_hunks"][0], file="src/Gone.java"),
        ],
    )
    dispatch = _RecordingDispatch([_dispatch_result(_make_review_json())])
    runner.run_case(
        case,
        checkout_fn=_seeding_checkout(["src/Foo.java"], "buggy\n"),
        dispatch_fn=dispatch,
        results_dir=tmp_path,
    )
    assert sorted(dispatch.calls[0]) == ["src/Foo.java"]


@pytest.mark.parametrize(("tolerance", "expected"), [(0, False), (1, True)])
def test_run_case_threads_tolerance_into_the_fixed_side(
    tmp_path: Path, tolerance: int, expected: bool
) -> None:
    dispatch = _RecordingDispatch(
        [
            _dispatch_result(_make_review_json()),
            _dispatch_result(_review_with_finding_at(_LINE_ONE_PAST_FIX_HUNK)),
        ]
    )
    record = _run_both_sides(tmp_path, dispatch, tolerance=tolerance)
    assert record["fixed_review"]["false_positive"] is expected


def test_run_case_scores_the_fixed_side_against_hunks_from_ground_truth_fn(
    tmp_path: Path,
) -> None:
    """BugsJS-style case: no inline hunks; they come from `ground_truth_fn`."""
    case = dict(_FIXED_CASE, ground_truth_hunks=[])
    dispatch = _RecordingDispatch(
        [
            _dispatch_result(_make_review_json()),
            _dispatch_result(_review_with_finding_at(_LINE_ON_FIX_HUNK)),
        ]
    )
    record = _run_both_sides(
        tmp_path,
        dispatch,
        case=case,
        ground_truth_fn=lambda checkout_dir: _FIXED_CASE["ground_truth_hunks"],
    )
    assert record["fixed_review"]["false_positive"] is True


def test_run_case_mixed_fix_with_one_empty_new_side_hunk_still_reviews_the_fixed_side(
    tmp_path: Path,
) -> None:
    first_hunk = dict(_FIXED_CASE["ground_truth_hunks"][0], new_end=9, new_count=0)
    second_hunk = dict(
        _FIXED_CASE["ground_truth_hunks"][0],
        start_line=_LINE_FAR_FROM_FIX_HUNK,
        end_line=_LINE_FAR_FROM_FIX_HUNK,
        new_start=_LINE_FAR_FROM_FIX_HUNK,
        new_end=_LINE_FAR_FROM_FIX_HUNK,
        new_count=1,
    )
    mixed = dict(_FIXED_CASE, ground_truth_hunks=[first_hunk, second_hunk])
    dispatch = _RecordingDispatch(
        [
            _dispatch_result(_make_review_json()),
            _dispatch_result(_review_with_finding_at(_LINE_FAR_FROM_FIX_HUNK)),
        ]
    )
    record = _run_both_sides(tmp_path, dispatch, case=mixed)
    assert len(dispatch.calls) == 2
    assert "skipped" not in record["fixed_review"]
    assert record["fixed_review"]["false_positive"] is True


def _raising_checkout(workdir: str) -> bool:
    raise OSError("disk full")


@pytest.mark.parametrize(
    ("fixed_checkout_fn", "fixed_dispatch_results"),
    [
        pytest.param(
            _seeding_checkout(["src/Foo.java"], "fixed\n"),
            [_dispatch_result(_make_review_json())],
            id="reviewed",
        ),
        pytest.param(_seeding_checkout([], "fixed\n"), [], id="skipped"),
        pytest.param(lambda workdir: False, [], id="fixed-checkout-fails"),
        pytest.param(_raising_checkout, [], id="fixed-checkout-raises"),
        pytest.param(
            _seeding_checkout(["src/Foo.java"], "fixed\n"),
            [RuntimeError("boom")],
            id="fixed-dispatch-raises",
        ),
    ],
)
def test_run_case_leaves_no_workdir_behind(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fixed_checkout_fn: Any,
    fixed_dispatch_results: list[Any],
) -> None:
    """Checkouts live under `workdir_root`; scoped review dirs under the temp
    dir, which is pointed at its own directory so both can be checked."""
    workdir_root = tmp_path / "workdirs"
    scope_root = tmp_path / "scopes"
    workdir_root.mkdir()
    scope_root.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scope_root))
    dispatch = _RecordingDispatch(
        [_dispatch_result(_make_review_json()), *fixed_dispatch_results]
    )
    runner.run_case(
        _FIXED_CASE,
        checkout_fn=_seeding_checkout(["src/Foo.java"], "buggy\n"),
        fixed_checkout_fn=fixed_checkout_fn,
        dispatch_fn=dispatch,
        results_dir=tmp_path / "results",
        workdir_root=str(workdir_root),
    )
    assert list(workdir_root.iterdir()) == []
    assert list(scope_root.iterdir()) == []


def test_run_case_buggy_side_skipped_for_no_ground_truth_file_leaves_no_workdir_behind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    workdir_root = tmp_path / "workdirs"
    scope_root = tmp_path / "scopes"
    workdir_root.mkdir()
    scope_root.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scope_root))
    runner.run_case(
        _FIXED_CASE,
        checkout_fn=_seeding_checkout([], "buggy\n"),
        dispatch_fn=_RecordingDispatch([]),
        results_dir=tmp_path / "results",
        workdir_root=str(workdir_root),
    )
    assert list(workdir_root.iterdir()) == []
    assert list(scope_root.iterdir()) == []


@pytest.mark.parametrize(
    ("costs", "expected"),
    [
        ((None, 0.5), 0.5),
        ((None, None), None),
        ((3.0, 1.5), 4.5),
    ],
)
def test_total_cost_sums_the_known_costs(
    costs: tuple[float | None, ...], expected: float | None
) -> None:
    assert runner._total_cost(*costs) == expected


@pytest.mark.parametrize(("review_fixed", "expected"), [(True, 2), (False, 1)])
def test_dispatches_per_case_doubles_when_the_fixed_review_is_on(
    review_fixed: bool, expected: int
) -> None:
    assert runner.dispatches_per_case(review_fixed) == expected


def test_scoped_review_dir_is_none_for_an_empty_fix_only_scope(tmp_path: Path) -> None:
    assert runner._scoped_review_dir("fix-only", str(tmp_path), []) is None


def test_scoped_review_dir_is_none_when_no_file_is_a_plain_file_in_the_checkout(
    tmp_path: Path,
) -> None:
    checkout, outside = _checkout_with_outside_file(tmp_path)
    (checkout / "Link.java").symlink_to(outside)
    assert (
        runner._scoped_review_dir(
            "fix-only", str(checkout), ["Link.java", "Missing.java"]
        )
        is None
    )


def test_scoped_review_dir_copies_only_the_plain_files(tmp_path: Path) -> None:
    checkout, outside = _checkout_with_outside_file(tmp_path)
    (checkout / "Link.java").symlink_to(outside)
    (checkout / "Real.java").write_text("real\n", encoding="utf-8")
    scoped = runner._scoped_review_dir(
        "fix-only", str(checkout), ["Link.java", "Missing.java", "Real.java"]
    )
    assert scoped is not None
    try:
        assert _files_under(scoped) == ["Real.java"]
    finally:
        shutil.rmtree(scoped)


def test_scoped_review_dir_full_repo_is_the_checkout_even_without_files(
    tmp_path: Path,
) -> None:
    assert runner._scoped_review_dir("full-repo", str(tmp_path), []) == str(tmp_path)


def _tallied_review(**overrides: Any) -> dict[str, Any]:
    review = {
        "agents": [{"agentName": "a", "issues": {"error": 0, "warning": 2}}],
        "topFindings": [
            {
                "file": "y.js",
                "line": 9,
                "message": "n",
                "severity": "warning",
                "confidence": "high",
                "agents": ["a", "b"],
            }
        ],
    }
    return {**review, **overrides}


def test_flatten_findings_recovers_a_top_finding_when_issues_is_a_tally() -> None:
    assert runner._flatten_findings(_tallied_review()) == [
        {
            "file": "y.js",
            "line": 9,
            "severity": "warning",
            "confidence": "high",
            "message": "n",
            "agentName": "a",
        }
    ]


@pytest.mark.parametrize("tally", [0, {"error": 0}], ids=["count", "severity-tally"])
def test_flatten_findings_treats_any_non_list_issues_as_a_tally(tally: Any) -> None:
    review = _tallied_review(agents=[{"agentName": "a", "issues": tally}])
    assert [f["file"] for f in runner._flatten_findings(review)] == ["y.js"]


def test_flatten_findings_does_not_repeat_a_top_finding_an_agent_already_listed() -> (
    None
):
    review = _tallied_review(
        agents=[
            {"agentName": "a", "issues": {"warning": 1}},
            {
                "agentName": "c",
                "issues": [{"file": "y.js", "line": 9, "message": "n"}],
            },
        ]
    )
    assert [f["agentName"] for f in runner._flatten_findings(review)] == ["c"]


def test_flatten_findings_skips_an_agent_entry_that_is_not_an_object() -> None:
    review = {"agents": ["not-an-agent"], "topFindings": [{"file": "y.js"}]}
    assert runner._flatten_findings(review) == []


def test_flatten_findings_ignores_top_findings_when_every_agent_lists_issues() -> None:
    review = {
        "agents": [{"agentName": "a", "issues": []}],
        "topFindings": [{"file": "y.js", "line": 9, "message": "n"}],
    }
    assert runner._flatten_findings(review) == []


def test_flatten_findings_treats_an_agent_with_no_issues_key_as_having_none() -> None:
    review = _tallied_review(agents=[{"agentName": "a"}])
    assert runner._flatten_findings(review) == []


def test_flatten_findings_credits_a_top_finding_with_no_agents_to_nobody() -> None:
    review = _tallied_review(topFindings=[{"file": "y.js", "line": 9}])
    assert runner._flatten_findings(review)[0]["agentName"] is None


def test_review_value_rows_count_a_tallied_agent_by_its_tally(tmp_path: Path) -> None:
    review = {
        "agents": [
            {"agentName": "tallied", "issues": {"error": 1, "warning": 2}},
            {"agentName": "counted", "issues": 3},
            {"agentName": "listed", "issues": [{"severity": "error"}]},
            "not-an-agent",
        ]
    }
    runner.emit_review_value_rows(
        {"dataset": "d", "project": "p", "bug_id": "1"}, review, tmp_path
    )
    rows = _read_jsonl(tmp_path / "review-value.jsonl")
    assert [
        (r["agents_run"][0], r["issues_found"], r["severity_breakdown"]["errors"])
        for r in rows
    ] == [("tallied", 3, 1), ("counted", 3, 0), ("listed", 1, 1)]


def test_source_filter_keeps_only_the_languages_source_files() -> None:
    files = ["History.md", "lib/a.js", "lib/b.mjs", "package.json"]
    assert runner.recognized_source_files(files, "javascript") == [
        "lib/a.js",
        "lib/b.mjs",
    ]


def test_source_filter_keeps_every_file_for_an_unmapped_language() -> None:
    files = ["a.rs", "README.md"]
    assert runner.recognized_source_files(files, "rust") == files


@pytest.mark.parametrize(
    ("files", "language", "touches_source"),
    [
        (["History.md"], "javascript", False),
        (["lib/a.js"], "javascript", True),
        (["README.md"], "rust", True),
    ],
    ids=["mapped-no-source", "mapped-with-source", "unmapped"],
)
def test_skip_check_skips_only_a_mapped_language_with_no_source(
    files: list[str], language: str, touches_source: bool
) -> None:
    assert runner._touches_recognized_source(files, language) is touches_source
