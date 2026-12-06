"""Tests for skills/refine-spec/scripts/workdir.py.

Covers the sources-manifest round trip and its one-line refusals, panel result
files read by panelist name, missing or malformed work-directory JSON files,
a missing merges.json reading as no consolidation decisions, and the guards
that keep source text paths inside the work directory.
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


@pytest.mark.parametrize(
    ("kind", "load"),
    [("inline", "none"), ("file", "pdf"), ("issue", "issue")],
)
def test_every_allowed_kind_and_load_is_accepted(tmp_path, kind, load):
    manifest = _manifest()
    manifest["sources"][0].update(kind=kind, load=load)

    workdir.write_sources(tmp_path, manifest, {})

    assert workdir.load_sources(tmp_path) == manifest


def test_text_is_stored_as_utf_8(tmp_path):
    text = "café — 2 días"
    manifest = _manifest()
    workdir.write_sources(tmp_path, manifest, {"S1": text})
    workdir.write_json(tmp_path, "validated.json", {"note": text})

    assert (tmp_path / "sources" / "S1.txt").read_bytes() == text.encode("utf-8")
    assert text.encode("utf-8") in (tmp_path / "validated.json").read_bytes()
    assert workdir.source_text(tmp_path, manifest["sources"][0]) == text


def test_write_refuses_a_manifest_that_reading_would_refuse(tmp_path):
    manifest = _manifest()
    del manifest["rerun"]

    with pytest.raises(WorkDirError, match="missing rerun"):
        workdir.write_sources(tmp_path, manifest, {})

    assert not (tmp_path / "sources.json").exists()


def test_write_refuses_text_for_a_source_the_manifest_does_not_list(tmp_path):
    with pytest.raises(WorkDirError, match="unknown source S2"):
        workdir.write_sources(tmp_path, _manifest(), {"S1": "a", "S2": "b"})

    assert not (tmp_path / "sources" / "S1.txt").exists()
    assert not (tmp_path / "sources.json").exists()


def _without_rerun(manifest):
    del manifest["rerun"]


def _without_slug_hint(manifest):
    del manifest["slug_hint"]


def _whitespace_rerun(manifest):
    manifest["rerun"] = "  "


def _no_sources(manifest):
    manifest["sources"] = []


def _set_source(**fields):
    def apply(manifest):
        manifest["sources"][0].update(fields)

    return apply


def _add_s3(manifest):
    second = copy.deepcopy(manifest["sources"][0])
    second.update(id="S3", text_path="sources/S3.txt")
    manifest["sources"].append(second)


def _source_without_label(manifest):
    del manifest["sources"][0]["label"]


def _source_not_an_object(manifest):
    manifest["sources"] = ["S1"]


_ESCAPES = "text path leaves the work directory"


@pytest.mark.parametrize(
    ("mutate", "reason"),
    [
        (_without_rerun, "missing rerun"),
        (_whitespace_rerun, "missing rerun"),
        (_without_slug_hint, "missing slug_hint"),
        (_no_sources, "no sources"),
        (_source_not_an_object, "source must be a JSON object"),
        (_source_without_label, "source S1 has no label"),
        (_set_source(id="s1"), "source id s1 is not S<n>"),
        (_set_source(id="S1\n"), "is not S<n>"),
        (_set_source(id="S0"), "source id S0 is not S<n>"),
        (_add_s3, "source ids must run S1, S2, ..."),
        (_set_source(kind="url"), "unknown kind url"),
        (_set_source(load="ocr"), "unknown load ocr"),
        (_set_source(text_path="../x.txt"), _ESCAPES),
        (_set_source(text_path="/etc/hosts"), _ESCAPES),
        (_set_source(text_path="sources\\S1.txt"), _ESCAPES),
        (_set_source(text_path="C:/x.txt"), _ESCAPES),
        (_set_source(text_path="C:x.txt"), _ESCAPES),
        (_set_source(text_path="sources/../sources.json"), _ESCAPES),
        (_set_source(text_path="validated.json"), "text path must be sources/S1.txt"),
        (_set_source(text_path="sources/S2.txt"), "text path must be sources/S1.txt"),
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


def test_manifest_that_is_not_a_json_object_is_refused(tmp_path):
    _write_raw(tmp_path, "sources.json", "[]")

    with pytest.raises(WorkDirError, match="must be a JSON object"):
        workdir.load_sources(tmp_path)


def test_manifest_that_is_not_json_is_refused_without_a_position(tmp_path):
    _write_raw(tmp_path, "sources.json", '{"slug_hint": ')

    with pytest.raises(WorkDirError) as caught:
        workdir.load_sources(tmp_path)

    assert str(caught.value) == (
        f"sources.json in work directory {tmp_path}: not valid JSON"
    )


def test_missing_manifest_is_refused(tmp_path):
    with pytest.raises(WorkDirError, match=r"sources\.json.*is missing"):
        workdir.load_sources(tmp_path)


def test_source_text_is_none_until_its_loading_step_writes_it(tmp_path):
    workdir.write_sources(tmp_path, _manifest(), {})
    source = workdir.load_sources(tmp_path)["sources"][0]

    assert workdir.source_text(tmp_path, source) is None

    workdir.write_source_text(tmp_path, source, "later")

    assert workdir.source_text(tmp_path, source) == "later"


@pytest.mark.parametrize("text_path", ["../x.txt", "C:/x.txt", "validated.json"])
def test_source_text_access_refuses_a_path_outside_its_slot(tmp_path, text_path):
    work_dir = tmp_path / "work"
    work_dir.mkdir()
    source = {"id": "S1", "text_path": text_path}

    with pytest.raises(WorkDirError, match="text path"):
        workdir.write_source_text(work_dir, source, "x")
    with pytest.raises(WorkDirError, match="text path"):
        workdir.source_text(work_dir, source)

    assert list(work_dir.iterdir()) == []
    assert list(tmp_path.iterdir()) == [work_dir]


def test_panel_files_are_read_by_panelist_name(tmp_path):
    _write_raw(tmp_path, "panel/plan-review-ux.skip", "no user-facing surface")
    _write_raw(tmp_path, "panel/gherkin-quality-critic-1.out", "{}")
    _write_raw(tmp_path, "panel/gherkin-quality-critic-2.err", "timeout")
    _write_raw(tmp_path, "panel/security-engineer.trigger", "stores the password\n")

    panel = workdir.read_panel(tmp_path)

    assert panel["plan-review-ux"]["skip"] == "no user-facing surface"
    assert panel["gherkin-quality-critic-1"]["output"] == "{}"
    assert panel["gherkin-quality-critic-2"]["error"] == "timeout"
    assert panel["security-engineer"]["trigger"] == "stores the password"


def test_panel_entry_holds_every_file_of_its_panelist(tmp_path):
    _write_raw(tmp_path, "panel/x.out", "  raw\n")
    _write_raw(tmp_path, "panel/x.err", "  boom\n")

    assert workdir.read_panel(tmp_path) == {
        "x": {"output": "  raw\n", "error": "boom", "skip": None, "trigger": None}
    }


def test_panel_ignores_files_with_another_extension(tmp_path):
    _write_raw(tmp_path, "panel/notes.md", "ignored")
    _write_raw(tmp_path, "panel/x.out", "{}")

    assert list(workdir.read_panel(tmp_path)) == ["x"]


def test_panel_without_a_directory_is_empty(tmp_path):
    assert workdir.read_panel(tmp_path) == {}


@pytest.mark.parametrize(
    ("name", "text", "reason"),
    [
        ("validated.json", "{not json", "not valid JSON"),
        ("validated.json", "", "not valid JSON"),
        ("worktree.json", "[]", "holds a JSON list instead of an object"),
        ("merges.json", "[]", "holds a JSON list instead of an object"),
        ("merges.json", '{"extra": []}', "unknown key extra"),
        ("merges.json", '{"merges": {}}', "merges must be a JSON list"),
        ("merges.json", '{"kept_separate": 1}', "kept_separate must be a JSON list"),
        ("merges.json", '{"completions": "x"}', "completions must be a JSON list"),
    ],
)
def test_malformed_json_file_is_refused_naming_file_and_work_dir(
    tmp_path, name, text, reason
):
    _write_raw(tmp_path, name, text)

    with pytest.raises(WorkDirError) as caught:
        workdir.load_json(tmp_path, name)

    message = str(caught.value)
    assert "\n" not in message
    assert name in message
    assert str(tmp_path) in message
    assert reason in message


def test_file_that_is_not_utf_8_is_refused_in_one_line(tmp_path):
    (tmp_path / "validated.json").write_bytes(b"\xff\xfe")

    with pytest.raises(WorkDirError) as caught:
        workdir.load_json(tmp_path, "validated.json")

    message = str(caught.value)
    assert "\n" not in message
    assert "validated.json" in message
    assert str(tmp_path) in message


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


def test_missing_merges_default_is_a_fresh_copy_each_time(tmp_path):
    workdir.load_json(tmp_path, "merges.json")["merges"].append("x")

    assert workdir.load_json(tmp_path, "merges.json")["merges"] == []


def test_merges_file_fills_absent_decision_lists(tmp_path):
    _write_raw(tmp_path, "merges.json", '{"merges": [{"merged_from": ["F1", "F2"]}]}')

    assert workdir.load_json(tmp_path, "merges.json") == {
        "merges": [{"merged_from": ["F1", "F2"]}],
        "kept_separate": [],
        "completions": [],
    }


def test_write_refuses_a_merges_file_that_reading_would_refuse(tmp_path):
    with pytest.raises(WorkDirError, match="merges must be a JSON list"):
        workdir.write_json(tmp_path, "merges.json", {"merges": {}})

    assert not (tmp_path / "merges.json").exists()


def test_write_refuses_a_value_that_is_not_an_object(tmp_path):
    with pytest.raises(WorkDirError, match="instead of an object"):
        workdir.write_json(tmp_path, "worktree.json", ["a.md"])  # type: ignore[arg-type]

    assert not (tmp_path / "worktree.json").exists()


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("worktree.json", {"changed": ["a.md"], "agent_memory": []}),
        ("validated.json", {"accepted": [], "rejected": [], "panel": {}}),
        ("merges.json", {"merges": [], "kept_separate": [], "completions": []}),
    ],
)
def test_json_round_trips_through_the_contract(tmp_path, name, value):
    workdir.write_json(tmp_path, name, value)

    assert workdir.load_json(tmp_path, name) == value


@pytest.mark.parametrize("call", [workdir.load_json, workdir.write_json])
def test_unknown_json_name_is_a_programming_error(tmp_path, call):
    args = (tmp_path, "other.json") + (({},) if call is workdir.write_json else ())

    with pytest.raises(ValueError, match="is not a work-directory JSON file"):
        call(*args)
