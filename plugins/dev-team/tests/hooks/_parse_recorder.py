"""pytest plugin: record every command a test feeds `bash_segments.parse`.

The differential test loads it into a child pytest run of the parser and
regulator tests, so its seed corpus is exactly what those tests parse,
however each test builds the command. Each top-level input is appended to
the file `PARSE_RECORD` names, one JSON string per line.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

_LIB_DIR = Path(__file__).resolve().parents[2] / "hooks" / "lib"


def pytest_configure(config):
    if str(_LIB_DIR) not in sys.path:
        sys.path.insert(0, str(_LIB_DIR))
    import bash_segments

    original = bash_segments.parse
    record_path = Path(os.environ["PARSE_RECORD"])

    def parse(command, _depth=0, *args, **kwargs):
        if _depth == 0:
            with record_path.open("a", encoding="utf-8") as out:
                out.write(json.dumps(command) + "\n")
        return original(command, _depth, *args, **kwargs)

    # `parse` recurses through the module global, so nested calls come back
    # here with a nonzero depth and are not recorded.
    bash_segments.parse = parse
