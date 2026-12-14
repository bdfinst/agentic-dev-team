# Test-shape audit

`scripts/test_audit.py` classifies each test by what its asserts check. A CI gate blocks new tests of two low-value shapes.

## Test shapes

| Shape | Meaning |
| --- | --- |
| `prose-pin` | Every assert checks only that a phrase is present (`"x" in text`, `re.search`) in text read from a `.md` file. |
| `trivial-assert` | Every assert is `callable(x)`, `isinstance(x, T)`, or `x is not None`. |
| `behavior` | Any other test. |

A prose pin breaks when someone rewords the document, not when behavior breaks. A trivial assert passes for almost any code. Neither one tells you that something works.

A test that calls `pytest.raises` or an `assert_*` helper is never a prose pin or a trivial assert. The exception: an `assert_*` call that is itself a presence check on markdown text does not make the test a behavior test.

## Run the audit

Print one row per file with the count of each shape:

```bash
python3 scripts/test_audit.py --format text
```

List every prose pin without a valid marker as JSON:

```bash
python3 scripts/test_audit.py --class prose-pin --unmarked
```

Add `--dir DIR` or `--glob PATTERN` to audit part of the tree. With neither flag, the audit covers the ten test directories that `scripts/ci-local.sh` runs under pytest. It skips any path with a `fixtures` component.

## The gate

`chk_test_shape` in `scripts/ci-local.sh` runs on every pre-push and in the `shell-tests` CI job. It runs:

```bash
python3 scripts/test_audit.py --gate
```

`--gate` always compares against `origin/main`, because fix markers are tied to that ref. It ignores the `BASE` variable of `scripts/ci-local.sh`. `--gate --changed-since origin/main` is the same command. `--gate` with any other `--changed-since` ref exits 2.

The gate compares your working tree with the merge-base of `origin/main` and `HEAD`, the commit where your branch left `origin/main`. A branch that is behind `origin/main` is not blocked for what `origin/main` changed since. The gate exits 1 when a test that is new or changed since that commit is an unmarked prose pin or a trivial assert. It exits 2 when `origin/main` is missing or shares no history with `HEAD`. Run `git fetch origin main` (or `git fetch --unshallow`) and try again.

A test counts as new or changed when:

- its qualified name is new in its file (`Class.method` for a method of a `Test*` class, the bare name for a module-level test), or
- its body differs from the merge-base version, or
- it lost a valid contract-pin marker (the marker was deleted or made invalid).

These do not count as a change:

- Whitespace and comment edits.
- Adding a marker.
- Moving a test within its file.
- Renaming a file, with or without edits to other tests in it, when `git diff -M` finds the old file. It finds the old file only if the two files are at least 50% similar. See [What the gate does not cover](#what-the-gate-does-not-cover).

An old prose pin that you do not touch never blocks.

## Fix a finding

Choose one:

1. **Delete** the test.
2. **Rewrite** it to assert a parsed field, path, command, or schema value instead of prose.
3. **Mark** it as a contract pin (prose pins only).

## Contract-pin marker

Put this comment on the line directly above the `def`, or above its first decorator. A blank line in between voids the marker.

```python
# contract-pin: <category>: <detail>
def test_skill_declares_its_allowed_tools():
    ...
```

The detail must not be empty. Use one of these categories:

| Category | Use it when the pinned text is |
| --- | --- |
| `frontmatter` | a frontmatter field or value |
| `allowed-tools` | a tool grant |
| `path` | a file path that other files depend on |
| `command` | a command or slash command |
| `schema-field` | a field name in a schema |
| `anchor` | a heading or link anchor that other files link to |
| `fix:<sha>` | the regression test for a bug fix |

A `fix:<sha>` marker is valid only for a test that already exists on `origin/main`. A test exists when any audited file at the merge-base holds its qualified name, so a test that you move to another file keeps its marker. On a test that is new in your branch, the gate rejects the marker even when the commit is valid. The `<sha>` must name a commit that is an ancestor of `origin/main` and whose subject starts with `fix` (`fix:`, `fix(scope):`, or `fix(scope)!:`). Squash-merge drops branch commits, so a test that is new in a pull request must use a structural category.

When the gate rejects a marker, the finding names the reason, for example `unknown category 'important'`.

## Allowlist

`scripts/test_audit_allowlist.json` accepts test names that repeat in three or more modules:

```json
{"entries": [{"name": "test_exact_name", "reason": "why the repeats are fine"}]}
```

Each entry needs an exact test name and a non-empty `reason`. The audit rejects a glob pattern or an empty reason on every run. It rejects an entry that matches no repeated name only on a full-scope run (no `--dir`, no `--glob`, and no `--changed-since`). The gate never runs that check.

## What the gate does not cover

- **Which files.** The gate reads only `test_*.py` and `*_test.py` files in the ten pytest directories, without any `fixtures` directory. It does not read `node --test` template tests or tests in other directories.
- **Which pins.** The match is syntactic (an AST match). The audit resolves a loader in the test module, in its `conftest.py`, in a sibling `*_helpers.py` file, and in the seeded helper modules. A pin that reads its text through a loader in the `conftest.py` of a parent directory, or in any other module the audit does not resolve, is classed as behavior.
- **Heavily edited renames.** `git diff -M` pairs a renamed file with its old file only when the files are at least 50% similar. A heavily edited rename counts as a delete and an add. Every test in the new file is then new, so its old pins count as new and the gate blocks them.
- **Shared names.** The fix-marker rule matches a test by its qualified name across all audited files. A new test that has the same qualified name as a test in another file counts as existing, so its valid `fix:<sha>` marker is accepted.
- **Which `--glob` files.** With `--changed-since` or `--gate`, the audit skips a `--glob` match that is outside the `--dir` directories, in a `fixtures` directory, or not named as a test file.
- **Which branch.** On `main` itself the gate checks nothing. It checks only a pull request or a branch that differs from `origin/main`.
