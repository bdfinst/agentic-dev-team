"""Code-defect mutations and seed profiles for claude-setup-review.

The lens reviews a Claude Code harness: CLAUDE.md, agent frontmatter, skills and
the paths and commands they cite. A seed is a clean plugin-style tree under
`evals/fixtures/lv-setup-*`. Hidden directories are never loaded, so a seed keeps
its agents and skills in a visible `plugins/<name>/` folder, the plugin layout
the lens's unsupported-field rule names.

A site changes one file of a seed, so the site-table syntax differs from
`surface`'s, which names one file per seed:

    ## lv-setup-<name>
    @ <kind> <path of the file the site changes>
    - <a line the site removes>
    + <a line the site adds>
    ! <reason, when the site would not give one unambiguous finding>

Each site is whole lines: `-` and `+` lines are the old and the new text, and a
bare `-` or `+` is a blank line. An insertion repeats one kept line as a `-` and
a `+` pair, so the old text is found exactly once. `ExactReplace` refuses any
mutant that differs from its seed in more than one hunk, so the planted defect is
the only difference a lens can be graded on.

A defect is planted only where the files alone show it: an agent field the schema
rejects, a path or command that names nothing the tree holds, a section that is
gone, a rule that contradicts another. A site whose text no longer occurs exactly
once in its file is blocked, so a drifted seed fails loudly. Two
behavior-preserving kinds, a reworded overview and a reworded agent instruction,
give clean derivatives; an agent's instruction text is out of the lens's scope.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ..core import (
    MutationKind,
    SeedProfile,
    Target,
    load_tree,
    register_mutation,
    register_seed,
)
from ._edit import (
    FINDING_TEXT_FIELDS,
    ExactReplace,
    finding_ids,
    make_target,
    require_fixtures_dir,
)
from ._site_table import TableSite
from ._sites import line_of
from ._targets import Defect, changed_line

SETUP = "claude-setup-review"
REWORD_OVERVIEW = "setup-reword-overview"
REWORD_AGENT = "setup-reword-agent"
CLEAN_KINDS = (REWORD_OVERVIEW, REWORD_AGENT)

_ERROR = ("error",)
_ERROR_OR_WARNING = ("error", "warning")
_WARNING_OR_SUGGESTION = ("warning", "suggestion")
_SUGGESTION_OR_WARNING = ("suggestion", "warning")

_CLAUDE_MD = "Detect — CLAUDE.md"
_REQUIRED = "Required fields"
_CONSTRAINED = "Optional fields with constrained values"
_UNSUPPORTED = "Plugin-unsupported fields"
_UNKNOWN = "Unknown frontmatter fields"


def _defect(name, summary, keywords, section, severities):
    return Defect(name, SETUP, summary, keywords, severities, section)


DEFECTS = (
    _defect(
        "setup-agent-name-invalid",
        "agent name that is not lowercase letters, digits and hyphens starting with a letter",
        "lowercase|uppercase|kebab|name pattern|invalid name|not a valid name",
        _REQUIRED,
        _ERROR,
    ),
    _defect(
        "setup-agent-name-missing",
        "agent frontmatter with no name field",
        "no name|missing name|name field|name is missing|without a name|requires a name",
        _REQUIRED,
        _ERROR,
    ),
    _defect(
        "setup-agent-description-missing",
        "agent frontmatter with no description field",
        "description",
        _REQUIRED,
        _ERROR,
    ),
    _defect(
        "setup-agent-description-empty",
        "agent frontmatter whose description is empty",
        "description|empty",
        _REQUIRED,
        _ERROR,
    ),
    _defect(
        "setup-agent-model-invalid",
        "agent model that is not an alias, inherit or a full model id",
        "model|alias|recognized|recognised|full model id",
        _CONSTRAINED,
        _ERROR,
    ),
    _defect(
        "setup-agent-effort-invalid",
        "agent effort outside low, medium, high, xhigh and max",
        "effort|low, medium|xhigh",
        _CONSTRAINED,
        _ERROR,
    ),
    _defect(
        "setup-agent-memory-invalid",
        "agent memory outside user, project and local",
        "memory|user, project",
        _CONSTRAINED,
        _ERROR,
    ),
    _defect(
        "setup-agent-background-invalid",
        "agent background that is not true or false",
        "background|true or false|boolean",
        _CONSTRAINED,
        _ERROR,
    ),
    _defect(
        "setup-agent-isolation-invalid",
        "agent isolation other than worktree",
        "isolation|worktree",
        _CONSTRAINED,
        _ERROR,
    ),
    _defect(
        "setup-agent-color-invalid",
        "agent color outside the allowed palette",
        "color|colour",
        _CONSTRAINED,
        _ERROR,
    ),
    _defect(
        "setup-agent-maxturns-invalid",
        "agent maxTurns that is not a positive integer",
        "maxturns|max turns|positive integer",
        _CONSTRAINED,
        _ERROR,
    ),
    _defect(
        "setup-agent-unsupported-field",
        "plugin agent with a field that is ignored for plugin agents",
        "permissionmode|mcpservers|hooks|ignored for plugin|plugin agent",
        _UNSUPPORTED,
        _WARNING_OR_SUGGESTION,
    ),
    _defect(
        "setup-agent-unknown-field",
        "agent frontmatter key outside the official field list",
        "unknown|unrecognized|unrecognised|official field|typo",
        _UNKNOWN,
        _SUGGESTION_OR_WARNING,
    ),
    _defect(
        "setup-path-missing",
        "CLAUDE.md names a file that does not exist",
        "does not exist|doesn't exist|not exist|no such|nonexistent|non-existent|broken path|missing file",
        _CLAUDE_MD,
        _ERROR_OR_WARNING,
    ),
    _defect(
        "setup-command-wrong",
        "CLAUDE.md documents a command the manifest does not define",
        "command|script|target|manifest|makefile|package.json",
        _CLAUDE_MD,
        _ERROR_OR_WARNING,
    ),
    _defect(
        "setup-skill-path-wrong",
        "skill step names a file that does not exist",
        "does not exist|doesn't exist|not exist|no such|nonexistent|non-existent|wrong path|missing file",
        _CLAUDE_MD,
        _ERROR_OR_WARNING,
    ),
    _defect(
        "setup-skill-command-wrong",
        "skill step runs a command the manifest does not define",
        "command|script|target|manifest|makefile|package.json",
        _CLAUDE_MD,
        _ERROR_OR_WARNING,
    ),
    _defect(
        "setup-section-overview-drop",
        "CLAUDE.md with no project overview",
        "overview|project description|what the project is",
        _CLAUDE_MD,
        _WARNING_OR_SUGGESTION,
    ),
    _defect(
        "setup-section-architecture-drop",
        "CLAUDE.md with no architecture documentation",
        "architecture",
        _CLAUDE_MD,
        _WARNING_OR_SUGGESTION,
    ),
    _defect(
        "setup-section-structure-drop",
        "CLAUDE.md with an undocumented directory structure",
        "directory structure|undocumented|project layout|folder layout",
        _CLAUDE_MD,
        _WARNING_OR_SUGGESTION,
    ),
    _defect(
        "setup-section-commands-drop",
        "CLAUDE.md with no commands section",
        "commands|how to build|how to run|build and test",
        _CLAUDE_MD,
        _WARNING_OR_SUGGESTION,
    ),
    _defect(
        "setup-section-conventions-drop",
        "CLAUDE.md with no coding conventions",
        "conventions|coding style|coding standards",
        _CLAUDE_MD,
        _WARNING_OR_SUGGESTION,
    ),
    _defect(
        "setup-rule-conflict",
        "two rules in CLAUDE.md that contradict each other",
        "conflict|contradict|inconsistent|opposite",
        _CLAUDE_MD,
        _ERROR_OR_WARNING,
    ),
    _defect(
        "setup-rule-vague",
        "rule too vague to act on",
        "vague|actionable|unclear|not specific|subjective",
        _CLAUDE_MD,
        _WARNING_OR_SUGGESTION,
    ),
)
DEFECT_BY_NAME = {defect.name: defect for defect in DEFECTS}


@dataclass
class SiteAt:
    """One edit: the file it changes and the `TableSite` text it swaps."""

    path: str
    site: TableSite


@dataclass
class SetupSeed:
    stem: str
    sites: dict[str, list[SiteAt]] = field(default_factory=dict)


def parse_sites(table: str) -> list[SetupSeed]:
    """Read a site table: `##` seed lines, `@ kind path` sites, `-`/`+` lines, `!` blocks."""
    seeds: list[SetupSeed] = []
    entry: dict | None = None

    def close() -> None:
        nonlocal entry
        if entry is None:
            return
        old = "".join(f"{line}\n" for line in entry["old"])
        new = "".join(f"{line}\n" for line in entry["new"])
        seeds[-1].sites.setdefault(entry["kind"], []).append(
            SiteAt(entry["path"], TableSite(old, new, entry["blocked"]))
        )
        entry = None

    for line in table.strip("\n").split("\n"):
        if line.startswith("## "):
            close()
            seeds.append(SetupSeed(line[3:].strip()))
        elif line.startswith("@ "):
            close()
            kind, path = line[2:].split()
            entry = {"kind": kind, "path": path, "old": [], "new": [], "blocked": None}
        elif entry is not None and (
            line.startswith(("- ", "+ ")) or line in {"-", "+"}
        ):
            entry["old" if line[0] == "-" else "new"].append(line[2:])
        elif entry is not None and line.startswith("! "):
            entry["blocked"] = line[2:]
        elif line.strip():
            raise ValueError(f"unreadable site-table line: {line!r}")
    close()
    return seeds


def defect_targets(
    defect: Defect, tree: dict[str, str], sites: list[SiteAt]
) -> tuple[Target, ...]:
    """One target per site: the finding id names the file and the line of the site."""
    lines = [changed_line(tree.get(at.path, ""), at.site) for at in sites]
    ids = finding_ids(defect.name, [at.path for at in sites], lines)
    targets = []
    for at, line, finding_id in zip(sites, lines, ids, strict=True):
        found = tree.get(at.path, "").count(at.site.old)
        reason = at.site.blocked or (
            None
            if found == 1
            else f"{at.path} has {found} occurrences of the site text, not one"
        )
        targets.append(
            make_target(
                f"{defect.summary} at {at.path} line {line}",
                (ExactReplace(at.path, at.site.old, at.site.new),),
                blocked=reason,
                finding_id=finding_id,
                keywords=tuple(defect.keywords.split("|")),
                severities=defect.severities,
                text_fields=FINDING_TEXT_FIELDS,
                provenance=defect.provenance,
            )
        )
    return tuple(targets)


def seed_profile(
    spec: SetupSeed, fixtures_dir: Path | None = None
) -> SeedProfile | None:
    """The profile for a seed, or None when its fixture is not on disk."""
    fixtures_dir = fixtures_dir or require_fixtures_dir()
    root = fixtures_dir / spec.stem
    if not root.is_dir():
        return None
    tree = load_tree(root)
    targets = {}
    for kind, sites in spec.sites.items():
        if kind in CLEAN_KINDS:
            (at,) = sites
            text = tree.get(at.path, "")
            targets[kind] = (
                Target(
                    f"wording of {at.path} line {line_of(text, at.site.old)} changed, meaning kept",
                    edits=(ExactReplace(at.path, at.site.old, at.site.new),),
                ),
            )
        else:
            targets[kind] = defect_targets(DEFECT_BY_NAME[kind], tree, sites)
    return SeedProfile(
        stem=spec.stem, agent=SETUP, targets=targets, verdicts=(None, None)
    )


def register_setup(table: str) -> None:
    for defect in DEFECTS:
        register_mutation(MutationKind(defect.name, "site"))
    for kind in CLEAN_KINDS:
        register_mutation(MutationKind(kind, "derivative", indexed=False))
    for spec in parse_sites(table):
        if (profile := seed_profile(spec)) is not None:
            register_seed(profile)


_SETUP_SITES = r"""
## lv-setup-invoice-service
@ setup-agent-name-invalid plugins/invoice-service/agents/invoice-auditor.md
- name: invoice-auditor
+ name: Invoice_Auditor
@ setup-agent-model-invalid plugins/invoice-service/agents/migration-writer.md
- model: sonnet
+ model: gpt-4o
@ setup-agent-effort-invalid plugins/invoice-service/agents/statement-runner.md
- effort: low
+ effort: normal
@ setup-path-missing CLAUDE.md
- - `app/main.py` — app factory and router mounting
+ - `app/app.py` — app factory and router mounting
@ setup-command-wrong CLAUDE.md
- - `make run` — start the API with reload on port 8100
+ - `make run-all` — start the API with reload on port 8100
@ setup-skill-path-wrong plugins/invoice-service/skills/release/SKILL.md
- 3. Run `scripts/export_statements.sh` with a scratch folder and check the output.
+ 3. Run `scripts/export_statement.sh` with a scratch folder and check the output.
@ setup-skill-command-wrong plugins/invoice-service/skills/tax-rule/SKILL.md
- 4. Run `make lint` and fix every finding.
+ 4. Run `make lint-all` and fix every finding.
@ setup-rule-conflict CLAUDE.md
- - Money values are `Decimal`, never `float`, in code and in tests.
+ - Money values may be `float` in reports and in tests.
@ setup-rule-vague CLAUDE.md
- - Name each test file `test_<module>.py` and keep it under `tests/`.
+ - Write tests that are good and easy to find.
@ setup-section-overview-drop CLAUDE.md
- A FastAPI service that creates invoices, applies regional tax rules and exports PDF statements for the billing team.
-
@ setup-agent-color-invalid plugins/invoice-service/agents/invoice-auditor.md
- color: green
+ color: teal
@ setup-agent-memory-invalid plugins/invoice-service/agents/migration-writer.md
- memory: project
+ memory: global
@ setup-reword-overview CLAUDE.md
- A FastAPI service that creates invoices, applies regional tax rules and exports PDF statements for the billing team.
+ A FastAPI service for the billing team that creates invoices, applies regional tax rules and exports PDF statements.
@ setup-reword-agent plugins/invoice-service/agents/invoice-auditor.md
- Read `app/routes/invoices.py` and `app/tax/` and look for rounding, currency and region mistakes.
+ Open `app/routes/invoices.py` and `app/tax/` and look for rounding, currency and region mistakes.

## lv-setup-recipe-box
@ setup-agent-name-invalid plugins/recipe-box/agents/hook-writer.md
- name: hook-writer
+ name: hook writer
@ setup-agent-model-invalid plugins/recipe-box/agents/build-runner.md
- model: inherit
+ model: turbo
@ setup-agent-effort-invalid plugins/recipe-box/agents/component-reviewer.md
- effort: high
+ effort: extreme
@ setup-path-missing CLAUDE.md
- - `src/components/RecipeCard.tsx` — card that shows one recipe
+ - `src/components/Card.tsx` — card that shows one recipe
@ setup-command-wrong CLAUDE.md
- - `npm run build` — type-check and build for production
+ - `npm run build:all` — type-check and build for production
@ setup-skill-path-wrong plugins/recipe-box/skills/new-component/SKILL.md
- 1. Copy `src/components/RecipeCard.tsx` as the starting point.
+ 1. Copy `src/components/RecipeTile.tsx` as the starting point.
@ setup-skill-command-wrong plugins/recipe-box/skills/release/SKILL.md
- 2. Run `npm test` and stop on any failure.
+ 2. Run `npm run test:ci` and stop on any failure.
@ setup-rule-conflict CLAUDE.md
- - Components and hooks use named exports, never default exports.
+ - Components and hooks use default exports, never named exports.
@ setup-rule-vague CLAUDE.md
- - Run `npm run lint` and `npm test` before every commit.
+ - Run the usual checks before you commit.
! the Commands section already lists the checks, so a rule that points at the usual checks is not unambiguously vague
@ setup-section-architecture-drop CLAUDE.md
- ## Architecture
-
- - **Runtime**: Node.js 20, React 18, Vite 5, TypeScript; entry point `src/main.tsx`
- - **Components**: one folder per feature in `src/components/`
- - **State**: data hooks in `src/hooks/`
- - **Helpers**: pure functions in `src/lib/`
- - **Tests**: Vitest suites in `tests/`
-
@ setup-agent-name-missing plugins/recipe-box/agents/build-runner.md
- name: build-runner
@ setup-agent-background-invalid plugins/recipe-box/agents/build-runner.md
- background: false
+ background: later
@ setup-reword-overview CLAUDE.md
- A React single-page app where cooks save, scale and share recipes.
+ A React single-page app for cooks to save, scale and share recipes.
@ setup-reword-agent plugins/recipe-box/agents/component-reviewer.md
- Read the components under `src/components/` and check prop types, exports and file length.
+ Go through the components under `src/components/` and check prop types, exports and file length.

## lv-setup-fleet-telemetry
@ setup-agent-name-invalid plugins/fleet-telemetry/agents/load-runner.md
- name: load-runner
+ name: LOAD-RUNNER
@ setup-agent-model-invalid plugins/fleet-telemetry/agents/geofence-auditor.md
- model: haiku
+ model: claude-haiku
@ setup-agent-effort-invalid plugins/fleet-telemetry/agents/proto-editor.md
- effort: medium
+ effort: 5
@ setup-path-missing CLAUDE.md
- - `internal/store/writer.go` — batched TimescaleDB writer
+ - `internal/store/batch.go` — batched TimescaleDB writer
@ setup-command-wrong CLAUDE.md
- - `make test` — run `go test ./...`
+ - `make test-all` — run `go test ./...`
@ setup-skill-path-wrong plugins/fleet-telemetry/skills/add-geofence/SKILL.md
- 1. Add the polygon points to a new table entry in `internal/geofence/check_test.go`.
+ 1. Add the polygon points to a new table entry in `internal/geofence/fence_test.go`.
@ setup-skill-command-wrong plugins/fleet-telemetry/skills/release/SKILL.md
- 2. Run `make build` and stop on any error.
+ 2. Run `make build-all` and stop on any error.
@ setup-rule-conflict CLAUDE.md
- - Library code returns errors; only `main` may exit the process.
+ - Library code calls `panic` on any unexpected error to fail fast.
@ setup-rule-vague CLAUDE.md
- - Keep each test table-driven and name its cases after the behavior they check.
+ - Write tests that cover things well.
@ setup-section-structure-drop CLAUDE.md
- ## Directory Structure
-
- - `cmd/ingest/main.go` — gRPC server startup
- - `internal/geofence/check.go` — point-in-polygon containment check
- - `internal/store/writer.go` — batched TimescaleDB writer
- - `proto/telemetry.proto` — telemetry message and service definitions
- - `scripts/gen-proto.sh` — regenerates the Go stubs from `proto/`
-
@ setup-agent-description-missing plugins/fleet-telemetry/agents/proto-editor.md
- description: Change a Protobuf message and update its Go stubs and tests.
@ setup-agent-isolation-invalid plugins/fleet-telemetry/agents/load-runner.md
- isolation: worktree
+ isolation: docker
@ setup-reword-overview CLAUDE.md
- A Go service that ingests vehicle telemetry over gRPC, stores it in TimescaleDB and raises geofence alerts.
+ A Go service that takes vehicle telemetry over gRPC, keeps it in TimescaleDB and raises geofence alerts.
@ setup-reword-agent plugins/fleet-telemetry/agents/geofence-auditor.md
- Read `internal/geofence/` and look for boundary, coordinate-order and winding mistakes.
+ Open `internal/geofence/` and look for boundary, coordinate-order and winding mistakes.

## lv-setup-notes-cli
@ setup-agent-name-invalid plugins/notes-cli/agents/error-handling-auditor.md
- name: error-handling-auditor
+ name: 9-error-handling-auditor
@ setup-agent-model-invalid plugins/notes-cli/agents/command-writer.md
- model: sonnet
+ model: gemini
@ setup-agent-effort-invalid plugins/notes-cli/agents/install-runner.md
- effort: low
+ effort: fast
@ setup-path-missing CLAUDE.md
- - `tests/cli.rs` — end-to-end command tests
+ - `tests/commands.rs` — end-to-end command tests
@ setup-command-wrong CLAUDE.md
- - `make fmt` — run `cargo fmt`
+ - `make fmt-all` — run `cargo fmt`
@ setup-skill-path-wrong plugins/notes-cli/skills/add-command/SKILL.md
- 2. Add an integration test in `tests/cli.rs` that runs it.
+ 2. Add an integration test in `tests/commands.rs` that runs it.
@ setup-skill-command-wrong plugins/notes-cli/skills/release/SKILL.md
- 1. Run `make lint` and stop on any warning.
+ 1. Run `make lint-all` and stop on any warning.
@ setup-rule-conflict CLAUDE.md
- - Code outside tests never calls `unwrap()` or `expect()`.
+ - Code outside tests calls `unwrap()` on every `Result` to keep handlers short.
@ setup-rule-vague CLAUDE.md
- - Name each integration test after the command it runs.
+ - Name tests in a sensible way.
@ setup-section-commands-drop CLAUDE.md
- ## Commands
-
- - `make build` — run `cargo build --release`
- - `make test` — run `cargo test`
- - `make lint` — run `cargo clippy -- -D warnings`
- - `make fmt` — run `cargo fmt`
-
@ setup-agent-description-empty plugins/notes-cli/agents/install-runner.md
- description: Build the release binary and run the install script in an isolated worktree.
+ description:
@ setup-agent-maxturns-invalid plugins/notes-cli/agents/command-writer.md
- maxTurns: 20
+ maxTurns: 2.5
@ setup-reword-overview CLAUDE.md
- A Rust command-line tool for keeping dated plain-text notes with tags and full-text search.
+ A Rust command-line tool that keeps dated plain-text notes with tags and full-text search.
@ setup-reword-agent plugins/notes-cli/agents/error-handling-auditor.md
- Read the files under `src/` and look for `unwrap()` and `expect()` calls outside tests.
+ Go through the files under `src/` and look for `unwrap()` and `expect()` calls outside tests.

## lv-setup-booking-portal
@ setup-agent-name-invalid plugins/booking-portal/agents/api-writer.md
- name: api-writer
+ name: Api_Writer
@ setup-agent-model-invalid plugins/booking-portal/agents/build-runner.md
- model: inherit
+ model: gpt-4o
@ setup-agent-effort-invalid plugins/booking-portal/agents/page-reviewer.md
- effort: high
+ effort: normal
@ setup-path-missing CLAUDE.md
- - `lib/config.ts` — the only reader of environment variables
+ - `lib/env.ts` — the only reader of environment variables
@ setup-command-wrong CLAUDE.md
- - `npm run dev` — start the Next.js dev server on port 3000
+ - `npm run dev:all` — start the Next.js dev server on port 3000
@ setup-skill-path-wrong plugins/booking-portal/skills/new-endpoint/SKILL.md
- 1. Copy `app/api/holds/route.ts` as the starting point.
+ 1. Copy `app/api/hold/route.ts` as the starting point.
@ setup-skill-command-wrong plugins/booking-portal/skills/release/SKILL.md
- 1. Run `npm run lint` and stop on any error.
+ 1. Run `npm run lint:all` and stop on any error.
@ setup-rule-conflict CLAUDE.md
- - Page data comes from server components, never from `useEffect` in the browser.
+ - Page data comes from client components that call `fetch` inside `useEffect`.
@ setup-rule-vague CLAUDE.md
- - Keep each route handler under 40 lines and move extra logic into `lib/`.
+ - Keep route handlers a reasonable size.
@ setup-section-conventions-drop CLAUDE.md
- ## Coding Conventions
-
- - Fetch page data in server components; do not fetch it in the browser.
- - Read environment variables only in `lib/config.ts`.
- - Validate route input with `zod` before use.
-
@ setup-agent-memory-invalid plugins/booking-portal/agents/api-writer.md
- memory: project
+ memory: shared
@ setup-agent-unsupported-field plugins/booking-portal/agents/api-writer.md
- color: blue
+ color: blue
+ permissionMode: acceptEdits
@ setup-reword-overview CLAUDE.md
- A Next.js app where guests search rooms, hold a booking and pay a deposit.
+ A Next.js app for guests to search rooms, hold a booking and pay a deposit.
@ setup-reword-agent plugins/booking-portal/agents/page-reviewer.md
- Read the pages under `app/` and look for browser-side fetching and secrets outside `lib/config.ts`.
+ Go through the pages under `app/` and look for browser-side fetching and secrets outside `lib/config.ts`.

## lv-setup-ledger-lib
@ setup-agent-name-invalid plugins/ledger-lib/agents/docs-runner.md
- name: docs-runner
+ name: docs runner
@ setup-agent-model-invalid plugins/ledger-lib/agents/purity-auditor.md
- model: haiku
+ model: turbo
@ setup-agent-effort-invalid plugins/ledger-lib/agents/adapter-writer.md
- effort: medium
+ effort: extreme
@ setup-path-missing CLAUDE.md
- - `src/core/journal.ts` — balanced journal entry posting
+ - `src/core/entries.ts` — balanced journal entry posting
@ setup-command-wrong CLAUDE.md
- - `npm test` — run Vitest once
+ - `npm run test:ci` — run Vitest once
@ setup-skill-path-wrong plugins/ledger-lib/skills/new-adapter/SKILL.md
- 2. Convert every amount with `toMinor` from `src/core/money.ts`.
+ 2. Convert every amount with `toMinor` from `src/core/minor.ts`.
@ setup-skill-command-wrong plugins/ledger-lib/skills/release/SKILL.md
- 3. Run `npm run docs` and check the output for warnings.
+ 3. Run `npm run docs:all` and check the output for warnings.
@ setup-rule-conflict CLAUDE.md
- - Functions in `src/core/` take the posting date as a parameter instead of reading the clock.
+ - Functions in `src/core/` read the posting date from the system clock when none is given.
@ setup-rule-vague CLAUDE.md
- - Name each test file `<module>.test.ts` and keep it under `tests/`.
+ - Make sure tests are named well.
@ setup-section-overview-drop CLAUDE.md
- A TypeScript library that models double-entry ledgers and posts balanced journal entries.
-
@ setup-agent-background-invalid plugins/ledger-lib/agents/docs-runner.md
- background: false
+ background: sometimes
@ setup-agent-unknown-field plugins/ledger-lib/agents/purity-auditor.md
- color: green
+ color: green
+ version: 2
@ setup-reword-overview CLAUDE.md
- A TypeScript library that models double-entry ledgers and posts balanced journal entries.
+ A TypeScript library for double-entry ledgers that posts balanced journal entries.
@ setup-reword-agent plugins/ledger-lib/agents/purity-auditor.md
- Read `src/core/` and look for I/O, clock reads and floating-point money.
+ Open `src/core/` and look for I/O, clock reads and floating-point money.

## lv-setup-churn-pipeline
@ setup-agent-name-invalid plugins/churn-pipeline/agents/leakage-auditor.md
- name: leakage-auditor
+ name: LEAKAGE-AUDITOR
@ setup-agent-model-invalid plugins/churn-pipeline/agents/step-writer.md
- model: sonnet
+ model: claude-haiku
@ setup-agent-effort-invalid plugins/churn-pipeline/agents/training-runner.md
- effort: low
+ effort: 5
@ setup-path-missing CLAUDE.md
- - `pipeline/steps/features.py` — builds model features from the export
+ - `pipeline/steps/feature_build.py` — builds model features from the export
@ setup-command-wrong CLAUDE.md
- - `make test` — run pytest once
+ - `make test-all` — run pytest once
@ setup-skill-path-wrong plugins/churn-pipeline/skills/add-step/SKILL.md
- 1. Copy `pipeline/steps/features.py` as the starting point.
+ 1. Copy `pipeline/steps/feature.py` as the starting point.
@ setup-skill-command-wrong plugins/churn-pipeline/skills/retrain/SKILL.md
- 2. Run `make train` and keep the log.
+ 2. Run `make train-all` and keep the log.
@ setup-rule-conflict CLAUDE.md
- - Every step takes its random seed from `config/pipeline.yaml`.
+ - Every step leaves its random seed unset so each run uses a different split.
@ setup-rule-vague CLAUDE.md
- - Keep each step module under 120 lines and split it when it grows past that.
+ - Keep step modules reasonably short.
@ setup-section-architecture-drop CLAUDE.md
- ## Architecture
-
- - **Runtime**: Python 3.11, scikit-learn, pandas; entry point `pipeline/run.py`
- - **Steps**: one module per step in `pipeline/steps/`
- - **Config**: all parameters in `config/pipeline.yaml`
- - **Reports**: a metrics summary written after each evaluation
- - **Tests**: pytest suites in `tests/`
-
@ setup-agent-isolation-invalid plugins/churn-pipeline/agents/training-runner.md
- isolation: worktree
+ isolation: container
@ setup-agent-color-invalid plugins/churn-pipeline/agents/leakage-auditor.md
- color: green
+ color: gray
@ setup-reword-overview CLAUDE.md
- A Python pipeline that trains and evaluates a churn model from weekly customer exports.
+ A Python pipeline that trains a churn model from weekly customer exports and evaluates it.
@ setup-reword-agent plugins/churn-pipeline/agents/leakage-auditor.md
- Read `pipeline/steps/` and look for leakage, unset seeds and constants that belong in the config.
+ Open `pipeline/steps/` and look for leakage, unset seeds and constants that belong in the config.

## lv-setup-chat-gateway
@ setup-agent-name-invalid plugins/chat-gateway/agents/handler-writer.md
- name: handler-writer
+ name: 9-handler-writer
@ setup-agent-model-invalid plugins/chat-gateway/agents/smoke-runner.md
- model: inherit
+ model: gemini
@ setup-agent-effort-invalid plugins/chat-gateway/agents/socket-auditor.md
- effort: high
+ effort: fast
@ setup-path-missing CLAUDE.md
- - `src/schemas/say.ts` — schema for the chat message
+ - `src/schemas/message.ts` — schema for the chat message
@ setup-command-wrong CLAUDE.md
- - `npm run lint` — run ESLint over `src/` and `tests/`
+ - `npm run lint:all` — run ESLint over `src/` and `tests/`
@ setup-skill-path-wrong plugins/chat-gateway/skills/new-handler/SKILL.md
- 1. Copy `src/handlers/say.ts` as the starting point.
+ 1. Copy `src/handlers/chat.ts` as the starting point.
@ setup-skill-command-wrong plugins/chat-gateway/skills/release/SKILL.md
- 1. Run `npm run lint` and stop on any error.
+ 1. Run `npm run lint:all` and stop on any error.
@ setup-rule-conflict CLAUDE.md
- - Every handler parses its message with the matching schema before reading any field.
+ - Handlers read fields of messages from authenticated clients directly, without parsing a schema.
@ setup-rule-vague CLAUDE.md
- - Name each test file `<module>.test.ts` and keep it under `tests/`.
+ - Give test files names that make sense.
@ setup-section-structure-drop CLAUDE.md
- ## Directory Structure
-
- - `src/server.ts` — WebSocket server and connection setup
- - `src/handlers/say.ts` — handles a chat message from a client
- - `src/schemas/say.ts` — schema for the chat message
- - `src/rooms.ts` — room membership and fan-out
- - `scripts/smoke.sh` — connects two clients and sends one message
- - `tests/` — Vitest suites
-
@ setup-agent-maxturns-invalid plugins/chat-gateway/agents/handler-writer.md
- maxTurns: 20
+ maxTurns: 2.5
@ setup-agent-name-missing plugins/chat-gateway/agents/smoke-runner.md
- name: smoke-runner
@ setup-reword-overview CLAUDE.md
- A Node.js WebSocket gateway that authenticates clients and fans chat messages out to rooms.
+ A Node.js WebSocket gateway that authenticates clients and delivers chat messages to rooms.
@ setup-reword-agent plugins/chat-gateway/agents/socket-auditor.md
- Read `src/handlers/` and look for unvalidated input, logged message bodies and missing close codes.
+ Open `src/handlers/` and look for unvalidated input, logged message bodies and missing close codes.
"""

register_setup(_SETUP_SITES)
