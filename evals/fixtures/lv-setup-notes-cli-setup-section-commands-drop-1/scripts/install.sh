#!/usr/bin/env bash
set -euo pipefail

install -m 0755 target/release/notes "$HOME/.local/bin/notes"
