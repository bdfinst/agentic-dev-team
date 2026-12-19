# 1. One shared contract network

## Status

Accepted

## Decision

All contract runs share one container network, named `contracts`, which the CI
job creates once before the first run and removes after the last. A run never
creates or removes a network itself.

## Consequences

Containers from parallel runs can reach each other on the shared network.
