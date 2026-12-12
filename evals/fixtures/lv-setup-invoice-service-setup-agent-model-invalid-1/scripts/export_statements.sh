#!/usr/bin/env bash
set -euo pipefail

OUT="${1:-statements}"
mkdir -p "$OUT"
python -m app.export --out "$OUT"
