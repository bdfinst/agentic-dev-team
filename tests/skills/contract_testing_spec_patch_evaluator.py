"""A reference evaluator for the spec-patch flow in `references/spec-patch.md`.

It builds the patch from the findings of the reference lint evaluator and runs
the flow over a real git repo: record the tree, write the patch, ask, apply on
`apply` only, then verify the tree with the allow list the flow defines. The
tests use it to show each path of the flow, and to show that a seeded-bad flow
(one that applies without approval, applies on an unrecognized answer, or
patches unrelated lines) fails the checks.

The spec is canonical JSON: `json.dumps(doc, indent=2)` and a final newline.
The patch applies and reverts with the real `git apply`. Every fix inserts a new
key as the first key of its object, so a patch only adds lines.
"""

from __future__ import annotations

import contextlib
import copy
import difflib
import io
import json
import os
import subprocess
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from contract_testing_lint_evaluator import RULES, Finding, evaluate
from skill_doc_helpers import CONTRACT_TESTING_SCRIPTS_DIR

sys.path.insert(0, str(CONTRACT_TESTING_SCRIPTS_DIR))

import contract_report

#: The rules the patch fixes: every lint rule except the one that needs a
#: decision from the author (remove the closed request schema, or record why).
UNPATCHED_RULES = frozenset({"request-schemas-stay-open"})
PATCHED_RULES = tuple(rule for rule in RULES if rule not in UNPATCHED_RULES)
PATCH_SUFFIX = ".contract-patch.diff"
APPLY, DECLINE, SHOW = "apply", "decline", "show"
PROMPT = (
    "Apply the patch? Answer apply, decline, or show for the full diff. "
    "Any other answer declines."
)
ERROR_RESPONSE = {
    "description": "Error",
    "content": {
        "application/json": {
            "schema": {
                "additionalProperties": False,
                "required": ["message"],
                "type": "object",
                "properties": {"message": {"type": "string"}},
            },
            "example": {"message": "example"},
        }
    },
}
PLACEHOLDERS = {"string": "example", "integer": 1, "number": 1, "boolean": True}

Ask = Callable[[str], "str | None"]


def canonical(doc: dict) -> str:
    return json.dumps(doc, indent=2) + "\n"


def patch_name(spec_rel: str) -> str:
    """The patch file sits next to the spec and is named for the spec stem."""
    spec = Path(spec_rel)
    return str(spec.with_name(spec.stem + PATCH_SUFFIX))


def node_at(doc: dict, location: str) -> Any:
    node: Any = doc
    for segment in location.removeprefix("#/").split("/"):
        node = node[segment.replace("~1", "/").replace("~0", "~")]
    return node


def _deref(doc: dict, node: dict) -> dict:
    return node_at(doc, node["$ref"]) if "$ref" in node else node


def _example(doc: dict, schema: dict) -> Any:
    schema = _deref(doc, schema)
    if "example" in schema:
        return schema["example"]
    if "enum" in schema:
        return schema["enum"][0]
    if schema.get("type") == "object":
        return {
            name: _example(doc, field)
            for name, field in schema.get("properties", {}).items()
        }
    if schema.get("type") == "array":
        return [_example(doc, schema.get("items", {}))]
    return PLACEHOLDERS.get(schema.get("type"))


def _front(node: dict, key: str, value: Any) -> None:
    """Set `key` as the first key of `node`. A key that the node does not hold
    yet changes no existing line; a key that it holds is replaced."""
    rest = [(name, held) for name, held in node.items() if name != key]
    node.clear()
    node[key] = value
    node.update(rest)


def _list_required(doc: dict, node: dict) -> None:
    names = [
        name
        for name, field in node["properties"].items()
        if _deref(doc, field).get("nullable") is not True
    ]
    _front(node, "required", names)


FIXES: dict[str, Callable[[dict, dict], None]] = {
    "response-schemas-closed": lambda doc, node: _front(
        node, "additionalProperties", False
    ),
    "required-fields-listed": _list_required,
    "optional-fields-state-nullable": lambda doc, node: _front(node, "nullable", False),
    "operations-list-error-responses": lambda doc, node: _front(
        node, "default", copy.deepcopy(ERROR_RESPONSE)
    ),
    "operation-bodies-have-examples": lambda doc, node: _front(
        node, "example", _example(doc, node.get("schema", {}))
    ),
}


def patchable_findings(doc: dict) -> list[Finding]:
    found = evaluate(doc)
    return [finding for rule in PATCHED_RULES for finding in found[rule]]


def fixed_spec(doc: dict) -> dict:
    fixed = copy.deepcopy(doc)
    for finding in patchable_findings(doc):
        FIXES[finding.rule](fixed, node_at(fixed, finding.location))
    return fixed


def build_patch(spec_rel: str, text: str) -> str:
    """The unified diff that fixes every patchable finding; empty when none."""
    doc = json.loads(text)
    assert text == canonical(doc), "the spec fixture must be canonical JSON"
    diff = difflib.unified_diff(
        text.splitlines(keepends=True),
        canonical(fixed_spec(doc)).splitlines(keepends=True),
        fromfile=f"a/{spec_rel}",
        tofile=f"b/{spec_rel}",
    )
    return "".join(diff)


def decide(answer: str | None) -> str:
    """Only the exact answers `apply` and `show` count; everything else declines."""
    return {APPLY: APPLY, SHOW: SHOW}.get(answer or "", DECLINE)


def allowed_paths(patch_rel: str, spec_rel: str, applied: bool) -> list[str]:
    """The paths the flow passes to `tree verify --allow`: the patch always, the
    spec only after an approved apply."""
    return [patch_rel, spec_rel] if applied else [patch_rel]


@dataclass
class Flow:
    output: list[str] = field(default_factory=list)
    patch: str | None = None
    applied: bool = False
    allowed: list[str] = field(default_factory=list)
    tree_code: int = 0
    tree_output: str = ""


def _git(root: Path, *args: str) -> bool:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    done = subprocess.run(
        ["git", "-C", str(root), *args], env=env, capture_output=True, check=False
    )
    return done.returncode == 0


def _tree(*args: str) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = contract_report.main(["tree", *args])
    return code, out.getvalue()


def _summary(patch: str, findings: Iterable[Finding]) -> list[str]:
    counts: dict[str, int] = {}
    for finding in findings:
        counts[finding.rule] = counts.get(finding.rule, 0) + 1
    hunks = sum(line.startswith("@@ ") for line in patch.splitlines())
    return [
        f"[spec patch] {hunks} hunks in {len(counts)} rules",
        *(f"{rule} ({counts[rule]})" for rule in PATCHED_RULES if rule in counts),
    ]


def _ask_until_decided(
    ask: Ask, policy: Callable[[str | None], str], patch: str, out: list[str]
) -> str:
    """Ask until the answer is not `show`; `show` prints the full diff first."""
    while True:
        out.append(PROMPT)
        choice = policy(ask(PROMPT))
        if choice != SHOW:
            return choice
        out += patch.splitlines()


def _decide_and_apply(
    root: Path,
    spec_rel: str,
    patch: str,
    out: list[str],
    *,
    target: str,
    ask: Ask,
    policy: Callable[[str | None], str],
    unattended: bool,
) -> bool:
    """Decide on the patch and apply it on `apply` only; add what the flow tells
    the author to `out`. Returns whether the patch was applied."""
    patch_rel = patch_name(spec_rel)
    choice = policy(None) if unattended else _ask_until_decided(ask, policy, patch, out)
    if choice != APPLY:
        out += [
            "The skill applied nothing. Generation was blocked by lint."
            if unattended
            else "Declined. The spec is unchanged and the skill wrote no test.",
            f"Patch kept: {patch_rel}",
            f'Apply: git -C "{target}" apply "{patch_rel}"',
        ]
        return False
    if not _git(root, "apply", "--check", patch_rel):
        out += [
            (
                f"The patch does not apply to {spec_rel}: "
                "the file changed after the patch was written. Nothing changed."
            ),
            f"Patch kept: {patch_rel}",
        ]
        return False
    applied = _git(root, "apply", patch_rel)
    out += [
        f"Applied to {spec_rel}.",
        f'Revert: git -C "{target}" apply -R "{patch_rel}"',
    ]
    return applied


def run_flow(
    root: Path,
    spec_rel: str,
    ask: Ask,
    *,
    scratch: Path,
    target: str = "<target>",
    component: str = "<component>",
    unattended: bool = False,
    policy: Callable[[str | None], str] = decide,
    build: Callable[[str, str], str] = build_patch,
    always_allowed: Iterable[str] = (),
) -> Flow:
    """Run the flow after a lint stop. `ask` gets the prompt and returns the
    answer, or `None` when no answer comes. An unattended run never asks."""
    text = (root / spec_rel).read_text(encoding="utf-8")
    patch = build(spec_rel, text)
    if not patch:
        return Flow()
    patch_rel = patch_name(spec_rel)
    record = scratch / "tree-hashes.json"
    _tree("record", str(root), str(record))
    (root / patch_rel).write_text(patch, encoding="utf-8")
    out = [
        *_summary(patch, patchable_findings(json.loads(text))),
        f"Patch: {patch_rel}",
    ]
    applied = _decide_and_apply(
        root,
        spec_rel,
        patch,
        out,
        target=target,
        ask=ask,
        policy=policy,
        unattended=unattended,
    )
    allowed = allowed_paths(patch_rel, spec_rel, applied)
    flags = [part for path in (*allowed, *always_allowed) for part in ("--allow", path)]
    code, tree_out = _tree("verify", str(root), str(record), *flags)
    contract_report.main(["scratch", "remove", str(root), str(scratch)])
    result = (
        contract_report.rollup([contract_report.TREE_CHANGED]) if code else "blocked"
    )
    rerun = f'Next: /contract-testing "{target}" --component "{component}"'
    out += [*tree_out.splitlines(), rerun, f"{contract_report.RESULT_PREFIX}{result}"]
    return Flow(out, patch, applied, allowed, code, tree_out)
