# Test-shape audit

`scripts/test_audit.py` classifies each test by what its asserts check. A CI gate blocks new tests of two low-value shapes.

## Test shapes

| Shape | Meaning |
| --- | --- |
| `prose-pin` | Every assert checks only that a phrase is present (`"x" in text`, `re.search`) in text read from a `.md` file. |
| `trivial-assert` | Every assert is `callable(x)`, `isinstance(x, T)`, or `x is not None`. |
| `behavior` | Any other test. |

A prose pin breaks when someone rewords the document, not when behavior breaks. A trivial assert passes for almost any code. Neither one tells you that something works.

A test that calls `pytest.raises` or an `assert_*` helper is never a prose pin or a trivial assert.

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
python3 scripts/test_audit.py --changed-since origin/main --gate
```

The gate exits 1 when a test that is new or changed since `origin/main` is an unmarked prose pin or a trivial assert. It exits 2 when `origin/main` is missing. Run `git fetch origin main` and try again.

A test counts as new or changed when:

- its name is new in its file, or
- its body differs from the `origin/main` version, or
- it lost a valid contract-pin marker (the marker was deleted or made invalid).

These do not count as a change:

- Whitespace and comment edits.
- Adding a marker.
- Moving a test within its file.
- Renaming a file, with or without edits to other tests in it. `git diff -M` finds the old file.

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

A `fix:<sha>` marker is valid only for a test that already exists on `origin/main`. The `<sha>` must name a commit that is an ancestor of `origin/main` and whose subject starts with `fix` (`fix:`, `fix(scope):`, or `fix(scope)!:`). Squash-merge drops branch commits, so a test that is new in a pull request must use a structural category.

When the gate rejects a marker, the finding names the reason, for example `unknown category 'important'`.

## Allowlist

`scripts/test_audit_allowlist.json` accepts test names that repeat in three or more modules:

```json
{"entries": [{"name": "test_exact_name", "reason": "why the repeats are fine"}]}
```

Each entry needs an exact test name and a non-empty `reason`. The audit rejects a glob pattern or an empty reason on every run. It rejects an entry that matches no repeated name only on a full-scope run (no `--dir` and no `--glob`).
