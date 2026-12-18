"""vet's knowledge cards stay complete, current, in budget, and in step with
dev-team's lens resolver (#2664 AC 2, 3, 4, 6)."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys

import pytest

from _repo_root import REPO_ROOT

DEV_TEAM_SCRIPTS = REPO_ROOT / "plugins" / "dev-team" / "scripts"
if str(DEV_TEAM_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(DEV_TEAM_SCRIPTS))
import select_lenses


def _load(name: str, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


sc = _load(
    "vet_select_cards", REPO_ROOT / "plugins" / "vet" / "scripts" / "select_cards.py"
)
builder = _load("vet_build_cards", REPO_ROOT / "scripts" / "vet_build_cards.py")
CARDS = sc.load_cards(sc.DEFAULT_CARDS_DIR)

#: Recorded change sets: each is a list of changed paths, plus the added paths.
RECORDED_DIFFS = {
    "docs-only": (["README.md", "docs/guide.md", "CHANGELOG.md"], set()),
    "python-backend": (["src/orders/service.py", "src/orders/repo.py"], set()),
    "python-with-tests": (["src/orders/service.py", "tests/test_service.py"], set()),
    "react-new-component": (
        ["src/ui/Cart.tsx", "src/ui/Cart.test.tsx", "src/ui/cart.css"],
        {"src/ui/Cart.tsx"},
    ),
    "react-edit-component": (["src/ui/Cart.tsx"], set()),
    "vue-and-node": (["web/App.vue", "server/index.js", "package.json"], set()),
    "html-page": (["public/index.html"], set()),
    "claude-config": (["plugins/x/agents/a.md", "CLAUDE.md"], set()),
    "lockfile-only": (["package-lock.json", "pnpm-lock.yaml"], set()),
    "java-test": (["src/test/java/CartTest.java"], set()),
}


def test_every_in_scope_lens_has_exactly_one_card():
    assert sorted(c.lens for c in CARDS) == builder.in_scope_lenses()


def test_cards_match_their_dev_team_source():
    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "vet_build_cards.py"), "--check"],
        capture_output=True, text=True, timeout=120, check=False,
    )  # fmt: skip
    assert proc.returncode == 0, proc.stderr


def test_no_tool_checked_rule_stays_in_a_checklist():
    offenders = [
        f"{c.lens}: {line.strip()}"
        for c in CARDS
        for line in c.path.read_text(encoding="utf-8").splitlines()
        if builder._MECHANICAL_RULE_RE.search(line)
    ]
    assert offenders == []


def test_split_tool_checked_moves_rule_items_and_drops_empty_groups():
    kept, rules = builder.split_tool_checked(
        [
            "Arrays:",
            "",
            "- `.push()` [MECHANICAL] rule: functional/immutable-data",
            "- `.pop()` [MECHANICAL] rule: functional/immutable-data",
            "",
            "Globals:",
            "",
            "- `window.*` mutations [MECHANICAL] no rule: not covered",
        ]
    )
    assert rules == ["functional/immutable-data"]
    assert kept == [
        "Globals:",
        "",
        "- `window.*` mutations [MECHANICAL] no rule: not covered",
    ]


@pytest.mark.parametrize("card", CARDS, ids=lambda c: c.lens)
def test_card_is_within_card_budget(card):
    assert card.tokens <= sc.CARD_BUDGET


@pytest.mark.parametrize("name", RECORDED_DIFFS)
def test_selected_cards_are_within_partition_budget(name):
    changed, added = RECORDED_DIFFS[name]
    result = sc.select(CARDS, changed, added, REPO_ROOT)
    for partition, tokens in result["partitionTokens"].items():
        assert tokens <= sc.PARTITION_BUDGET, f"{name}/{partition}: {tokens}"


@pytest.mark.parametrize("name", RECORDED_DIFFS)
def test_vet_selects_the_lenses_dev_team_selects(name):
    changed, added = RECORDED_DIFFS[name]
    roster, warnings = select_lenses.build_review_roster(
        select_lenses.DEFAULT_AGENTS_DIR, select_lenses.DEFAULT_REGISTRY
    )
    assert warnings == []
    expected, _ = select_lenses.applicable_lenses(
        changed,
        roster,
        added_files=added,
        test_files=select_lenses.test_file_subset(changed, root=REPO_ROOT),
    )
    result = sc.select(CARDS, changed, added, REPO_ROOT)
    assert sorted(c["lens"] for c in result["cards"]) == sorted(expected)


def test_selection_order_is_stable():
    changed, added = RECORDED_DIFFS["vue-and-node"]
    first = sc.select(CARDS, changed, added, REPO_ROOT)
    second = sc.select(list(reversed(CARDS)), changed, added, REPO_ROOT)
    assert first == second


@pytest.mark.parametrize(
    "name",
    [
        "NON_EXECUTABLE_SKIP_ELIGIBLE",
        "NON_EXECUTABLE_EXTENSIONS",
        "NON_EXECUTABLE_BASENAMES",
    ],
)
def test_ported_constants_match_dev_team(name):
    assert getattr(sc, name) == getattr(select_lenses, name)


bp = _load(
    "vet_build_prompt", REPO_ROOT / "plugins" / "vet" / "scripts" / "build_prompt.py"
)


def test_core_is_within_core_budget():
    assert sc.estimate_tokens(bp.CORE.read_text(encoding="utf-8")) <= bp.CORE_BUDGET


@pytest.mark.parametrize("card", CARDS, ids=lambda c: c.lens)
def test_card_references_ship_with_vet_and_are_indexed(card):
    index = json.loads(bp.REFERENCE_INDEX.read_text(encoding="utf-8"))
    for name in bp.card_references(card.path):
        assert (bp.REFERENCE_DIR / f"{name}.md").is_file(), name
        assert index.get(f"{name}.md"), name


def test_dev_team_gate_maps_each_vet_card_to_its_partitions_vetter():
    """dev-team's PR gate (`review_engine.VET_LENS_PARTITIONS`) credits a
    vetter with exactly the lenses vet has cards for in that partition."""
    hooks_lib = REPO_ROOT / "plugins" / "dev-team" / "hooks" / "lib"
    engine = _load("dev_team_review_engine", hooks_lib / "review_engine.py")
    vetter = {sc.CHANGED_CODE: "changed-code-vetter", sc.SYSTEM: "system-vetter"}
    assert engine.VET_LENS_PARTITIONS == {c.lens: vetter[c.partition] for c in CARDS}
