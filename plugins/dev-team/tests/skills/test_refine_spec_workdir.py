"""Tests for skills/refine-spec/scripts/workdir.py.

Covers the sources-manifest round trip and its one-line refusals, panel result
files read by panelist name, missing or malformed work-directory JSON files,
and a missing merges.json reading as no consolidation decisions.
"""

from __future__ import annotations

import copy
import json
import sys

import pytest

from _repo_root import REPO_ROOT

sys.path.insert(
    0,
    str(REPO_ROOT / "plugins" / "dev-team" / "skills" / "refine-spec" / "scripts"),
)

import workdir
from workdir import WorkDirError


def _manifest() -> dict:
    return {
        "slug_hint": "export",
        "rerun": "/refine-spec specs/export.md",
        "sources": [
            {
                "id": "S1",
                "kind": "file",
                "label": "specs/export.md",
                "text_path": "sources/S1.txt",
                "load": "none",
            }
        ],
    }


def _write_raw(work_dir, name: str, text: str) -> None:
    (work_dir / name).parent.mkdir(parents=True, exist_ok=True)
    (work_dir / name).write_text(text, encoding="utf-8")


def test_sources_manifest_round_trips_with_its_text(tmp_path):
    manifest = _manifest()
    workdir.write_sources(tmp_path, manifest, {"S1": "Orders ship within 2 days"})

    read_back = workdir.load_sources(tmp_path)

    assert read_back == manifest
    assert (
        workdir.source_text(tmp_path, read_back["sources"][0])
        == "Orders ship within 2 days"
    )


def test_write_refuses_a_manifest_that_reading_would_refuse(tmp_path):
    manifest = _manifest()
    del manifest["rerun"]

    with pytest.raises(WorkDirError, match="missing rerun"):
        workdir.write_sources(tmp_path, manifest, {})

    assert not (tmp_path / "sources.json").exists()


def _without_rerun(m):
    del m["rerun"]


def _no_sources(m):
    m["sources"] = []


def _set_source(**fields):
    def apply(m):
        m["sources"][0].update(fields)

    return apply


def _add_s3(m):
    second = copy.deepcopy(m["sources"][0])
    second.update(id="S3", text_path="sources/S3.txt")
    m["sources"].append(second)


@pytest.mark.parametrize(
    ("mutate", "reason"),
    [
        (_without_rerun, "missing rerun"),
        (_no_sources, "no sources"),
        (_set_source(id="s1"), "source id s1 is not S<n>"),
        (_add_s3, "source ids must run S1, S2, ..."),
        (_set_source(kind="url"), "unknown kind url"),
        (_set_source(load="ocr"), "unknown load ocr"),
        (_set_source(text_path="../x.txt"), "text path leaves the work directory"),
        (_set_source(text_path="/etc/hosts"), "text path leaves the work directory"),
    ],
)
def test_malformed_manifest_is_refused_with_a_one_line_reason(tmp_path, mutate, reason):
    manifest = _manifest()
    mutate(manifest)
    _write_raw(tmp_path, "sources.json", json.dumps(manifest))

    with pytest.raises(WorkDirError) as caught:
        workdir.load_sources(tmp_path)

    message = str(caught.value)
    assert "\n" not in message
    assert "sources.json" in message
    assert str(tmp_path) in message
    assert reason in message


def test_manifest_that_is_not_json_is_refused_without_a_position(tmp_path):
    _write_raw(tmp_path, "sources.json", '{"slug_hint": ')

    with pytest.raises(WorkDirError) as caught:
        workdir.load_sources(tmp_path)

    message = str(caught.value)
    assert "sources.json" in message
    assert "not valid JSON" in message
    assert "line" not in message
    assert "column" not in message


def test_missing_manifest_is_refused(tmp_path):
    with pytest.raises(WorkDirError, match="sources.json.*is missing"):
        workdir.load_sources(tmp_path)


def test_source_text_is_none_until_its_loading_step_writes_it(tmp_path):
    manifest = _manifest()
    workdir.write_sources(tmp_path, manifest, {})
    source = workdir.load_sources(tmp_path)["sources"][0]

    assert workdir.source_text(tmp_path, source) is None

    workdir.write_source_text(tmp_path, source, "later")

    assert workdir.source_text(tmp_path, source) == "later"


def test_panel_files_are_read_by_panelist_name(tmp_path):
    _write_raw(tmp_path, "panel/plan-review-ux.skip", "no user-facing surface")
    _write_raw(tmp_path, "panel/gherkin-quality-critic-1.out", "{}")
    _write_raw(tmp_path, "panel/gherkin-quality-critic-2.err", "timeout")
    _write_raw(tmp_path, "panel/security-engineer.trigger", "stores the password\n")
    _write_raw(tmp_path, "panel/notes.md", "ignored")

    panel = workdir.read_panel(tmp_path)

    assert panel["plan-review-ux"]["skip"] == "no user-facing surface"
    assert panel["gherkin-quality-critic-1"]["output"] == "{}"
    assert panel["gherkin-quality-critic-2"]["error"] == "timeout"
    assert panel["security-engineer"]["trigger"] == "stores the password"
    assert panel["plan-review-ux"]["output"] is None
    assert "notes" not in panel


def test_panel_without_a_directory_is_empty(tmp_path):
    assert workdir.read_panel(tmp_path) == {}


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("validated.json", "{not json"),
        ("validated.json", ""),
        ("merges.json", "[]"),
    ],
)
def test_malformed_json_file_is_refused_naming_file_and_work_dir(tmp_path, name, text):
    _write_raw(tmp_path, name, text)

    with pytest.raises(WorkDirError) as caught:
        workdir.load_json(tmp_path, name)

    message = str(caught.value)
    assert "\n" not in message
    assert name in message
    assert str(tmp_path) in message


def test_empty_file_is_malformed_not_missing(tmp_path):
    _write_raw(tmp_path, "validated.json", "")

    with pytest.raises(WorkDirError, match="not valid JSON"):
        workdir.load_json(tmp_path, "validated.json")


@pytest.mark.parametrize("name", ["validated.json", "worktree.json"])
def test_missing_json_file_is_refused_naming_file_and_work_dir(tmp_path, name):
    with pytest.raises(WorkDirError) as caught:
        workdir.load_json(tmp_path, name)

    message = str(caught.value)
    assert name in message
    assert str(tmp_path) in message
    assert "is missing" in message


def test_missing_merges_file_means_no_decisions(tmp_path):
    result = workdir.load_json(tmp_path, "merges.json")

    assert result == {"merges": [], "kept_separate": [], "completions": []}


def test_merges_file_with_a_non_list_decision_set_is_refused(tmp_path):
    _write_raw(tmp_path, "merges.json", json.dumps({"merges": {"a": 1}}))

    with pytest.raises(WorkDirError, match="merges must be a JSON list"):
        workdir.load_json(tmp_path, "merges.json")


def test_json_round_trips_through_the_contract(tmp_path):
    value = {"changed": ["a.md"], "agent_memory": []}

    workdir.write_json(tmp_path, "worktree.json", value)

    assert workdir.load_json(tmp_path, "worktree.json") == value


def test_unknown_json_name_is_a_programming_error(tmp_path):
    with pytest.raises(ValueError):
        workdir.load_json(tmp_path, "other.json")
    with pytest.raises(ValueError):
        workdir.write_json(tmp_path, "other.json", {})
