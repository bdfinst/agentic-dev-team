#!/usr/bin/env bash
set -euo pipefail

protoc --go_out=internal/pb --go-grpc_out=internal/pb proto/telemetry.proto
