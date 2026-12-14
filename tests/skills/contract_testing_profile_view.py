"""The procedure view of the contract-testing skill for one artifact type.

The skill is instructions, and a model writes the tests, so no byte-stable
"generated test" exists for an AsyncAPI, GraphQL, gRPC or SOAP artifact. The
byte-stable evidence is what a run reads for that artifact type: the Steps
section of SKILL.md with each profile pointer replaced by the profile text it
names, then the rows and sections of the references that apply to that type.
`procedure_view` builds that text. The golden files under
`fixtures/contract_testing/golden/` were recorded from it before the Microcks
steps moved into a profile, so a view that still equals them shows that the
move changed no instruction a run reads.

Run this file to record the golden files. Re-record only with a reviewed
reason: a golden file is the pre-change evidence, never something to edit to
make a test pass.

Not `test_`-prefixed, so pytest never collects it."""

from __future__ import annotations

import re
from pathlib import Path

from skill_doc_helpers import PLUGIN_ROOT, h2_section

SKILL_DIR = PLUGIN_ROOT / "skills" / "contract-testing"
SKILL_FILE = SKILL_DIR / "SKILL.md"
REFERENCES = SKILL_DIR / "references"
PROFILES = REFERENCES / "profiles"
GOLDEN_DIR = Path(__file__).parent / "fixtures" / "contract_testing" / "golden"

# One pointer sentence in a step: it names a profile file and a section of it.
PROFILE_POINTER = re.compile(
    r"Apply the profile's \[[^\]]+\]\(references/profiles/([\w-]+\.md)#([\w-]+)\)\."
)

# Per artifact type: the API-types row, the runner rows, and the provider-tests
# text that only that type reads. `section` is an H2 of provider-tests.md;
# `paragraph` is the first words of one paragraph of it.
PROTOCOLS: dict[str, dict] = {
    "rest": {"api": "REST", "runners": ["OPEN_API_SCHEMA"], "section": "Run path"},
    "events": {
        "api": "Events",
        "runners": ["ASYNC_API_SCHEMA"],
        "section": "Async provider tests",
    },
    "grpc": {"api": "gRPC", "runners": ["GRPC_PROTOBUF"]},
    "graphql": {"api": "GraphQL", "runners": ["GRAPHQL_SCHEMA"]},
    "soap": {
        "api": "SOAP",
        "runners": ["SOAP_HTTP", "SOAP_UI"],
        "paragraph": "Pick the SOAP runner",
    },
}


def profile_sections(text: str) -> dict[str, str]:
    """Body of each `## ` section of a profile, by its GitHub anchor."""
    sections: dict[str, list[str]] = {}
    anchor = None
    for line in text.splitlines():
        if line.startswith("## "):
            anchor = line[3:].strip().lower().replace(" ", "-")
            sections[anchor] = []
        elif anchor is not None:
            sections[anchor].append(line)
    return {name: "\n".join(lines).strip() for name, lines in sections.items()}


def resolve_pointers(steps: str) -> str:
    """`steps` with each profile pointer replaced by the profile text it names."""

    def body(match: re.Match[str]) -> str:
        name, anchor = match.groups()
        sections = profile_sections((PROFILES / name).read_text(encoding="utf-8"))
        if anchor not in sections:
            raise AssertionError(
                f"profile {name} has no section {anchor!r}; it has {sorted(sections)}"
            )
        return sections[anchor]

    return PROFILE_POINTER.sub(body, steps)


def _line_starting(text: str, prefix: str, source: str) -> str:
    for line in text.splitlines():
        if line.startswith(prefix):
            return line
    raise AssertionError(f"no line starts with {prefix!r} in {source}")


def procedure_view(protocol: str) -> str:
    spec = PROTOCOLS[protocol]
    skill = SKILL_FILE.read_text(encoding="utf-8")
    artifacts = (REFERENCES / "contract-artifacts.md").read_text(encoding="utf-8")
    provider = (REFERENCES / "provider-tests.md").read_text(encoding="utf-8")
    parts = [
        "# Steps",
        resolve_pointers(h2_section(skill, "Steps")),
        "# API types row",
        _line_starting(artifacts, f"| {spec['api']} |", "contract-artifacts.md"),
        "# Runner rows",
        *(
            _line_starting(provider, f"| `{runner}` |", "provider-tests.md")
            for runner in spec["runners"]
        ),
    ]
    if "section" in spec:
        parts += [f"# {spec['section']}", h2_section(provider, spec["section"])]
    if "paragraph" in spec:
        parts += [
            "# Runner choice",
            _line_starting(provider, spec["paragraph"], "provider-tests.md"),
        ]
    return "\n".join(parts) + "\n"


def record_golden() -> None:
    GOLDEN_DIR.mkdir(parents=True, exist_ok=True)
    for protocol in PROTOCOLS:
        (GOLDEN_DIR / f"{protocol}.txt").write_text(
            procedure_view(protocol), encoding="utf-8"
        )


if __name__ == "__main__":
    record_golden()
