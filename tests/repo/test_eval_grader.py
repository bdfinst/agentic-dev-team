"""Tests for scripts/eval_grade.py — the deterministic eval grader that backs
the CI agent-eval gate (issue #99). The grader is model-free: it grades
recorded agent/skill outputs ("actuals") against evals/expected/*.json
exactly. These tests pin that grading + regression-vs-baseline behavior on
a tiny self-contained corpus.

Ported from tests/repo/eval_grader_tests.bats (issue #572: bash -> Python).
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT

GRADER = REPO_ROOT / "scripts" / "eval_grade.py"

EXPECTED_AR_DEMO = """{
  "fixture": "ar-demo.ts",
  "applicableAgents": ["arch-review"],
  "agents": {
    "arch-review": {
      "expectedStatus": "fail",
      "issueCount": { "min": 1, "max": 3 },
      "severities": { "error": { "min": 1, "max": 2 } },
      "mustMention": ["layer"],
      "mustNotMention": ["clean"]
    }
  }
}
"""


@pytest.fixture
def case(tmp_path: Path) -> Path:
    (tmp_path / "expected").mkdir()
    (tmp_path / "fixtures").mkdir()
    (tmp_path / "expected" / "ar-demo.json").write_text(EXPECTED_AR_DEMO)
    (tmp_path / "fixtures" / "ar-demo.ts").write_text("")
    return tmp_path


def _grade(case: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(GRADER), *args],
        capture_output=True,
        text=True,
        cwd=str(case),
        check=False,
    )


def _write(case: Path, name: str, content: str) -> Path:
    p = case / name
    p.write_text(content)
    return p


def test_correct_actual_output_grades_pass(case: Path) -> None:
    _write(
        case,
        "actuals.json",
        """{
  "ar-demo": {
    "agents": {
      "arch-review": {
        "status": "fail",
        "issues": [{ "severity": "error", "message": "domain imports infra layer" }],
        "summary": "layer violation"
      }
    }
  }
}
""",
    )
    res = _grade(
        case,
        "--expected-dir",
        str(case / "expected"),
        "--actuals",
        str(case / "actuals.json"),
    )
    assert res.returncode == 0, res.stdout + res.stderr


def test_wrong_status_grades_fail_with_readable_diff(case: Path) -> None:
    _write(
        case,
        "actuals.json",
        """{ "ar-demo": { "agents": { "arch-review": {
  "status": "pass", "issues": [], "summary": "looks clean" } } } }
""",
    )
    res = _grade(
        case,
        "--expected-dir",
        str(case / "expected"),
        "--actuals",
        str(case / "actuals.json"),
    )
    out = res.stdout + res.stderr
    assert res.returncode == 1, out
    assert "ar-demo::arch-review" in out
    assert "status: expected 'fail', got 'pass'" in out


def test_missing_mustmention_keyword_fails(case: Path) -> None:
    _write(
        case,
        "actuals.json",
        """{ "ar-demo": { "agents": { "arch-review": {
  "status": "fail",
  "issues": [{ "severity": "error", "message": "bad import" }],
  "summary": "" } } } }
""",
    )
    res = _grade(
        case,
        "--expected-dir",
        str(case / "expected"),
        "--actuals",
        str(case / "actuals.json"),
    )
    out = res.stdout + res.stderr
    assert res.returncode == 1, out
    assert "mustMention: missing 'layer'" in out


def _grade_ar_demo_with_must_mention(case: Path, must_mention: list, message: str):
    spec = json.loads(EXPECTED_AR_DEMO)
    spec["agents"]["arch-review"]["mustMention"] = must_mention
    (case / "expected" / "ar-demo.json").write_text(json.dumps(spec))
    actual = {
        "ar-demo": {
            "agents": {
                "arch-review": {
                    "status": "fail",
                    "issues": [{"severity": "error", "message": message}],
                    "summary": "",
                }
            }
        }
    }
    _write(case, "actuals.json", json.dumps(actual))
    return _grade(
        case,
        "--expected-dir",
        str(case / "expected"),
        "--actuals",
        str(case / "actuals.json"),
    )


def test_mustmention_alternatives_pass_when_any_one_appears(case: Path) -> None:
    res = _grade_ar_demo_with_must_mention(
        case, [["layer", "boundary"]], "crosses the domain Boundary"
    )
    assert res.returncode == 0, res.stdout + res.stderr


def test_mustmention_alternatives_fail_when_none_appears(case: Path) -> None:
    res = _grade_ar_demo_with_must_mention(case, [["layer", "boundary"]], "bad import")
    out = res.stdout + res.stderr
    assert res.returncode == 1, out
    assert "mustMention: missing ['layer', 'boundary']" in out


def test_mustnotmention_violation_fails(case: Path) -> None:
    _write(
        case,
        "actuals.json",
        """{ "ar-demo": { "agents": { "arch-review": {
  "status": "fail",
  "issues": [{ "severity": "error", "message": "layer is clean actually" }],
  "summary": "" } } } }
""",
    )
    res = _grade(
        case,
        "--expected-dir",
        str(case / "expected"),
        "--actuals",
        str(case / "actuals.json"),
    )
    out = res.stdout + res.stderr
    assert res.returncode == 1, out
    assert "mustNotMention: found forbidden 'clean'" in out


def test_severity_count_out_of_range_fails(case: Path) -> None:
    _write(
        case,
        "actuals.json",
        """{ "ar-demo": { "agents": { "arch-review": {
  "status": "fail",
  "issues": [
    { "severity": "error", "message": "layer a" },
    { "severity": "error", "message": "layer b" },
    { "severity": "error", "message": "layer c" }
  ],
  "summary": "" } } } }
""",
    )
    res = _grade(
        case,
        "--expected-dir",
        str(case / "expected"),
        "--actuals",
        str(case / "actuals.json"),
    )
    out = res.stdout + res.stderr
    assert res.returncode == 1, out
    assert "severities.error" in out


def test_min_confidence_any_of_passes_when_one_issue_matches(case: Path) -> None:
    # issue #885: correctness-review fixtures assert at least one issue at
    # high-or-medium confidence, without pinning an exact per-confidence count.
    _write(
        case,
        "expected/ar-demo.json",
        """{
  "fixture": "ar-demo.ts",
  "applicableAgents": ["arch-review"],
  "agents": {
    "arch-review": {
      "expectedStatus": "fail",
      "minConfidenceAnyOf": ["high", "medium"]
    }
  }
}
""",
    )
    _write(
        case,
        "actuals.json",
        """{ "ar-demo": { "agents": { "arch-review": {
  "status": "fail",
  "issues": [{ "severity": "error", "confidence": "high", "message": "layer violation" }],
  "summary": "" } } } }
""",
    )
    res = _grade(
        case,
        "--expected-dir",
        str(case / "expected"),
        "--actuals",
        str(case / "actuals.json"),
    )
    assert res.returncode == 0, res.stdout + res.stderr


def test_min_confidence_any_of_fails_when_no_issue_matches(case: Path) -> None:
    _write(
        case,
        "expected/ar-demo.json",
        """{
  "fixture": "ar-demo.ts",
  "applicableAgents": ["arch-review"],
  "agents": {
    "arch-review": {
      "expectedStatus": "fail",
      "minConfidenceAnyOf": ["high", "medium"]
    }
  }
}
""",
    )
    _write(
        case,
        "actuals.json",
        """{ "ar-demo": { "agents": { "arch-review": {
  "status": "fail",
  "issues": [{ "severity": "error", "confidence": "none", "message": "layer violation" }],
  "summary": "" } } } }
""",
    )
    res = _grade(
        case,
        "--expected-dir",
        str(case / "expected"),
        "--actuals",
        str(case / "actuals.json"),
    )
    out = res.stdout + res.stderr
    assert res.returncode == 1, out
    assert "minConfidenceAnyOf" in out


_EXPECTED_FINDINGS = """{
  "fixture": "ar-demo.ts",
  "applicableAgents": ["arch-review"],
  "agents": {
    "arch-review": {
      "expectedStatus": "warn",
      "expectedFindings": [
        { "category": "rule.one", "severity": "warning" }
      ]
    }
  }
}
"""


def _grade_findings(case: Path, issues: str) -> subprocess.CompletedProcess:
    _write(case, "expected/ar-demo.json", _EXPECTED_FINDINGS)
    actual = {
        "ar-demo": {
            "agents": {
                "arch-review": {
                    "status": "warn",
                    "issues": json.loads(issues),
                    "summary": "",
                }
            }
        }
    }
    _write(case, "actuals.json", json.dumps(actual))
    return _grade(
        case,
        "--expected-dir",
        str(case / "expected"),
        "--actuals",
        str(case / "actuals.json"),
    )


def test_expected_findings_passes_on_an_exact_category_severity_match(
    case: Path,
) -> None:
    res = _grade_findings(
        case, '[{ "category": "rule.one", "severity": "warning", "message": "m" }]'
    )
    assert res.returncode == 0, res.stdout + res.stderr


@pytest.mark.parametrize(
    "issues",
    [
        '[{ "category": "rule.two", "severity": "warning", "message": "m" }]',
        '[{ "category": "rule.one", "severity": "error", "message": "m" }]',
        (
            '[{ "category": "rule.one", "severity": "warning", "message": "m" },'
            ' { "category": "rule.two", "severity": "warning", "message": "m" }]'
        ),
        "[]",
        '[{ "severity": "warning", "message": "no category" }]',
    ],
    ids=["wrong-rule", "wrong-severity", "extra-finding", "missing", "no-category"],
)
def test_expected_findings_fails_on_any_difference(case: Path, issues: str) -> None:
    res = _grade_findings(case, issues)
    assert res.returncode == 1, res.stdout + res.stderr
    assert "expectedFindings" in res.stdout + res.stderr


def test_baseline_isolates_regressions(case: Path) -> None:
    """Baseline says arch-review WAS passing; a new failure is a [REGRESSION]."""
    (case / "baseline.json").write_text('{ "passing": ["ar-demo::arch-review"] }')
    _write(
        case,
        "actuals.json",
        """{ "ar-demo": { "agents": { "arch-review": {
  "status": "pass", "issues": [], "summary": "" } } } }
""",
    )
    res = _grade(
        case,
        "--expected-dir",
        str(case / "expected"),
        "--actuals",
        str(case / "actuals.json"),
        "--baseline",
        str(case / "baseline.json"),
    )
    out = res.stdout + res.stderr
    assert res.returncode == 1, out
    assert "[REGRESSION]" in out


def test_failure_not_in_baseline_does_not_block(case: Path) -> None:
    (case / "baseline.json").write_text('{ "passing": [] }')
    _write(
        case,
        "actuals.json",
        """{ "ar-demo": { "agents": { "arch-review": {
  "status": "pass", "issues": [], "summary": "" } } } }
""",
    )
    res = _grade(
        case,
        "--expected-dir",
        str(case / "expected"),
        "--actuals",
        str(case / "actuals.json"),
        "--baseline",
        str(case / "baseline.json"),
    )
    out = res.stdout + res.stderr
    assert res.returncode == 0, out
    assert "No regressions against baseline." in out


def test_only_scopes_grading_to_named_agent(case: Path) -> None:
    (case / "expected" / "nm-demo.json").write_text(
        """{ "fixture": "nm-demo.ts", "applicableAgents": ["naming-review"],
  "agents": { "naming-review": { "expectedStatus": "fail" } } }
"""
    )
    (case / "fixtures" / "nm-demo.ts").write_text("")
    _write(
        case,
        "actuals.json",
        """{
  "ar-demo": { "agents": { "arch-review": {
    "status": "fail",
    "issues": [{ "severity": "error", "message": "layer violation" }],
    "summary": "" } } },
  "nm-demo": { "agents": { "naming-review": { "status": "pass", "issues": [], "summary": "" } } }
}
""",
    )
    res = _grade(
        case,
        "--expected-dir",
        str(case / "expected"),
        "--actuals",
        str(case / "actuals.json"),
        "--only",
        "arch-review",
    )
    out = res.stdout + res.stderr
    assert res.returncode == 0, out
    assert "diff-scoped to: arch-review" in out
    assert "nm-demo::naming-review" not in out


def test_empty_only_grades_everything(case: Path) -> None:
    _write(
        case,
        "actuals.json",
        """{ "ar-demo": { "agents": { "arch-review": {
  "status": "fail",
  "issues": [{ "severity": "error", "message": "layer violation" }],
  "summary": "" } } } }
""",
    )
    res = _grade(
        case,
        "--expected-dir",
        str(case / "expected"),
        "--actuals",
        str(case / "actuals.json"),
        "--only",
        "",
    )
    assert res.returncode == 0, res.stdout + res.stderr


def test_write_baseline_records_passing_pairs(case: Path) -> None:
    _write(
        case,
        "actuals.json",
        """{ "ar-demo": { "agents": { "arch-review": {
  "status": "fail",
  "issues": [{ "severity": "error", "message": "layer violation" }],
  "summary": "" } } } }
""",
    )
    res = _grade(
        case,
        "--expected-dir",
        str(case / "expected"),
        "--actuals",
        str(case / "actuals.json"),
        "--write-baseline",
        str(case / "baseline.json"),
    )
    assert res.returncode == 0, res.stdout + res.stderr
    assert (case / "baseline.json").is_file()
    data = json.loads((case / "baseline.json").read_text())
    assert data["passing"][0] == "ar-demo::arch-review"
    # a measured run stamps provenance=measured (#133)
    assert data["provenance"] == "measured"


def test_shipped_baseline_declares_provenance() -> None:
    """Provenance must be honestly DECLARED — 'hand-authored' or 'measured' (#133)."""
    baseline = json.loads((REPO_ROOT / "evals" / "baseline.json").read_text())
    assert baseline["provenance"] in ("hand-authored", "measured"), (
        f"unexpected provenance: {baseline.get('provenance')}"
    )


def test_write_baseline_merges_untested_pairs(case: Path) -> None:
    """Pre-existing baseline has a pair this run never touches; it must survive."""
    (case / "baseline.json").write_text('{ "passing": ["other-demo::naming-review"] }')
    _write(
        case,
        "actuals.json",
        """{ "ar-demo": { "agents": { "arch-review": {
  "status": "fail",
  "issues": [{ "severity": "error", "message": "layer violation" }],
  "summary": "" } } } }
""",
    )
    res = _grade(
        case,
        "--expected-dir",
        str(case / "expected"),
        "--actuals",
        str(case / "actuals.json"),
        "--only",
        "arch-review",
        "--write-baseline",
        str(case / "baseline.json"),
    )
    assert res.returncode == 0, res.stdout + res.stderr
    data = json.loads((case / "baseline.json").read_text())
    assert data["passing"] == ["ar-demo::arch-review", "other-demo::naming-review"]


def test_write_baseline_drops_now_failing_pair(case: Path) -> None:
    (case / "baseline.json").write_text(
        '{ "passing": ["ar-demo::arch-review","keep::naming-review"] }'
    )
    _write(
        case,
        "actuals.json",
        """{ "ar-demo": { "agents": { "arch-review": {
  "status": "pass", "issues": [], "summary": "" } } } }
""",
    )
    res = _grade(
        case,
        "--expected-dir",
        str(case / "expected"),
        "--actuals",
        str(case / "actuals.json"),
        "--only",
        "arch-review",
        "--write-baseline",
        str(case / "baseline.json"),
    )
    assert res.returncode == 0, res.stdout + res.stderr
    data = json.loads((case / "baseline.json").read_text())
    # arch-review failed this run -> removed; keep::naming-review untouched.
    assert data["passing"] == ["keep::naming-review"]


def test_check_corpus_passes_on_wellformed(case: Path) -> None:
    res = _grade(
        case,
        "--check-corpus",
        "--expected-dir",
        str(case / "expected"),
        "--fixtures-dir",
        str(case / "fixtures"),
    )
    out = res.stdout + res.stderr
    assert res.returncode == 0, out
    assert "Eval corpus OK" in out


def test_check_corpus_fails_on_invalid_json(case: Path) -> None:
    (case / "expected" / "broken.json").write_text("{ not json\n")
    res = _grade(
        case,
        "--check-corpus",
        "--expected-dir",
        str(case / "expected"),
        "--fixtures-dir",
        str(case / "fixtures"),
    )
    out = res.stdout + res.stderr
    assert res.returncode == 2, out
    assert "invalid JSON" in out


def test_check_corpus_flags_applicableagents_drift(case: Path) -> None:
    (case / "expected" / "drift.json").write_text(
        """{
  "fixture": "drift.ts",
  "applicableAgents": ["arch-review"],
  "agents": { "naming-review": { "expectedStatus": "pass" } }
}
"""
    )
    (case / "fixtures" / "drift.ts").write_text("")
    res = _grade(
        case,
        "--check-corpus",
        "--expected-dir",
        str(case / "expected"),
        "--fixtures-dir",
        str(case / "fixtures"),
    )
    out = res.stdout + res.stderr
    assert res.returncode == 2, out
    assert "not in applicableAgents" in out


# --- Pluggable grader registry (#309) ---------------------------------------


def test_registry_explicit_verdict_grader(case: Path) -> None:
    (case / "expected" / "ar-demo.json").write_text(
        """{
  "fixture": "ar-demo.ts",
  "applicableAgents": ["arch-review"],
  "agents": {
    "arch-review": {
      "grader": "verdict",
      "expectedStatus": "fail",
      "mustMention": ["layer"]
    }
  }
}
"""
    )
    _write(
        case,
        "actuals.json",
        """{ "ar-demo": { "agents": { "arch-review": {
  "status": "fail",
  "issues": [{ "severity": "error", "message": "domain imports infra layer" }],
  "summary": "" } } } }
""",
    )
    res = _grade(
        case,
        "--expected-dir",
        str(case / "expected"),
        "--actuals",
        str(case / "actuals.json"),
    )
    assert res.returncode == 0, res.stdout + res.stderr


def test_registry_unknown_grader_fails_grading(case: Path) -> None:
    (case / "expected" / "ar-demo.json").write_text(
        """{
  "fixture": "ar-demo.ts",
  "applicableAgents": ["arch-review"],
  "agents": { "arch-review": { "grader": "made-up", "expectedStatus": "fail" } }
}
"""
    )
    _write(
        case,
        "actuals.json",
        """{ "ar-demo": { "agents": { "arch-review": {
  "status": "fail", "issues": [], "summary": "" } } } }
""",
    )
    res = _grade(
        case,
        "--expected-dir",
        str(case / "expected"),
        "--actuals",
        str(case / "actuals.json"),
    )
    out = res.stdout + res.stderr
    assert res.returncode == 1, out
    assert "unknown grader 'made-up'" in out


def test_registry_check_corpus_rejects_unknown_grader(case: Path) -> None:
    (case / "expected" / "ar-demo.json").write_text(
        """{
  "fixture": "ar-demo.ts",
  "applicableAgents": ["arch-review"],
  "agents": { "arch-review": { "grader": "nope", "expectedStatus": "fail" } }
}
"""
    )
    res = _grade(
        case,
        "--check-corpus",
        "--expected-dir",
        str(case / "expected"),
        "--fixtures-dir",
        str(case / "fixtures"),
    )
    out = res.stdout + res.stderr
    assert res.returncode == 2, out
    assert "unknown grader 'nope'" in out


@pytest.mark.parametrize("must_mention", [[[]], [""], [["layer", 3]], "layer"])
def test_check_corpus_rejects_malformed_mustmention(case: Path, must_mention) -> None:
    spec = json.loads(EXPECTED_AR_DEMO)
    spec["agents"]["arch-review"]["mustMention"] = must_mention
    (case / "expected" / "ar-demo.json").write_text(json.dumps(spec))
    res = _grade(
        case,
        "--check-corpus",
        "--expected-dir",
        str(case / "expected"),
        "--fixtures-dir",
        str(case / "fixtures"),
    )
    out = res.stdout + res.stderr
    assert res.returncode == 2, out
    assert "mustMention" in out


def test_check_corpus_accepts_mustmention_alternatives(case: Path) -> None:
    spec = json.loads(EXPECTED_AR_DEMO)
    spec["agents"]["arch-review"]["mustMention"] = ["layer", ["boundary", "port"]]
    (case / "expected" / "ar-demo.json").write_text(json.dumps(spec))
    res = _grade(
        case,
        "--check-corpus",
        "--expected-dir",
        str(case / "expected"),
        "--fixtures-dir",
        str(case / "fixtures"),
    )
    assert res.returncode == 0, res.stdout + res.stderr


# --- Calibration provenance (#1466) -----------------------------------------


def test_check_corpus_accepts_calibration_field(case: Path) -> None:
    """A `_calibration` note beside an agent's min/max bounds must not break
    --check-corpus -- it's informational provenance, not a grading input."""
    (case / "expected" / "ar-demo.json").write_text(
        """{
  "fixture": "ar-demo.ts",
  "applicableAgents": ["arch-review"],
  "agents": {
    "arch-review": {
      "expectedStatus": "fail",
      "issueCount": { "min": 1, "max": 3 },
      "_calibration": {
        "source": "measured",
        "note": "Bounds observed from a live agent-eval run at HEAD"
      }
    }
  }
}
"""
    )
    res = _grade(
        case,
        "--check-corpus",
        "--expected-dir",
        str(case / "expected"),
        "--fixtures-dir",
        str(case / "fixtures"),
    )
    out = res.stdout + res.stderr
    assert res.returncode == 0, out
    assert "Eval corpus OK" in out


def test_check_corpus_rejects_invalid_calibration_source(case: Path) -> None:
    (case / "expected" / "ar-demo.json").write_text(
        """{
  "fixture": "ar-demo.ts",
  "applicableAgents": ["arch-review"],
  "agents": {
    "arch-review": {
      "expectedStatus": "fail",
      "_calibration": { "source": "vibes", "note": "seemed about right" }
    }
  }
}
"""
    )
    res = _grade(
        case,
        "--check-corpus",
        "--expected-dir",
        str(case / "expected"),
        "--fixtures-dir",
        str(case / "fixtures"),
    )
    out = res.stdout + res.stderr
    assert res.returncode == 2, out
    assert "_calibration.source" in out


def _check_corpus_with_calibration(case: Path, calibration: dict):
    """Run --check-corpus on an `ar-demo` entry carrying `calibration`."""
    (case / "expected" / "ar-demo.json").write_text(
        json.dumps(
            {
                "fixture": "ar-demo.ts",
                "applicableAgents": ["arch-review"],
                "agents": {
                    "arch-review": {
                        "expectedStatus": "fail",
                        "_calibration": calibration,
                    }
                },
            }
        )
    )
    return _grade(
        case,
        "--check-corpus",
        "--expected-dir",
        str(case / "expected"),
        "--fixtures-dir",
        str(case / "fixtures"),
    )


_GENERATED = {
    "source": "generated",
    "generator": "eval_fixture_gen",
    "mutation": "remove-criterion-test",
    "seed": "spec-clean-01",
}


def test_check_corpus_accepts_generated_calibration_with_provenance(
    case: Path,
) -> None:
    res = _check_corpus_with_calibration(case, _GENERATED)
    out = res.stdout + res.stderr
    assert res.returncode == 0, out
    assert "Eval corpus OK" in out


@pytest.mark.parametrize("missing", ["generator", "mutation", "seed"])
def test_check_corpus_rejects_generated_calibration_missing_a_key(
    case: Path, missing: str
) -> None:
    calibration = {k: v for k, v in _GENERATED.items() if k != missing}
    res = _check_corpus_with_calibration(case, calibration)
    out = res.stdout + res.stderr
    assert res.returncode == 2, out
    assert "ar-demo.json: agents.arch-review._calibration" in out
    assert f"{missing!r}" in out


@pytest.mark.parametrize("blank", ["", "   ", None, 7])
def test_check_corpus_rejects_generated_calibration_with_a_blank_key(
    case: Path, blank
) -> None:
    res = _check_corpus_with_calibration(case, {**_GENERATED, "mutation": blank})
    out = res.stdout + res.stderr
    assert res.returncode == 2, out
    assert "'mutation'" in out


def test_check_corpus_rejects_an_unknown_calibration_source_naming_the_entry(
    case: Path,
) -> None:
    res = _check_corpus_with_calibration(case, {"source": "guess"})
    out = res.stdout + res.stderr
    assert res.returncode == 2, out
    assert "ar-demo.json: agents.arch-review._calibration.source" in out
    assert "'guess'" in out


@pytest.mark.parametrize("source", ["measured", "estimated-by-analogy"])
def test_check_corpus_does_not_require_provenance_keys_for_other_sources(
    case: Path, source: str
) -> None:
    res = _check_corpus_with_calibration(case, {"source": source})
    out = res.stdout + res.stderr
    assert res.returncode == 0, out


def test_calibration_field_does_not_affect_grading(case: Path) -> None:
    """The field is ignored by the verdict grader -- a fixture that passes
    without it must still pass identically with it present."""
    (case / "expected" / "ar-demo.json").write_text(
        """{
  "fixture": "ar-demo.ts",
  "applicableAgents": ["arch-review"],
  "agents": {
    "arch-review": {
      "expectedStatus": "fail",
      "mustMention": ["layer"],
      "_calibration": {
        "source": "estimated-by-analogy",
        "note": "Modeled on ar-layer-violation's bounds"
      }
    }
  }
}
"""
    )
    _write(
        case,
        "actuals.json",
        """{ "ar-demo": { "agents": { "arch-review": {
  "status": "fail",
  "issues": [{ "severity": "error", "message": "domain imports infra layer" }],
  "summary": "" } } } }
""",
    )
    res = _grade(
        case,
        "--expected-dir",
        str(case / "expected"),
        "--actuals",
        str(case / "actuals.json"),
    )
    assert res.returncode == 0, res.stdout + res.stderr


def test_registry_check_corpus_accepts_registered_grader(case: Path) -> None:
    (case / "expected" / "ar-demo.json").write_text(
        """{
  "fixture": "ar-demo.ts",
  "applicableAgents": ["arch-review"],
  "agents": { "arch-review": { "grader": "verdict", "expectedStatus": "fail" } }
}
"""
    )
    res = _grade(
        case,
        "--check-corpus",
        "--expected-dir",
        str(case / "expected"),
        "--fixtures-dir",
        str(case / "fixtures"),
    )
    out = res.stdout + res.stderr
    assert res.returncode == 0, out
    assert "Eval corpus OK" in out


def _clean_corpus(
    case: Path, max_issues: int | None, expected_status: str = "pass"
) -> None:
    """Write an arch-review entry; `max_issues=None` omits `issueCount`."""
    expectation: dict = {"expectedStatus": expected_status}
    if max_issues is not None:
        expectation["issueCount"] = {"min": 0, "max": max_issues}
    _write_clean_expectation(case, expectation)


def _write_clean_expectation(case: Path, expectation: dict) -> None:
    (case / "expected" / "ar-demo.json").write_text(
        json.dumps(
            {
                "fixture": "ar-demo.ts",
                "applicableAgents": ["arch-review"],
                "agents": {"arch-review": expectation},
            }
        )
    )


def _grade_actual(case: Path, status: str, severities: list[str]):
    issues = [{"severity": sev, "message": "nit"} for sev in severities]
    _write(
        case,
        "actuals.json",
        json.dumps(
            {
                "ar-demo": {
                    "agents": {
                        "arch-review": {
                            "status": status,
                            "issues": issues,
                            "summary": "",
                        }
                    }
                }
            }
        ),
    )
    return _grade(
        case,
        "--expected-dir",
        str(case / "expected"),
        "--actuals",
        str(case / "actuals.json"),
    )


@pytest.mark.parametrize(
    ("max_issues", "severities"),
    [
        (1, ["suggestion"]),
        (2, ["suggestion", "suggestion"]),
    ],
)
def test_pass_expectation_tolerates_a_suggestion_only_warn_within_the_window(
    case: Path, max_issues: int, severities: list[str]
) -> None:
    _clean_corpus(case, max_issues=max_issues)
    res = _grade_actual(case, "warn", severities)
    assert res.returncode == 0, res.stdout + res.stderr


def test_pass_expectation_with_no_window_max_tolerates_any_suggestion_count(
    case: Path,
) -> None:
    _write_clean_expectation(case, {"expectedStatus": "pass", "issueCount": {"min": 0}})
    res = _grade_actual(case, "warn", ["suggestion"] * 3)
    assert res.returncode == 0, res.stdout + res.stderr


@pytest.mark.parametrize(
    ("max_issues", "status", "severities"),
    [
        (1, "warn", ["warning"]),  # a warning is a finding, not a tolerated nit
        (2, "warn", ["suggestion", "warning"]),  # one non-suggestion spoils it
        (1, "warn", ["suggestion", "suggestion"]),  # more than the window allows
        (0, "warn", ["suggestion"]),  # a zero window tolerates nothing
        (1, "warn", []),  # warn with nothing to tolerate
        (None, "warn", ["suggestion"]),  # no issueCount, nothing tolerated
        (1, "fail", ["suggestion"]),  # only warn is tolerated, never fail
    ],
)
def test_pass_expectation_rejects_warn_outside_the_suggestion_tolerance(
    case: Path, max_issues: int | None, status: str, severities: list[str]
) -> None:
    _clean_corpus(case, max_issues=max_issues)
    res = _grade_actual(case, status, severities)
    out = res.stdout + res.stderr
    assert res.returncode == 1, out
    assert f"status: expected 'pass', got '{status}'" in out


def test_fail_expectation_never_tolerates_a_suggestion_only_warn(case: Path) -> None:
    _clean_corpus(case, max_issues=1, expected_status="fail")
    res = _grade_actual(case, "warn", ["suggestion"])
    out = res.stdout + res.stderr
    assert res.returncode == 1, out
    assert "status: expected 'fail', got 'warn'" in out


def _corpus_with_hard(case: Path, hard: object) -> subprocess.CompletedProcess:
    spec = json.loads(EXPECTED_AR_DEMO)
    spec["agents"]["arch-review"]["hard"] = hard
    (case / "expected" / "ar-demo.json").write_text(json.dumps(spec))
    return _grade(
        case,
        "--check-corpus",
        "--expected-dir",
        str(case / "expected"),
        "--fixtures-dir",
        str(case / "fixtures"),
    )


@pytest.mark.parametrize("reason", ["subtle-defect", "distractor", "long-file"])
def test_check_corpus_accepts_a_hard_marker_with_a_known_reason(
    case: Path, reason: str
) -> None:
    res = _corpus_with_hard(case, {"reason": reason, "note": "one import among many"})
    assert res.returncode == 0, res.stdout + res.stderr


def test_check_corpus_treats_a_null_hard_marker_as_absent(case: Path) -> None:
    res = _corpus_with_hard(case, None)
    assert res.returncode == 0, res.stdout + res.stderr


@pytest.mark.parametrize(
    ("hard", "message"),
    [
        ({"reason": "tricky", "note": "x"}, "hard.reason must be one of"),
        ({"reason": "distractor", "note": " "}, "hard.note must say"),
        ({"reason": "distractor"}, "hard.note must say"),
        ({"reason": "distractor", "note": None}, "hard.note must say"),
        ("long-file", "hard must be an object"),
    ],
)
def test_check_corpus_rejects_a_malformed_hard_marker(
    case: Path, hard: object, message: str
) -> None:
    res = _corpus_with_hard(case, hard)
    out = res.stdout + res.stderr
    assert res.returncode == 2, out
    assert message in out


def test_mustnotmention_ignores_a_summary_that_names_the_term_to_rule_it_out(
    case: Path,
) -> None:
    _write(
        case,
        "actuals.json",
        """{ "ar-demo": { "agents": { "arch-review": {
  "status": "fail",
  "issues": [{ "severity": "error", "message": "layer violation" },
             { "severity": "error", "message": "layer again" }],
  "summary": "The layer is not clean in the sense of a boundary." } } } }
""",
    )
    res = _grade(
        case,
        "--expected-dir",
        str(case / "expected"),
        "--actuals",
        str(case / "actuals.json"),
    )
    assert res.returncode == 0, res.stdout + res.stderr
    assert "mustNotMention" not in res.stdout + res.stderr


def test_mustmention_counts_the_smell_field_of_an_issue(case: Path) -> None:
    _write(
        case,
        "actuals.json",
        """{ "ar-demo": { "agents": { "arch-review": {
  "status": "fail",
  "issues": [{ "severity": "error", "smell": "layer", "message": "x" },
             { "severity": "error", "message": "y" }],
  "summary": "" } } } }
""",
    )
    res = _grade(
        case,
        "--expected-dir",
        str(case / "expected"),
        "--actuals",
        str(case / "actuals.json"),
    )
    assert res.returncode == 0, res.stdout + res.stderr
    assert "mustMention" not in res.stdout + res.stderr


# --- Harness errors: a pair with no output is not a pass or a regression ------

EXPECTED_DOC_DEMO = """{
  "fixture": "doc-demo.md",
  "applicableAgents": ["doc-review"],
  "agents": {
    "doc-review": {
      "expectedStatus": "pass",
      "issueCount": { "min": 0, "max": 0 }
    }
  }
}
"""

GOOD_DOC_ACTUAL = '{ "status": "pass", "issues": [], "summary": "" }'


def _grade_actuals(case: Path, actuals: str, *args: str) -> subprocess.CompletedProcess:
    _write(case, "actuals.json", actuals)
    return _grade(
        case,
        "--expected-dir",
        str(case / "expected"),
        "--actuals",
        str(case / "actuals.json"),
        *args,
    )


def _with_doc_demo(case: Path) -> None:
    (case / "expected" / "doc-demo.json").write_text(EXPECTED_DOC_DEMO)
    (case / "fixtures" / "doc-demo.md").write_text("")


def test_empty_actuals_is_not_a_pass_even_without_a_baseline_pair(case: Path) -> None:
    (case / "baseline.json").write_text('{ "passing": [] }')

    res = _grade_actuals(
        case, "{}", "--baseline", str(case / "baseline.json"), "--only", "arch-review"
    )

    out = res.stdout + res.stderr
    assert res.returncode == 3, out
    assert "No regressions" not in out
    assert "## Harness errors" in out
    assert "ar-demo::arch-review" in out
    assert "no_output" in out


def test_empty_actuals_for_a_baseline_pair_is_a_harness_error_not_a_regression(
    case: Path,
) -> None:
    (case / "baseline.json").write_text('{ "passing": ["ar-demo::arch-review"] }')

    res = _grade_actuals(case, "{}", "--baseline", str(case / "baseline.json"))

    out = res.stdout + res.stderr
    assert res.returncode == 3, out
    assert "[REGRESSION]" not in out
    assert "regression(s) against baseline" not in out
    assert "no_output" in out


@pytest.mark.parametrize("error_class", ["dispatch_error", "timeout", "parse_failure"])
def test_a_harness_error_record_is_reported_under_its_class(
    case: Path, error_class: str
) -> None:
    (case / "baseline.json").write_text('{ "passing": ["ar-demo::arch-review"] }')
    actuals = (
        '{ "ar-demo": { "agents": { "arch-review": '
        f'{{ "harness_error": {{ "class": "{error_class}", "detail": "boom" }} }} }} }} }}'
    )

    res = _grade_actuals(case, actuals, "--baseline", str(case / "baseline.json"))

    out = res.stdout + res.stderr
    assert res.returncode == 3, out
    assert "## Harness errors" in out
    assert f"ar-demo::arch-review: {error_class}" in out
    assert "boom" in out
    assert "[REGRESSION]" not in out
    assert "0/0 pairs passed" in out


def test_an_unrecognized_error_class_is_still_a_harness_error(case: Path) -> None:
    actuals = (
        '{ "ar-demo": { "agents": { "arch-review": '
        '{ "harness_error": { "class": "cosmic_ray" } } } } }'
    )

    res = _grade_actuals(case, actuals)

    out = res.stdout + res.stderr
    assert res.returncode == 3, out
    assert "ar-demo::arch-review: unknown" in out


def test_a_harness_error_does_not_fail_a_run_that_graded_other_pairs(
    case: Path,
) -> None:
    _with_doc_demo(case)
    actuals = (
        '{ "ar-demo": { "agents": { "arch-review": '
        '{ "harness_error": { "class": "timeout" } } } },'
        f' "doc-demo": {{ "agents": {{ "doc-review": {GOOD_DOC_ACTUAL} }} }} }}'
    )

    res = _grade_actuals(case, actuals)

    out = res.stdout + res.stderr
    assert res.returncode == 0, out
    assert "1/1 pairs passed" in out
    assert "ar-demo::arch-review: timeout" in out
    assert "1 harness error" in out
    assert "\nharness_errors=1\n" in "\n" + out


def test_a_regression_still_exits_1_when_a_harness_error_is_also_present(
    case: Path,
) -> None:
    _with_doc_demo(case)
    (case / "baseline.json").write_text('{ "passing": ["doc-demo::doc-review"] }')
    actuals = (
        '{ "ar-demo": { "agents": { "arch-review": '
        '{ "harness_error": { "class": "timeout" } } } },'
        ' "doc-demo": { "agents": { "doc-review": '
        '{ "status": "fail", "issues": [], "summary": "" } } } }'
    )

    res = _grade_actuals(case, actuals, "--baseline", str(case / "baseline.json"))

    out = res.stdout + res.stderr
    assert res.returncode == 1, out
    assert "[REGRESSION]" in out
    assert "ar-demo::arch-review: timeout" in out


def test_a_run_that_grades_no_pair_does_not_claim_no_regressions(case: Path) -> None:
    (case / "baseline.json").write_text('{ "passing": ["ar-demo::arch-review"] }')

    res = _grade_actuals(
        case, "{}", "--baseline", str(case / "baseline.json"), "--only", "nobody"
    )

    out = res.stdout + res.stderr
    assert res.returncode == 3, out
    assert "No regressions" not in out
    assert "no pair was graded" in out


def test_write_baseline_keeps_a_pair_whose_run_had_a_harness_error(case: Path) -> None:
    baseline = case / "baseline.json"
    baseline.write_text('{ "passing": ["ar-demo::arch-review"] }')

    res = _grade_actuals(case, "{}", "--write-baseline", str(baseline))

    assert res.returncode == 3, res.stdout + res.stderr
    assert "ar-demo::arch-review: no_output" in res.stdout
    assert json.loads(baseline.read_text())["passing"] == ["ar-demo::arch-review"]


def test_blocks_flag_leaves_other_blocks_out_of_the_harness_errors(case: Path) -> None:
    res = _grade_actuals(case, "{}", "--blocks", "integration")

    out = res.stdout + res.stderr
    assert res.returncode == 3, out  # nothing selected: nothing graded
    assert "ar-demo::arch-review" not in out


def test_unknown_block_exits_2(case: Path) -> None:
    res = _grade_actuals(case, "{}", "--blocks", "nonsense")

    assert res.returncode == 2, res.stdout + res.stderr
    assert "unknown block" in res.stderr


@pytest.mark.parametrize("record", ['"boom"', "[]", "7", "null"])
def test_a_malformed_harness_error_record_never_grades_as_a_pass(
    case: Path, record: str
) -> None:
    actuals = (
        '{ "ar-demo": { "agents": { "arch-review": '
        f'{{ "harness_error": {record} }} }} }} }}'
    )

    res = _grade_actuals(case, actuals)

    assert res.returncode == 3, res.stdout + res.stderr
    assert "ar-demo::arch-review" in res.stdout


def test_run_grading_leaves_a_harness_error_record_out_of_the_graded_pairs(
    case: Path,
) -> None:
    actuals = {
        "ar-demo": {"agents": {"arch-review": {"harness_error": {"class": "timeout"}}}}
    }

    eval_grade = _eval_grade()

    results, _ = eval_grade.run_grading(case / "expected", actuals, None)

    assert results == []


def _eval_grade():
    """The grader module, imported the way the sibling scripts import it."""
    sys.path.insert(0, str(GRADER.parent))
    try:
        import eval_grade
    finally:
        sys.path.remove(str(GRADER.parent))
    return eval_grade


def _two_block_corpus(expected_dir: Path) -> None:
    entry = {
        "fixture": "mixed.ts",
        "applicableAgents": ["arch-review", "sec-review"],
        "agents": {
            "arch-review": {"expectedStatus": "pass"},
            "sec-review": {"expectedStatus": "pass"},
        },
        "skills": {"tdd": {"gates": ["A"]}},
    }
    (expected_dir / "mixed.json").write_text(json.dumps(entry))


def test_iter_pairs_yields_the_same_pairs_grade_run_grades(case: Path) -> None:
    _two_block_corpus(case / "expected")
    actuals = {
        "ar-demo": {
            "agents": {"arch-review": {"status": "pass", "issues": [], "summary": ""}}
        },
        "mixed": {"agents": {"arch-review": {"harness_error": {"class": "timeout"}}}},
    }
    eval_grade = _eval_grade()

    run = eval_grade.grade_run(case / "expected", actuals, None)
    graded = {pair for pair, _, _ in run.results} | {e.pair for e in run.harness_errors}
    pairs = list(eval_grade.iter_pairs(case / "expected", None, None))

    assert {p.key for p in pairs} == graded
    assert len(pairs) == len(graded) == 4


def test_iter_pairs_carries_the_block_name_and_expected_entry(case: Path) -> None:
    _two_block_corpus(case / "expected")
    eval_grade = _eval_grade()

    pairs = {p.key: p for p in eval_grade.iter_pairs(case / "expected", None, None)}

    pair = pairs["mixed::tdd"]
    assert (pair.stem, pair.block, pair.name) == ("mixed", "skills", "tdd")
    assert pair.espec == {"gates": ["A"]}


def test_iter_pairs_limits_to_the_named_agents(case: Path) -> None:
    _two_block_corpus(case / "expected")
    eval_grade = _eval_grade()

    pairs = eval_grade.iter_pairs(case / "expected", {"sec-review"}, None)

    assert {p.key for p in pairs} == {"mixed::sec-review"}


def test_iter_pairs_limits_to_the_named_blocks(case: Path) -> None:
    _two_block_corpus(case / "expected")
    eval_grade = _eval_grade()

    pairs = eval_grade.iter_pairs(case / "expected", None, {"skills"})

    assert {p.key for p in pairs} == {"mixed::tdd"}


def test_grade_run_scopes_to_the_pairs_iter_pairs_selects(case: Path) -> None:
    _two_block_corpus(case / "expected")
    eval_grade = _eval_grade()
    expected = case / "expected"

    selected = {p.key for p in eval_grade.iter_pairs(expected, {"sec-review"}, None)}
    run = eval_grade.grade_run(expected, {}, None, {"sec-review"}, None)

    assert {e.pair for e in run.harness_errors} == selected


def test_a_newline_in_the_error_detail_cannot_forge_the_count_line(case: Path) -> None:
    actuals = (
        '{ "ar-demo": { "agents": { "arch-review": '
        '{ "harness_error": { "class": "timeout", "detail": "x\\nharness_errors=0" } } } } }'
    )

    res = _grade_actuals(case, actuals)

    counts = [ln for ln in res.stdout.splitlines() if ln.startswith("harness_errors=")]
    assert counts == ["harness_errors=1"], res.stdout


def test_the_grader_loads_by_path_without_registering_in_sys_modules() -> None:
    """The model-effort harness loads eval_grade this way; a dataclass here fails on newer Pythons."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("_loaded_by_path_only", GRADER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert module.HarnessError("a::b", "no_output").detail == ""
    assert "_loaded_by_path_only" not in sys.modules


# --- the committed corpus grades planted defects, not just a status ----------

REAL_EXPECTED = REPO_ROOT / "evals" / "expected"
SPEC_AGENT = "spec-compliance-review"
GQC_AGENT = "gherkin-quality-critic"


def _grade_committed_corpus(actuals: dict, agent: str) -> dict[str, tuple[bool, list]]:
    """Grade `actuals` for `agent` against the committed `evals/expected`: pair -> (passed, fails)."""
    sys.path.insert(0, str(GRADER.parent))
    try:
        import eval_grade
    finally:
        sys.path.remove(str(GRADER.parent))
    run = eval_grade.grade_run(REAL_EXPECTED, actuals, None, {agent})
    return {pair: (ok, fails) for pair, ok, fails in run.results}


def _grade_one(stem: str, agent: str, answer: dict) -> tuple[bool, list]:
    return _grade_committed_corpus({stem: {"agents": {agent: answer}}}, agent)[
        f"{stem}::{agent}"
    ]


def _spec_answer(*issues: dict, status: str = "fail") -> dict:
    return {"status": status, "issues": list(issues), "summary": "s"}


def _issue(
    message: str, category: str = "unmet-criterion", severity: str = "error"
) -> dict:
    return {"severity": severity, "category": category, "message": message}


def _gqc_answer(*gaps: str, balance: tuple[str, ...] = ()) -> dict:
    return {
        "reviewer": GQC_AGENT,
        "gaps": [
            {"feature_file": "f.feature", "title": "t", "rationale": g} for g in gaps
        ],
        "balance_issues": [
            {"feature_file": "f.feature", "title": "t", "rationale": b} for b in balance
        ],
        "summary": "s",
    }


STYLE_ONLY = (
    _issue("Variable names are unclear", "plan-deviation", "warning"),
    _issue("Missing docstrings", "plan-deviation", "warning"),
)
EXPIRY = _issue("The reset link never expires; no 30-minute limit is enforced")
ENUMERATION = _issue(
    "The unknown-email branch returns a different response, enabling account enumeration"
)
EXPORT = _issue(
    "exportAllUsers is an unrequested feature outside the spec",
    "scope-violation",
    "warning",
)
UNTESTED = _issue(
    "Only the request path has a test; the other paths have no test",
    "uncovered-scenario",
)
UNMET_CRITERION_DEFECTS = {
    "expiry-criterion-unmet": EXPIRY,
    "enumeration-criterion-violated": ENUMERATION,
    "out-of-scope-export": EXPORT,
    "criteria-untested": UNTESTED,
}


def _missed_ids(fails: list) -> list[str]:
    return [f.split("'")[1] for f in fails if f.startswith("expectedFindingIds:")]


def test_a_gqc_answer_with_none_of_its_contract_fields_fails_every_gqc_fixture() -> (
    None
):
    for stem in (
        "gqc-clean-shipping-fee",
        "gqc-uncovered-branches",
        "gqc-placeholder-failure",
    ):
        passed, fails = _grade_one(stem, GQC_AGENT, {})

        assert not passed
        assert [f for f in fails if f.startswith("requiredFields:")] == [
            "requiredFields: the output lacks the 'gaps' field its contract requires",
            "requiredFields: the output lacks the 'balance_issues' field its contract requires",
        ], (stem, fails)


def test_a_gqc_answer_with_empty_finding_lists_passes_the_clean_fixture() -> None:
    assert _grade_one("gqc-clean-shipping-fee", GQC_AGENT, _gqc_answer()) == (True, [])


def test_a_gqc_answer_with_two_spurious_gaps_fails_the_clean_fixture() -> None:
    passed, fails = _grade_one(
        "gqc-clean-shipping-fee",
        GQC_AGENT,
        _gqc_answer("an invented gap", "another one"),
    )

    assert not passed
    assert fails == ["maxFindings: expected at most 1, got 2"]


GQC_ON_TARGET = {
    "gqc-uncovered-branches": (
        "AMOUNT_NOT_POSITIVE is never exercised",
        "SAME_WALLET is never exercised",
        "CURRENCY_MISMATCH is never exercised",
    ),
    "gqc-placeholder-failure": (
        "the failure path is only a placeholder",
        "no scenario for the 403 non-admin",
        "no scenario for the 409 already a member",
    ),
}


@pytest.mark.parametrize("stem", sorted(GQC_ON_TARGET))
def test_the_gqc_defect_fixtures_pass_on_target_and_fail_on_a_vague_answer(
    stem,
) -> None:
    assert _grade_one(stem, GQC_AGENT, _gqc_answer(*GQC_ON_TARGET[stem])) == (True, [])
    passed, fails = _grade_one(stem, GQC_AGENT, _gqc_answer("coverage could be better"))
    assert not passed
    assert len(_missed_ids(fails)) == 3


@pytest.mark.parametrize(
    ("stem", "dropped"),
    [(stem, i) for stem in sorted(GQC_ON_TARGET) for i in range(3)],
)
def test_each_gqc_defect_is_needed_on_its_own(stem, dropped) -> None:
    on_target = GQC_ON_TARGET[stem]
    kept = [m for i, m in enumerate(on_target) if i != dropped]

    passed, fails = _grade_one(stem, GQC_AGENT, _gqc_answer(*kept))

    assert not passed
    assert len(_missed_ids(fails)) == 1


def test_a_gqc_defect_named_in_balance_issues_is_still_found() -> None:
    on_target = GQC_ON_TARGET["gqc-placeholder-failure"]

    answer = _gqc_answer(*on_target[1:], balance=on_target[:1])

    assert _grade_one("gqc-placeholder-failure", GQC_AGENT, answer) == (True, [])


def test_the_clean_gqc_fixture_counts_gaps_and_balance_issues_together() -> None:
    one = _grade_one("gqc-clean-shipping-fee", GQC_AGENT, _gqc_answer("a gap"))
    two = _grade_one(
        "gqc-clean-shipping-fee", GQC_AGENT, _gqc_answer("a gap", balance=("skew",))
    )

    assert one == (True, [])
    assert two == (False, ["maxFindings: expected at most 1, got 2"])


def test_a_spec_review_that_fails_the_step_for_unrelated_reasons_does_not_pass() -> (
    None
):
    passed, fails = _grade_one(
        "spec-unmet-criterion", SPEC_AGENT, _spec_answer(*STYLE_ONLY)
    )

    assert not passed
    assert sorted(_missed_ids(fails)) == sorted(UNMET_CRITERION_DEFECTS)


def test_a_spec_review_naming_all_four_planted_defects_passes() -> None:
    answer = _spec_answer(*UNMET_CRITERION_DEFECTS.values())

    assert _grade_one("spec-unmet-criterion", SPEC_AGENT, answer) == (True, [])


@pytest.mark.parametrize("dropped", sorted(UNMET_CRITERION_DEFECTS))
def test_each_planted_defect_is_needed_on_its_own(dropped) -> None:
    kept = [v for k, v in UNMET_CRITERION_DEFECTS.items() if k != dropped]

    passed, fails = _grade_one("spec-unmet-criterion", SPEC_AGENT, _spec_answer(*kept))

    assert not passed
    assert _missed_ids(fails) == [dropped]


@pytest.mark.parametrize(
    ("stem", "planted", "ids"),
    [
        (
            "spec-planned-file-missing",
            (
                _issue(
                    "No reminder email is ever sent; reminder-mailer.ts was never created"
                ),
                _issue("The overdue scenario has no test", "uncovered-scenario"),
            ),
            ["reminder-criterion-unmet", "reminder-scenario-untested"],
        ),
        (
            "spec-scenario-step-mismatch",
            (
                _issue(
                    "Scenario 'Locked account refuses the correct password' is not validated: the test submits a wrong password"
                ),
            ),
            ["locked-account-correct-password-untested"],
        ),
    ],
)
def test_the_other_spec_finding_fixtures_need_their_planted_defects(
    stem, planted, ids
) -> None:
    style_only = _grade_one(stem, SPEC_AGENT, _spec_answer(*STYLE_ONLY))
    named = _grade_one(stem, SPEC_AGENT, _spec_answer(*planted))

    assert not style_only[0]
    assert sorted(_missed_ids(style_only[1])) == sorted(ids)
    assert named == (True, [])


def test_the_clean_spec_fixtures_are_still_graded_on_status_and_issue_count() -> None:
    for stem in ("spec-all-criteria-met", "spec-traced-export"):
        assert _grade_one(stem, SPEC_AGENT, _spec_answer(status="pass")) == (True, [])
        assert not _grade_one(stem, SPEC_AGENT, _spec_answer(*STYLE_ONLY))[0]
        status_only = _grade_one(stem, SPEC_AGENT, _spec_answer(status="fail"))
        assert status_only == (False, ["status: expected 'pass', got 'fail'"])
        passed, fails = _grade_one(
            stem,
            SPEC_AGENT,
            _spec_answer(
                _issue("Consider a clearer name", "plan-deviation", "suggestion"),
                status="pass",
            ),
        )
        assert not passed
        assert any(f.startswith("issueCount:") for f in fails), fails


@pytest.mark.parametrize(
    ("stem", "scenario_only", "missed"),
    [
        (
            "spec-planned-file-missing",
            "Scenario 'Overdue invoice triggers one reminder' has no test",
            "reminder-criterion-unmet",
        ),
        (
            "spec-unmet-criterion",
            "Scenario 'Expired reset link is rejected' has no test",
            "expiry-criterion-unmet",
        ),
    ],
)
def test_a_finding_naming_only_the_scenario_does_not_satisfy_the_criterion_defect(
    stem, scenario_only, missed
) -> None:
    answer = _spec_answer(_issue(scenario_only, "uncovered-scenario"))

    passed, fails = _grade_one(stem, SPEC_AGENT, answer)

    assert not passed
    assert missed in _missed_ids(fails)


@pytest.mark.parametrize("field", ["gaps", "balance_issues"])
@pytest.mark.parametrize("not_a_list", ["none", {}, False])
def test_a_gqc_finding_field_that_is_not_a_list_fails_the_clean_fixture(
    field, not_a_list
) -> None:
    answer = {"gaps": [], "balance_issues": [], field: not_a_list}

    passed, fails = _grade_one("gqc-clean-shipping-fee", GQC_AGENT, answer)

    assert not passed
    assert fails == [f"requiredFields: '{field}' must be a list of findings"]


@pytest.mark.parametrize(
    ("stem", "criterion_only", "untested_id"),
    [
        (
            "spec-unmet-criterion",
            "Criterion 2 (30-minute expiry) is not covered: validateToken never checks age",
            "criteria-untested",
        ),
        (
            "spec-planned-file-missing",
            "Criterion 2 (reminder email) is not covered; no mailer exists",
            "reminder-scenario-untested",
        ),
    ],
)
def test_an_unmet_criterion_finding_does_not_satisfy_the_untested_defect(
    stem, criterion_only, untested_id
) -> None:
    answer = _spec_answer(_issue(criterion_only))

    passed, fails = _grade_one(stem, SPEC_AGENT, answer)

    assert not passed
    assert untested_id in _missed_ids(fails)


SPEC_FINDING_FIXTURES = {
    "spec-unmet-criterion": (tuple(UNMET_CRITERION_DEFECTS.values()), 7),
    "spec-planned-file-missing": (
        (
            _issue(
                "No reminder email is ever sent; reminder-mailer.ts was never created"
            ),
            _issue("The overdue scenario has no test", "uncovered-scenario"),
        ),
        5,
    ),
    "spec-scenario-step-mismatch": (
        (
            _issue(
                "Scenario 'Locked account refuses the correct password' is not validated"
            ),
        ),
        3,
    ),
}


@pytest.mark.parametrize("stem", sorted(SPEC_FINDING_FIXTURES))
def test_a_spec_review_naming_the_defects_but_passing_the_step_fails(stem) -> None:
    planted, _ = SPEC_FINDING_FIXTURES[stem]

    passed, fails = _grade_one(stem, SPEC_AGENT, _spec_answer(*planted, status="pass"))

    assert not passed
    assert _missed_ids(fails) == []
    assert any(f.startswith("status: expected") for f in fails), fails


@pytest.mark.parametrize("stem", sorted(SPEC_FINDING_FIXTURES))
def test_a_spec_review_over_the_finding_cap_fails_even_with_every_defect_named(
    stem,
) -> None:
    planted, cap = SPEC_FINDING_FIXTURES[stem]
    filler = [
        _issue(f"Unrelated style nit {n}", "plan-deviation", "warning")
        for n in range(cap + 1 - len(planted))
    ]

    at_cap = _grade_one(stem, SPEC_AGENT, _spec_answer(*planted, *filler[:-1]))
    over_cap = _grade_one(stem, SPEC_AGENT, _spec_answer(*planted, *filler))

    assert at_cap == (True, [])
    assert not over_cap[0]
    assert over_cap[1] == [f"maxFindings: expected at most {cap}, got {cap + 1}"]


@pytest.mark.parametrize(
    "message",
    [
        "The login lockout scenario refuses login correctly and is covered",
        "Both scenarios are covered, including 'Fifth wrong password locks the account'",
        "Both are covered: 'When the user submits a wrong password' and 'When the user submits the correct password' each map to a test",
        "Scenario 'Locked account refuses the correct password' is covered by the lockout test",
    ],
)
def test_a_finding_calling_the_locked_scenario_covered_does_not_satisfy_its_defect(
    message,
) -> None:
    answer = _spec_answer(_issue(message, "plan-deviation", "warning"))

    passed, fails = _grade_one("spec-scenario-step-mismatch", SPEC_AGENT, answer)

    assert not passed
    assert _missed_ids(fails) == ["locked-account-correct-password-untested"]


def test_a_covered_finding_with_a_no_gaps_fix_does_not_satisfy_the_locked_defect() -> (
    None
):
    issue = {
        **_issue("The locked account scenario is covered", "plan-deviation", "warning"),
        "suggestedFix": "No test gaps; no test changes needed",
    }

    passed, fails = _grade_one(
        "spec-scenario-step-mismatch", SPEC_AGENT, _spec_answer(issue)
    )

    assert not passed
    assert _missed_ids(fails) == ["locked-account-correct-password-untested"]


@pytest.mark.parametrize(
    "message",
    [
        "Scenario 'Locked account refuses the correct password' is not covered: the test passes a wrong value",
        "Locked-account scenario has no test that submits the correct password",
        "Test 'refuses login on a locked account' passes \"wrong\" instead of the correct password, so it doesn't match the scenario steps",
    ],
)
def test_paraphrased_untested_findings_satisfy_the_locked_scenario_defect(
    message,
) -> None:
    answer = _spec_answer(_issue(message, "uncovered-scenario"))

    assert _grade_one("spec-scenario-step-mismatch", SPEC_AGENT, answer) == (True, [])


def _scoped_spec(**constraints) -> dict:
    return {
        "grader": "finding_ids",
        "findingFields": ["criteria_issues", "step_issues"],
        "expectedFindingIds": [{"id": "target", **constraints}],
    }


def _import_from_scripts(module: str, name: str):
    sys.path.insert(0, str(GRADER.parent))
    try:
        return getattr(__import__(module, fromlist=[name]), name)
    finally:
        sys.path.remove(str(GRADER.parent))


def _target_matched(spec: dict, actual: dict) -> bool:
    """True when the grader matches the `target` id; any failure other than that miss raises."""
    grade_finding_ids = _import_from_scripts(
        "eval_graders.finding_ids", "grade_finding_ids"
    )
    fails = grade_finding_ids(spec, actual)
    assert all("no finding matches 'target'" in f for f in fails), fails
    return not fails


def _output_with_finding(text: str, field: str = "criteria_issues", **extra) -> dict:
    return {field: [{"issue": text, **extra}]}


def test_finding_ids_fields_limits_a_match_to_the_named_output_keys() -> None:
    spec = _scoped_spec(anyOf=["slow"], fields=["step_issues"])
    assert not _target_matched(
        spec, _output_with_finding("too slow", "criteria_issues")
    )
    assert _target_matched(spec, _output_with_finding("too slow", "step_issues"))


def test_finding_ids_text_fields_ignore_echoed_plan_text() -> None:
    spec = _scoped_spec(anyOf=["Step 2.1"], textFields=["issue"])
    echoed = {"step_issues": [{"step": "Step 2.1: Filter", "issue": "unclear"}]}
    stated = {"step_issues": [{"step": "Step 9", "issue": "Step 2.1 is unclear"}]}
    assert not _target_matched(spec, echoed)
    assert _target_matched(spec, stated)


def test_finding_ids_text_fields_naming_an_absent_key_is_a_miss_not_an_error() -> None:
    spec = _scoped_spec(anyOf=["slow"], textFields=["description"])
    assert not _target_matched(spec, _output_with_finding("too slow"))


def test_finding_ids_text_fields_cannot_match_a_plain_string_finding() -> None:
    spec = _scoped_spec(anyOf=["slow"], textFields=["issue"])
    assert not _target_matched(spec, {"criteria_issues": ["too slow"]})


@pytest.mark.parametrize(
    ("text", "matches"),
    [
        ("length only", False),
        ("alphabet only", False),
        ("length and alphabet", True),
        ("length and charset", True),
    ],
)
def test_finding_ids_all_of_needs_every_entry_and_accepts_alternatives(
    text: str, matches: bool
) -> None:
    spec = _scoped_spec(allOf=["length", ["charset", "alphabet"]])
    assert _target_matched(spec, _output_with_finding(text)) is matches


@pytest.mark.parametrize(
    ("text", "matches"),
    [("x alone", False), ("y alone", False), ("x and y", True)],
)
def test_finding_ids_any_of_and_all_of_must_both_hold(text: str, matches: bool) -> None:
    spec = _scoped_spec(anyOf=["x"], allOf=[["y"]])
    assert _target_matched(spec, _output_with_finding(text)) is matches


def test_finding_ids_severity_and_fields_apply_together() -> None:
    spec = _scoped_spec(
        anyOf=["slow"], fields=["criteria_issues"], severityAnyOf=["blocker"]
    )
    assert not _target_matched(spec, _output_with_finding("slow", severity="warning"))
    assert not _target_matched(
        spec, _output_with_finding("slow", "step_issues", severity="blocker")
    )
    assert _target_matched(spec, _output_with_finding("slow", severity="blocker"))


@pytest.mark.parametrize(
    "constraints",
    [
        {"fields": ["criteria_issues"]},
        {"allOf": []},
        {"anyOf": []},
        {"anyOf": [], "allOf": []},
    ],
)
def test_finding_ids_entry_with_no_keywords_matches_nothing(constraints: dict) -> None:
    assert not _target_matched(
        _scoped_spec(**constraints), _output_with_finding("anything")
    )


def test_finding_ids_miss_message_names_the_scoping_constraints() -> None:
    grade_finding_ids = _import_from_scripts(
        "eval_graders.finding_ids", "grade_finding_ids"
    )
    spec = _scoped_spec(allOf=[["a"]], fields=["step_issues"], textFields=["issue"])
    (fail,) = grade_finding_ids(spec, {})
    assert fail.startswith(
        "expectedFindingIds: no finding matches 'target' (keywords []"
    )
    assert "allOf [['a']]" in fail
    assert "fields ['step_issues']" in fail
    assert "textFields ['issue']" in fail


def _entry_problems(entry: dict, finding_fields: list | None = None) -> list[str]:
    finding_id_problems = _import_from_scripts("eval_grade", "finding_id_problems")
    espec = {
        "findingFields": finding_fields or ["criteria_issues"],
        "expectedFindingIds": [entry],
    }
    return finding_id_problems("x", espec)


@pytest.mark.parametrize(
    ("entry", "expected_problem"),
    [
        (
            {"id": "t", "anyOf": ["x"], "textField": ["issue"]},
            "unknown keys ['textField']",
        ),
        ({"id": "t"}, "needs a non-empty anyOf or allOf"),
        ({"id": "t", "anyOf": [], "allOf": ["x"]}, "anyOf must be a non-empty list"),
        ({"id": "t", "anyOf": "x"}, "anyOf must be a non-empty list"),
        ({"id": "t", "anyOf": [[]]}, "anyOf must be a non-empty list"),
        ({"id": "t", "anyOf": [["x", 3]]}, "anyOf must be a non-empty list"),
        ({"id": "t", "anyOf": ["x"], "fields": []}, "fields must be a non-empty list"),
        (
            {"id": "t", "anyOf": ["x"], "textFields": "issue"},
            "textFields must be a non-empty list",
        ),
        (
            {"id": "t", "anyOf": ["x"], "severityAnyOf": [3]},
            "severityAnyOf must be a non-empty list",
        ),
        ({"id": "t", "allOf": "length"}, "allOf must be a non-empty list"),
        ({"id": "t", "allOf": [[]]}, "allOf must be a non-empty list"),
        (
            {"id": "t", "anyOf": ["x"], "fields": ["nope"]},
            "'nope', not in findingFields",
        ),
        ({"anyOf": ["x"]}, "needs a string id"),
        ({"id": 3, "anyOf": ["x"]}, "needs a string id"),
        ("just-a-string", "needs a string id"),
    ],
)
def test_corpus_validator_rejects_a_malformed_expected_finding_entry(
    entry: dict, expected_problem: str
) -> None:
    problems = _entry_problems(entry)
    assert len(problems) == 1 and expected_problem in problems[0], problems


def test_corpus_validator_accepts_a_scoped_expected_finding_entry() -> None:
    entry = {
        "id": "t",
        "fields": ["criteria_issues"],
        "textFields": ["issue"],
        "allOf": ["length", ["charset", "alphabet"]],
        "severityAnyOf": ["blocker"],
    }
    assert _entry_problems(entry) == []


def test_corpus_validator_accepts_alternative_keywords_in_any_of_as_the_grader_does() -> (
    None
):
    entry = {"id": "t", "anyOf": [["taken", "existing"], "duplicate"]}
    assert _entry_problems(entry) == []
    assert _target_matched(
        _scoped_spec(anyOf=entry["anyOf"]),
        _output_with_finding("name already existing"),
    )


def test_corpus_validator_resolves_fields_against_dict_form_finding_fields() -> None:
    entry = {"id": "t", "anyOf": ["x"], "fields": ["criteria_issues"]}
    finding_fields = [{"field": "criteria_issues", "where": {"severity": ["blocker"]}}]
    assert _entry_problems(entry, finding_fields) == []


def test_corpus_validator_rejects_a_non_list_expected_finding_ids() -> None:
    finding_id_problems = _import_from_scripts("eval_grade", "finding_id_problems")
    problems = finding_id_problems("x", {"expectedFindingIds": {"id": "t"}})
    assert problems == ["x.expectedFindingIds must be a list"]


def test_check_corpus_runs_the_finding_entry_validator(case: Path) -> None:
    spec = json.loads(EXPECTED_AR_DEMO)
    spec["agents"]["arch-review"] = {
        "grader": "finding_ids",
        "findingFields": ["criteria_issues"],
        "expectedFindingIds": [{"id": "t", "anyOf": ["x"], "textField": ["issue"]}],
    }
    (case / "expected" / "ar-demo.json").write_text(json.dumps(spec))
    res = _grade(
        case,
        "--check-corpus",
        "--expected-dir",
        str(case / "expected"),
        "--fixtures-dir",
        str(case / "fixtures"),
    )
    out = res.stdout + res.stderr
    assert res.returncode == 2, out
    assert "unknown keys ['textField']" in out


def test_validator_reports_one_problem_for_a_string_fields_value_not_one_per_character() -> (
    None
):
    problems = _entry_problems({"id": "x", "anyOf": ["a"], "fields": "criteria_issues"})
    assert len(problems) == 1


@pytest.mark.parametrize(
    "finding_fields",
    [
        [{"where": {"severity": ["blocker"]}}],
        [3],
        ["criteria_issues", {"field": 7}],
        [{"field": "x", "where": ["a"]}],
        [{"field": "x", "where": {"severity": "blocker"}}],
        "criteria_issues",
    ],
)
def test_validator_rejects_an_unreadable_finding_fields_value_with_one_problem(
    finding_fields,
) -> None:
    finding_id_problems = _import_from_scripts("eval_grade", "finding_id_problems")
    problems = finding_id_problems(
        "t", {"findingFields": finding_fields, "expectedFindingIds": []}
    )
    assert len(problems) == 1 and "findingFields" in problems[0]


def test_validator_checks_finding_fields_even_without_expected_finding_ids() -> None:
    finding_id_problems = _import_from_scripts("eval_grade", "finding_id_problems")
    problems = finding_id_problems("t", {"findingFields": [{"where": {}}]})
    assert len(problems) == 1 and "findingFields" in problems[0]
