# 1. One network per contract run

## Status

Accepted

## Decision

Each contract run creates its own container network, named `contract-<id>`, and
removes it when the run ends. Runs never share a network, so two contracts that
run in parallel cannot reach each other's containers.

## Consequences

A run that is interrupted must still remove its network. `runContract` removes
it in a `finally` block that covers every step after the network exists.
