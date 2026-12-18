"""The a11y-review seeds give labelled, single-defect HTML fixtures.

These tests read the real seeds in `evals/fixtures` and generate in memory, so a
drifted seed or a wrong label fails here before it reaches the corpus.
"""

from __future__ import annotations

import json
import re
from html.parser import HTMLParser

import ab_harness_path  # noqa: F401  (puts scripts/ and scripts/lib on sys.path)
import pytest
from _label_checks import agent_headings, label_problems
from eval_fixture_coverage import LENS_VALIDATION_PROFILE, coverage
from eval_fixture_gen_lib.core import SEEDS, MutationError, generate, load_tree
from eval_fixture_gen_lib.mutations_code import a11y_family as a11y
from eval_fixture_gen_lib.mutations_code._site_table import TableSite
from eval_graders.finding_ids import grade_finding_ids
from lens_validation.case_grading import grading_spec

from _repo_root import REPO_ROOT

FIXTURES = REPO_ROOT / "evals" / "fixtures"
EXPECTED = REPO_ROOT / "evals" / "expected"
AGENTS = REPO_ROOT / "plugins" / "dev-team" / "agents"
SEED_COUNT = 10
CODE_FILE = {
    spec.stem: spec.code for spec in a11y.parse_surface_sites(a11y._A11Y_SITES)
}

# The sites whose mutant would not give one unambiguous finding, by reason.
BLOCKED = {
    ("lv-a11y-spa-router", "a11y-announce-drop", 3): "only feedback the save gives",
    ("lv-a11y-article-blog", "a11y-svg-name-drop", 1): "decorative",
    ("lv-a11y-article-blog", "a11y-svg-name-drop", 2): "decorative",
}


def a11y_seeds() -> dict:
    return {s: p for s, p in sorted(SEEDS.items()) if s.startswith("lv-a11y-")}


def site_cases(*, blocked: bool) -> list:
    return [
        pytest.param(stem, kind, index, target, id=f"{stem}-{kind}-{index}")
        for stem, profile in a11y_seeds().items()
        for kind, targets in profile.targets.items()
        if kind not in a11y.CLEAN_KINDS
        for index, target in enumerate(targets, start=1)
        if bool(target.blocked) == blocked
    ]


def make(seed: str, kind: str, index: int | None = None):
    return generate(seed, kind, index, FIXTURES, EXPECTED)


@pytest.mark.parametrize("seed,kind,index,target", site_cases(blocked=False))
def test_a_site_changes_one_hunk_of_the_seed_file_at_its_labelled_line(
    seed, kind, index, target
):
    generated = make(seed, kind, index)

    problems = label_problems(
        load_tree(FIXTURES / seed), generated.tree, target.finding_id
    )

    assert problems == []
    block = generated.entry["agents"][a11y.A11Y]
    assert not grading_spec(a11y.A11Y, generated.entry).expects_no_finding
    assert [f["id"] for f in block["expectedFindingIds"]] == [target.finding_id]
    assert block["_calibration"]["mutation"] == f"{kind}:{index}"
    assert a11y.DEFECT_BY_NAME[kind].provenance in block["_calibration"]["note"]


@pytest.mark.parametrize("seed,kind,index", sorted(BLOCKED))
def test_a_blocked_site_refuses_with_its_reason(seed, kind, index):
    with pytest.raises(MutationError, match=re.escape(BLOCKED[seed, kind, index])):
        make(seed, kind, index)


def _balanced(text: str) -> bool:
    return all(text.count(a) == text.count(b) for a, b in ("()", "[]", "{}"))


def test_no_site_was_split_on_an_arrow_inside_its_own_code():
    """A site's old and new text each keep their brackets balanced.

    The table splits old from new on the first ` => `, so a line of JavaScript
    that holds an arrow function is cut in the middle of its own code, which
    leaves unbalanced brackets in both halves.
    """
    split_inside_code = [
        f"{spec.stem}: {kind}: {site.old!r} => {site.new!r}"
        for spec in a11y.parse_surface_sites(a11y._A11Y_SITES)
        for kind, sites in spec.sites.items()
        for site in sites
        if not site.blocked and not (_balanced(site.old) and _balanced(site.new))
    ]

    assert split_inside_code == []


def test_only_the_declared_sites_are_blocked():
    blocked = {param.values[:3] for param in site_cases(blocked=True)}

    assert blocked == set(BLOCKED)


def test_the_svg_name_drop_sites_of_the_product_gallery_stay_open():
    targets = a11y_seeds()["lv-a11y-product-gallery"].targets["a11y-svg-name-drop"]

    assert targets
    assert [t.blocked for t in targets] == [None] * len(targets)


def test_site_text_that_is_not_in_the_seed_exactly_once_is_blocked():
    text = '<img src="a.png" alt="x"><img src="a.png" alt="x">'
    sites = [
        TableSite('<img src="a.png" alt="x">', "<img>"),
        TableSite("<video>", "<img>"),
    ]

    targets = a11y.defect_targets(
        a11y.DEFECT_BY_NAME["a11y-img-alt-drop"], "x.html", text, sites
    )

    assert [
        ("2 occurrences" in t.blocked, "0 occurrences" in t.blocked) for t in targets
    ] == [
        (True, False),
        (False, True),
    ]


def test_every_declared_seed_is_registered_with_a_clean_expected_entry():
    seeds = a11y_seeds()

    assert len(seeds) == SEED_COUNT
    for stem in seeds:
        entry = json.loads((EXPECTED / f"{stem}.json").read_text(encoding="utf-8"))
        assert grading_spec(a11y.A11Y, entry).expects_no_finding
        assert entry["applicableAgents"] == [a11y.A11Y]


def test_a_finding_id_names_one_site_of_one_seed():
    for stem, profile in a11y_seeds().items():
        ids = [
            t.finding_id
            for targets in profile.targets.values()
            for t in targets
            if t.finding_id
        ]
        assert len(ids) == len(set(ids)), stem


def luminance(color: str) -> float:
    channels = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [
        c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels
    ]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast_on_white(color: str) -> float:
    return 1.05 / (luminance(color) + 0.05)


def test_a_contrast_site_moves_a_color_from_passing_to_failing_on_white():
    targets = [
        pytest.param(stem, index, id=f"{stem}-{index}")
        for stem, profile in a11y_seeds().items()
        for index in range(1, len(profile.targets.get("a11y-contrast-low", ())) + 1)
    ]
    assert targets
    for param in targets:
        stem, index = param.values
        seed = load_tree(FIXTURES / stem)[CODE_FILE[stem]]
        mutant = make(stem, "a11y-contrast-low", index).tree[CODE_FILE[stem]]
        before, after = (
            re.findall(r"color: (#[0-9a-f]{6});", text) for text in (seed, mutant)
        )
        (old,), (new,) = (
            [c for c in before if c not in after],
            [c for c in after if c not in before],
        )
        assert contrast_on_white(old) >= 4.5, (stem, old)
        assert contrast_on_white(new) < 4.5, (stem, new)


class Markup(HTMLParser):
    """The tags and attributes of a page, without its text."""

    def __init__(self):
        super().__init__()
        self.shape: list[tuple] = []

    def handle_starttag(self, tag, attrs):
        self.shape.append((tag, tuple(attrs)))


def markup_of(text: str) -> list[tuple]:
    parser = Markup()
    parser.feed(text)
    return parser.shape


@pytest.mark.parametrize("kind", a11y.CLEAN_KINDS)
@pytest.mark.parametrize("seed", sorted(a11y_seeds()))
def test_a_reworded_derivative_grades_clean_and_changes_only_text(seed, kind):
    generated = make(seed, kind)
    code = CODE_FILE[seed]
    before = load_tree(FIXTURES / seed)

    assert grading_spec(a11y.A11Y, generated.entry).expects_no_finding
    assert [p for p in generated.tree if generated.tree[p] != before[p]] == [code]
    assert generated.tree[code] != before[code]
    assert markup_of(generated.tree[code]) == markup_of(before[code])


def grade(entry: dict, finding: dict) -> list[str]:
    return grade_finding_ids(entry["agents"][a11y.A11Y], {"issues": [finding]})


@pytest.mark.parametrize("defect", a11y.DEFECTS, ids=lambda d: d.name)
def test_a_label_accepts_each_keyword_and_refuses_a_severity_off_the_contract(defect):
    seed, index, targets = next(
        (s, index, p.targets[defect.name])
        for s, p in a11y_seeds().items()
        for index, target in enumerate(p.targets.get(defect.name, ()), start=1)
        if not target.blocked
    )
    entry = make(seed, defect.name, index).entry
    place = entry["agents"][a11y.A11Y]["expectedFindingIds"][0]["near"]["places"][0]
    wrong = next(
        s for s in ("error", "warning", "suggestion") if s not in defect.severities
    )

    misses = [
        keyword
        for keyword in defect.keywords.split("|")
        if grade(
            entry,
            {
                "severity": defect.severities[0],
                "message": f"a {keyword} issue",
                **place,
            },
        )
    ]
    refused = grade(
        entry,
        {
            "severity": wrong,
            "message": f"a {defect.keywords.split('|')[0]} issue",
            **place,
        },
    )

    assert targets
    assert not misses
    assert any("no finding matches" in failure for failure in refused)


@pytest.mark.parametrize("defect", a11y.DEFECTS, ids=lambda d: d.name)
def test_a_defect_cites_a_contract_heading_that_exists(defect):
    assert defect.section in agent_headings(a11y.A11Y)


def test_the_real_corpus_meets_the_lens_validation_minimums():
    rows = coverage(AGENTS, EXPECTED, FIXTURES, LENS_VALIDATION_PROFILE, benchmark=())

    (row,) = [r for r in rows if r.agent == a11y.A11Y]

    assert row.gap_lines(LENS_VALIDATION_PROFILE) == []
