"""The generator's registries refuse a key that is registered twice.

Each test patches `core.MUTATIONS`, `core.SEEDS` and `core._REGISTRANTS` so no
registration it makes outlives the test.
"""

from __future__ import annotations

import sys
from unittest.mock import patch

import pytest

from _repo_root import REPO_ROOT

if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

from eval_fixture_gen_lib import core


def seed(stem: str, agent: str = "lens") -> core.SeedProfile:
    return core.SeedProfile(stem=stem, agent=agent, targets={})


def test_duplicate_mutation_key_names_key_and_first_registrant_and_keeps_first():
    first = core.MutationKind("probe-kind", "site")
    with patch.dict(core.MUTATIONS), patch.dict(core._REGISTRANTS):
        core.register_mutation(first)
        with pytest.raises(ValueError) as raised:
            core.register_mutation(core.MutationKind("probe-kind", "other"))
        assert "probe-kind" in str(raised.value)
        assert __name__ in str(raised.value)
        assert core.MUTATIONS["probe-kind"] is first


def test_duplicate_seed_key_names_key_and_keeps_first_profile():
    first = seed("probe-seed", agent="first")
    with patch.dict(core.SEEDS), patch.dict(core._REGISTRANTS):
        core.register_seed(first)
        with pytest.raises(ValueError) as raised:
            core.register_seed(seed("probe-seed", agent="second"))
        assert "probe-seed" in str(raised.value)
        assert core.SEEDS["probe-seed"] is first


def test_distinct_keys_register_side_by_side():
    with patch.dict(core.MUTATIONS), patch.dict(core._REGISTRANTS):
        core.register_mutation(core.MutationKind("probe-kind", "site"))
        core.register_mutation(core.MutationKind("Probe-kind", "site"))
        assert {"probe-kind", "Probe-kind"} <= set(core.MUTATIONS)


def test_corpus_table_names_every_missing_seed_file_in_one_error(tmp_path, monkeypatch):
    from eval_fixture_gen_lib.mutations_code import _edit, runtime

    (tmp_path / "lv-cr-present").mkdir()
    (tmp_path / "lv-cr-present" / "present.py").write_text("x = 1\n")
    corpus = (
        ("lv-cr-gone-a", runtime.CORRECTNESS, "a.py", ()),
        ("lv-cr-present", runtime.CORRECTNESS, "present.py", ()),
        ("lv-cr-gone-b", runtime.CORRECTNESS, "b.py", ()),
    )
    monkeypatch.setattr(_edit, "FIXTURES_DIR", tmp_path)
    monkeypatch.setattr(runtime, "_CORPUS", corpus)
    with patch.dict(core.SEEDS), patch.dict(core._REGISTRANTS):
        with pytest.raises(ValueError) as raised:
            runtime._register_corpus()
        assert str(tmp_path / "lv-cr-gone-a" / "a.py") in str(raised.value)
        assert str(tmp_path / "lv-cr-gone-b" / "b.py") in str(raised.value)
        assert "present.py" not in str(raised.value)
        assert "_CORPUS" in str(raised.value)
        assert "lv-cr-present" not in core.SEEDS
