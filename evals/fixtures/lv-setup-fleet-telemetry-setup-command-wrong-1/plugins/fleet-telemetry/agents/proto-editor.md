---
name: proto-editor
description: Change a Protobuf message and update its Go stubs and tests.
tools: Read, Grep, Glob, Edit, Write, Bash
model: sonnet
effort: medium
color: blue
memory: project
maxTurns: 20
---

Edit `proto/telemetry.proto` and regenerate the stubs.

Keep the change small and run the tests before you finish.
