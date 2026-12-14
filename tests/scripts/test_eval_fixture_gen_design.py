"""The structure, naming, domain and arch mutations plant one defect at one site.

Each test builds the smallest source tree that shows one rule, asks the kind for its
targets, applies a target's edit to a copy of the tree, and checks the one hunk it
leaves. A site that cannot give an unambiguous finding must come back blocked.
"""

from __future__ import annotations

import ast
import difflib
import json
import re
import sys
from pathlib import Path

import pytest

from _repo_root import REPO_ROOT

for _path in (REPO_ROOT / "scripts", REPO_ROOT / "scripts" / "lib"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from eval_fixture_gen_lib.core import SEEDS, MutationError, SeedProfile, generate
from eval_fixture_gen_lib.mutations_code import design
from lens_validation.case_grading import grading_spec


def _apply(target, tree: dict[str, str]) -> dict[str, str]:
    mutant = dict(tree)
    for edit in target.edits:
        edit.apply(mutant)
    return mutant


def _changed_lines(seed: str, mutant: str) -> list[str]:
    """The lines the mutant puts in place of the seed's; it must otherwise equal the seed.

    A mutant that drops a line, adds one the seed lacks, or changes text in a
    second place fails here rather than passing on its replaced lines alone.
    """
    before, after = seed.splitlines(), mutant.splitlines()
    hunks = [
        op
        for op in difflib.SequenceMatcher(
            None, before, after, autojunk=False
        ).get_opcodes()
        if op[0] != "equal"
    ]
    assert len(hunks) == 1, f"the mutant differs from the seed in {len(hunks)} places"
    _, first, last, start, end = hunks[0]
    assert last - first == end - start, (
        f"the mutant drops {last - first} seed lines and adds {end - start}"
    )
    return after[start:end]


SMALL = "a\nb\nc\nd\ne\n"


def test_the_changed_lines_are_the_ones_that_replace_seed_lines():
    assert _changed_lines(SMALL, "a\nB\nc\nd\ne\n") == ["B"]


@pytest.mark.parametrize(
    ("mutant", "problem"),
    [
        pytest.param(
            "a\nb\nd\ne\n", "drops 1 seed lines and adds 0", id="a-deleted-line"
        ),
        pytest.param(
            "a\nb\nc\nx\nd\ne\n", "drops 0 seed lines and adds 1", id="an-added-line"
        ),
        pytest.param(
            "a\nB\nc\nD\ne\n", "differs from the seed in 2 places", id="a-second-hunk"
        ),
    ],
)
def test_a_mutant_that_is_not_one_line_swap_fails_the_changed_lines_check(
    mutant: str, problem: str
):
    with pytest.raises(AssertionError, match=problem):
        _changed_lines(SMALL, mutant)


def _targets(kind: str, tree: dict[str, str], stem: str = "lv-test"):
    return design.targets_for(kind, stem, tree)


# --- naming-review ------------------------------------------------------------

NAMING = '''\
"""Late fees."""

from __future__ import annotations

GRACE_DAYS = 3
RETRIES = 1


def calculate_fee(invoice, today):
    """Compute the fee."""
    days_late = (today - invoice.due).days
    is_late = days_late > GRACE_DAYS
    if not is_late:
        return RETRIES
    unpaid_invoices = [other for other in invoice.siblings if not other.paid]
    total_amount = len(unpaid_invoices)
    return total_amount
'''


def test_a_constant_used_once_becomes_its_literal_at_that_use():
    tree = {"fees.py": NAMING}

    targets = _targets("magic-number", tree)

    grace = targets[0]
    assert grace.finding_id == "magic-number-fees-line-12"
    assert "GRACE_DAYS" in grace.near.names
    assert grace.match == {
        "severityAnyOf": ["warning"],
        "textFields": ["message", "suggestedFix"],
    }
    assert _changed_lines(NAMING, _apply(grace, tree)["fees.py"]) == [
        "    is_late = days_late > 3"
    ]


def test_a_literal_that_is_no_magic_number_is_blocked():
    tree = {"fees.py": NAMING}

    retries = _targets("magic-number", tree)[1]

    assert retries.blocked and "not a magic number" in retries.blocked
    with pytest.raises(MutationError, match="not a magic number"):
        _generate_one("magic-number", tree, 2, "naming-review")


def test_a_public_verb_phrase_function_is_renamed_to_its_noun():
    tree = {"fees.py": NAMING}

    target = _targets("noun-function-name", tree)[0]

    assert target.finding_id == "noun-function-name-fees-line-9"
    assert target.match == {
        "severityAnyOf": ["error"],
        "textFields": ["message", "suggestedFix"],
    }
    assert _changed_lines(NAMING, _apply(target, tree)["fees.py"]) == [
        "def fee(invoice, today):"
    ]


def test_a_rename_that_collides_with_a_name_in_the_file_is_blocked():
    source = NAMING.replace("total_amount", "fee")
    tree = {"fees.py": source}

    target = _targets("noun-function-name", tree)[0]

    assert target.blocked and "'fee' is already a name" in target.blocked


def test_a_public_function_gets_a_generic_verb_for_a_name():
    tree = {"fees.py": NAMING}

    target = _targets("generic-function-name", tree)[0]

    assert target.finding_id == "generic-function-name-fees-line-9"
    assert target.match == {
        "severityAnyOf": ["warning", "suggestion"],
        "textFields": ["message", "suggestedFix"],
    }
    assert _changed_lines(NAMING, _apply(target, tree)["fees.py"]) == [
        "def process_data(invoice, today):"
    ]


def test_a_boolean_loses_its_predicate_name_on_both_adjacent_lines():
    tree = {"fees.py": NAMING}

    target = _targets("non-predicate-boolean", tree)[0]

    assert target.finding_id == "non-predicate-boolean-fees-line-12"
    assert _changed_lines(NAMING, _apply(target, tree)["fees.py"]) == [
        "    flag = days_late > GRACE_DAYS",
        "    if not flag:",
    ]


def test_a_local_gets_the_name_of_its_opposite():
    tree = {"fees.py": NAMING}

    target = _targets("opposite-name", tree)[0]

    assert _changed_lines(NAMING, _apply(target, tree)["fees.py"]) == [
        "    paid_invoices = [other for other in invoice.siblings if not other.paid]",
        "    total_amount = len(paid_invoices)",
    ]


def test_a_local_is_renamed_to_a_vowel_stripped_abbreviation():
    tree = {"fees.py": NAMING}

    target = _targets("abbreviated-name", tree)[0]

    assert _changed_lines(NAMING, _apply(target, tree)["fees.py"]) == [
        "    ttl_amount = len(unpaid_invoices)",
        "    return ttl_amount",
    ]


def test_a_local_read_more_than_once_is_no_site():
    source = NAMING.replace(
        "    return total_amount", "    return total_amount + total_amount"
    )

    sites = design._find_abbreviated_names("lv-test", {"fees.py": source})

    assert sites == []


def test_a_kind_with_no_site_gives_one_blocked_target():
    targets = _targets("magic-number", {"fees.py": "def run():\n    return 1\n"})

    assert len(targets) == 1
    assert targets[0].blocked and "0 found" in targets[0].blocked


def test_two_sites_on_one_line_get_distinct_finding_ids():
    source = (
        "from __future__ import annotations\n\n"
        "LOW = 5\nHIGH = 9\n\n\n"
        "def check(value):\n    return LOW + HIGH + value\n"
    )

    ids = [t.finding_id for t in _targets("magic-number", {"a.py": source})]

    assert ids == ["magic-number-a-line-8-1", "magic-number-a-line-8-2"]


def test_a_reworded_comment_leaves_the_code_alone_and_plants_nothing():
    tree = {"fees.py": NAMING}

    target = _targets("design-comment-reword", tree)[0]

    assert target.finding_id is None and target.keywords == ()
    assert _changed_lines(NAMING, _apply(target, tree)["fees.py"]) == [
        '    """Work out the fee."""'
    ]


# --- structure-review ---------------------------------------------------------

PACKAGE = {
    "pkg/model.py": "from __future__ import annotations\n\n\nclass Item:\n    pass\n",
    "pkg/rules.py": (
        "from __future__ import annotations\n\n"
        "from pkg.model import Item\n\n\ndef check(item: Item) -> bool:\n    return True\n"
    ),
}


def test_a_module_imported_by_a_sibling_gains_an_import_back():
    target = _targets("circular-import", PACKAGE)[0]

    mutant = _apply(target, PACKAGE)
    assert target.finding_id == "circular-import-model-line-2"
    assert mutant["pkg/model.py"].splitlines()[1] == "from pkg.rules import check"
    assert mutant["pkg/rules.py"] == PACKAGE["pkg/rules.py"]


def test_an_import_that_is_already_mutual_is_no_site():
    tree = {
        **PACKAGE,
        "pkg/model.py": PACKAGE["pkg/model.py"].replace(
            "class Item", "from pkg.rules import check\n\n\nclass Item"
        ),
    }

    assert [t for t in _targets("circular-import", tree) if not t.blocked] == []


def test_a_hand_written_row_becomes_one_target_naming_its_site(monkeypatch):
    seed_text = "def scan():\n    for x in y:\n        if x:\n            continue\n        use(x)\n"
    row = (
        "nesting-depth",
        "m.py",
        "        if x:\n            continue\n        use(x)\n",
        "        if not x:\n            use(x)\n",
        "`scan` nests",
        "scan",
    )
    monkeypatch.setitem(design._ROWS, "lv-row", (row,))

    target = _targets("nesting-depth", {"m.py": seed_text}, "lv-row")[0]

    assert target.finding_id == "nesting-depth-m-line-3"
    assert "scan" in target.near.names
    assert _apply(target, {"m.py": seed_text})["m.py"].count("if not x:") == 1


def test_a_row_whose_seed_text_drifted_is_blocked(monkeypatch):
    monkeypatch.setitem(
        design._ROWS,
        "lv-row",
        (("nesting-depth", "m.py", "gone\n", "new\n", "s", "k"),),
    )

    target = _targets("nesting-depth", {"m.py": "other\n"}, "lv-row")[0]

    assert target.blocked and "no longer holds" in target.blocked


# --- domain-review ------------------------------------------------------------

DOMAIN = {
    "shop/domain/order.py": """\
from __future__ import annotations

from enum import Enum


class Status(Enum):
    PLACED = "placed"
    CANCELLED = "cancelled"


class Order:
    @property
    def subtotal(self) -> float:
        return sum(line for line in self._lines)

    @property
    def total(self) -> float:
        return self.subtotal - self.discount

    def can_cancel(self) -> bool:
        return self.total > 0 and self.status is Status.PLACED

    def cancel(self) -> None:
        if not self.can_cancel():
            raise ValueError("no")
        self._status = Status.CANCELLED
""",
    "shop/application/service.py": """\
from __future__ import annotations

from shop.domain.order import Order, Status


def cancel_order(order: Order) -> float:
    order.cancel()
    return order.total + 1
""",
    "shop/api/handlers.py": """\
from __future__ import annotations


def get(order):
    if order.can_cancel():
        return to_order_dto(order)
    return None
""",
}


def _rule_targets(tree):
    return {
        t.summary.split(" in ")[0]: t for t in _targets("rule-inlined-in-caller", tree)
    }


def test_a_domain_property_is_inlined_in_parentheses_inside_a_larger_expression():
    tree = DOMAIN
    target = next(
        t
        for t in _targets("rule-inlined-in-caller", tree)
        if t.summary.startswith("`order.total`")
    )

    changed = _changed_lines(
        tree["shop/application/service.py"],
        _apply(target, tree)["shop/application/service.py"],
    )

    assert changed == ["    return (order.subtotal - order.discount) + 1"]


def test_a_rule_that_needs_a_name_the_caller_lacks_is_blocked():
    target = next(
        t
        for t in _targets("rule-inlined-in-caller", DOMAIN)
        if "can_cancel" in t.summary
    )

    assert target.blocked and "'Status'" in target.blocked


def test_a_rule_with_a_comprehension_is_never_inlined():
    tree = {
        **DOMAIN,
        "shop/domain/order.py": DOMAIN["shop/domain/order.py"].replace(
            "return sum(line for line in self._lines)",
            "return sum(line for line in self._lines) + self.fee",
        )
        + "\n    @property\n    def tax(self) -> float:\n        return self.rate * 2\n",
        "shop/application/report.py": (
            "from __future__ import annotations\n\n\n"
            "def report(order):\n    return order.subtotal + order.tax\n"
        ),
    }

    inlined = {
        t.summary.split(" in ")[0] for t in _targets("rule-inlined-in-caller", tree)
    }

    assert "`order.tax`" in inlined
    assert "`order.subtotal`" not in inlined


def test_a_guarded_transition_becomes_a_direct_write_to_the_private_attribute():
    tree = DOMAIN

    target = _targets("state-set-directly", tree)[0]

    assert target.finding_id == "state-set-directly-service-line-7"
    assert _changed_lines(
        tree["shop/application/service.py"],
        _apply(target, tree)["shop/application/service.py"],
    ) == ["    order._status = Status.CANCELLED"]


def test_a_direct_state_set_names_the_caller_variable_where_the_value_names_self():
    tree = {
        **DOMAIN,
        "shop/domain/order.py": DOMAIN["shop/domain/order.py"].replace(
            "self._status = Status.CANCELLED", "self._status = self.closed_status"
        ),
    }

    target = _targets("state-set-directly", tree)[0]

    assert _changed_lines(
        tree["shop/application/service.py"],
        _apply(target, tree)["shop/application/service.py"],
    ) == ["    order._status = order.closed_status"]


def test_a_member_whose_name_a_class_level_field_also_declares_is_not_inlined():
    tree = {
        **DOMAIN,
        "shop/domain/quote.py": (
            "from __future__ import annotations\n\n\n"
            "class Quote:\n    total: float = 0.0\n"
        ),
    }

    inlined = {
        t.summary.split(" in ")[0] for t in _targets("rule-inlined-in-caller", tree)
    }

    assert "`order.total`" not in inlined
    assert "`order.can_cancel`" in inlined


def test_an_adapter_that_maps_the_entity_returns_the_entity_itself():
    tree = DOMAIN

    target = _targets("entity-returned-from-adapter", tree)[0]

    assert target.finding_id == "entity-returned-from-adapter-handlers-line-6"
    assert _changed_lines(
        tree["shop/api/handlers.py"], _apply(target, tree)["shop/api/handlers.py"]
    ) == ["        return order"]


def test_two_identical_returns_each_edit_with_the_line_above_so_the_text_is_unique():
    handlers = (
        "def get(service, order_id):\n"
        "    order = service.find(order_id)\n"
        "    return to_order_dto(order)\n\n\n"
        "def ship(service, order_id):\n"
        "    service.ship(order_id)\n"
        "    return to_order_dto(order)\n"
    )
    tree = {**DOMAIN, "shop/api/handlers.py": handlers}

    first, second = _targets("entity-returned-from-adapter", tree)

    assert [first.finding_id, second.finding_id] == [
        "entity-returned-from-adapter-handlers-line-3",
        "entity-returned-from-adapter-handlers-line-8",
    ]
    mutant = _apply(second, tree)["shop/api/handlers.py"]
    assert mutant == handlers[: handlers.rindex("to_order_dto(order)")] + "order\n"


# --- arch-review --------------------------------------------------------------

LAYERED = {
    "app/domain/events.py": "from __future__ import annotations\n\n\nclass Placed:\n    pass\n",
    "app/domain/billing.py": (
        "from __future__ import annotations\n\nfrom app.domain.events import Placed\n\n\nclass Bill:\n    pass\n"
    ),
    "app/domain/shipping.py": (
        "from __future__ import annotations\n\nfrom app.domain.events import Placed\n\n\nclass Parcel:\n    pass\n"
    ),
    "app/application/place.py": (
        "from __future__ import annotations\n\nfrom app.domain.billing import Bill\n\n\nclass Place:\n    pass\n"
    ),
    "app/adapters/http.py": "from __future__ import annotations\n\nimport urllib.request\n\n\nclass Http:\n    pass\n",
}


def test_a_domain_module_gains_an_import_of_an_adapter_after_its_last_import():
    target = next(
        t for t in _targets("domain-imports-adapter", LAYERED) if "billing" in t.summary
    )

    mutant = _apply(target, LAYERED)["app/domain/billing.py"].splitlines()

    assert target.finding_id == "domain-imports-adapter-billing-line-4"
    assert mutant[3] == "from app.adapters.http import Http"
    assert "app.adapters.http" in target.near.names


def test_the_domain_cannot_import_a_client_library():
    target = next(
        t
        for t in _targets("domain-imports-infrastructure", LAYERED)
        if "billing" in t.summary
    )

    assert target.match == {
        "severityAnyOf": ["error"],
        "textFields": ["message", "suggestedFix"],
    }
    assert (
        "import sqlite3"
        in _apply(target, LAYERED)["app/domain/billing.py"].splitlines()
    )


def test_a_context_imports_the_other_context_but_never_the_shared_events():
    targets = _targets("cross-context-import", LAYERED)

    assert sorted(t.finding_id for t in targets) == [
        "cross-context-import-billing-line-4",
        "cross-context-import-shipping-line-4",
    ]


def test_an_inward_import_the_architecture_allows_plants_no_finding():
    targets = [t for t in _targets("design-allowed-import", LAYERED) if not t.blocked]

    assert targets and all(t.finding_id is None for t in targets)
    assert {t.summary.split("`")[1] for t in targets} >= {"app.application.place"}


def test_an_import_the_module_already_makes_is_no_site():
    tree = {
        **LAYERED,
        "app/domain/audit.py": (
            "from __future__ import annotations\n\n"
            "from app.application.place import Place\n\n\nclass Audit:\n    pass\n"
        ),
    }

    domains = {
        t.summary.split("`")[1]
        for t in _targets("domain-imports-application", tree)
        if not t.blocked
    }

    assert "app.domain.billing" in domains
    assert "app.domain.audit" not in domains


# --- the generated entry ------------------------------------------------------


def _generate_one(kind: str, tree: dict[str, str], index: int, lens: str):
    return generate("lv-test", kind, index, _STATE["fixtures"], _STATE["expected"])


_STATE: dict[str, Path] = {}


@pytest.fixture(autouse=True)
def _corpus(tmp_path, monkeypatch, request):
    """A temp corpus holding the naming seed, registered as `lv-test`."""
    fixtures, expected = tmp_path / "fixtures", tmp_path / "expected"
    (fixtures / "lv-test").mkdir(parents=True)
    expected.mkdir()
    (fixtures / "lv-test" / "fees.py").write_text(NAMING, encoding="utf-8")
    (expected / "lv-test.json").write_text(
        json.dumps(
            {
                "fixture": "lv-test",
                "applicableAgents": ["naming-review"],
                "agents": {
                    "naming-review": {
                        "grader": "finding_ids",
                        "requiredFields": ["issues"],
                        "findingFields": ["issues"],
                        "clean": True,
                        "expectedFindingIds": [],
                        "maxFindings": 0,
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    tree = {"fees.py": NAMING}
    monkeypatch.setitem(
        SEEDS,
        "lv-test",
        SeedProfile(
            stem="lv-test",
            agent="naming-review",
            verdicts=("pass", None),
            targets={
                kind.name: design.targets_for(kind.name, "lv-test", tree)
                for kind in design.KINDS.values()
                if kind.lens in ("naming-review", "*")
            },
        ),
    )
    _STATE.update(fixtures=fixtures, expected=expected)


def test_a_planted_case_grades_as_a_finding_case_with_the_target_id():
    generated = _generate_one("non-predicate-boolean", {}, 1, "naming-review")

    graded = grading_spec("naming-review", generated.entry)

    assert not graded.expects_no_finding
    assert graded.spec["expectedFindingIds"][0]["id"] == (
        "non-predicate-boolean-fees-line-12"
    )
    assert graded.spec["expectedFindingIds"][0]["severityAnyOf"] == [
        "warning",
        "suggestion",
    ]
    ast.parse(generated.tree["fees.py"])


def test_a_reworded_derivative_grades_as_a_clean_case():
    generated = _generate_one("design-comment-reword", {}, 1, "naming-review")

    graded = grading_spec("naming-review", generated.entry)

    assert graded.expects_no_finding
    assert (
        generated.entry["agents"]["naming-review"]["_calibration"]["seed"] == "lv-test"
    )


# The blocked sites each design seed holds, per lens: a site turns blocked when a seed
# or a rule drifts, and this table makes that show as a named seed, not as a short
# count of finding cases.
BLOCKED_SITES = {
    "structure-review": {
        "lv-st-ledger": 0,
        "lv-st-restock": 0,
        "lv-st-shipping-rates": 0,
        "lv-st-appointments": 0,
        "lv-st-library-loans": 2,
        "lv-st-parking-fees": 0,
        "lv-st-recipe-scaling": 0,
        "lv-st-gradebook": 0,
    },
    "naming-review": {
        "lv-nm-late-fees": 1,
        "lv-nm-trip-planner": 0,
        "lv-nm-payroll-run": 1,
        "lv-nm-seat-booking": 2,
        "lv-nm-loan-terms": 2,
        "lv-nm-meter-readings": 3,
        "lv-nm-course-credits": 2,
        "lv-nm-pet-boarding": 2,
    },
    "domain-review": {
        "lv-dm-order-cancellation": 0,
        "lv-dm-loan-approval": 0,
        "lv-dm-room-booking": 0,
        "lv-dm-library-lending": 0,
        "lv-dm-support-ticket": 0,
        "lv-dm-coupon-redemption": 0,
        "lv-dm-shift-roster": 0,
        "lv-dm-warranty-claim": 0,
    },
    "arch-review": {
        "lv-ar-checkout": 0,
        "lv-ar-loan-desk": 0,
        "lv-ar-clinic-booking": 0,
        "lv-ar-library-desk": 0,
        "lv-ar-hotel-reservations": 0,
        "lv-ar-payroll-run": 0,
        "lv-ar-ticket-triage": 0,
        "lv-ar-fleet-dispatch": 0,
    },
}
SEED_LENS = {stem: lens for lens, stems in BLOCKED_SITES.items() for stem in stems}


def free_targets(stem: str, stored: dict[str, dict[str, int]] = BLOCKED_SITES):
    """The unblocked `(kind, index, target)` of a seed, or a failure naming its lens when its blocked count drifted."""
    lens = SEED_LENS[stem]
    built = [
        (kind, index, target)
        for kind, targets in SEEDS[stem].targets.items()
        for index, target in enumerate(targets, start=1)
    ]
    blocked = sum(1 for _, _, target in built if target.blocked)
    assert blocked == stored[lens][stem], (
        f"{lens}: {stem} has {blocked} blocked sites, but {stored[lens][stem]} are stored"
    )
    return [site for site in built if not site[2].blocked]


def test_every_design_seed_holds_its_stored_number_of_blocked_sites():
    registered = {stem for stems in design.SEED_STEMS.values() for stem in stems}

    assert registered == set(SEED_LENS)
    for stem in sorted(registered):
        free_targets(stem)


def test_a_seed_whose_blocked_count_drifted_fails_naming_its_lens_and_seed():
    drifted = {lens: dict(stems) for lens, stems in BLOCKED_SITES.items()}
    drifted["naming-review"]["lv-nm-meter-readings"] += 1

    with pytest.raises(AssertionError, match="naming-review: lv-nm-meter-readings"):
        free_targets("lv-nm-meter-readings", drifted)


def test_a_seed_with_its_stored_blocked_count_yields_its_built_targets_less_the_blocked():
    stem = "lv-nm-meter-readings"
    built = sum(len(targets) for targets in SEEDS[stem].targets.values())

    free = free_targets(stem)

    assert len(free) == built - BLOCKED_SITES["naming-review"][stem]


def test_every_contract_citation_names_one_heading_of_its_lens_and_a_topic_in_it():
    agents = REPO_ROOT / "plugins" / "dev-team" / "agents"
    problems = []
    for kind in design.KINDS.values():
        if not kind.contract:
            continue
        heading, _, topic = kind.contract.partition(" (")
        lines = (agents / f"{kind.lens}.md").read_text(encoding="utf-8").splitlines()
        starts = [
            n for n, line in enumerate(lines) if line.lstrip("#").strip() == heading
        ]
        if len(starts) != 1:
            problems.append(f"{kind.name}: {heading!r} matches {len(starts)} headings")
            continue
        level = len(lines[starts[0]]) - len(lines[starts[0]].lstrip("#"))
        following = lines[starts[0] + 1 :]
        end = next(
            (
                n
                for n, line in enumerate(following)
                if re.match(rf"#{{1,{level}}} ", line)
            ),
            None,
        )
        section = "\n".join(following[:end]).lower()
        lead = re.split(r":|\)", topic)[0].strip().lower()
        if lead and lead not in section:
            problems.append(f"{kind.name}: {lead!r} is not in the {heading!r} section")

    assert problems == []
