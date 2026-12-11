"""Unit tests for skills/code-review/scripts/repo_invariants.py (#1608).

Covers the deterministic "every X has a Y" pre-pass: findings are only raised
for genuinely undocumented modules, and the check currently passes clean
against the real repo (regressions here are real doc-completeness gaps, not
test noise).
"""

from __future__ import annotations

import functools
import json
import sys
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT as _REPO_ROOT

sys.path.insert(
    0,
    str(_REPO_ROOT / "plugins" / "dev-team" / "skills" / "code-review" / "scripts"),
)

import repo_invariants


@functools.cache
def _real_pre_pass() -> list:
    """`run_all(None)` against the real repo, run once: each run walks the whole corpus."""
    return repo_invariants.run_all(None)


@functools.cache
def _real_sweep() -> list:
    """`_sweep_all()` against the real repo, run once."""
    return repo_invariants._sweep_all()


class TestSkillScriptsDocumented:
    """#1981: the check that created this module covered one skill. A second
    report of the same class — `review_value_coverage.py` landing in
    `skills/code-review/scripts/` undocumented — made it a registry rather
    than a copied function."""

    def test_every_registered_skill_is_clean_in_the_real_repo(self):
        """Corpus-wide, not changeset-scoped: an undocumented script is a
        standing gap whether or not this changeset touched it."""
        assert repo_invariants.check_skill_scripts_documented() == []

    def test_code_review_scripts_are_covered_not_just_mutation_testing(self):
        """The regression this slice exists for. If the registry silently
        loses the code-review entry, the class it was added for goes
        undetected again and this test is the only thing that notices."""
        skills = [entry[0] for entry in repo_invariants._DOCUMENTED_SCRIPT_SKILLS]
        assert "code-review" in skills
        assert "mutation-testing" in skills

    def test_each_skill_keeps_its_own_invariant_id(self):
        """Findings are keyed by invariant id downstream. Collapsing two
        skills onto one id would make a code-review gap indistinguishable
        from a mutation-testing one in any report that groups by it."""
        ids = {entry[2] for entry in repo_invariants._DOCUMENTED_SCRIPT_SKILLS}
        assert ids == {
            "mutation-kill-scripts-documented",
            "code-review-scripts-documented",
        }


class TestMutationKillScriptsDocumented:
    def test_real_repo_has_no_undocumented_mutation_kill_scripts(self):
        # Every script currently shipped under skills/mutation-testing/scripts/
        # is named somewhere in that skill's own docs. A finding here means a
        # newly-added script module was never documented.
        findings = repo_invariants.check_skill_scripts_documented()
        assert findings == []

    def test_flags_a_script_absent_from_the_doc_set(self, tmp_path, monkeypatch):
        plugin_root = tmp_path / "plugin"
        scripts_dir = plugin_root / "skills" / "mutation-testing" / "scripts"
        scripts_dir.mkdir(parents=True)
        (scripts_dir / "mutation_report.py").write_text("# documented\n")
        (scripts_dir / "new_undocumented_module.py").write_text("# new\n")

        agent_dir = plugin_root / "agents"
        agent_dir.mkdir(parents=True)
        (agent_dir / "mutation-kill.md").write_text(
            "Invoke `mutation_report.py` to score the run.\n"
        )
        (plugin_root / "skills" / "mutation-testing" / "SKILL.md").write_text(
            "See the agent for details.\n"
        )

        monkeypatch.setattr(repo_invariants, "_PLUGIN_ROOT", plugin_root)

        findings = repo_invariants.check_skill_scripts_documented()

        assert len(findings) == 1
        finding = findings[0]
        assert finding["invariant"] == "mutation-kill-scripts-documented"
        assert finding["file"].endswith("new_undocumented_module.py")
        assert "new_undocumented_module.py" in finding["message"]

    def test_no_scripts_dir_yields_no_findings(self, tmp_path, monkeypatch):
        monkeypatch.setattr(repo_invariants, "_PLUGIN_ROOT", tmp_path / "empty")
        assert repo_invariants.check_skill_scripts_documented() == []

    def test_flags_a_non_python_script_absent_from_the_doc_set(
        self, tmp_path, monkeypatch
    ):
        # The check is not Python-specific: it must catch an undocumented
        # module regardless of extension, not just `.py` files.
        plugin_root = tmp_path / "plugin"
        scripts_dir = plugin_root / "skills" / "mutation-testing" / "scripts"
        scripts_dir.mkdir(parents=True)
        (scripts_dir / "documented.sh").write_text("# documented\n")
        (scripts_dir / "undocumented_wrapper.ts").write_text("// new\n")

        agent_dir = plugin_root / "agents"
        agent_dir.mkdir(parents=True)
        (agent_dir / "mutation-kill.md").write_text(
            "Invoke `documented.sh` to score the run.\n"
        )
        (plugin_root / "skills" / "mutation-testing" / "SKILL.md").write_text(
            "See the agent for details.\n"
        )

        monkeypatch.setattr(repo_invariants, "_PLUGIN_ROOT", plugin_root)

        findings = repo_invariants.check_skill_scripts_documented()

        assert len(findings) == 1
        assert findings[0]["file"].endswith("undocumented_wrapper.ts")

    def test_ignores_pycache_and_init(self, tmp_path, monkeypatch):
        plugin_root = tmp_path / "plugin"
        scripts_dir = plugin_root / "skills" / "mutation-testing" / "scripts"
        (scripts_dir / "__pycache__").mkdir(parents=True)
        (scripts_dir / "__pycache__" / "mutation_report.cpython-311.pyc").write_text(
            "x"
        )
        (scripts_dir / "__init__.py").write_text("")

        agent_dir = plugin_root / "agents"
        agent_dir.mkdir(parents=True)
        (agent_dir / "mutation-kill.md").write_text("nothing relevant here\n")
        (plugin_root / "skills" / "mutation-testing" / "SKILL.md").write_text("n/a\n")

        monkeypatch.setattr(repo_invariants, "_PLUGIN_ROOT", plugin_root)

        assert repo_invariants.check_skill_scripts_documented() == []


class TestRunAll:
    def test_run_all_concatenates_the_findings_of_every_registered_check_in_order(
        self, monkeypatch
    ):
        received_changed_files = []

        def first(changed_files):
            received_changed_files.append(changed_files)
            return [{"invariant": "first"}]

        def second(changed_files):
            received_changed_files.append(changed_files)
            return [{"invariant": "second-a"}, {"invariant": "second-b"}]

        monkeypatch.setattr(repo_invariants, "CHECKS", [first, second])

        assert repo_invariants.run_all(["x.md"]) == [
            {"invariant": "first"},
            {"invariant": "second-a"},
            {"invariant": "second-b"},
        ]
        assert received_changed_files == [["x.md"], ["x.md"]]

    def test_main_prints_json_findings_object(self, capsys):
        exit_code = repo_invariants.main([])
        assert exit_code == 0
        captured = capsys.readouterr()
        assert '"findings"' in captured.out


# --- #1629: churn-generator checks ---------------------------------------


class TestChangesetScoping:
    """All three #1629 checks are scoped to the changeset, because each
    enforces a convention that is required going forward but explicitly not
    retrofitted. With no changeset they must stay silent rather than dumping
    the ~150 pre-existing findings into every review panel."""

    def test_pre_pass_with_no_changeset_is_silent(self):
        assert repo_invariants.check_eval_calibration_blocks(None) == []
        assert (
            repo_invariants.check_must_not_mention_terms_appear_in_fixture(None) == []
        )
        assert repo_invariants.check_scope_glob_matches_skip_prose(None) == []

    def test_every_registered_check_is_silent_on_the_real_repo_for_no_or_an_empty_changeset(
        self,
    ):
        for check in repo_invariants.CHECKS:
            # `check(None)` is covered by `_real_pre_pass`, which runs every check once.
            assert check([]) == [], check.__name__

    def test_run_all_is_clean_against_the_real_repo_with_no_changeset(self):
        assert _real_pre_pass() == []


class TestEvalCalibrationBlocks:
    def _write(self, tmp_path, monkeypatch, name, spec):
        expected = tmp_path / "evals" / "expected"
        expected.mkdir(parents=True, exist_ok=True)
        (expected / name).write_text(json.dumps(spec), encoding="utf-8")
        monkeypatch.setattr(repo_invariants, "_REPO_ROOT", tmp_path)
        return f"evals/expected/{name}"

    def test_bounded_expectation_without_calibration_is_flagged(
        self, tmp_path, monkeypatch
    ):
        rel = self._write(
            tmp_path,
            monkeypatch,
            "new-fixture.json",
            {
                "fixture": "new-fixture.ts",
                "agents": {"structure-review": {"issueCount": {"min": 1, "max": 3}}},
            },
        )
        findings = repo_invariants.check_eval_calibration_blocks([rel])
        assert len(findings) == 1
        assert findings[0]["invariant"] == "eval-calibration-block-required"
        assert "structure-review" in findings[0]["message"]

    def test_bounded_expectation_with_calibration_passes(self, tmp_path, monkeypatch):
        rel = self._write(
            tmp_path,
            monkeypatch,
            "new-fixture.json",
            {
                "fixture": "new-fixture.ts",
                "agents": {
                    "structure-review": {
                        "issueCount": {"min": 1, "max": 3},
                        "_calibration": {
                            "source": "measured",
                            "note": "3 runs at HEAD",
                        },
                    }
                },
            },
        )
        assert repo_invariants.check_eval_calibration_blocks([rel]) == []

    def test_severity_bounds_alone_also_require_calibration(
        self, tmp_path, monkeypatch
    ):
        rel = self._write(
            tmp_path,
            monkeypatch,
            "sev.json",
            {
                "fixture": "sev.ts",
                "agents": {
                    "doc-review": {"severities": {"warning": {"min": 1, "max": 2}}}
                },
            },
        )
        assert len(repo_invariants.check_eval_calibration_blocks([rel])) == 1

    def test_expectation_without_bounds_needs_no_calibration(
        self, tmp_path, monkeypatch
    ):
        rel = self._write(
            tmp_path,
            monkeypatch,
            "plain.json",
            {
                "fixture": "plain.ts",
                "agents": {"doc-review": {"expectedStatus": "pass"}},
            },
        )
        assert repo_invariants.check_eval_calibration_blocks([rel]) == []

    def test_unchanged_legacy_fixtures_are_never_flagged(self, tmp_path, monkeypatch):
        """The 'do not retrofit' rule, enforced: a bounded fixture that isn't
        in the changeset produces nothing."""
        self._write(
            tmp_path,
            monkeypatch,
            "legacy.json",
            {
                "fixture": "legacy.ts",
                "agents": {"doc-review": {"issueCount": {"min": 1}}},
            },
        )
        assert repo_invariants.check_eval_calibration_blocks(["src/unrelated.ts"]) == []


class TestMustNotMentionTermsAppearInFixture:
    def _setup(self, tmp_path, monkeypatch, fixture_text, terms):
        (tmp_path / "evals" / "fixtures").mkdir(parents=True, exist_ok=True)
        (tmp_path / "evals" / "expected").mkdir(parents=True, exist_ok=True)
        (tmp_path / "evals" / "fixtures" / "f.ts").write_text(
            fixture_text, encoding="utf-8"
        )
        (tmp_path / "evals" / "expected" / "f.json").write_text(
            json.dumps(
                {"fixture": "f.ts", "agents": {"doc-review": {"mustNotMention": terms}}}
            ),
            encoding="utf-8",
        )
        monkeypatch.setattr(repo_invariants, "_REPO_ROOT", tmp_path)
        return ["evals/expected/f.json"]

    def test_term_absent_from_the_fixture_is_flagged_as_vacuous(
        self, tmp_path, monkeypatch
    ):
        changed = self._setup(tmp_path, monkeypatch, "const a = 1\n", ["useMemo"])
        findings = repo_invariants.check_must_not_mention_terms_appear_in_fixture(
            changed
        )
        assert len(findings) == 1
        assert findings[0]["invariant"] == "must-not-mention-term-absent-from-fixture"

    def test_term_present_in_the_fixture_is_a_meaningful_guard(
        self, tmp_path, monkeypatch
    ):
        changed = self._setup(
            tmp_path, monkeypatch, "useMemo(() => 1, [])\n", ["useMemo"]
        )
        assert (
            repo_invariants.check_must_not_mention_terms_appear_in_fixture(changed)
            == []
        )

    def test_matching_is_case_insensitive(self, tmp_path, monkeypatch):
        changed = self._setup(tmp_path, monkeypatch, "UseMemo()\n", ["usememo"])
        assert (
            repo_invariants.check_must_not_mention_terms_appear_in_fixture(changed)
            == []
        )

    def test_each_alternative_in_a_list_entry_is_checked(self, tmp_path, monkeypatch):
        changed = self._setup(
            tmp_path,
            monkeypatch,
            "useMemo(() => 1, [])\n",
            [["useMemo", "useCallback"]],
        )
        findings = repo_invariants.check_must_not_mention_terms_appear_in_fixture(
            changed
        )
        assert len(findings) == 1
        assert "useCallback" in findings[0]["message"]

    def test_empty_must_not_mention_produces_nothing(self, tmp_path, monkeypatch):
        changed = self._setup(tmp_path, monkeypatch, "const a = 1\n", [])
        assert (
            repo_invariants.check_must_not_mention_terms_appear_in_fixture(changed)
            == []
        )


class TestScopeGlobSkipProseDrift:
    def _agent(self, tmp_path, monkeypatch, scope, skip):
        agents = tmp_path / "agents"
        agents.mkdir(parents=True, exist_ok=True)
        (agents / "x-review.md").write_text(
            f"---\nname: x-review\ndescription: d\n---\n\n# X\n\nScope: {scope}\n\n"
            f"## Skip\n\n{skip}\n\n## Detect\n\nstuff\n",
            encoding="utf-8",
        )
        monkeypatch.setattr(repo_invariants, "_PLUGIN_ROOT", tmp_path)
        monkeypatch.setattr(repo_invariants, "_REPO_ROOT", tmp_path)
        # check_scope_glob_matches_skip_prose resolves its agents dir via the
        # shared registry helper (#1904 item 3), not `_PLUGIN_ROOT` directly —
        # patch it too so the fixture agent this helper wrote is what gets globbed.
        monkeypatch.setattr(repo_invariants, "default_agents_dir", lambda: agents)
        return ["agents/x-review.md"]

    def test_the_mjs_cjs_mismatch_class_is_detected(self, tmp_path, monkeypatch):
        """The original #1622 case: Scope routes .mjs/.cjs but the Skip prose
        only names .js/.ts, so the agent self-skips files the resolver sent."""
        changed = self._agent(
            tmp_path,
            monkeypatch,
            "**/*.{js,mjs,cjs,ts}",
            "Skip when no .js or .ts files.",
        )
        findings = repo_invariants.check_scope_glob_matches_skip_prose(changed)
        assert len(findings) == 1
        assert ".mjs" in findings[0]["message"]
        assert ".cjs" in findings[0]["message"]

    def test_agreeing_extension_lists_pass(self, tmp_path, monkeypatch):
        changed = self._agent(
            tmp_path,
            monkeypatch,
            "**/*.{js,mjs,cjs,ts}",
            "Skip when no .js, .mjs, .cjs, or .ts files.",
        )
        assert repo_invariants.check_scope_glob_matches_skip_prose(changed) == []

    def test_skip_section_naming_no_extensions_makes_no_claim(
        self, tmp_path, monkeypatch
    ):
        changed = self._agent(
            tmp_path, monkeypatch, "**/*.{js,ts}", "Skip when the target has no code."
        )
        assert repo_invariants.check_scope_glob_matches_skip_prose(changed) == []

    def test_scope_always_has_no_extension_claim_to_check(self, tmp_path, monkeypatch):
        changed = self._agent(
            tmp_path, monkeypatch, "always", "Skip when no .md files."
        )
        assert repo_invariants.check_scope_glob_matches_skip_prose(changed) == []


class TestBacklogSweep:
    """`--all` is the triage escape hatch: it runs the changeset-scoped checks
    across the whole corpus so a maintainer can see the pre-existing findings
    each convention chose not to retrofit.

    These tests deliberately assert **shape, not census**. An earlier draft
    pinned `js-fp-review` as the known `.mjs`/`.cjs` drift case; PR #1632 then
    fixed it upstream and the test went red for a good outcome. A backlog test
    that fails when the backlog shrinks is measuring the wrong thing — the
    detector's correctness is pinned by the synthetic fixtures above, which
    cannot be invalidated by someone fixing the corpus.
    """

    def test_every_sweep_finding_is_well_formed(self):
        for finding in _real_sweep():
            assert set(finding) == {"invariant", "file", "message"}
            assert finding["invariant"] in {
                "mutation-kill-scripts-documented",
                "eval-calibration-block-required",
                "must-not-mention-term-absent-from-fixture",
                "scope-glob-skip-prose-extension-drift",
            }
            assert finding["file"] and finding["message"]

    def test_sweep_finds_strictly_more_than_the_silent_pre_pass(self):
        """The whole point of the flag: the pre-pass stays silent on legacy
        findings, `--all` surfaces them. If these ever agreed, the scoping
        would be doing nothing."""
        assert len(_real_sweep()) > len(_real_pre_pass())


class TestContractFailureShapesDocumented:
    """#1998: two independent review agents (doc-review, domain-review)
    rediscovered the same drift — SKILL.md's prose enumeration of loggable
    `contract-failures.jsonl` shapes disagreeing with the module's actual
    behavior. This check pins `telemetry-schema.md`'s table row to
    `validate_review_output.FAILURE_SHAPES` instead."""

    def test_clean_against_the_real_repo(self):
        assert repo_invariants.check_contract_failure_shapes_documented(None) == []

    def test_flags_a_mismatched_table_row(self, tmp_path, monkeypatch):
        plugin_root = tmp_path / "plugin"
        knowledge = plugin_root / "knowledge"
        knowledge.mkdir(parents=True)
        (knowledge / "telemetry-schema.md").write_text(
            "| `shape` | string enum | `empty` \\| `truncated` \\| `not-json` — stale text |\n",
            encoding="utf-8",
        )
        monkeypatch.setattr(repo_invariants, "_PLUGIN_ROOT", plugin_root)

        findings = repo_invariants.check_contract_failure_shapes_documented(None)

        assert len(findings) == 1
        assert findings[0]["invariant"] == "contract-failure-shapes-documented"
        assert "malformed-json" in findings[0]["message"]

    def test_flags_a_missing_table_row(self, tmp_path, monkeypatch):
        plugin_root = tmp_path / "plugin"
        knowledge = plugin_root / "knowledge"
        knowledge.mkdir(parents=True)
        (knowledge / "telemetry-schema.md").write_text(
            "no such row here\n", encoding="utf-8"
        )
        monkeypatch.setattr(repo_invariants, "_PLUGIN_ROOT", plugin_root)

        findings = repo_invariants.check_contract_failure_shapes_documented(None)

        assert len(findings) == 1
        assert findings[0]["invariant"] == "contract-failure-shapes-documented"


class TestTranscriptParsingConfinedToSessionLog:
    """#2048: ADR 0036 records that both structure-review and arch-review
    independently raised the same duplication while reviewing #1991 -- the
    second report this repo's ratchet rule converts into a check. Without
    it, nothing stops a third independent transcript parser from growing
    back once the two the epic unified are gone."""

    def test_clean_against_the_real_repo(self):
        """The real repo, as of #2048, has no undocumented (unallowlisted)
        transcript parser outside session_log/. A finding here means either
        a real third implementation appeared, or a legitimate new
        usage-dict consumer needs an allowlist entry with a reason."""
        assert repo_invariants.check_transcript_parsing_confined_to_session_log() == []

    def test_flags_a_new_transcript_parser_outside_session_log(
        self, tmp_path, monkeypatch
    ):
        """Proves the check can actually fail (CLAUDE.md: 'make it fail on
        purpose once before you trust it') -- a throwaway module parsing
        isSidechain/attributionAgent outside session_log/, not on the
        allowlist, must be flagged."""
        repo_root = tmp_path / "repo"
        scripts_dir = repo_root / "plugins" / "dev-team" / "scripts"
        scripts_dir.mkdir(parents=True)
        rogue = scripts_dir / "rogue_parser.py"
        rogue.write_text(
            'def parse(rec):\n    return rec.get("isSidechain"), rec.get("attributionAgent")\n',
            encoding="utf-8",
        )
        monkeypatch.setattr(repo_invariants, "_REPO_ROOT", repo_root)

        findings = repo_invariants.check_transcript_parsing_confined_to_session_log()

        assert len(findings) == 1
        assert findings[0]["invariant"] == "transcript-parsing-confined-to-session-log"
        assert findings[0]["file"] == "plugins/dev-team/scripts/rogue_parser.py"

    def test_ignores_a_matching_file_inside_session_log(self, tmp_path, monkeypatch):
        repo_root = tmp_path / "repo"
        session_log_dir = (
            repo_root / "plugins" / "dev-team" / "scripts" / "lib" / "session_log"
        )
        session_log_dir.mkdir(parents=True)
        (session_log_dir / "records.py").write_text(
            'def usage_of(rec):\n    return rec.get("isSidechain")\n', encoding="utf-8"
        )
        monkeypatch.setattr(repo_invariants, "_REPO_ROOT", repo_root)

        assert repo_invariants.check_transcript_parsing_confined_to_session_log() == []

    def test_ignores_test_files(self, tmp_path, monkeypatch):
        repo_root = tmp_path / "repo"
        tests_dir = repo_root / "plugins" / "dev-team" / "tests" / "scripts"
        tests_dir.mkdir(parents=True)
        (tests_dir / "test_something.py").write_text(
            'USAGE = {"cache_creation_input_tokens": 1, "isSidechain": True}\n',
            encoding="utf-8",
        )
        monkeypatch.setattr(repo_invariants, "_REPO_ROOT", repo_root)

        assert repo_invariants.check_transcript_parsing_confined_to_session_log() == []

    def test_allowlist_entries_all_carry_a_real_reason(self):
        empty = [
            path
            for path, reason in repo_invariants._TRANSCRIPT_PARSING_ALLOWLIST.items()
            if not reason.strip()
        ]
        assert not empty, (
            f"_TRANSCRIPT_PARSING_ALLOWLIST entries with no reason: {empty}"
        )

    def test_allowlist_is_ignored_regardless_of_changed_files(self):
        """Corpus-wide by design, like check_skill_scripts_documented: a
        stray transcript parser is a standing gap whether or not this
        changeset touched it."""
        assert repo_invariants.check_transcript_parsing_confined_to_session_log(
            ["some/file.py"]
        ) == repo_invariants.check_transcript_parsing_confined_to_session_log(None)


class TestNormativeContentSingleSourced:
    """#2126: "cite, don't restate" for internal-collaborator-doubling.md
    (#2124) needs a mechanism, not just review discipline -- a check that
    can fail on a verbatim restatement outside its home file."""

    def _make_tree(self, tmp_path):
        repo_root = tmp_path / "repo"
        plugin_root = repo_root / "plugins" / "dev-team"
        home = plugin_root / "knowledge" / "internal-collaborator-doubling.md"
        home.parent.mkdir(parents=True)
        home.write_text(
            "Out-of-process handle\nProhibitive real cost\n"
            "the project's own first-party source stays real\n"
            "\"It's an injected interface\" — and the type's name\n",
            encoding="utf-8",
        )
        return repo_root, plugin_root

    def test_clean_against_the_real_repo(self):
        """The real repo, as of #2124/#2125, has no file restating the
        rule's content outside its home file."""
        assert repo_invariants.check_normative_content_single_sourced() == []

    def test_flags_a_new_file_restating_a_blocker_row(self, tmp_path, monkeypatch):
        """Proves the check can fail (CLAUDE.md: 'make a new gate fail on
        purpose once before trusting it')."""
        repo_root, plugin_root = self._make_tree(tmp_path)
        offender = plugin_root / "knowledge" / "some-other-file.md"
        offender.write_text(
            "Doubling is fine except for Out-of-process handle cases.\n",
            encoding="utf-8",
        )
        monkeypatch.setattr(repo_invariants, "_REPO_ROOT", repo_root)
        monkeypatch.setattr(repo_invariants, "_PLUGIN_ROOT", plugin_root)

        findings = repo_invariants.check_normative_content_single_sourced()

        assert len(findings) == 1
        assert findings[0]["invariant"] == "normative-content-single-sourced"
        assert findings[0]["file"] == "plugins/dev-team/knowledge/some-other-file.md"

    def test_flags_two_distinct_fragments_as_two_findings(self, tmp_path, monkeypatch):
        repo_root, plugin_root = self._make_tree(tmp_path)
        offender = plugin_root / "agents" / "some-agent.md"
        offender.parent.mkdir(parents=True)
        offender.write_text(
            "See Prohibitive real cost and Out-of-process handle cases.\n",
            encoding="utf-8",
        )
        monkeypatch.setattr(repo_invariants, "_REPO_ROOT", repo_root)
        monkeypatch.setattr(repo_invariants, "_PLUGIN_ROOT", plugin_root)

        findings = repo_invariants.check_normative_content_single_sourced()

        assert len(findings) == 2
        assert any("Prohibitive real cost" in f["message"] for f in findings)
        assert any("Out-of-process handle" in f["message"] for f in findings)

    def test_ignores_the_home_file_itself(self, tmp_path, monkeypatch):
        repo_root, plugin_root = self._make_tree(tmp_path)
        monkeypatch.setattr(repo_invariants, "_REPO_ROOT", repo_root)
        monkeypatch.setattr(repo_invariants, "_PLUGIN_ROOT", plugin_root)

        assert repo_invariants.check_normative_content_single_sourced() == []

    def test_ignores_a_bare_citation(self, tmp_path, monkeypatch):
        repo_root, plugin_root = self._make_tree(tmp_path)
        citing = plugin_root / "knowledge" / "test-pyramid.md"
        citing.write_text(
            "See internal-collaborator-doubling.md for the full rule.\n",
            encoding="utf-8",
        )
        monkeypatch.setattr(repo_invariants, "_REPO_ROOT", repo_root)
        monkeypatch.setattr(repo_invariants, "_PLUGIN_ROOT", plugin_root)

        assert repo_invariants.check_normative_content_single_sourced() == []

    def test_flags_an_attributed_verbatim_quote_anyway(self, tmp_path, monkeypatch):
        """Attribution doesn't exempt a match -- the point is preventing a
        second copy that can drift, not policing citation etiquette."""
        repo_root, plugin_root = self._make_tree(tmp_path)
        citing = plugin_root / "knowledge" / "test-pyramid.md"
        citing.write_text(
            'Per internal-collaborator-doubling.md, "Out-of-process handle" is a blocker.\n',
            encoding="utf-8",
        )
        monkeypatch.setattr(repo_invariants, "_REPO_ROOT", repo_root)
        monkeypatch.setattr(repo_invariants, "_PLUGIN_ROOT", plugin_root)

        findings = repo_invariants.check_normative_content_single_sourced()

        assert len(findings) == 1

    def test_ignores_files_outside_the_three_scan_roots(self, tmp_path, monkeypatch):
        repo_root, plugin_root = self._make_tree(tmp_path)
        outside = plugin_root / "docs" / "some-doc.md"
        outside.parent.mkdir(parents=True)
        outside.write_text("Out-of-process handle\n", encoding="utf-8")
        monkeypatch.setattr(repo_invariants, "_REPO_ROOT", repo_root)
        monkeypatch.setattr(repo_invariants, "_PLUGIN_ROOT", plugin_root)

        assert repo_invariants.check_normative_content_single_sourced() == []

    def test_corpus_wide_regardless_of_changed_files(self):
        assert repo_invariants.check_normative_content_single_sourced(
            ["some/file.py"]
        ) == repo_invariants.check_normative_content_single_sourced(None)

    def test_ignores_non_markdown_files(self, tmp_path, monkeypatch):
        repo_root, plugin_root = self._make_tree(tmp_path)
        non_md = plugin_root / "knowledge" / "some-script.py"
        non_md.write_text("# Out-of-process handle\n", encoding="utf-8")
        monkeypatch.setattr(repo_invariants, "_REPO_ROOT", repo_root)
        monkeypatch.setattr(repo_invariants, "_PLUGIN_ROOT", plugin_root)

        assert repo_invariants.check_normative_content_single_sourced() == []

    def test_handles_an_empty_file_without_error(self, tmp_path, monkeypatch):
        repo_root, plugin_root = self._make_tree(tmp_path)
        empty = plugin_root / "knowledge" / "empty.md"
        empty.write_text("", encoding="utf-8")
        monkeypatch.setattr(repo_invariants, "_REPO_ROOT", repo_root)
        monkeypatch.setattr(repo_invariants, "_PLUGIN_ROOT", plugin_root)

        assert repo_invariants.check_normative_content_single_sourced() == []

    def test_every_fragment_is_still_present_in_the_home_file(self):
        """Design-review staleness guard: if the home file is reworded and a
        fragment silently stops matching, this test fails loudly instead of
        the fragment becoming a permanent no-op."""
        home = (
            _REPO_ROOT
            / "plugins"
            / "dev-team"
            / "knowledge"
            / "internal-collaborator-doubling.md"
        )
        text = home.read_text(encoding="utf-8")
        stale = [
            f for f in repo_invariants._NORMATIVE_CONTENT_FRAGMENTS if f not in text
        ]
        assert not stale, f"Fragment(s) no longer found in the home file: {stale}"


class TestChurnReportWindowKeySafeAccess:
    """#2108: the same report["window"] bare-index bug recurred twice across
    two structurally-parallel renderers (#2085 review round 2, then round
    3) -- the ratchet rule's textbook "reported twice" trigger."""

    def test_clean_against_the_real_repo(self):
        """The real repo, post-#2085, already fixed both occurrences. A
        finding here means a regression back to a bare index."""
        assert repo_invariants.check_churn_report_window_key_safe_access() == []

    def test_flags_a_bare_index_regression(self, tmp_path, monkeypatch):
        """Proves the check can actually fail (CLAUDE.md: 'make it fail on
        purpose once before you trust it')."""
        repo_root = tmp_path / "repo"
        (repo_root / "scripts" / "lib").mkdir(parents=True)
        (repo_root / "scripts" / "lib" / "churn_recurrence.py").write_text(
            "def render_text(report, top):\n"
            '    window = report["window"]\n'
            "    return window\n",
            encoding="utf-8",
        )
        monkeypatch.setattr(repo_invariants, "_REPO_ROOT", repo_root)

        findings = repo_invariants.check_churn_report_window_key_safe_access()

        assert len(findings) == 1
        assert findings[0]["invariant"] == "churn-report-window-key-safe-access"
        assert findings[0]["file"] == "scripts/lib/churn_recurrence.py"

    def test_ignores_the_assignment_site(self, tmp_path, monkeypatch):
        """report["window"] = ... (the CLI caller's own injection site) is a
        write, not the read bug this check targets."""
        repo_root = tmp_path / "repo"
        (repo_root / "scripts").mkdir(parents=True)
        (repo_root / "scripts" / "churn_coupling_report.py").write_text(
            'report["window"] = f"{args.since} days"\n',
            encoding="utf-8",
        )
        monkeypatch.setattr(repo_invariants, "_REPO_ROOT", repo_root)

        assert repo_invariants.check_churn_report_window_key_safe_access() == []

    def test_ignores_an_already_safe_get_access(self, tmp_path, monkeypatch):
        repo_root = tmp_path / "repo"
        (repo_root / "scripts" / "lib").mkdir(parents=True)
        (repo_root / "scripts" / "lib" / "churn_recurrence.py").write_text(
            "def render_text(report, top):\n"
            '    window = report.get("window", "unknown")\n'
            "    return window\n",
            encoding="utf-8",
        )
        monkeypatch.setattr(repo_invariants, "_REPO_ROOT", repo_root)

        assert repo_invariants.check_churn_report_window_key_safe_access() == []

    def test_ignores_files_outside_the_two_named_paths(self, tmp_path, monkeypatch):
        repo_root = tmp_path / "repo"
        (repo_root / "scripts").mkdir(parents=True)
        (repo_root / "scripts" / "unrelated.py").write_text(
            'window = report["window"]\n', encoding="utf-8"
        )
        monkeypatch.setattr(repo_invariants, "_REPO_ROOT", repo_root)

        assert repo_invariants.check_churn_report_window_key_safe_access() == []

    def test_corpus_wide_regardless_of_changed_files(self):
        """Corpus-wide by design: a regression on either file is a standing
        gap whether or not this changeset touched it."""
        assert repo_invariants.check_churn_report_window_key_safe_access(
            ["some/file.py"]
        ) == repo_invariants.check_churn_report_window_key_safe_access(None)


class TestLedgerFilenameSingleSourced:
    """#2166 + #2171 backstop review: the ledger filename was independently
    hand-rolled in three homes (reported by 4 of 8 reviewers), converging
    under this repo's own ratchet rule into this check."""

    def test_clean_in_the_real_repo(self):
        assert repo_invariants.check_ledger_filename_single_sourced() == []

    def test_flags_when_ledger_stream_is_no_longer_the_same_object(self, monkeypatch):
        # Round-tripped through bytes (not a literal) so it is guaranteed to
        # be a distinct object from boundary_events.LOG_NAME, even though
        # the value is equal — the check asserts identity, not equality.
        drifted = repo_invariants.boundary_events.LOG_NAME.encode("utf-8").decode(
            "utf-8"
        )
        monkeypatch.setattr(
            repo_invariants.review_dispatch_ledger, "LEDGER_STREAM", drifted
        )

        findings = repo_invariants.check_ledger_filename_single_sourced()

        assert len(findings) == 1
        assert findings[0]["invariant"] == "ledger-filename-single-sourced"

    def test_corpus_wide_regardless_of_changed_files(self):
        assert repo_invariants.check_ledger_filename_single_sourced(
            ["some/file.py"]
        ) == repo_invariants.check_ledger_filename_single_sourced(None)


class TestTestSkillSharedCoreInSync:
    def _skills(self, tmp_path, monkeypatch, cd_files, sys_files):
        (tmp_path / ".claude-plugin").mkdir()
        (tmp_path / ".claude-plugin" / "marketplace.json").write_text("{}")
        for skill, files in (
            ("cd-test-architecture", cd_files),
            ("system-test-design", sys_files),
        ):
            d = tmp_path / "plugins" / "dev-team" / "skills" / skill
            d.mkdir(parents=True)
            body = "\n".join(f"- `knowledge/{f}.md` — x" for f in files)
            (d / "SKILL.md").write_text(
                f"<!-- shared-core:start -->\n{body}\n<!-- shared-core:end -->\n"
            )
        monkeypatch.setattr(repo_invariants, "_REPO_ROOT", tmp_path)

    def test_clean_in_the_real_repo(self):
        assert repo_invariants.check_test_skill_shared_core_in_sync() == []

    def test_flags_when_the_lists_diverge(self, tmp_path, monkeypatch):
        self._skills(tmp_path, monkeypatch, ["a", "b"], ["a"])

        findings = repo_invariants.check_test_skill_shared_core_in_sync()

        assert len(findings) == 1
        assert "knowledge/b.md" in findings[0]["message"]

    def test_silent_outside_the_marketplace_checkout(self, tmp_path, monkeypatch):
        self._skills(tmp_path, monkeypatch, ["a"], ["b"])
        (tmp_path / ".claude-plugin" / "marketplace.json").unlink()

        assert repo_invariants.check_test_skill_shared_core_in_sync() == []

    def test_passes_when_lists_match_in_any_order(self, tmp_path, monkeypatch):
        self._skills(tmp_path, monkeypatch, ["a", "b"], ["b", "a"])

        assert repo_invariants.check_test_skill_shared_core_in_sync() == []

    def test_flags_a_missing_marker_block(self, tmp_path, monkeypatch):
        self._skills(tmp_path, monkeypatch, ["a"], ["a"])
        sk = tmp_path / "plugins/dev-team/skills/system-test-design/SKILL.md"
        sk.write_text("no markers")

        findings = repo_invariants.check_test_skill_shared_core_in_sync()

        assert [f["file"] for f in findings] == [
            "plugins/dev-team/skills/system-test-design/SKILL.md"
        ]


class TestNoBareStdinReadInShippedScripts:
    def _plugin(self, tmp_path, monkeypatch, files):
        for rel, text in files.items():
            target = tmp_path / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        monkeypatch.setattr(repo_invariants, "_PLUGIN_ROOT", tmp_path)
        monkeypatch.setattr(repo_invariants, "_REPO_ROOT", tmp_path)

    def test_clean_in_the_real_repo(self):
        assert repo_invariants.check_no_bare_stdin_read_in_shipped_scripts() == []

    def test_flags_a_bare_read_outside_hooks(self, tmp_path, monkeypatch):
        self._plugin(
            tmp_path,
            monkeypatch,
            {"scripts/a.py": "import sys\ntext = sys.stdin.read()\n"},
        )

        findings = repo_invariants.check_no_bare_stdin_read_in_shipped_scripts()

        assert [f["file"] for f in findings] == ["scripts/a.py"]
        assert findings[0]["invariant"] == "no-bare-stdin-read-in-shipped-scripts"

    def test_passes_a_script_routed_through_stdin_guard(self, tmp_path, monkeypatch):
        self._plugin(
            tmp_path,
            monkeypatch,
            {
                "scripts/a.py": "from stdin_guard import read_stdin_or_exit\n"
                "text = read_stdin_or_exit('--f')\n"
            },
        )

        assert repo_invariants.check_no_bare_stdin_read_in_shipped_scripts() == []

    def test_ignores_hooks_tests_and_comments(self, tmp_path, monkeypatch):
        read = "import sys\ntext = sys.stdin.read()\n"
        self._plugin(
            tmp_path,
            monkeypatch,
            {
                "hooks/h.py": read,
                "tests/t.py": read,
                "scripts/test_x.py": read,
                "scripts/c.py": "# sys.stdin.read() is refused here\n",
            },
        )

        assert repo_invariants.check_no_bare_stdin_read_in_shipped_scripts() == []

    def test_a_comment_naming_stdin_guard_does_not_excuse_a_bare_read(
        self, tmp_path, monkeypatch
    ):
        self._plugin(
            tmp_path,
            monkeypatch,
            {"scripts/a.py": "# stdin_guard\nimport sys\ntext = sys.stdin.read()\n"},
        )

        findings = repo_invariants.check_no_bare_stdin_read_in_shipped_scripts()

        assert [f["file"] for f in findings] == ["scripts/a.py"]

    def test_corpus_wide_regardless_of_changed_files(self):
        assert repo_invariants.check_no_bare_stdin_read_in_shipped_scripts(
            ["some/file.py"]
        ) == repo_invariants.check_no_bare_stdin_read_in_shipped_scripts(None)


class TestDetectBulletsTagged:
    UNMAPPED = "- Flags `var` declarations [MECHANICAL]\n"
    MAPPED = "- Flags `var` declarations [MECHANICAL] rule: no-var\n"

    def _agent(self, tmp_path, monkeypatch, bullets):
        (tmp_path / ".claude-plugin").mkdir()
        (tmp_path / ".claude-plugin" / "marketplace.json").write_text("{}")
        agent = tmp_path / "agents" / "x-review.md"
        agent.parent.mkdir()
        agent.write_text(f"# X\n\n## Detect\n\n{bullets}\n## Output\n\nNone.\n")
        monkeypatch.setattr(repo_invariants, "_REPO_ROOT", tmp_path)
        monkeypatch.setattr(
            repo_invariants._load_check_detect_tags(), "DEFAULT_AGENT_FILES", (agent,)
        )

    def test_clean_in_the_real_repo(self):
        assert repo_invariants.check_detect_bullets_tagged() == []

    def test_registered_in_checks(self):
        assert repo_invariants.check_detect_bullets_tagged in repo_invariants.CHECKS

    def test_flags_an_unmapped_mechanical_bullet(self, tmp_path, monkeypatch):
        self._agent(tmp_path, monkeypatch, self.UNMAPPED)

        findings = repo_invariants.check_detect_bullets_tagged()

        assert [f["file"] for f in findings] == ["agents/x-review.md"]
        assert findings[0]["invariant"] == "detect-bullets-tagged"
        assert "agents/x-review.md:5" in findings[0]["message"]

    def test_passes_once_the_bullet_is_mapped(self, tmp_path, monkeypatch):
        self._agent(tmp_path, monkeypatch, self.MAPPED)

        assert repo_invariants.check_detect_bullets_tagged() == []

    def test_silent_outside_the_marketplace_checkout(self, tmp_path, monkeypatch):
        self._agent(tmp_path, monkeypatch, self.UNMAPPED)
        (tmp_path / ".claude-plugin" / "marketplace.json").unlink()

        assert repo_invariants.check_detect_bullets_tagged() == []

    def test_corpus_wide_regardless_of_changed_files(self, tmp_path, monkeypatch):
        self._agent(tmp_path, monkeypatch, self.UNMAPPED)

        baseline = repo_invariants.check_detect_bullets_tagged(None)

        assert baseline != []
        assert repo_invariants.check_detect_bullets_tagged(["unrelated.py"]) == baseline

    def test_loading_the_checker_leaves_sys_path_unchanged(self, monkeypatch):
        monkeypatch.delitem(sys.modules, "check_detect_tags", raising=False)
        before = list(sys.path)

        repo_invariants._load_check_detect_tags()

        assert sys.path == before


class TestIssueCreatorsLinkNatively:
    LINKED = (
        "gh api -X POST repos/<owner>/<repo>/issues/<n>/sub_issues -F sub_issue_id=1\n"
        "gh api -X POST repos/<owner>/<repo>/issues/<n>/dependencies/blocked_by"
        " -F issue_id=2\n"
    )

    def _skills(self, tmp_path, monkeypatch, plan_text, assessment_text):
        (tmp_path / ".claude-plugin").mkdir()
        (tmp_path / ".claude-plugin" / "marketplace.json").write_text("{}")
        for name, text in (
            ("issues-from-plan", plan_text),
            ("issues-from-assessment", assessment_text),
        ):
            skill = tmp_path / "plugins" / "dev-team" / "skills" / name / "SKILL.md"
            skill.parent.mkdir(parents=True)
            skill.write_text(text)
        monkeypatch.setattr(repo_invariants, "_REPO_ROOT", tmp_path)

    def _findings(self, tmp_path, monkeypatch, plan_text, assessment_text=None):
        self._skills(
            tmp_path,
            monkeypatch,
            plan_text,
            self.LINKED if assessment_text is None else assessment_text,
        )
        return repo_invariants.check_issue_creators_link_natively()

    def test_clean_in_the_real_repo(self):
        assert repo_invariants.check_issue_creators_link_natively() == []

    def test_registered_in_checks(self):
        assert (
            repo_invariants.check_issue_creators_link_natively in repo_invariants.CHECKS
        )

    def test_flags_a_skill_that_only_writes_body_text(self, tmp_path, monkeypatch):
        findings = self._findings(
            tmp_path, monkeypatch, self.LINKED, "Part of #1\ndepends on #2\n"
        )

        assert [f["file"] for f in findings] == [
            "plugins/dev-team/skills/issues-from-assessment/SKILL.md"
        ] * 2
        assert {f["invariant"] for f in findings} == {"issue-creators-link-natively"}

    def test_passes_when_both_skills_name_both_endpoints(self, tmp_path, monkeypatch):
        assert self._findings(tmp_path, monkeypatch, self.LINKED) == []

    def test_flags_a_skill_that_only_mentions_the_endpoints_in_prose(
        self, tmp_path, monkeypatch
    ):
        prose = "Link via POST /sub_issues and /dependencies/blocked_by.\n"

        assert len(self._findings(tmp_path, monkeypatch, self.LINKED, prose)) == 2

    def test_accepts_method_flag_spellings(self, tmp_path, monkeypatch):
        alt = (
            "gh api --method POST repos/<o>/<r>/issues/<n>/sub_issues -F sub_issue_id=1\n"
            "gh api -XPOST repos/<o>/<r>/issues/<n>/dependencies/blocked_by -F issue_id=2\n"
        )

        assert self._findings(tmp_path, monkeypatch, alt, alt) == []

    def test_accepts_method_flag_after_the_endpoint_and_equals_form(
        self, tmp_path, monkeypatch
    ):
        alt = (
            "gh api repos/<o>/<r>/issues/<n>/sub_issues -X POST -F sub_issue_id=1\n"
            "gh api --method=POST repos/<o>/<r>/issues/<n>/dependencies/blocked_by"
            " -F issue_id=2\n"
        )

        assert self._findings(tmp_path, monkeypatch, alt, alt) == []

    def test_accepts_a_continued_command_line(self, tmp_path, monkeypatch):
        alt = (
            "gh api repos/o/r/issues/1/sub_issues \\\n  -X POST -F sub_issue_id=1\n"
            "gh api repos/o/r/issues/1/dependencies/blocked_by \\\n"
            "  --method POST -F issue_id=2\n"
        )

        assert self._findings(tmp_path, monkeypatch, alt, alt) == []

    def test_rejects_endpoint_and_post_on_different_commands(
        self, tmp_path, monkeypatch
    ):
        split = (
            "gh api repos/o/r/issues/1/sub_issues\n"
            "gh api -X POST repos/o/r/labels\n"
            "gh api repos/o/r/issues/1/dependencies/blocked_by\n"
        )

        assert len(self._findings(tmp_path, monkeypatch, split, split)) == 4

    def test_rejects_both_endpoints_sharing_one_post_on_one_line(
        self, tmp_path, monkeypatch
    ):
        one_line = (
            "gh api -X POST repos/o/r/issues/1/sub_issues -F sub_issue_id=1, then "
            "gh api repos/o/r/issues/2/dependencies/blocked_by -F issue_id=2\n"
        )

        assert len(self._findings(tmp_path, monkeypatch, one_line, one_line)) == 2

    def test_rejects_the_cwd_filled_owner_repo_placeholders(
        self, tmp_path, monkeypatch
    ):
        cwd_bound = (
            "gh api -X POST repos/{owner}/{repo}/issues/1/sub_issues -F sub_issue_id=1\n"
            "gh api -X POST repos/{owner}/{repo}/issues/1/dependencies/blocked_by"
            " -F issue_id=2\n"
        )

        assert len(self._findings(tmp_path, monkeypatch, cwd_bound, cwd_bound)) == 4

    def test_trailing_prose_on_a_later_line_cannot_supply_the_post_flag(
        self, tmp_path, monkeypatch
    ):
        prose_after = (
            "gh api repos/o/r/issues/1/sub_issues -F sub_issue_id=1\n"
            "Run it with -X POST.\n"
            "gh api repos/o/r/issues/1/dependencies/blocked_by -F issue_id=2\n"
            "Use --method POST here.\n"
        )

        assert len(self._findings(tmp_path, monkeypatch, prose_after, prose_after)) == 4

    def test_requires_the_id_field_with_capital_f(self, tmp_path, monkeypatch):
        lower = (
            "gh api -X POST repos/o/r/issues/1/sub_issues -f sub_issue_id=1\n"
            "gh api -X POST repos/o/r/issues/1/dependencies/blocked_by -f issue_id=2\n"
        )

        assert len(self._findings(tmp_path, monkeypatch, lower, lower)) == 4

    def test_requires_the_id_field_at_all(self, tmp_path, monkeypatch):
        bare = (
            "gh api -X POST repos/o/r/issues/1/sub_issues\n"
            "gh api -X POST repos/o/r/issues/1/dependencies/blocked_by\n"
        )

        assert len(self._findings(tmp_path, monkeypatch, bare, bare)) == 4

    def test_sub_issue_id_does_not_satisfy_the_blocked_by_field(
        self, tmp_path, monkeypatch
    ):
        crossed = (
            "gh api -X POST repos/o/r/issues/1/sub_issues -F sub_issue_id=1\n"
            "gh api -X POST repos/o/r/issues/1/dependencies/blocked_by"
            " -F sub_issue_id=2\n"
        )

        assert len(self._findings(tmp_path, monkeypatch, crossed, crossed)) == 2


def _registration_json(names: str) -> str:
    """A registration file naming each space-separated hook path."""
    commands = [
        {"type": "command", "command": f'sh hooks/py.sh "${{CLAUDE_PLUGIN_ROOT}}/{n}"'}
        for n in names.split()
    ]
    return json.dumps({"hooks": {"PostToolUse": [{"hooks": commands}]}})


class TestEveryHookRegistered:
    def _plugin(self, tmp_path, monkeypatch, hooks, hooks_json, settings):
        hooks_json = _registration_json(hooks_json)
        settings = _registration_json(settings)
        (tmp_path / "hooks").mkdir()
        for name in hooks:
            (tmp_path / "hooks" / name).write_text("")
        (tmp_path / "hooks" / "hooks.json").write_text(hooks_json)
        (tmp_path / "settings.json").write_text(settings)
        monkeypatch.setattr(repo_invariants, "_PLUGIN_ROOT", tmp_path)

    def test_clean_in_the_real_repo(self):
        assert repo_invariants.check_every_hook_registered() == []

    def test_registered_in_checks(self):
        assert repo_invariants.check_every_hook_registered in repo_invariants.CHECKS

    def test_flags_a_hook_missing_from_either_registration(self, tmp_path, monkeypatch):
        self._plugin(
            tmp_path,
            monkeypatch,
            ["a.py", "b.py"],
            "hooks/a.py hooks/b.py",
            "hooks/a.py",
        )

        findings = repo_invariants.check_every_hook_registered()

        assert [(Path(f["file"]).name, f["invariant"]) for f in findings] == [
            ("b.py", "every-hook-registered")
        ]
        assert "settings.json" in findings[0]["message"]

    def test_exempts_the_documented_noop(self, tmp_path, monkeypatch):
        self._plugin(tmp_path, monkeypatch, ["pre_commit_review.py"], "", "")

        assert repo_invariants.check_every_hook_registered() == []

    def test_flags_a_hook_missing_from_hooks_json(self, tmp_path, monkeypatch):
        self._plugin(tmp_path, monkeypatch, ["b.py"], "", "hooks/b.py")

        findings = repo_invariants.check_every_hook_registered()

        assert len(findings) == 1
        assert "hooks/hooks.json" in findings[0]["message"]

    def test_a_longer_similar_name_does_not_register_a_hook(
        self, tmp_path, monkeypatch
    ):
        self._plugin(
            tmp_path, monkeypatch, ["a.py"], "hooks/a.py.bak", "hooks/a.py.bak"
        )

        assert len(repo_invariants.check_every_hook_registered()) == 1

    def test_a_comment_naming_a_hook_does_not_register_it(self, tmp_path, monkeypatch):
        self._plugin(tmp_path, monkeypatch, ["a.py"], "", "")
        (tmp_path / "hooks" / "hooks.json").write_text(
            json.dumps({"note": "hooks/a.py is not wired"})
        )
        (tmp_path / "settings.json").write_text(
            json.dumps({"note": "hooks/a.py is not wired"})
        )

        assert len(repo_invariants.check_every_hook_registered()) == 1

    def test_a_command_that_is_not_run_through_py_sh_does_not_register(
        self, tmp_path, monkeypatch
    ):
        self._plugin(tmp_path, monkeypatch, ["a.py"], "", "")
        stray = json.dumps(
            {"hooks": {"PostToolUse": [{"hooks": [{"command": "echo hooks/a.py"}]}]}}
        )
        (tmp_path / "hooks" / "hooks.json").write_text(stray)
        (tmp_path / "settings.json").write_text(stray)

        assert len(repo_invariants.check_every_hook_registered()) == 1

    def test_a_command_outside_an_event_key_does_not_register(
        self, tmp_path, monkeypatch
    ):
        self._plugin(tmp_path, monkeypatch, ["a.py"], "", "")
        outside = json.dumps({"notes": [{"command": 'sh hooks/py.sh "hooks/a.py"'}]})
        (tmp_path / "hooks" / "hooks.json").write_text(outside)
        (tmp_path / "settings.json").write_text(outside)

        assert len(repo_invariants.check_every_hook_registered()) == 1

    def test_a_hyphenated_hook_name_registers(self, tmp_path, monkeypatch):
        self._plugin(
            tmp_path,
            monkeypatch,
            ["my-hook.py"],
            "hooks/my-hook.py",
            "hooks/my-hook.py",
        )

        assert repo_invariants.check_every_hook_registered() == []


class TestBlockingHooksWriteReasonToStderr:
    def _hooks(self, tmp_path, monkeypatch, files, lib_files=None):
        (tmp_path / "hooks").mkdir()
        for name, body in files.items():
            (tmp_path / "hooks" / name).write_text(body)
        if lib_files:
            (tmp_path / "hooks" / "lib").mkdir()
            for name, body in lib_files.items():
                (tmp_path / "hooks" / "lib" / name).write_text(body)
        monkeypatch.setattr(repo_invariants, "_PLUGIN_ROOT", tmp_path)

    def _flagged(self):
        return [
            (Path(f["file"]).name, f["invariant"])
            for f in repo_invariants.check_blocking_hooks_write_reason_to_stderr()
        ]

    def test_clean_in_the_real_repo(self):
        assert repo_invariants.check_blocking_hooks_write_reason_to_stderr() == []

    def test_registered_in_checks(self):
        assert (
            repo_invariants.check_blocking_hooks_write_reason_to_stderr
            in repo_invariants.CHECKS
        )

    def test_surfaces_through_run_all(self, tmp_path, monkeypatch):
        self._hooks(
            tmp_path, monkeypatch, {"g.py": "print('no')\nraise SystemExit(2)\n"}
        )

        invariants = {f["invariant"] for f in repo_invariants.run_all()}

        assert "blocking-hooks-write-reason-to-stderr" in invariants

    @pytest.mark.parametrize(
        "marker",
        [
            "return 2",
            "return 2  # block",
            "return 2, ['no']",
            "return BLOCK_EXIT_CODE",
            "sys.exit(2)",
            "raise SystemExit(2)",
            "os._exit(2)",
            "quit(2)",
            "# exit code 2 blocks",
        ],
    )
    def test_flags_each_way_of_exiting_2_without_stderr(
        self, tmp_path, monkeypatch, marker
    ):
        self._hooks(
            tmp_path,
            monkeypatch,
            {"g.py": f"def main():\n    print('no')\n    {marker}\n"},
        )

        assert self._flagged() == [("g.py", "blocking-hooks-write-reason-to-stderr")]

    def test_a_doc_only_mention_of_exit_2_is_enough_to_require_stderr(
        self, tmp_path, monkeypatch
    ):
        self._hooks(
            tmp_path, monkeypatch, {"g.py": '"""Exit 2 blocks."""\nprint("no")\n'}
        )

        assert self._flagged() == [("g.py", "blocking-hooks-write-reason-to-stderr")]

    def test_accepts_a_blocker_that_returns_the_shared_block_helper(
        self, tmp_path, monkeypatch
    ):
        self._hooks(
            tmp_path,
            monkeypatch,
            {
                "g.py": "# exits 2 on a block\nfrom hook_output import block\n\n"
                "def main():\n    return block(['no'])\n"
            },
        )

        assert self._flagged() == []

    def test_accepts_a_direct_stderr_write(self, tmp_path, monkeypatch):
        self._hooks(
            tmp_path,
            monkeypatch,
            {
                "g.py": "import sys\n\ndef main():\n    sys.stderr.write('no')\n    return 2\n"
            },
        )

        assert self._flagged() == []

    def test_a_comment_or_docstring_naming_stderr_does_not_count(
        self, tmp_path, monkeypatch
    ):
        self._hooks(
            tmp_path,
            monkeypatch,
            {
                "g.py": '"""The reason goes to sys.stderr and block(x)."""\n'
                "def main():\n"
                "    # reason goes to sys.stderr\n"
                "    print('no')\n"
                "    return 2\n"
            },
        )

        assert self._flagged() == [("g.py", "blocking-hooks-write-reason-to-stderr")]

    def test_judges_source_that_does_not_parse_by_text(self, tmp_path, monkeypatch):
        self._hooks(
            tmp_path,
            monkeypatch,
            {"g.py": "def (:\n    sys.stderr.write('x')\n    return 2\n"},
        )

        assert self._flagged() == []

    def test_ignores_a_hook_that_never_blocks(self, tmp_path, monkeypatch):
        self._hooks(tmp_path, monkeypatch, {"g.py": "def main():\n    return 0\n"})

        assert self._flagged() == []

    def test_scans_top_level_hooks_only(self, tmp_path, monkeypatch):
        self._hooks(
            tmp_path,
            monkeypatch,
            {"g.py": "def main():\n    return 0\n"},
            lib_files={"helper.py": "def f():\n    return 2\n"},
        )

        assert self._flagged() == []


class TestThirdPartyToolRuleLinked:
    def _tree(self, tmp_path, monkeypatch, bodies):
        for rel in repo_invariants._THIRD_PARTY_TOOL_RULE_CONSUMERS:
            path = tmp_path / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(bodies.get(rel, LINKED), encoding="utf-8")
        monkeypatch.setattr(repo_invariants, "_REPO_ROOT", tmp_path)

    def test_every_consumer_linking_the_rule_passes(self, tmp_path, monkeypatch):
        self._tree(tmp_path, monkeypatch, {})
        assert repo_invariants.check_third_party_tool_rule_linked() == []

    def test_a_consumer_that_drops_the_link_is_flagged(self, tmp_path, monkeypatch):
        dropped = repo_invariants._THIRD_PARTY_TOOL_RULE_CONSUMERS[2]
        self._tree(
            tmp_path, monkeypatch, {dropped: "Never test a third-party tool.\n"}
        )
        findings = repo_invariants.check_third_party_tool_rule_linked()
        assert [f["file"] for f in findings] == [dropped]

    def test_the_real_consumers_all_link_the_rule(self):
        assert repo_invariants.check_third_party_tool_rule_linked() == []


LINKED = "See knowledge/third-party-tool-tests.md\n"
