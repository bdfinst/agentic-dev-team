# 46. Optional MCP enhancers are detected, never bundled

Date: 2026-12-05

## Status

Accepted

## Context

No plugin in this marketplace ships an MCP server. The `dev-team` plugin
manifest declares none.

The `/deflake` epic (#2521) and its UI and performance work can use the Chrome
DevTools MCP server. It returns pre-digested trace insights, such as the LCP
breakdown and layout-shift culprits, that Playwright alone does not return.

Bundling an MCP server has costs:

- It adds an external Node dependency to every install, including installs that
  never run a browser.
- It couples the plugin to an external tool whose tool names change between
  releases.
- It makes a skill's result depend on whether a live browser session is
  available. Deterministic scripts and CI cannot rely on that.

The repo rule "deterministic tools over inference" applies: a skill must not
reach a different answer because an optional server is present.

## Decision

A skill may use an MCP server only when the user already configured it. The
plugin never bundles, installs, or starts an MCP server.

1. **Detect, never bundle.** A skill checks whether the server's tools are in
   the session's available tools. It does not install the server, edit the
   user's MCP configuration, or require it. An absent server is the normal case,
   not an error.
2. **A fallback path is required.** Every skill step that can use an MCP server
   also defines a path that does not use it. The fallback uses only tools the
   plugin already depends on: a runner, Playwright, or a stdlib Python script.
   For DevTools, the fallback is Playwright tracing and CDP sessions.
3. **The MCP path is never the gate.** Exit codes, pass/fail verdicts, and
   budgets come from the fallback path or from scripts. The MCP path may add
   evidence to a report. It does not change a verdict.
4. **The skill reports which path ran.** Each report carries one line,
   `Path: mcp:<server>` or `Path: fallback:<method>`. When the skill uses the
   fallback, the line also states why: `not detected` or `failed: <reason>`. A
   skill never reports a fallback result as an MCP result, or the reverse.
5. **Scripts do not call MCP.** Shipped Python scripts stay stdlib-only
   ([ADR 0014](0014-python-for-cross-os-scripts.md),
   [ADR 0031](0031-raise-shipped-python-floor-to-3-10.md)) and never reach an
   MCP server. Only skill instructions, run by the model, use one.
6. **Verify tool names at write time.** MCP tool names change between
   releases. Check the current release before you write a skill step that names
   a tool.

## Consequences

- The plugin has no new install dependency, and its checks give the same result
  with or without the server.
- Each MCP-enhanced skill step costs a second path to write and test. The
  fallback must have a test that fails when the fallback breaks.
- Users who configure the server get richer evidence. Users who do not lose
  nothing they had before.
- This sets the precedent for any later optional enhancer, such as a Lighthouse
  mode: detect it, keep a fallback, and report the path.
