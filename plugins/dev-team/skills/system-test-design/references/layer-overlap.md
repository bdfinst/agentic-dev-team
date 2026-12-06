# Layer overlap

Find tests at different layers that assert the same behavior. The rule for which one wins (keep the unit test; the component test keeps only seam assertions) is in `knowledge/cd-test-architecture.md`, *Overlap resolution rule*. This reference covers pairing and evidence.

## Pairing

- Classify each test by its actual layer, not its name. A unit-named test does no real DB, network, or filesystem I/O; sociable unit tests with in-memory fakes are fine.
- Map each test to the production symbol it exercises, with CodeGraph (`codegraph_explore`) first and Grep/Read as the fallback.
- Pair tests by production symbol per module. Cap at 20 pairs per module; say when capped.
- Report *Cross-Layer Overlap* only when both layers are in scope. With one layer in scope, say so in one line and emit no overlap findings.

## Evidence

Per repo, from `--coverage` and `--mutation`. Detect the format with `scripts/coverage_evidence_detect.py`; it returns the format or the exact reason.

- **Shared lines:** at least one covered production line inside the paired symbol's body. Imports, fixtures, and boilerplate outside the body never count.
- **Coverage:** shared lines give `coverage-backed`. Disjoint lines give `coverage disagrees`: downgrade one confidence level and never report above `suggestion`.
- **Mutation:** both tests kill at least one common mutant inside the symbol's body gives `mutation-backed` (strongest; overrides coverage). No mutant killed by both inside the body (neither kills any, or they kill different ones) gives `mutation disagrees`, with the same downgrade.
- **mutmut gives reach only:** `mutants/mutmut-stats.json` names the tests that reach each function, never the test that killed a mutant. Both tests reaching the symbol's function gives `coverage-backed` at `medium` confidence at most, with the basis stating function-level reach. Never report `mutation-backed` from mutmut. Tests that reach different functions give `coverage disagrees`.
- **No usable evidence** for a repo (nothing given, or `missing`, `unrecognised format`, `malformed: <parser error>`, `no contexts`): `static-judgment` with that reason.
- **Evidence for one of two repos:** the other repo's findings are `static-judgment: missing`, and Scope names which repos had evidence.

Accepted inputs (v1): coverage.py JSON written with `--show-contexts`; per-test Cobertura XML directory; per-test JaCoCo XML directory; per-test Istanbul JSON directory; per-test lcov directory; per-test raw V8 JSON directory; per-test Go coverprofile directory; Stryker `mutation-report.json`; mutmut `mutants/mutmut-stats.json`.

### Per-test JS capture

Run each test (or test file) alone and keep one report per test id in one directory, passed as `--coverage <repo>=<dir>`. A single aggregate file (`coverage-final.json`, `lcov.info`) has no per-test data and is `no contexts`.

- **Istanbul JSON:** `nyc --reporter=json --report-dir=cov/<id> <runner>`, or `jest <file> --coverage --coverageReporters=json --coverageDirectory=cov/<id>`. Each run writes `cov/<id>/coverage-final.json`; copy it to `cov-per-test/<id>.json`.
- **lcov:** same runs with `--reporter=lcovonly` / `--coverageReporters=lcovonly`; copy each `cov/<id>/lcov.info` to `cov-per-test/<id>.info`.
- **Raw V8:** `NODE_V8_COVERAGE=v8/<id> <runner on one test file>`. Node writes one `coverage-<pid>-<timestamp>-<n>.json` per process into `v8/<id>/`. Run one process per test id so that directory holds one file, then copy it to `v8-per-test/<id>.json`.

The detector reads only files directly in the directory; a per-id subdirectory is ignored.

Every report in the directory must be the same format. A directory where no line or statement has a hit (Cobertura `hits`, JaCoCo `ci`, Istanbul `s`, lcov `DA`, V8 range `count`, coverprofile block count) is `no contexts`.

### Per-test coverprofile capture (Go)

`go test -coverprofile` writes one aggregate profile per run, so run each test alone and keep each profile as its own file in one directory.

1. Create the output directory: `mkdir -p cov-per-test`. `go test` does not create it.
2. Run one test per invocation, in the package that declares it: `go test -run '^<TestName>$' -coverpkg=./... -coverprofile=cov-per-test/<name>__<TestName>.out ./<pkg>`. `<pkg>` is the package path (empty for the module root, giving `./`). `<name>` is `<pkg>` with each `/` replaced by `_`, or `root` for the module root, so every profile lands directly in `cov-per-test` and no file name starts with `.` (the detector skips dotfiles). Packages `a/b` and `a_b` map to the same `<name>`; if both exist, give one a different `<name>` so neither profile overwrites the other. Without `-coverpkg=./...`, a test in one package records no lines in the packages it calls, so a component test never shares lines with a unit test.
3. Pass the directory: `--coverage <repo>=cov-per-test`.

The file name is the test id. A block `file:L1.C1,L2.C2 statements count` covers lines L1 to L2 of `file` when `count` is greater than 0. A single aggregate profile (`coverage.out` from `./...`) is `no contexts`. A profile line that is neither the `mode: set|count|atomic` header nor a `file:L.C,L.C statements count` block makes the directory `malformed: line <n>: <text>`, and the repo falls back to `static-judgment`.

### Per-test JaCoCo capture (Java)

JaCoCo writes one report per JVM run, so capture one run per test id and keep each report as its own file in one directory (for example `jacoco-per-test/<test-id>.xml`).

1. Run each test (or test class) alone with the agent (Maven needs the `jacoco-maven-plugin` `prepare-agent` goal bound in the pom, or no `.exec` is written): `-javaagent:jacocoagent.jar=destfile=target/jacoco/<test-id>.exec`. With Maven Surefire, run `mvn test -Dtest='<Class>#<method>' -Djacoco.destFile=target/jacoco/<test-id>.exec`.
2. Convert each `.exec` to XML: `java -jar jacococli.jar report target/jacoco/<test-id>.exec --classfiles target/classes --sourcefiles src/main/java --xml jacoco-per-test/<test-id>.xml`.
3. Pass the directory: `--coverage <repo>=jacoco-per-test`.

The file name is the test id. A line is covered when its `<line>` element has `ci` greater than 0. One malformed report makes the whole directory `malformed: <error>` and the repo falls back to `static-judgment`.

## Confidence

Same inputs, expected value, and assertion text: high. Same behavior name and expected value: medium. Name only: low. Static-only findings are capped at `suggestion` and carry `candidate; confirm with coverage before trimming`.

## Output line

```
[evidence: <coverage-backed|mutation-backed|coverage disagrees|mutation disagrees|static-judgment>; evidence-confidence: <high|medium|low>; basis: <text>] <Smell> | <test A> + <test B> | <action>
```

Group *Cross-Layer Overlap* under `Layer overlap (trim, not remove)` and the rest under `Layer misplacement`. Cite every finding with a path and line or a test name. Never report counts, coverage figures, or durations that were not measured. For an E2E, name the replacement tests and the double validation required before removal.
