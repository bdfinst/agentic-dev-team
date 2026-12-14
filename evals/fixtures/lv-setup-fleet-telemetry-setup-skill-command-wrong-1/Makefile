.PHONY: build run test lint proto

build:
	go build -o bin/ingest ./cmd/ingest

run:
	go run ./cmd/ingest

test:
	go test ./...

lint:
	golangci-lint run

proto:
	bash scripts/gen-proto.sh
