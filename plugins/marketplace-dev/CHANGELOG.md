# Changelog

## [1.3.2](https://github.com/bdfinst/agentic-dev-team/compare/marketplace-dev-v1.3.1...marketplace-dev-v1.3.2) (2026-12-11)


### Miscellaneous

* **deps:** bump com.fasterxml.jackson.core:jackson-databind ([#2647](https://github.com/bdfinst/agentic-dev-team/issues/2647)) ([a24c8e2](https://github.com/bdfinst/agentic-dev-team/commit/a24c8e27a6e37a5e526695a4ba646af6d01bbe99))

## [1.3.1](https://github.com/bdfinst/agentic-dev-team/compare/marketplace-dev-v1.3.0...marketplace-dev-v1.3.1) (2026-12-03)


### Bug Fixes

* **plugin:** benchmark throttling, setup-review/eval checks, agent write tools ([#2450](https://github.com/bdfinst/agentic-dev-team/issues/2450)) ([5751b89](https://github.com/bdfinst/agentic-dev-team/commit/5751b898a139e6275b9ea503d59ea7cf8b8beaa3))

## [1.3.0](https://github.com/bdfinst/agentic-dev-team/compare/marketplace-dev-v1.2.4...marketplace-dev-v1.3.0) (2026-11-18)


### Features

* **marketplace-dev:** keep model/effort decision log as an ADR 0026 sync surface ([#2316](https://github.com/bdfinst/agentic-dev-team/issues/2316)) ([2fb82eb](https://github.com/bdfinst/agentic-dev-team/commit/2fb82eb97af94760428d58b49d604cc2a26c4ebf))

## [1.2.4](https://github.com/bdfinst/agentic-dev-team/compare/marketplace-dev-v1.2.3...marketplace-dev-v1.2.4) (2026-10-03)


### Documentation

* **style:** apply documentation style rules to user-facing docs ([#2247](https://github.com/bdfinst/agentic-dev-team/issues/2247)) ([b8015dd](https://github.com/bdfinst/agentic-dev-team/commit/b8015ddb07debb2c5975d280b266d45500bbebec))

## [1.2.3](https://github.com/bdfinst/agentic-dev-team/compare/marketplace-dev-v1.2.2...marketplace-dev-v1.2.3) (2026-09-08)


### Bug Fixes

* **dev-team:** address session-review findings [#2103](https://github.com/bdfinst/agentic-dev-team/issues/2103)-[#2111](https://github.com/bdfinst/agentic-dev-team/issues/2111) ([#2116](https://github.com/bdfinst/agentic-dev-team/issues/2116)) ([b6514a7](https://github.com/bdfinst/agentic-dev-team/commit/b6514a7bb6a09747857b7de312145aef8f0f6d4b))
* **docs:** fix 72 broken links/anchors against the assembled site tree ([#2118](https://github.com/bdfinst/agentic-dev-team/issues/2118)) ([#2121](https://github.com/bdfinst/agentic-dev-team/issues/2121)) ([9f5cfa0](https://github.com/bdfinst/agentic-dev-team/commit/9f5cfa0f81e1381175a8c5575a261a517c71154b))


### Documentation

* make CLAUDE.md more concise ([#2117](https://github.com/bdfinst/agentic-dev-team/issues/2117)) ([8958f57](https://github.com/bdfinst/agentic-dev-team/commit/8958f57cef5e9bc9bec66ccd9074401888e4a620))

## [1.2.2](https://github.com/bdfinst/agentic-dev-team/compare/marketplace-dev-v1.2.1...marketplace-dev-v1.2.2) (2026-07-30)


### Documentation

* document TaskCreate/ScheduleWakeup tool contracts + parallel-build git-race guidance ([#1594](https://github.com/bdfinst/agentic-dev-team/issues/1594)) ([35277e9](https://github.com/bdfinst/agentic-dev-team/commit/35277e9c1b1ff8447ba4bfd8a88c175abe3d423f)), closes [#1546](https://github.com/bdfinst/agentic-dev-team/issues/1546) [#1548](https://github.com/bdfinst/agentic-dev-team/issues/1548) [#1571](https://github.com/bdfinst/agentic-dev-team/issues/1571)

## [1.2.1](https://github.com/bdfinst/agentic-dev-team/compare/marketplace-dev-v1.2.0...marketplace-dev-v1.2.1) (2026-07-24)


### Bug Fixes

* resolve 492 pre-existing ruff findings across the repo's Python code ([f71cf7d](https://github.com/bdfinst/agentic-dev-team/commit/f71cf7d7d4cec655925db469c68862abc3d8b9b3))


### Miscellaneous

* lint fix ([7712986](https://github.com/bdfinst/agentic-dev-team/commit/77129868cc31ed28177ca6a1beacaee7474274db))

## [1.2.0](https://github.com/bdfinst/agentic-dev-team/compare/marketplace-dev-v1.1.1...marketplace-dev-v1.2.0) (2026-07-22)


### Features

* add agent-contract validator for frontmatter compliance ([0224d27](https://github.com/bdfinst/agentic-dev-team/commit/0224d274a29e6b54562a6d87359d20cd2ac7469b))
* generate native model/effort frontmatter in agent-create/agent-add/plugin-audit ([640dc21](https://github.com/bdfinst/agentic-dev-team/commit/640dc212e21aee5da98df5a6ec404cba1a019ff0))
* require and assign color: on every agent per the fleet rule ([#1334](https://github.com/bdfinst/agentic-dev-team/issues/1334)) ([677c805](https://github.com/bdfinst/agentic-dev-team/commit/677c805453a25d94150838943bd6b0d93c289a94))
* require skills: preload and memory: project on qualifying agents ([#1335](https://github.com/bdfinst/agentic-dev-team/issues/1335)) ([e256120](https://github.com/bdfinst/agentic-dev-team/commit/e256120a0dd6b25f6de48c81ded5f454540d4d62))


### Documentation

* generate the MkDocs nav from the docs tree via awesome-pages ([70319b3](https://github.com/bdfinst/agentic-dev-team/commit/70319b3c176f9d9a67fa3e090aa15568f27ba3c9)), closes [#1280](https://github.com/bdfinst/agentic-dev-team/issues/1280)


### Miscellaneous

* move non-contract keys (cites, scope, enforcement) out of agent frontmatter into the body ([dc9ea06](https://github.com/bdfinst/agentic-dev-team/commit/dc9ea066a322c33988815e90b799821f8322d567)), closes [#1333](https://github.com/bdfinst/agentic-dev-team/issues/1333)

## [1.1.1](https://github.com/bdfinst/agentic-dev-team/compare/marketplace-dev-v1.1.0...marketplace-dev-v1.1.1) (2026-07-20)


### Documentation

* sync marketplace-dev docs to code and refresh builder/cloud guides ([a6c61fc](https://github.com/bdfinst/agentic-dev-team/commit/a6c61fc5be083450746ad253ab4097f87bada517))

## [1.1.0](https://github.com/bdfinst/agentic-dev-team/compare/marketplace-dev-v1.0.0...marketplace-dev-v1.1.0) (2026-07-08)


### Features

* implement open issues batch (autoship, co-evolution, nav, audit) ([c57c533](https://github.com/bdfinst/agentic-dev-team/commit/c57c5332a8ede2689aef1d1460e2ee34f38aee2b)), closes [#1065](https://github.com/bdfinst/agentic-dev-team/issues/1065) [#1066](https://github.com/bdfinst/agentic-dev-team/issues/1066) [#1067](https://github.com/bdfinst/agentic-dev-team/issues/1067) [#1068](https://github.com/bdfinst/agentic-dev-team/issues/1068) [#1069](https://github.com/bdfinst/agentic-dev-team/issues/1069) [#1070](https://github.com/bdfinst/agentic-dev-team/issues/1070) [#1071](https://github.com/bdfinst/agentic-dev-team/issues/1071)


### Documentation

* documentation overhaul for all three plugins ([d2e5caf](https://github.com/bdfinst/agentic-dev-team/commit/d2e5cafe0789ae39c9bb5a3393bd933d3c04da01))

## [1.0.0](https://github.com/bdfinst/agentic-dev-team/compare/marketplace-dev-v0.1.0...marketplace-dev-v1.0.0) (2026-06-26)


### ⚠ BREAKING CHANGES

* the agent-create, agent-skill-authoring, agent-add, agent-remove, and add-plugin skills are removed from dev-team (hard cut) and now live in marketplace-dev. dev-team registry, CLAUDE.md, docs, orchestrator, tech-writer, and knowledge index updated accordingly. The agent-create effort test is repointed to the migrated skills. agent-audit remains in dev-team.

### Features

* add marketplace-dev plugin and migrate plugin-authoring skills from dev-team ([#464](https://github.com/bdfinst/agentic-dev-team/issues/464)) ([770e386](https://github.com/bdfinst/agentic-dev-team/commit/770e386270617517074dc6e06e16bf80d7336f64))


### Code Refactoring

* **agents:** orchestration cluster has no remaining sweep work (12c) ([a7c3211](https://github.com/bdfinst/agentic-dev-team/commit/a7c321173bdc967dd56d53d4f867cef262c53726))
