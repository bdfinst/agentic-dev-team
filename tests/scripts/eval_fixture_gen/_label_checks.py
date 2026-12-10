"""What a generated code-defect case claims, and the checks that hold it to the claim.

A planted case names the line it changed in its finding id and cites the contract
heading of its lens that states the defect. A clean derivative claims to keep
the seed's behavior. Each check returns the problems it found, so a test can
report every case that fails at once.
"""

from __future__ import annotations

import ast
import difflib
import re

from _repo_root import REPO_ROOT

AGENTS = REPO_ROOT / "plugins" / "dev-team" / "agents"
CONTRACT = re.compile(
    r"Contract: plugins/dev-team/agents/(?P<lens>[\w-]+)\.md § (?P<cited>.+)"
)
SECOND_HEADING = re.compile(r"\band ([A-Z][\w -]*?) \(")


def labelled_line(finding_id: str) -> int:
    """The line a finding id names: `<kind>-<file stem>-line-<line>[-<n>]`."""
    return int(re.search(r"-line-(\d+)(?:-\d+)?$", finding_id).group(1))


def changed_files(seed: dict[str, str], mutant: dict[str, str]) -> list[str]:
    return [path for path in mutant if mutant[path] != seed.get(path)]


def label_problems(
    seed: dict[str, str], mutant: dict[str, str], finding_id: str
) -> list[str]:
    """Why the id's line is not the line the one changed file differs on, if it is not.

    The line is a line of the seed. A change that replaces or deletes lines
    covers those lines; one that inserts lines is on the line they push down.
    """
    paths = changed_files(seed, mutant)
    if len(paths) != 1:
        return [f"{finding_id}: {len(paths)} files changed, not one"]
    (path,) = paths
    matcher = difflib.SequenceMatcher(
        None,
        seed[path].splitlines(keepends=True),
        mutant[path].splitlines(keepends=True),
        autojunk=False,
    )
    hunks = [op for op in matcher.get_opcodes() if op[0] != "equal"]
    if len(hunks) != 1:
        return [f"{finding_id}: {path} changed in {len(hunks)} hunks, not one"]
    _, first, last, _, _ = hunks[0]
    line = labelled_line(finding_id)
    if not first < line <= max(last, first + 1):
        span = f"{first + 1}-{max(last, first + 1)}"
        return [f"{finding_id}: {path} changes lines {span}, not line {line}"]
    return []


def agent_headings(lens: str) -> set[str]:
    lines = (AGENTS / f"{lens}.md").read_text(encoding="utf-8").splitlines()
    return {line.lstrip("#").strip() for line in lines if line.startswith("#")}


def contract_problems(note: str, lens: str) -> list[str]:
    """Why a calibration note does not cite a heading that its lens's agent file has.

    A note cites `<heading> (<topic>)`, or `<heading> <topic>`, and may cite a
    second heading after ` and `.
    """
    found = CONTRACT.search(note)
    if found is None:
        return [f"{lens}: the note cites no contract"]
    if found["lens"] != lens:
        return [f"{lens}: the note cites the file of {found['lens']}"]
    headings = agent_headings(lens)
    cited = [found["cited"], *SECOND_HEADING.findall(found["cited"])]
    return [
        f"{lens}: `{text}` starts with no heading of {lens}.md"
        for text in cited
        if not any(re.match(rf"{re.escape(h)}\b", text) for h in headings)
    ]


def without_docstrings(tree: ast.AST) -> str:
    """The dump of `tree` with every docstring removed."""
    scopes = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        is_doc = (
            isinstance(node, scopes)
            and body
            and isinstance(body[0], ast.Expr)
            and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)
        )
        if is_doc:
            del body[0]
    return ast.dump(tree)


def renamed_back(text: str, new: str, old: str) -> str:
    """`text` with every whole-word `new` spelled `old`: the inverse of a rename."""
    return re.sub(rf"\b{re.escape(new)}\b", old, text)
