# Mutation Testing — Python (mutmut)

Tool: [mutmut](https://mutmut.readthedocs.io/). Detection: `mutmut` in requirements or pyproject.

**Requires mutmut 3.9 or later.** The adapter and the kill loop reject older
versions: 3.9 is the first release whose results record source lines.

## Install / detect

Install in isolation, never `pip install --user`:

```bash
uv tool install "mutmut>=3.9"    # or, inside a venv: pip install "mutmut>=3.9"
```

The environment that runs mutmut must also have the project's test
dependencies, because mutmut runs pytest in its own process. For a project with
dependencies, add `mutmut>=3.9` to its dev dependencies and use that venv.

```bash
mutmut --version
```

## Configure

mutmut reads `[tool.mutmut]` in `pyproject.toml`, or `[mutmut]` in `setup.cfg`.
Keep the configuration in the project, and add `mutants/` to `.gitignore`.

```toml
[tool.mutmut]
source_paths = ["src/"]
pytest_add_cli_args_test_selection = ["tests/"]
```

Without `source_paths`, mutmut guesses `lib/`, `src/`, or a directory named
after the project. Leave `mutants_dir` at its default: results are read from
`mutants/`.

Tests must import a module by the name its path gives it (`src/pkg/mod.py` as
`pkg.mod`). mutmut stops the run when tests import it under another name, for
example through a `sys.path` insert.

## Run (scoped)

> When capturing run output to a log file, do **not** use a bare `mutmut run ... 2>&1 | tee run.log` — the pipeline exit code is `tee`'s (always 0), so a tool failure is silently masked. Use `>run.log 2>&1` for one-shot runs or `set -o pipefail` for live tail. See [`SKILL.md` → Capturing run output safely](../../SKILL.md#capturing-run-output-safely).

```bash
mutmut run                  # every file under source_paths
mutmut run "pkg.mod.*"      # one module
mutmut results              # survivors by mutant name
mutmut show <mutant-name>   # the diff for one mutant
```

mutmut mutates a copy of the project in `mutants/`, never the source files, and
runs mutants in parallel (`--max-children` sets the worker count). Each mutant
runs only the tests that reach its function.

## Per-mutant timeout

The configuration keys `timeout_multiplier` and `timeout_constant` set the
budget per mutant. The shipped adapter (`hooks/mutation_adapters/mutmut.py`)
also wraps the whole run in an external timeout (`ADAPTER_TIMEOUT`, from
`MUTATION_GATE_TIMEOUT`, default 120s).

## Native report → schema mapping

Source: `mutants/<source path>.meta`, which `hooks/lib/mutmut3.py` reads.
`exit_code_by_key` gives each mutant's outcome (0 survived, 1 killed, 33 no
covering test, 36 timeout) and `source_span_by_key` gives its line. `operator`
has no mutmut equivalent, so leave it `null`:

```json
{
  "schema_version": 1,
  "tool": "mutmut",
  "scope": ["src/calculator.py"],
  "captured_at": "2026-06-19T14:28:42Z",
  "total": 28,
  "killed": 22,
  "survived": 5,
  "equivalent": 1,
  "survivors": [
    { "file": "src/calculator.py", "line": 12, "operator": null, "status": "survived" }
  ]
}
```

The triaging agent produces this envelope from those results (see
[SKILL.md → Machine-readable output](../../SKILL.md#machine-readable-output)).

## Language-specific notes

- The gate, the kill loop, and the nightly run move an existing `mutants/` aside, run in an empty one, delete it, and restore yours. A killed process can leave `.mutants-saved-<pid>/`: rename it back to `mutants/`.
- Only one of those runs at a time per checkout, held by `.mutmut.lock/`. While it is held, the gate skips, the nightly run reports an error, and the kill loop waits. A killed process can leave it: remove it.
- mutmut 3 does not see code that tests reach only through a subprocess: those mutants are reported as having no covering test, and the gate lists them as zero-kills.
- Mutant counts differ between mutmut majors. Measure a baseline and its comparison with the same version.
