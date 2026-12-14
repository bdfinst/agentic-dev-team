"""Put the mutation-testing scripts on sys.path before any test module imports.

Several mutation test files import `mutation_kill_*` before they import the
helper that adds this directory to sys.path. They passed only when a file
collected earlier had already added it, so a run that skips that file (a CI
shard, `pytest <one file>`) failed at collection. Adding it here, ahead of
collection, removes that order dependency.
"""

import sys
from pathlib import Path

MUTATION_SCRIPTS = (
    Path(__file__).resolve().parents[2]
    / "plugins"
    / "dev-team"
    / "skills"
    / "mutation-testing"
    / "scripts"
)
if str(MUTATION_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(MUTATION_SCRIPTS))
