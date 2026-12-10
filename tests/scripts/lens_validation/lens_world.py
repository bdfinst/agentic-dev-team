"""A throwaway repo slice for the lens-validation run: expected entries, fixtures and a runs dir.

The agents, pricing and output contract are the shipped ones, so a run plans
against the real lens frontmatter. Only the corpus (`evals/expected`,
`evals/fixtures`) and the knowledge directory are small stand-ins.
"""

from __future__ import annotations

import dataclasses
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import ab_harness_path  # noqa: F401  (puts the harness packages on sys.path first)
import model_effort_ab
from ab_inputs import FixedRng
from lens_artifacts import LENS
from model_effort import paths

OTHER_LENS = "test-review"
FINDING_CASES = ("lost-update-a", "lost-update-b")
CLEAN_CASE = "guarded-counter"
OUTSIDE_CASE = "weak-assertion"
NOW = datetime(2026, 12, 9, 10, 0, 0, tzinfo=timezone.utc)


def finding_block(keyword: str) -> dict:
    return {
        "grader": "finding_ids",
        "requiredFields": ["issues"],
        "findingFields": ["issues"],
        "expectedFindingIds": [
            {"id": "planted", "fields": ["issues"], "anyOf": [keyword]}
        ],
    }


def write_case(root: Path, stem: str, lens: str, block: dict) -> None:
    entry = {"fixture": stem, "applicableAgents": [lens], "agents": {lens: block}}
    (root / "expected" / f"{stem}.json").write_text(json.dumps(entry), encoding="utf-8")
    (root / "fixtures" / f"{stem}.py").write_text(
        f"# body of {stem}\n", encoding="utf-8"
    )


@dataclass
class LensWorld:
    root: Path
    deps: model_effort_ab.Deps

    @property
    def runs_dir(self) -> Path:
        return self.root / "runs"

    @property
    def approvals_dir(self) -> Path:
        return self.root / "approvals"

    @property
    def estimates_dir(self) -> Path:
        return self.root / "estimates"

    @property
    def trial_costs_path(self) -> Path:
        """Where a test puts its trial costs; no file there means every cost is modelled."""
        return self.root / "trial-costs.json"

    @property
    def path_flags(self) -> list[str]:
        """The flags that point a run at this world's directories, never at the repo's."""
        return [
            "--runs-dir",
            str(self.runs_dir),
            "--approvals-dir",
            str(self.approvals_dir),
            "--estimates-dir",
            str(self.estimates_dir),
            "--trial-costs",
            str(self.trial_costs_path),
        ]

    @property
    def stub_dir(self) -> Path:
        return self.root / "stub"

    @property
    def artifacts(self) -> list[Path]:
        return sorted(self.runs_dir.iterdir())

    def written(self, index: int = 0) -> dict:
        return json.loads(self.artifacts[index].read_text(encoding="utf-8"))


def build_world(root: Path) -> LensWorld:
    """Create the corpus, fixtures and runs directory under `root` and deps that read them."""
    for name in ("expected", "fixtures", "runs", "stub", "plugin/knowledge"):
        (root / name).mkdir(parents=True)
    (root / "plugin" / "knowledge" / "note.md").write_text("note", encoding="utf-8")
    for stem in FINDING_CASES:
        write_case(root, stem, LENS, finding_block("race"))
    write_case(root, CLEAN_CASE, LENS, {"expectedStatus": "pass"})
    write_case(root, OUTSIDE_CASE, OTHER_LENS, finding_block("assert"))
    eval_paths = dataclasses.replace(
        paths.EvalPaths.default(),
        expected_dir=root / "expected",
        fixtures_dir=root / "fixtures",
        plugin_root=root / "plugin",
    )
    deps = model_effort_ab.Deps(
        clock=lambda: NOW,
        rng=FixedRng(),
        read_git_sha=lambda: "abc123",
        eval_paths=eval_paths,
    )
    return LensWorld(root, deps)
