"""`name_status.parse_name_status_z`: `git diff --name-status -z` records."""

from __future__ import annotations

import sys

from _repo_root import REPO_ROOT as _REPO_ROOT

_LIB_DIR = _REPO_ROOT / "plugins" / "dev-team" / "hooks" / "lib"
if str(_LIB_DIR) not in sys.path:
    sys.path.insert(0, str(_LIB_DIR))

from name_status import evaluate_z  # type: ignore[import-not-found]


def test_a_rename_record_names_its_new_path_and_a_name_keeps_its_quote() -> None:
    result = evaluate_z('M\0a"b.py\0R100\0old.py\0new.py\0A\0added.py\0')

    assert result == {
        "files": [
            {"path": 'a"b.py', "status": "M"},
            {"path": "new.py", "status": "R"},
            {"path": "added.py", "status": "A"},
        ],
        "added": ["added.py"],
    }


def test_a_record_cut_short_is_skipped() -> None:
    assert evaluate_z("A\0kept.py\0R100\0old.py") == {
        "files": [{"path": "kept.py", "status": "A"}],
        "added": ["kept.py"],
    }
