"""Structure of the live gate in .github/workflows/agent-eval.yml: no step but the grader reads the answer key.

The workflow is parsed as YAML. Steps whose shell body is the unit under test (the skills staging
and the actuals merge) are run for real, in a temp directory, with the repo's scripts and corpus.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from _repo_root import REPO_ROOT

WORKFLOW = REPO_ROOT / ".github" / "workflows" / "agent-eval.yml"
REAL_EXPECTED = REPO_ROOT / "evals" / "expected"
REAL_FIXTURES = REPO_ROOT / "evals" / "fixtures"
ANSWER_KEY = "evals/expected"
NEEDS_JQ = pytest.mark.skipif(
    shutil.which("jq") is None, reason="the merge step runs jq"
)


def _steps() -> list[dict]:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]["live-gate"][
        "steps"
    ]


def _step(name_part: str) -> dict:
    (step,) = [s for s in _steps() if name_part in s.get("name", "")]
    return step


GRADE_STEP = "Grade against baseline"
DISPATCH_STEP = "Run agent pairs in isolation"
STAGE_STEP = "Stage the skills session"
SKILLS_STEP = "Run the skills session"
MERGE_STEP = "Merge replayed, agent and skills actuals"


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


@pytest.mark.parametrize(
    "step", [s for s in _steps() if "run" in s], ids=lambda s: s.get("name", "?")
)
def test_every_live_gate_shell_step_parses(step):
    result = subprocess.run(
        ["bash", "-n"], input=step["run"], capture_output=True, text=True, check=False
    )

    assert result.returncode == 0, result.stderr


class TestTheAnswerKeyStaysOutOfTheDispatch:
    def test_no_live_gate_step_but_the_grade_names_the_answer_key(
        self,
    ):
        offenders = [
            step.get("name")
            for step in _steps()
            if ANSWER_KEY in json.dumps(step)
            and not step.get("name", "").startswith(GRADE_STEP)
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


class TestTheSkillsSessionIsConfined:
    def test_it_runs_in_the_private_directory_with_one_credential_and_no_shell_tool(
        self,
    ):
        script = _step(SKILLS_STEP)["run"]

        assert 'cd "$SKILLS_DIR"' in script
        assert "env -i" in script
        assert "ANTHROPIC_API_KEY=" in script
        assert "GITHUB_TOKEN" not in script
        allowed = script.split("--allowedTools")[1].split("--")[0]
        assert "Bash" not in allowed
        assert "--disallowedTools" in script
        assert "Bash" in script.split("--disallowedTools")[1]
        assert "Write(skills-actuals.json)" in allowed

    def _stage(self, tmp_path: Path, plan: dict, only: str = "") -> tuple[Path, Path]:
        (tmp_path / "scripts").symlink_to(REPO_ROOT / "scripts")
        (tmp_path / "evals").symlink_to(REPO_ROOT / "evals")
        (tmp_path / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
        runner_temp = tmp_path / "runner"
        runner_temp.mkdir()
        output = tmp_path / "github-output"
        result = _bash(
            _step(STAGE_STEP)["run"],
            tmp_path,
            {
                "RUNNER_TEMP": str(runner_temp),
                "GITHUB_OUTPUT": str(output),
                "ONLY": only,
            },
        )
        assert result.returncode == 0, result.stdout + result.stderr
        values = dict(line.split("=", 1) for line in output.read_text().splitlines())
        return Path(values["dir"]), runner_temp

    def _skills_pairs(self) -> list[tuple[str, str]]:
        pairs = []
        for path in sorted(REAL_EXPECTED.glob("*.json")):
            pairs += [
                (path.stem, name)
                for name in json.loads(path.read_text()).get("skills", {})
            ]
        return pairs

    def test_the_staged_tree_holds_the_skills_fixtures_and_manifest_and_no_expected_file(
        self, tmp_path
    ):
        (miss_stem, miss_skill), (hit_stem, hit_skill) = self._skills_pairs()[:2]
        assert miss_stem != hit_stem
        plan = {
            "hits": [f"{hit_stem}::{hit_skill}"],
            "misses": [f"{miss_stem}::{miss_skill}"],
        }

        staged, runner_temp = self._stage(tmp_path, plan)

        assert runner_temp in staged.parents
        assert sorted(p.name for p in staged.iterdir()) == ["fixtures", "manifest.json"]
        manifest = json.loads((staged / "manifest.json").read_text())
        assert manifest == {miss_stem: [miss_skill]}
        fixtures = sorted(p.name for p in (staged / "fixtures").iterdir())
        assert fixtures
        assert all(
            name == miss_stem or name.startswith(f"{miss_stem}.") for name in fixtures
        )
        assert not [
            p for p in staged.rglob("*") if "expected" in p.relative_to(staged).parts
        ]
        assert not [p for p in staged.rglob("*.json") if p.name != "manifest.json"]

    def test_no_skills_miss_stages_nothing_for_the_session_to_run(self, tmp_path):
        staged, _ = self._stage(tmp_path, {"hits": [], "misses": []})

        assert json.loads((staged / "manifest.json").read_text()) == {}


@NEEDS_JQ
class TestOneMergedActualsFile:
    def _merge(self, tmp_path: Path, replay: dict, agents: dict, skills: dict | None):
        skills_dir = tmp_path / "skills-session"
        skills_dir.mkdir()
        (tmp_path / "replay.json").write_text(json.dumps(replay))
        (tmp_path / "agent-actuals.json").write_text(json.dumps(agents))
        if skills is not None:
            (skills_dir / "skills-actuals.json").write_text(json.dumps(skills))
        result = _bash(
            _step(MERGE_STEP)["run"], tmp_path, {"SKILLS_DIR": str(skills_dir)}
        )
        assert result.returncode == 0, result.stdout + result.stderr
        return json.loads((tmp_path / "actuals.json").read_text())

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

        merged = self._merge(tmp_path, replay, agents, skills)

        assert merged == {**replay, **agents, **skills}

    def test_pairs_of_one_stem_from_different_sources_are_both_kept(self, tmp_path):
        replay = {"shared": {"agents": {"old": {"status": "pass"}}}}
        agents = {"shared": {"agents": {"new": {"status": "fail"}}}}
        skills = {"shared": {"skills": {"tdd": {"report": "r"}}}}

        merged = self._merge(tmp_path, replay, agents, skills)

        assert merged == {
            "shared": {
                "agents": {"old": {"status": "pass"}, "new": {"status": "fail"}},
                "skills": {"tdd": {"report": "r"}},
            }
        }

    def test_a_fresh_pair_replaces_its_cached_copy_whole_not_key_by_key(self, tmp_path):
        replay = {"s": {"agents": {"a": {"status": "pass", "stale": "key"}}}}
        agents = {"s": {"agents": {"a": {"status": "fail"}}}}

        merged = self._merge(tmp_path, replay, agents, None)

        assert merged == agents

    def test_a_missing_or_unparseable_source_is_empty_not_an_error(self, tmp_path):
        merged = self._merge(
            tmp_path, {}, {"s": {"agents": {"a": {"status": "pass"}}}}, None
        )
        (tmp_path / "agent-actuals.json").write_text("not json")
        again = _bash(
            _step(MERGE_STEP)["run"],
            tmp_path,
            {"SKILLS_DIR": str(tmp_path / "skills-session")},
        )

        assert merged == {"s": {"agents": {"a": {"status": "pass"}}}}
        assert again.returncode == 0, again.stderr
        assert json.loads((tmp_path / "actuals.json").read_text()) == {}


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
        ],
    )
    def test_a_change_to_the_dispatcher_or_grader_runs_every_pair(self, path):
        assert self._full_run_pattern().search(path)

    def test_a_change_to_one_agent_stays_scoped(self):
        assert not self._full_run_pattern().search("plugins/dev-team/agents/x.md")
