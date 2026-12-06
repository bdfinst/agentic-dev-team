"""Seed profiles and mutations for the five plan critics.

Each label follows from a section of the critic's contract in
`plugins/dev-team/agents/plan-review-*.md`, which the target's `provenance`
names, so a reader can check the label against the text it derives from. A
profile locates what it edits by text the seed contains, so a seed that drifts
makes the mutation fail loudly rather than produce a wrong label.
"""

from __future__ import annotations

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


def _share_file(path: str, mention: str, finding_id: str) -> Target:
    """Slices 1 and 2, both in wave 1, each declare `path` and name it in their step."""
    return Target(
        f"slices 1 and 2, both in wave 1, both declare `{path}`",
        edits=(
            Replace(
                "plan.md",
                "**Files:** `audit_log/format_json.py`, `tests/test_format_json.py`",
                f"**Files:** `audit_log/format_json.py`, `{path}`, `tests/test_format_json.py`",
            ),
            Replace(
                "plan.md",
                "**Files**: `audit_log/format_json.py`, `tests/test_format_json.py`",
                f"**Files**: `audit_log/format_json.py`, `{path}`, `tests/test_format_json.py`",
            ),
            Replace(
                "plan.md",
                "**IMPLEMENT**: Pure function `format_json(entries) -> str`",
                f"**IMPLEMENT**: Pure function `format_json(entries) -> str`, {mention}",
            ),
            Replace(
                "plan.md",
                "**Files:** `audit_log/filters.py`, `tests/test_filters.py`",
                f"**Files:** `audit_log/filters.py`, `{path}`, `tests/test_filters.py`",
            ),
            Replace(
                "plan.md",
                "**Files**: `audit_log/filters.py`, `tests/test_filters.py`",
                f"**Files**: `audit_log/filters.py`, `{path}`, `tests/test_filters.py`",
            ),
            Replace(
                "plan.md",
                "**IMPLEMENT**: Pure function `filter_since(entries, since: str)` parsing ISO dates",
                f"**IMPLEMENT**: Pure function `filter_since(entries, since: str)` parsing ISO dates, {mention}",
            ),
        ),
        finding_id=finding_id,
        keywords=(path.rsplit("/", 1)[-1],),
        match={"allOf": [_COLLISION], "severityAnyOf": ["blocker"]},
        provenance=_contract(
            "plan-review-parallelization",
            "Same-wave file overlap (the deterministic signal)",
        ),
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
                ),
                _share_file(
                    "tests/conftest.py",
                    "with sample entries added to `tests/conftest.py`",
                    "conftest-same-wave-collision",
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
