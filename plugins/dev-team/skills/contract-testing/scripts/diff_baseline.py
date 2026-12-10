#!/usr/bin/env python3
"""Pick the baseline spec of the provider diff from the release tags.

    diff_baseline.py --spec <path> --diff-command '<template>'
                     [--repo <dir>] [--baseline <tag>] [--baseline-out <path>]

`--spec` is the path of the spec file, relative to the repository root.
`--diff-command` is the diff command of the stack, with the `<baseline-spec>`
and `<spec>` placeholders of references/rest/diff-tests.md. The command never
runs: the script prints it. It reads git and writes no file.

The baseline is the tag with the highest version among the tags whose commit
holds the spec. A version is a dotted number with at least two parts and an
optional `v`, such as `v1.10` or `2.0.1`. A tag with any other name, such as
`latest` or `v1.2.0-rc1`, is never chosen. `--baseline` names one tag instead,
with any name. The script never falls back to the latest commit.

The script prints one JSON object. These keys are always present:

    status         one of the statuses below
    tag            the baseline tag, else null
    message        what happened, in one sentence
    baselineSpec   the path of the baseline copy, or `<baseline-spec>` when
                   there is no baseline
    extractCommand the command that writes the baseline copy, else null
    diffCommand    the `--diff-command` with both placeholders filled in, or
                   with `<baseline-spec>` left as it is when there is no
                   baseline; null when the run stops
    fetchCommand   the command that fetches the tags, else null
    cause          why the baseline spec cannot be parsed, else null
    nextCommand    the command to run after a parse failure, else null

    selected             the highest-version tag that holds the spec
    override             the tag of `--baseline`
    none-contain-spec    tags exist and none holds the spec
    tags-unavailable     the repository has no tag; `fetchCommand` fetches them
    override-not-found   `--baseline` names no tag
    override-lacks-spec  the tag of `--baseline` does not hold the spec
    baseline-unparsable  the baseline spec cannot be parsed

Exit 0 when the status is `selected`, `override`, `none-contain-spec`, or
`tags-unavailable`. Exit 1 for the other statuses: the run stops and prints no
diff command. Exit 2 means a usage fault, with nothing on stdout: a value that
holds a control character or text that a pipeline expands (the rules of
pipeline_commands.py), a spec path outside the repository, or a directory that
is not a git repository. The parse check reads JSON text. For a YAML spec it
checks only that the text is not empty, because a YAML parser is not part of the
standard library.
"""

from __future__ import annotations

import argparse
import json
import os
import posixpath
import re
import shlex
import subprocess
import sys
from dataclasses import dataclass
from enum import Enum

from pipeline_commands import check_value

EXIT_STOP = 1
EXIT_FAULT = 2
BASELINE_PLACEHOLDER = "<baseline-spec>"
SPEC_PLACEHOLDER = "<spec>"
#: Two or more dotted numbers with an optional `v`. ASCII digits only.
VERSION = re.compile(r"v?([0-9]+(?:\.[0-9]+)+)")


class Status(str, Enum):
    SELECTED = "selected"
    OVERRIDE = "override"
    NONE_CONTAIN = "none-contain-spec"
    NO_TAGS = "tags-unavailable"
    OVERRIDE_NOT_FOUND = "override-not-found"
    OVERRIDE_LACKS_SPEC = "override-lacks-spec"
    UNPARSABLE = "baseline-unparsable"


STOPPED = (
    Status.OVERRIDE_NOT_FOUND,
    Status.OVERRIDE_LACKS_SPEC,
    Status.UNPARSABLE,
)


@dataclass(frozen=True)
class Selection:
    status: Status
    tag: str | None


def _version_key(tag: str) -> tuple[int, ...] | None:
    """The version of `tag` as numbers, or `None` when the name is not a version.
    Trailing zeros are dropped, so `v1.0` and `v1.0.0` rank the same."""
    found = VERSION.fullmatch(tag)
    if found is None:
        return None
    parts = [int(part) for part in found.group(1).split(".")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def select_baseline(
    tags_with_contains: list[tuple[str, bool]], override: str | None = None
) -> Selection:
    """The baseline among `(tag, holds_spec)` pairs.

    With `override`, only that tag counts, and the highest version never takes
    its place. Otherwise the tag with the highest version among the tags that
    hold the spec wins, and a tag whose name is not a version is ignored."""
    holds = dict(tags_with_contains)
    if override is not None:
        if override not in holds:
            return Selection(Status.OVERRIDE_NOT_FOUND, None)
        status = Status.OVERRIDE if holds[override] else Status.OVERRIDE_LACKS_SPEC
        return Selection(status, override)
    if not holds:
        return Selection(Status.NO_TAGS, None)
    candidates = [
        tag for tag, has_spec in holds.items() if has_spec and _version_key(tag)
    ]
    if not candidates:
        return Selection(Status.NONE_CONTAIN, None)
    return Selection(
        Status.SELECTED, max(candidates, key=lambda t: (_version_key(t), t))
    )


def _git_env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


def _git(repo: str, *args: str, stdin: str | None = None) -> str:
    """The stdout of `git -C <repo> <args>`. Raises `ValueError` when git fails."""
    try:
        done = subprocess.run(
            ["git", "-C", repo, *args],
            input=stdin,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=_git_env(),
            check=False,
        )
    except OSError as fault:
        raise ValueError(f"cannot run git: {fault}") from fault
    if done.returncode:
        raise ValueError(f"git {args[0]} failed: {done.stderr.strip()}")
    return done.stdout


def _holds_spec(repo: str, tags: list[str], spec: str) -> list[tuple[str, bool]]:
    """Each tag with whether its commit holds a file at `spec`. One git process
    answers for every tag."""
    if not tags:
        return []
    names = [f"{tag}:{spec}" for tag in tags]
    lines = _git(repo, "cat-file", "--batch-check", stdin="\n".join(names) + "\n")
    answers = lines.splitlines()
    return [
        (tag, answer.split(" ")[1:2] == ["blob"])
        for tag, answer in zip(tags, answers, strict=True)
    ]


def _parse_cause(spec: str, text: str) -> str | None:
    """Why `text` cannot be the baseline spec, else `None`."""
    if not text.strip():
        return "the baseline spec is empty"
    if spec.lower().endswith(".json"):
        try:
            document = json.loads(text)
        except ValueError as fault:
            return f"the baseline spec is not valid JSON: {fault}"
        if not isinstance(document, dict):
            return "the baseline spec is not a JSON object"
    return None


def _check_spec_path(spec: str) -> None:
    parts = posixpath.normpath(spec).split("/")
    if posixpath.isabs(spec) or ".." in parts or spec.endswith("/"):
        raise ValueError(
            f"{spec!a}: the spec path must be a file inside the repository"
        )


def _quote(*values: str) -> list[str]:
    """Each value as one shell word. Raises `ValueError` for an unsafe value."""
    for value in values:
        check_value(value)
    return [shlex.quote(value) for value in values]


def _report(status: Status, tag: str | None, message: str, **extra: str | None) -> dict:
    keys = (
        "baselineSpec",
        "extractCommand",
        "diffCommand",
        "fetchCommand",
        "cause",
        "nextCommand",
    )
    base = {key: None for key in keys} | {"baselineSpec": BASELINE_PLACEHOLDER}
    return {"status": status.value, "tag": tag, "message": message} | base | extra


def _fetch_command(repo: str, shallow: bool) -> str:
    (where,) = _quote(repo)
    flags = "--tags --unshallow" if shallow else "--tags"
    return f"git -C {where} fetch {flags}"


def resolve(
    repo: str, spec: str, override: str | None, diff_command: str, baseline_out: str
) -> dict:
    """The report of one run. Raises `ValueError` for a usage fault."""
    values = [repo, spec, baseline_out] + ([override] if override is not None else [])
    _check_spec_path(spec)
    _quote(*values)
    tags = _git(repo, "tag", "--list").split()
    shallow = _git(repo, "rev-parse", "--is-shallow-repository").strip() == "true"
    chosen = select_baseline(_holds_spec(repo, tags, spec), override)
    working_spec = posixpath.normpath(posixpath.join(repo, spec))
    (spec_word,) = _quote(working_spec)
    placeholder_command = diff_command.replace(SPEC_PLACEHOLDER, spec_word)
    fetch = None if tags else _fetch_command(repo, shallow)
    match chosen.status:
        case Status.OVERRIDE_NOT_FOUND:
            return _report(
                chosen.status,
                None,
                f"the baseline tag {override!a} was not found; no diff command is printed",
                fetchCommand=fetch,
            )
        case Status.NO_TAGS:
            return _report(
                chosen.status,
                None,
                "tags are unavailable: the repository has no tag. Fetch the tags, "
                "then run this again. The diff command has no baseline",
                diffCommand=placeholder_command,
                fetchCommand=fetch,
            )
        case Status.NONE_CONTAIN:
            return _report(
                chosen.status,
                None,
                f"no tag contains {spec!a}. The diff command has no baseline",
                diffCommand=placeholder_command,
            )
    tag = chosen.tag or ""
    if chosen.status is Status.OVERRIDE_LACKS_SPEC:
        return _report(
            chosen.status,
            tag,
            f"the baseline tag {tag!a} does not contain {spec!a}; no diff command is printed",
        )
    tag_word, spec_in_tag, repo_word, out_word = _quote(
        tag, f"{tag}:{spec}", repo, baseline_out
    )
    extract = f"git -C {repo_word} cat-file blob {spec_in_tag} > {out_word}"
    cause = _parse_cause(spec, _git(repo, "cat-file", "blob", f"{tag}:{spec}"))
    if cause:
        return _report(
            Status.UNPARSABLE,
            tag,
            f"stopped: {cause}. Inspect the file with the next command, "
            "then name another tag with --baseline",
            cause=cause,
            nextCommand=f"git -C {repo_word} cat-file blob {spec_in_tag}",
        )
    return _report(
        chosen.status,
        tag,
        f"the baseline is tag {tag_word}",
        baselineSpec=baseline_out,
        extractCommand=extract,
        diffCommand=placeholder_command.replace(BASELINE_PLACEHOLDER, out_word),
    )


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(__doc__ or "").split("\n\n", maxsplit=1)[0]
    )
    parser.add_argument("--spec", required=True, help="spec path, relative to the repo")
    parser.add_argument(
        "--diff-command", required=True, help="diff command with its placeholders"
    )
    parser.add_argument("--repo", default=".", help="repository directory")
    parser.add_argument("--baseline", help="use this tag as the baseline")
    parser.add_argument(
        "--baseline-out", help="path of the baseline copy (default: baseline-<name>)"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    out = args.baseline_out or f"baseline-{posixpath.basename(args.spec)}"
    try:
        report = resolve(args.repo, args.spec, args.baseline, args.diff_command, out)
    except ValueError as fault:
        print(f"diff_baseline.py: {fault}", file=sys.stderr)
        return EXIT_FAULT
    print(json.dumps(report))
    return EXIT_STOP if Status(report["status"]) in STOPPED else 0


if __name__ == "__main__":
    sys.exit(main())
