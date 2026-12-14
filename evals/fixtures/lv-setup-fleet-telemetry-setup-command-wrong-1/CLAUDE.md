# Fleet Telemetry

A Go service that ingests vehicle telemetry over gRPC, stores it in TimescaleDB and raises geofence alerts.

## Architecture

- **Runtime**: Go 1.22, gRPC; entry point `cmd/ingest/main.go`
- **Geofences**: containment checks in `internal/geofence/`
- **Storage**: batched writes to TimescaleDB in `internal/store/`
- **Contracts**: Protobuf definitions in `proto/`
- **Tests**: Go test files next to the code they cover

## Directory Structure

- `cmd/ingest/main.go` — gRPC server startup
- `internal/geofence/check.go` — point-in-polygon containment check
- `internal/store/writer.go` — in-memory batch buffer for readings
- `proto/telemetry.proto` — telemetry `Reading` message definition
- `scripts/gen-proto.sh` — regenerates the Go stubs from `proto/`

## Commands

- `make build` — compile all binaries
- `make run` — start the ingest server on port 9090
- `make test-all` — run `go test ./...`
- `make lint` — run `golangci-lint run`
- `make proto` — regenerate the Go stubs

## Coding Conventions

- Return errors to the caller; never call `panic` in library code.
- Wrap errors with `fmt.Errorf("...: %w", err)` so callers can use `errors.Is`.
- Pass `context.Context` as the first parameter of every function that does I/O.

## Rules

- Keep each test table-driven and name its cases after the behavior they check.
- Library code returns errors; only `main` may exit the process.
- Run `make lint` and `make test` before every commit.
- Keep each function under 60 lines and split it when it grows past that.

## Skills and Agents

- `plugins/fleet-telemetry/skills/add-geofence/SKILL.md` — add a named geofence polygon with its test
- `plugins/fleet-telemetry/skills/release/SKILL.md` — build and tag a release of the ingest server
- `plugins/fleet-telemetry/agents/` — review and build subagents
