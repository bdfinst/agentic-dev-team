"""Each test-stack profile with a BDD entry links the decision guide and the
install reference, and both links resolve to files that exist."""

from __future__ import annotations

import re

import pytest

from _repo_root import REPO_ROOT

PROFILES_DIR = REPO_ROOT / "plugins" / "dev-team" / "knowledge" / "test-stack-profiles"
BDD_LINKS = ("bdd-value-guide.md", "bdd-frameworks.md")


def _md_refs(profile: str) -> dict:
    """Map each backtick-quoted `.md` reference in the profile to its resolved path."""
    text = (PROFILES_DIR / profile).read_text(encoding="utf-8")
    refs = re.findall(r"`([^`\s]+\.md)`", text)
    return {ref.rsplit("/", 1)[-1]: (PROFILES_DIR / ref).resolve() for ref in refs}


@pytest.mark.parametrize("profile", ["dotnet.md", "go.md", "node.md", "spring-boot.md"])
def test_profile_bdd_links_resolve_to_existing_files(profile: str) -> None:
    resolved = _md_refs(profile)
    unresolved = {
        link: str(resolved.get(link))
        for link in BDD_LINKS
        if link not in resolved or not resolved[link].is_file()
    }
    assert not unresolved, f"{profile}: BDD links missing or dangling: {unresolved}"
