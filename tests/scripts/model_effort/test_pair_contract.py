"""The pair key, plan file and harness-error record the live gate's scripts share."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from model_effort import pair_contract as pc


@pytest.mark.parametrize("stem,name", [("fx", "agent"), ("a-b", "c_d"), ("s", "")])
def test_pair_key_round_trips_through_split(stem: str, name: str) -> None:
    assert pc.split_pair_key(pc.pair_key(stem, name)) == (stem, name)


def test_split_pair_key_splits_on_the_first_separator_only() -> None:
    assert pc.split_pair_key("stem::a::b") == ("stem", "a::b")


def test_plan_written_by_build_plan_is_read_back_as_its_misses(tmp_path: Path) -> None:
    plan = pc.build_plan(
        hits=["s::b"], misses=["s::z", "s::a"], fingerprints={"s::a": "x"}
    )
    path = tmp_path / "plan.json"
    path.write_text(json.dumps(plan))
    assert pc.load_plan_misses(path) == {"s::a", "s::z"}
    assert plan["hits"] == ["s::b"]
    assert plan["misses"] == ["s::a", "s::z"]


@pytest.mark.parametrize(
    "text", ["not json", "[]", '{"hits": []}', '{"misses": "s::a"}', '{"misses": [1]}']
)
def test_load_plan_misses_rejects_a_malformed_plan(tmp_path: Path, text: str) -> None:
    path = tmp_path / "plan.json"
    path.write_text(text)
    with pytest.raises(pc.PlanError, match="cannot read plan"):
        pc.load_plan_misses(path)


def test_load_plan_misses_rejects_a_missing_file(tmp_path: Path) -> None:
    with pytest.raises(pc.PlanError):
        pc.load_plan_misses(tmp_path / "absent.json")


def test_harness_error_record_is_read_back_by_the_grader_parser() -> None:
    record = pc.harness_error_record(pc.CLASS_TIMEOUT, None)
    assert record == {pc.HARNESS_ERROR_KEY: {"class": "timeout", "detail": ""}}
    assert pc.parse_harness_error(record) == ("timeout", "")


def test_parse_harness_error_maps_an_unlisted_class_to_unknown() -> None:
    record = {pc.HARNESS_ERROR_KEY: {"class": "mystery", "detail": "a\nb"}}
    assert pc.parse_harness_error(record) == (pc.UNKNOWN_ERROR_CLASS, "a b")


def test_parse_harness_error_ignores_real_output() -> None:
    assert pc.parse_harness_error({"findings": []}) is None
    assert pc.parse_harness_error("text") is None
