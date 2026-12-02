"""Validate a request to add a hook to the `dev-team` plugin.

`check` reads the request and refuses it, before anything is written, when it
cannot be scaffolded. A refusal prints `REFUSED <cause code>: <detail>` on
stderr and exits 1. Every cause code is a key of `CAUSES`.

Stdlib only. The contract a hook honors is `docs/python-hook-contract.md`.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

PLUGIN = "dev-team"
EVENTS = ("PreToolUse", "PostToolUse")
_NAME = re.compile(r"[a-z][a-z0-9_]*")

CAUSES = {
    "invalid-name": "the hook name must be a snake_case identifier",
    "unknown-plugin": "no such plugin under plugins/",
    "no-shared-hook-library": (
        f"only {PLUGIN} has the shared hook library; other plugins cannot be scaffolded"
    ),
    "unsupported-event": f"the event must be one of {', '.join(EVENTS)}",
    "unsupported-filter": "an `if` filter needs probe evidence and is not supported",
    "duplicate-hook": "the hook already exists",
    "registry-unparseable": "a case registry or registration file cannot be edited safely",
}

# Each registry table: the test file that holds it, and how its keys spell a
# hook (`name.py` or the bare `name`).
TABLES = {
    "REGISTRY": ("hook_cases.py", ".py"),
    "ALLOW_STATES": ("hook_cases.py", ".py"),
    "_WARNING_CASES": ("hook_cases.py", ".py"),
    "_POST_TOOL_USE_WARNING_CASES": ("hook_cases.py", ".py"),
    "_SILENT_HOOKS": ("hook_cases.py", ".py"),
    "_DISPOSITION_ROWS": ("test_hook_warning_channels.py", ".py"),
    "_CRASH_ROWS": ("test_hook_fail_open_wiring.py", ""),
}


class Refusal(Exception):
    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code
        self.message = f"{CAUSES[code]}: {detail}" if detail else CAUSES[code]
        super().__init__(f"{code}: {self.message}")


@dataclass(frozen=True)
class Request:
    plugin: str
    name: str
    event: str
    matcher: str
    disposition: str
    filter: str | None = None


def plugin_dir(root: Path) -> Path:
    return root / "plugins" / PLUGIN


def registration_files(root: Path) -> tuple[Path, Path]:
    return plugin_dir(root) / "hooks" / "hooks.json", plugin_dir(root) / "settings.json"


def table_file(root: Path, target: str) -> Path:
    return plugin_dir(root) / "tests" / "hooks" / TABLES[target][0]


def table_key(target: str, name: str) -> str:
    return f"{name}{TABLES[target][1]}"


def find_table(tree: ast.Module, target: str) -> ast.Dict:
    """The dict literal assigned to module-level `target`, whose keys are all
    string constants. Refuses when it is missing or computed."""
    for node in tree.body:
        if isinstance(node, ast.Assign):
            names = [t.id for t in node.targets if isinstance(t, ast.Name)]
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names = [node.target.id]
        else:
            continue
        if target not in names:
            continue
        value = node.value
        if not isinstance(value, ast.Dict):
            raise Refusal("registry-unparseable", f"{target} is not a dict literal")
        for key in value.keys:
            if not (isinstance(key, ast.Constant) and isinstance(key.value, str)):
                raise Refusal(
                    "registry-unparseable", f"{target} has a key that is not a string"
                )
        return value
    raise Refusal("registry-unparseable", f"{target} is not assigned at module level")


def parse_source(path: Path) -> tuple[str, ast.Module]:
    try:
        source = path.read_text(encoding="utf-8")
        return source, ast.parse(source)
    except (OSError, SyntaxError, ValueError) as exc:
        raise Refusal("registry-unparseable", f"{path.name}: {exc}") from exc


def table_keys(root: Path) -> dict[str, set[str]]:
    trees: dict[Path, ast.Module] = {}
    keys: dict[str, set[str]] = {}
    for target in TABLES:
        path = table_file(root, target)
        if path not in trees:
            trees[path] = parse_source(path)[1]
        keys[target] = {k.value for k in find_table(trees[path], target).keys}
    return keys


def _commands(node: object) -> Iterator[str]:
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "command" and isinstance(value, str):
                yield value
            else:
                yield from _commands(value)
    elif isinstance(node, list):
        for item in node:
            yield from _commands(item)


def registers(path: Path, name: str) -> bool:
    try:
        commands = list(_commands(json.loads(path.read_text(encoding="utf-8"))))
    except (OSError, ValueError) as exc:
        raise Refusal("registry-unparseable", f"{path.name}: {exc}") from exc
    suffix = f"hooks/{name}.py"
    return any(
        token.strip('"').endswith(suffix)
        for command in commands
        for token in command.split()
    )


def validate(request: Request, root: Path) -> None:
    """Raise `Refusal` for the first condition that stops a scaffold. Reads
    only; writes nothing."""
    if not _NAME.fullmatch(request.name):
        raise Refusal("invalid-name", repr(request.name))
    plugins = root / "plugins"
    known = (
        {p.name for p in plugins.iterdir() if p.is_dir()} if plugins.is_dir() else set()
    )
    if request.plugin not in known:
        raise Refusal("unknown-plugin", repr(request.plugin))
    if request.plugin != PLUGIN:
        raise Refusal("no-shared-hook-library", repr(request.plugin))
    if request.event not in EVENTS:
        raise Refusal("unsupported-event", repr(request.event))
    if request.filter is not None:
        raise Refusal("unsupported-filter", repr(request.filter))
    hook = plugin_dir(root) / "hooks" / f"{request.name}.py"
    if hook.exists():
        raise Refusal("duplicate-hook", f"{hook.name} exists")
    for registration in registration_files(root):
        if registers(registration, request.name):
            raise Refusal("duplicate-hook", f"registered in {registration.name}")
    for target, keys in table_keys(root).items():
        if table_key(target, request.name) in keys:
            raise Refusal("duplicate-hook", f"{target} has a row for it")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser(
        "check", help="refuse a request that cannot be scaffolded"
    )
    check.add_argument("--plugin", default=PLUGIN)
    check.add_argument("--name", required=True)
    check.add_argument("--event", required=True)
    check.add_argument("--matcher", required=True)
    check.add_argument("--disposition", choices=("advisory", "blocking"), required=True)
    check.add_argument("--if", dest="filter", default=None)
    check.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[4])
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    request = Request(
        args.plugin, args.name, args.event, args.matcher, args.disposition, args.filter
    )
    try:
        validate(request, args.root)
    except Refusal as refusal:
        print(f"REFUSED {refusal.code}: {refusal.message}", file=sys.stderr)
        return 1
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
