#!/usr/bin/env bash
set -euo pipefail

curl -fsSL "$EXPORT_URL" -o export.csv
