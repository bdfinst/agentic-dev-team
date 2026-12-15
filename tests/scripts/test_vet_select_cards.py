"""vet's card resolver selects cards by Scope: and reports tokens (#2664 AC 3)."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT

SCRIPT = REPO_ROOT / "plugins" / "vet" / "scripts" / "select_cards.py"
_spec = importlib.util.spec_from_file_location("vet_select_cards", SCRIPT)
sc = importlib.util.module_from_spec(_spec)
sys.modules["vet_select_cards"] = sc
_spec.loader.exec_module(sc)


def _card(cards_dir: Path, lens: str, scope: str, context: str = "full-file") -> Path:
    path = cards_dir / f"{lens}.md"
    path.write_text(
        f"# {lens} card\n\nLens: {lens}\n{scope}\nContext needs: {context}\n\n"
        "## Checklist\n\n- check something\n",
        encoding="utf-8",
    )
    return path


@pytest.fixture
def cards_dir(tmp_path: Path) -> Path:
    d = tmp_path / "cards"
    d.mkdir()
    _card(d, "always-lens", "Scope: always")
    _card(d, "correctness-review", "Scope: always")
    _card(d, "tsx-lens", "Scope:\n- **/*.tsx\n- **/*.jsx")
    _card(d, "added-lens", "Scope: added-only\n- **/*.vue")
    _card(d, "tests-lens", "Scope: test-files")
    _card(d, "demand-lens", "Scope: on-demand")
    _card(d, "system-lens", "Scope: always", context="project-structure")
    return d


def _lenses(cards_dir: Path, changed, added=None, root=None, partition=None):
    result = sc.select(sc.load_cards(cards_dir), changed, added, root, partition)
    return [c["lens"] for c in result["cards"]], result


def test_backend_change_selects_always_cards_in_partition_order(cards_dir):
    lenses, _ = _lenses(cards_dir, ["src/app.py"])
    assert lenses == ["always-lens", "correctness-review", "system-lens"]


def test_glob_scope_matches_by_suffix_at_any_depth(cards_dir):
    lenses, _ = _lenses(cards_dir, ["Button.tsx"])
    assert "tsx-lens" in lenses


def test_docs_only_change_skips_correctness_and_warns(cards_dir):
    lenses, result = _lenses(cards_dir, ["README.md", "docs/guide.md"])
    assert "correctness-review" not in lenses
    assert "skipped-non-executable:correctness-review" in result["warnings"]


def test_functional_config_markdown_is_executable(cards_dir):
    lenses, _ = _lenses(cards_dir, ["plugins/x/agents/a.md"])
    assert "correctness-review" in lenses


def test_added_only_narrows_to_added_files(cards_dir):
    assert "added-lens" not in _lenses(cards_dir, ["A.vue"], added=set())[0]
    assert "added-lens" in _lenses(cards_dir, ["A.vue"], added={"A.vue"})[0]


def test_added_only_without_added_list_matches_and_warns(cards_dir):
    lenses, result = _lenses(cards_dir, ["A.vue"])
    assert "added-lens" in lenses
    assert "unnarrowed-added-only:added-lens" in result["warnings"]


@pytest.mark.parametrize(
    "path",
    ["tests/test_a.py", "a_test.py", "src/a.spec.ts", "src/__tests__/a.js",
     "features/login.feature", "src/FooTest.java"],
)  # fmt: skip
def test_test_files_scope_matches_test_files(cards_dir, path, tmp_path):
    assert "tests-lens" in _lenses(cards_dir, [path], root=tmp_path)[0]


def test_test_files_scope_ignores_non_test_files(cards_dir, tmp_path):
    assert "tests-lens" not in _lenses(cards_dir, ["src/app.py"], root=tmp_path)[0]


def test_csharp_test_detected_by_content(cards_dir, tmp_path):
    (tmp_path / "Calc.cs").write_text("class C { [Fact] void T() {} }")
    (tmp_path / "Prod.cs").write_text("class P {}")
    assert "tests-lens" in _lenses(cards_dir, ["Calc.cs"], root=tmp_path)[0]
    assert "tests-lens" not in _lenses(cards_dir, ["Prod.cs"], root=tmp_path)[0]


def test_unreadable_csharp_file_counts_as_possible_test(cards_dir, tmp_path):
    assert "tests-lens" in _lenses(cards_dir, ["Gone.cs"], root=tmp_path)[0]


def test_on_demand_card_is_never_selected(cards_dir):
    assert "demand-lens" not in _lenses(cards_dir, ["a.py", "a.tsx"])[0]


def test_empty_change_selects_nothing(cards_dir):
    lenses, result = _lenses(cards_dir, [])
    assert (lenses, result["totalTokens"]) == ([], 0)


def test_partition_filter_and_token_totals(cards_dir):
    lenses, result = _lenses(cards_dir, ["a.py"], partition=sc.SYSTEM)
    assert lenses == ["system-lens"]
    tokens = result["cards"][0]["tokens"]
    assert tokens == sc.estimate_tokens((cards_dir / "system-lens.md").read_text())
    assert result["partitionTokens"] == {sc.CHANGED_CODE: 0, sc.SYSTEM: tokens}
    assert result["totalTokens"] == tokens


def test_over_budget_partition_is_warned(cards_dir, monkeypatch):
    monkeypatch.setattr(sc, "PARTITION_BUDGET", 1)
    _, result = _lenses(cards_dir, ["a.py"])
    assert any(w.startswith("over-budget:changed-code:") for w in result["warnings"])


def test_card_without_context_needs_is_rejected(tmp_path):
    (tmp_path / "bad.md").write_text("Lens: bad\nScope: always\n")
    with pytest.raises(sc.CardError):
        sc.load_cards(tmp_path)


def _cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True, text=True, timeout=60, check=False,
    )  # fmt: skip


def test_cli_prints_json_and_exits_zero(cards_dir):
    proc = _cli("--cards-dir", str(cards_dir), "--files", "Button.tsx")
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)
    assert "tsx-lens" in [c["lens"] for c in out["cards"]]
    assert out["totalTokens"] == sum(c["tokens"] for c in out["cards"])


def test_cli_exits_2_on_missing_cards_dir(tmp_path):
    proc = _cli("--cards-dir", str(tmp_path / "missing"), "--files", "a.py")
    assert proc.returncode == 2
    assert "cards directory not found" in proc.stderr


def test_cli_exits_2_on_malformed_card(tmp_path):
    (tmp_path / "bad.md").write_text("no declarations here\n")
    assert _cli("--cards-dir", str(tmp_path), "--files", "a.py").returncode == 2


def _sized(lens: str, tokens: int):
    return sc.Card(lens, Path(f"{lens}.md"), "always", sc.CHANGED_CODE, tokens)


def test_group_cards_packs_in_order_and_isolates_an_oversized_card():
    cards = [_sized("a", 300), _sized("b", 600), _sized("c", 200), _sized("d", 1500)]
    groups = sc.group_cards(cards, 1000)
    assert [[c.lens for c in g] for g in groups] == [["a", "b"], ["c"], ["d"]]


def test_cli_group_budget_reports_each_partitions_groups(cards_dir):
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "--cards-dir", str(cards_dir),
         "--files", "src/app.py", "--group-budget", "1"],
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    groups = json.loads(proc.stdout)["groups"]
    assert groups == {
        "changed-code": [["always-lens"], ["correctness-review"]],
        "system": [["system-lens"]],
    }
