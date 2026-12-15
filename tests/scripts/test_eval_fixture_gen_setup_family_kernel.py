"""setup_family builds each site's target from the file the site names, through the shared kernel."""

from __future__ import annotations

import ab_harness_path  # noqa: F401  (puts scripts/ and scripts/lib on sys.path)
from eval_fixture_gen_lib.mutations_code import setup_family as setup
from eval_fixture_gen_lib.mutations_code._site_table import TableSite

DEFECT = setup.DEFECT_BY_NAME["setup-path-missing"]


def test_a_site_whose_file_is_absent_from_the_tree_is_blocked_with_its_path():
    tree = {"CLAUDE.md": "- one\n"}
    sites = [setup.SiteAt("plugins/x/agents/gone.md", TableSite("- one\n", "- two\n"))]

    (target,) = setup.defect_targets(DEFECT, tree, sites)

    assert "plugins/x/agents/gone.md" in target.blocked


def test_each_site_reads_the_file_it_names_not_the_first_file():
    tree = {"a.md": "- one\n", "b.md": "- two\n- one\n"}
    sites = [
        setup.SiteAt("a.md", TableSite("- one\n", "- uno\n")),
        setup.SiteAt("b.md", TableSite("- one\n", "- uno\n")),
    ]

    first, second = setup.defect_targets(DEFECT, tree, sites)

    assert (first.blocked, second.blocked) == (None, None)
    assert first.finding_id.endswith("line-1")
    assert second.finding_id.endswith("line-2")
