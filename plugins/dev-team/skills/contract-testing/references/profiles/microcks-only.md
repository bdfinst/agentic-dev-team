# Microcks-only profile

The profile for every artifact type except REST: AsyncAPI, GraphQL, gRPC, and SOAP. Each section holds step text that moved from [SKILL.md](../../SKILL.md#steps) with no change. The step points to its section.

## Preflight tools

Detect the container runtime, the Microcks Testcontainers module for the stack, and `microcks-cli`.

## Preflight other contract tool

If another contract tool exists, name it and ask before you add Microcks. If the user declines, follow the `other-tool-declined` condition. When the run is unattended or `--yes`, follow the `other-tool-unattended` condition. Check this before a missing tool, so a project that uses another tool is not asked to install Microcks tools first.
