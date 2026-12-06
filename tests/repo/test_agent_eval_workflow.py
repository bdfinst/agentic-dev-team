"""Structure of the live gate in .github/workflows/agent-eval.yml: no step but the grader reads the answer key.

The workflow is parsed as YAML. Steps whose shell body is the unit under test (the skills staging,
the seal and restore, and the actuals merge) are run for real, in a temp directory.
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from _repo_root import REPO_ROOT

WORKFLOW = REPO_ROOT / ".github" / "workflows" / "agent-eval.yml"
ANSWER_KEY = "evals/expected"
# The merge step runs jq. A machine without it skips these tests; CI must have it.
NEEDS_JQ = pytest.mark.skipif(
    shutil.which("jq") is None and not os.environ.get("CI"),
    reason="the merge step runs jq",
)

GRADE_STEP = "Grade against baseline"
DISPATCH_STEP = "Run agent pairs in isolation"
STAGE_STEP = "Stage the skills session"
SKILLS_STEP = "Run the skills session"
MERGE_STEP = "Merge replayed, agent and skills actuals"
SEAL_STEP = "Seal the expected corpus"
RESTORE_STEP = "Restore read access to the expected corpus"
# The steps that may name the answer key: the grader reads it, the seal and restore steps lock it.
MAY_NAME_THE_ANSWER_KEY = (GRADE_STEP, SEAL_STEP, RESTORE_STEP)
ANSWER_KEY_MARKER = "THE-ANSWER-KEY"


def _job() -> dict:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]["live-gate"]


def _steps() -> list[dict]:
    return _job()["steps"]


def _step(name_part: str) -> dict:
    (step,) = [s for s in _steps() if name_part in s.get("name", "")]
    return step


def _bash(script: str, cwd: Path, env: dict) -> subprocess.CompletedProcess:
    script = script.replace("python3 ", f"{sys.executable} ")
    return subprocess.run(
        ["bash", "-e", "-c", script],
        cwd=cwd,
        env={**os.environ, **env},
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )


def _flag_values(script: str, flag: str) -> list[str]:
    """The arguments of `flag` in the skills step's `claude` command."""
    command = script[script.index("env -i") :].split("\n            || echo")[0]
    tokens = shlex.split(command.rstrip("\\ \n").replace("\\\n", " "))
    assert flag in tokens, f"{flag} is not in the claude command"
    values = []
    for token in tokens[tokens.index(flag) + 1 :]:
        if token.startswith("--"):
            break
        values.append(token)
    return values


def _rule_covers(rule: str, path: str, env: dict) -> bool:
    """True when the permission rule's path pattern covers `path`.

    `//x` is the absolute path `/x`, and `~/x` is under the home directory.
    """
    pattern = rule[rule.index("(") + 1 : -1]
    for name, value in env.items():
        pattern = pattern.replace("${" + name + "}", value)
    if pattern.startswith("~/"):
        pattern = env["HOME"] + pattern[1:]
    elif pattern.startswith("//"):
        pattern = pattern[1:]
    return fnmatch.fnmatch(path, pattern.replace("**", "*"))


@pytest.mark.parametrize(
    "step", [s for s in _steps() if "run" in s], ids=lambda s: s.get("name", "?")
)
def test_every_live_gate_shell_step_parses(step):
    result = subprocess.run(
        ["bash", "-n"], input=step["run"], capture_output=True, text=True, check=False
    )

    assert result.returncode == 0, result.stderr


class TestTheAnswerKeyStaysOutOfTheDispatch:
    def test_no_live_gate_step_but_the_grade_and_the_seal_and_restore_names_the_answer_key(
        self,
    ):
        offenders = [
            step.get("name")
            for step in _steps()
            if ANSWER_KEY in json.dumps(step)
            and not step.get("name", "").startswith(MAY_NAME_THE_ANSWER_KEY)
        ]

        assert offenders == []

    def test_no_step_links_the_corpus_into_the_checkout_for_the_agents_to_read(self):
        for step in _steps():
            assert "ln -s" not in step.get("run", ""), step.get("name")
            assert ".claude/evals" not in json.dumps(step), step.get("name")

    def test_agent_pairs_are_dispatched_by_the_live_gate_script_with_a_plan_and_limits(
        self,
    ):
        step = _step(DISPATCH_STEP)

        assert "scripts/eval_live_gate.py" in step["run"]
        for flag in (
            "--plan plan.json",
            "--out agent-actuals.json",
            "--jobs",
            "--max-pairs",
        ):
            assert flag in step["run"]

    def test_both_dispatch_steps_set_a_timeout(self):
        for name in (DISPATCH_STEP, SKILLS_STEP):
            minutes = _step(name).get("timeout-minutes")
            assert isinstance(minutes, int) and minutes > 0, name

    def test_a_refused_or_crashed_dispatch_fails_the_job_instead_of_grading_an_empty_run(
        self,
    ):
        assert "||" not in _step(DISPATCH_STEP)["run"]

    def test_the_checkout_does_not_leave_the_token_in_git_config(self):
        checkout = _steps()[0]

        assert checkout["uses"].startswith("actions/checkout")
        assert checkout["with"]["persist-credentials"] is False


class TestTheSkillsSessionIsConfined:
    def test_it_runs_in_the_private_directory_with_one_credential(self):
        script = _step(SKILLS_STEP)["run"]

        assert 'cd "$SKILLS_DIR"' in script
        assert "env -i" in script
        assert "ANTHROPIC_API_KEY=" in script
        assert "GITHUB_TOKEN" not in script

    def test_the_tool_set_is_capped_and_there_is_no_shell(self):
        script = _step(SKILLS_STEP)["run"]

        assert _flag_values(script, "--tools") == ["Read,Glob,Grep,Write,Skill"]
        assert _flag_values(script, "--permission-mode") == ["default"]
        assert "Bash" in _flag_values(script, "--disallowedTools")
        assert "Bash" not in " ".join(_flag_values(script, "--allowedTools"))

    def test_no_allow_rule_approves_a_tool_for_every_path(self):
        allowed = _flag_values(_step(SKILLS_STEP)["run"], "--allowedTools")

        for bare in ("Read", "Glob", "Grep", "Write"):
            assert bare not in allowed, f"a bare {bare} rule would approve any path"
        assert "Write(skills-actuals.json)" in allowed

    @pytest.mark.parametrize("tool", ["Read", "Glob", "Grep"])
    def test_the_checkout_is_denied_to_every_file_reading_tool(self, tool):
        script = _step(SKILLS_STEP)["run"]

        # `/` plus an absolute path: this repo's settings spell /Users/x as `//Users/x`.
        assert f"{tool}(/${{GITHUB_WORKSPACE}}/**)" in _flag_values(
            script, "--disallowedTools"
        )
        assert "///" not in script

    @pytest.mark.parametrize(
        "rule",
        [
            "Read(//proc/**)",
            "Grep(//proc/**)",
            "Glob(//proc/**)",
            "Read(//dev/fd/**)",
            "Grep(//dev/fd/**)",
            "Read(~/.claude/plugins/marketplaces/**)",
            "Write(/${GITHUB_WORKSPACE}/**)",
            "Write(/${RUNNER_TEMP}/_runner_file_commands/**)",
            "Write(~/.claude/**)",
            "Write(~/.ssh/**)",
        ],
    )
    def test_the_hardening_deny_rules_are_present(self, rule):
        assert rule in _flag_values(_step(SKILLS_STEP)["run"], "--disallowedTools")

    def test_no_write_deny_rule_covers_the_result_file(self):
        """The session directory is under RUNNER_TEMP, which is under the runner's home."""
        env = {
            "GITHUB_WORKSPACE": "/home/runner/work/repo/repo",
            "RUNNER_TEMP": "/home/runner/work/_temp",
            "HOME": "/home/runner",
        }
        result = f"{env['RUNNER_TEMP']}/skills-session-AbC123/skills-actuals.json"
        denied = _flag_values(_step(SKILLS_STEP)["run"], "--disallowedTools")

        assert _rule_covers("Write(~/**)", result, env), "the check can fail"
        covering = [
            rule
            for rule in denied
            if rule.startswith("Write(") and _rule_covers(rule, result, env)
        ]
        assert covering == []

    def test_the_answer_key_is_sealed_before_the_session_and_restored_after_it_even_on_failure(
        self,
    ):
        names = [s.get("name", "") for s in _steps()]
        position = {
            key: next(i for i, n in enumerate(names) if key in n)
            for key in (SEAL_STEP, SKILLS_STEP, RESTORE_STEP, MERGE_STEP, GRADE_STEP)
        }

        assert (
            position[SEAL_STEP]
            < position[SKILLS_STEP]
            < position[RESTORE_STEP]
            < position[MERGE_STEP]
            < position[GRADE_STEP]
        )
        assert "always()" in _step(RESTORE_STEP)["if"]
        assert "chmod" in _step(SEAL_STEP)["run"]

    @pytest.mark.skipif(os.geteuid() == 0, reason="root reads any file")
    def test_the_seal_makes_the_corpus_unreadable_and_the_restore_makes_it_readable(
        self, tmp_path
    ):
        expected = tmp_path / "evals" / "expected"
        expected.mkdir(parents=True)
        entry = expected / "x.json"
        entry.write_text("{}")

        sealed = _bash(_step(SEAL_STEP)["run"], tmp_path, {})
        try:
            assert sealed.returncode == 0, sealed.stderr
            with pytest.raises(PermissionError):
                entry.read_text()
            with pytest.raises(PermissionError):
                list(expected.iterdir())
        finally:
            restored = _bash(_step(RESTORE_STEP)["run"], tmp_path, {})
        assert restored.returncode == 0, restored.stderr
        assert entry.read_text() == "{}"
        assert [p.name for p in expected.iterdir()] == ["x.json"]

    def test_the_prompt_says_a_fixture_name_starts_with_the_stem_not_that_it_is_the_stem(
        self,
    ):
        script = _step(SKILLS_STEP)["run"]

        assert "whose name is the stem" not in script
        assert "starts with the stem" in script


class TestStagingTheSkillsSession:
    """Runs the staging step against a tiny corpus in a temp directory, with a copy of the scripts."""

    def _stage(
        self,
        tmp_path: Path,
        skills_by_stem: dict[str, list[str]],
        plan: dict,
        stem_files: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess:
        """Build the corpus and run the step; `stem_files` maps a stem to the expected file name."""
        scripts = tmp_path / "scripts"
        ignore = shutil.ignore_patterns("__pycache__")
        for name in ("eval_graders", "lib/model_effort"):
            shutil.copytree(REPO_ROOT / "scripts" / name, scripts / name, ignore=ignore)
        for name in ("eval_live_gate.py", "eval_grade.py"):
            shutil.copy(REPO_ROOT / "scripts" / name, scripts / name)
        expected = tmp_path / "evals" / "expected"
        fixtures = tmp_path / "evals" / "fixtures"
        expected.mkdir(parents=True)
        fixtures.mkdir()
        for stem, skills in skills_by_stem.items():
            entry = {
                "fixture": f"{stem}.md",
                "applicableSkills": skills,
                "skills": {skill: {"gates": [ANSWER_KEY_MARKER]} for skill in skills},
            }
            file_name = (stem_files or {}).get(stem, f"{stem}.json")
            (expected / file_name).write_text(json.dumps(entry), encoding="utf-8")
            (fixtures / f"{stem}.md").write_text(f"# {stem}\n", encoding="utf-8")
        (tmp_path / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
        (tmp_path / "runner").mkdir()
        return _bash(
            _step(STAGE_STEP)["run"],
            tmp_path,
            {
                "RUNNER_TEMP": str(tmp_path / "runner"),
                "GITHUB_OUTPUT": str(tmp_path / "github-output"),
                "ONLY": "",
            },
        )

    def _staged_dir(self, tmp_path: Path) -> Path:
        values = dict(
            line.split("=", 1)
            for line in (tmp_path / "github-output").read_text().splitlines()
        )
        return Path(values["dir"])

    def test_the_staged_tree_holds_the_missed_pairs_fixtures_and_manifest_and_no_answer_key(
        self, tmp_path
    ):
        plan = {"hits": ["skill-hit::tdd"], "misses": ["skill-miss::tdd"]}

        result = self._stage(
            tmp_path, {"skill-miss": ["tdd"], "skill-hit": ["tdd"]}, plan
        )

        assert result.returncode == 0, result.stdout + result.stderr
        staged = self._staged_dir(tmp_path)
        assert (tmp_path / "runner") in staged.parents
        files = sorted(
            str(p.relative_to(staged)) for p in staged.rglob("*") if p.is_file()
        )
        assert files == ["fixtures/skill-miss.md", "manifest.json"]
        assert json.loads((staged / "manifest.json").read_text()) == {
            "skill-miss": ["tdd"]
        }
        for path in staged.rglob("*"):
            assert "expected" not in path.relative_to(staged).parts
            if path.is_file():
                assert ANSWER_KEY_MARKER not in path.read_text()

    def test_a_plan_with_no_skills_miss_stages_an_empty_manifest(self, tmp_path):
        result = self._stage(
            tmp_path, {"skill-hit": ["tdd"]}, {"hits": [], "misses": []}
        )

        assert result.returncode == 0, result.stdout + result.stderr
        assert (
            json.loads((self._staged_dir(tmp_path) / "manifest.json").read_text()) == {}
        )
        assert "count=0" in (tmp_path / "github-output").read_text()

    @pytest.mark.parametrize(
        ("stem", "file_name"),
        [
            ("..x", "..x.json"),
            (".hidden", ".hidden.json"),
            ("-flag", "-flag.json"),
            ("two words", "two words.json"),
        ],
    )
    def test_a_stem_that_is_not_a_plain_name_fails_the_step_before_copying_the_answer_key(
        self, tmp_path, stem, file_name
    ):
        plan = {"hits": [], "misses": [f"{stem}::tdd"]}

        result = self._stage(
            tmp_path, {stem: ["tdd"]}, plan, stem_files={stem: file_name}
        )

        assert result.returncode != 0, result.stdout
        assert "bad fixture stem" in result.stdout
        for path in (tmp_path / "runner").rglob("*"):
            if path.is_file():
                assert ANSWER_KEY_MARKER not in path.read_text(errors="ignore")


def _merge(
    tmp_path: Path,
    replay: dict,
    agents: dict,
    skills: dict | list | None,
    manifest: dict | None = None,
) -> dict:
    """Run the merge step on the three sources; return the actuals.json it wrote."""
    skills_dir = tmp_path / "skills-session"
    skills_dir.mkdir(exist_ok=True)
    (tmp_path / "replay.json").write_text(json.dumps(replay))
    (tmp_path / "agent-actuals.json").write_text(json.dumps(agents))
    if manifest is None:
        manifest = {
            stem: ["tdd"] for stem in (skills if isinstance(skills, dict) else {})
        }
    (skills_dir / "manifest.json").write_text(json.dumps(manifest))
    if skills is not None:
        (skills_dir / "skills-actuals.json").write_text(json.dumps(skills))
    result = _bash(_step(MERGE_STEP)["run"], tmp_path, {"SKILLS_DIR": str(skills_dir)})
    assert result.returncode == 0, result.stdout + result.stderr
    return json.loads((tmp_path / "actuals.json").read_text())


@NEEDS_JQ
class TestOneMergedActualsFile:
    def test_a_replayed_pair_a_live_agent_pair_and_a_skills_pair_land_in_one_file(
        self, tmp_path
    ):
        replay = {"cached": {"agents": {"critic": {"status": "pass", "issues": []}}}}
        agents = {
            "live": {
                "agents": {"critic": {"verdict": "approve", "n": [1, {"a": None}]}}
            }
        }
        skills = {
            "skilled": {
                "skills": {"tdd": {"report": "r", "gates": ["A"], "layers": []}}
            }
        }

        merged = _merge(tmp_path, replay, agents, skills)

        assert merged == {**replay, **agents, **skills}

    def test_pairs_of_one_stem_from_different_sources_are_both_kept(self, tmp_path):
        replay = {"shared": {"agents": {"old": {"status": "pass"}}}}
        agents = {"shared": {"agents": {"new": {"status": "fail"}}}}
        skills = {"shared": {"skills": {"tdd": {"report": "r"}}}}

        merged = _merge(tmp_path, replay, agents, skills)

        assert merged == {
            "shared": {
                "agents": {"old": {"status": "pass"}, "new": {"status": "fail"}},
                "skills": {"tdd": {"report": "r"}},
            }
        }

    def test_a_fresh_pair_replaces_its_cached_copy_whole_not_key_by_key(self, tmp_path):
        replay = {"s": {"agents": {"a": {"status": "pass", "stale": "key"}}}}
        agents = {"s": {"agents": {"a": {"status": "fail"}}}}

        merged = _merge(tmp_path, replay, agents, None)

        assert merged == agents

    def test_a_missing_skills_source_is_empty_not_an_error(self, tmp_path):
        agents = {"s": {"agents": {"a": {"status": "pass"}}}}

        merged = _merge(tmp_path, {}, agents, None)

        assert merged == agents

    def test_an_unparseable_agent_source_is_empty_not_an_error(self, tmp_path):
        _merge(tmp_path, {}, {"s": {"agents": {"a": {"status": "pass"}}}}, None)
        (tmp_path / "agent-actuals.json").write_text("not json")

        again = _bash(
            _step(MERGE_STEP)["run"],
            tmp_path,
            {"SKILLS_DIR": str(tmp_path / "skills-session")},
        )

        assert again.returncode == 0, again.stderr
        assert json.loads((tmp_path / "actuals.json").read_text()) == {}

    def test_a_harness_error_record_in_the_agent_source_is_kept(self, tmp_path):
        agents = {"s": {"agents": {"a": {"harness_error": {"class": "timeout"}}}}}

        merged = _merge(tmp_path, {}, agents, None)

        assert merged == agents


@NEEDS_JQ
class TestEachSourceIsLimitedToItsOwnBlock:
    """The skills session is a model writing a file: it gets one block, for the pairs it was given."""

    def test_a_skills_file_cannot_write_an_agents_block(self, tmp_path):
        skills = {
            "skilled": {
                "skills": {"tdd": {"report": "r"}},
                "agents": {"critic": {"status": "pass"}},
            }
        }

        merged = _merge(tmp_path, {}, {}, skills)

        assert merged == {"skilled": {"skills": {"tdd": {"report": "r"}}}}

    def test_a_skills_file_cannot_overwrite_an_agent_pair_by_naming_its_stem(
        self, tmp_path
    ):
        agents = {"live": {"agents": {"critic": {"status": "fail"}}}}
        skills = {"live": {"agents": {"critic": {"status": "pass"}}}}

        merged = _merge(tmp_path, {}, agents, skills, manifest={"other": ["tdd"]})

        assert merged == agents

    def test_a_skills_stem_the_manifest_did_not_list_is_dropped(self, tmp_path):
        skills = {
            "listed": {"skills": {"tdd": {"report": "r"}}},
            "invented": {"skills": {"tdd": {"report": "r"}}},
        }

        merged = _merge(tmp_path, {}, {}, skills, manifest={"listed": ["tdd"]})

        assert merged == {"listed": {"skills": {"tdd": {"report": "r"}}}}

    def test_a_skill_the_manifest_did_not_list_for_a_listed_stem_is_dropped(
        self, tmp_path
    ):
        """A stem with a missed skill and a cached one: only the missed skill may be written."""
        skills = {
            "stem": {
                "skills": {"missed": {"report": "r"}, "cached": {"report": "forged"}}
            }
        }

        merged = _merge(tmp_path, {}, {}, skills, manifest={"stem": ["missed"]})

        assert merged == {"stem": {"skills": {"missed": {"report": "r"}}}}

    def test_a_skills_entry_cannot_carry_a_harness_error_record(self, tmp_path):
        skills = {
            "skilled": {
                "skills": {
                    "tdd": {"harness_error": {"class": "timeout"}},
                    "plan": {"report": "r"},
                }
            }
        }

        merged = _merge(tmp_path, {}, {}, skills, manifest={"skilled": ["tdd", "plan"]})

        assert merged == {"skilled": {"skills": {"plan": {"report": "r"}}}}

    def test_an_agents_file_cannot_write_a_skills_block(self, tmp_path):
        agents = {
            "live": {
                "agents": {"critic": {"status": "pass"}},
                "skills": {"tdd": {"report": "forged"}},
            }
        }

        merged = _merge(tmp_path, {}, agents, None)

        assert merged == {"live": {"agents": {"critic": {"status": "pass"}}}}

    @pytest.mark.parametrize(
        "skills",
        [
            {"skilled": None},
            {"skilled": ["not", "an", "object"]},
            {"skilled": {"skills": ["not", "an", "object"]}},
            {"skilled": {"skills": {"tdd": "a string"}}},
            {"skilled": {"skills": {"tdd": None}}},
            {"skilled": {"skills": None}},
        ],
        ids=[
            "null-stem",
            "array-stem",
            "array-block",
            "string-entry",
            "null-entry",
            "null-block",
        ],
    )
    def test_a_malformed_skills_file_is_dropped_without_failing_the_merge_or_the_good_pairs(
        self, tmp_path, skills
    ):
        agents = {"live": {"agents": {"critic": {"status": "pass"}}}}

        merged = _merge(tmp_path, {}, agents, skills, manifest={"skilled": ["tdd"]})

        assert merged == agents

    def test_a_skills_file_that_is_a_json_array_counts_as_empty(self, tmp_path):
        agents = {"s": {"agents": {"a": {"status": "pass"}}}}

        merged = _merge(tmp_path, {}, agents, ["x"])

        assert merged == agents


class TestPartialResultsAfterATimeout:
    def test_the_merge_and_grade_steps_run_after_a_failed_dispatch_but_not_after_a_cancel(
        self,
    ):
        for name in (MERGE_STEP, GRADE_STEP):
            condition = _step(name)["if"]
            assert "!cancelled()" in condition, name
            assert "run_live == 'true'" in condition, name

    def test_a_dispatch_that_timed_out_still_fails_the_job(self):
        # The dispatch steps have no `continue-on-error`, so grading their partial
        # output cannot turn the job green.
        for name in (DISPATCH_STEP, SKILLS_STEP):
            assert "continue-on-error" not in _step(name), name


class TestDispatcherEditsBustReplayedPasses:
    def _full_run_pattern(self) -> re.Pattern:
        script = _step("Detect changed eval targets")["run"]
        (pattern,) = re.findall(r"grep -qE '(\^\([^']*\))'", script)
        return re.compile(pattern)

    @pytest.mark.parametrize(
        "path",
        [
            "scripts/eval_live_gate.py",
            "scripts/lib/model_effort/dispatch.py",
            "scripts/eval_grade.py",
            "scripts/eval_cache.py",
            "plugins/dev-team/hooks/lib/minimal_yaml.py",
            "plugins/dev-team/skills/headless-run/scripts/isolated_dispatch.py",
            "plugins/marketplace-dev/scripts/validate_agent_contract.py",
        ],
    )
    def test_a_change_to_the_dispatcher_or_grader_runs_every_pair(self, path):
        assert self._full_run_pattern().search(path)

    def test_a_change_to_one_agent_stays_scoped(self):
        assert not self._full_run_pattern().search("plugins/dev-team/agents/x.md")
