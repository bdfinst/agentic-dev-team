"""Skill descriptions fit the listing budget; docs name no missing .sh script."""

from __future__ import annotations

import sys

from _repo_root import REPO_ROOT

sys.path.insert(
    0,
    str(REPO_ROOT / "plugins" / "dev-team" / "skills" / "code-review" / "scripts"),
)

import repo_invariants


def _plugin(monkeypatch, tmp_path):
    monkeypatch.setattr(repo_invariants, "_PLUGIN_ROOT", tmp_path)
    monkeypatch.setattr(repo_invariants, "_REPO_ROOT", tmp_path)


def _skill(tmp_path, name, desc):
    d = tmp_path / "skills" / name
    d.mkdir(parents=True)
    (d / "SKILL.md").write_text(f"---\nname: {name}\ndescription: >-\n  {desc}\n---\nbody\n")


def test_overlong_description_is_flagged(monkeypatch, tmp_path):
    _plugin(monkeypatch, tmp_path)
    _skill(tmp_path, "long", "x" * 400)
    _skill(tmp_path, "short", "fine")
    found = repo_invariants.check_skill_descriptions_fit_listing_budget()
    assert [f["file"].endswith("long/SKILL.md") for f in found] == [True]


def _quoted_skill(tmp_path, name, quoted, extra=""):
    d = tmp_path / "skills" / name
    d.mkdir(parents=True)
    (d / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {quoted}\n{extra}---\nbody\n")


def test_quoted_description_is_unquoted_and_counted_by_its_real_length(monkeypatch, tmp_path):
    _plugin(monkeypatch, tmp_path)
    _quoted_skill(tmp_path, "q", '"say \\"hi\\" ' + "x" * 400 + '"')
    found = repo_invariants.check_skill_descriptions_fit_listing_budget()
    assert len(found) == 1 and "q/SKILL.md" in found[0]["file"]
    assert repo_invariants._skill_description(
        '---\ndescription: "say \\"hi\\""\n---\n'
    ) == 'say "hi"'
    assert repo_invariants._skill_description("---\ndescription: 'it''s'\n---\n") == "it's"


def test_block_scalar_indicator_is_not_part_of_the_description():
    text = "---\nname: a\ndescription: >-\n  - starts with a dash\n  second\n---\n"
    assert repo_invariants._skill_description(text) == "- starts with a dash second"


def test_project_init_keeps_its_override_but_others_do_not(monkeypatch, tmp_path):
    _plugin(monkeypatch, tmp_path)
    _skill(tmp_path, "project-init", "x" * 1300)
    _skill(tmp_path, "other", "x" * 1300)
    found = repo_invariants.check_skill_descriptions_fit_listing_budget()
    assert [f["file"].endswith("other/SKILL.md") for f in found if "SKILL.md" in f["file"]] == [True]


def test_user_only_skill_does_not_count_toward_the_total(monkeypatch, tmp_path):
    _plugin(monkeypatch, tmp_path)
    monkeypatch.setattr(repo_invariants, "SKILL_DESCRIPTION_TOTAL_MAX_CHARS", 10)
    _quoted_skill(tmp_path, "a", '"' + "x" * 8 + '"')
    _quoted_skill(tmp_path, "b", '"' + "y" * 8 + '"', "disable-model-invocation: true\n")
    assert repo_invariants.check_skill_descriptions_fit_listing_budget() == []


def test_total_over_budget_is_flagged(monkeypatch, tmp_path):
    _plugin(monkeypatch, tmp_path)
    monkeypatch.setattr(repo_invariants, "SKILL_DESCRIPTION_TOTAL_MAX_CHARS", 10)
    _skill(tmp_path, "a", "x" * 8)
    _skill(tmp_path, "b", "y" * 8)
    assert len(repo_invariants.check_skill_descriptions_fit_listing_budget()) == 1


def test_dangling_sh_ref_is_flagged_and_real_one_is_not(monkeypatch, tmp_path):
    _plugin(monkeypatch, tmp_path)
    (tmp_path / "knowledge").mkdir()
    (tmp_path / "hooks").mkdir()
    (tmp_path / "hooks" / "py.sh").write_text("#!/bin/sh\n")
    (tmp_path / "knowledge" / "k.md").write_text("run `plan-waves.sh` and `hooks/py.sh`\n")
    found = repo_invariants.check_no_dangling_sh_script_refs()
    assert len(found) == 1 and "plan-waves.sh" in found[0]["message"]
