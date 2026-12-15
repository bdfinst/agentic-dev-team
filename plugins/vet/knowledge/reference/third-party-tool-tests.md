<!-- Copied by scripts/vet_build_cards.py from plugins/dev-team/knowledge/third-party-tool-tests.md. Do not edit by hand. -->

# Third-Party Tool Tests: Do Not Test the Tool

Reference file for `test-review`, `test-smell-review`, `qa-engineer`, and
`software-engineer`. This is the **single normative source** for what a test
may and may not check about a third-party tool. Every consumer cites this
file by path; none restates it.

## The rule

Never write a test that checks a third-party tool works. The tool's
maintainers own that. A test that runs the tool against a known-bad input
and asserts the tool reports it, or that compares the tool to a hand-written
copy of its logic, tests the tool, not the team's code.

A third-party tool is any linter, scanner, diff tool, fuzzer, mock server,
schema validator, formatter, or test runner that the project does not own.

## What to do instead

Verify the tool with its own native capability:

- its exit code on a real run
- its built-in check or self-test
- its version command, against the pinned version

## What the team's own tests cover

Test only the code the team owns that calls the tool:

- how it builds the tool's command
- how it reads the tool's output
- what it does with the result

A test that fakes the tool's output to exercise that code is a test of the
team's code. It is allowed.

## Signs a test breaks the rule

- A seeded-bad input whose only assertion is that the tool flags it.
- A parity test: the tool and a hand-written evaluator must agree.
- A test that fails when the tool is upgraded and its own behavior changes.
