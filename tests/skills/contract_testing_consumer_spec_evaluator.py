"""A reference evaluator for the check in `references/rest/consumer-spec.md`.

It reads the two inputs of a consumer run, the provider spec and its version, and
returns the stop text when one is missing or not pinned, or `None` when the run
goes on. It reads no file and fetches no URL, as the reference says. It writes
nothing: a test records the tree before the call and verifies it after.
"""

from __future__ import annotations

FLOATING_NAMES = frozenset({"latest", "main", "master", "head"})

SPEC_MISSING = "provider spec: missing"
VERSION_MISSING = "spec version: missing"
VERSION_FLOATING = "spec version: not pinned ({value})"

SPEC_HINT = "give the path or URL of the provider's published OpenAPI file with --provider-spec."
VERSION_HINT = (
    "give a pinned version of that spec, as a tag, a commit id, or a semantic "
    "version, with --spec-version."
)
FLOATING_HINT = f"{VERSION_HINT} latest, main, master, and head are not pinned."

SPEC_PLACEHOLDER = "<path or URL>"
VERSION_PLACEHOLDER = "<version>"
RESULT_LINE = "contract-testing-result: blocked"


def spec_given(spec: str | None) -> bool:
    return bool(spec and spec.strip())


def version_state(version: str | None) -> str:
    """`pinned`, `missing`, or `floating`."""
    if not version or not version.strip():
        return "missing"
    if version.strip().lower() in FLOATING_NAMES:
        return "floating"
    return "pinned"


def consumer_spec_stop(spec: str | None, version: str | None) -> str | None:
    groups: list[tuple[str, str]] = []
    if not spec_given(spec):
        groups.append((SPEC_MISSING, SPEC_HINT))
    state = version_state(version)
    if state == "missing":
        groups.append((VERSION_MISSING, VERSION_HINT))
    elif state == "floating":
        groups.append(
            (VERSION_FLOATING.format(value=(version or "").strip()), FLOATING_HINT)
        )
    if not groups:
        return None
    given_spec = spec.strip() if spec_given(spec) and spec else SPEC_PLACEHOLDER
    given_version = (
        version.strip() if state == "pinned" and version else VERSION_PLACEHOLDER
    )
    lines = [f"[consumer spec] {len(groups)} of 2 inputs missing"]
    for state_line, hint in groups:
        lines += [state_line, f"  Fix: {hint}"]
    lines += [
        f"The skill wrote no test. Inputs missing: {len(groups)}.",
        (
            'Next: /contract-testing "<target>" --component "<component>" '
            f'--provider-spec "{given_spec}" --spec-version "{given_version}"'
        ),
        RESULT_LINE,
    ]
    return "\n".join(lines) + "\n"
