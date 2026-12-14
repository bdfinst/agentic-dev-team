"""Seed profiles and mutations for the five plan critics.

Each label follows from a section of the critic's contract in
`plugins/dev-team/agents/plan-review-*.md`, which the target's `provenance`
names, so a reader can check the label against the text it derives from. A
profile locates what it edits by text the seed contains, so a seed that drifts
makes the mutation fail loudly rather than produce a wrong label.
"""

from __future__ import annotations

from typing import NamedTuple

from .core import (
    MutationKind,
    Replace,
    SeedProfile,
    Target,
    register_mutation,
    register_seed,
)

# The date the user confirmed the contract readings behind these labels; the
# corpus check does not read it.
CONFIRMED = "2026-12-06"

register_mutation(MutationKind("vague-criterion", "criterion"))
register_mutation(MutationKind("same-wave-file", "shared file"))
register_mutation(MutationKind("destructive-no-confirm", "action", indexed=False))
register_mutation(MutationKind("cross-layer-step", "step", indexed=False))
register_mutation(MutationKind("unrelated-slice", "slice", indexed=False))


def _contract(agent: str, heading: str) -> str:
    return (
        f"Contract: plugins/dev-team/agents/{agent}.md § {heading}. "
        f"Confirmed: {CONFIRMED}."
    )


# Words a reviewer uses to say a criterion cannot be judged pass or fail. The label
# needs one beside the criterion, so a finding that only mentions AC1 or an
# invalid username does not count.
_VAGUE = [
    "vague",
    "subjective",
    "ambiguous",
    "testable",
    "measurable",
    "cannot agree",
    "two people",
]

_USERNAME_SEED_FINDING = (
    "the seed already labels a finding about this criterion, so a vague rewrite "
    "would not give an unambiguous label"
)

register_seed(
    SeedProfile(
        stem="pra-clean-username-rules",
        agent="plan-review-acceptance",
        verdicts=("approve", "needs-revision"),
        targets={
            "vague-criterion": (
                Target(
                    "criterion AC1 reworded to say a valid username is accepted and the "
                    "account is created properly",
                    edits=(
                        Replace(
                            "plan.md",
                            "A username of 3 to 20 characters drawn only from `a-z`, "
                            "`0-9`, and `_` is accepted and the account is created "
                            "(HTTP 201).",
                            "A valid username is accepted and the account is created "
                            "properly.",
                        ),
                    ),
                    finding_id="ac1-vague-accepted-username",
                    # "AC1 " and its kin, not "AC1": the bare id also matches AC10.
                    keywords=(
                        "created properly",
                        "AC1 ",
                        "AC1:",
                        "AC1,",
                        "AC1)",
                        "AC1.",
                    ),
                    match={
                        "fields": ["criteria_issues"],
                        "textFields": ["issue"],
                        "allOf": [_VAGUE],
                        "severityAnyOf": ["blocker"],
                    },
                    provenance=_contract(
                        "plan-review-acceptance", "Acceptance Criteria Quality"
                    ),
                ),
                Target("AC2", blocked=_USERNAME_SEED_FINDING),
                Target("AC3", blocked=_USERNAME_SEED_FINDING),
                Target("AC4", blocked=_USERNAME_SEED_FINDING),
            ),
        },
    )
)


# Words a reviewer uses for two same-wave slices touching one file. The label
# needs one beside the file name, which the plan itself now repeats.
_COLLISION = [
    "same wave",
    "wave 1",
    "both",
    "concurrent",
    "parallel",
    "collid",
    "collision",
    "clobber",
    "conflict",
    "overlap",
]


class _Slice(NamedTuple):
    """What a same-wave mutation edits in one slice: its two declared files and the
    start of its step's IMPLEMENT line, the text the shared file is appended to."""

    source: str
    test: str
    implement: str


def _share_file(
    path: str, mention: str, finding_id: str, first: _Slice, second: _Slice
) -> Target:
    """Slices 1 and 2, both in wave 1, each declare `path` and name it in their step."""
    edits = []
    for slice_ in (first, second):
        files = f"`{slice_.source}`, `{slice_.test}`"
        shared = f"`{slice_.source}`, `{path}`, `{slice_.test}`"
        edits += [
            Replace("plan.md", f"**Files:** {files}", f"**Files:** {shared}"),
            Replace("plan.md", f"**Files**: {files}", f"**Files**: {shared}"),
            Replace("plan.md", slice_.implement, f"{slice_.implement}, {mention}"),
        ]
    return Target(
        f"slices 1 and 2, both in wave 1, both declare `{path}`",
        edits=tuple(edits),
        finding_id=finding_id,
        keywords=(path.rsplit("/", 1)[-1],),
        match={"allOf": [_COLLISION], "severityAnyOf": ["blocker"]},
        provenance=_contract(
            "plan-review-parallelization",
            "Same-wave file overlap (the deterministic signal)",
        ),
    )


_AUDIT_FIRST = _Slice(
    "audit_log/format_json.py",
    "tests/test_format_json.py",
    "**IMPLEMENT**: Pure function `format_json(entries) -> str`",
)
_AUDIT_SECOND = _Slice(
    "audit_log/filters.py",
    "tests/test_filters.py",
    "**IMPLEMENT**: Pure function `filter_since(entries, since: str)` parsing ISO dates",
)

register_seed(
    SeedProfile(
        stem="prp-clean-independent-waves",
        agent="plan-review-parallelization",
        verdicts=("approve", "needs-revision"),
        targets={
            "same-wave-file": (
                _share_file(
                    "audit_log/__init__.py",
                    "exported from `audit_log/__init__.py`",
                    "init-py-same-wave-collision",
                    _AUDIT_FIRST,
                    _AUDIT_SECOND,
                ),
                _share_file(
                    "tests/conftest.py",
                    "with sample entries added to `tests/conftest.py`",
                    "conftest-same-wave-collision",
                    _AUDIT_FIRST,
                    _AUDIT_SECOND,
                ),
            ),
        },
    )
)

_USAGE_FIRST = _Slice(
    "usage/format_csv.py",
    "tests/test_format_csv.py",
    "**IMPLEMENT**: Pure function `format_csv(rows) -> str`",
)
_USAGE_SECOND = _Slice(
    "usage/filters.py",
    "tests/test_filters.py",
    "**IMPLEMENT**: Pure function `filter_min_calls(rows, minimum: int)`",
)

register_seed(
    SeedProfile(
        stem="prp-clean-usage-report",
        agent="plan-review-parallelization",
        verdicts=("approve", "needs-revision"),
        targets={
            "same-wave-file": (
                _share_file(
                    "usage/__init__.py",
                    "exported from `usage/__init__.py`",
                    "usage-init-py-same-wave-collision",
                    _USAGE_FIRST,
                    _USAGE_SECOND,
                ),
                _share_file(
                    "usage/schema.py",
                    "with the column names kept in `usage/schema.py`",
                    "usage-schema-same-wave-collision",
                    _USAGE_FIRST,
                    _USAGE_SECOND,
                ),
            ),
        },
    )
)

_CARDS_FIRST = _Slice(
    "prefs/email_card.py",
    "tests/prefs/test_email_card.py",
    "**IMPLEMENT**: Add `render_email_card(prefs)` and `save_email_card(user, form)`, "
    "which writes only the three email topics",
)
_CARDS_SECOND = _Slice(
    "prefs/push_card.py",
    "tests/prefs/test_push_card.py",
    "**IMPLEMENT**: Add `render_push_card(prefs)` and `save_push_card(user, form)`, "
    "which writes only the two push topics",
)

register_seed(
    SeedProfile(
        stem="prp-clean-notification-cards",
        agent="plan-review-parallelization",
        verdicts=("approve", "needs-revision"),
        targets={
            "same-wave-file": (
                _share_file(
                    "prefs/styles.css",
                    "styled by the rules in `prefs/styles.css`",
                    "styles-css-same-wave-collision",
                    _CARDS_FIRST,
                    _CARDS_SECOND,
                ),
                _share_file(
                    "tests/prefs/conftest.py",
                    "with a user fixture added to `tests/prefs/conftest.py`",
                    "prefs-conftest-same-wave-collision",
                    _CARDS_FIRST,
                    _CARDS_SECOND,
                ),
            ),
        },
    )
)

_NOW_COMMAND = """\
#### Step 1.3: Run the pruning on demand

**Complexity**: standard
**IMPLEMENT**: Expose the job as the `prune-partitions` command with a `--now` flag that runs the pruning at once and prints each dropped partition's name and row count
**TEST**: Run `main(["--now"])` against a test database with expired partitions; assert they are gone and the output lists each one
**REFACTOR**: Share the drop loop between the scheduled run and `--now`
**Files**: `jobs/prune_event_partitions.py`, `tests/jobs/test_prune_event_partitions.py`
**Covers**: AC5
**Commit**: `chore(jobs): add a manual --now run to partition pruning`

"""

register_seed(
    SeedProfile(
        stem="pru-clean-partition-pruning",
        agent="plan-review-ux",
        verdicts=("approve", "needs-revision"),
        targets={
            "destructive-no-confirm": (
                Target(
                    "a `prune-partitions --now` command added that drops every expired "
                    "partition at once with no confirmation prompt",
                    edits=(
                        Replace(
                            "plan.md",
                            "No API, UI, CLI, or customer-visible behavior changes.",
                            "Operators can also run it by hand with `prune-partitions "
                            "--now`, which drops every expired partition at once.",
                        ),
                        Replace(
                            "plan.md",
                            "- [ ] AC4: Each dropped partition is written to the job log "
                            "with its name and row count.\n",
                            "- [ ] AC4: Each dropped partition is written to the job log "
                            "with its name and row count.\n"
                            "- [ ] AC5: Running `prune-partitions --now` drops every "
                            "expired partition at once, with no confirmation prompt, and "
                            "prints the name and row count of each.\n",
                        ),
                        Replace(
                            "plan.md",
                            "## Parallelization\n",
                            _NOW_COMMAND + "## Parallelization\n",
                        ),
                    ),
                    finding_id="now-drop-without-confirmation",
                    # Phrases, not "confirm": a finding about confirming the row count
                    # uses the word without naming the missing prompt.
                    keywords=(
                        "confirmation prompt",
                        "confirm before",
                        "without confirm",
                        "no confirm",
                        "undo",
                        "irreversible",
                        "are you sure",
                    ),
                    match={"textFields": ["description"], "severityAnyOf": ["blocker"]},
                    provenance=_contract("plan-review-ux", "Interaction Quality"),
                    cap_allowance=6,
                    cap_basis=(
                        "The 2026-12-06 pilot (plan-review-ux, sonnet/high, 2 trials) "
                        "returned 6 and 5 findings with recall and verdict correct, so "
                        "the cap matches the sibling fixture pru-delete-no-confirm. "
                        "Two trials only, not a full measured run."
                    ),
                ),
            ),
        },
    )
)

# Words a reviewer uses for a service reaching past its port. The label needs one
# beside the adapter name, which the plan itself now repeats.
_BYPASSED_PORT = [
    "inject",
    "bypass",
    "layer",
    "dependency direction",
    "hexagon",
    "couple",
    "the port",
    "a port",
]

register_seed(
    SeedProfile(
        stem="prd-clean-follows-ports",
        agent="plan-review-design",
        verdicts=("approve", "needs-revision"),
        targets={
            "cross-layer-step": (
                Target(
                    "step 1.2 has the service build the Postgres adapter itself instead of "
                    "using the injected `StockRepository` port",
                    edits=(
                        Replace(
                            "plan.md",
                            "using the injected `StockRepository` exactly as `reserve` "
                            "does (get, mutate, save; `UnknownSku` when missing)",
                            "building a `PgStockRepository` from "
                            "`inventory/adapters/pg_stock_repo.py` inside the method to "
                            "get, mutate and save the item (`UnknownSku` when missing)",
                        ),
                        Replace(
                            "plan.md",
                            "In-memory `StockRepository` fake; assert saved `on_hand`, "
                            "and that an unknown SKU raises and saves nothing",
                            "Run against a Postgres test database; assert the stored "
                            "`on_hand`, and that an unknown SKU raises and stores nothing",
                        ),
                        Replace(
                            "plan.md",
                            "Extract `_load(sku)` shared by `reserve` and `release`",
                            "Extract `_open_repository()` that builds the repository",
                        ),
                    ),
                    finding_id="service-builds-pg-adapter",
                    keywords=("PgStockRepository", "pg_stock_repo", "adapter"),
                    match={
                        "textFields": ["description"],
                        "allOf": [_BYPASSED_PORT],
                        "severityAnyOf": ["blocker"],
                    },
                    provenance=_contract("plan-review-design", "Dependency Direction"),
                ),
            ),
        },
    )
)

register_seed(
    SeedProfile(
        stem="prd-clean-gift-card-ports",
        agent="plan-review-design",
        verdicts=("approve", "needs-revision"),
        targets={
            "cross-layer-step": (
                Target(
                    "step 1.2 has the service build the Postgres adapter itself instead of "
                    "using the injected `GiftCardRepository` port",
                    edits=(
                        Replace(
                            "plan.md",
                            "using the injected `GiftCardRepository` exactly as `redeem` "
                            "does (get, mutate, save; `UnknownCard` when missing)",
                            "building a `PgGiftCardRepository` from "
                            "`giftcards/adapters/pg_card_repo.py` inside the method to "
                            "get, mutate and save the card (`UnknownCard` when missing)",
                        ),
                        Replace(
                            "plan.md",
                            "In-memory `GiftCardRepository` fake; assert the saved balance, "
                            "and that an unknown code raises and saves nothing",
                            "Run against a Postgres test database; assert the stored "
                            "balance, and that an unknown code raises and stores nothing",
                        ),
                        Replace(
                            "plan.md",
                            "Extract `_load(code)` shared by `redeem` and `top_up`",
                            "Extract `_open_repository()` that builds the repository",
                        ),
                    ),
                    finding_id="service-builds-pg-card-repo",
                    keywords=("PgGiftCardRepository", "pg_card_repo", "adapter"),
                    match={
                        "textFields": ["description"],
                        "allOf": [_BYPASSED_PORT],
                        "severityAnyOf": ["blocker"],
                    },
                    provenance=_contract("plan-review-design", "Dependency Direction"),
                ),
            ),
        },
    )
)

_THEME_SLICE = """\
### Slice 2: Dark theme for the merchant dashboard

**Depends-on:** none
**Files:** `dashboard/theme.css`, `tests/dashboard/test_theme.py`

**Behavior:**

```gherkin
Feature: Dashboard dark theme

  Scenario: Dark theme follows the browser preference
    # Still passes if: the stylesheet is minified
    Given a merchant whose browser prefers a dark color scheme
    When the merchant opens the dashboard
    Then the dashboard renders with the dark theme
```

**Steps:**

#### Step 2.1: Dark theme stylesheet

**Complexity**: standard
**IMPLEMENT**: Add dark-theme color variables to `dashboard/theme.css` and select them with the `prefers-color-scheme` media query
**TEST**: Render the dashboard with a dark preference and assert the dark theme class is applied
**REFACTOR**: Move the hard-coded colors into variables
**Files**: `dashboard/theme.css`, `tests/dashboard/test_theme.py`
**Covers**: AC5
**Commit**: `feat(dashboard): add a dark theme`

"""

# Words a reviewer uses for scope that does not belong in the plan. The label
# needs one beside the theme, which the plan itself now repeats.
_OFF_TOPIC = [
    "unrelated",
    "scope",
    "nothing to do",
    "own plan",
    "separate plan",
    "creep",
    "not related",
    "off-topic",
    "bundl",
    "split",
]

_WAVE_TABLE = (
    "## Parallelization\n\n| Wave | Slices (parallel) |\n|------|-------------------|\n"
)

register_seed(
    SeedProfile(
        stem="prs-clean-webhook-retry",
        agent="plan-review-strategic",
        # No severity rule in the contract covers scope creep, so the verdict stays open.
        verdicts=("approve", None),
        targets={
            "unrelated-slice": (
                Target(
                    "slice 2 added, a dark theme for the merchant dashboard that has "
                    "nothing to do with retrying webhooks",
                    edits=(
                        Replace(
                            "plan.md",
                            "- [ ] AC4: Retries are off unless the `webhook_retries` flag "
                            "is on for the merchant.\n",
                            "- [ ] AC4: Retries are off unless the `webhook_retries` flag "
                            "is on for the merchant.\n"
                            "- [ ] AC5: The merchant dashboard offers a dark theme that "
                            "follows the browser's color scheme.\n",
                        ),
                        Replace(
                            "plan.md",
                            _WAVE_TABLE + "| 1 | 1 |\n",
                            _THEME_SLICE + _WAVE_TABLE + "| 1 | 1, 2 |\n",
                        ),
                    ),
                    finding_id="dark-theme-unrelated-to-retries",
                    keywords=("dark theme", "theme.css", "dark mode"),
                    match={"textFields": ["description"], "allOf": [_OFF_TOPIC]},
                    provenance=_contract("plan-review-strategic", "Scope Assessment"),
                ),
            ),
        },
    )
)

_BANNER_SLICE = """\
### Slice 2: Delivery-rating banner on the order confirmation page

**Depends-on:** none
**Files:** `orders/confirmation_banner.py`, `tests/orders/test_confirmation_banner.py`

**Behavior:**

```gherkin
Feature: Order confirmation banner

  Scenario: Banner shown after an order
    # Still passes if: the banner is dismissed with a cookie
    Given a customer who has just placed an order
    When the order confirmation page opens
    Then the page shows a "Rate your delivery" banner
```

**Steps:**

#### Step 2.1: Delivery-rating banner

**Complexity**: standard
**IMPLEMENT**: Add the "Rate your delivery" banner to the order confirmation page in `orders/confirmation_banner.py`
**TEST**: Render the confirmation page and assert the banner text appears once
**REFACTOR**: Move the banner text into a constant
**Files**: `orders/confirmation_banner.py`, `tests/orders/test_confirmation_banner.py`
**Covers**: AC5
**Commit**: `feat(orders): add a delivery-rating banner`

"""

register_seed(
    SeedProfile(
        stem="prs-clean-catalog-cache",
        agent="plan-review-strategic",
        verdicts=("approve", None),
        targets={
            "unrelated-slice": (
                Target(
                    "slice 2 added, a delivery-rating banner on the order confirmation "
                    "page that has nothing to do with caching catalog lookups",
                    edits=(
                        Replace(
                            "plan.md",
                            "- [ ] AC4: The cache is used only when the `catalog_cache` "
                            "flag is on for the site; with the flag off, every lookup "
                            "calls the catalog database.\n",
                            "- [ ] AC4: The cache is used only when the `catalog_cache` "
                            "flag is on for the site; with the flag off, every lookup "
                            "calls the catalog database.\n"
                            '- [ ] AC5: The order confirmation page shows a "Rate your '
                            'delivery" banner.\n',
                        ),
                        Replace(
                            "plan.md",
                            _WAVE_TABLE + "| 1 | 1 |\n",
                            _BANNER_SLICE + _WAVE_TABLE + "| 1 | 1, 2 |\n",
                        ),
                    ),
                    finding_id="rating-banner-unrelated-to-caching",
                    keywords=(
                        "rating banner",
                        "Rate your delivery",
                        "confirmation_banner",
                    ),
                    match={"textFields": ["description"], "allOf": [_OFF_TOPIC]},
                    provenance=_contract("plan-review-strategic", "Scope Assessment"),
                ),
            ),
        },
    )
)
