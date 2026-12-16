"""vet's run recorder and engine comparison for paired real-work reviews."""

from __future__ import annotations

import json
import subprocess
import sys

from _repo_root import REPO_ROOT

VET_SCRIPTS = REPO_ROOT / "plugins" / "vet" / "scripts"
if str(VET_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(VET_SCRIPTS))
import compare_engines as ce
import record_run as rr

VET_RESULT = {
    "status": "warn",
    "reviewers": [
        {"partition": "changed-code", "status": "warn", "summary": ""},
        {"partition": "system", "status": "skip", "summary": ""},
    ],
    "issues": [
        {
            "lens": "correctness-review",
            "severity": "warning",
            "file": "src/a.py",
            "line": 10,
            "message": "secret text",
        },
    ],
}
CODE_REVIEW_RESULT = {
    "overall": "fail",
    "agents": [
        {
            "agentName": "correctness-review",
            "status": "fail",
            "issues": [
                {"severity": "error", "file": "src/a.py", "line": 12, "message": "m"},
                {"severity": "warning", "file": "src/b.py", "line": 1, "message": "m"},
            ],
        },
        {"agentName": "doc-review", "status": "skip", "issues": []},
    ],
}


def _git(root, *args):
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


def _repo(tmp_path):
    _git(tmp_path, "init", "-q", "-b", "main")
    _git(
        tmp_path,
        "-c",
        "user.email=t@t",
        "-c",
        "user.name=t",
        "commit",
        "-q",
        "--allow-empty",
        "-m",
        "base",
    )
    return tmp_path


def _run(engine, role, findings, head="h1", base="b1", ts="2026-12-15T00:00:00Z"):
    return {
        "ts": ts,
        "engine": engine,
        "role": role,
        "head": head,
        "base": base,
        "findings": findings,
    }


def _f(key, line, severity="warning"):
    return {"file_key": key, "line": line, "severity": severity, "lens": "x"}


def test_vet_row_names_dispatched_vetters_and_drops_text():
    row = rr.build_row("vet", "gate", VET_RESULT, "h", "b")
    assert row["agents"] == ["vet:changed-code-vetter"]
    assert row["status"] == "warn"
    assert row["findings"] == [
        {
            "file_key": rr.file_key("src/a.py"),
            "line": 10,
            "severity": "warning",
            "lens": "correctness-review",
        }
    ]
    assert "src/a.py" not in json.dumps(row)
    assert "secret text" not in json.dumps(row)


def test_code_review_row_tags_findings_with_their_agent():
    row = rr.build_row("code-review", "shadow", CODE_REVIEW_RESULT, "h", "b")
    assert row["agents"] == ["correctness-review"]
    assert row["status"] == "fail"
    assert [f["lens"] for f in row["findings"]] == ["correctness-review"] * 2


def test_record_run_appends_a_row_keyed_by_head_and_merge_base(tmp_path):
    root = _repo(tmp_path)
    result = root / "vet.json"
    result.write_text("prose before " + json.dumps(VET_RESULT))
    assert (
        rr.main(
            [
                "--engine",
                "vet",
                "--role",
                "gate",
                "--result",
                str(result),
                "--base",
                "main",
                "--root",
                str(root),
            ]
        )
        == 0
    )
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    rows = ce.read_jsonl(root / rr.STREAM)
    assert [(r["engine"], r["head"], r["base"]) for r in rows] == [("vet", head, head)]


def test_record_run_writes_nothing_for_an_unparsable_result(tmp_path):
    root = _repo(tmp_path)
    result = root / "vet.json"
    result.write_text("no json here")
    assert (
        rr.main(
            [
                "--engine",
                "vet",
                "--role",
                "gate",
                "--result",
                str(result),
                "--base",
                "main",
                "--root",
                str(root),
            ]
        )
        == 2
    )
    assert not (root / rr.STREAM).exists()


def test_only_diffs_both_engines_ran_on_are_paired_latest_run_wins():
    runs = [
        _run("vet", "gate", [_f("a", 1)]),
        _run("vet", "gate", [_f("a", 1), _f("b", 5)], ts="2026-12-15T01:00:00Z"),
        _run("code-review", "shadow", [_f("a", 3)]),
        _run("vet", "gate", [_f("c", 1)], head="h2"),
    ]
    pairs = ce.pair_runs(runs)
    assert len(pairs) == 1
    assert len(pairs[0][0]["findings"]) == 2


def test_findings_match_once_within_the_line_tolerance():
    vet = [_f("a", 10), _f("a", 11), _f("b", 1)]
    code_review = [_f("a", 13), _f("b", 1 + ce.LINE_TOLERANCE + 1)]
    assert ce.match_findings(vet, code_review) == 1


def test_report_counts_overlap_and_unique_findings():
    runs = [
        _run("vet", "gate", [_f("a", 10), _f("b", 1, "error")]),
        _run("code-review", "shadow", [_f("a", 12), _f("c", 1), _f("d", 1)]),
    ]
    report = ce.compare(runs)
    assert report["pairs"] == 1
    assert report["overlap"] == 1
    assert report["engines"]["vet"]["unique"] == 1
    assert report["engines"]["code-review"]["unique"] == 2
    assert report["engines"]["vet"]["bySeverity"]["error"] == 1


def test_reviewer_cost_uses_each_transcripts_latest_row_per_engine():
    cost_rows = [
        {
            "timestamp": "1",
            "transcript": "t1",
            "by_agent_type": {"vet:changed-code-vetter": {"cost_usd": 1.0}},
        },
        {
            "timestamp": "2",
            "transcript": "t1",
            "by_agent_type": {
                "vet:changed-code-vetter": {"cost_usd": 2.0},
                "dev-team:security-review": {"cost_usd": 3.0},
                "main": {"cost_usd": 9.0},
            },
        },
        {
            "timestamp": "1",
            "transcript": "t2",
            "by_agent_type": {"correctness-review": {"cost_usd": 1.0}},
        },
    ]
    runs = [
        _run("vet", "gate", []),
        _run("vet", "gate", [], head="h2"),
        _run("code-review", "shadow", []),
    ]
    engines = ce.compare(runs, cost_rows)["engines"]
    assert engines["vet"]["reviewerCostPerRun"] == 1.0
    assert engines["code-review"]["reviewerCostPerRun"] == 4.0


def test_card_group_reviewers_count_as_their_partitions_vetter():
    result = {
        "status": "pass",
        "reviewers": [
            {"partition": "changed-code-1", "status": "pass"},
            {"partition": "changed-code-2", "status": "pass"},
            {"partition": "system", "status": "pass"},
        ],
        "issues": [],
    }
    row = rr.build_row("vet", "gate", result, "h", "b")
    assert row["agents"] == ["vet:changed-code-vetter", "vet:system-vetter"]
