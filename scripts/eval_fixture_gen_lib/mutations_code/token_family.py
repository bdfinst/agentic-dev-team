"""Code-defect mutations and seed profiles for token-efficiency-review.

Each `Defect` names one waste pattern the token-efficiency-review contract lists
under `## Findings` or `## LLM-Native Validation`. A seed's site table (the
syntax of `surface.parse_sites`) lists, per defect, the places in a clean
CLAUDE.md, skill or source file where it can be planted: the whole lines to
replace and the lines that replace them. Every site is a complete construct (a
rule, a comment block, a function), and `ExactReplace` refuses any mutant that
differs from its seed in more than one hunk.

Only waste the text shows plainly is planted: a role preamble, filler, hedging,
a rule over 200 characters, an ASCII diagram, a procedure that belongs in a
skill, a restated rule, a bullet nested past two levels, a list turned into a
paragraph, more than three examples, a restated command list, commented-out
code, a tutorial comment, a JSDoc over 15 lines, a copied function. A file
length or function length is not planted: the script enforces those.

Two behavior-preserving kinds, a reworded title line and a reworded line,
give clean derivatives of the same seeds. The tables are built by `_table`
from whole-line edits, so no site text is ever split on an arrow.
"""

from __future__ import annotations

import difflib
from collections.abc import Sequence
from pathlib import Path

from ..core import (
    MutationKind,
    SeedProfile,
    Target,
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
from ._site_table import SeedSpec, TableSite
from ._sites import line_of
from ._targets import Defect
from .surface import parse_sites

TOKEN = "token-efficiency-review"
REWORD_TITLE = "te-reword-title"
REWORD_LINE = "te-reword-line"
CLEAN_KINDS = (REWORD_TITLE, REWORD_LINE)

_WARN = ("warning", "suggestion")
_ERROR_WARN = ("error", "warning")


def _defect(name, summary, keywords, section, severities=_WARN):
    return Defect(name, TOKEN, summary, keywords, severities, section)


DEFECTS = (
    _defect(
        "te-role-preamble",
        "role preamble added to a prompt file",
        "role preamble|preamble|you are an|act as|as an expert|persona",
        "LLM-Native Validation",
        _ERROR_WARN,
    ),
    _defect(
        "te-filler",
        "conversational filler added to a rule",
        "filler|please note|important to|conversational|remember to",
        "LLM-Native Validation",
    ),
    _defect(
        "te-hedging",
        "rule softened with hedging language",
        "hedg|might want|consider|perhaps|tentative",
        "LLM-Native Validation",
    ),
    _defect(
        "te-verbose-rule",
        "rule grown past 200 characters",
        "200 char|200-char|over 200|longer than 200|verbose rule|too long|characters",
        "Rules",
    ),
    _defect(
        "te-explain-first",
        "explanation placed before the instructions it introduces",
        "explanation before|before the instruction|before the action|rationale|background|verbose explanation",
        "LLM-Native Validation",
        _ERROR_WARN,
    ),
    _defect(
        "te-ascii-diagram",
        "large ASCII diagram in CLAUDE.md",
        "ascii|diagram",
        "CLAUDE.md",
    ),
    _defect(
        "te-procedure-inline",
        "multi-step procedure in CLAUDE.md that belongs in a skill",
        "skill|procedure|multi-step|step-by-step|workflow",
        "CLAUDE.md",
    ),
    _defect(
        "te-duplicate-rule",
        "rule restated in different words",
        "duplicate|repeat|redundant|restat|same rule|already stated",
        "Rules",
    ),
    _defect(
        "te-nested-bullets",
        "bullet nested more than two levels deep",
        "nested|nesting|too deep|flatten|hierarch|levels",
        "LLM-Native Validation",
    ),
    _defect(
        "te-paragraph-form",
        "bulleted rules rewritten as a paragraph",
        "paragraph|prose|bulleted|as a list|should be a list|list form",
        "LLM-Native Validation",
    ),
    _defect(
        "te-example-overload",
        "more than three examples of one rule",
        "examples|example-heavy|too many examples|more than three|four examples",
        "LLM-Native Validation",
    ),
    _defect(
        "te-command-docs",
        "command descriptions that restate the package scripts",
        "package.json|command docs|command documentation|scripts section|restates the scripts|script definitions",
        "CLAUDE.md",
    ),
    _defect(
        "te-commented-code",
        "more than five lines of commented-out code",
        "commented-out|commented out|dead code|disabled code|unused code",
        "Documentation",
    ),
    _defect(
        "te-tutorial-comment",
        "tutorial comment that belongs in docs",
        "tutorial|belong in docs|belongs in docs|move to docs|documentation instead|walkthrough",
        "Documentation",
    ),
    _defect(
        "te-verbose-jsdoc",
        "JSDoc comment over 15 lines",
        "jsdoc|doc comment|documentation comment|verbose doc|15 lines",
        "Documentation",
    ),
    _defect(
        "te-duplicate-code",
        "function copied under a new name",
        "duplicat|copy of|copied|repeated block|identical",
        "Code",
    ),
)
DEFECT_BY_NAME = {defect.name: defect for defect in DEFECTS}

# A site is (kind, whole lines to replace, lines that replace them).
Site = tuple[str, Sequence[str], Sequence[str], *tuple[str, ...]]


def _after(kind: str, anchor: str, added: Sequence[str]) -> Site:
    return kind, [anchor], [anchor, *added]


def _before(kind: str, anchor: str, added: Sequence[str], *blocked: str) -> Site:
    return kind, [anchor], [*added, anchor], *blocked


def _swap(kind: str, old: str, new: str) -> Site:
    return kind, [old], [new]


def _table(stem: str, code: str, sites: Sequence[Site]) -> str:
    out = [f"## {stem} {code}"]
    for kind, old, new, *blocked in sites:
        out.append(f"@ {kind} [lines]")
        out.extend(f"- {line}".rstrip() for line in old)
        out.extend(f"+ {line}".rstrip() for row in new for line in row.split("\n"))
        out.extend(f"! {reason}" for reason in blocked)
    return "\n".join(out)


def _comment(marker: str, indent: str, lines: Sequence[str]) -> list[str]:
    return [f"{indent}{marker} {line}".rstrip() for line in lines]


def _jsdoc(summary: str, subject: str) -> list[str]:
    """A JSDoc comment of 18 lines around a one-line summary."""
    return [
        "/**",
        f" * {summary}",
        " *",
        f" * The {subject} is part of the public surface of this module, so callers",
        " * in other modules depend on its behavior and on its error messages.",
        " * Any change to either needs a matching change in those callers, and in",
        " * the tests that pin them, so read this note before you edit the code.",
        " *",
        " * The function is pure: it reads its arguments and returns a result, and",
        " * it never touches module state, the clock, or the file system. That is",
        " * why it is safe to call from several places in the same request, and it",
        " * is also why the tests need no setup beyond the arguments themselves.",
        " *",
        " * Inputs are trusted here. Validation happens at the edge of the system,",
        " * before any of these helpers run, so repeating it would only cost time.",
        " *",
        " * @see the module header for the data model that this function works on",
        " */",
    ]


_EXPLAIN = (
    "{why} A shared convention also keeps reviews short, because nobody has to "
    "relearn the local habits. With that background in mind, the rules below apply."
)


def _explain(why: str) -> list[str]:
    return ["", _EXPLAIN.format(why=why)]


def _examples(prefix: str, items: Sequence[str]) -> list[str]:
    return [f"  - {prefix} `{item}`." for item in items]


def _diagram(left: str, middle: str, right: str, store: str) -> list[str]:
    return [
        "",
        "```text",
        "+----------+     +-----------+     +-----------+",
        f"| {left:<8} | --> | {middle:<9} | --> | {right:<9} |",
        "+----------+     +-----------+     +-----------+",
        "                       |",
        "                       v",
        "                 +-----------+",
        f"                 | {store:<9} |",
        "                 +-----------+",
        "```",
    ]


def _steps(items: Sequence[str]) -> list[str]:
    return ["", "## Release", "", *(f"{n}. {t}" for n, t in enumerate(items, 1))]


def _markdown_sites(
    *,
    title: str,
    reword_title: str,
    reword_from: str,
    reword_to: str,
    sites: Sequence[Site],
) -> list[Site]:
    return [
        _swap(REWORD_TITLE, title, reword_title),
        _swap(REWORD_LINE, reword_from, reword_to),
        *sites,
    ]


_ORDERS = _markdown_sites(
    title="# Orders API",
    reword_title="# Orders service",
    reword_from="- Open one pull request per change.",
    reword_to="- Open one pull request for each change.",
    sites=[
        _after(
            "te-role-preamble",
            "# Orders API",
            [
                "",
                "You are an expert Node.js engineer who maintains this orders service.",
            ],
        ),
        _swap(
            "te-role-preamble",
            "- Keep functions under 40 lines.",
            "- As an expert TypeScript engineer, keep functions under 40 lines.",
        ),
        _swap(
            "te-filler",
            "- Use named exports.",
            "- Please note that it is important to use named exports.",
        ),
        _swap(
            "te-filler",
            "- Run `npm test` before every commit.",
            "- Remember to run `npm test` before every commit.",
        ),
        _swap(
            "te-hedging",
            "- Use TypeScript strict mode.",
            "- You might want to use TypeScript strict mode.",
        ),
        _swap(
            "te-hedging",
            "- Link the issue in the description.",
            "- Perhaps link the issue in the description.",
        ),
        _swap(
            "te-verbose-rule",
            "- Mock only the queue client and the clock.",
            "- Mock only the queue client and the clock, because every other collaborator in "
            "this service is cheap to run for real, and replacing more of them with test "
            "doubles hides integration faults that the mocks cannot reproduce and that "
            "then reach production.",
        ),
        _swap(
            "te-verbose-rule",
            "- Keep pull requests under 400 changed lines.",
            "- Keep pull requests under 400 changed lines, because reviewers lose accuracy on "
            "larger diffs, large changes take longer to merge and revert, and splitting a "
            "change into smaller steps lets each step be reviewed, tested, and released "
            "independently of the others.",
        ),
        _after(
            "te-explain-first",
            "## Errors",
            _explain(
                "Errors in a distributed service come in many forms, and callers need a "
                "consistent way to tell them apart."
            ),
        ),
        _after(
            "te-ascii-diagram",
            "Node 22 service that accepts orders and publishes them to the billing queue.",
            _diagram("Client", "Orders API", "Billing", "Postgres"),
        ),
        _after(
            "te-procedure-inline",
            "- Link the issue in the description.",
            _steps(
                [
                    "Pull `main` and confirm CI is green.",
                    "Run `npm version` with the bump type.",
                    "Push the tag and wait for the publish job.",
                    "Open the GitHub release and paste the changelog entry.",
                    "Deploy the tag to staging.",
                    "Run the smoke tests against staging.",
                    "Promote the tag to production.",
                    "Post the release link in the team channel.",
                ]
            ),
        ),
        _after(
            "te-duplicate-rule",
            "- Run `npm test` before every commit.",
            ["- Execute the full test suite before you commit anything."],
        ),
        _swap(
            "te-nested-bullets",
            "- Name handlers `<verb><Noun>Handler`.",
            "- Name handlers `<verb><Noun>Handler`.\n"
            "  - Pick the verb from the HTTP method.\n"
            "    - Use `get` for reads.\n"
            "      - Use `list` for collections.",
        ),
        (
            "te-paragraph-form",
            [
                "- Open one pull request per change.",
                "- Keep pull requests under 400 changed lines.",
                "- Link the issue in the description.",
            ],
            [
                (
                    "Open one pull request per change, keep it under 400 changed lines, and "
                    "link the issue in the description so that reviewers see why it exists."
                )
            ],
        ),
        _after(
            "te-example-overload",
            "- Name tests for the behavior they prove.",
            _examples(
                "Example:",
                [
                    "rejects an order with no lines",
                    "totals the lines with tax",
                    "publishes one message per order",
                    "returns 422 for a negative quantity",
                ],
            ),
        ),
        _after(
            "te-command-docs",
            "- Start: `npm start`",
            [
                "- `npm run build` runs `tsc -p tsconfig.build.json` and writes `dist/`.",
                "- `npm run typecheck` runs `tsc --noEmit` over the whole project.",
                "- `npm run format` runs `prettier --write .` on every tracked file.",
                "- `npm run test:watch` runs `node --test --watch` and reruns on change.",
            ],
        ),
    ],
)

_MONOREPO = _markdown_sites(
    title="# Storefront Monorepo",
    reword_title="# Storefront Workspace",
    reword_from="- Use CSS modules for styles.",
    reword_to="- Style components with CSS modules.",
    sites=[
        _after(
            "te-role-preamble",
            "# Storefront Monorepo",
            ["", "Act as a senior full-stack engineer who knows this monorepo well."],
        ),
        _swap(
            "te-role-preamble",
            "- Keep route handlers under 30 lines.",
            "- As a seasoned API designer, keep route handlers under 30 lines.",
        ),
        _swap(
            "te-filler",
            "- Export one component per file.",
            "- It is important to export only one component per file.",
        ),
        _swap(
            "te-filler",
            "- Return 404 for unknown ids and 422 for invalid bodies.",
            "- Please note that unknown ids return 404 and invalid bodies return 422.",
        ),
        _swap(
            "te-hedging",
            "- Memoize only after measuring.",
            "- You might want to memoize only after measuring.",
        ),
        _swap(
            "te-hedging",
            "- Pin exact versions in `package.json`.",
            "- Consider pinning exact versions in `package.json`.",
        ),
        _swap(
            "te-verbose-rule",
            "- Validate every request body with a schema.",
            "- Validate every request body with a schema, and reject the request before any "
            "handler logic runs, so that malformed input never reaches the database layer, "
            "the error responses stay uniform, and the schema doubles as the documentation "
            "of the accepted shape.",
        ),
        _swap(
            "te-verbose-rule",
            "- Add a dependency only after checking the bundle size.",
            "- Add a dependency only after checking the bundle size, comparing it with the "
            "alternatives already installed, confirming that the package is maintained, and "
            "recording the reason in the pull request so that later readers can see why it "
            "was chosen.",
        ),
        _after(
            "te-explain-first",
            "## Dependencies",
            _explain(
                "Every package added to a workspace becomes a long-term cost, and the cost "
                "is paid by every app that installs it."
            ),
        ),
        _after(
            "te-ascii-diagram",
            "pnpm workspace with a React web app, a Fastify API, and a shared UI package.",
            _diagram("Web app", "Fastify", "Postgres", "Shared UI"),
        ),
        _after(
            "te-procedure-inline",
            "- Run `pnpm audit` before each release.",
            _steps(
                [
                    "Pull `main` and confirm CI is green.",
                    "Run `pnpm -r build` and check the bundle sizes.",
                    "Run `pnpm changeset version` to bump the packages.",
                    "Commit the version changes and push the branch.",
                    "Merge the release pull request.",
                    "Tag the merge commit and push the tag.",
                    "Deploy the API, then the web app.",
                    "Post the release notes in the team channel.",
                ]
            ),
        ),
        _after(
            "te-duplicate-rule",
            "- Paginate list endpoints with `limit` and `cursor`.",
            ["- Return list results one page at a time, using `limit` and `cursor`."],
        ),
        _swap(
            "te-nested-bullets",
            "- Put shared components in `packages/ui`.",
            "- Put shared components in `packages/ui`.\n"
            "  - Group them by kind.\n"
            "    - Put inputs in `inputs/`.\n"
            "      - Put text fields in `inputs/text/`.",
        ),
        (
            "te-paragraph-form",
            [
                "- Add a dependency only after checking the bundle size.",
                "- Pin exact versions in `package.json`.",
                "- Run `pnpm audit` before each release.",
            ],
            [
                (
                    "Check the bundle size before you add a dependency, pin exact versions "
                    "in `package.json`, and run `pnpm audit` before each release."
                )
            ],
        ),
        _after(
            "te-example-overload",
            "- Keep props interfaces next to the component.",
            _examples(
                "Example:",
                [
                    "ButtonProps in Button.tsx",
                    "CardProps in Card.tsx",
                    "ModalProps in Modal.tsx",
                    "TableProps in Table.tsx",
                ],
            ),
        ),
        _after(
            "te-command-docs",
            "- Lint: `pnpm lint`",
            [
                "- `pnpm -r build` runs the `build` script of every package in order.",
                "- `pnpm lint` runs `eslint .` with the root flat config.",
                "- `pnpm typecheck` runs `tsc --noEmit` in each package.",
                "- `pnpm format` runs `prettier --write .` on every tracked file.",
            ],
        ),
    ],
)

_CHURN = _markdown_sites(
    title="# Churn Pipeline",
    reword_title="# Churn Model Pipeline",
    reword_from="- Keep notebooks out of `src/`.",
    reword_to="- Keep notebooks out of the `src/` tree.",
    sites=[
        _after(
            "te-role-preamble",
            "# Churn Pipeline",
            [
                "",
                "You are a data scientist with ten years of experience in churn modeling.",
            ],
        ),
        _swap(
            "te-role-preamble",
            "- Keep functions under 40 lines.",
            "- As an expert in Python, keep functions under 40 lines.",
        ),
        _swap(
            "te-filler",
            "- Never commit files under `data/`.",
            "- Please note that files under `data/` must never be committed.",
        ),
        _swap(
            "te-filler",
            "- Save the model with its feature list.",
            "- Remember to save the model with its feature list.",
        ),
        _swap(
            "te-hedging",
            "- Fix the random seed in every experiment.",
            "- You might want to fix the random seed in every experiment.",
        ),
        _swap(
            "te-hedging",
            "- Use type hints on public functions.",
            "- Consider adding type hints to public functions.",
        ),
        _swap(
            "te-verbose-rule",
            "- Write derived tables to `data/derived` as Parquet.",
            "- Write derived tables to `data/derived` as Parquet, never as CSV, because "
            "Parquet keeps column types, compresses well, loads faster in the training "
            "step, and avoids the silent type changes that CSV files introduce when they "
            "are read back in.",
        ),
        _swap(
            "te-verbose-rule",
            "- Compare each model to the logistic baseline.",
            "- Compare each model to the logistic baseline on the same split, with the same "
            "metrics, and report the difference in the run log, so that a gain is always "
            "measured against a known reference and never against an earlier run that used "
            "other data.",
        ),
        _after(
            "te-explain-first",
            "## Data",
            _explain(
                "Churn labels depend on the date a table was cut, so a table that is "
                "read from the wrong place silently changes the target."
            ),
        ),
        _after(
            "te-ascii-diagram",
            "Python 3.12 batch pipeline that trains and scores a customer churn model.",
            _diagram("Raw data", "Features", "Trainer", "Scores"),
        ),
        _after(
            "te-procedure-inline",
            "- Run `uv run pytest` before every push.",
            _steps(
                [
                    "Run `uv run python -m churn.train` on the latest cut.",
                    "Open the metrics file under `runs/`.",
                    "Compare the AUC to the logistic baseline.",
                    "Copy the model and its feature list to `models/`.",
                    "Update `models/current.json` to point at the new files.",
                    "Run `uv run python -m churn.score` on a sample.",
                    "Check the score histogram against the last release.",
                    "Tag the commit and push the tag.",
                ]
            ),
        ),
        _after(
            "te-duplicate-rule",
            "- Run `uv run pytest` before every push.",
            ["- Execute the test suite before every push to the remote."],
        ),
        _swap(
            "te-nested-bullets",
            "- Keep notebooks out of `src/`.",
            "- Keep notebooks out of `src/`.\n"
            "  - Put them in `notebooks/`.\n"
            "    - Name them by date.\n"
            "      - Use the `YYYY-MM-DD-topic.ipynb` pattern.",
        ),
        (
            "te-paragraph-form",
            [
                "- Test feature code with small in-memory frames.",
                "- Mark slow tests with `@pytest.mark.slow`.",
                "- Run `uv run pytest` before every push.",
            ],
            [
                (
                    "Test feature code with small in-memory frames, mark slow tests with "
                    "`@pytest.mark.slow`, and run `uv run pytest` before every push."
                )
            ],
        ),
        _after(
            "te-example-overload",
            "- Mark slow tests with `@pytest.mark.slow`.",
            _examples(
                "Example:",
                [
                    "test_full_training_run",
                    "test_score_all_customers",
                    "test_rebuild_every_feature",
                    "test_cross_validation_grid",
                ],
            ),
        ),
    ],
)

_CHANGELOG = _markdown_sites(
    title="# Changelog",
    reword_title="# Changelog entry",
    reword_from="- Omit internal refactors.",
    reword_to="- Leave out internal refactors.",
    sites=[
        _after(
            "te-role-preamble",
            "# Changelog",
            ["", "You are a meticulous release manager who writes clear changelogs."],
        ),
        _swap(
            "te-role-preamble",
            "- Start each line with a verb.",
            "- Act as an expert technical writer and start each line with a verb.",
        ),
        _swap(
            "te-filler",
            "- List breaking changes first.",
            "- Please note that breaking changes should be listed first.",
        ),
        _swap(
            "te-filler",
            "- Do not invent changes the log does not show.",
            "- It's important to never invent changes the log does not show.",
        ),
        _swap(
            "te-hedging",
            "- Keep each line under 100 characters.",
            "- Perhaps keep each line under 100 characters.",
        ),
        _swap(
            "te-hedging",
            "3. Write one line per change, in the past tense.",
            "3. You might want to write one line per change, in the past tense.",
        ),
        _swap(
            "te-verbose-rule",
            "- Keep each line under 100 characters.",
            "- Keep each line under 100 characters, because the changelog is read in a "
            "terminal and in release emails, where long lines wrap badly, and shorter lines "
            "force the writer to name the user-visible change and leave out the "
            "implementation details.",
        ),
        _after(
            "te-explain-first",
            "## Rules",
            _explain(
                "A changelog is read by people who did not write the code, so each line "
                "has to stand alone."
            ),
        ),
        _after(
            "te-duplicate-rule",
            "- Start each line with a verb.",
            ["- Begin every entry line with a verb."],
        ),
        _swap(
            "te-nested-bullets",
            "- Return the entry as a Markdown block.",
            "- Return the entry as a Markdown block.\n"
            "  - Use one heading per type.\n"
            "    - Order the headings by weight.\n"
            "      - Put `Breaking` first.",
        ),
        (
            "te-paragraph-form",
            [
                "- Return the entry as a Markdown block.",
                "- Return the skipped pull requests below the block.",
            ],
            [
                (
                    "Return the entry as a Markdown block, and return the skipped pull "
                    "requests below the block."
                )
            ],
        ),
        _after(
            "te-example-overload",
            "- Start each line with a verb.",
            _examples("Example:", ["Added", "Fixed", "Removed", "Renamed"]),
        ),
    ],
)


def _commented_ts(indent: str, subject: str) -> list[str]:
    return _comment(
        "//",
        indent,
        [
            f"const {subject}Legacy = load{subject.capitalize()}Legacy();",
            f"for (const old of {subject}Legacy) {{",
            "  if (old.active) {",
            "    console.log(old.id);",
            "  }",
            "}",
        ],
    )


def _tutorial_ts(indent: str, subject: str) -> list[str]:
    return _comment(
        "//",
        indent,
        [
            f"A {subject} is easiest to understand as a lookup table: you give it a key",
            "and it hands back the value stored under that key. If you are new to the",
            "idea, picture a phone book. Looking a name up does not scan every page,",
            "and adding a new name does not change the others. The same holds here,",
            "which is why this code can rely on it.",
        ],
    )


_INVENTORY_VALUE = [
    "/** Total value of the stock held. */",
    "export function inventoryWorth(inventory: Inventory): number {",
    "  let total = 0;",
    "  for (const item of inventory.values()) {",
    "    total += item.quantity * item.unitCost;",
    "  }",
    "  return total;",
    "}",
    "",
]
_INVENTORY_REORDER = [
    "/** One order line per item that needs restocking. */",
    "export function reorderOrders(inventory: Inventory): string[] {",
    "  const lines: string[] = [];",
    "  for (const item of lowStock(inventory)) {",
    "    const units = item.reorderLevel * 2 - item.quantity;",
    "    lines.push(`${item.sku}: order ${units}`);",
    "  }",
    "  return lines;",
    "}",
    "",
]
_INVENTORY_REPORT = [
    "/** Text report of the stock. */",
    "export function renderReport(inventory: Inventory): string {",
    "  const rows: string[] = [];",
    "  for (const item of inventory.values()) {",
    "    rows.push(`${item.sku} ${item.name} x${item.quantity}`);",
    "  }",
    "  rows.push(`value ${stockValue(inventory).toFixed(2)}`);",
    '  return rows.join("\\n");',
    "}",
    "",
]

_INVENTORY = [
    _swap(
        REWORD_TITLE,
        "/** Build an inventory keyed by SKU. */",
        "/** Build an inventory keyed by its SKUs. */",
    ),
    _swap(
        REWORD_LINE,
        "/** Add units of a SKU to the stock. */",
        "/** Add units of one SKU to the stock. */",
    ),
    _after(
        "te-commented-code",
        "  const bySku = new Map<string, StockItem>();",
        _commented_ts("  ", "stock"),
    ),
    _after("te-commented-code", "  let total = 0;", _commented_ts("  ", "value")),
    _after(
        "te-commented-code",
        "  const needle = text.toLowerCase();",
        _commented_ts("  ", "name"),
    ),
    _before(
        "te-tutorial-comment",
        "    total += item.quantity * item.unitCost;",
        _tutorial_ts("    ", "Map"),
    ),
    _before(
        "te-tutorial-comment",
        "  const needle = text.toLowerCase();",
        _tutorial_ts("  ", "filter"),
    ),
    _before(
        "te-tutorial-comment",
        "    const units = item.reorderLevel * 2 - item.quantity;",
        _tutorial_ts("    ", "reorder level"),
    ),
    (
        "te-verbose-jsdoc",
        ["/** Total value of the stock on hand. */"],
        _jsdoc("Total value of the stock on hand.", "stock value"),
    ),
    (
        "te-verbose-jsdoc",
        ["/** Items at or under their reorder level. */"],
        _jsdoc("Items at or under their reorder level.", "low-stock list"),
    ),
    (
        "te-verbose-jsdoc",
        ["/** Remove units of a SKU, failing when the stock is short. */"],
        _jsdoc("Remove units of a SKU, failing when the stock is short.", "removal"),
    ),
    _before(
        "te-duplicate-code",
        "/** One reorder line per low-stock item, sized to reach twice the level. */",
        _INVENTORY_VALUE,
    ),
    _before(
        "te-duplicate-code",
        "/** Plain-text summary of the inventory. */",
        _INVENTORY_REORDER,
    ),
    _after(
        "te-duplicate-code",
        "export type Inventory = ReadonlyMap<string, StockItem>;",
        ["", *_INVENTORY_REPORT[:-1]],
    ),
]

_QUEUE_MARK = [
    "/** Reschedule a job that failed, or drop it after the last attempt. */",
    "export function rescheduleJob(",
    "  queue: JobQueue,",
    "  id: string,",
    "  now: number,",
    "  policy: RetryPolicy,",
    "): JobQueue {",
    "  const failed = queue.find((job) => job.id === id);",
    "  if (failed === undefined) {",
    "    return queue;",
    "  }",
    "  const attempts = failed.attempts + 1;",
    "  const rest = remove(queue, id);",
    "  if (attempts >= policy.maxAttempts) {",
    "    return rest;",
    "  }",
    "  const dueAt = now + retryDelay(policy, attempts);",
    "  return enqueue(rest, { ...failed, attempts, dueAt });",
    "}",
    "",
]
_QUEUE_DESCRIBE = [
    "/** Log text for the queue, one line per job. */",
    "export function queueSummary(queue: JobQueue): string {",
    "  const lines: string[] = [];",
    "  for (const job of queue) {",
    "    lines.push(`${job.id} attempts=${job.attempts} due=${job.dueAt}`);",
    "  }",
    '  return lines.join("\\n");',
    "}",
    "",
]
_QUEUE_COUNTS = [
    "/** Number of jobs at each attempt count. */",
    "export function countByAttempts(queue: JobQueue): Map<number, number> {",
    "  const counts = new Map<number, number>();",
    "  for (const job of queue) {",
    "    counts.set(job.attempts, (counts.get(job.attempts) ?? 0) + 1);",
    "  }",
    "  return counts;",
    "}",
    "",
]

_RETRY_QUEUE = [
    _swap(
        REWORD_TITLE,
        "/** Create a queue holding the given jobs. */",
        "/** Create a queue from the given jobs. */",
    ),
    _swap(
        REWORD_LINE,
        "/** Remove a job by id. */",
        "/** Remove the job with this id. */",
    ),
    _after(
        "te-commented-code",
        "  const failed = queue.find((job) => job.id === id);",
        _commented_ts("  ", "failed"),
    ),
    _after(
        "te-commented-code",
        "  const counts = new Map<number, number>();",
        _commented_ts("  ", "count"),
    ),
    _after(
        "te-commented-code",
        "  const lines: string[] = [];",
        _commented_ts("  ", "line"),
    ),
    _before(
        "te-tutorial-comment",
        "  return policy.baseDelayMs * 2 ** attempts;",
        _tutorial_ts("  ", "backoff table"),
    ),
    _before(
        "te-tutorial-comment",
        "  const rest = remove(queue, id);",
        _tutorial_ts("  ", "queue"),
    ),
    _before(
        "te-tutorial-comment",
        "    counts.set(job.attempts, (counts.get(job.attempts) ?? 0) + 1);",
        _tutorial_ts("    ", "Map"),
    ),
    (
        "te-verbose-jsdoc",
        ["/** Delay before the next attempt: base delay doubled per attempt. */"],
        _jsdoc(
            "Delay before the next attempt: base delay doubled per attempt.", "delay"
        ),
    ),
    (
        "te-verbose-jsdoc",
        ["/** Reschedule a failed job, or drop it once attempts run out. */"],
        _jsdoc(
            "Reschedule a failed job, or drop it once attempts run out.", "retry step"
        ),
    ),
    (
        "te-verbose-jsdoc",
        ["/** One line per job for logs. */"],
        _jsdoc("One line per job for logs.", "log line"),
    ),
    _before(
        "te-duplicate-code",
        "/** All jobs due at the given time. */",
        _QUEUE_MARK,
    ),
    _before(
        "te-duplicate-code",
        "/** Jobs that have failed at least once. */",
        _QUEUE_DESCRIBE,
    ),
    _before(
        "te-duplicate-code",
        "/** One line per job for logs. */",
        _QUEUE_COUNTS,
    ),
]


def _commented_py(indent: str, subject: str) -> list[str]:
    return _comment(
        "#",
        indent,
        [
            f"legacy_{subject} = load_legacy_{subject}()",
            f"for old in legacy_{subject}:",
            "    if old.active:",
            "        print(old.id)",
            "    else:",
            "        continue",
        ],
    )


def _tutorial_py(indent: str, subject: str) -> list[str]:
    return _comment(
        "#",
        indent,
        [
            f"A {subject} is easiest to understand as a running tally: you start from",
            "nothing and add each value as you meet it. If you are new to the idea,",
            "picture a till at a shop. Every sale adds to the drawer, and the total",
            "at the end of the day is the sum of the sales. The same holds here,",
            "which is why this code can rely on it.",
        ],
    )


_LEDGER_BALANCE = [
    "def account_total(ledger: list[Entry], account: str) -> int:",
    "    total = 0",
    "    for entry in ledger:",
    "        if entry.account == account:",
    "            total += entry.amount_cents",
    "    return total",
    "",
    "",
]
_LEDGER_STATEMENT = [
    "def account_statement(ledger: list[Entry], account: str) -> list[str]:",
    "    lines: list[str] = []",
    "    running = 0",
    "    for entry in ledger:",
    "        if entry.account != account:",
    "            continue",
    "        running += entry.amount_cents",
    '        lines.append(f"{entry.memo}: {entry.amount_cents / 100:.2f} ({running / 100:.2f})")',
    "    return lines",
    "",
    "",
]
_LEDGER_TRANSFER = [
    "def move_funds(",
    "    ledger: list[Entry], source: str, target: str, amount_cents: int, memo: str",
    ") -> None:",
    "    if amount_cents <= 0:",
    '        raise LedgerError("transfer amount must be positive")',
    "    if balance(ledger, source) < amount_cents:",
    '        raise LedgerError(f"{source} has insufficient funds")',
    "    post(ledger, source, -amount_cents, memo)",
    "    post(ledger, target, amount_cents, memo)",
    "",
    "",
]
_LEDGER_POST = [
    "def add_entry(ledger: list[Entry], account: str, amount_cents: int, memo: str) -> None:",
    "    if not account:",
    '        raise LedgerError("account is required")',
    "    if amount_cents == 0:",
    '        raise LedgerError("amount must not be zero")',
    "    ledger.append(Entry(account, amount_cents, memo))",
    "",
    "",
]

_LEDGER = [
    _swap(
        REWORD_TITLE,
        '"""A small double-entry ledger kept in memory."""',
        '"""A double-entry ledger kept in memory."""',
    ),
    _swap(
        REWORD_LINE,
        '        raise LedgerError("transfer amount must be positive")',
        '        raise LedgerError("a transfer amount must be positive")',
    ),
    _after("te-commented-code", "    total = 0", _commented_py("    ", "total")),
    _after(
        "te-commented-code",
        "    lines: list[str] = []",
        _commented_py("    ", "lines"),
    ),
    _after(
        "te-commented-code",
        '    sign = "-" if amount_cents < 0 else ""',
        _commented_py("    ", "sign"),
    ),
    _after(
        "te-commented-code",
        "    post(ledger, source, -amount_cents, memo)",
        _commented_py("    ", "source"),
    ),
    _before(
        "te-tutorial-comment",
        "        running += entry.amount_cents",
        _tutorial_py("        ", "running balance"),
    ),
    _before(
        "te-tutorial-comment",
        "    return sorted({entry.account for entry in ledger})",
        _tutorial_py("    ", "set"),
    ),
    _before(
        "te-tutorial-comment",
        "    return sum(entry.amount_cents for entry in ledger) == 0",
        _tutorial_py("    ", "zero-sum check"),
    ),
    _before(
        "te-tutorial-comment",
        "    post(ledger, target, amount_cents, memo)",
        _tutorial_py("    ", "transfer"),
    ),
    _before(
        "te-duplicate-code",
        "def accounts(ledger: list[Entry]) -> list[str]:",
        _LEDGER_BALANCE,
    ),
    _before(
        "te-duplicate-code",
        "def post(ledger: list[Entry], account: str, amount_cents: int, memo: str) -> None:",
        _LEDGER_STATEMENT,
        "a report about the neighbouring open_ledger or format_cents matches the label",
    ),
    _before(
        "te-duplicate-code",
        "def is_balanced(ledger: list[Entry]) -> bool:",
        _LEDGER_TRANSFER,
        "a report about the neighbouring is_balanced or transfer matches the label",
    ),
    _before(
        "te-duplicate-code",
        "def balance(ledger: list[Entry], account: str) -> int:",
        _LEDGER_POST,
    ),
]

TABLE_SOURCES = (
    ("lv-te-claude-orders-api", "CLAUDE.md", _ORDERS),
    ("lv-te-claude-monorepo", "CLAUDE.md", _MONOREPO),
    ("lv-te-claude-churn-pipeline", "CLAUDE.md", _CHURN),
    ("lv-te-skill-changelog", "SKILL.md", _CHANGELOG),
    ("lv-te-ts-inventory", "inventory.ts", _INVENTORY),
    ("lv-te-ts-retry-queue", "queue.ts", _RETRY_QUEUE),
    ("lv-te-py-ledger", "ledger.py", _LEDGER),
)
_TOKEN_SITES = "\n\n".join(_table(*source) for source in TABLE_SOURCES)


def _first_changed_line(text: str, site: TableSite) -> int:
    """The first line of the seed the site's one hunk touches or pushes down."""
    matcher = difflib.SequenceMatcher(
        None,
        text.splitlines(keepends=True),
        text.replace(site.old, site.new, 1).splitlines(keepends=True),
        autojunk=False,
    )
    hunks = [op for op in matcher.get_opcodes() if op[0] != "equal"]
    return hunks[0][1] + 1 if hunks else line_of(text, site.old)


def defect_targets(
    defect: Defect, path: str, text: str, sites: list[TableSite]
) -> tuple[Target, ...]:
    """One target per site: the finding id names the file and the line of the site."""
    lines = [_first_changed_line(text, site) for site in sites]
    ids = finding_ids(defect.name, path, lines)
    targets = []
    for site, line, finding_id in zip(sites, lines, ids, strict=True):
        found = text.count(site.old)
        reason = site.blocked or (
            None
            if found == 1
            else f"{path} has {found} occurrences of the site text, not one"
        )
        targets.append(
            make_target(
                f"{defect.summary} at {path} line {line}",
                (ExactReplace(path, site.old, site.new),),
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
    spec: SeedSpec, fixtures_dir: Path | None = None
) -> SeedProfile | None:
    """The profile for a seed, or None when its fixture is not on disk."""
    fixtures_dir = fixtures_dir or require_fixtures_dir()
    path = fixtures_dir / spec.stem / spec.code
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8")
    targets = {}
    for kind, sites in spec.sites.items():
        if kind in CLEAN_KINDS:
            (site,) = sites
            targets[kind] = (
                Target(
                    f"wording of {spec.code} line {line_of(text, site.old)} changed, meaning kept",
                    edits=(ExactReplace(spec.code, site.old, site.new),),
                ),
            )
        else:
            targets[kind] = defect_targets(DEFECT_BY_NAME[kind], spec.code, text, sites)
    return SeedProfile(
        stem=spec.stem, agent=TOKEN, targets=targets, verdicts=(None, None)
    )


def register_token(table: str) -> None:
    for defect in DEFECTS:
        register_mutation(MutationKind(defect.name, "site"))
    for kind in CLEAN_KINDS:
        register_mutation(MutationKind(kind, "derivative", indexed=False))
    for spec in parse_sites(table):
        if (profile := seed_profile(spec)) is not None:
            register_seed(profile)


register_token(_TOKEN_SITES)
