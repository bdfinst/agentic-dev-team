#!/usr/bin/env bash
set -euo pipefail

npx wscat -c ws://localhost:8081 -x '{"room":"lobby","text":"hello"}'
