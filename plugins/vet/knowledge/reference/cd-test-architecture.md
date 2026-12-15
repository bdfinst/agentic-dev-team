<!-- Copied by scripts/vet_build_cards.py from plugins/dev-team/knowledge/cd-test-architecture.md. Do not edit by hand. -->

# CD Test Architecture

Reference file for the `cd-test-architecture` skill and the `test-design-advisor` skill. Defines a test architecture aligned to a Continuous Delivery pipeline: **fast, deterministic tests, with minimal tooling, that fully validate behavior — including how a component interacts with other services — and run in CI without configuring the rest of the system the component depends on.**

Source vocabulary: MinimumCD Practice Guide — Test Types (beyond.minimumcd.org/docs/testing/test-types/) and Applied Testing Strategies (beyond.minimumcd.org/docs/testing/applied-testing-strategies/). Component-specific patterns are in `component-test-patterns.md`.

Core principle: **a pre-merge gate may contain only deterministic tests.** A test that depends on a system the team doesn't control — or that must be configured to run against shared state — is non-deterministic and belongs out of the merge path. A way to keep behavior coverage in the gate anyway is to replace uncontrolled systems with test doubles (or, for an engine the team controls, to use a per-test isolated instance; see The Pre-Merge Gate Rule), and to keep those doubles honest with a separate validation loop.

---

## The Six Test Types

| Type | Verifies | Owns | Dependencies | Deterministic? | Pre-merge gate? | Pipeline stage |
|------|----------|------|--------------|----------------|-----------------|----------------|
| **Static analysis** | Non-running code: security, complexity, best-practice | Type errors, vulnerabilities, complexity, best-practice violations | none | yes | **yes** | Stage 1 |
| **Unit** | A unit of behavior through its public interface (what it does, not how) | Logic: calculations, branching, validation, mapping | isolated (doubles) | yes | **yes** | Stage 1 |
| **Component** | A single component through its public interface, with systems the team doesn't control replaced by doubles | Seams between layers inside one component (persistence, serialization, auth middleware, error handling, retries, degradation) | doubles for uncontrolled systems (or a per-test isolated instance of a team-controlled engine) | yes | **yes** | Stage 1 |
| **Contract** | Interface boundaries with external systems, using doubles (a.k.a. narrow integration). Pins the request sent + response shape depended on | The interface boundary: payloads, headers, schemas, status codes, message formats | doubles; *validated by integration* | yes | **yes** | Stage 1 |
| **Integration** | That the contract's doubles still match the real system. Exercises real external dependencies | That doubles still match reality (driver, dialect, serialization, connection, transport) | real systems | typically no | **never** | Out-of-band / scheduled, regardless of ownership |
| **End-to-end** | Two or more real components up to the full system | Critical business flows and entangled workflows no other type can verify | real components | **no** | **never** | Post-deploy smoke; never gates the build |

Ownership rules, the ownership decision, and duplication checks: `test-layer-ownership.md`.

**Unit** has two shapes: *solitary* (all collaborators doubled) and *sociable* (real in-process collaborators, only true boundaries doubled). Both are deterministic and pre-merge, but **sociable is the default**: a solitary unit test is one whose every double names a blocker (B1/B2/B3), not a free choice — see `internal-collaborator-doubling.md` for the full rule.

**Overlap resolution rule.** When a unit test and a component test assert the same behavior, keep the unit test. The component test keeps only seam assertions (wiring, persistence, boundary payload, internal workflow).

---

## The Pre-Merge Gate Rule

Pre-merge (the gate that blocks a merge) contains **only**: static analysis, unit, component, and contract tests. These are deterministic and need no shared or externally owned system.

Integration and end-to-end tests are typically non-deterministic (real systems, real network, shared state), and their purpose is to check doubles or journeys against real dependencies. They **never gate a merge**. They run:

- **Out-of-band / scheduled, always** — regardless of whether the dependency is a shared or long-lived instance, even one the team owns, a third-party API, a managed broker, or another team's service. Any adapter integration test, which checks that a double still matches the real dependency, is out-of-band whatever instance it runs against. This is distinct from a record-and-replay virtual-service double *of* that dependency (WireMock, WireMock.Net, Nock, VCR.py, go-vcr — per `virtual-service-libraries.md`) or an ephemeral, pinned Microcks mock served from the contract artifact (`/contract-testing`): a virtual-service double replays canned interactions with no real network call to the dependency, so it is deterministic and pre-merge-gate-eligible.
- **Post-deploy** for end-to-end smoke of critical journeys against real backends — blocking rollout, not the build.

**Component-test dependency exception.** The test's purpose decides its placement, not the instance. A component test may use a per-test isolated instance of a team-controlled engine (for example a database container with no shared state) in place of a double. The exception covers engines only, such as a database or broker; downstream services are always doubled. "Per-test isolated" means each test sees fresh or reset state (for example one instance per suite with transaction rollback between tests, which is faster than one container per test) and nothing is shared across runs, pipelines, or teams. Keep container-backed component tests inside the pre-merge runtime budget. It stays a component test: it is deterministic, team-controlled, and its purpose is component behavior, so it runs pre-merge. Determinism is necessary for the gate but not sufficient: an adapter integration test against the same instance still validates a double, so it stays out-of-band. This exception governs where a component test gets its dependency. It does not move any integration test in-band, and an instance shared across runs, pipelines, or teams, or one that is long-lived or externally owned, never qualifies.

If a "unit test" needs a database URL, a broker, a downstream service, or environment secrets to run, it is mis-typed. A test that checks a double against the real dependency is an integration test wearing a unit test's name. Otherwise re-type it: keep it a unit or component test using doubles, or make it a component test using a per-test isolated instance of an engine the team controls.

---

## Tests Must Live With the Code (out-of-repo testing is an anti-pattern)

A component's tests belong **in the component's repository and pipeline**. When a component has little or no in-repo testing and is instead verified by suites in another repo, a separate QA runner, Postman/Insomnia collections, or manual scripts, that is an **anti-pattern — regardless of how thorough the external coverage is** — because:

- It **cannot gate the component's own merges** — the build can go green while the behavior is broken.
- It is **not versioned with the code** it verifies, so the two drift; a code change and its test change can't move together.
- It is usually **non-deterministic and environment-coupled** (shared environments, real dependencies, human steps), so it could never be a pre-merge gate anyway.
- **Manual scripts are not repeatable** — they're a checklist, not a regression net.

This does not mean the external coverage is worthless — it is the **current specification of intended behavior** and the best available basis for improvement. The move is:

1. **Harvest** the external coverage into an in-repo behavior inventory: each Postman request → an API contract + scenario; each manual step → a behavior to automate; each other-repo test → a behavior to reproduce locally.
2. **Re-express** each behavior as the lowest-layer deterministic in-repo test that covers it (see `component-test-patterns.md`), running in the component's own gate.
3. **Decommission** the external/manual case once its behavior is covered in the gate.

A user should be able to point the assessment at where the external tests live (`--external-tests`); treat that location as source material, not as the destination.

---

## How Component Tests Run Without Configuring Dependencies

The component test is the workhorse of a CD gate. The pattern, consistent across every component type:

1. **Assemble the real component** — the actual handlers, domain logic, and orchestration — in-process.
2. **Replace external systems with in-memory doubles by default:** the database (in-memory repository), the message broker (in-memory bus), downstream services (stubbed adapter), the clock (injected fixed clock), the scheduler. The exception: for an engine the team controls (a database, for example), a per-test isolated instance may be used instead of its double (see the component-test dependency exception).
3. **Drive it through its public interface** — HTTP handlers, the message handler, the job entrypoint, the UI via a real browser with the network stubbed.
4. **Assert on observable outcomes** — status, persisted state, emitted event, rendered output — never on internal call sequences or private methods.

This yields tests that are fast (no shared I/O or network), deterministic (no shared or external systems, controlled clock), and need zero configuration of the surrounding system — while still validating real behavior end to end *within the component boundary*, including how it would interact with its collaborators (verified by contract, made real by integration).

---

## The Adapter Rule (own your boundaries)

Wrap every third-party client (SDK, HTTP client, broker client, DB driver) in **a thin adapter the team owns**, then double the *adapter* in component tests — never mock the third-party SDK directly. The adapter is the seam:

- **Component tests** double the adapter (or a per-test isolated instance; see the component-test dependency exception) → fast, deterministic, no shared dependency.
- **Adapter integration tests** exercise the real adapter against a real container → assert the *adapter's* correctness (it speaks the protocol, builds the right request), not the dependency's behavior.

This keeps the mock surface small, stable, and owned, and localizes every "the real thing changed" failure to one place.

---

## Outside-In First: Baseline Before Refactor

You rarely start from a clean slate. When a component is poorly tested or untested ("legacy" = code without tests, regardless of age), **do not lead with refactoring.** The sequence that protects behavior:

1. **Find the testable seams.** A seam is a place where behavior can be observed or substituted *without editing the code under test* — an HTTP handler, a CLI entrypoint, a message handler, an exported function, an existing injection point (object seams via interfaces/polymorphism; link seams via DI/module substitution). The outermost seam you can drive is usually the best starting point.
2. **Write the best outside-in tests achievable now, without refactoring.** At the outermost reachable seam, write characterization tests that exercise the component as fully as possible and lock in its *current* observable behavior — even if you must tolerate some real dependencies or coarse assertions at first. The goal is a **behavior baseline**, not yet a clean CD gate.
3. **Get the baseline green.** This is the safety net.
4. **Now refactor to improve testability — under green.** Introduce adapters and seams (the Adapter Rule, `testability-patterns.md`), push checks down to deterministic component/unit tests, and tighten assertions. **Never change behavior and structure in the same step** (`legacy-code` skill). The baseline catches regressions the refactor might introduce.
5. **Let the domain guide the target structure.** Use the DDD skills (`domain-driven-design`, `domain-analysis`) to suggest where boundaries, ports, and seams *should* go — so the refactor moves toward a sound domain model, not just toward testability.

So an assessment recommends two things per under-tested component: **(a) the best outside-in test we can write today without touching the code** (immediate baseline), and **(b) the refactor sequence that improves testability afterward**, gated by that baseline. The full procedure lives in the `legacy-code` skill; this is its place in the CD test architecture.

---

## Double Validation (keeping doubles honest)

A double that drifts from reality gives false confidence — the central risk of double-based isolation. Keeping a double honest has two independent jobs: **detect** when reality diverges, and **survive** the divergence when it happens.

### Do not depend on provider cooperation

Consumer-driven contract verification — where the *provider* runs your contract in *their* pipeline and is blocked from deploying a breaking change — only works when teams collaborate closely and use tooling that enforces it. **Assume you do not have that.** Design the strategy for the realistic case:

- The provider can break the contract **without versioning**, at any time, with no notice.
- Their production contract is **assumed broken until proven otherwise** — and you typically discover the break during your *next unrelated deploy*, which then wrongly implicates your change and burns an incident investigating the wrong thing.

So provider-side verification is a *nice-to-have if the provider offers it* — never the mechanism you rely on.

### The defense you own

1. **Contract test** (pre-merge) pins the request the consumer sends and the response shape it depends on, against the adapter double. Blocks the build. This keeps *your* side stable and documents exactly what you assume of the provider.
2. **Scheduled provider-contract verification in a test environment** — *you* run your pinned contract against the provider's real (non-prod) endpoint **on a schedule, out-of-band**, decoupled from your deploy cadence. This is the primary defense: it detects a provider break **when it happens**, not when you next ship, so the break is attributed to the provider and not to your undelivered changes. Owned and run by your team; requires no provider cooperation.
   `/contract-testing` prints the commands for steps 1 and 2. For an OpenAPI file, its [REST profile](https://github.com/bdfinst/agentic-dev-team/blob/main/plugins/dev-team/skills/contract-testing/references/profiles/rest.md) writes the pre-merge tests, and the scheduled check runs the consumer's pinned spec against the provider's non-production endpoint. The [contract test checklist](https://github.com/bdfinst/agentic-dev-team/blob/main/plugins/dev-team/knowledge/contract-test-checklist.md) lists what the suite must cover.
3. **Adapter integration test** (out-of-band, on a schedule — never in-band, regardless of ownership) runs the adapter against a real container of the production engine/broker (matching version + extensions) to confirm the double's protocol assumptions hold — see The Pre-Merge Gate Rule above.
4. **Resilience verified by component tests** (pre-merge) — because you assume the provider *will* break, the consumer must be tested to **survive** it: timeouts enforce, retries/backoff/circuit-breaker behave, malformed or drifted responses are handled per Postel's Law, and the caller gets a documented response with no partial state. Detection (step 2) tells you it broke; resilience keeps you up until it's fixed.

Doubles without steps 2 and 4 are a smell (see `microservice-testing.md` → "Stubs that lie", `test-smells.md` → behavior smells). The classic failure is a hand-written double that the team *assumes* still matches a provider nobody is checking.

---

## Determinism Techniques (minimal tooling)

- **Inject the clock.** Replace system time with a fixed clock in every time-dependent test (`Clock.fixed(...)`). Keep exactly one out-of-band real-clock check to confirm production wiring (catches "tests use UTC, prod uses container local time").
- **Inject randomness.** Same discipline for RNG and ID generation.
- **No sleeps.** Never `sleep` to await; drive time and async deterministically.
- **Real browser, stubbed network (UI).** Run UI component tests in a real engine (Chromium/Firefox/WebKit) with the backend stubbed at the network layer — not an in-memory DOM shim, which trades accuracy for speed and produces false positives on layout/timing.
- **In-memory doubles over heavyweight test infra** for the gate. Containers that check doubles (adapter integration) run off the merge path; pre-merge containers are limited to those The Pre-Merge Gate Rule permits.

---

## Terminology Reconciliation (read this if you also use the Fowler files)

This file uses **MinimumCD vocabulary**, which differs from the Fowler-based `test-pyramid.md` and `microservice-testing.md`:

| Term | MinimumCD (this file) | Fowler (`test-pyramid.md`) |
|------|----------------------|----------------------------|
| **Component test** | Whole component through its public interface, uncontrolled systems doubled, **deterministic, pre-merge** | "Component / Service" — similar intent |
| **Contract test** | Doubles that pin the boundary, **pre-merge**, validated by integration | Consumer-driven contract — same idea |
| **Integration test** | Exercises real deps **specifically to validate the doubles**, typically non-deterministic, **never pre-merge** (out-of-band / scheduled) | Broader: any test of a unit + one real external |
| **Pre-merge gate** | Determinism is necessary; test purpose decides placement | Implicit in "fast tests at the base" |

When advising for a CD pipeline, **prefer this file's framing** — determinism is necessary and test purpose decides placement (see The Pre-Merge Gate Rule). Use the Fowler files for the general layering heuristic and the doubles taxonomy (`test-doubles.md`).

## Boundaries

- "Minimal tooling" means prefer in-memory doubles + a real browser + testcontainers for adapter checks (and, where the gate rule allows, per-test isolated instances) — not a sprawl of test frameworks. Don't recommend heavyweight orchestration (full docker-compose of the system) for the gate; that's exactly the configured-dependency problem this architecture removes.
- These are starting points, not mandates. Real components have details these layers don't capture; drop items that don't apply and add what a component clearly needs.
- This file defines the *architecture*. Per-component specifics (what to double, which failure modes) are in `component-test-patterns.md`.

## The Pyramid Is a Cost Heuristic, Not a Target Shape

The pyramid expresses that tests get more expensive — slower, flakier, longer
feedback — as scope grows. It is not a silhouette to match.

- **Never** produce "current shape vs recommended shape" tables or per-layer
  target counts ("200 unit, 80 contract, 20 E2E"). The pyramid is not a quota.
- The only valid framing is **per-behavior**: "this behavior is verified at
  layer X; the lowest layer that could verify it is Y; here is why X." Justify
  in both directions — a unit/component pick states why a higher layer would be
  redundant; an integration/E2E pick states why a contract or component test
  cannot cover the behavior.
- If a suite shape is genuinely pathological (ice-cream cone, hourglass,
  cupcake — see `test-pyramid.md#anti-patterns`), name the pathology and the
  behaviors it harms. Do not propose a numeric redistribution.

This is the canonical statement of the rule. Agents and skills cite this
section rather than restating it.

## The E2E Justification Gate

E2E tests are non-deterministic and never gate a pre-merge build (see
[The Pre-Merge Gate Rule](#the-pre-merge-gate-rule)). Never recommend an E2E
test "for completeness" or "to round out the pyramid." Before recommending E2E
for any behavior, document that **all four** conditions hold:

1. A **contract test** cannot pin the boundary that catches this behavior.
2. A **component test** with doubles cannot exercise it via the component's
   public interface.
3. A **resilience test** (timeout / retry / circuit-breaker / malformed
   response) cannot cover the failure mode.
4. The behavior is a **critical user journey across multiple real components**
   that cannot be decomposed.

If conditions 1–3 can cover the behavior, recommend that test instead and record
one sentence on why E2E was *not* chosen. If only condition 4 applies, the
recommendation must name the user journey, why contract + component + resilience
together are insufficient, and the pipeline stage (post-deploy smoke, **never**
pre-merge).

This is the canonical statement of the gate. Agents and skills cite this section
rather than restating the four conditions.

### E2E candidate criteria

Apply these only after the gate above holds; they do not restate its four conditions.

**Critical business flow candidate.** It crosses at least two deployables over a real network, queue, or shared store. Failure causes significant harm: lost revenue, lost or corrupted data, a security gap, or a broken must-have journey. Typical gate-passing cases: config and routing between deployables, auth token propagation, async hops with eventual consistency, idempotency across retries between deployables, and data that must stay correct across deployables. Happy path only; never edge cases, error handling, or validation.

**Entangled workflow candidate.** It goes through a dependency that `entangled-workflows.md` identifies. A change on one side can break the other. No existing test exercises both sides together at deployed versions. It asserts the outcome that crosses the dependency (for example, "a row deployable A writes is read correctly by B"). Also report it as a design finding with its decoupling step, and mark it temporary until that step is done.

**Taxonomy.** Each E2E carries exactly one category: async handoff; cross-service data consistency; identity or tenant propagation; deploy and config wiring; third-party sandbox flow.

**Ranking.** Rank all candidates together by impact, then by coverage-gap size. Report at most 10. One E2E that covers both kinds counts once. For each, state what it must not assert because another type owns it. List considered-and-rejected candidates with the reason and the covering test type.

**Placement options.** Acceptance test (only if deterministic, in an ephemeral environment the run provisions and removes); post-deploy smoke test (critical path after each deploy, rollback on failure); scheduled (non-deterministic; informs, never decides delivery); synthetic monitoring (production, on a schedule). Never pre-merge.

See also `test-layer-ownership.md` and `entangled-workflows.md`.
