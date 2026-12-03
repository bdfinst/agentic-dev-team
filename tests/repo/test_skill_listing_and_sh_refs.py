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
    monkeypatch.setattr(repo_invariants, "SKILL_DESCRIPTION_MIN_CHARS", 0)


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
    _skill(tmp_path, "project-init", "x" * 600)
    _skill(tmp_path, "other", "x" * 600)
    found = repo_invariants.check_skill_descriptions_fit_listing_budget()
    assert [f["file"].endswith("other/SKILL.md") for f in found if "SKILL.md" in f["file"]] == [True]


def test_user_only_skill_does_not_count_toward_the_total(monkeypatch, tmp_path):
    _plugin(monkeypatch, tmp_path)
    monkeypatch.setattr(repo_invariants, "SKILL_DESCRIPTION_TOTAL_MAX_CHARS", 8 + 1 + repo_invariants.SKILL_LISTING_ENTRY_OVERHEAD_CHARS)
    _quoted_skill(tmp_path, "a", '"' + "x" * 8 + '"')
    _quoted_skill(tmp_path, "b", '"' + "y" * 8 + '"', "disable-model-invocation: true\n")
    assert repo_invariants.check_skill_descriptions_fit_listing_budget() == []


def test_total_over_budget_is_flagged(monkeypatch, tmp_path):
    _plugin(monkeypatch, tmp_path)
    monkeypatch.setattr(repo_invariants, "SKILL_DESCRIPTION_TOTAL_MAX_CHARS", 10)
    _skill(tmp_path, "a", "x" * 8)
    _skill(tmp_path, "b", "y" * 8)
    assert len(repo_invariants.check_skill_descriptions_fit_listing_budget()) == 1


def test_unsupported_quoted_forms_are_rejected_not_miscounted(monkeypatch, tmp_path):
    _plugin(monkeypatch, tmp_path)
    for bad in ('"a\\nb"', '"caf\\u00e9"'):
        _quoted_skill(tmp_path, "esc", bad)
        found = repo_invariants.check_skill_descriptions_fit_listing_budget()
        assert len(found) == 1 and "cannot be measured" in found[0]["message"]
        (tmp_path / "skills" / "esc" / "SKILL.md").unlink()
        (tmp_path / "skills" / "esc").rmdir()
    d = tmp_path / "skills" / "multi"
    d.mkdir(parents=True)
    (d / "SKILL.md").write_text('---\nname: multi\ndescription: "one\n  two"\n---\n')
    found = repo_invariants.check_skill_descriptions_fit_listing_budget()
    assert len(found) == 1 and "cannot be measured" in found[0]["message"]


def test_entry_overhead_counts_toward_the_total(monkeypatch, tmp_path):
    _plugin(monkeypatch, tmp_path)
    _quoted_skill(tmp_path, "abc", '"xx"')
    overhead = len("abc") + repo_invariants.SKILL_LISTING_ENTRY_OVERHEAD_CHARS
    monkeypatch.setattr(repo_invariants, "SKILL_DESCRIPTION_TOTAL_MAX_CHARS", 2 + overhead)
    assert repo_invariants.check_skill_descriptions_fit_listing_budget() == []
    monkeypatch.setattr(repo_invariants, "SKILL_DESCRIPTION_TOTAL_MAX_CHARS", 1 + overhead)
    assert len(repo_invariants.check_skill_descriptions_fit_listing_budget()) == 1


def test_budget_sits_below_the_largest_size_known_to_display():
    assert (
        repo_invariants.SKILL_DESCRIPTION_TOTAL_MAX_CHARS
        <= 0.95 * repo_invariants.SKILL_LISTING_KNOWN_DISPLAYED_CHARS + 1
    )


def _dispatcher(tmp_path, target_flag, body):
    for name, extra, text in (
        ("target", target_flag, "x"),
        ("caller", "", body),
    ):
        d = tmp_path / "skills" / name
        d.mkdir(parents=True, exist_ok=True)
        (d / "SKILL.md").write_text(
            f"---\nname: {name}\ndescription: d\n{extra}---\n{text}\n"
        )


def test_dispatching_a_disabled_skill_is_flagged(monkeypatch, tmp_path):
    _plugin(monkeypatch, tmp_path)
    _dispatcher(tmp_path, "disable-model-invocation: true\n", "Invoke `/target` on yes.")
    found = repo_invariants.check_disabled_skills_are_not_dispatched()
    assert [f["file"].endswith("caller/SKILL.md") for f in found] == [True]


def test_skill_grant_of_a_disabled_skill_is_flagged_but_a_prefix_name_is_not(monkeypatch, tmp_path):
    _plugin(monkeypatch, tmp_path)
    _dispatcher(tmp_path, "disable-model-invocation: true\n", "allowed: Skill(target *)")
    assert len(repo_invariants.check_disabled_skills_are_not_dispatched()) == 1
    _dispatcher(tmp_path, "disable-model-invocation: true\n", "allowed: Skill(target-agent *)")
    assert repo_invariants.check_disabled_skills_are_not_dispatched() == []


def test_dispatching_an_enabled_skill_is_fine(monkeypatch, tmp_path):
    _plugin(monkeypatch, tmp_path)
    _dispatcher(tmp_path, "", "Invoke `/target` on yes.")
    assert repo_invariants.check_disabled_skills_are_not_dispatched() == []


def test_mentioning_a_disabled_skill_as_advice_is_fine(monkeypatch, tmp_path):
    _plugin(monkeypatch, tmp_path)
    _dispatcher(tmp_path, "disable-model-invocation: true\n", "See `/target` for details.")
    assert repo_invariants.check_disabled_skills_are_not_dispatched() == []


def test_sh_ref_resolves_against_repo_scripts_dir_only(monkeypatch, tmp_path):
    plugin = tmp_path / "plugin"
    (plugin / "knowledge").mkdir(parents=True)
    monkeypatch.setattr(repo_invariants, "_PLUGIN_ROOT", plugin)
    monkeypatch.setattr(repo_invariants, "_REPO_ROOT", tmp_path)
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "real.sh").write_text("#!/bin/sh\n")
    (tmp_path / "other").mkdir()
    (tmp_path / "other" / "elsewhere.sh").write_text("#!/bin/sh\n")  # neither plugin nor scripts/
    (plugin / "knowledge" / "k.md").write_text("`real.sh` and `elsewhere.sh`\n")
    found = repo_invariants.check_no_dangling_sh_script_refs()
    assert [("elsewhere.sh" in f["message"]) for f in found] == [True]


def test_dangling_sh_ref_is_flagged_and_real_one_is_not(monkeypatch, tmp_path):
    _plugin(monkeypatch, tmp_path)
    (tmp_path / "knowledge").mkdir()
    (tmp_path / "hooks").mkdir()
    (tmp_path / "hooks" / "py.sh").write_text("#!/bin/sh\n")
    (tmp_path / "knowledge" / "k.md").write_text("run `plan-waves.sh` and `hooks/py.sh`\n")
    found = repo_invariants.check_no_dangling_sh_script_refs()
    assert len(found) == 1 and "plan-waves.sh" in found[0]["message"]


def test_cap_exempt_skill_skips_the_cap_but_counts_in_the_total(monkeypatch, tmp_path):
    _plugin(monkeypatch, tmp_path)
    monkeypatch.setattr(repo_invariants, "SKILL_DESCRIPTION_CAP_EXEMPT", frozenset({"gone"}))
    monkeypatch.setattr(repo_invariants, "SKILL_LISTING_TEMPORARY_AUTOSHIP_ALLOWANCE_CHARS", 0)
    _skill(tmp_path, "gone", "x" * 2000)
    found = repo_invariants.check_skill_descriptions_fit_listing_budget()
    assert found == []  # over the cap, but the cap does not apply to it
    monkeypatch.setattr(repo_invariants, "SKILL_DESCRIPTION_TOTAL_MAX_CHARS", 100)
    found = repo_invariants.check_skill_descriptions_fit_listing_budget()
    assert len(found) == 1 and "entries total" in found[0]["message"]


def test_a_too_short_or_cut_off_description_is_flagged(monkeypatch, tmp_path):
    _plugin(monkeypatch, tmp_path)
    monkeypatch.setattr(repo_invariants, "SKILL_DESCRIPTION_MIN_CHARS", 40)
    _skill(tmp_path, "thin", "Standalone worker.")
    _skill(tmp_path, "cut", "Convert an assessment into issues on the tracker the operator points at the.")
    _skill(tmp_path, "ok", "Audit the test suite for tests that cannot fail and disable each one.")
    flagged = sorted(f["file"].split("/")[-2] for f in repo_invariants.check_skill_descriptions_fit_listing_budget())
    assert flagged == ["cut", "thin"]


def test_crlf_frontmatter_and_trailing_comment_and_plain_multiline_are_parsed():
    crlf = "---\r\nname: a\r\ndescription: one   two # note\r\n---\r\nbody\r\n"
    assert repo_invariants._skill_description(crlf) == "one two"
    plain = "---\nname: a\ndescription: first line\n  second line\nx: 1\n---\n"
    assert repo_invariants._skill_description(plain) == "first line second line"
    quoted = '---\ndescription: "keeps # inside"\n---\n'
    assert repo_invariants._skill_description(quoted) == "keeps # inside"


def test_asking_the_user_to_run_a_disabled_skill_is_not_a_dispatch(monkeypatch, tmp_path):
    _plugin(monkeypatch, tmp_path)
    _dispatcher(tmp_path, "disable-model-invocation: true\n", "Ask the user to run `/target` first.")
    assert repo_invariants.check_disabled_skills_are_not_dispatched() == []
    _dispatcher(tmp_path, "disable-model-invocation: true\n", "Run `/target` now.")
    assert len(repo_invariants.check_disabled_skills_are_not_dispatched()) == 1


def test_a_path_qualified_sh_ref_must_resolve_exactly(monkeypatch, tmp_path):
    plugin = tmp_path / "plugin"
    (plugin / "knowledge").mkdir(parents=True)
    monkeypatch.setattr(repo_invariants, "_PLUGIN_ROOT", plugin)
    monkeypatch.setattr(repo_invariants, "_REPO_ROOT", tmp_path)
    (plugin / "hooks").mkdir()
    (plugin / "hooks" / "py.sh").write_text("#!/bin/sh\n")
    (plugin / "knowledge" / "k.md").write_text("`hooks/py.sh` and `wrong/dir/py.sh` and `py.sh`\n")
    found = repo_invariants.check_no_dangling_sh_script_refs()
    assert [("wrong/dir/py.sh" in f["message"]) for f in found] == [True]


def _agent(tmp_path, name, skills_block):
    d = tmp_path / "agents"
    d.mkdir(exist_ok=True)
    (d / f"{name}.md").write_text(f"---\nname: {name}\n{skills_block}---\n\n# {name}\n")


def test_an_agent_preloading_a_disabled_skill_is_flagged(monkeypatch, tmp_path):
    _plugin(monkeypatch, tmp_path)
    _dispatcher(tmp_path, "disable-model-invocation: true\n", "plain")
    _agent(tmp_path, "domain-review", "skills:\n  - target\n")
    found = repo_invariants.check_disabled_skills_are_not_dispatched()
    assert [f["file"].endswith("agents/domain-review.md") for f in found] == [True]


def test_inline_agent_skill_lists_and_enabled_skills_are_handled(monkeypatch, tmp_path):
    _plugin(monkeypatch, tmp_path)
    _dispatcher(tmp_path, "disable-model-invocation: true\n", "plain")
    _agent(tmp_path, "a", "skills: [caller, target]\n")
    assert len(repo_invariants.check_disabled_skills_are_not_dispatched()) == 1
    _agent(tmp_path, "a", "skills:\n  - caller\n")
    assert repo_invariants.check_disabled_skills_are_not_dispatched() == []


def test_only_ask_or_tell_the_user_to_run_is_exempt(monkeypatch, tmp_path):
    _plugin(monkeypatch, tmp_path)
    _dispatcher(tmp_path, "disable-model-invocation: true\n", "Tell the user to run `/target`.")
    assert repo_invariants.check_disabled_skills_are_not_dispatched() == []
    _dispatcher(tmp_path, "disable-model-invocation: true\n", "Run `/target` if the user asks.")
    assert len(repo_invariants.check_disabled_skills_are_not_dispatched()) == 1


def test_quoted_scalar_followed_by_a_comment_is_measured_without_it():
    assert repo_invariants._skill_description('---\ndescription: "abc def" # note\n---\n') == "abc def"
    assert repo_invariants._skill_description("---\ndescription: 'it''s' # note\n---\n") == "it's"


def test_a_hook_string_pointing_at_a_disabled_skill_is_flagged(monkeypatch, tmp_path):
    _plugin(monkeypatch, tmp_path)
    _dispatcher(tmp_path, "disable-model-invocation: true\n", "plain")
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    (hooks / "guard.py").write_text('MSG = "See the target skill, Step 3 for the fix."\n')
    found = repo_invariants.check_disabled_skills_are_not_dispatched()
    assert [f["file"].endswith("hooks/guard.py") for f in found] == [True]


def test_knowledge_pointing_at_a_disabled_skill_is_flagged(monkeypatch, tmp_path):
    _plugin(monkeypatch, tmp_path)
    _dispatcher(tmp_path, "disable-model-invocation: true\n", "plain")
    (tmp_path / "knowledge").mkdir()
    (tmp_path / "knowledge" / "k.md").write_text("| Dockerfile changed | target skill |\n")
    found = repo_invariants.check_disabled_skills_are_not_dispatched()
    assert [f["file"].endswith("knowledge/k.md") for f in found] == [True]


def test_a_skill_named_in_a_path_or_a_longer_name_is_not_a_pointer(monkeypatch, tmp_path):
    _plugin(monkeypatch, tmp_path)
    _dispatcher(tmp_path, "disable-model-invocation: true\n", "plain")
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    (hooks / "guard.py").write_text('GEN = base / "skills" / "target" / "scripts" / "x.py"\nY = "target-agent skill"\n')
    assert repo_invariants.check_disabled_skills_are_not_dispatched() == []


def test_cut_off_check_needs_whitespace_before_the_closing_word():
    for ok in ("Run the check-in.", "Then turn on.", "Hand it off-to.", "Then check in."):
        assert not repo_invariants._ENDS_MID_PHRASE_RE.search(ok), ok
    assert repo_invariants._ENDS_MID_PHRASE_RE.search("Convert issues on the tracker the.")
