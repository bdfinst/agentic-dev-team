# Changelog

## [16.4.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v16.3.0...dev-team-v16.4.0) (2026-12-25)


### Features

* **web-prototype:** add the prototype worktree script ([#2661](https://github.com/bdfinst/agentic-dev-team/issues/2661)) ([423e4ef](https://github.com/bdfinst/agentic-dev-team/commit/423e4ef6b3eda9d06f7c00768e0ea60dfc2a5602))


### Documentation

* require ASD-STE100 Simplified Technical English in docs and responses ([#2741](https://github.com/bdfinst/agentic-dev-team/issues/2741)) ([58a395d](https://github.com/bdfinst/agentic-dev-team/commit/58a395d925604777c8a525284642495e8c1b894f))

## [16.3.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v16.2.0...dev-team-v16.3.0) (2026-12-19)


### Features

* **vet:** add checklist items and a recall fixture for the issue 2716 misses ([#2719](https://github.com/bdfinst/agentic-dev-team/issues/2719)) ([654ec8f](https://github.com/bdfinst/agentic-dev-team/commit/654ec8fe62864b6b04d8aa7a255ecb260567a3cb))
* **web-prototype:** add the prototype inventory script ([#2659](https://github.com/bdfinst/agentic-dev-team/issues/2659)) ([874962f](https://github.com/bdfinst/agentic-dev-team/commit/874962fa162616a9b58c04d5fe700364cc496b45))


### Bug Fixes

* **hooks:** read the dispatch prompt past leading attachment rows ([#2725](https://github.com/bdfinst/agentic-dev-team/issues/2725)) ([81258fc](https://github.com/bdfinst/agentic-dev-team/commit/81258fc206ddbaac38fe6243739e4071a3aac0e6))

## [16.2.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v16.1.0...dev-team-v16.2.0) (2026-12-15)


### Features

* **evals:** run the tier-escalation benchmark and decide the default ([#2690](https://github.com/bdfinst/agentic-dev-team/issues/2690)) ([90c1069](https://github.com/bdfinst/agentic-dev-team/commit/90c10696b10ac532a92052d89a2dad06e01ff85c))
* **tiers:** escalate model tiers on deterministic signals ([#2682](https://github.com/bdfinst/agentic-dev-team/issues/2682)) ([dac4ce4](https://github.com/bdfinst/agentic-dev-team/commit/dac4ce47c1e31c43d9dcccfa207601e952f214d0))
* **vet:** compare vet with code-review in lens validation and on real work, and let /vet gate PRs ([#2714](https://github.com/bdfinst/agentic-dev-team/issues/2714)) ([b55c93f](https://github.com/bdfinst/agentic-dev-team/commit/b55c93f898911900ace1767223e1e064448f21db))

## [16.1.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v16.0.0...dev-team-v16.1.0) (2026-12-11)


### Features

* **code-review:** harden the PR review gate and share its evidence check ([#2637](https://github.com/bdfinst/agentic-dev-team/issues/2637)) ([c6b5ba3](https://github.com/bdfinst/agentic-dev-team/commit/c6b5ba32e5dc21b3ddb8b1a44c7be09dde548ef8))
* **contract-testing:** REST contract testing that follows Postel's law ([#2662](https://github.com/bdfinst/agentic-dev-team/issues/2662)) ([f9d7670](https://github.com/bdfinst/agentic-dev-team/commit/f9d7670d18e89453cede57734f9f601df64ac5bc))
* **evals:** lens-validation harness, decision rule, approvals and corpus gate ([#2625](https://github.com/bdfinst/agentic-dev-team/issues/2625)) ([f4a3f09](https://github.com/bdfinst/agentic-dev-team/commit/f4a3f090552641b5b97d9fce2451edbaf55283e5))
* **hooks:** add a push guard that keeps web-prototype branches local ([#2596](https://github.com/bdfinst/agentic-dev-team/issues/2596)) ([2f9a31d](https://github.com/bdfinst/agentic-dev-team/commit/2f9a31dd778371fd114b0d09031997c596928171))
* **hooks:** exempt dependency-only PRs from the pre-PR review gate ([#2658](https://github.com/bdfinst/agentic-dev-team/issues/2658)) ([6b1ae14](https://github.com/bdfinst/agentic-dev-team/commit/6b1ae14cc2283e90e3f8acb07e60e9156c0f7aed))
* **web-prototype:** add the dev-server script for worktree prototypes ([#2599](https://github.com/bdfinst/agentic-dev-team/issues/2599)) ([137829a](https://github.com/bdfinst/agentic-dev-team/commit/137829a576fa439d4b7c1abb6d9b6a373aa84ad8))


### Bug Fixes

* **code-review:** require the computed lens roster at the PR gate ([#2617](https://github.com/bdfinst/agentic-dev-team/issues/2617)) ([e807050](https://github.com/bdfinst/agentic-dev-team/commit/e8070501bd33677f573ea145ee6808de1bde2741))
* **deps:** resolve Dependabot alerts in lockfiles and fixture manifests ([#2646](https://github.com/bdfinst/agentic-dev-team/issues/2646)) ([7b8afc1](https://github.com/bdfinst/agentic-dev-team/commit/7b8afc155b8fb8429d3f1ddfc2138de3d9c7d763))


### Code Refactoring

* **evals:** one module owns the live gate's pair key, plan shape and error record ([#2641](https://github.com/bdfinst/agentic-dev-team/issues/2641)) ([6aa8ca0](https://github.com/bdfinst/agentic-dev-team/commit/6aa8ca09b6aba34d04a7d44f1d7f07cf648138e3))


### Performance Improvements

* **ci:** cut the test suite's CI wall-clock time ([#2660](https://github.com/bdfinst/agentic-dev-team/issues/2660)) ([8bac994](https://github.com/bdfinst/agentic-dev-team/commit/8bac9948a92c4f609eae65646b35baa824300cd9))


### Documentation

* **agents:** never test a third-party tool, single-sourced ([#2663](https://github.com/bdfinst/agentic-dev-team/issues/2663)) ([00d5888](https://github.com/bdfinst/agentic-dev-team/commit/00d5888d7b3d9e04b1380a8a5ceb968ce01042bd))


### Miscellaneous

* **deps-dev:** bump the npm_and_yarn group across 3 directories with 1 update ([#2655](https://github.com/bdfinst/agentic-dev-team/issues/2655)) ([a611a63](https://github.com/bdfinst/agentic-dev-team/commit/a611a63a64afc652bf1037da88ffb48b1deb59e0))
* **deps:** bump com.fasterxml.jackson.core:jackson-databind ([#2647](https://github.com/bdfinst/agentic-dev-team/issues/2647)) ([a24c8e2](https://github.com/bdfinst/agentic-dev-team/commit/a24c8e27a6e37a5e526695a4ba646af6d01bbe99))
* **deps:** bump the npm_and_yarn group across 8 directories with 10 updates ([#2654](https://github.com/bdfinst/agentic-dev-team/issues/2654)) ([67494ee](https://github.com/bdfinst/agentic-dev-team/commit/67494ee794d4adec59062e8797645f41325f6040))

## [16.0.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v15.2.0...dev-team-v16.0.0) (2026-12-09)


### ⚠ BREAKING CHANGES

* **mutation:** mutmut 2.x is no longer supported, and the kill loop's --test-command option is removed.

### Features

* **code-review:** add --deep refute pass with a finding-verifier agent ([#2601](https://github.com/bdfinst/agentic-dev-team/issues/2601)) ([2f70786](https://github.com/bdfinst/agentic-dev-team/commit/2f7078626474febdfeb11f5b5ae930a984aecd25))
* **code-review:** add a --deep gap sweep verified by the refute pass ([#2605](https://github.com/bdfinst/agentic-dev-team/issues/2605)) ([ba5eab5](https://github.com/bdfinst/agentic-dev-team/commit/ba5eab5b7629eda103e9e5bc512cec8e081f74ce))
* **code-review:** add change_focus.py listing removed hunks and changed-symbol call sites ([#2594](https://github.com/bdfinst/agentic-dev-team/issues/2594)) ([09c4293](https://github.com/bdfinst/agentic-dev-team/commit/09c4293a6ad7b2b0988d95eb8327573c92c4dfef))
* **code-review:** bring the branch up to date before review ([#2586](https://github.com/bdfinst/agentic-dev-team/issues/2586)) ([fa7ff3e](https://github.com/bdfinst/agentic-dev-team/commit/fa7ff3efa5317c77907731fd576efe3587def6ea))
* **code-review:** pass the focus list to correctness-review behind DEV_TEAM_REVIEW_FOCUS ([#2598](https://github.com/bdfinst/agentic-dev-team/issues/2598)) ([8ad3f04](https://github.com/bdfinst/agentic-dev-team/commit/8ad3f0473e5e35256ce74dc5b99f9156e868805f))
* **contract-testing:** add Microcks contract-testing skill ([#2604](https://github.com/bdfinst/agentic-dev-team/issues/2604)) ([a6d090e](https://github.com/bdfinst/agentic-dev-team/commit/a6d090ed2571d0db43f6b140675d5e53b49efea3))
* **evals:** re-run model and effort tiers for the spec and plan reviewers ([#2575](https://github.com/bdfinst/agentic-dev-team/issues/2575)) ([c6f4d27](https://github.com/bdfinst/agentic-dev-team/commit/c6f4d27e2b1c2f1176aa893f077408192889ff46))
* **mutation:** require mutmut 3 ([#2587](https://github.com/bdfinst/agentic-dev-team/issues/2587)) ([0686053](https://github.com/bdfinst/agentic-dev-team/commit/0686053cd675219ac7cbe6bf684d876211c0d9b3))


### Bug Fixes

* **hooks:** strip process wrappers so they cannot hide a command from deny rules ([#2572](https://github.com/bdfinst/agentic-dev-team/issues/2572)) ([69974a8](https://github.com/bdfinst/agentic-dev-team/commit/69974a8c97598edc3db84d4d1b91db1466b8e244))
* **test-review:** mask Python # comments in test_review_mechanics ([#2603](https://github.com/bdfinst/agentic-dev-team/issues/2603)) ([49e394f](https://github.com/bdfinst/agentic-dev-team/commit/49e394fc2481a7163034fd4cd556b78b52a70381))


### Documentation

* **code-review:** document every option with its default and when to use it ([#2606](https://github.com/bdfinst/agentic-dev-team/issues/2606)) ([4e16290](https://github.com/bdfinst/agentic-dev-team/commit/4e16290737c3748f5342775c15d05d8f6dbbe782))

## [15.2.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v15.1.0...dev-team-v15.2.0) (2026-12-06)


### Features

* **system-test-design:** accept per-test Go coverprofile reports ([#2552](https://github.com/bdfinst/agentic-dev-team/issues/2552)) ([8093856](https://github.com/bdfinst/agentic-dev-team/commit/809385623bbb16be759d204db86596b37ec8543a))


### Bug Fixes

* **code-review:** call dev-team:code-review by its qualified name in the PR gate ([#2547](https://github.com/bdfinst/agentic-dev-team/issues/2547)) ([c60e1c0](https://github.com/bdfinst/agentic-dev-team/commit/c60e1c0d2aeeddd189c637bec082d5182ab1690f))
* **hooks:** close Bash regulator parser bypasses ([#2554](https://github.com/bdfinst/agentic-dev-team/issues/2554)) ([bf9de35](https://github.com/bdfinst/agentic-dev-team/commit/bf9de35839e38de1879811b65b750b143cc6295d))

## [15.1.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v15.0.0...dev-team-v15.1.0) (2026-12-05)


### Features

* **refine-spec:** add the work-directory contract ([#2501](https://github.com/bdfinst/agentic-dev-team/issues/2501)) ([69f1b2f](https://github.com/bdfinst/agentic-dev-team/commit/69f1b2f2ad84b17a4652791058cc199b582e9d2e))
* **refine-spec:** classify and load spec inputs ([#2514](https://github.com/bdfinst/agentic-dev-team/issues/2514)) ([2779012](https://github.com/bdfinst/agentic-dev-team/commit/277901261917a0b1646e41abd82bd0422f9ed5ad))
* **refine-spec:** compose panelist prompts and compare worktree snapshots ([#2513](https://github.com/bdfinst/agentic-dev-team/issues/2513)) ([59676a6](https://github.com/bdfinst/agentic-dev-team/commit/59676a649415ae920183e6ae02f42a4e0f4c984b))
* **refine-spec:** review a spec with the acceptance critic ([#2516](https://github.com/bdfinst/agentic-dev-team/issues/2516)) ([2aaa12b](https://github.com/bdfinst/agentic-dev-team/commit/2aaa12be716ebd6dc3013d0c58058bf7c198ef99))
* **refine-spec:** run the full adversarial panel ([#2518](https://github.com/bdfinst/agentic-dev-team/issues/2518)) ([080a57c](https://github.com/bdfinst/agentic-dev-team/commit/080a57c13a55bbcd238c95d52314695715864556))
* **refine-spec:** verify findings and render the report ([#2515](https://github.com/bdfinst/agentic-dev-team/issues/2515)) ([b2007c7](https://github.com/bdfinst/agentic-dev-team/commit/b2007c77cd0c2552e14df9940e8f1fcefb92a164))
* **refine-spec:** verify repo citations, merges, and gherkin-critic findings ([#2517](https://github.com/bdfinst/agentic-dev-team/issues/2517)) ([486e50c](https://github.com/bdfinst/agentic-dev-team/commit/486e50cfce6b70e0dd28990041c87b6e8029c58e))


### Bug Fixes

* **evals:** report missing agent output as a harness error ([#2479](https://github.com/bdfinst/agentic-dev-team/issues/2479)) ([becbbef](https://github.com/bdfinst/agentic-dev-team/commit/becbbef820d6fb49273e71f6052483933b75aa19))
* **evals:** stage fixtures under opaque names so the name cannot reveal the verdict ([#2478](https://github.com/bdfinst/agentic-dev-team/issues/2478)) ([e00b729](https://github.com/bdfinst/agentic-dev-team/commit/e00b72942b531fa6063189412db89c2189185e55))


### Documentation

* correct hook payload contract and dedupe fleet counts ([#2475](https://github.com/bdfinst/agentic-dev-team/issues/2475)) ([6c44f7a](https://github.com/bdfinst/agentic-dev-team/commit/6c44f7a8b8192c81c6ddb9262d078f2dd4e22e40))

## [15.0.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v14.6.0...dev-team-v15.0.0) (2026-12-03)


### ⚠ BREAKING CHANGES

* /autoship and the autoship:* label workflow are removed. Run /ship per issue instead.

### Features

* **hooks:** record and show hook failures ([#2439](https://github.com/bdfinst/agentic-dev-team/issues/2439)) ([395d412](https://github.com/bdfinst/agentic-dev-team/commit/395d412a01d60dab55f45430d439497621cd48e2))
* **lint:** flag blocking hooks that never write a reason to stderr ([#2457](https://github.com/bdfinst/agentic-dev-team/issues/2457)) ([c4db071](https://github.com/bdfinst/agentic-dev-team/commit/c4db07118a8b5e70bdbe8dabf2beff2e88423a1c))
* remove the autoship workflow ([#2452](https://github.com/bdfinst/agentic-dev-team/issues/2452)) ([dc7be95](https://github.com/bdfinst/agentic-dev-team/commit/dc7be95b6b61d87b840be43470390544c7efb3c4))


### Bug Fixes

* **hooks:** deliver or delete unseen hook warnings ([#2438](https://github.com/bdfinst/agentic-dev-team/issues/2438)) ([dece5d6](https://github.com/bdfinst/agentic-dev-team/commit/dece5d6d849699322bdc0bb3d98530509ee714cd))
* **hooks:** fix subagent guard transcript, post_format registration, skill context, payload keys ([#2445](https://github.com/bdfinst/agentic-dev-team/issues/2445)) ([c1e8f83](https://github.com/bdfinst/agentic-dev-team/commit/c1e8f837c9df003a87f1bdc1bff39610fac2a61e))
* **hooks:** send block reasons to the model ([#2433](https://github.com/bdfinst/agentic-dev-team/issues/2433)) ([d13ce47](https://github.com/bdfinst/agentic-dev-team/commit/d13ce476088e31a06d8c6d29d58fef6499ff1e81))
* **hooks:** stop pre_tool_guard blocking ordinary files and match warn_paths on absolute paths ([#2449](https://github.com/bdfinst/agentic-dev-team/issues/2449)) ([bbd4ca9](https://github.com/bdfinst/agentic-dev-team/commit/bbd4ca946aeb3b3de8a2d901ae055de54200625b))
* **plugin:** benchmark throttling, setup-review/eval checks, agent write tools ([#2450](https://github.com/bdfinst/agentic-dev-team/issues/2450)) ([5751b89](https://github.com/bdfinst/agentic-dev-team/commit/5751b898a139e6275b9ea503d59ea7cf8b8beaa3))
* **plugin:** close remaining [#2421](https://github.com/bdfinst/agentic-dev-team/issues/2421) defects ([#2456](https://github.com/bdfinst/agentic-dev-team/issues/2456)) ([5ee8b1f](https://github.com/bdfinst/agentic-dev-team/commit/5ee8b1f49afaf3185c6735f258187f83ec75c025))
* **plugin:** shorten skill descriptions, fix CLAUDE.md load claim and doc drift ([#2448](https://github.com/bdfinst/agentic-dev-team/issues/2448)) ([4f0c61a](https://github.com/bdfinst/agentic-dev-team/commit/4f0c61a39b5b84eaee886a41af354dd2b4b807ef))
* **skills:** link plan and assessment issues as native sub-issues ([#2451](https://github.com/bdfinst/agentic-dev-team/issues/2451)) ([68c1cbe](https://github.com/bdfinst/agentic-dev-team/commit/68c1cbe7ea46c4f25398b3b62babbc91a9cbc1fe))
* **skills:** make competitive-analysis report filename unique per target ([#2458](https://github.com/bdfinst/agentic-dev-team/issues/2458)) ([4b109c1](https://github.com/bdfinst/agentic-dev-team/commit/4b109c13a64df792415a073668c0af55b7aededf)), closes [#2394](https://github.com/bdfinst/agentic-dev-team/issues/2394)
* **skills:** stop gitignored commit, tree-wide checkpoint, lost assumptions, default-branch commits ([#2446](https://github.com/bdfinst/agentic-dev-team/issues/2446)) ([d1fb6ad](https://github.com/bdfinst/agentic-dev-team/commit/d1fb6ad4fc97a8375d5a9b2c30a24a7585187956))


### Documentation

* state what destructive_guard blocks ([#2437](https://github.com/bdfinst/agentic-dev-team/issues/2437)) ([c630ab9](https://github.com/bdfinst/agentic-dev-team/commit/c630ab961a43451e50f4af6cbf8f2b001c6e0228))


### Miscellaneous

* **hooks:** probe command filters and register none ([#2436](https://github.com/bdfinst/agentic-dev-team/issues/2436)) ([eb92682](https://github.com/bdfinst/agentic-dev-team/commit/eb92682932275709c4181337952127d01911fe5e))

## [14.6.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v14.5.0...dev-team-v14.6.0) (2026-11-26)


### Features

* **lint:** convert agent-inferred checks into deterministic lint rules ([#2422](https://github.com/bdfinst/agentic-dev-team/issues/2422)) ([e6b90ec](https://github.com/bdfinst/agentic-dev-team/commit/e6b90ec9a5f184af5a80dcac5737da62e94610f3))
* **spec:** lights-on competitive-analysis follow-ups ([#2424](https://github.com/bdfinst/agentic-dev-team/issues/2424)) ([299f721](https://github.com/bdfinst/agentic-dev-team/commit/299f7213214201add092d4fc30a5845d741ac869))

## [14.5.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v14.4.1...dev-team-v14.5.0) (2026-11-20)


### Features

* **test-design:** include cd-test-architecture; assess provider-side contracts ([#2373](https://github.com/bdfinst/agentic-dev-team/issues/2373)) ([248ce2c](https://github.com/bdfinst/agentic-dev-team/commit/248ce2c6c5081b57f580e37b5416b0c13384b468))

## [14.4.1](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v14.4.0...dev-team-v14.4.1) (2026-11-20)


### Performance Improvements

* **system-test-design:** read each coverage report once in coverage_evidence_detect ([#2369](https://github.com/bdfinst/agentic-dev-team/issues/2369)) ([1c2a0d1](https://github.com/bdfinst/agentic-dev-team/commit/1c2a0d1fe115a7d02b7e1c59824bb2430168bb08))

## [14.4.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v14.3.0...dev-team-v14.4.0) (2026-11-20)


### Features

* **agents:** add four layer smells to test-smell-review ([#2348](https://github.com/bdfinst/agentic-dev-team/issues/2348)) ([29e7432](https://github.com/bdfinst/agentic-dev-team/commit/29e743285e6a6c789d5ae80f0a3766d47eef440f))
* **evals:** add skill-report fixture format and count-target grader ([#2350](https://github.com/bdfinst/agentic-dev-team/issues/2350)) ([cdaa01d](https://github.com/bdfinst/agentic-dev-team/commit/cdaa01d26eff185d134ec402a9848e72c1efe492))
* **evals:** add system-test-design and test-health skill-report fixtures ([#2352](https://github.com/bdfinst/agentic-dev-team/issues/2352)) ([e38f514](https://github.com/bdfinst/agentic-dev-team/commit/e38f514d1474f060ff1c47a78b1599864875dde4))
* **evals:** recognise the mutmut 3 stats file and treat it as reach-only evidence ([#2366](https://github.com/bdfinst/agentic-dev-team/issues/2366)) ([fb385b4](https://github.com/bdfinst/agentic-dev-team/commit/fb385b4522c4b44966bba9fa51eef99c75b242fe))
* **knowledge:** add entangled-workflows and test-layer-ownership knowledge ([#2347](https://github.com/bdfinst/agentic-dev-team/issues/2347)) ([96aef74](https://github.com/bdfinst/agentic-dev-team/commit/96aef7470e79e41a9252f66fce0257e34709f261))
* **skills:** add system-test-design skill with argument validator and evidence detector ([#2351](https://github.com/bdfinst/agentic-dev-team/issues/2351)) ([bb0fe84](https://github.com/bdfinst/agentic-dev-team/commit/bb0fe8472b13ed862d306198b4344389a73f87ea))
* **skills:** wire system-test-design into test-health, test-design, advisor, and qa-engineer ([#2353](https://github.com/bdfinst/agentic-dev-team/issues/2353)) ([337e4ce](https://github.com/bdfinst/agentic-dev-team/commit/337e4ce093152a1b45cdfb2350d4b3d7c8ebb711))
* **system-test-design:** accept per-test JaCoCo and JS lcov/V8 coverage ([#2368](https://github.com/bdfinst/agentic-dev-team/issues/2368)) ([9fe19ab](https://github.com/bdfinst/agentic-dev-team/commit/9fe19ab7788109594f8edf8260c1eff91c282de4))


### Bug Fixes

* **agents:** stop test-smell-review flagging a stubbed non-loopback host ([#2365](https://github.com/bdfinst/agentic-dev-team/issues/2365)) ([0cc4b8d](https://github.com/bdfinst/agentic-dev-team/commit/0cc4b8d9eafce2f81f819ca0b99cb87622c82c32))
* **evals:** grade the smell field and issues only, and report layer smells as warnings ([#2363](https://github.com/bdfinst/agentic-dev-team/issues/2363)) ([6903a3a](https://github.com/bdfinst/agentic-dev-team/commit/6903a3aabe0a56d750ed861cc4775ee61783bd1c))
* **knowledge:** allow per-test isolated team-controlled container in-band ([#2345](https://github.com/bdfinst/agentic-dev-team/issues/2345)) ([b2bb568](https://github.com/bdfinst/agentic-dev-team/commit/b2bb5688ad976d08a9663d3b23cd33ade1d9064a))


### Code Refactoring

* **skills:** trim cd-test-architecture to 179 lines via a build-vs-document reference ([#2349](https://github.com/bdfinst/agentic-dev-team/issues/2349)) ([331a319](https://github.com/bdfinst/agentic-dev-team/commit/331a319160287006e618c6e43befbd3c2b9958eb))

## [14.3.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v14.2.1...dev-team-v14.3.0) (2026-11-18)


### Features

* **evals:** accept keyword alternatives in mustMention ([#2339](https://github.com/bdfinst/agentic-dev-team/issues/2339)) ([aa97b31](https://github.com/bdfinst/agentic-dev-team/commit/aa97b316d1bbb1996b3dee7c26a1316dd79338d4))
* **evals:** give every review agent hard and clean fixtures ([#2323](https://github.com/bdfinst/agentic-dev-team/issues/2323)) ([5f4251c](https://github.com/bdfinst/agentic-dev-team/commit/5f4251c53a988963ad4b353248375bf65dbd9b08))
* **evals:** record the fixture re-runs and repair the fixtures they still failed ([#2333](https://github.com/bdfinst/agentic-dev-team/issues/2333)) ([9c22d9a](https://github.com/bdfinst/agentic-dev-team/commit/9c22d9a98d7959b62d52315397e3e1a233fb64a3))
* **evals:** repair weak model-effort fixtures and the angular skip clause ([#2331](https://github.com/bdfinst/agentic-dev-team/issues/2331)) ([6db6139](https://github.com/bdfinst/agentic-dev-team/commit/6db6139b65a1020c8da768f74376e3ba8b496b1f))
* **marketplace-dev:** keep model/effort decision log as an ADR 0026 sync surface ([#2316](https://github.com/bdfinst/agentic-dev-team/issues/2316)) ([2fb82eb](https://github.com/bdfinst/agentic-dev-team/commit/2fb82eb97af94760428d58b49d604cc2a26c4ebf))
* **metrics:** add session id to consult and checkpoint-abort rows ([#2317](https://github.com/bdfinst/agentic-dev-team/issues/2317)) ([5cd276e](https://github.com/bdfinst/agentic-dev-team/commit/5cd276e8256d909ebad9bc3913577eb6196760e6))
* **metrics:** persist review report size per round ([#2321](https://github.com/bdfinst/agentic-dev-team/issues/2321)) ([f545097](https://github.com/bdfinst/agentic-dev-team/commit/f545097b07136127d40e322678281bf09e200d08))
* **metrics:** record tiered-finding expansions (expand-rate) ([#2319](https://github.com/bdfinst/agentic-dev-team/issues/2319)) ([2f86151](https://github.com/bdfinst/agentic-dev-team/commit/2f8615121413c318fdcb14291cf9ec3bdd8bdcc0))


### Bug Fixes

* **evals:** repair weak model-effort fixtures and the js-fp-review severity rule ([#2337](https://github.com/bdfinst/agentic-dev-team/issues/2337)) ([2512755](https://github.com/bdfinst/agentic-dev-team/commit/2512755354c399aa62ca0aa274a0af197352964c))
* **hooks:** stop SessionStart nudges re-firing on compaction ([#2318](https://github.com/bdfinst/agentic-dev-team/issues/2318)) ([cca024b](https://github.com/bdfinst/agentic-dev-team/commit/cca024b9e7aac5b8676a04efa76f6f8dd75b7a92))


### Miscellaneous

* **agents:** apply haiku stress-batch model/effort verdicts ([#2328](https://github.com/bdfinst/agentic-dev-team/issues/2328)) ([b76df0b](https://github.com/bdfinst/agentic-dev-team/commit/b76df0bf4167ce0995fdb28247f9d450cb8226d2))
* **agents:** apply opus stress-batch verdicts and recalibrate the cost estimate ([#2330](https://github.com/bdfinst/agentic-dev-team/issues/2330)) ([c8c286a](https://github.com/bdfinst/agentic-dev-team/commit/c8c286aa97bb8fd4b099102ff1d02f4fd1ebd3bb))
* **agents:** apply sonnet stress-batch verdicts and recalibrate the cost estimate ([#2329](https://github.com/bdfinst/agentic-dev-team/issues/2329)) ([54f4fec](https://github.com/bdfinst/agentic-dev-team/commit/54f4fec9f69acf4e5ecb3a08f145387dc0b32b73))

## [14.2.1](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v14.2.0...dev-team-v14.2.1) (2026-11-14)


### Bug Fixes

* relocate verify-log.jsonl under .claude/metrics/ ([#2301](https://github.com/bdfinst/agentic-dev-team/issues/2301)) ([5752593](https://github.com/bdfinst/agentic-dev-team/commit/575259370065e460704e263d6115902c56aad1d5))
* **scripts:** fail fast when stdin never reaches EOF ([#2312](https://github.com/bdfinst/agentic-dev-team/issues/2312)) ([3512bb3](https://github.com/bdfinst/agentic-dev-team/commit/3512bb39b25bb7fbe757de2b790f2bc247d13564))
* **scripts:** guard ten more stdin readers against non-EOF stdin ([#2314](https://github.com/bdfinst/agentic-dev-team/issues/2314)) ([f8b3506](https://github.com/bdfinst/agentic-dev-team/commit/f8b3506d775240913fc286de2fab50e3d08cb3e5))
* **sql-review:** placeholder table names and column-less INSERT ... SELECT ([#2310](https://github.com/bdfinst/agentic-dev-team/issues/2310)) ([891c364](https://github.com/bdfinst/agentic-dev-team/commit/891c364494882daad6d84885dbad140847db3a28))

## [14.2.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v14.1.0...dev-team-v14.2.0) (2026-11-06)


### Features

* **sql-review:** correctness-trap and index-defeating rules ([#2292](https://github.com/bdfinst/agentic-dev-team/issues/2292)) ([ecd9cda](https://github.com/bdfinst/agentic-dev-team/commit/ecd9cdab9d3201e0afbc4acb8ef7e3ff8b9598b3))
* **sql-review:** detect SQL embedded in application source ([#2293](https://github.com/bdfinst/agentic-dev-team/issues/2293)) ([2738d2d](https://github.com/bdfinst/agentic-dev-team/commit/2738d2dca19ee2678bb3b00bec1403fe351fcb0f))
* **sql-review:** dialect inference, unsafe DDL, and dialect rules ([#2291](https://github.com/bdfinst/agentic-dev-team/issues/2291)) ([0d22695](https://github.com/bdfinst/agentic-dev-team/commit/0d22695e0e96b493e52cee7eea8d315913cafa37))
* **sql-review:** positional-INSERT detection end to end through /code-review ([#2288](https://github.com/bdfinst/agentic-dev-team/issues/2288)) ([3bb1770](https://github.com/bdfinst/agentic-dev-team/commit/3bb17706945eca7b190541d304b52db464932911))
* **sql-review:** remaining schema-coupling rules ([#2290](https://github.com/bdfinst/agentic-dev-team/issues/2290)) ([194313c](https://github.com/bdfinst/agentic-dev-team/commit/194313c12b3621660ca32533f50e2a4676f56ac3))


### Bug Fixes

* **sql-review:** harden DDL rules and dialect inference ([#2294](https://github.com/bdfinst/agentic-dev-team/issues/2294)) ([33f273e](https://github.com/bdfinst/agentic-dev-team/commit/33f273e7b92f915e3580e2e94dd4c7ea6d507d24))
* **sql-review:** schema rules end at statement boundaries ([#2295](https://github.com/bdfinst/agentic-dev-team/issues/2295)) ([75d12c2](https://github.com/bdfinst/agentic-dev-team/commit/75d12c22070d8ab9272fe35ddfb3f66a675c73fa))
* **sql-review:** type names, assignments, and T-SQL forms in correctness and index rules ([#2296](https://github.com/bdfinst/agentic-dev-team/issues/2296)) ([cdefb30](https://github.com/bdfinst/agentic-dev-team/commit/cdefb30ae7c32016ab5290253a1d77558365254b))

## [14.1.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v14.0.1...dev-team-v14.1.0) (2026-11-06)


### Features

* **build:** source-blind acceptance examiner for /build Step 7.6 ([#2276](https://github.com/bdfinst/agentic-dev-team/issues/2276)) ([07b5a39](https://github.com/bdfinst/agentic-dev-team/commit/07b5a39769383b0d747214c6f83cb67b1f1c0a3c))
* **build:** speculative dispatch of N candidates for complex steps ([#2279](https://github.com/bdfinst/agentic-dev-team/issues/2279)) ([35f45af](https://github.com/bdfinst/agentic-dev-team/commit/35f45afa76729ad1e02478b9291e42587cb6d898))
* **feature-record:** validate the spec-to-plan-to-build record ([#2281](https://github.com/bdfinst/agentic-dev-team/issues/2281)) ([29dd35f](https://github.com/bdfinst/agentic-dev-team/commit/29dd35fa772502190ffdcc52775565cb1a8deaf6))
* **lane:** identity-checked lane open/compose/integrate ([#2280](https://github.com/bdfinst/agentic-dev-team/issues/2280)) ([2ab5a4b](https://github.com/bdfinst/agentic-dev-team/commit/2ab5a4bac0341524926b91a0b2242bc67be8c255))
* **plan:** require a Still-passes-if falsifier per acceptance scenario ([#2277](https://github.com/bdfinst/agentic-dev-team/issues/2277)) ([e0dd820](https://github.com/bdfinst/agentic-dev-team/commit/e0dd82075a5ec30a648a7a1ca99f6a0eed483f9e))
* **skills:** add /doctor to diagnose a plugin installation ([#2278](https://github.com/bdfinst/agentic-dev-team/issues/2278)) ([ef96720](https://github.com/bdfinst/agentic-dev-team/commit/ef96720c4284fd0d3145b9dab21123f4840e06bf))


### Documentation

* **readme:** fix drift in dev-team README ([#2265](https://github.com/bdfinst/agentic-dev-team/issues/2265)) ([f076637](https://github.com/bdfinst/agentic-dev-team/commit/f076637f41e9ee6cc21c8a0d1e625bea20de218c)), closes [#2264](https://github.com/bdfinst/agentic-dev-team/issues/2264)


### Miscellaneous

* **models:** re-evaluate model and effort for Haiku 5.5 with tool-enabled evidence ([#2263](https://github.com/bdfinst/agentic-dev-team/issues/2263)) ([510ca83](https://github.com/bdfinst/agentic-dev-team/commit/510ca838ccc8bd333cbcb81623d36bc8ed329f0d))

## [14.0.1](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v14.0.0...dev-team-v14.0.1) (2026-10-03)


### Bug Fixes

* **metrics:** record review verdicts from real SubagentStop payloads ([#2248](https://github.com/bdfinst/agentic-dev-team/issues/2248)) ([303c183](https://github.com/bdfinst/agentic-dev-team/commit/303c183f06e5ed12611f2ca0323049d09d585d9e))


### Documentation

* **style:** add documentation style rules to docs skills and CLAUDE.md ([#2245](https://github.com/bdfinst/agentic-dev-team/issues/2245)) ([579a4e3](https://github.com/bdfinst/agentic-dev-team/commit/579a4e333bb34df53c7ba7fe8719d359ca05a2e9))
* **style:** apply documentation style rules to user-facing docs ([#2247](https://github.com/bdfinst/agentic-dev-team/issues/2247)) ([b8015dd](https://github.com/bdfinst/agentic-dev-team/commit/b8015ddb07debb2c5975d280b266d45500bbebec))

## [14.0.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v13.3.0...dev-team-v14.0.0) (2026-10-01)


### ⚠ BREAKING CHANGES

* **context:** the plugin no longer blocks Skill loads or warns on Agent dispatch at a context ceiling; run /dev-team:setup to configure harness autocompact instead.

### Features

* **agent-readiness:** AI-friendly repo guidance and D5/D6/B5 criteria ([#2225](https://github.com/bdfinst/agentic-dev-team/issues/2225)) ([2cd1582](https://github.com/bdfinst/agentic-dev-team/commit/2cd15821ca4498f63be71a0d16542afe208e1971))
* **build,ship:** wire authoring digest, script resume guard and review gate ([#2216](https://github.com/bdfinst/agentic-dev-team/issues/2216)) ([2fea0c7](https://github.com/bdfinst/agentic-dev-team/commit/2fea0c7c7cd81316f0b2f904e523df762f3d3ef3))
* **build:** add per-diff authoring digest generator ([#2214](https://github.com/bdfinst/agentic-dev-team/issues/2214)) ([9e500ff](https://github.com/bdfinst/agentic-dev-team/commit/9e500ffec2dd60bc39ff85cfc9ac2effe1bf3b15))
* **build:** keep between-steps state so compaction restores the plan ([#2241](https://github.com/bdfinst/agentic-dev-team/issues/2241)) ([0ea3111](https://github.com/bdfinst/agentic-dev-team/commit/0ea31110956b522f6ff846b0b0bc492c52f4672d))
* **context:** replace context ceiling guard with harness autocompact ([#2239](https://github.com/bdfinst/agentic-dev-team/issues/2239)) ([3ee6d9b](https://github.com/bdfinst/agentic-dev-team/commit/3ee6d9ba8ef64ed6770728af692f1e8e9c9120fd))
* **metrics:** instrument benefit streams, fix measured-spend over-count ([#2217](https://github.com/bdfinst/agentic-dev-team/issues/2217)) ([61b96ef](https://github.com/bdfinst/agentic-dev-team/commit/61b96ef7f37b1f8b5f0b194a7c35b599fa400df3))
* **setup:** autocompact config, setup nudge and compact re-inject scripts (PR A) ([#2232](https://github.com/bdfinst/agentic-dev-team/issues/2232)) ([9a361c4](https://github.com/bdfinst/agentic-dev-team/commit/9a361c4b6983a2e9eb8bbc2571af71046e8bfa4a))


### Bug Fixes

* **agent-readiness:** restrict B5 pyproject tasks and tighten tests ([#2226](https://github.com/bdfinst/agentic-dev-team/issues/2226)) ([823d52b](https://github.com/bdfinst/agentic-dev-team/commit/823d52b7b1ef7463a2d19c9f3a729a123d6b654b))
* **agent-readiness:** tighten B5 matching and fill review test gaps ([#2231](https://github.com/bdfinst/agentic-dev-team/issues/2231)) ([6fe79f6](https://github.com/bdfinst/agentic-dev-team/commit/6fe79f6228a3a350eadf1baae72f41c45f965839))
* **setup:** address review findings on autocompact scripts ([#2234](https://github.com/bdfinst/agentic-dev-team/issues/2234)) ([b407bad](https://github.com/bdfinst/agentic-dev-team/commit/b407badf1f7899c61c0a45a4aa15282d84f86051))

## [13.3.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v13.2.0...dev-team-v13.3.0) (2026-09-23)


### Features

* **code-review:** scope backstop and repeat runs to the unreviewed delta ([#2199](https://github.com/bdfinst/agentic-dev-team/issues/2199)) ([b4e3ed1](https://github.com/bdfinst/agentic-dev-team/commit/b4e3ed1172733161c39a46b4d3ee05cbf6c9e448))
* **hooks:** boundary-events write guard and per-lens verdict ledger ([#2195](https://github.com/bdfinst/agentic-dev-team/issues/2195)) ([210faa6](https://github.com/bdfinst/agentic-dev-team/commit/210faa6a51b13276dbf07a5ab1de905f684c0f98))
* **review:** abort-on-cheap-blocker, countable test-review, tiered findings ([#2197](https://github.com/bdfinst/agentic-dev-team/issues/2197)) ([ee2bc42](https://github.com/bdfinst/agentic-dev-team/commit/ee2bc429e542976daa63a54901683d13d94f740e))


### Bug Fixes

* **agent-eval:** wire test-review Phase 0 into unit-tier dispatch ([#2198](https://github.com/bdfinst/agentic-dev-team/issues/2198)) ([f52f21a](https://github.com/bdfinst/agentic-dev-team/commit/f52f21afd4ee949a24bdc7041a1661f29c0f8c93))

## [13.2.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v13.1.2...dev-team-v13.2.0) (2026-09-22)


### Features

* agent lifecycle improvements — skill hints, completion guard, verification, PBT ([#2191](https://github.com/bdfinst/agentic-dev-team/issues/2191)) ([4e81194](https://github.com/bdfinst/agentic-dev-team/commit/4e8119483b5f8aaedc3d07e2464c830ccf2748c5))
* **scripts:** measure cross-checkpoint review-agent re-review duplication ([#2186](https://github.com/bdfinst/agentic-dev-team/issues/2186)) ([0a3924e](https://github.com/bdfinst/agentic-dev-team/commit/0a3924edb55017deeaa7aa287eff2a30b4ed834b))
* **specs:** close the DeFOSPAM spec-review placement gaps ([#2180](https://github.com/bdfinst/agentic-dev-team/issues/2180)) ([b58d0fb](https://github.com/bdfinst/agentic-dev-team/commit/b58d0fbc6298fea2fc136bcb8adc2147b7217eab))


### Bug Fixes

* **hooks:** parse Stryker commands instead of scanning for the tool name ([#2194](https://github.com/bdfinst/agentic-dev-team/issues/2194)) ([302c319](https://github.com/bdfinst/agentic-dev-team/commit/302c3198aa79ef9c4c69df4d49e37b5300dbc4ff)), closes [#2185](https://github.com/bdfinst/agentic-dev-team/issues/2185)
* **mutation:** gate xunit.v3 shim on Stryker.NET &gt;= 5.0.0 ([#2193](https://github.com/bdfinst/agentic-dev-team/issues/2193)) ([ac0cc02](https://github.com/bdfinst/agentic-dev-team/commit/ac0cc02e5ab485fe2a0202af6e879946ad5c0f60)), closes [#2184](https://github.com/bdfinst/agentic-dev-team/issues/2184)

## [13.1.2](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v13.1.1...dev-team-v13.1.2) (2026-09-10)


### Bug Fixes

* **docs:** correct test-improve.md's stale dual /test-design dispatch ([#2156](https://github.com/bdfinst/agentic-dev-team/issues/2156)) ([647151c](https://github.com/bdfinst/agentic-dev-team/commit/647151c04856896323f907858ae6295ad63475e9)), closes [#2155](https://github.com/bdfinst/agentic-dev-team/issues/2155)

## [13.1.1](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v13.1.0...dev-team-v13.1.1) (2026-09-09)


### Bug Fixes

* correct Stryker.NET local-tool defaults and Windows test-suite failures ([#2146](https://github.com/bdfinst/agentic-dev-team/issues/2146)) ([afeea56](https://github.com/bdfinst/agentic-dev-team/commit/afeea56953a4ebd6862e731f66045342d0ab83f6))
* **gherkin:** preserve blank-line separator convention when merging s… ([#2149](https://github.com/bdfinst/agentic-dev-team/issues/2149)) ([2bb2848](https://github.com/bdfinst/agentic-dev-team/commit/2bb284865fc975a0bd04bb1bedd5d75719addcbd))
* **hooks:** lower pre-PR review-gate dispatch floor from 2 to 1 ([#2150](https://github.com/bdfinst/agentic-dev-team/issues/2150)) ([b31e70f](https://github.com/bdfinst/agentic-dev-team/commit/b31e70f1536fabdd40d6e00ee37e713045eaaec5)), closes [#2147](https://github.com/bdfinst/agentic-dev-team/issues/2147)


### Miscellaneous

* **mutation-testing:** harden Stryker.NET slice passthrough and STRYKER_BIN env-var coverage ([#2153](https://github.com/bdfinst/agentic-dev-team/issues/2153)) ([040ecc9](https://github.com/bdfinst/agentic-dev-team/commit/040ecc93fb8b966fcbf48854822e7bf70a14a4e1))

## [13.1.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v13.0.0...dev-team-v13.1.0) (2026-09-08)


### Features

* **agents:** carry the blocker rule into the authoring lane ([#2138](https://github.com/bdfinst/agentic-dev-team/issues/2138)) ([af0bea0](https://github.com/bdfinst/agentic-dev-team/commit/af0bea0373073ca8be7a56aced757171ad8ad6d4))
* **agents:** split improper-mocking detection across the review lane ([#2139](https://github.com/bdfinst/agentic-dev-team/issues/2139)) ([acf4ff8](https://github.com/bdfinst/agentic-dev-team/commit/acf4ff8ef46da5afd280baabbf6ad35d14b2e5d4))
* **hooks:** wire the internal-double detector into a blocking gate ([#2137](https://github.com/bdfinst/agentic-dev-team/issues/2137)) ([6661d6a](https://github.com/bdfinst/agentic-dev-team/commit/6661d6afe955c06a706347a37dfbf42dedf57bc1))
* **knowledge:** author the internal-collaborator blocker rule ([#2133](https://github.com/bdfinst/agentic-dev-team/issues/2133)) ([f93eaaf](https://github.com/bdfinst/agentic-dev-team/commit/f93eaaf0c3489f1e754429cba8f5c91191672ebd))
* **setup:** ask about concise-response preference and append to CLAUDE.md ([#2112](https://github.com/bdfinst/agentic-dev-team/issues/2112)) ([488eb8e](https://github.com/bdfinst/agentic-dev-team/commit/488eb8ea7e4f40e4c8fcb5615307fa2cf8c6e723))
* **test-design:** add a language-neutral internal-double detector with waiver support ([#2136](https://github.com/bdfinst/agentic-dev-team/issues/2136)) ([9131d18](https://github.com/bdfinst/agentic-dev-team/commit/9131d18915eb86ab4deb2d476089474a7f5e1101))


### Bug Fixes

* **dev-team:** address session-review findings [#2103](https://github.com/bdfinst/agentic-dev-team/issues/2103)-[#2111](https://github.com/bdfinst/agentic-dev-team/issues/2111) ([#2116](https://github.com/bdfinst/agentic-dev-team/issues/2116)) ([b6514a7](https://github.com/bdfinst/agentic-dev-team/commit/b6514a7bb6a09747857b7de312145aef8f0f6d4b))
* **docs:** convert 133 cross-tree hand-written links to GitHub source ([#2119](https://github.com/bdfinst/agentic-dev-team/issues/2119)) ([e453828](https://github.com/bdfinst/agentic-dev-team/commit/e4538289ff9df0436962778cca954e769d2c5bca)), closes [#2113](https://github.com/bdfinst/agentic-dev-team/issues/2113)
* **docs:** fix 72 broken links/anchors against the assembled site tree ([#2118](https://github.com/bdfinst/agentic-dev-team/issues/2118)) ([#2121](https://github.com/bdfinst/agentic-dev-team/issues/2121)) ([9f5cfa0](https://github.com/bdfinst/agentic-dev-team/commit/9f5cfa0f81e1381175a8c5575a261a517c71154b))
* **knowledge:** correct stack profiles that double internal collaborators unconditionally ([#2140](https://github.com/bdfinst/agentic-dev-team/issues/2140)) ([538b796](https://github.com/bdfinst/agentic-dev-team/commit/538b796eebdfb3f6019a406d795f7671a8c44bd0))
* **knowledge:** make sociable the default across existing test guidance ([#2134](https://github.com/bdfinst/agentic-dev-team/issues/2134)) ([182b684](https://github.com/bdfinst/agentic-dev-team/commit/182b684d87012b1284f72f0e387ad5e5bbd7e012))
* **skills:** reconcile farley-score and mutation-testing triage with sociable-by-default ([#2141](https://github.com/bdfinst/agentic-dev-team/issues/2141)) ([f9439f1](https://github.com/bdfinst/agentic-dev-team/commit/f9439f1d2e9a0a6c42aa9bdc2ed0f7a483752157))


### Documentation

* make CLAUDE.md more concise ([#2117](https://github.com/bdfinst/agentic-dev-team/issues/2117)) ([8958f57](https://github.com/bdfinst/agentic-dev-team/commit/8958f57cef5e9bc9bec66ccd9074401888e4a620))


### Miscellaneous

* **repo:** enforce single-sourcing of the blocker rule with a check that can fail ([#2135](https://github.com/bdfinst/agentic-dev-team/issues/2135)) ([b91a677](https://github.com/bdfinst/agentic-dev-team/commit/b91a677abdf089493b42f07023236c1d0ef50039))

## [13.0.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v12.11.0...dev-team-v13.0.0) (2026-08-31)


### ⚠ BREAKING CHANGES

* **agents:** complexity-review is retired as a distinct review agent. Any project pinning it directly (--agent complexity-review, an eval fixture's applicableAgents, or a per-agent effort/model override) must retarget to structure-review, which now owns nesting depth, cognitive load, and async-pattern judgment in addition to its existing SRP/DRY/ coupling/file-organization charter.

### Bug Fixes

* **hooks:** dedupe token-efficiency limits, plugin-version read, and stdin/cwd preambles ([#2100](https://github.com/bdfinst/agentic-dev-team/issues/2100)) ([97e3d85](https://github.com/bdfinst/agentic-dev-team/commit/97e3d856f158b030bcf9f44ca01348fff32aed88))


### Code Refactoring

* **agents:** fold complexity-review into structure-review ([#2093](https://github.com/bdfinst/agentic-dev-team/issues/2093)) ([#2095](https://github.com/bdfinst/agentic-dev-team/issues/2095)) ([41e40c0](https://github.com/bdfinst/agentic-dev-team/commit/41e40c04dd92179011e4f6f2f28eb7a71a70163e))
* **scripts:** split session_report.py's flat CLI into per-profile modules ([#2101](https://github.com/bdfinst/agentic-dev-team/issues/2101)) ([5791911](https://github.com/bdfinst/agentic-dev-team/commit/5791911c398978b0a6f2b5a8ac9836f7d4e6482b))

## [12.11.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v12.10.0...dev-team-v12.11.0) (2026-08-28)


### Features

* **pr:** scope gate-retry code review rounds to the fix-diff ([#2089](https://github.com/bdfinst/agentic-dev-team/issues/2089)) ([98409fa](https://github.com/bdfinst/agentic-dev-team/commit/98409fa34be20edfefb8a364a714af6679b5ee36))


### Bug Fixes

* **scripts:** attribute plugin_version per session instead of at extraction time ([#2091](https://github.com/bdfinst/agentic-dev-team/issues/2091)) ([5084ae6](https://github.com/bdfinst/agentic-dev-team/commit/5084ae6a2229344fb3eccde6e6d86b31791b1f24))


### Code Refactoring

* **agents:** shrink complexity-review to its judgment residue ([#2092](https://github.com/bdfinst/agentic-dev-team/issues/2092)) ([a8be963](https://github.com/bdfinst/agentic-dev-team/commit/a8be96311a73a4618f2d58d3737a9f4b2119a09e))

## [12.10.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v12.9.0...dev-team-v12.10.0) (2026-08-27)


### Features

* **scripts:** bridge recon artifact, cardinality tests, timeout pinning ([#2070](https://github.com/bdfinst/agentic-dev-team/issues/2070)) ([bd51330](https://github.com/bdfinst/agentic-dev-team/commit/bd513306d109fd551db9b691416b4423a723643e))


### Bug Fixes

* **scripts:** Wave 1 of the open-issue consolidation plan ([#2083](https://github.com/bdfinst/agentic-dev-team/issues/2083)) ([efeda13](https://github.com/bdfinst/agentic-dev-team/commit/efeda13281e62e8579c5df9c0a4f687db86f4a54))
* **scripts:** Wave 2 of the open-issue consolidation plan ([#2084](https://github.com/bdfinst/agentic-dev-team/issues/2084)) ([4428b5f](https://github.com/bdfinst/agentic-dev-team/commit/4428b5f5f729db2cf1c594bc85311d40ab4934c0))


### Code Refactoring

* **scripts:** wave 4 of the open-issue consolidation plan ([#2088](https://github.com/bdfinst/agentic-dev-team/issues/2088)) ([4ff84e4](https://github.com/bdfinst/agentic-dev-team/commit/4ff84e4b2cbd93434cffe4902c890542a717a0d2))


### Documentation

* **adr:** record no-go decision on splitting orchestrator.py ([#2066](https://github.com/bdfinst/agentic-dev-team/issues/2066)) ([885051a](https://github.com/bdfinst/agentic-dev-team/commit/885051a2a29d9d70fc345fd1820884ea218c8d33))

## [12.9.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v12.8.1...dev-team-v12.9.0) (2026-08-26)


### Features

* **context-ceiling:** stop blocking agent dispatches, add the session-economy playbook ([#2063](https://github.com/bdfinst/agentic-dev-team/issues/2063)) ([5d0d58a](https://github.com/bdfinst/agentic-dev-team/commit/5d0d58a9d4aed993376b167b3d33240fd9013022))


### Bug Fixes

* **code-review:** instrument review-agent JSON-contract parse failures ([#2061](https://github.com/bdfinst/agentic-dev-team/issues/2061)) ([c8f5f4d](https://github.com/bdfinst/agentic-dev-team/commit/c8f5f4dcf653f3e1e943fc66aebe85675ece9d3e))

## [12.8.1](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v12.8.0...dev-team-v12.8.1) (2026-08-26)


### Bug Fixes

* **hooks:** raise the absolute context ceiling from 150K to 350K ([#2056](https://github.com/bdfinst/agentic-dev-team/issues/2056)) ([a98bdab](https://github.com/bdfinst/agentic-dev-team/commit/a98bdab9b946b2b6405e6bcee36d464675b7e315))

## [12.8.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v12.7.0...dev-team-v12.8.0) (2026-08-26)


### Features

* **metrics:** report real per-agent context volume, not a message count ([#2029](https://github.com/bdfinst/agentic-dev-team/issues/2029)) ([2c79dc4](https://github.com/bdfinst/agentic-dev-team/commit/2c79dc4f72393b19aecc07a79825dd161d935c5d))


### Bug Fixes

* **hooks:** stop measuring subagent turns as main-thread context occupancy ([#2054](https://github.com/bdfinst/agentic-dev-team/issues/2054)) ([c9232bd](https://github.com/bdfinst/agentic-dev-team/commit/c9232bd9f3eeca480c2fa8864ec79dbdf0aec902))
* **mutation-kill:** four shard-pipeline and retry defects, plus yield steering ([#2053](https://github.com/bdfinst/agentic-dev-team/issues/2053)) ([b3958f2](https://github.com/bdfinst/agentic-dev-team/commit/b3958f2264639a0bdde0213c17c436ea7c6e98d5))


### Performance Improvements

* **agents:** move orchestrator per-phase detail behind the knowledge index ([#2034](https://github.com/bdfinst/agentic-dev-team/issues/2034)) ([2456827](https://github.com/bdfinst/agentic-dev-team/commit/24568273f31065820e7023a2142b97ca8e423744)), closes [#2011](https://github.com/bdfinst/agentic-dev-team/issues/2011)
* **mutation-kill:** sequential concurrency default and target-aware stop policy ([#2052](https://github.com/bdfinst/agentic-dev-team/issues/2052)) ([4c266ce](https://github.com/bdfinst/agentic-dev-team/commit/4c266ce18ff48097016d0de081e709c691d0de7b))


### Documentation

* **workflow:** ratchet twice-reported mechanical findings into repo_invariants ([#2026](https://github.com/bdfinst/agentic-dev-team/issues/2026)) ([56e38af](https://github.com/bdfinst/agentic-dev-team/commit/56e38af1a61762868990691ef33b541d01e15f95))

## [12.7.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v12.6.0...dev-team-v12.7.0) (2026-08-25)


### Features

* **code-review:** economize the review panel (p1 slices) ([#1987](https://github.com/bdfinst/agentic-dev-team/issues/1987)) ([b722ede](https://github.com/bdfinst/agentic-dev-team/commit/b722ede9a408a5b33c311fac1d2d3d01e00cba6f))
* **scripts:** add shippable session-report extractor for downstream users ([#1984](https://github.com/bdfinst/agentic-dev-team/issues/1984)) ([277311e](https://github.com/bdfinst/agentic-dev-team/commit/277311eccb7edab21b9177db66500c74ad82beeb))
* **scripts:** scope extract_session_report.py's output name, time range, and plugin version ([#1986](https://github.com/bdfinst/agentic-dev-team/issues/1986)) ([5b3a0c7](https://github.com/bdfinst/agentic-dev-team/commit/5b3a0c7e825ee3f8354bf6effeb6bc73573971ad))
* **static-analysis:** naming, accessibility, and performance probes ([#1989](https://github.com/bdfinst/agentic-dev-team/issues/1989)) ([4e87c19](https://github.com/bdfinst/agentic-dev-team/commit/4e87c19be1fe91a8c71caca82d882737ff032786))


### Bug Fixes

* **code-review:** make the shared context pack opt-in ([#2025](https://github.com/bdfinst/agentic-dev-team/issues/2025)) ([32204be](https://github.com/bdfinst/agentic-dev-team/commit/32204beb204f8e9060edf959823adb7a07a8b845))
* **hooks:** block by default at the context ceiling ([#2022](https://github.com/bdfinst/agentic-dev-team/issues/2022)) ([c51ebf7](https://github.com/bdfinst/agentic-dev-team/commit/c51ebf7059d3024890fb592e930cb659faa27999))
* **hooks:** use portable mktemp so the pre-push gate works on macOS ([#1996](https://github.com/bdfinst/agentic-dev-team/issues/1996)) ([25d68f2](https://github.com/bdfinst/agentic-dev-team/commit/25d68f2f11babce2d429bd045a00033eadf3b1f7))
* **metrics:** add review-value sample validity check ([#2020](https://github.com/bdfinst/agentic-dev-team/issues/2020)) ([49b064c](https://github.com/bdfinst/agentic-dev-team/commit/49b064c6019611fa6dd3fe61972d6c8ef077edbe))
* **scripts:** count subagent transcripts in extract_session_report.py ([#1995](https://github.com/bdfinst/agentic-dev-team/issues/1995)) ([a3e4608](https://github.com/bdfinst/agentic-dev-team/commit/a3e4608fdb33558f532a0af53bcfcf600c7d7048))
* **scripts:** count subagent transcripts in session_extract.py ([#2017](https://github.com/bdfinst/agentic-dev-team/issues/2017)) ([ab786d3](https://github.com/bdfinst/agentic-dev-team/commit/ab786d32bf5fc628688af2892b05b8868979fe3b))
* **scripts:** simplify extract_session_report.py's --since to a day count ([#1988](https://github.com/bdfinst/agentic-dev-team/issues/1988)) ([cbf449a](https://github.com/bdfinst/agentic-dev-team/commit/cbf449a3062f46ff825f6b8fa1e9c1d08cf6f5ae))


### Performance Improvements

* **code-review:** build one shared context pack per review panel ([#2021](https://github.com/bdfinst/agentic-dev-team/issues/2021)) ([1895146](https://github.com/bdfinst/agentic-dev-team/commit/18951465f8077a727a98affac97630f0cb5e8065))

## [12.6.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v12.5.0...dev-team-v12.6.0) (2026-08-24)


### Features

* **mutation-testing:** extract mutation-report clustering and static-mutant filtering into Python ([#1949](https://github.com/bdfinst/agentic-dev-team/issues/1949)) ([ce09f52](https://github.com/bdfinst/agentic-dev-team/commit/ce09f52f4182b556794d4b395714c9f3c28f658d))
* **test-improve:** cut workflow token cost without weakening risk gates ([#1966](https://github.com/bdfinst/agentic-dev-team/issues/1966)) ([2bd0f1d](https://github.com/bdfinst/agentic-dev-team/commit/2bd0f1d1faf7a953117f039e73f908bb5684a439))


### Bug Fixes

* **code-review:** delete shared-classifier fallbacks, fail the import loudly ([#1969](https://github.com/bdfinst/agentic-dev-team/issues/1969)) ([8cc2d23](https://github.com/bdfinst/agentic-dev-team/commit/8cc2d23d0a8a41dc2c62690dcb45b431d157de36)), closes [#1968](https://github.com/bdfinst/agentic-dev-team/issues/1968)
* **mutation-kill:** clean up exit-code and exception semantics ([#1957](https://github.com/bdfinst/agentic-dev-team/issues/1957)) ([1556958](https://github.com/bdfinst/agentic-dev-team/commit/15569588ea62ddc4cf5e6e69776e02441cc94723))
* **mutation-kill:** extend round-1 baseline-report reuse to --concurrency &gt; 1 ([#1942](https://github.com/bdfinst/agentic-dev-team/issues/1942)) ([9f3da7a](https://github.com/bdfinst/agentic-dev-team/commit/9f3da7a0949eeccbcd5f237c5a3f1be775623853))
* **mutation-kill:** harden retry/downgrade mechanism ([#1938](https://github.com/bdfinst/agentic-dev-team/issues/1938)) ([#1954](https://github.com/bdfinst/agentic-dev-team/issues/1954)) ([153c389](https://github.com/bdfinst/agentic-dev-team/commit/153c38934be185b334ad640d709730b626f60766))
* **mutation-testing:** fold static-skip survivors into the accepted/reason model ([#1970](https://github.com/bdfinst/agentic-dev-team/issues/1970)) ([b85247c](https://github.com/bdfinst/agentic-dev-team/commit/b85247c2693b60413c47567a348637b1e8538f7c))
* **scripts:** repair and extend the token-estimate drift gate (measure_tokens.py) ([#1947](https://github.com/bdfinst/agentic-dev-team/issues/1947)) ([60cd884](https://github.com/bdfinst/agentic-dev-team/commit/60cd884de4ce7b3dd218a27af57a023241992b81))
* **tests:** make stryker shim scaffold-failure test privilege-independent ([#1946](https://github.com/bdfinst/agentic-dev-team/issues/1946)) ([6788ffd](https://github.com/bdfinst/agentic-dev-team/commit/6788ffd7df8a32ce71afa9efa19f9c71f3d04c16))


### Code Refactoring

* **mutation-kill:** extract retry/downgrade module, merge Parallelism docs ([#1934](https://github.com/bdfinst/agentic-dev-team/issues/1934)) ([9bed5da](https://github.com/bdfinst/agentic-dev-team/commit/9bed5da8172406d77530c0bb4e39a06d940347e7))

## [12.5.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v12.4.0...dev-team-v12.5.0) (2026-08-06)


### Features

* **coverage-discovery:** discover and classify Java multi-module test modules ([#1838](https://github.com/bdfinst/agentic-dev-team/issues/1838)) ([e9bafd1](https://github.com/bdfinst/agentic-dev-team/commit/e9bafd16f18f158b9cf0d1efdbe7093ac1cb998b)), closes [#1765](https://github.com/bdfinst/agentic-dev-team/issues/1765)
* **fix:** add /fix workflow — triage-driven RED/GREEN defect fix, then PR ([#1902](https://github.com/bdfinst/agentic-dev-team/issues/1902)) ([40d64c2](https://github.com/bdfinst/agentic-dev-team/commit/40d64c215852867eb75133a88ed924512a58454d))
* **mutation-kill:** batch hardening from mutation-score-improvement analysis ([#1931](https://github.com/bdfinst/agentic-dev-team/issues/1931)) ([36f3ccd](https://github.com/bdfinst/agentic-dev-team/commit/36f3ccd41a724a4b70fa76c3c43ee9f78c85691f))


### Bug Fixes

* **batch:** close 10 issues from issue-triage [#1809](https://github.com/bdfinst/agentic-dev-team/issues/1809)-[#1904](https://github.com/bdfinst/agentic-dev-team/issues/1904) ([#1916](https://github.com/bdfinst/agentic-dev-team/issues/1916)) ([3b2fd10](https://github.com/bdfinst/agentic-dev-team/commit/3b2fd10af78501ae055550172d4f23059d064a89))
* **batch:** close 37 confirmed issues from issue-triage [#1795](https://github.com/bdfinst/agentic-dev-team/issues/1795)-[#1896](https://github.com/bdfinst/agentic-dev-team/issues/1896) ([#1911](https://github.com/bdfinst/agentic-dev-team/issues/1911)) ([e0e4f36](https://github.com/bdfinst/agentic-dev-team/commit/e0e4f367be4d5edaf6bd0a804ff5afe3afe6204b))
* **cost-meter:** add claude-opus-5 pricing and surface unpriced models durably ([#1842](https://github.com/bdfinst/agentic-dev-team/issues/1842)) ([3f0c467](https://github.com/bdfinst/agentic-dev-team/commit/3f0c46749167cb12529e68641e1c137a5b608766)), closes [#1830](https://github.com/bdfinst/agentic-dev-team/issues/1830)
* **hooks:** add bounded fail-open lock-acquisition budget to atomic_state.locked_state ([#1894](https://github.com/bdfinst/agentic-dev-team/issues/1894)) ([28ffb47](https://github.com/bdfinst/agentic-dev-team/commit/28ffb472c867b4ed0ca8913a8d23e69e05c83e0c)), closes [#1888](https://github.com/bdfinst/agentic-dev-team/issues/1888)
* **hooks:** lock boundary_events.py's log append against concurrent writers ([#1891](https://github.com/bdfinst/agentic-dev-team/issues/1891)) ([418c0c9](https://github.com/bdfinst/agentic-dev-team/commit/418c0c94713af7b60e8ed46750ac128a70ed3a40)), closes [#1874](https://github.com/bdfinst/agentic-dev-team/issues/1874)
* **hooks:** lock JSONL appends against concurrent writers ([#1898](https://github.com/bdfinst/agentic-dev-team/issues/1898)) ([f73bf38](https://github.com/bdfinst/agentic-dev-team/commit/f73bf38cb82c6b64c1e6ffc17824ad6bb9a99c54)), closes [#1889](https://github.com/bdfinst/agentic-dev-team/issues/1889)
* **scripts:** skip opus-tier always-lenses on non-executable-only diffs ([#1932](https://github.com/bdfinst/agentic-dev-team/issues/1932)) ([0431e22](https://github.com/bdfinst/agentic-dev-team/commit/0431e2280b3a165b5d7d234053b3bfaca3dd03e8)), closes [#1923](https://github.com/bdfinst/agentic-dev-team/issues/1923)
* **skills:** mutation-night-watch scheduling.md points at plugin root, not operator's repo ([#1884](https://github.com/bdfinst/agentic-dev-team/issues/1884)) ([b58d090](https://github.com/bdfinst/agentic-dev-team/commit/b58d09070fdd9285c1d29beac80e962faaf78526)), closes [#1877](https://github.com/bdfinst/agentic-dev-team/issues/1877)


### Code Refactoring

* **test-improve:** split SKILL.md into lean entry + per-phase references ([#1921](https://github.com/bdfinst/agentic-dev-team/issues/1921)) ([e865355](https://github.com/bdfinst/agentic-dev-team/commit/e8653556312f9926e26596390f1ad8845059bd19))


### Documentation

* **orchestrator:** document that parallel fix subagents must not dispatch their own review ([#1882](https://github.com/bdfinst/agentic-dev-team/issues/1882)) ([186cd5b](https://github.com/bdfinst/agentic-dev-team/commit/186cd5b32b7868d4dae794e26c8670727d61eb26))

## [12.4.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v12.3.0...dev-team-v12.4.0) (2026-08-05)


### Features

* **hooks:** enforce Python-only shipped scripts in real time ([#1769](https://github.com/bdfinst/agentic-dev-team/issues/1769)) ([830ee68](https://github.com/bdfinst/agentic-dev-team/commit/830ee68fc22865805357c18fbca0f1dca352efc4))
* **mutation-testing:** committed, human-approved mutation exclude-policy bootstrap ([#1771](https://github.com/bdfinst/agentic-dev-team/issues/1771)) ([09ce224](https://github.com/bdfinst/agentic-dev-team/commit/09ce2246d7e895f6c4aa2ed590f937a725e5d111))
* **mutation-testing:** stable dual-format mutation report with LATEST mirror ([#1770](https://github.com/bdfinst/agentic-dev-team/issues/1770)) ([ffee0e2](https://github.com/bdfinst/agentic-dev-team/commit/ffee0e2e69bea218732e943259a68fc7ab7e0553))
* **mutation-testing:** unattended, LLM-free overnight mutation night-watch run ([#1768](https://github.com/bdfinst/agentic-dev-team/issues/1768)) ([e28ccd4](https://github.com/bdfinst/agentic-dev-team/commit/e28ccd4ec4b77598e42c011b4f55426c9828f287))
* **project-init:** short-circuit re-invocation on already-initialized projects ([#1821](https://github.com/bdfinst/agentic-dev-team/issues/1821)) ([8eb203b](https://github.com/bdfinst/agentic-dev-team/commit/8eb203b4019a12143368fc0a735cba79881447b1)), closes [#1778](https://github.com/bdfinst/agentic-dev-team/issues/1778)


### Bug Fixes

* auto-discover test/coverage projects instead of a frozen list ([#1822](https://github.com/bdfinst/agentic-dev-team/issues/1822)) ([4c5baf3](https://github.com/bdfinst/agentic-dev-team/commit/4c5baf3628f96d9799cb30c3432fed651b66ef74))
* **code-review:** cap parallel dispatch at 10, retry once, never drop failures silently ([#1760](https://github.com/bdfinst/agentic-dev-team/issues/1760)) ([338c1fa](https://github.com/bdfinst/agentic-dev-team/commit/338c1fa276d245c3967dec1828c2d6f7f6d4dff0)), closes [#1752](https://github.com/bdfinst/agentic-dev-team/issues/1752)
* **code-review:** mechanical backstops for dispatch-batching contract ([#1761](https://github.com/bdfinst/agentic-dev-team/issues/1761), [#1762](https://github.com/bdfinst/agentic-dev-team/issues/1762), [#1763](https://github.com/bdfinst/agentic-dev-team/issues/1763)) ([#1804](https://github.com/bdfinst/agentic-dev-team/issues/1804)) ([93420aa](https://github.com/bdfinst/agentic-dev-team/commit/93420aab1b7e269e328a1139f7d4327d92e0c3a0))
* **coverage-baseline:** batch grp-1759 — .NET coverage discovery + 4 session-review skill fixes ([#1810](https://github.com/bdfinst/agentic-dev-team/issues/1810)) ([496905b](https://github.com/bdfinst/agentic-dev-team/commit/496905b02acb27bb0093d5045a28eac97943ece1))
* **coverage-discovery:** expand brace globs, normalize .sln separators, validate ** explicitly ([#1833](https://github.com/bdfinst/agentic-dev-team/issues/1833)) ([4bc67b3](https://github.com/bdfinst/agentic-dev-team/commit/4bc67b3f271b17fad99ab23155a0f8c9e839dcab)), closes [#1827](https://github.com/bdfinst/agentic-dev-team/issues/1827) [#1828](https://github.com/bdfinst/agentic-dev-team/issues/1828) [#1832](https://github.com/bdfinst/agentic-dev-team/issues/1832)
* **farley-score:** clarify scoring criteria and add worked examples ([#1816](https://github.com/bdfinst/agentic-dev-team/issues/1816)) ([ff4315b](https://github.com/bdfinst/agentic-dev-team/commit/ff4315b4baa5740d00a83bc86790d11be01e69f1)), closes [#1776](https://github.com/bdfinst/agentic-dev-team/issues/1776)
* **hooks:** dedupe redundant .review-passed read in cosmetic carry-forward lens ([#1818](https://github.com/bdfinst/agentic-dev-team/issues/1818)) ([45b1478](https://github.com/bdfinst/agentic-dev-team/commit/45b1478f8f6e6c0e6a19842aae38c0bf5f3ed08f)), closes [#1813](https://github.com/bdfinst/agentic-dev-team/issues/1813)
* **hooks:** detect equivalent git commit invocation forms in pre-commit gate ([#1817](https://github.com/bdfinst/agentic-dev-team/issues/1817)) ([a715451](https://github.com/bdfinst/agentic-dev-team/commit/a715451d3f0a011a94351642140ee8d6b8618169)), closes [#1801](https://github.com/bdfinst/agentic-dev-team/issues/1801)
* **hooks:** isolate test_emit_swallows_bad_cwd_type from real checkout ([#1802](https://github.com/bdfinst/agentic-dev-team/issues/1802)) ([d9188dc](https://github.com/bdfinst/agentic-dev-team/commit/d9188dc50c65d53accb22a5753657308c1925052))
* **hooks:** remove second-boundary race in dispatch-window flaky test ([#1811](https://github.com/bdfinst/agentic-dev-team/issues/1811)) ([dd4befd](https://github.com/bdfinst/agentic-dev-team/commit/dd4befdb15ebc1b1bf4d30598a46f366cc9b7c1e))
* **hooks:** single-read-pass ledger query for cosmetic carry-forward veto ([#1814](https://github.com/bdfinst/agentic-dev-team/issues/1814)) ([6e85b9a](https://github.com/bdfinst/agentic-dev-team/commit/6e85b9a277847d1a9a8cc5233d0444a12ceb6274)), closes [#1807](https://github.com/bdfinst/agentic-dev-team/issues/1807)
* **session-review:** guard the dev-checkout-only extractor dependency ([#1820](https://github.com/bdfinst/agentic-dev-team/issues/1820)) ([a73a0a5](https://github.com/bdfinst/agentic-dev-team/commit/a73a0a53c93992f5737a0357619bcd78cc1ce970)), closes [#1779](https://github.com/bdfinst/agentic-dev-team/issues/1779)
* **skills:** enforce Conventional Commit titles in every issue-creating skill ([#1792](https://github.com/bdfinst/agentic-dev-team/issues/1792)) ([eee3cf1](https://github.com/bdfinst/agentic-dev-team/commit/eee3cf19cfbef9b56d76cf279391eccc3b56bcda))
* **stryker-xunit-v2-shim:** gate Stryker on a recorded operator remediation choice ([#1825](https://github.com/bdfinst/agentic-dev-team/issues/1825)) ([d2b0a12](https://github.com/bdfinst/agentic-dev-team/commit/d2b0a12939b028e6f1a3a25b3d188d58c57d666f))
* **test-improve:** target coverage work from per-module gap ranking ([#1824](https://github.com/bdfinst/agentic-dev-team/issues/1824)) ([c450f55](https://github.com/bdfinst/agentic-dev-team/commit/c450f557a2a2358aa157e24354196567c1c0b5b3))


### Code Refactoring

* **hooks:** dedupe bypass-flag scan in pre_commit_detect ([#1812](https://github.com/bdfinst/agentic-dev-team/issues/1812)) ([ec97908](https://github.com/bdfinst/agentic-dev-team/commit/ec9790821ce4bc9b93db7ea23187a527968a1b15))
* **skills:** dedupe severity vocab and raw-dir path in code-review consolidate ([#1803](https://github.com/bdfinst/agentic-dev-team/issues/1803)) ([3a20652](https://github.com/bdfinst/agentic-dev-team/commit/3a206522dc5806a3b8112b4cb1bb13cf56eafc29))

## [12.3.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v12.2.0...dev-team-v12.3.0) (2026-08-03)


### Features

* **code-review:** decouple drift-style review agents into /repo-review ([#1742](https://github.com/bdfinst/agentic-dev-team/issues/1742)) ([a8b5454](https://github.com/bdfinst/agentic-dev-team/commit/a8b5454dc540613b73d9d93ada6107d1f5187401))
* **hooks:** SessionStart nudge suggesting /repo-review on drift ([#1740](https://github.com/bdfinst/agentic-dev-team/issues/1740)) ([2d20b5a](https://github.com/bdfinst/agentic-dev-team/commit/2d20b5a28f5987fe24a62915eacb8cc654e2b696))


### Bug Fixes

* **hooks:** pre_commit_review block messages should mention the --no-verify bypass ([#1738](https://github.com/bdfinst/agentic-dev-team/issues/1738)) ([3485e98](https://github.com/bdfinst/agentic-dev-team/commit/3485e989d04e7abf3a321cb109208b169f25fdb0))
* **hooks:** relocate repowise's tracked .mcp.json entry to local scope ([#1749](https://github.com/bdfinst/agentic-dev-team/issues/1749)) ([0f3e90e](https://github.com/bdfinst/agentic-dev-team/commit/0f3e90ec4ddb8eca910174ed9d2d3f7629960115)), closes [#1747](https://github.com/bdfinst/agentic-dev-team/issues/1747)
* **hooks:** repo_review_nudge should trigger on % of codebase changed ([#1744](https://github.com/bdfinst/agentic-dev-team/issues/1744)) ([8531c05](https://github.com/bdfinst/agentic-dev-team/commit/8531c05bd5bd0b9732c6f9fead475ac2b9386e9b))


### Documentation

* **hooks:** document the GATE_BYPASS_REASON pre-commit-review escape hatch ([#1745](https://github.com/bdfinst/agentic-dev-team/issues/1745)) ([df40d77](https://github.com/bdfinst/agentic-dev-team/commit/df40d77de8b882c909d8e2191470980dd74f9329))

## [12.2.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v12.1.0...dev-team-v12.2.0) (2026-08-02)


### Features

* **autoship:** group related issues into shared spec/plan/PR batches ([#1714](https://github.com/bdfinst/agentic-dev-team/issues/1714)) ([f7e9409](https://github.com/bdfinst/agentic-dev-team/commit/f7e9409bb69036734ca58d951260d7d87e608e8e))
* **orchestrator:** make plan-quality drive code quality; publish cadence rule ([#1728](https://github.com/bdfinst/agentic-dev-team/issues/1728)) ([9cf8f52](https://github.com/bdfinst/agentic-dev-team/commit/9cf8f5261719df97ecad6e55799af858d931fe5f))
* **scripts:** wire orchestrator.py Implement phase to real persona dispatch ([#1724](https://github.com/bdfinst/agentic-dev-team/issues/1724)) ([ebb8a9c](https://github.com/bdfinst/agentic-dev-team/commit/ebb8a9c79d26a2f5a93999658deb3293663bbde4))
* **scripts:** wire orchestrator.py Plan phase to real persona dispatch ([#1721](https://github.com/bdfinst/agentic-dev-team/issues/1721)) ([08b64e1](https://github.com/bdfinst/agentic-dev-team/commit/08b64e1b65ff94777015e9da0bd5932a5263c916))
* **scripts:** wire orchestrator.py Research phase to real persona dispatch ([#1718](https://github.com/bdfinst/agentic-dev-team/issues/1718)) ([2329123](https://github.com/bdfinst/agentic-dev-team/commit/2329123b08d173a45cf5b35c7db75914dfaab38c))


### Bug Fixes

* **scripts:** guard non-object dispatch envelopes in orchestrator.py ([#1712](https://github.com/bdfinst/agentic-dev-team/issues/1712)) ([e940c38](https://github.com/bdfinst/agentic-dev-team/commit/e940c38f561b051184b085ab289c500d3c4c8f26))


### Documentation

* extract shared review methodology to knowledge file ([#1710](https://github.com/bdfinst/agentic-dev-team/issues/1710)) ([4aa6c02](https://github.com/bdfinst/agentic-dev-team/commit/4aa6c02be880061c39b843d98920995853f97e01))

## [12.1.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v12.0.0...dev-team-v12.1.0) (2026-08-02)


### Features

* batch of 11 issue fixes across autoship, review gates, and content guards ([#1704](https://github.com/bdfinst/agentic-dev-team/issues/1704)) ([b9a4d86](https://github.com/bdfinst/agentic-dev-team/commit/b9a4d86f271e8f90c0fb804f9283aff6195b16ce))

## [12.0.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v11.3.1...dev-team-v12.0.0) (2026-08-01)


### ⚠ BREAKING CHANGES

* **agents:** correctness-review's eval-corpus contract changes — cr-clean-baseline.json's expectedStatus flips from "pass" to "warn" now that category 6 can detect the two unprobed runtime claims already present in that fixture's target file. Per issue #101's eval-corpus-is-the-semver- contract convention, a flipped verdict in an existing fixture is a breaking change to the agent's observable behavior, not a patch.

### Bug Fixes

* **agents:** add correctness-review's 6th/7th detect categories and protocol ([#1697](https://github.com/bdfinst/agentic-dev-team/issues/1697)) ([516cad0](https://github.com/bdfinst/agentic-dev-team/commit/516cad02417d6ffd8b115cf6ad454a41c5e26a0f)), closes [#1639](https://github.com/bdfinst/agentic-dev-team/issues/1639)
* **agents:** settle category as the canonical finding taxonomy field ([#1693](https://github.com/bdfinst/agentic-dev-team/issues/1693)) ([2f877e0](https://github.com/bdfinst/agentic-dev-team/commit/2f877e013187c04d0583eb8f3f4b31791a882d67)), closes [#1639](https://github.com/bdfinst/agentic-dev-team/issues/1639)
* **ci:** raise the shipped Python floor from 3.8 to 3.10 ([#1682](https://github.com/bdfinst/agentic-dev-team/issues/1682)) ([6230ae8](https://github.com/bdfinst/agentic-dev-team/commit/6230ae8aa7a88a586ad8b236af640bb152ab0b42))
* **hooks:** harden the review-gate multi-line-literal normalizer ([#1677](https://github.com/bdfinst/agentic-dev-team/issues/1677)) ([7f3378d](https://github.com/bdfinst/agentic-dev-team/commit/7f3378d96d99451e16c62ca6ca0e6961e8211d22))
* **scripts:** revert Repowise's unexpected .claude/CLAUDE.md writes ([#1688](https://github.com/bdfinst/agentic-dev-team/issues/1688)) ([f224d91](https://github.com/bdfinst/agentic-dev-team/commit/f224d917361464d8ed97fa9c7bc364dd00a047fd)), closes [#1670](https://github.com/bdfinst/agentic-dev-team/issues/1670)
* **skills:** Repowise's CLAUDE.md write is intended, not a bug ([#1691](https://github.com/bdfinst/agentic-dev-team/issues/1691)) ([be22cc8](https://github.com/bdfinst/agentic-dev-team/commit/be22cc897322e5d48c00f28873ae7e75269b6365)), closes [#1670](https://github.com/bdfinst/agentic-dev-team/issues/1670)
* **skills:** resolve shipped-script paths and portability, batch 2 ([#1683](https://github.com/bdfinst/agentic-dev-team/issues/1683)) ([f88cdb5](https://github.com/bdfinst/agentic-dev-team/commit/f88cdb58bfd119af79885ba746b06ee8eaf97f65))
* **tests:** widen bare-invocation guard and quote CLAUDE_PLUGIN_ROOT expansions ([#1687](https://github.com/bdfinst/agentic-dev-team/issues/1687)) ([e2e3879](https://github.com/bdfinst/agentic-dev-team/commit/e2e38793bfe0b4050214dc0f34e3aa997e9066eb))


### Miscellaneous

* **scripts:** clean up recon and token-efficiency script nits ([#1680](https://github.com/bdfinst/agentic-dev-team/issues/1680)) ([50eb3c7](https://github.com/bdfinst/agentic-dev-team/commit/50eb3c7b751962d32c72bd49968c59ee6b0f8acb)), closes [#1651](https://github.com/bdfinst/agentic-dev-team/issues/1651)

## [11.3.1](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v11.3.0...dev-team-v11.3.1) (2026-08-01)


### Features

* **evals:** fix 8 more evals/expected/*.json fixture pointers still saying .js for .ts fixtures ([#1641](https://github.com/bdfinst/agentic-dev-team/issues/1641)) ([03742a2](https://github.com/bdfinst/agentic-dev-team/commit/03742a205d9f109ff2c3b38908001b708511e650))


### Bug Fixes

* **agents:** ship four agents' Implemented-by scripts inside the plugin ([#1647](https://github.com/bdfinst/agentic-dev-team/issues/1647)) ([441a9ec](https://github.com/bdfinst/agentic-dev-team/commit/441a9ecae24a64b8ef8cf71a725faf7ba9a91be0)), closes [#1636](https://github.com/bdfinst/agentic-dev-team/issues/1636)
* **hooks:** fix stacked heredoc opener and closer whitespace bugs in normalizer ([#1659](https://github.com/bdfinst/agentic-dev-team/issues/1659)) ([8551a79](https://github.com/bdfinst/agentic-dev-team/commit/8551a799533c69de3c42f8b296cda092752a1e72)), closes [#1638](https://github.com/bdfinst/agentic-dev-team/issues/1638)
* **skills:** /setup's mutmut install and version probes cannot succeed ([#1673](https://github.com/bdfinst/agentic-dev-team/issues/1673)) ([f7afbd7](https://github.com/bdfinst/agentic-dev-team/commit/f7afbd75436e28d0a403e27f20dad2080fdb945c))
* **skills:** pin the scheduled-wake-up calling contract for long-running jobs ([#1643](https://github.com/bdfinst/agentic-dev-team/issues/1643)) ([42d2223](https://github.com/bdfinst/agentic-dev-team/commit/42d2223c800f8c431f0f254d38387e66a582bb78))
* **skills:** six shipped skills invoke scripts by bare relative paths ([#1658](https://github.com/bdfinst/agentic-dev-team/issues/1658)) ([5a20f7a](https://github.com/bdfinst/agentic-dev-team/commit/5a20f7ab787ad56278d0516109834174e0942623)), closes [#1637](https://github.com/bdfinst/agentic-dev-team/issues/1637)

## [11.3.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v11.2.0...dev-team-v11.3.0) (2026-07-31)


### Features

* **evals:** fix js-fp-review eval-corpus hygiene gaps and repair issue-1620 fallout ([#1632](https://github.com/bdfinst/agentic-dev-team/issues/1632)) ([35df9b4](https://github.com/bdfinst/agentic-dev-team/commit/35df9b463d1e4bde00daea8de2eab5a0970162b2))
* **harness:** reduce review-agent re-review churn — all six [#1623](https://github.com/bdfinst/agentic-dev-team/issues/1623) slices ([#1631](https://github.com/bdfinst/agentic-dev-team/issues/1631)) ([cbee175](https://github.com/bdfinst/agentic-dev-team/commit/cbee1753cc11e431982225bcadfeb7113f0ba861))


### Bug Fixes

* **tests:** stop change_impact's real-diff test asserting on the current branch ([#1640](https://github.com/bdfinst/agentic-dev-team/issues/1640)) ([c807435](https://github.com/bdfinst/agentic-dev-team/commit/c80743574eae6d2c4b83c771677b07c2b40a894c))

## [11.2.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v11.1.1...dev-team-v11.2.0) (2026-07-31)


### Features

* **agents:** extend js-fp-review with Mostly Adequate Guide concepts ([#1619](https://github.com/bdfinst/agentic-dev-team/issues/1619)) ([bcfe35a](https://github.com/bdfinst/agentic-dev-team/commit/bcfe35aae02cdb552668900e31584c1fe17e2d5b))


### Bug Fixes

* **mutation-kill:** resolve six review findings from PR [#1600](https://github.com/bdfinst/agentic-dev-team/issues/1600) ([#1615](https://github.com/bdfinst/agentic-dev-team/issues/1615)) ([0facee8](https://github.com/bdfinst/agentic-dev-team/commit/0facee8d77d3b0fb480a2e4340e212ddcfe6fbd9))


### Code Refactoring

* **dev-team:** deduplicate knowledge across agents and skills ([#1617](https://github.com/bdfinst/agentic-dev-team/issues/1617)) ([dd750da](https://github.com/bdfinst/agentic-dev-team/commit/dd750da923280c087afc1382feba6a181dd72b41))

## [11.1.1](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v11.1.0...dev-team-v11.1.1) (2026-07-31)


### Bug Fixes

* **code-review:** review agents confabulate a missing diff instead of reporting the gap ([#1595](https://github.com/bdfinst/agentic-dev-team/issues/1595)) ([bdcc178](https://github.com/bdfinst/agentic-dev-team/commit/bdcc17864a877db294cb16cbd6256a811ae9a968)), closes [#1591](https://github.com/bdfinst/agentic-dev-team/issues/1591)
* **mutation-kill:** scope git commit/revert integrity, sanitize sln path, harden survivor-kill loop ([#1599](https://github.com/bdfinst/agentic-dev-team/issues/1599)) ([5343af1](https://github.com/bdfinst/agentic-dev-team/commit/5343af1b6a0c50e5073cd7e65f46c3ab8efc7f68))


### Code Refactoring

* **mutation-kill:** extract shared subprocess-timeout-and-log helper ([#1597](https://github.com/bdfinst/agentic-dev-team/issues/1597)) ([96c1b33](https://github.com/bdfinst/agentic-dev-team/commit/96c1b33ab9607aa7487f7fe348af63b631203144)), closes [#1593](https://github.com/bdfinst/agentic-dev-team/issues/1593)


### Miscellaneous

* **code-review:** deterministic pre-pass, fix-loop triage, de-dup mutation-kill git tests ([#1612](https://github.com/bdfinst/agentic-dev-team/issues/1612)) ([c9907f9](https://github.com/bdfinst/agentic-dev-team/commit/c9907f9b32c1e552423ec077a32fb04a8ae3c4b3))
* **orchestrator:** warn that disjoint final files don't excuse worktree isolation ([#1613](https://github.com/bdfinst/agentic-dev-team/issues/1613)) ([643aad2](https://github.com/bdfinst/agentic-dev-team/commit/643aad2ee3b81db6fcbbd468f9d70b33b5ec12ad)), closes [#1609](https://github.com/bdfinst/agentic-dev-team/issues/1609)

## [11.1.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v11.0.0...dev-team-v11.1.0) (2026-07-30)


### Features

* **mutation-kill:** reuse an available baseline mutation report for Round 1 ([#1565](https://github.com/bdfinst/agentic-dev-team/issues/1565)) ([f88a9e9](https://github.com/bdfinst/agentic-dev-team/commit/f88a9e9d7d28ec9b2b0b1991335951b5ff2a43d5))


### Bug Fixes

* **mutation-kill:** --headless mode auto-commits LLM-generated test code with no content vetting ([#1589](https://github.com/bdfinst/agentic-dev-team/issues/1589)) ([54197e0](https://github.com/bdfinst/agentic-dev-team/commit/54197e08de1661f26baf37ef3a32e7e709f20196))
* **mutation-kill:** add missing subprocess timeouts, fix xdist races, clamp budget_seconds ([#1592](https://github.com/bdfinst/agentic-dev-team/issues/1592)) ([cf5d1a7](https://github.com/bdfinst/agentic-dev-team/commit/cf5d1a764bb2c9f9d13d18203421157e3245ea22)), closes [#1572](https://github.com/bdfinst/agentic-dev-team/issues/1572) [#1574](https://github.com/bdfinst/agentic-dev-team/issues/1574) [#1578](https://github.com/bdfinst/agentic-dev-team/issues/1578) [#1549](https://github.com/bdfinst/agentic-dev-team/issues/1549)
* **mutation-kill:** ask the operator before degrading on time budget alone ([#1552](https://github.com/bdfinst/agentic-dev-team/issues/1552)) ([cc6cd27](https://github.com/bdfinst/agentic-dev-team/commit/cc6cd27df3603a28c063af58bcab90e3141f858e))


### Code Refactoring

* **mutation-kill:** extract round-runner + split loop module ([#1586](https://github.com/bdfinst/agentic-dev-team/issues/1586)) ([40bf112](https://github.com/bdfinst/agentic-dev-team/commit/40bf1127e2f58e0c11f86f981673a59cf3f9f00d))
* **mutation-report:** split parse_mutmut_junitxml's per-testcase status/dict-assembly logic ([#1587](https://github.com/bdfinst/agentic-dev-team/issues/1587)) ([4c914aa](https://github.com/bdfinst/agentic-dev-team/commit/4c914aa7ec3e3a508ed7fe07485fde6b8a284886))


### Performance Improvements

* **mutation-kill:** add timeouts to long-running subprocess.run calls ([#1576](https://github.com/bdfinst/agentic-dev-team/issues/1576)) ([7854dce](https://github.com/bdfinst/agentic-dev-team/commit/7854dce4f5002618d2c26bef6c96271793d1d2fd))


### Documentation

* document TaskCreate/ScheduleWakeup tool contracts + parallel-build git-race guidance ([#1594](https://github.com/bdfinst/agentic-dev-team/issues/1594)) ([35277e9](https://github.com/bdfinst/agentic-dev-team/commit/35277e9c1b1ff8447ba4bfd8a88c175abe3d423f)), closes [#1546](https://github.com/bdfinst/agentic-dev-team/issues/1546) [#1548](https://github.com/bdfinst/agentic-dev-team/issues/1548) [#1571](https://github.com/bdfinst/agentic-dev-team/issues/1571)


### Miscellaneous

* **mutation-feasibility-gate:** type Decision.outcome as an Enum and group probe params ([#1575](https://github.com/bdfinst/agentic-dev-team/issues/1575)) ([29e6113](https://github.com/bdfinst/agentic-dev-team/commit/29e611350581a69e3ecb3b30e8854984b2f45d91))
* **mutation-kill:** consolidate identical dotnet_build_targets/dotnet_test_targets ([#1581](https://github.com/bdfinst/agentic-dev-team/issues/1581)) ([a4bcf09](https://github.com/bdfinst/agentic-dev-team/commit/a4bcf09ebd1c7b847707af33fa1afd1bfefe59d3))

## [11.0.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.25.1...dev-team-v11.0.0) (2026-07-29)


### ⚠ BREAKING CHANGES

* the svelte-review review agent is removed from the plugin. Projects relying on it should use a11y-review + component-architecture-review for Svelte files.

### Features

* **build:** default to sequential, make wide fan-out opt-in ([#1517](https://github.com/bdfinst/agentic-dev-team/issues/1517)) ([7da3139](https://github.com/bdfinst/agentic-dev-team/commit/7da31394443aa82aaebf2e367f22f3311567b551))
* **build:** gate inline review dispatch on diff domain via shared resolver ([#1527](https://github.com/bdfinst/agentic-dev-team/issues/1527)) ([1bf2647](https://github.com/bdfinst/agentic-dev-team/commit/1bf2647833a08c41901230ac717f96bf4eca22bf))
* **code-review:** adopt the shared select_lenses resolver in Step 3 ([#1533](https://github.com/bdfinst/agentic-dev-team/issues/1533)) ([379df81](https://github.com/bdfinst/agentic-dev-team/commit/379df8107d1fee9e97c01e087ea9a609cacd1c86))
* **cost-meter:** persist per-subagent cache tokens in the durable log ([#1532](https://github.com/bdfinst/agentic-dev-team/issues/1532)) ([3c56ceb](https://github.com/bdfinst/agentic-dev-team/commit/3c56ceba32c30ed94cee255b2e888be73c05579b))
* **cost-report:** measure context pollution separately from one-time token spend ([#1541](https://github.com/bdfinst/agentic-dev-team/issues/1541)) ([681fa6f](https://github.com/bdfinst/agentic-dev-team/commit/681fa6f645a0b9c8f08bda011a74b23973c98ef9)), closes [#1520](https://github.com/bdfinst/agentic-dev-team/issues/1520)
* remove the svelte-review agent from the plugin ([#1534](https://github.com/bdfinst/agentic-dev-team/issues/1534)) ([eb46568](https://github.com/bdfinst/agentic-dev-team/commit/eb4656829128514b0e35b778eb1b915e6e09a8a9))


### Bug Fixes

* **agents:** scope git staging/commit commands to touched files outside worktree isolation ([#1538](https://github.com/bdfinst/agentic-dev-team/issues/1538)) ([38beaa8](https://github.com/bdfinst/agentic-dev-team/commit/38beaa8ad362ab802c198271637bbbfc64b7fa39)), closes [#1519](https://github.com/bdfinst/agentic-dev-team/issues/1519)
* **gherkin-derive:** require endpoint-specific scenario titles ([#1528](https://github.com/bdfinst/agentic-dev-team/issues/1528)) ([e81955b](https://github.com/bdfinst/agentic-dev-team/commit/e81955bbf0a4a2d285566d993269bed7d65bd112)), closes [#1526](https://github.com/bdfinst/agentic-dev-team/issues/1526)
* **gherkin-scripts:** sanitize gherkin_stub_merge.py, widen bidi hardening ([#1530](https://github.com/bdfinst/agentic-dev-team/issues/1530)) ([5035e21](https://github.com/bdfinst/agentic-dev-team/commit/5035e210184b684c56abf93e57e653faf373a465)), closes [#1529](https://github.com/bdfinst/agentic-dev-team/issues/1529)


### Documentation

* **orchestrator:** state explicit rule against full-transcript subagent status checks ([#1539](https://github.com/bdfinst/agentic-dev-team/issues/1539)) ([43a0feb](https://github.com/bdfinst/agentic-dev-team/commit/43a0feb4cc572a7ae72ec1df34e788874676ad62)), closes [#1518](https://github.com/bdfinst/agentic-dev-team/issues/1518)
* **review:** add wave/review-agent fan-out consolidation guidance ([#1540](https://github.com/bdfinst/agentic-dev-team/issues/1540)) ([391fb24](https://github.com/bdfinst/agentic-dev-team/commit/391fb24b3f2ae33124beadb580d262b52422c033)), closes [#1521](https://github.com/bdfinst/agentic-dev-team/issues/1521)

## [10.25.1](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.25.0...dev-team-v10.25.1) (2026-07-28)


### Bug Fixes

* **hooks:** serialize hook state read-modify-write to close lost-update races ([#1507](https://github.com/bdfinst/agentic-dev-team/issues/1507)) ([2c1859e](https://github.com/bdfinst/agentic-dev-team/commit/2c1859e67c573230ea27a24053a6dc4047466b14)), closes [#1501](https://github.com/bdfinst/agentic-dev-team/issues/1501)
* **test-improve:** handle a malformed test-counts-before.json as absent in Phase 1 ([#1508](https://github.com/bdfinst/agentic-dev-team/issues/1508)) ([336f770](https://github.com/bdfinst/agentic-dev-team/commit/336f770cd262c27cca898d5d9cab953068a828ea)), closes [#1502](https://github.com/bdfinst/agentic-dev-team/issues/1502)

## [10.25.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.24.1...dev-team-v10.25.0) (2026-07-28)


### Features

* **coverage-baseline:** guard and persist baseline at the tracked path ([a5f2885](https://github.com/bdfinst/agentic-dev-team/commit/a5f28856d32641fadb7a31859a02522ca91beea1)), closes [#1491](https://github.com/bdfinst/agentic-dev-team/issues/1491)
* **coverage-delta:** append coverage-history.json under tracked data/ ([0aa2075](https://github.com/bdfinst/agentic-dev-team/commit/0aa2075c86fc9b539b08b28b8ae9d7e7c91c5213))
* **coverage-delta:** persist mutation-history.json under tracked data/ ([ff2799c](https://github.com/bdfinst/agentic-dev-team/commit/ff2799c947f9aeaa25f56f164cd80416917c2c3d))
* **coverage-delta:** read baseline-coverage.json from tracked data/ ([27ffd88](https://github.com/bdfinst/agentic-dev-team/commit/27ffd882c91c3826839267349712584777b5fd61))
* **quality-targets-converge:** read coverage-history.json from tracked data/ ([89a910e](https://github.com/bdfinst/agentic-dev-team/commit/89a910e1be37405f342aca4de915ed7df5b13df5))
* **quality-targets-converge:** read mutation-history.json from tracked data/, atomic write-back ([d69da67](https://github.com/bdfinst/agentic-dev-team/commit/d69da67d885f2e4e0625c9d6eb089c2f62f461a0))
* **test-improve:** capture Phase 2 baselines directly to tracked data/ ([8e8b193](https://github.com/bdfinst/agentic-dev-team/commit/8e8b193ed7ca796133efcfe1a641bb231681cdd7))


### Bug Fixes

* **hooks:** agent_dispatch_ledger never matches plugin-qualified subagent_type ([c9c1f99](https://github.com/bdfinst/agentic-dev-team/commit/c9c1f992fb9e38b17ca6ec11323da14bfa7eff8d))
* **lint:** clear repo-wide ruff debt so the pre-push gate is green ([d3e34a3](https://github.com/bdfinst/agentic-dev-team/commit/d3e34a3e31ba3dc1059c68819147182a809c63d0))
* **quality-targets-converge:** point gherkin-effectiveness rollup at tracked baselines ([90efe5f](https://github.com/bdfinst/agentic-dev-team/commit/90efe5f92a6f190d65213f301d5edc8f9ddaec05))
* **quality-targets-converge:** remove stale knob-7 opt-in language ([7bda2fd](https://github.com/bdfinst/agentic-dev-team/commit/7bda2fdf12445ba3670fcd234e492454ed387b35))
* **test-improve:** correct Phase 8's whole-repo-splice source description ([a685289](https://github.com/bdfinst/agentic-dev-team/commit/a6852895b0eb33f91b8a022bf0368972c69e3ae1))
* **test-improve:** correct two code-review findings from the final panel ([ba89d06](https://github.com/bdfinst/agentic-dev-team/commit/ba89d069c7cfdf08ba07d07ac07a04b2f242ad8b))
* **test-improve:** make the coverage-baseline cross-reference file-relative ([5236f28](https://github.com/bdfinst/agentic-dev-team/commit/5236f287b5f526c91ed8710497cdfb3d85b81360))
* **test-improve:** point Phase 5 coverage-history mention at tracked data/ ([318519b](https://github.com/bdfinst/agentic-dev-team/commit/318519b6dd4a67bf2108da4836079aefda0b4648))
* **test-improve:** remove Phase 9's now-redundant copy-report-data step ([24876a2](https://github.com/bdfinst/agentic-dev-team/commit/24876a2e83ce9a6fd8468ebb14bf87a3cbcb1aee))
* **tests:** resolve xdist parallel-worker races on shared /tmp and careful-state.json ([9887aee](https://github.com/bdfinst/agentic-dev-team/commit/9887aee9fa74395f9d2bb9bcb0f914d8507919cf))


### Documentation

* correct report-output-location.md's [#1412](https://github.com/bdfinst/agentic-dev-team/issues/1412) rationale wording ([eafe06b](https://github.com/bdfinst/agentic-dev-team/commit/eafe06b4e04bf68ecc4a07505553d162269ecd18))

## [10.24.1](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.24.0...dev-team-v10.24.1) (2026-07-28)


### Bug Fixes

* **project-init:** correct graphify/repowise setup docs and add missing gitignore rule ([2e6fa25](https://github.com/bdfinst/agentic-dev-team/commit/2e6fa254b62e2504692f812ce9485240354b54a0)), closes [#1483](https://github.com/bdfinst/agentic-dev-team/issues/1483) [#1484](https://github.com/bdfinst/agentic-dev-team/issues/1484) [#1486](https://github.com/bdfinst/agentic-dev-team/issues/1486) [#1487](https://github.com/bdfinst/agentic-dev-team/issues/1487)

## [10.24.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.23.0...dev-team-v10.24.0) (2026-07-27)


### Features

* **cd-test-architecture:** wire and test the Step 1 surface-coverage gate ([b6576db](https://github.com/bdfinst/agentic-dev-team/commit/b6576db9aae9443a85a8d3bd0cbaf094303f1051)), closes [#1464](https://github.com/bdfinst/agentic-dev-team/issues/1464)
* **hooks:** add fail-closed dispatch-ledger corroboration reader on metrics_query ([4fc90f9](https://github.com/bdfinst/agentic-dev-team/commit/4fc90f9ed6e4a9af1b0be4e1a26a12201a56fb1f))
* **hooks:** ledger genuine Agent-tool dispatches via a shared review-agent registry ([6741c30](https://github.com/bdfinst/agentic-dev-team/commit/6741c3040943c545f24239808ce65b2b7f3aaa16))


### Bug Fixes

* **hooks:** close dispatch-ledger forgery and subject-binding gaps found by security review ([b7f6379](https://github.com/bdfinst/agentic-dev-team/commit/b7f6379b638f692860e44ef3853dd6d890514b0c))
* **hooks:** close remaining gaps found by four more security review rounds ([0509271](https://github.com/bdfinst/agentic-dev-team/commit/0509271578d1a98e660f1c95d748dea297eeea65))
* **hooks:** require corroborating dispatch-ledger evidence for the review-passed gate ([524b578](https://github.com/bdfinst/agentic-dev-team/commit/524b5780b73254a5daf4371f265e4ff3dd073c87))
* **hooks:** route git commit -a / pathspec commits through the dispatch-ledger gate ([dca71c3](https://github.com/bdfinst/agentic-dev-team/commit/dca71c38af61f41382817c59ad796de791e10f7b)), closes [#1476](https://github.com/bdfinst/agentic-dev-team/issues/1476)
* **hooks:** stop referencing the retired agent_model_resolve.py hook ([48101c0](https://github.com/bdfinst/agentic-dev-team/commit/48101c0e901d8d01465c717a7a43b64674a9ae97)), closes [#1475](https://github.com/bdfinst/agentic-dev-team/issues/1475)
* **session-review:** version-tag telemetry and default to local-only analysis ([2d6bb63](https://github.com/bdfinst/agentic-dev-team/commit/2d6bb63f5f8011bb456dea607786256deacadf9b)), closes [#1471](https://github.com/bdfinst/agentic-dev-team/issues/1471) [#1480](https://github.com/bdfinst/agentic-dev-team/issues/1480)


### Code Refactoring

* **hooks:** extract shared doc-classification constants ([#1477](https://github.com/bdfinst/agentic-dev-team/issues/1477)) ([fe1699d](https://github.com/bdfinst/agentic-dev-team/commit/fe1699d52de9d58323a25c187ed43d5a00a14ca8))
* **hooks:** extract shared git safety flags ([#1477](https://github.com/bdfinst/agentic-dev-team/issues/1477)) ([5a73567](https://github.com/bdfinst/agentic-dev-team/commit/5a73567f3a82074a133b5858b97a5a1f0b03f2fd))
* **hooks:** split pre_commit_review.py's decision pipeline ([#1477](https://github.com/bdfinst/agentic-dev-team/issues/1477)) ([c9e75bc](https://github.com/bdfinst/agentic-dev-team/commit/c9e75bc37ffb7176aa3d8f39a05f3ecbc3ad5b45))
* **scripts:** parameterize gherkin_analysis_coverage_gate by heading level/section/categories ([97f8077](https://github.com/bdfinst/agentic-dev-team/commit/97f807752157674c8891bcf8b42f1fd212a25dc5))

## [10.23.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.22.0...dev-team-v10.23.0) (2026-07-27)


### Features

* **gherkin-derive:** dispatch two independent Gherkin quality review agents ([1b79dcf](https://github.com/bdfinst/agentic-dev-team/commit/1b79dcfbe154b1d9579a10b2b699c06669f368de))
* **gherkin-public:** dispatch two independent Gherkin quality review agents ([344ba73](https://github.com/bdfinst/agentic-dev-team/commit/344ba7335f8c9208890ecc96f36f55b3b7f8fd2b)), closes [#1452](https://github.com/bdfinst/agentic-dev-team/issues/1452)
* **gherkin-quality-review:** add adversarial gap/balance review agent ([0639058](https://github.com/bdfinst/agentic-dev-team/commit/06390589eca0da8ea4133f93ebe86f324ae9d7b1))
* **gherkin-quality-review:** add runtime isolation check and calibration provenance ([f6ccee3](https://github.com/bdfinst/agentic-dev-team/commit/f6ccee3525df09519824f8701c6552af1ac54aef))
* **pr:** add a PR template and make the shipped /pr skill template-aware ([ce9037a](https://github.com/bdfinst/agentic-dev-team/commit/ce9037ac70bfc9432117d7595ab4f46a2a99ae5b)), closes [#1472](https://github.com/bdfinst/agentic-dev-team/issues/1472)
* rather than fix: per the repo's eval-corpus-semver contract. ([6866b43](https://github.com/bdfinst/agentic-dev-team/commit/6866b432508d2733584f865bb4e48a4e8e1b6fb2))
* **test-smell-review:** flag mocking of internal-to-component collaborators ([6866b43](https://github.com/bdfinst/agentic-dev-team/commit/6866b432508d2733584f865bb4e48a4e8e1b6fb2)), closes [#1451](https://github.com/bdfinst/agentic-dev-team/issues/1451)


### Bug Fixes

* **gherkin-derive:** make comprehensive codebase-wide analysis the default ([3a2710c](https://github.com/bdfinst/agentic-dev-team/commit/3a2710c6715543c14d6ce144c4805dba00c7f5dd))
* **gherkin-quality-review:** address real code-review findings before first PR ([3973f16](https://github.com/bdfinst/agentic-dev-team/commit/3973f16300800bc1520793707da88ca75344eed2))
* **gherkin-quality-review:** stop pinning a model snapshot in the isolation-check script ([e56f1b7](https://github.com/bdfinst/agentic-dev-team/commit/e56f1b7166a39116fbce906eb616d42e4e67fc54))
* **hooks:** rewrite SessionStart hooks as Python; fix repo-wide ruff findings ([b2c2544](https://github.com/bdfinst/agentic-dev-team/commit/b2c2544310852bd295ba74f90fdeaca2ea5abd2a))
* **lint:** remove redundant quoted type annotations (UP037) ([2a2d6ec](https://github.com/bdfinst/agentic-dev-team/commit/2a2d6ec7b867b55a507f3433b17ea92231f554b9)), closes [#1458](https://github.com/bdfinst/agentic-dev-team/issues/1458)
* **software-engineer:** surface test-double misuse guidance at authoring time ([5814df4](https://github.com/bdfinst/agentic-dev-team/commit/5814df4ba75c0558b26157ea1ee0e4d5af362862))
* **test-doubles:** address real code-review findings on internal-collaborator misuse ([23a86fd](https://github.com/bdfinst/agentic-dev-team/commit/23a86fd13321105b90608476b35e91762d0a36b8))


### Documentation

* **knowledge:** name internal-collaborator mocking as its own test-double misuse ([f9eb231](https://github.com/bdfinst/agentic-dev-team/commit/f9eb23144b47e956b9c1f89744f6b3ac97e9ccc9))

## [10.22.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.21.0...dev-team-v10.22.0) (2026-07-27)


### Features

* **apply-test-doubles:** add report-vs-target resolution and cd-test-architecture fallback ([94ab53c](https://github.com/bdfinst/agentic-dev-team/commit/94ab53c595bebdfa04bd34d06e537adafa11a47c))
* **apply-test-doubles:** apply Step 4b's decision logic by citation, with --component scoping ([9f07bb1](https://github.com/bdfinst/agentic-dev-team/commit/9f07bb150826cec30f21446c785c8f5ac960578a))
* **apply-test-doubles:** wire dispatch mechanics and register the new skill ([f2915c6](https://github.com/bdfinst/agentic-dev-team/commit/f2915c6fc3d98269325cd0a7a5b0b982efb2a4fc))


### Bug Fixes

* **apply-test-doubles:** clear stale Double-column tool name on revert ([198f717](https://github.com/bdfinst/agentic-dev-team/commit/198f717d570019d3cb3a75d08aec5e10365ceac8))
* **apply-test-doubles:** correct dispatch mechanics after 2nd review round ([7430fbf](https://github.com/bdfinst/agentic-dev-team/commit/7430fbf388f9bc2c32c06af3ba642ae62183ca38))
* **apply-test-doubles:** correct dispatch mechanics and 8 other review findings ([c31e06b](https://github.com/bdfinst/agentic-dev-team/commit/c31e06b365bd2c7fca000df9a0d705d957755741))

## [10.21.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.20.0...dev-team-v10.21.0) (2026-07-26)


### Features

* **cd-test-architecture:** add downstream-service branch to Step 4b ([532de15](https://github.com/bdfinst/agentic-dev-team/commit/532de154413fd8d179c91e69596e21ce4447882c))
* **cd-test-architecture:** add downstream-service branch to Step 4b (ownership-independent) ([8f3424c](https://github.com/bdfinst/agentic-dev-team/commit/8f3424ca50288363ddd4bea7ac92b1c2846a1833))
* **cd-test-architecture:** add downstream-service Story shapes ([2a62193](https://github.com/bdfinst/agentic-dev-team/commit/2a62193ddf19c38604135e20c3d08c38ede9184a))
* **cd-test-architecture:** add downstream-service Story shapes ([fa2fbf2](https://github.com/bdfinst/agentic-dev-team/commit/fa2fbf290fe8e5e1b5d135f2747944e42f340a3e))
* **cd-test-architecture:** add Step 4b build-vs-document scaffold ([6bf14aa](https://github.com/bdfinst/agentic-dev-team/commit/6bf14aadacb72a36f5d7f47bbf1bc2531ee12dd5))
* **cd-test-architecture:** add virtual-service-libraries knowledge file ([a4a81be](https://github.com/bdfinst/agentic-dev-team/commit/a4a81be1fa38e2f70cc7d862b9a21900a9d8e2e7))
* **cd-test-architecture:** branch Step 4b on testcontainers accept/decline for DB doubles ([45151e2](https://github.com/bdfinst/agentic-dev-team/commit/45151e2d3e2c0e177717beecc9b3445566cea7aa))
* **cd-test-architecture:** prefer virtual-service libraries over hand-rolled Fakes ([5d01bba](https://github.com/bdfinst/agentic-dev-team/commit/5d01bba1a23c48cb6f3571702c34172c2414f880))
* **cd-test-architecture:** record downstream-service ownership in Step 1's inventory ([eea24f0](https://github.com/bdfinst/agentic-dev-team/commit/eea24f0787f0b8ab09c6d014d7d4230f0ad80968))
* **cd-test-architecture:** show build/document status in the report template ([5fcce50](https://github.com/bdfinst/agentic-dev-team/commit/5fcce50865376f89283074ba1937d0dcb77ef45d))
* **cd-test-architecture:** write a test-double setup guide alongside the assessment report ([c2d4be9](https://github.com/bdfinst/agentic-dev-team/commit/c2d4be96b273b76b8bee2c7125c4127e4cfdd802))


### Bug Fixes

* **cd-test-architecture:** address code-review findings on downstream-service branch (iteration 1) ([ff867bb](https://github.com/bdfinst/agentic-dev-team/commit/ff867bb476a8797f99f908d71d53c332468ae2ac))
* **cd-test-architecture:** address code-review findings on redesign ([c29e62c](https://github.com/bdfinst/agentic-dev-team/commit/c29e62c19004fb6996b899ea4799224aaa069fd3))
* **cd-test-architecture:** address code-review findings on test-double setup guide ([fa0561e](https://github.com/bdfinst/agentic-dev-team/commit/fa0561e39d9bc618dd7dfc1dbf72e534f6e597d4))
* **cd-test-architecture:** address code-review findings on virtual-service-library preference ([3765432](https://github.com/bdfinst/agentic-dev-team/commit/376543277b869b033a32c59fa3eb79ab030a1e8f))
* **cd-test-architecture:** address review-fix iteration-2 findings on downstream-service branch ([be9e946](https://github.com/bdfinst/agentic-dev-team/commit/be9e946ece3878fd016eb71f00156d0af7a32049))
* **cd-test-architecture:** close code-review findings on Step 4b ([f462f56](https://github.com/bdfinst/agentic-dev-team/commit/f462f5699f218cb2d2b3e5ca9dd6509cc58c0eee))
* **cd-test-architecture:** close residual knowledge-file gaps ([8bb5148](https://github.com/bdfinst/agentic-dev-team/commit/8bb5148d4f381d6b8a8c998e08c7e21fcb92df47))
* **cd-test-architecture:** close round-4 correctness cleanups on Step 4b ([f5e7463](https://github.com/bdfinst/agentic-dev-team/commit/f5e7463d21c62fec6a0f91059ffc1687da56e7b3))
* **cd-test-architecture:** declare --yes, fix stale comment (round-5 cleanup) ([37aa6a5](https://github.com/bdfinst/agentic-dev-team/commit/37aa6a5e31231ecf42e2c595c61f3c08de5260ac))
* **cd-test-architecture:** propagate virtual-service-library preference to remaining files ([03f48ec](https://github.com/bdfinst/agentic-dev-team/commit/03f48ec90f6407f21598c563e42397f5fc91394f))
* **cd-test-architecture:** reconcile knowledge-file placement guidance ([e32798d](https://github.com/bdfinst/agentic-dev-team/commit/e32798d72c5127fa7f85688549a90739adc1d467))
* **cd-test-architecture:** resolve batching-shape and ambiguity-scope gaps ([9f65760](https://github.com/bdfinst/agentic-dev-team/commit/9f6576068760dd0099f7a10ba5ed435f3206bf4c))
* **cd-test-architecture:** resolve chat-only path gap and citation drift in setup guide ([483590d](https://github.com/bdfinst/agentic-dev-team/commit/483590d86e006bb91329025456064dfa1d0a291c))
* **knowledge:** correct stale pre-merge guidance to prefer virtual-service libraries ([4573c14](https://github.com/bdfinst/agentic-dev-team/commit/4573c1430cef65a6a4da3cad67a3cfa7aaf19fa5))
* **lint:** fix pre-existing ruff findings and rename N999 probe modules ([c37c995](https://github.com/bdfinst/agentic-dev-team/commit/c37c995a17ecda438267a873ac9e10b7339770d1)), closes [#1438](https://github.com/bdfinst/agentic-dev-team/issues/1438)
* **review-gate:** move .review-passed to .claude/memory/ for centralized artifacts ([40f7dfb](https://github.com/bdfinst/agentic-dev-team/commit/40f7dfb4b8732af037437c45f6223f03644632e9))
* **skills:** migrate remaining skills off the legacy reports/ path ([427e959](https://github.com/bdfinst/agentic-dev-team/commit/427e9591b93bf6e323eff6aa9e6d0c4c0d55ef1e)), closes [#1432](https://github.com/bdfinst/agentic-dev-team/issues/1432)


### Code Refactoring

* **cd-test-architecture:** collapse Step 4b to one three-way per-component ask ([e375f8a](https://github.com/bdfinst/agentic-dev-team/commit/e375f8ad6c5020d4f583d90896443a0194b9e56f))


### Miscellaneous

* **cd-test-architecture:** wip checkpoint for Step 4b scaffold (Step 1.1) ([e7a307d](https://github.com/bdfinst/agentic-dev-team/commit/e7a307d60f178c6225777f5bce1fda5e1266aac7))
* **knowledge:** reconcile remaining ownership-tiered placement wording ([cd276d1](https://github.com/bdfinst/agentic-dev-team/commit/cd276d1d79ecbccc30a04fd3b385cbd59b765900)), closes [#1444](https://github.com/bdfinst/agentic-dev-team/issues/1444)

## [10.20.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.19.1...dev-team-v10.20.0) (2026-07-25)


### Features

* **gherkin-derive:** detect and report possibly-stale retained scenarios ([4bd10be](https://github.com/bdfinst/agentic-dev-team/commit/4bd10be31a8aeb7aba574bd9db110a2ec42e41aa))
* **gherkin-derive:** headline bdd-runner completion state, reconcile with Phase 5 ([9d955af](https://github.com/bdfinst/agentic-dev-team/commit/9d955af9a53ac1a00568922da20978de4bde8fcf))
* **gherkin-derive:** read-before-write, merge existing .feature files ([2a489fb](https://github.com/bdfinst/agentic-dev-team/commit/2a489fbb5c372efa764e618b8cb2cbb2d4ff539c))
* **gherkin-derive:** wire failure-path gate into Step 6 and the Phase-3 human gate ([56ec6c2](https://github.com/bdfinst/agentic-dev-team/commit/56ec6c27538de0d86fd2ba0a490ac6d7fb791fbe))
* **hooks:** add artifact_paths category directory accessors ([52ca35a](https://github.com/bdfinst/agentic-dev-team/commit/52ca35a0f8b1ca93fa84128fa4597eb20576de15))
* **hooks:** add artifact_paths category_dir()/migrate_dir() for directory-level migration ([3eaec1e](https://github.com/bdfinst/agentic-dev-team/commit/3eaec1e4ab4be465902c277100d3a83913eff78b))
* **hooks:** add artifact_paths.dev_team_reports_dir() accessor ([4d5ea20](https://github.com/bdfinst/agentic-dev-team/commit/4d5ea207e88e869fbbccb9aa6f10afb128537789))
* **hooks:** add artifact_paths.project_root() git-root resolver ([7b1511f](https://github.com/bdfinst/agentic-dev-team/commit/7b1511f3b3ec013e1753f470f1348b1a418c638c))
* **hooks:** add artifact_paths.resolve_file() per-file migration ([beaa4af](https://github.com/bdfinst/agentic-dev-team/commit/beaa4afd3e38f4800a835dc326eabf781901ffbd))
* **hooks:** add home-scoped telemetry consent helper ([bbec3ad](https://github.com/bdfinst/agentic-dev-team/commit/bbec3ad628858021ad58899e178f56fac6809c2b))
* **hooks:** one-time notice for inert legacy telemetry signal ([a5e1543](https://github.com/bdfinst/agentic-dev-team/commit/a5e1543dbbcf39a406bbc5a130b2977a1129e61b))
* **scripts:** add gherkin_failure_path_gate coverage gate ([9f13654](https://github.com/bdfinst/agentic-dev-team/commit/9f1365435d2182973067c18c0a52ec3dc922ecbb))
* **scripts:** add gherkin_feature_merge module (parser, merge, CLI, stale-check) ([1a4b906](https://github.com/bdfinst/agentic-dev-team/commit/1a4b9064a8603e3bc257c7dbf7dabbbb4dcda82a))
* **test-improve:** track report data, fix stub merge resets, reorder phases for Gherkin signal ([1dd421e](https://github.com/bdfinst/agentic-dev-team/commit/1dd421ed52f1239c38c5d851783063d29fbea764))


### Bug Fixes

* **build:** bookkeeping allowlist covers .claude/-nested paths ([a7ea767](https://github.com/bdfinst/agentic-dev-team/commit/a7ea767e0a1a00268f7b32fe7d524246df5967c3))
* close code-review gaps in epic [#1406](https://github.com/bdfinst/agentic-dev-team/issues/1406)'s final documentation sweep ([23625d5](https://github.com/bdfinst/agentic-dev-team/commit/23625d5c20f17cb895d41123d5bb5a989062f264))
* close gaps found verifying the [#1406](https://github.com/bdfinst/agentic-dev-team/issues/1406) fix pass itself ([2bb310a](https://github.com/bdfinst/agentic-dev-team/commit/2bb310a172ed36db929e2632bf9d2e0f4b21a6d5))
* **code-review:** sliced-mode ledger/consolidate relocate to .dev-team-reports/ ([fb0c584](https://github.com/bdfinst/agentic-dev-team/commit/fb0c5842bfa093f57ef653db51c2454b557a1963))
* **docs:** dual-read fallback for cost-report/harness-audit's migrated metrics ([f900f6e](https://github.com/bdfinst/agentic-dev-team/commit/f900f6ee68ed6dc91cd3ff2da37abc47338a3d46))
* **docs:** home-scope artifact-usage.json references to ~/.claude/metrics/ ([8947168](https://github.com/bdfinst/agentic-dev-team/commit/894716800dd1f42e3632a746360cf9507e87b4a6))
* **gherkin-derive:** file-relative cross-references, regenerate skills index ([fa48fc2](https://github.com/bdfinst/agentic-dev-team/commit/fa48fc2dccb52865ad12d6bc29f0d403065e0fd4))
* **hooks:** close symlink, fail-open, and path-traversal gaps in artifact migration ([557fa7e](https://github.com/bdfinst/agentic-dev-team/commit/557fa7e7f931e6ad0fde83e0399fc49719fd83e4))
* **hooks:** default-off task/cost/session-learning writers, gated by telemetry consent ([cc00c6f](https://github.com/bdfinst/agentic-dev-team/commit/cc00c6f92b55d8f166a45481ec1bb8c514314c6b)), closes [#1407](https://github.com/bdfinst/agentic-dev-team/issues/1407)
* **hooks:** harden telemetry.py's marker file and log write-failure diagnostics ([7e91eb7](https://github.com/bdfinst/agentic-dev-team/commit/7e91eb76493c66add6a0d0c6929f3b9a2f6a6580))
* **hooks:** migrate remaining Stop/SubagentStop and shared-lib writers to shared helper ([098b98e](https://github.com/bdfinst/agentic-dev-team/commit/098b98e9289ca5bdf5c712026af2eaa20b2005b1))
* **hooks:** pre_commit_review gate-bypass-audit uses real project root ([983335f](https://github.com/bdfinst/agentic-dev-team/commit/983335fb537369b0eb6ed751b18f02f902ee7fb2))
* **hooks:** refactor-freeze guards use git-root resolution ([6021b45](https://github.com/bdfinst/agentic-dev-team/commit/6021b4536834cb79ef0aea082e556c18326b35d0))
* **hooks:** sweep production-code default paths to .claude/-nested locations ([03cc2f8](https://github.com/bdfinst/agentic-dev-team/commit/03cc2f89321327ba9b656ecfbdaaca57317a00ce))
* **hooks:** telemetry consent is config-file-only, home-scoped ([6e55811](https://github.com/bdfinst/agentic-dev-team/commit/6e558114d4f8e8faebafcddc82d57169a8300c3d))
* **project-init:** gitignore .mcp.json when Repowise is provisioned ([abca725](https://github.com/bdfinst/agentic-dev-team/commit/abca7251c80e027ae98f165a410fdef64c7d64f0)), closes [#1416](https://github.com/bdfinst/agentic-dev-team/issues/1416)
* relocate .gitignore rules for .claude/-nested paths and close AC11 gap ([06354e3](https://github.com/bdfinst/agentic-dev-team/commit/06354e3f19810a4f88cab7b05b5e31824732bf25))
* **scripts:** address issues surfaced by fix-loop re-verification ([57e17af](https://github.com/bdfinst/agentic-dev-team/commit/57e17af89046b586e83dd5e7231f7c52a3823218))
* **scripts:** extract shared _gherkin_text helper, fix error-message and naming findings ([8978d43](https://github.com/bdfinst/agentic-dev-team/commit/8978d43972e007e8782cf2867e73d5e9243359c6))
* **scripts:** lazy-resolve gherkin rollup default path; empty stale allowlist ([c398650](https://github.com/bdfinst/agentic-dev-team/commit/c39865057a843dbd59d6f5b133c5a00532c9d0bb))
* **scripts:** make gherkin_feature_merge's write atomic ([ccbb53a](https://github.com/bdfinst/agentic-dev-team/commit/ccbb53a93d5355d8cd08e4982f8ed847655f7998))
* **scripts:** resolve code-review findings in gherkin-derive tooling ([b7dd323](https://github.com/bdfinst/agentic-dev-team/commit/b7dd323c0589ac415f1c08b1d20f25f1b37e281c))
* **scripts:** stop gherkin_feature_merge from corrupting files without a trailing newline ([913050d](https://github.com/bdfinst/agentic-dev-team/commit/913050d25828e364b96f1c27ca95204e10e9642a))
* **skills:** migrate stale memory/ path refs, add missing skipped_duplicate_titles doc ([8eaedda](https://github.com/bdfinst/agentic-dev-team/commit/8eaeddaffd2ccf801c4b394951e394f0b6bbc292))


### Code Refactoring

* **scripts:** extract shared vendored-tree pruning helper ([160beed](https://github.com/bdfinst/agentic-dev-team/commit/160beed12bde89b7590f44b56047554d8e0d77bf))
* **scripts:** move _vendored_tree.py to scripts/lib/, align its callers ([f301f91](https://github.com/bdfinst/agentic-dev-team/commit/f301f91541d09662bedcb279d5a6a1dea804f4b1))
* **scripts:** simplify redundant line-number arithmetic, fix lint findings ([c934e67](https://github.com/bdfinst/agentic-dev-team/commit/c934e6787ceb6b7c6d19ebe77f70eda898b37bc4))


### Documentation

* add operator-facing artifact-migration guidance ([213ce2a](https://github.com/bdfinst/agentic-dev-team/commit/213ce2ac472ca34fc8f7fc162e2e130eb8a8a1dd))
* **build:** build-phase.json write instruction targets .claude/memory/ ([d7f645f](https://github.com/bdfinst/agentic-dev-team/commit/d7f645f58f00b0b33b4d91c14023fba4a54db151))
* **build:** gate review-value.jsonl on telemetry consent, relocate to .claude/metrics/ ([abc8169](https://github.com/bdfinst/agentic-dev-team/commit/abc8169a278198f4532c6290cb1f043add2f4844)), closes [#1408](https://github.com/bdfinst/agentic-dev-team/issues/1408)
* **code-review:** interactive write path targets .dev-team-reports/ ([3dcb6b1](https://github.com/bdfinst/agentic-dev-team/commit/3dcb6b1859bf3e9da74094159a251358ca009e2a))
* **dev-team:** fix stale bare metrics/ and reports/ path references ([a20b31a](https://github.com/bdfinst/agentic-dev-team/commit/a20b31a7fef67a784db83899a5d6cf43d7a78758))
* report-output-location describes consolidated .dev-team-reports/ ([ea8c28d](https://github.com/bdfinst/agentic-dev-team/commit/ea8c28d5a3e5ab963bbd90b5701d1e11f8f07d10))
* **review-agent:** write path targets .dev-team-reports/ ([c5c6c07](https://github.com/bdfinst/agentic-dev-team/commit/c5c6c07f9ff05b596495e0ccfbe1a4c75d7d8de7))
* **scripts:** document the merge command's TOCTOU limitation as a human decision ([1654c7c](https://github.com/bdfinst/agentic-dev-team/commit/1654c7ce0b1c4eeb1e6f0b9789d6907fb4335f7a))
* **setup:** Step 11 targets .claude/ and .dev-team-reports/, corrects stale env-var claims ([f58f125](https://github.com/bdfinst/agentic-dev-team/commit/f58f1253cffdf7ae0547a09ce884e50545ae9f14))
* sweep remaining DEV_TEAM_REPORTS/ references to .dev-team-reports/ ([9d13848](https://github.com/bdfinst/agentic-dev-team/commit/9d13848160a359d039cb5c200ed457275014c8aa))
* sweep remaining legacy artifact-path references repo-wide (Slice 7) ([1936759](https://github.com/bdfinst/agentic-dev-team/commit/1936759e4de7406b1e1c608083efe05922cb0dea))
* **telemetry:** document home-scoped consent-only on/off/status ([47b0485](https://github.com/bdfinst/agentic-dev-team/commit/47b0485abd259f5f3409774f205c0a91fc90c1f6))
* **test-improve:** describe gherkin-derive merge-and-report behavior ([0e84025](https://github.com/bdfinst/agentic-dev-team/commit/0e840259b578d0c7be987ee98d5b25ead118ffbf))
* **test-improve:** write-path instructions target .claude/ and .dev-team-reports/ domains ([9d15aa9](https://github.com/bdfinst/agentic-dev-team/commit/9d15aa9b349915573f3493e525161b370bb1d1d4))
* **triage:** write path targets .dev-team-reports/ ([6c5a32d](https://github.com/bdfinst/agentic-dev-team/commit/6c5a32d7c31aac8eb8116aa292630cfb2a35a2a2))


### Miscellaneous

* **knowledge:** rebuild index after gherkin-derive/test-improve SKILL.md edits ([beb13b7](https://github.com/bdfinst/agentic-dev-team/commit/beb13b78fc51d32229155e448a01d0f9dff63dea))

## [10.19.1](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.19.0...dev-team-v10.19.1) (2026-07-24)


### Bug Fixes

* unify MCP grant-check JSON schema and consolidate agent-audit docs ([261b760](https://github.com/bdfinst/agentic-dev-team/commit/261b760e6826e95c7c596572b943f1c00cc81c5d))


### Code Refactoring

* **test-improve:** simplify phase numbering to a flat sequence ([9489479](https://github.com/bdfinst/agentic-dev-team/commit/9489479f03ecdf0c7eb0c6a2900d1fb0c88c1cda))

## [10.19.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.18.2...dev-team-v10.19.0) (2026-07-24)


### Features

* add bdd-runner completion gate and security-assessment MCP tool checks ([155bb0e](https://github.com/bdfinst/agentic-dev-team/commit/155bb0edef8a8ed59c39416ae50474d4eefc1cf8))


### Bug Fixes

* address code-review findings for gherkin gate and dropped implementer behavior ([a9e6cb5](https://github.com/bdfinst/agentic-dev-team/commit/a9e6cb5f47c20d3f96e5cd7bf7de1dae3927703d))
* extract shared single-pass runner for MCP tool-grant check scripts ([966f79a](https://github.com/bdfinst/agentic-dev-team/commit/966f79ae34b33bace14b9be866c3cd4d60c89a1e)), closes [#1392](https://github.com/bdfinst/agentic-dev-team/issues/1392) [#1393](https://github.com/bdfinst/agentic-dev-team/issues/1393)
* reconcile security-assessment MCP tool roster with the roster main already applied ([75c3a13](https://github.com/bdfinst/agentic-dev-team/commit/75c3a13a333cdf1299b93aeb8d14f691484fbd3d))
* resolve 492 pre-existing ruff findings across the repo's Python code ([f71cf7d](https://github.com/bdfinst/agentic-dev-team/commit/f71cf7d7d4cec655925db469c68862abc3d8b9b3))
* **session-review:** correct two wrong step-number back-references (2b→3b, 0→1) and name Step 3 ([0f5ac36](https://github.com/bdfinst/agentic-dev-team/commit/0f5ac360b6bfe8407ff1112d99f5755b98fafbe0))
* **setup:** gitignore .review-passed and .mcp.json by default ([e7a018f](https://github.com/bdfinst/agentic-dev-team/commit/e7a018f1818e0a3d971dcffed670fad2f8fdf205))


### Documentation

* **cd-test-architecture:** name Step 2b/Step 1 in back-references ([27c9159](https://github.com/bdfinst/agentic-dev-team/commit/27c9159db43f953c8bce29fcff69ab5e823f6e1b))
* **docker-image-audit:** name Step 2b in the hadolint-limitations back-reference ([f8c54b0](https://github.com/bdfinst/agentic-dev-team/commit/f8c54b0e123788550dfd7efa40b3dc9b6e76c059))
* **test-evaluation:** name Step 2b and the cross-skill Step 3 in back-references ([f151980](https://github.com/bdfinst/agentic-dev-team/commit/f151980d2624110dc88adc2c186ddafc67de6341))


### Miscellaneous

* lint fix ([7712986](https://github.com/bdfinst/agentic-dev-team/commit/77129868cc31ed28177ca6a1beacaee7474274db))

## [10.18.2](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.18.1...dev-team-v10.18.2) (2026-07-23)


### Bug Fixes

* **coverage-delta,quality-targets-converge:** filter accepted survivors ([d9aa92d](https://github.com/bdfinst/agentic-dev-team/commit/d9aa92dd77b30f5a4b39fb3f5d81ecc5a6c67ea6))
* **hooks:** accumulate multi-tool usage into the turn-mark sentinel's tools_used list ([13eb4a0](https://github.com/bdfinst/agentic-dev-team/commit/13eb4a0e976336acc9acefcb8a8e41bcb080fdcd))
* **hooks:** close sentinel duplication, coercion bug, and read-modify-write race from code review ([94d779f](https://github.com/bdfinst/agentic-dev-team/commit/94d779f9e8b8a1fde414abd21ce0a344c260fcde))
* **hooks:** compose single- and multi-tool nudge messages with precedence-ordered cues ([671ee5c](https://github.com/bdfinst/agentic-dev-team/commit/671ee5c6a2a26f70df310443429dcf2ee12c25b6))
* **hooks:** read multi-family turn-mark sentinel; register Repowise PostToolUse matcher ([bc52091](https://github.com/bdfinst/agentic-dev-team/commit/bc52091dd6e0505b2272c000125b35108ce72270))
* **hooks:** route code-intelligence nudge across CodeGraph, Repowise, and Graphify ([843c43c](https://github.com/bdfinst/agentic-dev-team/commit/843c43c2647506080bf8f76574482aa59cf8c50d))
* **mutation-kill:** document accepted-survivor raw/adjusted score ([f0bbdc1](https://github.com/bdfinst/agentic-dev-team/commit/f0bbdc15014467df09bf30e274d058593d364ace))
* **mutation-testing:** add accepted-survivor status, reason, dual score ([8a8d7e7](https://github.com/bdfinst/agentic-dev-team/commit/8a8d7e77a94e5998346372f159c3581e5076d33d))


### Code Refactoring

* **hooks:** extract shared turn-identity lib, rename codegraph_nudge to code_intelligence_nudge ([4088d0d](https://github.com/bdfinst/agentic-dev-team/commit/4088d0d87b94cb7b37a0ec2539a3ecae6dd2803b))
* **hooks:** rename codegraph_turn_mark to code_intelligence_turn_mark, adopt turn-identity lib ([6b7d9c9](https://github.com/bdfinst/agentic-dev-team/commit/6b7d9c905d70b3b5584a9b87bcaa4886734dfd4a))


### Documentation

* **hooks:** fix cross-references and stale-ref test fixtures after the nudge-hook rename ([263e4ab](https://github.com/bdfinst/agentic-dev-team/commit/263e4aba607efcc61f8aa690c4c26e88288bab5f))
* **hooks:** rewrite the code-intelligence-nudge mechanism doc for three tools ([308e61b](https://github.com/bdfinst/agentic-dev-team/commit/308e61bfacd78cf94590ac34a2adafa4eb1e9b8c))
* **knowledge:** refresh CodeGraph/Repowise tool surfaces, add routing precedence guidance ([516621a](https://github.com/bdfinst/agentic-dev-team/commit/516621a1567b6b718fcbbf1985d84b8baa88d64b))


### Miscellaneous

* **hooks:** update registrations and cross-references for the renamed nudge hook ([305ab47](https://github.com/bdfinst/agentic-dev-team/commit/305ab4744d3bc4010934fb4904d9b09e7e1f4cf2))

## [10.18.1](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.18.0...dev-team-v10.18.1) (2026-07-23)


### Bug Fixes

* **mutation-kill:** protect the test file mutmut may corrupt; detect the Python 3.13+ pickle crash ([83d484c](https://github.com/bdfinst/agentic-dev-team/commit/83d484c0a4a178738ef04399172a4ec4940e9ce9))
* **mutation-kill:** restore os import dropped by main's ruff-wiring rebase ([bb30b21](https://github.com/bdfinst/agentic-dev-team/commit/bb30b2172cc20644bc8ced57169a5944caf2823f))
* **mutation-kill:** stop test_mutation_gate.py from leaking ADAPTER_* env into later tests ([ccfeaba](https://github.com/bdfinst/agentic-dev-team/commit/ccfeaba9886c54bc67cf820a415a12e5c181d719))
* relocate graphify's machine-specific settings.json hook path ([ffe5afe](https://github.com/bdfinst/agentic-dev-team/commit/ffe5afe74d0ed178a689857a94791079baeda5b8)), closes [#1367](https://github.com/bdfinst/agentic-dev-team/issues/1367)

## [10.18.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.17.0...dev-team-v10.18.0) (2026-07-23)


### Features

* **ci:** wire ruff check into ci-local.sh's pre-push gate ([e2ecbf4](https://github.com/bdfinst/agentic-dev-team/commit/e2ecbf434767b56f4862edcb3faef68d551960da)), closes [#1362](https://github.com/bdfinst/agentic-dev-team/issues/1362)

## [10.17.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.16.0...dev-team-v10.17.0) (2026-07-22)


### Features

* **mutation-kill:** extend the scripted mutant-kill loop to Python/mutmut ([8b12208](https://github.com/bdfinst/agentic-dev-team/commit/8b12208f2b8c78257b35f2cb75336094a6cd44e8))
* **setup:** wire python/mutmut into Step 6 mutation-tool installer ([763db3a](https://github.com/bdfinst/agentic-dev-team/commit/763db3a86e563205cb6203d2ccacdd74620838fd))


### Bug Fixes

* **mutation-kill:** revert the source file mutmut may leave mutated on crash ([08027a5](https://github.com/bdfinst/agentic-dev-team/commit/08027a577dfff1bcb3c85a076f48b01a83ef1423))
* **mutation:** mutmut adapter never detects survivors ([deaec42](https://github.com/bdfinst/agentic-dev-team/commit/deaec42cd36fd7a40e9957d576d750b433387261))

## [10.16.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.15.1...dev-team-v10.16.0) (2026-07-22)


### Features

* add agent-contract validator for frontmatter compliance ([0224d27](https://github.com/bdfinst/agentic-dev-team/commit/0224d274a29e6b54562a6d87359d20cd2ac7469b))
* add CodeGraph/Repowise guidance to apply-fixes skill ([52ebbb1](https://github.com/bdfinst/agentic-dev-team/commit/52ebbb1b283ffc601beff68982ced5cce0018b76))
* add CodeGraph/Repowise guidance to build skill ([fd3156d](https://github.com/bdfinst/agentic-dev-team/commit/fd3156d6eb19628f7b82e7daf10a1c3d46ee470d))
* add CodeGraph/Repowise guidance to cd-test-architecture skill ([816eabf](https://github.com/bdfinst/agentic-dev-team/commit/816eabf07846a0732fec349f4a242223e514b780))
* add CodeGraph/Repowise guidance to ci-debugging skill ([d40af80](https://github.com/bdfinst/agentic-dev-team/commit/d40af80c65750db58ccccc8f0bb868a67634b99c))
* add CodeGraph/Repowise guidance to domain-analysis skill ([540e922](https://github.com/bdfinst/agentic-dev-team/commit/540e92231cdde81d8b061520ad1d3e2f4d05850d))
* add CodeGraph/Repowise guidance to farley-score skill ([c508f64](https://github.com/bdfinst/agentic-dev-team/commit/c508f6486ef322feab3a80e3abe3134596013c2d))
* add CodeGraph/Repowise guidance to feature-file-validation skill ([12f2075](https://github.com/bdfinst/agentic-dev-team/commit/12f2075a74d4038820b51800626880e56e2b5ea9))
* add CodeGraph/Repowise guidance to gherkin-public skill ([afda86e](https://github.com/bdfinst/agentic-dev-team/commit/afda86eb9ce6649e7256b653d949948a3e362860))
* add CodeGraph/Repowise guidance to hexagonal-architecture skill ([2582717](https://github.com/bdfinst/agentic-dev-team/commit/2582717029cd18af9d1013c2e329fc3983c433ec))
* add CodeGraph/Repowise guidance to legacy-code skill ([49ba470](https://github.com/bdfinst/agentic-dev-team/commit/49ba470f72e45dabc7c74cef5cabf2600d1aed9d))
* add CodeGraph/Repowise guidance to mutation-testing skill ([ab4dc41](https://github.com/bdfinst/agentic-dev-team/commit/ab4dc4127ac391404ccee3332c3ef936ccab7161))
* add CodeGraph/Repowise guidance to plan skill ([1e39bd7](https://github.com/bdfinst/agentic-dev-team/commit/1e39bd7ca4454c1d253429b0bde42c7b5f5c3cd9))
* add CodeGraph/Repowise guidance to quality-targets-converge skill ([0118479](https://github.com/bdfinst/agentic-dev-team/commit/01184792e7e7a9e2c582f4af292a41ef03ac9e64))
* add CodeGraph/Repowise guidance to semantic-duplication-scan skill ([271da25](https://github.com/bdfinst/agentic-dev-team/commit/271da25e7b9177fa0b1bbed4a18cbc3e57295784))
* add CodeGraph/Repowise guidance to semantic-scan skill ([ce2c38d](https://github.com/bdfinst/agentic-dev-team/commit/ce2c38d7de74cbff65049fb818f2b39ef1ec69ba))
* add CodeGraph/Repowise guidance to systematic-debugging skill ([3f59646](https://github.com/bdfinst/agentic-dev-team/commit/3f59646676476eb31c79efa68e0af0567c6e97e8))
* add CodeGraph/Repowise guidance to test-audit-disable skill ([8db5ef7](https://github.com/bdfinst/agentic-dev-team/commit/8db5ef7d77e4cd624d1aa7eb8d9cb8ed98f61427))
* add CodeGraph/Repowise guidance to test-design-advisor skill ([f3d3a2e](https://github.com/bdfinst/agentic-dev-team/commit/f3d3a2ed12e37187b9dc64e56ab097f250755cf2))
* add CodeGraph/Repowise guidance to test-health skill ([f200cc3](https://github.com/bdfinst/agentic-dev-team/commit/f200cc307deda15811e1756b86a14771fce4c0be))
* add CodeGraph/Repowise guidance to ubiquitous-language skill ([14168e9](https://github.com/bdfinst/agentic-dev-team/commit/14168e90da5fe64393b13eecde32e76f5c036ccd))
* add diff-size fast path to /code-review agent eligibility ([#1339](https://github.com/bdfinst/agentic-dev-team/issues/1339)) ([cbcf779](https://github.com/bdfinst/agentic-dev-team/commit/cbcf779afb8886faa9878d06e969347e66598398))
* discover async/event/scheduled surfaces in gherkin-derive ([2b89255](https://github.com/bdfinst/agentic-dev-team/commit/2b892554c2b352b04d776934b2cd6c2095bb46b3))
* don't treat existing tests as ground truth in gherkin-derive ([c738611](https://github.com/bdfinst/agentic-dev-team/commit/c73861197ce294b4f21228250915af6586ef75eb))
* ground gherkin-derive failure scenarios in real code branches ([19a6ad3](https://github.com/bdfinst/agentic-dev-team/commit/19a6ad3f71a2387f1ad0528fa1066f6bdc466649))
* measure effectiveness of gherkin-derive scenarios ([282bc0a](https://github.com/bdfinst/agentic-dev-team/commit/282bc0a6d815e54c92b8d6f956a8db0d2ba22787))
* migrate agent frontmatter to native model: and effort: high ([e8fa54b](https://github.com/bdfinst/agentic-dev-team/commit/e8fa54b0a14302173ebe3d81f013438554e174b5))
* prefer CodeGraph/Repowise for gherkin-derive discovery and grounding ([d23d524](https://github.com/bdfinst/agentic-dev-team/commit/d23d524b62f8c9fbe72efdb2e2a5bb65bdb27b0d))
* require and assign color: on every agent per the fleet rule ([#1334](https://github.com/bdfinst/agentic-dev-team/issues/1334)) ([677c805](https://github.com/bdfinst/agentic-dev-team/commit/677c805453a25d94150838943bd6b0d93c289a94))
* require skills: preload and memory: project on qualifying agents ([#1335](https://github.com/bdfinst/agentic-dev-team/issues/1335)) ([e256120](https://github.com/bdfinst/agentic-dev-team/commit/e256120a0dd6b25f6de48c81ded5f454540d4d62))
* wire agent-contract validator into agent-audit, drop agent-eval calibration mode ([6ef5f6e](https://github.com/bdfinst/agentic-dev-team/commit/6ef5f6e796ac38b9a189ccfc5491ac63108ee598))


### Bug Fixes

* address /build Step 6 backstop review findings on the fleet-conventions PR ([73c45df](https://github.com/bdfinst/agentic-dev-team/commit/73c45df1a59cc92a6302b162ee4854329c197cb2))
* make doc-review defer to agent-contract.json over stale checker constants ([ed36077](https://github.com/bdfinst/agentic-dev-team/commit/ed3607756faed9124d98b90cb5762fef165878a2)), closes [#1340](https://github.com/bdfinst/agentic-dev-team/issues/1340)
* repair dead links to the retired model-routing docs ([57fd823](https://github.com/bdfinst/agentic-dev-team/commit/57fd8237e2927b863755e62b84f57f1d6b9c552d))
* require fresh, correctly-scoped citations in the shared review-agent evidence check ([9bee9bc](https://github.com/bdfinst/agentic-dev-team/commit/9bee9bca28e59383cb1842e1de538c4f61297c6b)), closes [#1342](https://github.com/bdfinst/agentic-dev-team/issues/1342)
* reword /build's dangling /verify references to describe the pattern ([311f623](https://github.com/bdfinst/agentic-dev-team/commit/311f623556cf7082fa30b11659d78fbfaef54cc3)), closes [#1341](https://github.com/bdfinst/agentic-dev-team/issues/1341)
* reword plan-review-acceptance TDD Step Traceability to Code-First terms ([1654c8e](https://github.com/bdfinst/agentic-dev-team/commit/1654c8e9244271c3135c08f1d42895073d0c0312)), closes [#1337](https://github.com/bdfinst/agentic-dev-team/issues/1337)


### Code Refactoring

* convert implementer/spec-reviewer/quality-reviewer prompt templates to registered agents ([4056fb5](https://github.com/bdfinst/agentic-dev-team/commit/4056fb57913e74fd34222280e3c2e4b076db049f))
* convert plan-review personas from prompt templates to registered agents ([9096cfe](https://github.com/bdfinst/agentic-dev-team/commit/9096cfe53ceefee98c705f4be809dba555c120be))
* wildcard the codegraph MCP tool grant in agent frontmatter ([#1325](https://github.com/bdfinst/agentic-dev-team/issues/1325)) ([f381dca](https://github.com/bdfinst/agentic-dev-team/commit/f381dcaaea2f71f8a573b2f7619440718076bd02))


### Documentation

* generate the MkDocs nav from the docs tree via awesome-pages ([70319b3](https://github.com/bdfinst/agentic-dev-team/commit/70319b3c176f9d9a67fa3e090aa15568f27ba3c9)), closes [#1280](https://github.com/bdfinst/agentic-dev-team/issues/1280)


### Miscellaneous

* delete orphaned plan-reviewer coordinator persona ([#1331](https://github.com/bdfinst/agentic-dev-team/issues/1331)) ([21befa1](https://github.com/bdfinst/agentic-dev-team/commit/21befa1d55ff6560942c7a94d0f03185e6cb510c))
* move non-contract keys (cites, scope, enforcement) out of agent frontmatter into the body ([dc9ea06](https://github.com/bdfinst/agentic-dev-team/commit/dc9ea066a322c33988815e90b799821f8322d567)), closes [#1333](https://github.com/bdfinst/agentic-dev-team/issues/1333)
* retire band-to-model resolver hook, ladder, and calibration infrastructure ([72c965a](https://github.com/bdfinst/agentic-dev-team/commit/72c965a0c2a6732512dd12113820f6c54cf34fe8))

## [10.15.1](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.15.0...dev-team-v10.15.1) (2026-07-21)


### Documentation

* supersede ADR 0024 to allow versioned model IDs; relax routing test ([c3f0b4c](https://github.com/bdfinst/agentic-dev-team/commit/c3f0b4c2a55bb55c7d24a75cf8f882e437bebcf8))


### Miscellaneous

* drop dead legacy tier alias keys from model-routing.json ([3c18bc7](https://github.com/bdfinst/agentic-dev-team/commit/3c18bc716bbe2a76d987ef835c3e822168ff322a)), closes [#1268](https://github.com/bdfinst/agentic-dev-team/issues/1268)
* pin latest model versions in model-routing.json ([10d1f3a](https://github.com/bdfinst/agentic-dev-team/commit/10d1f3a49ea5790524c9e512da264746ed0a6345))

## [10.15.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.14.2...dev-team-v10.15.0) (2026-07-20)


### Features

* add unattended /setup --yes flag that auto-confirms install gates ([d1abe0a](https://github.com/bdfinst/agentic-dev-team/commit/d1abe0a9119d6994a9d61c990dc3de4b1b991eda)), closes [#1234](https://github.com/bdfinst/agentic-dev-team/issues/1234)
* gate low-yield review lenses by change shape in /code-review ([3653a64](https://github.com/bdfinst/agentic-dev-team/commit/3653a64e51ba127a298b8f8b0e1461c31597a3c3)), closes [#1254](https://github.com/bdfinst/agentic-dev-team/issues/1254)
* record severity and provenance in review-value.jsonl ([c1f71c2](https://github.com/bdfinst/agentic-dev-team/commit/c1f71c241ba5f6a436459a1a14fe6c00c6171cc6)), closes [#1256](https://github.com/bdfinst/agentic-dev-team/issues/1256) [#1257](https://github.com/bdfinst/agentic-dev-team/issues/1257)


### Bug Fixes

* /setup only installs tools that are missing ([afbc5d1](https://github.com/bdfinst/agentic-dev-team/commit/afbc5d15542344e981041008c7580566f36019a3)), closes [#1236](https://github.com/bdfinst/agentic-dev-team/issues/1236)
* suppress empty SubagentStop heartbeats in task metrics ([72abd97](https://github.com/bdfinst/agentic-dev-team/commit/72abd9715f331877f69f95608e515e7e684c7528)), closes [#1258](https://github.com/bdfinst/agentic-dev-team/issues/1258)
* tolerate review-agent schema drift in /code-review aggregator ([b43f0b4](https://github.com/bdfinst/agentic-dev-team/commit/b43f0b42c49573dec23129d9ecbe731738f6952f)), closes [#1261](https://github.com/bdfinst/agentic-dev-team/issues/1261)


### Documentation

* correct dev-team counts, split /test-improve reference, fill workflow gaps ([aae300a](https://github.com/bdfinst/agentic-dev-team/commit/aae300a9202549629701eed07b199d3b96672bc7))
* fix dev-team-process doc drift and split band calibration ([7b63352](https://github.com/bdfinst/agentic-dev-team/commit/7b6335260d40c63eadb684b317fb6a57c557a3e4))
* fix eval/session/codegraph/test/telemetry doc drift ([ffb765b](https://github.com/bdfinst/agentic-dev-team/commit/ffb765b26cff8e82f15e4b55830673543cccb3c1))
* lead dev-team plugin install page with "install, then /setup" ([900246a](https://github.com/bdfinst/agentic-dev-team/commit/900246a4908aee7ac9e52f8e0feaa5655d7779bb)), closes [#1231](https://github.com/bdfinst/agentic-dev-team/issues/1231)

## [10.14.2](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.14.1...dev-team-v10.14.2) (2026-07-20)


### Bug Fixes

* correct invalid hook schema that broke plugin load ([1b4cdd0](https://github.com/bdfinst/agentic-dev-team/commit/1b4cdd09420bd4de4ab4eea16bcd04937dd6a39e)), closes [#1227](https://github.com/bdfinst/agentic-dev-team/issues/1227)

## [10.14.1](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.14.0...dev-team-v10.14.1) (2026-07-20)


### Bug Fixes

* stop /project-init gating keyless Graphify build behind an API key ([e7d9bc1](https://github.com/bdfinst/agentic-dev-team/commit/e7d9bc1eb57fcae97516472ca6ae1afc298f1e48)), closes [#1224](https://github.com/bdfinst/agentic-dev-team/issues/1224)

## [10.14.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.13.0...dev-team-v10.14.0) (2026-07-20)


### Features

* add eval fixtures and floors coverage for uncalibratable agents; fix flapping fixtures ([56db482](https://github.com/bdfinst/agentic-dev-team/commit/56db48215f05c2aa9a90abd34ac65cfae945a57f))
* scope test-improve Phase 6 mutation validation to cumulative branch diff ([26040c9](https://github.com/bdfinst/agentic-dev-team/commit/26040c9b866d8157b5d58d6d3f16ad365c8b81eb))
* **skills:** add long-eval restart-durable eval skill ([c87dce4](https://github.com/bdfinst/agentic-dev-team/commit/c87dce41e86247fe0e6bff2d1cc86f62f096bad6))


### Bug Fixes

* bump routing map to Claude 5 family, add 5-family pricing, align staleness doc ([8591414](https://github.com/bdfinst/agentic-dev-team/commit/8591414fa72db2b6ed53d3f94b24c861c9be81bf))
* downgrade a11y-review to effort:low (calibration-verified) ([c04620d](https://github.com/bdfinst/agentic-dev-team/commit/c04620d459d8dd4069806d1dbd0547060bf5378e))
* downgrade component-architecture-review to effort:low (calibration-verified) ([ac14d08](https://github.com/bdfinst/agentic-dev-team/commit/ac14d089371624da1e1454e611eb115729555162))
* downgrade concurrency-review to effort:low (PROVISIONAL — pending [#1211](https://github.com/bdfinst/agentic-dev-team/issues/1211)) ([94efe6d](https://github.com/bdfinst/agentic-dev-team/commit/94efe6d8492cbb9cde0383594c28e548ef6df8ea))
* downgrade correctness-review to effort:medium (calibration-verified) ([06050bb](https://github.com/bdfinst/agentic-dev-team/commit/06050bb71e3f40f9b3a398fb8b6b286617b1bb8f))
* downgrade doc-review to effort:low (calibration-verified) ([b256248](https://github.com/bdfinst/agentic-dev-team/commit/b256248982638dda561ac567a49bc6b06e5746d1))
* downgrade performance-review to effort:low (calibration-verified) ([36f4549](https://github.com/bdfinst/agentic-dev-team/commit/36f4549cab7459825f58910d88ae4d119b5cfd05))
* downgrade refactor-opportunity-review to effort:low (calibration-verified) ([bd02f0a](https://github.com/bdfinst/agentic-dev-team/commit/bd02f0a0b1e4ec44caa5c24511c051520370d2d1))
* downgrade spec-compliance-review to effort:low (calibration-verified) ([31902b7](https://github.com/bdfinst/agentic-dev-team/commit/31902b7fb0979e26b285103cf8d69ad2ad7f2838))
* revert correctness-review to effort:high ([#1185](https://github.com/bdfinst/agentic-dev-team/issues/1185) re-confirmation failed) ([26a5b51](https://github.com/bdfinst/agentic-dev-team/commit/26a5b519f2b14647e7e2ebbf7ccee6764ca42ea1))
* snapshot results list before aliasing it into the checkpoint dict ([61eb9a2](https://github.com/bdfinst/agentic-dev-team/commit/61eb9a279a084dad668902bac651a55ddba8ccee))


### Documentation

* decouple calibration floor (consequence) from effort band ([8062f90](https://github.com/bdfinst/agentic-dev-team/commit/8062f90a83198593dde985e279904a0101e0feeb))

## [10.13.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.12.2...dev-team-v10.13.0) (2026-07-18)


### Features

* add /run-report command joining boundary/cost/workflow-state streams ([#1167](https://github.com/bdfinst/agentic-dev-team/issues/1167)) ([a5e4ef2](https://github.com/bdfinst/agentic-dev-team/commit/a5e4ef2d2755227a6fadf62b0c48f85114cc88eb))
* add typed/faceted query helper over metrics streams ([#1169](https://github.com/bdfinst/agentic-dev-team/issues/1169)) ([f493942](https://github.com/bdfinst/agentic-dev-team/commit/f493942082360c02de00af847e8b683e7e5fbfb1))
* hard per-iteration journal gate for autoship/ship loops ([#1168](https://github.com/bdfinst/agentic-dev-team/issues/1168)) ([9fa2d70](https://github.com/bdfinst/agentic-dev-team/commit/9fa2d708ade7d6a38b9b1b1ac01d76717c863219))
* workflow state-machine event stream + dwell-time derivation ([#1166](https://github.com/bdfinst/agentic-dev-team/issues/1166)) ([9215b2e](https://github.com/bdfinst/agentic-dev-team/commit/9215b2e602d0b8f058f2ad8663e389ebae8f42c6))


### Bug Fixes

* add --json machine-readable mode to /review-agent for reliable cross-model output ([c6aef13](https://github.com/bdfinst/agentic-dev-team/commit/c6aef13c68a69369213b8f1e7a08fcb3b4b5f7ee))
* record rubric effort-band decisions for progress-guardian and ui-ux-designer ([a9f94f5](https://github.com/bdfinst/agentic-dev-team/commit/a9f94f514d3ed72fedd504cd29895aa395646ee9))


### Documentation

* note Dependabot-PR secret-access caveat for telemetry CI gate ([66d5426](https://github.com/bdfinst/agentic-dev-team/commit/66d5426addde2da2a7b5db61ba52431dbf173249))


### Miscellaneous

* regenerate knowledge index after merging [#1166](https://github.com/bdfinst/agentic-dev-team/issues/1166)-[#1169](https://github.com/bdfinst/agentic-dev-team/issues/1169) ([cbd3dda](https://github.com/bdfinst/agentic-dev-team/commit/cbd3dda62847ba5d6809f9535a7273eea0cc2d96))
* **reports:** publish delegation-economics orchestration benchmark ([#1099](https://github.com/bdfinst/agentic-dev-team/issues/1099)) ([8d37283](https://github.com/bdfinst/agentic-dev-team/commit/8d37283bbee3ecf74fd3b305d8d4eb7f78d2b1e6))

## [10.12.2](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.12.1...dev-team-v10.12.2) (2026-07-18)


### Bug Fixes

* route plan-review personas by the medium effort band, not a hardcoded sonnet ([97f4943](https://github.com/bdfinst/agentic-dev-team/commit/97f4943098e1cdccca019e78dc7bfc0f54726bdb))
* trim orchestrator.md effort-band guidance to rubric-only and guard against agent-name drift ([edd1519](https://github.com/bdfinst/agentic-dev-team/commit/edd1519a7d6fe141337e3c0d3e96711a604d3efc))

## [10.12.1](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.12.0...dev-team-v10.12.1) (2026-07-18)


### Bug Fixes

* load plugin hooks via hooks/hooks.json and route subagent models by dispatch alias ([2bd06f3](https://github.com/bdfinst/agentic-dev-team/commit/2bd06f35cdb0a3ea1913f7c706f5ba2b602ebd12)), closes [#1178](https://github.com/bdfinst/agentic-dev-team/issues/1178)

## [10.12.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.11.0...dev-team-v10.12.0) (2026-07-18)


### Features

* **hooks:** per-agent-type cost attribution in the cost meter ([cb5fb7b](https://github.com/bdfinst/agentic-dev-team/commit/cb5fb7bb5f59206e030bea1b6f671f16d54f3fd6))
* **skills:** add orchestration-benchmark skill — pre-registered solo vs coordinated A/B protocol ([8e8776f](https://github.com/bdfinst/agentic-dev-team/commit/8e8776fa4d1bca6d30cfa8f2dbdb852d0dab9ae7))


### Documentation

* **adr:** record Claude-only model-routing boundary as a deliberate scope decision ([8cb3f85](https://github.com/bdfinst/agentic-dev-team/commit/8cb3f85c541b5cba44ef1dd9782520264e393c11)), closes [#1096](https://github.com/bdfinst/agentic-dev-team/issues/1096)


### Miscellaneous

* regenerate knowledge and skills indexes for Phase 0 instrumentation ([d70b6a8](https://github.com/bdfinst/agentic-dev-team/commit/d70b6a83075ea41faed99bf56b2741b862e103ef))

## [10.11.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.10.0...dev-team-v10.11.0) (2026-07-17)


### Features

* **build:** default parallel build concurrency to wave width bounded by cores ([a331cf0](https://github.com/bdfinst/agentic-dev-team/commit/a331cf04a8542cbc48468dde6e9ce00134e51603)), closes [#1170](https://github.com/bdfinst/agentic-dev-team/issues/1170)

## [10.10.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.9.1...dev-team-v10.10.0) (2026-07-17)


### Features

* **mutation-testing:** detect and classify xunit.v3 shim-breaking test constructs ([8908cd4](https://github.com/bdfinst/agentic-dev-team/commit/8908cd48a5e28859603174ee3a1a09069169e147))


### Bug Fixes

* **mutation-kill:** add shim-first feasibility gate before the loop ([a2e4e01](https://github.com/bdfinst/agentic-dev-team/commit/a2e4e01b6d123a2e6de04920e2990c83d7318731))
* **mutation-testing:** harden the v2 shim path and add the -t mtp coverage-off floor ([b3427a3](https://github.com/bdfinst/agentic-dev-team/commit/b3427a3552c0f4cc6be20f9612f0864614d1cd0f))

## [10.9.1](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.9.0...dev-team-v10.9.1) (2026-07-17)


### Bug Fixes

* **mutation-testing:** detect and surface Stryker coverage-capture failure ([8821f77](https://github.com/bdfinst/agentic-dev-team/commit/8821f770ea99241b87e89a12fc5f80fd8abedad4))

## [10.9.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.8.0...dev-team-v10.9.0) (2026-07-17)


### Features

* **test-improve:** --from-phase auto-detects resume point when no number given ([a8fe39f](https://github.com/bdfinst/agentic-dev-team/commit/a8fe39f66d170bd7fd40119ffe43d9d2828011fc)), closes [#1151](https://github.com/bdfinst/agentic-dev-team/issues/1151)


### Bug Fixes

* **project-init:** split Step 4c so keyless code-lookup pair decouples from key-gated Graphify ([88facec](https://github.com/bdfinst/agentic-dev-team/commit/88facec9d729ebc1e1dd11e661e6292485278a87)), closes [#1141](https://github.com/bdfinst/agentic-dev-team/issues/1141)
* **setup:** add --legacy-peer-deps fallback for npm install ERESOLVE ([9e6ae89](https://github.com/bdfinst/agentic-dev-team/commit/9e6ae89db29c61114668ba6e748249ffe800e4fd)), closes [#1142](https://github.com/bdfinst/agentic-dev-team/issues/1142)
* **setup:** stack-gate Step 6 mutation-tool install so wrong-stack probes can't fire ([93ecc7a](https://github.com/bdfinst/agentic-dev-team/commit/93ecc7a48028429fcd389d5b8c2490ef53775500)), closes [#1152](https://github.com/bdfinst/agentic-dev-team/issues/1152)
* **setup:** write stryker.config.mjs directly instead of interactive init ([f16e662](https://github.com/bdfinst/agentic-dev-team/commit/f16e662a58872d492b5c6b97d54990f50b225bf7)), closes [#1140](https://github.com/bdfinst/agentic-dev-team/issues/1140)
* **test-improve:** gate refactor steps on no-refactor mode at Phase 4b/5 ([9146cb5](https://github.com/bdfinst/agentic-dev-team/commit/9146cb594644282933b91a031fa189d8c79d2bb2)), closes [#1146](https://github.com/bdfinst/agentic-dev-team/issues/1146)

## [10.8.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.7.0...dev-team-v10.8.0) (2026-07-16)


### Features

* **mutation-testing:** add --headless claude --print generation to the kill loop ([32d4c47](https://github.com/bdfinst/agentic-dev-team/commit/32d4c470f40202ed07fae7dc8725ae8c4dcee524))
* **mutation-testing:** add config-driven survivor-kill loop mechanics ([82e6203](https://github.com/bdfinst/agentic-dev-team/commit/82e6203a616d82e6bc641658ad4393e997717931))
* **mutation-testing:** add generic Stryker shard-config generator ([d81d98b](https://github.com/bdfinst/agentic-dev-team/commit/d81d98b790a6d93daa7974021254efd1203959c0))
* **mutation-testing:** add honest-score mutation report module ([8b0b500](https://github.com/bdfinst/agentic-dev-team/commit/8b0b500a1b6b50bf008d9abbf492e7cab98a5c0b))
* **mutation-testing:** add sharded worktree pipeline with timeout-abort ([03d0e7e](https://github.com/bdfinst/agentic-dev-team/commit/03d0e7ec6aefebdd55eb821e7bec2a02fa0c9f81))
* **reports:** Slice 1 — Shared render module + bundled print stylesheet ([d1addba](https://github.com/bdfinst/agentic-dev-team/commit/d1addba568286e0e114a1fa3c5e57c68073eaae1))
* **reports:** Slice 2 — Standalone `/report-pdf` command ([ccd1a3f](https://github.com/bdfinst/agentic-dev-team/commit/ccd1a3f8f770e53724608f1c1a896b7d139e6d08))
* **reports:** Slice 3 — `--pdf` flag on the five report-producing skills ([afdeab5](https://github.com/bdfinst/agentic-dev-team/commit/afdeab5fdfbebabb8ed2f104def36560d528b4d0)), closes [#1114](https://github.com/bdfinst/agentic-dev-team/issues/1114)


### Bug Fixes

* **mutation-testing:** harden shard-setup path, bound streaming abort, dedupe report parsing ([5eda4bf](https://github.com/bdfinst/agentic-dev-team/commit/5eda4bf059571d17bf349b24fdc97f2483fd3d00))
* **mutation-testing:** stop pinning a model snapshot id in the kill loop ([fe2a76e](https://github.com/bdfinst/agentic-dev-team/commit/fe2a76e5d8444a15da0e84c8884788ce18c53f83))


### Code Refactoring

* **mutation-testing:** point mutation-kill agent at the migrated scripts ([2b90c44](https://github.com/bdfinst/agentic-dev-team/commit/2b90c449402a3b2f7645b49bd7af4d5336211929))

## [10.7.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.6.2...dev-team-v10.7.0) (2026-07-16)


### Features

* /ship resume guard detects already-shipped or in-flight issues ([b04c8f7](https://github.com/bdfinst/agentic-dev-team/commit/b04c8f78ee61d54623e7b3a1120a50c10ed09926)), closes [#1121](https://github.com/bdfinst/agentic-dev-team/issues/1121)
* all-or-none code-lookup tool install + non-review agent→tool mapping ([17f9451](https://github.com/bdfinst/agentic-dev-team/commit/17f9451b7f6c05030e5e4eb249b13719ceb4b2a7)), closes [#1108](https://github.com/bdfinst/agentic-dev-team/issues/1108)
* **code-review:** consolidate sliced findings with dedup and theme rollup ([fd37367](https://github.com/bdfinst/agentic-dev-team/commit/fd373678c0252d54968ea94f5320fcfeaefb2706))
* **code-review:** partition engine and activation policy for sliced review ([85f1d41](https://github.com/bdfinst/agentic-dev-team/commit/85f1d41fa4d88f90d40616aa7844805e91959d95))
* **code-review:** persist per-slice findings with progress ledger ([b2c8f58](https://github.com/bdfinst/agentic-dev-team/commit/b2c8f58a1ad5af3d212dfd3aa4ee1ffe14759434))
* **code-review:** reduced review panel for declarative slices ([1b1d816](https://github.com/bdfinst/agentic-dev-team/commit/1b1d816e7878723ffa71ef5fed2eba17ba94a5f7))
* **code-review:** resume interrupted sliced runs ([10a9cb5](https://github.com/bdfinst/agentic-dev-team/commit/10a9cb59dc9cee7a6673926349df451de692472f))
* install + build code-intelligence indexes in setup, disclose graphify key cost ([617c5a3](https://github.com/bdfinst/agentic-dev-team/commit/617c5a373ea2bcf8f2585f7971e82759c694ac6e)), closes [#1134](https://github.com/bdfinst/agentic-dev-team/issues/1134) [#1135](https://github.com/bdfinst/agentic-dev-team/issues/1135)
* **test-improve:** three-way mutation mode and opt-in baseline-metrics report ([dcf5d30](https://github.com/bdfinst/agentic-dev-team/commit/dcf5d30c883d26c92b2c5a9a3eb8080081a79219)), closes [#1126](https://github.com/bdfinst/agentic-dev-team/issues/1126)


### Bug Fixes

* /setup gitignores dev-team runtime artifact folders in target repos ([8f98fc7](https://github.com/bdfinst/agentic-dev-team/commit/8f98fc71f0ea08c578956c38cd2e5f577765ca66)), closes [#1101](https://github.com/bdfinst/agentic-dev-team/issues/1101)
* allow full pytest suite to run in one invocation ([eaaea0a](https://github.com/bdfinst/agentic-dev-team/commit/eaaea0a4b172677697d64f53a1979ebc668d0b86)), closes [#1120](https://github.com/bdfinst/agentic-dev-team/issues/1120)
* grant code-intelligence MCP tools to read-only review agents ([87d1895](https://github.com/bdfinst/agentic-dev-team/commit/87d18959590b96dbde403e08f9bdd7625f65ad34)), closes [#1102](https://github.com/bdfinst/agentic-dev-team/issues/1102)
* resolve agent knowledge-file paths via CLAUDE_PLUGIN_ROOT ([#1103](https://github.com/bdfinst/agentic-dev-team/issues/1103)) ([3118f80](https://github.com/bdfinst/agentic-dev-team/commit/3118f80594ece22235caa77633dee6ec3a5767bd))
* scope /pr code-review gate to branch diff instead of full repo ([3176cf5](https://github.com/bdfinst/agentic-dev-team/commit/3176cf508609c4c5f6802775418de861640bd501)), closes [#1122](https://github.com/bdfinst/agentic-dev-team/issues/1122)


### Documentation

* **code-review:** tighten sliced-mode docs and section-artifact schema ([11e9776](https://github.com/bdfinst/agentic-dev-team/commit/11e97760d9cec5c78949dc1c1fc29f6281b833ca))

## [10.6.2](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.6.1...dev-team-v10.6.2) (2026-07-15)


### Bug Fixes

* check Vitest coverage provider in coverage-baseline readiness ([a229d0a](https://github.com/bdfinst/agentic-dev-team/commit/a229d0a02d287301df96377393dbb0e28e2b59c5)), closes [#1089](https://github.com/bdfinst/agentic-dev-team/issues/1089)

## [10.6.1](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.6.0...dev-team-v10.6.1) (2026-07-15)


### Bug Fixes

* verify coverage-baseline readiness during /setup for JS/TS repos ([f2a8240](https://github.com/bdfinst/agentic-dev-team/commit/f2a8240ecf542014832d1c16ff361aee6e6fd379)), closes [#1086](https://github.com/bdfinst/agentic-dev-team/issues/1086)

## [10.6.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.5.0...dev-team-v10.6.0) (2026-07-14)


### Features

* add stryker-xunit-v2-shim skill and hook for xunit.v3 mutation scoring ([fcd9e0f](https://github.com/bdfinst/agentic-dev-team/commit/fcd9e0ffe63f24b3dea9f9e7f6cc6525f1cda046)), closes [#1083](https://github.com/bdfinst/agentic-dev-team/issues/1083)

## [10.5.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.4.0...dev-team-v10.5.0) (2026-07-10)


### Features

* **help:** show curated main workflows by default, --all for everything ([c825c23](https://github.com/bdfinst/agentic-dev-team/commit/c825c2349fec51c4d16bd47cbaafde3373694665))


### Bug Fixes

* **help:** regenerate knowledge/index.json after SKILL.md edit ([b52129c](https://github.com/bdfinst/agentic-dev-team/commit/b52129ce9ba6acd27d5fad30b3c7147145c658c3))
* resolve Python 3 across interpreter names so hooks and /version work on Windows ([e8fe721](https://github.com/bdfinst/agentic-dev-team/commit/e8fe721b488d50fdebdf465332cba2a9c096aa12)), closes [#1078](https://github.com/bdfinst/agentic-dev-team/issues/1078)

## [10.4.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.3.2...dev-team-v10.4.0) (2026-07-08)


### Features

* add ai-provenance-review agent for AI-authored test verification debt ([99b2545](https://github.com/bdfinst/agentic-dev-team/commit/99b2545732209ee78520ead4db46a50c40b3aef8))
* add DEV_TEAM_REPORTS/ to project-init's gitignore template ([#961](https://github.com/bdfinst/agentic-dev-team/issues/961)) ([b45de47](https://github.com/bdfinst/agentic-dev-team/commit/b45de475100384fee6523e703baf865279250129))
* add oracle provenance audit and unarmored-region detection to test-review ([96a5fe7](https://github.com/bdfinst/agentic-dev-team/commit/96a5fe74be80975244f323fabf32877b583eb444))
* add prompt-injection defense and falsifiability anchors to adversarial-review-protocol ([6ae2e90](https://github.com/bdfinst/agentic-dev-team/commit/6ae2e90f72cd7e1075784ac05f6caad8985a6a64))
* add React, Vue, Angular reactivity-review agents (closes [#1019](https://github.com/bdfinst/agentic-dev-team/issues/1019)) ([eac1ff3](https://github.com/bdfinst/agentic-dev-team/commit/eac1ff3ebce3f11e699b97ac34e889e4f2b696b6))
* add zero-findings anomaly handling and tolerated-deviation hunt ([db6af77](https://github.com/bdfinst/agentic-dev-team/commit/db6af77d5431ad834d39f2e5b3753f81dd9b963d))
* **autoship:** add discovery CLI with required cap validation and shared input seam ([3c8ddda](https://github.com/bdfinst/agentic-dev-team/commit/3c8dddaabf40c0bf58b06f7673a620836ef9feb3))
* **autoship:** add dry-run preview, live comment/relabel, and per-issue status reporting ([9eeec6b](https://github.com/bdfinst/agentic-dev-team/commit/9eeec6bc0f779cf3ead78f89753f1d8b835f598e))
* **autoship:** add pure eligibility filter, oldest-first cap, and stdout contract ([f2c65d0](https://github.com/bdfinst/agentic-dev-team/commit/f2c65d01a09d9acf6b734c9dd41f00e5755762df))
* **autoship:** add pure orphan-staleness selector with --stale-after-hours flag ([92b773d](https://github.com/bdfinst/agentic-dev-team/commit/92b773df4402fb1ec83dbaad3b00983bbb771dbd))
* **autoship:** add shared --input-file/--now-override CLI seam ([cd0d73c](https://github.com/bdfinst/agentic-dev-team/commit/cd0d73cbc400230914fd8aaef39a69c4fc12cfdc))
* **autoship:** add shared round-timestamp and staleness helper functions ([487e01b](https://github.com/bdfinst/agentic-dev-team/commit/487e01b3c11b8d6ec4c723ce5fae98fc7c982dd5))
* **autoship:** wire live gh fetch (issue list + timeline label event) for reclaim ([7915e9d](https://github.com/bdfinst/agentic-dev-team/commit/7915e9d565c2f0546fa18716a3ad86a0d1941111))
* **autoship:** wire live gh issue list fetch with clear failure surfacing ([53a3c2e](https://github.com/bdfinst/agentic-dev-team/commit/53a3c2e585d7668fc99417ce5f6093fcc9d19280))
* correctness-review recall gaps on trailing-decimal validation and missing guard clauses ([bd11509](https://github.com/bdfinst/agentic-dev-team/commit/bd1150925df6c4e9014b43343b8e81c779d40d2c))
* extend Context needs vocabulary with artifact-stream value ([af057bc](https://github.com/bdfinst/agentic-dev-team/commit/af057bc8cd39386692c3f6e1c02dd9dceb96022f))
* generalize build_skills_index.py with --plugin-dir and commands/ support ([3843b91](https://github.com/bdfinst/agentic-dev-team/commit/3843b9164aa72176de726f59f4d8fa1325b5f3a2))
* **hooks:** add task_completion_metrics.py Stop hook for JSONL audit logging ([ead0dbf](https://github.com/bdfinst/agentic-dev-team/commit/ead0dbfa3f69a835b78512d07934bd8b7ebe79cc)), closes [#1044](https://github.com/bdfinst/agentic-dev-team/issues/1044)
* implement open issues batch (autoship, co-evolution, nav, audit) ([c57c533](https://github.com/bdfinst/agentic-dev-team/commit/c57c5332a8ede2689aef1d1460e2ee34f38aee2b)), closes [#1065](https://github.com/bdfinst/agentic-dev-team/issues/1065) [#1066](https://github.com/bdfinst/agentic-dev-team/issues/1066) [#1067](https://github.com/bdfinst/agentic-dev-team/issues/1067) [#1068](https://github.com/bdfinst/agentic-dev-team/issues/1068) [#1069](https://github.com/bdfinst/agentic-dev-team/issues/1069) [#1070](https://github.com/bdfinst/agentic-dev-team/issues/1070) [#1071](https://github.com/bdfinst/agentic-dev-team/issues/1071)
* migrate /triage to DEV_TEAM_REPORTS/triage/ ([#961](https://github.com/bdfinst/agentic-dev-team/issues/961)) ([f829e1f](https://github.com/bdfinst/agentic-dev-team/commit/f829e1f3e8b5a47be818dda1c7a9030be897ab96))
* pass --internal on /build's review-agent dispatches ([#961](https://github.com/bdfinst/agentic-dev-team/issues/961)) ([197f20a](https://github.com/bdfinst/agentic-dev-team/commit/197f20af6aafefbacbd7b810aceec13f96e79f7e))
* **plan:** accept a supplied --spec-issue as the spec source ([562ce90](https://github.com/bdfinst/agentic-dev-team/commit/562ce903cfe61f13a8ac39aa52f4f45faac09b0f))
* point 3 report-writing skills at shared report-template.md ([#969](https://github.com/bdfinst/agentic-dev-team/issues/969)) ([6c251ed](https://github.com/bdfinst/agentic-dev-team/commit/6c251ed2bb3a59ae417e578a10094721e0d1104a))
* preserve Claude Code OAuth login for isolated headless dispatch ([e0bdf9d](https://github.com/bdfinst/agentic-dev-team/commit/e0bdf9d5b02cd2d446b64bfe421180e86ef97574))
* **specs:** add tested opt-in-marker detection helper for issue-first specs convention ([9c58861](https://github.com/bdfinst/agentic-dev-team/commit/9c58861dbcda3b98a2a08cd399af52f465a3a544))
* **specs:** persist to a GitHub issue on opted-in, GitHub-connected repos ([bfff41d](https://github.com/bdfinst/agentic-dev-team/commit/bfff41d891e66ed3b65fdf53026dbae0629dd136))
* **test-improve:** add post-Phase-7 re-run-with-refactor close-out prompt ([de52495](https://github.com/bdfinst/agentic-dev-team/commit/de524951c76e1c6daab0ed7f8a8962d80a0a4fab))
* **test-improve:** add Tests-by-type table to executive-summary template ([#962](https://github.com/bdfinst/agentic-dev-team/issues/962)) ([792132f](https://github.com/bdfinst/agentic-dev-team/commit/792132f687d23276c93879b394dc442ed6b71645))
* **test-improve:** foreground REFACTOR_REQUIRED items in Phase 7's §7 table ([0d88af2](https://github.com/bdfinst/agentic-dev-team/commit/0d88af2093c18882c12e2851d7b1a50a427bbc72))
* **test-improve:** persist test-counts-after.json via identical Phase 6 classification pass ([#962](https://github.com/bdfinst/agentic-dev-team/issues/962)) ([3e6c668](https://github.com/bdfinst/agentic-dev-team/commit/3e6c668e78e43dd5db298aafae6239e70dec2e11))
* **test-improve:** persist test-counts-before.json via Phase 1 classification pass ([#962](https://github.com/bdfinst/agentic-dev-team/issues/962)) ([29f37d2](https://github.com/bdfinst/agentic-dev-team/commit/29f37d268680a056c5faa43ec594e8286a1b3066))
* **test-improve:** suggest /handoff after context-heavy phase boundaries ([548208b](https://github.com/bdfinst/agentic-dev-team/commit/548208b0adb4ce6d41cfeb921a90c81ebe8ee626))
* **test-improve:** thread --refactor-mode into /quality-targets-converge's dispatch table ([dbd2582](https://github.com/bdfinst/agentic-dev-team/commit/dbd258214b42089cb2a38947253c3b3f16010848))
* **test-review:** detect reflection-based private-member access per language ([#959](https://github.com/bdfinst/agentic-dev-team/issues/959)) ([070bd42](https://github.com/bdfinst/agentic-dev-team/commit/070bd426c97e9cd9d7521eed0e27f54a9d59dc06))
* write DEV_TEAM_REPORTS/&lt;agent&gt;.md for human-invoked /review-agent ([#961](https://github.com/bdfinst/agentic-dev-team/issues/961)) ([a9b4a14](https://github.com/bdfinst/agentic-dev-team/commit/a9b4a14f62879e5169d20cee21925c283550085a))
* write DEV_TEAM_REPORTS/code-review.md unless --json or --internal ([#961](https://github.com/bdfinst/agentic-dev-team/issues/961)) ([6017b33](https://github.com/bdfinst/agentic-dev-team/commit/6017b33eccb3f46acb7641e48759937ae6084e92))


### Bug Fixes

* add /test-improve to /code-review Step 6's non-interactive exception list ([7a0270e](https://github.com/bdfinst/agentic-dev-team/commit/7a0270e214c5d1a9d1a7e88012c24853629b81e5)), closes [#995](https://github.com/bdfinst/agentic-dev-team/issues/995)
* add ai-provenance-review calibration floor entry for CI ([e6a531b](https://github.com/bdfinst/agentic-dev-team/commit/e6a531bd4ddd52bbe2fc4f4f58767b4518cc6e2c))
* add ai-provenance-review to docs/agent_info.md Review Agents table ([bf7d5a8](https://github.com/bdfinst/agentic-dev-team/commit/bf7d5a82ba559c147fdac1145d1c82e8121e8c17))
* add anchor fragments to secondary reactive-effect-patterns references ([fe6512d](https://github.com/bdfinst/agentic-dev-team/commit/fe6512d0f1979d6170ea6df068dbfe8717ac01e3))
* add anchor fragments to test-review knowledge citations ([147cd07](https://github.com/bdfinst/agentic-dev-team/commit/147cd07dc7f8b4161f5066e8c28d4db4d70612a0))
* add Whole-file load tokens and agent_info rows for reactivity review agents ([2ca9a55](https://github.com/bdfinst/agentic-dev-team/commit/2ca9a55588c523f95f9836b8f4c84a121729ae5e))
* **autoship:** address /code-review backstop findings for [#989](https://github.com/bdfinst/agentic-dev-team/issues/989) ([42569b9](https://github.com/bdfinst/agentic-dev-team/commit/42569b97c9a20d365c88965468a5f5ab5162debd))
* **autoship:** address slice-boundary review findings for [#989](https://github.com/bdfinst/agentic-dev-team/issues/989) ([248079a](https://github.com/bdfinst/agentic-dev-team/commit/248079a33016e078202895da327a18f75f5e961b))
* **autoship:** catch missing gh binary and distinguish error sources for [#989](https://github.com/bdfinst/agentic-dev-team/issues/989) ([3503c4b](https://github.com/bdfinst/agentic-dev-team/commit/3503c4b6a3f6885b822811bc571903aae1a72541))
* bump ui-ux-designer effort band to high ([e3f866b](https://github.com/bdfinst/agentic-dev-team/commit/e3f866bf1216dc49798acf291bc5b6f5508449cc)), closes [#1013](https://github.com/bdfinst/agentic-dev-team/issues/1013)
* copy_auth_state() must copy ~/.claude/, not just ~/.claude.json ([6226da2](https://github.com/bdfinst/agentic-dev-team/commit/6226da2a4ac654d329f4190a9724bfd46c9648f7))
* correct broken skills/test-improve path reference in report-template.md ([#969](https://github.com/bdfinst/agentic-dev-team/issues/969)) ([b012c8c](https://github.com/bdfinst/agentic-dev-team/commit/b012c8ca666220cb71780e40e0e70e6634435087))
* grant Write in review-agent and /review allowed-tools for DEV_TEAM_REPORTS writes ([#961](https://github.com/bdfinst/agentic-dev-team/issues/961)) ([6694d49](https://github.com/bdfinst/agentic-dev-team/commit/6694d4917b2989461a42d2bf78b870c52a6e3397))
* guard /pr against accidental issue auto-close via negated closing keywords ([228aae8](https://github.com/bdfinst/agentic-dev-team/commit/228aae8e7f76d09397c983f43a6aeff099440222)), closes [#977](https://github.com/bdfinst/agentic-dev-team/issues/977)
* harden /code-review --json instruction against narration-instead-of-emission ([cebff56](https://github.com/bdfinst/agentic-dev-team/commit/cebff5668c806bd773789e935642907d704888bc))
* make competitive-analysis reference sentence byte-identical ([#969](https://github.com/bdfinst/agentic-dev-team/issues/969)) ([90ec407](https://github.com/bdfinst/agentic-dev-team/commit/90ec407f29edcbd34665a8ca443f90ca08a1d72b))
* mention /test-improve alongside /ship in workflows doc ([bab5fcb](https://github.com/bdfinst/agentic-dev-team/commit/bab5fcb85374dae09221cd41ee14a0a1bff4990a))
* mention /test-improve alongside /ship in workflows doc ([2ac5293](https://github.com/bdfinst/agentic-dev-team/commit/2ac52930aa7a4bb88b2df6c2448c44b00bd23428))
* pass --internal on /test-improve's internal /code-review dispatches ([#982](https://github.com/bdfinst/agentic-dev-team/issues/982)) ([618e3af](https://github.com/bdfinst/agentic-dev-team/commit/618e3af4e940f58f253ad585b8538d46ee8e4a74))
* qualify competitive-analysis classification labels with (dev-team) ([3419b63](https://github.com/bdfinst/agentic-dev-team/commit/3419b63b270a6eebec34554e3ec04fec6e6d0abc)), closes [#1016](https://github.com/bdfinst/agentic-dev-team/issues/1016)
* regenerate knowledge index ([27af4df](https://github.com/bdfinst/agentic-dev-team/commit/27af4dfbc79e36d4184e6a0bbca514864bf4d9ff))
* regenerate knowledge index and add eval fixtures for new reactivity review agents ([7888a2b](https://github.com/bdfinst/agentic-dev-team/commit/7888a2b515ace9f3c84f08af8b7444b1ad655b3a))
* regenerate knowledge index for adversarial-review-protocol new section ([3ac3159](https://github.com/bdfinst/agentic-dev-team/commit/3ac31592ccee766f8737c94cb947fba3081db5ec))
* regenerate knowledge index for CI ([05200dd](https://github.com/bdfinst/agentic-dev-team/commit/05200ddcf7d909769c084dfe9de7916faa9ecef5))
* regenerate knowledge index for oracle-provenance.md ([92f3441](https://github.com/bdfinst/agentic-dev-team/commit/92f34412a22b086298bcfe124f3194988a533176))
* restore required claims-discipline phrase in CLAUDE.md ([dd618e7](https://github.com/bdfinst/agentic-dev-team/commit/dd618e744897c7a4a633caecafea9db0ac7a4985))
* retry once via --resume when /code-review --json narrates instead of emitting JSON ([e69f806](https://github.com/bdfinst/agentic-dev-team/commit/e69f8061ea740fd0219f7d700e42960d0313b74f))
* **test-improve:** address code-review findings for [#968](https://github.com/bdfinst/agentic-dev-team/issues/968) ([c98aec8](https://github.com/bdfinst/agentic-dev-team/commit/c98aec8433df9d13df43a08af4357989ef5fe75c))
* **test-improve:** correct --path reference and tie-break contradiction; update consumer docs ([#962](https://github.com/bdfinst/agentic-dev-team/issues/962)) ([8bf411e](https://github.com/bdfinst/agentic-dev-team/commit/8bf411e1ed70c874b846e072c3e4c13065d40a0c))
* trim CLAUDE.md to under 5000 chars for CI gate ([31ea276](https://github.com/bdfinst/agentic-dev-team/commit/31ea276df6f4d1c591ad9af05140fffbbf08889b))


### Code Refactoring

* self-declared review-agent dispatch scope via frontmatter ([aaef09d](https://github.com/bdfinst/agentic-dev-team/commit/aaef09d3fb79fe754bb3b1d8d5c972fd2aa5f292))
* **test-improve:** trim SKILL.md under the 500-line token-efficiency guard ([62d238c](https://github.com/bdfinst/agentic-dev-team/commit/62d238c42ef799bb74e4c3f2edba7dd6f1dad328))


### Documentation

* add --internal to review-agent's argument-hint ([#961](https://github.com/bdfinst/agentic-dev-team/issues/961)) ([8839dce](https://github.com/bdfinst/agentic-dev-team/commit/8839dce61570b717056fbab7bb9480a589e71683))
* add report-output-location.md (DEV_TEAM_REPORTS/ convention) ([#961](https://github.com/bdfinst/agentic-dev-team/issues/961)) ([c1e2a4b](https://github.com/bdfinst/agentic-dev-team/commit/c1e2a4b67b7ff9375930a9d7ed540557f6a51827))
* add report-to-pdf.md rendering recipe ([#969](https://github.com/bdfinst/agentic-dev-team/issues/969)) ([355ba09](https://github.com/bdfinst/agentic-dev-team/commit/355ba090317d2013154ca4918d4b352710abb99f))
* add shared report-template.md contract ([#969](https://github.com/bdfinst/agentic-dev-team/issues/969)) ([98e85ed](https://github.com/bdfinst/agentic-dev-team/commit/98e85ed0cd2fac8c2e1983d190953b5fd1367e9d))
* address code-review findings for [#986](https://github.com/bdfinst/agentic-dev-team/issues/986) ([6fdbb90](https://github.com/bdfinst/agentic-dev-team/commit/6fdbb90e065c93be04ba186cae4a3b0e23b36f56))
* clarify report-template.md adoption status and align competitive-analysis header fields ([#969](https://github.com/bdfinst/agentic-dev-team/issues/969)) ([35e3eba](https://github.com/bdfinst/agentic-dev-team/commit/35e3eba9730c804b61b20a24741bba94df9d6efc))
* cross-reference report-output-location.md from the three migrated skills ([#961](https://github.com/bdfinst/agentic-dev-team/issues/961)) ([16e0c6e](https://github.com/bdfinst/agentic-dev-team/commit/16e0c6e7eae59b8392c8b443ccd5363da20ba40e))
* documentation overhaul for all three plugins ([d2e5caf](https://github.com/bdfinst/agentic-dev-team/commit/d2e5cafe0789ae39c9bb5a3393bd933d3c04da01))
* fix C#/Reqnroll wiring instructions in bdd-frameworks.md ([3c0800b](https://github.com/bdfinst/agentic-dev-team/commit/3c0800b34e3347f8bfc92cb89d7b2e85f4ab5511)), closes [#948](https://github.com/bdfinst/agentic-dev-team/issues/948)
* move feedback-learning keyword detection out of orchestrator routing ([bdf517e](https://github.com/bdfinst/agentic-dev-team/commit/bdf517ec51b62c8ab4a17d6e13171c466b9bc53c))
* name /test-improve's --internal caller status and /ship's exception ([#982](https://github.com/bdfinst/agentic-dev-team/issues/982)) ([abaefb0](https://github.com/bdfinst/agentic-dev-team/commit/abaefb0a566f034fdb313ea850cb1bf8eb83afef))
* recommend -t mtp default for Stryker.NET on .NET 10 targets ([da9fbda](https://github.com/bdfinst/agentic-dev-team/commit/da9fbda70013b20c9c4b6b7e64674def245ac292)), closes [#947](https://github.com/bdfinst/agentic-dev-team/issues/947)
* sharpen /ship exception rationale and fix step-6/7 mislabel ([#982](https://github.com/bdfinst/agentic-dev-team/issues/982)) ([3b30712](https://github.com/bdfinst/agentic-dev-team/commit/3b30712cf5b9f1dc5714fa36c0864da40a26850b))
* **test-improve:** clarify static_analysis counting and update Phase 7 file list ([#962](https://github.com/bdfinst/agentic-dev-team/issues/962)) ([2c13a9b](https://github.com/bdfinst/agentic-dev-team/commit/2c13a9b7c06529bd2c4b6e697ca046bc2ffaccba))
* trim redundant --internal/--json rationale in build/SKILL.md ([#961](https://github.com/bdfinst/agentic-dev-team/issues/961)) ([2a5ac25](https://github.com/bdfinst/agentic-dev-team/commit/2a5ac2508255f59679de7c41acbe886232b8ea25))
* update triage cross-references to DEV_TEAM_REPORTS/triage/ ([#961](https://github.com/bdfinst/agentic-dev-team/issues/961)) ([58bfe9b](https://github.com/bdfinst/agentic-dev-team/commit/58bfe9b52de090718303ef06e69e8b3bb9c4a6da))


### Miscellaneous

* rebuild knowledge index after build/SKILL.md trim ([#961](https://github.com/bdfinst/agentic-dev-team/issues/961)) ([8188c35](https://github.com/bdfinst/agentic-dev-team/commit/8188c3589538ab930e5df9785ea9283365270b43))
* rebuild knowledge index after DEV_TEAM_REPORTS/ migration ([#961](https://github.com/bdfinst/agentic-dev-team/issues/961)) ([091d622](https://github.com/bdfinst/agentic-dev-team/commit/091d622fd9f976d2653103b146352541019ad44e))
* rebuild knowledge index after issue [#982](https://github.com/bdfinst/agentic-dev-team/issues/982) audit ([#982](https://github.com/bdfinst/agentic-dev-team/issues/982)) ([882a782](https://github.com/bdfinst/agentic-dev-team/commit/882a782d0290cddca400c0646035d1578a95f5c5))
* rebuild knowledge index after report-template edits ([#969](https://github.com/bdfinst/agentic-dev-team/issues/969)) ([323883e](https://github.com/bdfinst/agentic-dev-team/commit/323883e1ad39f6b26e1231d7071872336dc90e33))
* regenerate docs/skills.md after triage migration ([#961](https://github.com/bdfinst/agentic-dev-team/issues/961)) ([22d9023](https://github.com/bdfinst/agentic-dev-team/commit/22d90233cb5b1a7ab3c0642f8713d3ed621dcf65))
* remove dead .sh byte-parity test cases ([#976](https://github.com/bdfinst/agentic-dev-team/issues/976)) ([dea8c68](https://github.com/bdfinst/agentic-dev-team/commit/dea8c689d30f9f1b54184757ee6883506a7f3c4d))
* **specs:** rebuild knowledge index for [#986](https://github.com/bdfinst/agentic-dev-team/issues/986); trim plan/SKILL.md to fit line-count guard ([0c10cc7](https://github.com/bdfinst/agentic-dev-team/commit/0c10cc7002f7586bbc9f9605a04df472b3e6a96c))
* **test-improve:** add Enforced-by header, rebuild knowledge index for [#968](https://github.com/bdfinst/agentic-dev-team/issues/968) ([5ab2af3](https://github.com/bdfinst/agentic-dev-team/commit/5ab2af307f83506c50428b092f66c67958453290))

## [10.3.2](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.3.1...dev-team-v10.3.2) (2026-07-06)


### Bug Fixes

* add unconfirmed outcome to /triage's root-cause schema ([460f649](https://github.com/bdfinst/agentic-dev-team/commit/460f649fb21e05f7f117ab968cf4ca7f7f2e611d)), closes [#918](https://github.com/bdfinst/agentic-dev-team/issues/918) [#924](https://github.com/bdfinst/agentic-dev-team/issues/924) [#925](https://github.com/bdfinst/agentic-dev-team/issues/925) [#926](https://github.com/bdfinst/agentic-dev-team/issues/926) [#927](https://github.com/bdfinst/agentic-dev-team/issues/927)
* remove test-health pain-point calibration question ([c5d8f7c](https://github.com/bdfinst/agentic-dev-team/commit/c5d8f7c1e89a47c5445fcc9e091100de935c9f48)), closes [#939](https://github.com/bdfinst/agentic-dev-team/issues/939)

## [10.3.1](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.3.0...dev-team-v10.3.1) (2026-07-06)


### Bug Fixes

* add explicit fallback for degenerate branch-base resolution in /build Step 7 ([744d321](https://github.com/bdfinst/agentic-dev-team/commit/744d32174de187e87e9c8b166f9d34529db01f6d)), closes [#916](https://github.com/bdfinst/agentic-dev-team/issues/916)
* auto-detect src-layout Python projects for mypy invocation ([c35cbbc](https://github.com/bdfinst/agentic-dev-team/commit/c35cbbc6f8799a74db91120c167fa7e10a688d9c)), closes [#917](https://github.com/bdfinst/agentic-dev-team/issues/917)
* clarify slice-checkbox flip must wait for verify and invariants ([7f9c33b](https://github.com/bdfinst/agentic-dev-team/commit/7f9c33b4831da59a2d8cedd224c7c97fc93262a3)), closes [#915](https://github.com/bdfinst/agentic-dev-team/issues/915)
* detect Python test files in is_test_file() ([3bd7090](https://github.com/bdfinst/agentic-dev-team/commit/3bd7090c34440734fc9e551a344ea5f90236649a)), closes [#913](https://github.com/bdfinst/agentic-dev-team/issues/913)
* evaluate all bash write patterns instead of first-match-wins ([e107114](https://github.com/bdfinst/agentic-dev-team/commit/e107114f3b222245a0a4ad8132b3ab39ad4d0e30)), closes [#914](https://github.com/bdfinst/agentic-dev-team/issues/914)


### Miscellaneous

* merge /init-dev-team into /setup as a single provisioning command ([a5086c3](https://github.com/bdfinst/agentic-dev-team/commit/a5086c393305d8a2707d16cf17089ec92d8a7ca7)), closes [#937](https://github.com/bdfinst/agentic-dev-team/issues/937)

## [10.3.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.2.1...dev-team-v10.3.0) (2026-07-06)


### ⚠ BREAKING CHANGES

* the user-invocable `/context-summarization` command no longer exists; use `/handoff` instead. Chose an outright rename over a deprecated alias because this is a young, actively-developed plugin with no external consumers depending on command stability across releases, and the two skills share their entire mechanic (forget/ input/output gates writing structured markdown for another session) -- a thin alias would mean carrying dead command-name plumbing for a release cycle for no real backward-compat benefit.

### Features

* add --ablation mode to /agent-eval for causal drop-candidate evidence ([3463958](https://github.com/bdfinst/agentic-dev-team/commit/34639588e8f8171e88ac6e6be0f7042090c0426a)), closes [#868](https://github.com/bdfinst/agentic-dev-team/issues/868)
* add --calibrate band ladder mode to /agent-eval ([b7f35cd](https://github.com/bdfinst/agentic-dev-team/commit/b7f35cd72a3a59132f916c7b7b31157098f77b8c))
* add /harness-e2e-check as a repeatable on-demand integration test ([4c0099a](https://github.com/bdfinst/agentic-dev-team/commit/4c0099ad8a8c718150c150ba3f178d81f4d1a567))
* add boundary-events telemetry channel and intervention events ([343a4a8](https://github.com/bdfinst/agentic-dev-team/commit/343a4a87ebaa13e3af2f33911d0c0b661e43a8a9)), closes [#859](https://github.com/bdfinst/agentic-dev-team/issues/859)
* add branch/remote-aware risk escalation to destructive_guard ([a0e4912](https://github.com/bdfinst/agentic-dev-team/commit/a0e491222774ebc97ff2b196a024e362b143dbe5)), closes [#862](https://github.com/bdfinst/agentic-dev-team/issues/862)
* add calibration floors policy table and guard test ([39d6bca](https://github.com/bdfinst/agentic-dev-team/commit/39d6bcac3f04022c3a1f2b93d2ff39b5f9c88c0c))
* add correctness-review agent for functional-defect detection ([093cb7b](https://github.com/bdfinst/agentic-dev-team/commit/093cb7b67d97091e200feb2f8b140d5d17938d9c)), closes [#885](https://github.com/bdfinst/agentic-dev-team/issues/885)
* add deterministic failure-class routing to build and apply-fixes repair loops ([30969ed](https://github.com/bdfinst/agentic-dev-team/commit/30969ed43d616117609622ed1cbfb2d450d1bbd2)), closes [#861](https://github.com/bdfinst/agentic-dev-team/issues/861)
* add failure-signature dead-end detection to /build repair loop ([19cfa87](https://github.com/bdfinst/agentic-dev-team/commit/19cfa87e701e333d416b2717bfd8475e4c641486)), closes [#864](https://github.com/bdfinst/agentic-dev-team/issues/864)
* add invariants, rollback points, and declared file scope to plan slices ([b33d561](https://github.com/bdfinst/agentic-dev-team/commit/b33d561dc69192f571090d35936683cb8b5cba88)), closes [#865](https://github.com/bdfinst/agentic-dev-team/issues/865)
* add per-edit authoring-discipline checklist to software-engineer agent ([6f8fe5c](https://github.com/bdfinst/agentic-dev-team/commit/6f8fe5c88f8e75cb98ab5c5e6a6139fe56b19471)), closes [#886](https://github.com/bdfinst/agentic-dev-team/issues/886)
* add preventive Bash-aware test-freeze guard and boundary-events wiring for revert guard ([9bf96c3](https://github.com/bdfinst/agentic-dev-team/commit/9bf96c3b522a545c8926f3d84480fa73415a8f25))
* add proposed/evidence/risk fields to gate-decision audit records ([0da7a70](https://github.com/bdfinst/agentic-dev-team/commit/0da7a70838e86cef229639fe0a5cf4add9761c2e)), closes [#867](https://github.com/bdfinst/agentic-dev-team/issues/867)
* add recalibration staleness advisory to /model-routing-check ([11964d3](https://github.com/bdfinst/agentic-dev-team/commit/11964d38e53537e4eb25ca9f7c55ef0569cafba6))
* add shared directory-enumeration guidance for existence-checking agents ([030237d](https://github.com/bdfinst/agentic-dev-team/commit/030237d9b5cea0aa8b371bd37dadb66f25011a26)), closes [#878](https://github.com/bdfinst/agentic-dev-team/issues/878)
* add structured evidence bundles to build output and PR bodies ([16887d1](https://github.com/bdfinst/agentic-dev-team/commit/16887d132560dc3167c6c2f2d146a850b18e1651)), closes [#863](https://github.com/bdfinst/agentic-dev-team/issues/863)
* add validated-outcome weighting to feedback-learning lessons ([e37d871](https://github.com/bdfinst/agentic-dev-team/commit/e37d8713427af2a9ab2d84b6aca07ae12fa33611))
* gate feedback-learning agent mutations on /agent-eval change contracts ([7d4554b](https://github.com/bdfinst/agentic-dev-team/commit/7d4554b15ee316c3cf3f6f0ce3672fa8ebe08124))
* rename context-summarization skill to handoff, add fork mode ([941e25d](https://github.com/bdfinst/agentic-dev-team/commit/941e25de1ea1c1a096c7d9144234936191771dab)), closes [#853](https://github.com/bdfinst/agentic-dev-team/issues/853)


### Bug Fixes

* add missing Role declarations to /specs, /design-doc, and workflow skills ([03ab5bd](https://github.com/bdfinst/agentic-dev-team/commit/03ab5bd819b0ea31a40c7749ef0c1ddbfe1e5117)), closes [#884](https://github.com/bdfinst/agentic-dev-team/issues/884)
* correct misrouted watchlist.md reference in skills-registry.md ([056054b](https://github.com/bdfinst/agentic-dev-team/commit/056054b6671894fdbd5a577f02c2eac6fd484651))
* reclassify correctness-review to high-risk calibration floor ([b491625](https://github.com/bdfinst/agentic-dev-team/commit/b491625dbbf8440d7272efcfba04c93984f7387c))

## [10.2.1](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.2.0...dev-team-v10.2.1) (2026-07-05)


### Bug Fixes

* guard claude-setup-review against Read-on-directory EISDIR ([49f0075](https://github.com/bdfinst/agentic-dev-team/commit/49f0075ac63af3a7730b12a125e31c748f154d4b))
* harden code-review against EISDIR on --path dirs and json non-determinism ([a3dce5f](https://github.com/bdfinst/agentic-dev-team/commit/a3dce5f21d3e1905f599904e144ffcc8a6692145))

## [10.2.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.1.0...dev-team-v10.2.0) (2026-07-05)


### Features

* **project-init:** wip graph-tools consolidation (codegraph + graphify) ([543f2b2](https://github.com/bdfinst/agentic-dev-team/commit/543f2b29bc059275fe01e31dddf7f738099b3a59))


### Bug Fixes

* harden cloud plugin freshness (scope-aware update, drift advisory, snippet auto-update) ([43fea0a](https://github.com/bdfinst/agentic-dev-team/commit/43fea0a69522b23da0678f1efbcf5e1842de84fb))


### Code Refactoring

* complete Classic TDD cadence removal; codify defect-fix test-first rule ([6dba0d4](https://github.com/bdfinst/agentic-dev-team/commit/6dba0d42cd76717b200ec1998c805020dea0628e))
* de-duplicate /setup vs /project-init; expand /init-dev-team scope ([93a4345](https://github.com/bdfinst/agentic-dev-team/commit/93a4345457ca3521859cd69c948b0a57f6d54f24))
* remove Classic TDD opt-in cadence; wire graph guidance into recon/architect ([93669b0](https://github.com/bdfinst/agentic-dev-team/commit/93669b0a31f7c9d933c123cdb85f034cb4b211de))
* single source of truth for the plugin auto-update flag ([cfaaf18](https://github.com/bdfinst/agentic-dev-team/commit/cfaaf189006852372b405e5abba88005d7815a8b))


### Documentation

* add codegraph-vs-graphify comparison; wip build cadence cleanup ([02900fb](https://github.com/bdfinst/agentic-dev-team/commit/02900fb2edddddc6e418a0422ca57ab4f630015e))
* align command taxonomy and developer-notes index with the graph-tools step ([3d873a3](https://github.com/bdfinst/agentic-dev-team/commit/3d873a30831827c919a588d4221e321f4fc719ac))


### Miscellaneous

* regenerate knowledge index for the /upgrade skill edit ([b51dc98](https://github.com/bdfinst/agentic-dev-team/commit/b51dc983b887bda37f254f44d80b9db23f205739))
* regenerate knowledge/index.json ([24e2601](https://github.com/bdfinst/agentic-dev-team/commit/24e2601217edb7d12b4a3e523998feee2c9070a8))
* regenerate skills index; fix knowledge-anchor citations ([9b287eb](https://github.com/bdfinst/agentic-dev-team/commit/9b287eb2e72af5f4e986b0de84dd08067416843e))

## [10.1.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v10.0.0...dev-team-v10.1.0) (2026-07-05)


### Features

* add /headless-run skill for isolated headless claude -p dispatch ([33e857d](https://github.com/bdfinst/agentic-dev-team/commit/33e857db9a0c37b65d64fcdd0ea4d2a28b2f89bd)), closes [#842](https://github.com/bdfinst/agentic-dev-team/issues/842)
* **project-init:** install capability tools beyond the static-analysis lanes ([e68ebd9](https://github.com/bdfinst/agentic-dev-team/commit/e68ebd9d424964fc9b49ae1974e1cea6c73e7dec)), closes [#838](https://github.com/bdfinst/agentic-dev-team/issues/838)


### Bug Fixes

* give adr-author Bash and Skill so it drives the adr-tools CLI ([715fa39](https://github.com/bdfinst/agentic-dev-team/commit/715fa3959450df0c7950ea9816c8433e746b18c5)), closes [#837](https://github.com/bdfinst/agentic-dev-team/issues/837)
* harden the /code-review skill's tools, output paths, and --json contract ([c979587](https://github.com/bdfinst/agentic-dev-team/commit/c9795870642b3789cf01e0594bd2629a53e9c073)), closes [#834](https://github.com/bdfinst/agentic-dev-team/issues/834) [#835](https://github.com/bdfinst/agentic-dev-team/issues/835) [#836](https://github.com/bdfinst/agentic-dev-team/issues/836) [#841](https://github.com/bdfinst/agentic-dev-team/issues/841) [#843](https://github.com/bdfinst/agentic-dev-team/issues/843)
* point cross-skill capability-tools references at the plugin-root path ([180e644](https://github.com/bdfinst/agentic-dev-team/commit/180e64461a42b48fb8d74b14d7e1efb2a3916fab)), closes [#838](https://github.com/bdfinst/agentic-dev-team/issues/838)
* route missing-tool commands to the onboarding command ([4c31199](https://github.com/bdfinst/agentic-dev-team/commit/4c311991c14c2d78011915c4407769e58ee68785)), closes [#838](https://github.com/bdfinst/agentic-dev-team/issues/838)
* wire design-it-twice into the architect agent's skill dispatch ([43af8c8](https://github.com/bdfinst/agentic-dev-team/commit/43af8c894d0af35b49024784be83897eae62734d)), closes [#833](https://github.com/bdfinst/agentic-dev-team/issues/833)


### Miscellaneous

* regenerate knowledge and skills indexes ([2ec8ed7](https://github.com/bdfinst/agentic-dev-team/commit/2ec8ed770ea2b58cea1440de4c7ac7e457cfb35c))

## [10.0.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v9.3.0...dev-team-v10.0.0) (2026-07-05)


### ⚠ BREAKING CHANGES

* the /js-project-init slash command is removed; use /project-init. The old natural-language trigger phrases still resolve via the renamed skill's description.

### Features

* add Python static-analysis lane (Ruff + mypy) ([e8d9de3](https://github.com/bdfinst/agentic-dev-team/commit/e8d9de34e76d2d5fb5d30dcef684d53878f0fc8c)), closes [#807](https://github.com/bdfinst/agentic-dev-team/issues/807)
* **build:** code-first implementer cycle; forbid test edits during refactor ([#813](https://github.com/bdfinst/agentic-dev-team/issues/813)) ([6a41b10](https://github.com/bdfinst/agentic-dev-team/commit/6a41b10286a89e027c4a4159175733852346e2db))
* **build:** default cadence is Code-First Small Batches; TDD opt-in ([#813](https://github.com/bdfinst/agentic-dev-team/issues/813)) ([4d3331f](https://github.com/bdfinst/agentic-dev-team/commit/4d3331fcaa3526f9a2d45964ccc3826ac941c9a5))
* **build:** run static self-heal mechanism at review checkpoints ([#811](https://github.com/bdfinst/agentic-dev-team/issues/811)) ([a3dd9ba](https://github.com/bdfinst/agentic-dev-team/commit/a3dd9ba4111a4bda565a2e10c7830a9c7256fb86))
* **code-review:** dispatch component-architecture-review on UI components ([fb5c47b](https://github.com/bdfinst/agentic-dev-team/commit/fb5c47b00ff79757d3169497aa02a1fd44c41c78))
* generalize js-project-init into project-init ([#822](https://github.com/bdfinst/agentic-dev-team/issues/822)) ([887062e](https://github.com/bdfinst/agentic-dev-team/commit/887062e5c688ee3530f7e36a0ffdb7c8f845a0c6))
* **hooks:** block test-file edits during refactor phase with recovery guidance ([#813](https://github.com/bdfinst/agentic-dev-team/issues/813)) ([7be2569](https://github.com/bdfinst/agentic-dev-team/commit/7be256928c865dc601620de51558ca40728a7e75))
* **hooks:** register tests-frozen freeze and revert guards ([#813](https://github.com/bdfinst/agentic-dev-team/issues/813)) ([974afff](https://github.com/bdfinst/agentic-dev-team/commit/974afff6cf2ae2c9d680c8129ed0aa80c783ac60))
* **hooks:** revert Bash-mediated test edits during refactor phase ([#813](https://github.com/bdfinst/agentic-dev-team/issues/813)) ([f0b1d89](https://github.com/bdfinst/agentic-dev-team/commit/f0b1d89cd23c4586cb067295fc4654fe61fedb45))
* **hooks:** shared test-file classifier + phase-state reader ([#813](https://github.com/bdfinst/agentic-dev-team/issues/813)) ([207d9a0](https://github.com/bdfinst/agentic-dev-team/commit/207d9a070bda5f9b85a3573e80c6c307a90d56de))
* **orchestrator:** fast-path single-module standard tasks per Rec 2 ([#813](https://github.com/bdfinst/agentic-dev-team/issues/813)) ([6d9cc54](https://github.com/bdfinst/agentic-dev-team/commit/6d9cc54ca0c9abd3ce3255b26109df98cc6e217f))
* **plan:** cadence metadata + code-first step template ([#813](https://github.com/bdfinst/agentic-dev-team/issues/813)) ([aba40ab](https://github.com/bdfinst/agentic-dev-team/commit/aba40abc7b05bf7f4dd6a76e1e802bf2b372b0cf))
* **static-analysis:** add build-time lane registry and language-setup skeletons ([#811](https://github.com/bdfinst/agentic-dev-team/issues/811)) ([2bae49c](https://github.com/bdfinst/agentic-dev-team/commit/2bae49c6aed13f524997e03faf1cbec4f0c24587))
* **static-analysis:** add Java lane with PMD diagnostic and Tier 1 SARIF source ([253944e](https://github.com/bdfinst/agentic-dev-team/commit/253944e0bcc51c2aaa660ce0dcc106f1116e8395)), closes [#810](https://github.com/bdfinst/agentic-dev-team/issues/810)
* **static-analysis:** register C# lane via dotnet format and Roslyn ErrorLog SARIF ([0266fe0](https://github.com/bdfinst/agentic-dev-team/commit/0266fe0c3fc4995747dde1dea5adf9812ac1b132)), closes [#809](https://github.com/bdfinst/agentic-dev-team/issues/809)
* **static-analysis:** register oxlint as the JS/TS lane and /code-review source ([#808](https://github.com/bdfinst/agentic-dev-team/issues/808)) ([ebed57e](https://github.com/bdfinst/agentic-dev-team/commit/ebed57e70bd70bd66cbe18bf6639ac4a10c14d73))


### Bug Fixes

* **plan:** cite 01-final-results.md instead of retired consolidated report ([#813](https://github.com/bdfinst/agentic-dev-team/issues/813)) ([6e17cdd](https://github.com/bdfinst/agentic-dev-team/commit/6e17cddc92fb639b74bbafb2315c2f8118ed4772))
* surface headless assumptions and escalations to the PR ([#825](https://github.com/bdfinst/agentic-dev-team/issues/825)) ([e893f43](https://github.com/bdfinst/agentic-dev-team/commit/e893f43450a9e2953398ee29f1d7bd1444541715))


### Documentation

* add Developer Notes page with add-a-language playbook ([#812](https://github.com/bdfinst/agentic-dev-team/issues/812)) ([e38c438](https://github.com/bdfinst/agentic-dev-team/commit/e38c43826d6c2f2280faced58f2d56e116070ee8))
* cadence-claim sweep for code-first default; rebuild knowledge index ([#813](https://github.com/bdfinst/agentic-dev-team/issues/813)) ([7af590d](https://github.com/bdfinst/agentic-dev-team/commit/7af590df4b160866f4c552129cb73482aed86ee6))
* **code-review:** review agents are the quality gate; coverage/mutation saturate ([#813](https://github.com/bdfinst/agentic-dev-team/issues/813)) ([c7dc66d](https://github.com/bdfinst/agentic-dev-team/commit/c7dc66d9f2de441132c4c7997eb1feee9d1f7b49))
* document the /triage → corrections → /apply-fixes workflow end to end ([b7dbd43](https://github.com/bdfinst/agentic-dev-team/commit/b7dbd4359bb2ec08eb14ecabeb74bee9fa164660)), closes [#819](https://github.com/bdfinst/agentic-dev-team/issues/819)
* drop issue refs and inline rationale from CLAUDE.md rules ([21199b7](https://github.com/bdfinst/agentic-dev-team/commit/21199b75f06b771d4a8da60bdfea320daae316d8))
* move experiment pre-registrations and data into an evidence folder ([e2633fa](https://github.com/bdfinst/agentic-dev-team/commit/e2633fa8b0c2dea2213981bef1a34949c39fb42a))
* **specs:** state ambiguity-resolution positioning per Rec 1 ([#813](https://github.com/bdfinst/agentic-dev-team/issues/813)) ([8d5d15d](https://github.com/bdfinst/agentic-dev-team/commit/8d5d15d05c4062e7073948358f969c7b1ff0f69c))


### Miscellaneous

* gitignore plans/ — plan drafts stay untracked like docs/specs ([9e2b416](https://github.com/bdfinst/agentic-dev-team/commit/9e2b416b3f5ce3b26703635e4c583c87e25ff5d8))
* regenerate skills index after specs description update ([#813](https://github.com/bdfinst/agentic-dev-team/issues/813)) ([524a905](https://github.com/bdfinst/agentic-dev-team/commit/524a9058b5a4bce84880c1aa7c5a1d00ddbb890a))
* retire tracked working documents; require npm ci in new worktrees ([59e3867](https://github.com/bdfinst/agentic-dev-team/commit/59e3867a99a914135c1439529e44b546224bba4f))

## [9.3.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v9.2.0...dev-team-v9.3.0) (2026-07-04)


### Features

* add BDD feature-file scan to detect_bdd_convention ([#537](https://github.com/bdfinst/agentic-dev-team/issues/537)) ([6067c1d](https://github.com/bdfinst/agentic-dev-team/commit/6067c1d1b960a4400868efe8f2d1ce7382c42821))
* add plan_gherkin_export for byte-for-byte .feature persistence ([#537](https://github.com/bdfinst/agentic-dev-team/issues/537)) ([5a70a14](https://github.com/bdfinst/agentic-dev-team/commit/5a70a14df418e417be5598d3c7438afc395af15b))
* decision-aware no-op modes and overwrite reporting in plan_gherkin_export ([#537](https://github.com/bdfinst/agentic-dev-team/issues/537)) ([1f30212](https://github.com/bdfinst/agentic-dev-team/commit/1f30212f36994242c66b832f604eb05e6ec3e00e))
* detect BDD convention and record persistence decision in /plan ([#537](https://github.com/bdfinst/agentic-dev-team/issues/537)) ([d3f87fc](https://github.com/bdfinst/agentic-dev-team/commit/d3f87fc5de8f0519decb43137873f3650205b883))
* export approved plans' Gherkin via plan_gherkin_export post-approval ([#537](https://github.com/bdfinst/agentic-dev-team/issues/537)) ([1344fa6](https://github.com/bdfinst/agentic-dev-team/commit/1344fa66476af369b4a0cb333c03e9a85c2cab06))
* failure-path CLI contract for plan_gherkin_export ([#537](https://github.com/bdfinst/agentic-dev-team/issues/537)) ([4f79afe](https://github.com/bdfinst/agentic-dev-team/commit/4f79afe217544c1a125fa026ed0e83e47656196f))
* graduate context ceiling warning to summarization action bands ([29f5c3a](https://github.com/bdfinst/agentic-dev-team/commit/29f5c3a680157082488d05d315c4d906e748ff83))
* **hooks:** add absolute-token cap to context ceiling guard ([0caa619](https://github.com/bdfinst/agentic-dev-team/commit/0caa619253b6974c49bd928c05f06077543d0cab)), closes [#786](https://github.com/bdfinst/agentic-dev-team/issues/786)
* **hooks:** auto-detect context window from transcript model ([d1db9bd](https://github.com/bdfinst/agentic-dev-team/commit/d1db9bd17d463a03e586cbf06d5ce7270f5fa57d)), closes [#785](https://github.com/bdfinst/agentic-dev-team/issues/785)
* **hooks:** graduated bands keyed to multiples of the effective ceiling ([0abf2b0](https://github.com/bdfinst/agentic-dev-team/commit/0abf2b0ae13b4ae45589fe22f97d9227b5bf919b)), closes [#781](https://github.com/bdfinst/agentic-dev-team/issues/781)
* **hooks:** pin context-window detection to specific 1M model versions ([be80f77](https://github.com/bdfinst/agentic-dev-team/commit/be80f77126353c3718a9816b101299bae938fc90)), closes [#779](https://github.com/bdfinst/agentic-dev-team/issues/779)
* **hooks:** pinned message contract with bound + window provenance ([2be8fe2](https://github.com/bdfinst/agentic-dev-team/commit/2be8fe2cb29723f8773071caf86ec17f78063005)), closes [#780](https://github.com/bdfinst/agentic-dev-team/issues/780)
* JSON CLI contract for detect_bdd_convention ([#537](https://github.com/bdfinst/agentic-dev-team/issues/537)) ([e770279](https://github.com/bdfinst/agentic-dev-team/commit/e77027956d208b24508dc67d2b00feb46a745ae6))
* manifest signals and precedence in detect_bdd_convention ([#537](https://github.com/bdfinst/agentic-dev-team/issues/537)) ([85a6c61](https://github.com/bdfinst/agentic-dev-team/commit/85a6c615973a48fd68d8e28a8dc495638854f423))
* record Gherkin persistence decision in plan template ([#537](https://github.com/bdfinst/agentic-dev-team/issues/537)) ([61a5ff6](https://github.com/bdfinst/agentic-dev-team/commit/61a5ff6b86b9e93ee1a7b60156faf5246041eec4))


### Bug Fixes

* byte-level export fidelity and manifest-matcher hardening from slice reviews ([#537](https://github.com/bdfinst/agentic-dev-team/issues/537)) ([4c36c6a](https://github.com/bdfinst/agentic-dev-team/commit/4c36c6a7f20c993296ab43284e2f7d0a37643c19))
* drop pinned model snapshot id from plan SKILL.md example ([#778](https://github.com/bdfinst/agentic-dev-team/issues/778)) ([32e11f2](https://github.com/bdfinst/agentic-dev-team/commit/32e11f2bc48fe8b8277d2c0206de8e2a6cc1172a))
* harden plan_gherkin_export against escaping destinations ([#537](https://github.com/bdfinst/agentic-dev-team/issues/537)) ([21b664d](https://github.com/bdfinst/agentic-dev-team/commit/21b664d3f41f79f8ea206a9e8a147eb9dedefbfc))
* invoke shipped python scripts with python3, not bash ([#777](https://github.com/bdfinst/agentic-dev-team/issues/777)) ([82c63ea](https://github.com/bdfinst/agentic-dev-team/commit/82c63eac7c695d073d907c7bbb0e48a17b4e2dd7))
* never write .feature exports through planted symlinks ([#537](https://github.com/bdfinst/agentic-dev-team/issues/537)) ([ef138cf](https://github.com/bdfinst/agentic-dev-team/commit/ef138cfbc7d490a0624a5c92a4ef63d1ae728fb2))
* pin directory-only persistence recording and triad guard ([#537](https://github.com/bdfinst/agentic-dev-team/issues/537)) ([af0fda2](https://github.com/bdfinst/agentic-dev-team/commit/af0fda2eae3beb29ed8893f6b5145b0cfaa644c8))
* point install link and SARIF informationUri at bdfinst/agentic-dev-team ([#805](https://github.com/bdfinst/agentic-dev-team/issues/805)) ([567652e](https://github.com/bdfinst/agentic-dev-team/commit/567652e6bc4143d9f3de4aad25eaaba4179ab41d))
* restore exact claims-discipline wording in CLAUDE.md ([830677c](https://github.com/bdfinst/agentic-dev-team/commit/830677cb4ba08d534cb6e67c5d03abea435c3331))
* tier classification no longer over-triggers on the /ship-required default stance ([#778](https://github.com/bdfinst/agentic-dev-team/issues/778)) ([6cbf2b8](https://github.com/bdfinst/agentic-dev-team/commit/6cbf2b89ce37183ae8003a07a79d0170c4d1d92a))


### Code Refactoring

* extract Gherkin persistence procedure to a plan reference file ([#537](https://github.com/bdfinst/agentic-dev-team/issues/537)) ([c5c8a65](https://github.com/bdfinst/agentic-dev-team/commit/c5c8a6578786f148bf38fdd1a7e49127f3be1fd2))


### Documentation

* add Context Management user guide ([f9c7c70](https://github.com/bdfinst/agentic-dev-team/commit/f9c7c70df7157d078baba1b830293d9a7789277c)), closes [#783](https://github.com/bdfinst/agentic-dev-team/issues/783)
* align context ceiling docs with auto-detected window, 150K cap, and evidence-based 40% rationale ([f714eae](https://github.com/bdfinst/agentic-dev-team/commit/f714eae1d90fb4c5bd039d11f9b751dcedbaaef3))
* align skills, CLAUDE.md, and ADR 0011 with the shipped guard ([42fa885](https://github.com/bdfinst/agentic-dev-team/commit/42fa8859bf4b3d4650d8df1a6278d32bb580636a)), closes [#782](https://github.com/bdfinst/agentic-dev-team/issues/782)
* document model id-to-tier mapping for plan-review persona dispatch ([#778](https://github.com/bdfinst/agentic-dev-team/issues/778)) ([83ec7a4](https://github.com/bdfinst/agentic-dev-team/commit/83ec7a4a963e8f7dcfe2e7fcd6d2bf3801ed6942))
* note Gherkin .feature persistence in the /plan registry entry ([#537](https://github.com/bdfinst/agentic-dev-team/issues/537)) ([5ebf2e3](https://github.com/bdfinst/agentic-dev-team/commit/5ebf2e331fd9923b904eadb1d0f6909efb18f508))
* trim CLAUDE.md back under the 5000-char budget ([c4559be](https://github.com/bdfinst/agentic-dev-team/commit/c4559be5141a78cbd7aa403602da975e85de7655))


### Miscellaneous

* declare bdd-frameworks.md in slice 1 file surface ([#537](https://github.com/bdfinst/agentic-dev-team/issues/537)) ([d2c12d5](https://github.com/bdfinst/agentic-dev-team/commit/d2c12d547d6f828df1aa1597c36b193d268c7b78))
* rebuild knowledge index for context-ceiling doc updates ([c44ea8f](https://github.com/bdfinst/agentic-dev-team/commit/c44ea8fda41c6ba9471052aa57b1d0915d47e740))

## [9.2.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v9.1.0...dev-team-v9.2.0) (2026-07-02)


### Features

* extend check_md_references.py to validate anchor fragments ([f7dd077](https://github.com/bdfinst/agentic-dev-team/commit/f7dd07779d54092a1fdf12577b2edd8e05c0153e))


### Bug Fixes

* **build:** mandate /verify before a runtime-surface slice is done ([1ca3665](https://github.com/bdfinst/agentic-dev-team/commit/1ca366580c552c9df8edd6d9037287015e2f46ce))
* **claude-md:** restore claims-discipline sensor phrase after trim ([91ae4c5](https://github.com/bdfinst/agentic-dev-team/commit/91ae4c528e3e3340a70be1ae89786ec274db6ec1))
* **docs:** use fully-qualified dev-team:tech-writer in dispatch prose ([f0ca139](https://github.com/bdfinst/agentic-dev-team/commit/f0ca13905dadca5a0964d6b0b78161e1791564e7)), closes [#720](https://github.com/bdfinst/agentic-dev-team/issues/720)
* **hooks:** escalate verify-guard to a hard block for stuck loops ([3fd772c](https://github.com/bdfinst/agentic-dev-team/commit/3fd772c622efab0fcb2e1d0498ffcb310a13d61f)), closes [#708](https://github.com/bdfinst/agentic-dev-team/issues/708)
* **hooks:** purge stale bash-retry/verify-guard state files on write ([66cf777](https://github.com/bdfinst/agentic-dev-team/commit/66cf7778aaae8530aec5dc56bb3a8d488051ce8b))
* **hooks:** replace third-party PyYAML with a minimal stdlib parser ([bba1f9b](https://github.com/bdfinst/agentic-dev-team/commit/bba1f9b984b19e6a538e5853bce0c2be00ef8d80))
* **hooks:** require a logged reason for --no-verify/-n commit bypass ([4e3470c](https://github.com/bdfinst/agentic-dev-team/commit/4e3470c9cd3855971085c13a6e76235475c59860)), closes [#709](https://github.com/bdfinst/agentic-dev-team/issues/709)
* **hooks:** use in-process hashing in verify_guard_state instead of cksum ([08ee6e0](https://github.com/bdfinst/agentic-dev-team/commit/08ee6e05d260c0f6cb72cfdb35a91695d6a09e31))
* **install:** retire Git Bash hard-requirement on Windows ([5704a04](https://github.com/bdfinst/agentic-dev-team/commit/5704a04cbf262c85a24339f0249f61d94277c9b4))
* **model-routing-check:** invoke resolver with python3, not bash ([340f14c](https://github.com/bdfinst/agentic-dev-team/commit/340f14c5628f91c766acd8a7af4e8af94fa7d2f4)), closes [#718](https://github.com/bdfinst/agentic-dev-team/issues/718)
* **mutation-testing:** avoid real OS signal delivery in portable test ([f11beaa](https://github.com/bdfinst/agentic-dev-team/commit/f11beaaffaa6118dbece785fec5732afb3b4f82a))
* **mutation-testing:** terminate all live Stryker procs on signal, not one ([6de8d95](https://github.com/bdfinst/agentic-dev-team/commit/6de8d959bac2e9f5f11116e27a437f5bbfb68172))
* **proxy-resilience:** consolidate proxy pointers to stay under CLAUDE.md budget ([4943e4e](https://github.com/bdfinst/agentic-dev-team/commit/4943e4e43a65df4c0e600fc6ead53a24b5b99d77))
* **scripts:** bound shell subprocess calls with a timeout ([cb5e802](https://github.com/bdfinst/agentic-dev-team/commit/cb5e80296e4858a74a8107ffaa5b75503b7b8934))
* **skills:** add diagnose-before-retry rule to /build ([c896654](https://github.com/bdfinst/agentic-dev-team/commit/c896654cbbe92b2d8b735995479ffdd6e01d0b98)), closes [#710](https://github.com/bdfinst/agentic-dev-team/issues/710)
* **skills:** add pre-switch verification to branch-workflow ([4be5516](https://github.com/bdfinst/agentic-dev-team/commit/4be5516a2fd0145c394ffa17f94ce3f2a07a6b7c)), closes [#714](https://github.com/bdfinst/agentic-dev-team/issues/714)
* **skills:** extend quality-gate-pipeline with external UI citation guidance ([91746bb](https://github.com/bdfinst/agentic-dev-team/commit/91746bb86e7375fdc5aa989382911d62b7bacf44)), closes [#728](https://github.com/bdfinst/agentic-dev-team/issues/728)
* **skills:** pair branch-workflow cleanup with EnterWorktree/ExitWorktree ([3751720](https://github.com/bdfinst/agentic-dev-team/commit/37517208a0f6f172c3f8709f9d756c3c497e0aa2)), closes [#716](https://github.com/bdfinst/agentic-dev-team/issues/716)
* **telemetry:** resolve dead-surface audit of never-invoked agents ([#712](https://github.com/bdfinst/agentic-dev-team/issues/712)) ([9b8a7c2](https://github.com/bdfinst/agentic-dev-team/commit/9b8a7c24e2744a9c6c11b6f385613a287b461847))
* **tests:** extend hermetic-adoption gate to plugins/dev-team/tests/**/*.py ([649c4ce](https://github.com/bdfinst/agentic-dev-team/commit/649c4ce82667eeab811d5ed34e1a4b8deff9cfc7)), closes [#715](https://github.com/bdfinst/agentic-dev-team/issues/715)


### Code Refactoring

* **hooks:** dedupe model-band helpers into model_resolve ([758a28b](https://github.com/bdfinst/agentic-dev-team/commit/758a28b0d0a9315f9b95b736d55883e68b22124d))
* **hooks:** dedupe stdin-JSON-read helper into hooks/lib/stdin_json.py ([dbfb953](https://github.com/bdfinst/agentic-dev-team/commit/dbfb9532a64df584f2dc1c62d12184bec32ab2a9))
* **hooks:** rename magic numbers and cryptic identifiers in 4 hooks ([b3d8d07](https://github.com/bdfinst/agentic-dev-team/commit/b3d8d07f5732a82f4587c704d378b07a937e7b67))
* **hooks:** share the 5000-char / 500-line token-efficiency thresholds ([7a44221](https://github.com/bdfinst/agentic-dev-team/commit/7a44221a74060138d997e6e31e8e80fb1fd38f48))
* **hooks:** stop double-parsing the ladder JSON in resolve_band() ([b73a444](https://github.com/bdfinst/agentic-dev-team/commit/b73a444f274d64d6252d29d9f0f3025d7c729bb5))
* **mutation-adapters:** dedupe first-changed-source-file lookup ([935ad37](https://github.com/bdfinst/agentic-dev-team/commit/935ad375414575497adf2286e8b926cf592c2a07))
* **scripts:** dedupe issue-dict builders into review_result.make_issue ([ed212e1](https://github.com/bdfinst/agentic-dev-team/commit/ed212e15d27e31313ba525dbaf4621621e4337be))
* **skills:** extract plan file template to references/plan-template.md ([dad1b07](https://github.com/bdfinst/agentic-dev-team/commit/dad1b0763d3c183d5f1f4bf972e9dfa6fb200288))


### Performance Improvements

* **hooks:** rotate disposed entries out of pending-review.jsonl ([12c9a41](https://github.com/bdfinst/agentic-dev-team/commit/12c9a41ca2db4e1079672122ed8b8dc7269531ea))
* **hooks:** tail-read cost meter transcript instead of full re-parse ([0e73d8c](https://github.com/bdfinst/agentic-dev-team/commit/0e73d8c89a802b92de3d402ebe11485fab02a02d))


### Documentation

* **agents,skills:** recover from Edit stale-old_string via re-Read ([f5fa055](https://github.com/bdfinst/agentic-dev-team/commit/f5fa05557bee2f428884f809c4eb5a1362721486)), closes [#726](https://github.com/bdfinst/agentic-dev-team/issues/726)
* **agents:** sync agent_info.md review-agent table with agent-registry.md ([1e5dadd](https://github.com/bdfinst/agentic-dev-team/commit/1e5dadd41b59042d18be7a4966e917507f2c5baa))
* **ci-debugging:** add Monitor timeout_ms guidance for long-running jobs ([a814a67](https://github.com/bdfinst/agentic-dev-team/commit/a814a67f7ffe6178d922a0c4832c21a72e9ade68)), closes [#721](https://github.com/bdfinst/agentic-dev-team/issues/721)
* document frontmatter extension keys, drop stale skip-guard, clarify ADR 0015 scope ([680c060](https://github.com/bdfinst/agentic-dev-team/commit/680c0607c68174db1c508373e43e65c29599b896))
* fix bash-migration doc drift (dead agent refs, stale .sh names, ADR TOC) ([c991c3d](https://github.com/bdfinst/agentic-dev-team/commit/c991c3dd1aa28b3e669deb348501e855ee08c145))
* **knowledge:** document proxy connection-refused retry/surface policy ([7607bba](https://github.com/bdfinst/agentic-dev-team/commit/7607bba116313026b4c75cd96fcd49e949ca7fab)), closes [#724](https://github.com/bdfinst/agentic-dev-team/issues/724)
* **proxy-resilience:** add backoff/retry ceiling convention for proxy rate limits ([f3ded18](https://github.com/bdfinst/agentic-dev-team/commit/f3ded1851f60f2e28316ca416f756d4e7b590370)), closes [#723](https://github.com/bdfinst/agentic-dev-team/issues/723)
* **skills:** add fast feedback loop guidance to browser-testing ([7fe8b43](https://github.com/bdfinst/agentic-dev-team/commit/7fe8b4338bbad52cd66344ab1e0973640b59f81f)), closes [#725](https://github.com/bdfinst/agentic-dev-team/issues/725)

## [9.1.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v9.0.0...dev-team-v9.1.0) (2026-07-02)


### Features

* **mutation-testing:** first-class Stryker.NET slicing + slice-level parallelism ([#561](https://github.com/bdfinst/agentic-dev-team/issues/561)) ([1cc52b0](https://github.com/bdfinst/agentic-dev-team/commit/1cc52b0636b117a2185613bdfc72c003eed7a951))


### Bug Fixes

* **skills:** grant code-review the Agent tool it already instructs ([37568f4](https://github.com/bdfinst/agentic-dev-team/commit/37568f4f84d11621b12ab97e44a6171b91db0132)), closes [#730](https://github.com/bdfinst/agentic-dev-team/issues/730)

## [9.0.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v8.4.0...dev-team-v9.0.0) (2026-07-02)


### ⚠ BREAKING CHANGES

* **mutation-testing:** The shipped bash scripts (csharp-stryker-net-wrapper.sh, csharp-stryker-net-status-loop.sh) are removed. Downstream .NET operators who copied them into their repo's scripts/ must migrate to csharp_stryker_net_wrapper.py + csharp_stryker_net_status_loop.py. See plugins/dev-team/skills/mutation-testing/references/languages/csharp-stryker-net.md for the current install + run instructions.
* **test-improve:** consolidate /test-modernize and /test-upgrade into /test-improve ([#536](https://github.com/bdfinst/agentic-dev-team/issues/536)) (#566)

### Features

* **agents:** mutation-kill catches DI-wiring files by signal alone ([#667](https://github.com/bdfinst/agentic-dev-team/issues/667)) ([1206210](https://github.com/bdfinst/agentic-dev-team/commit/1206210465589567916ef44268cb34f4ccf33a92))
* **agents:** mutation-kill escalation respects the Standard CompileError trap ([#667](https://github.com/bdfinst/agentic-dev-team/issues/667)) ([ff470c5](https://github.com/bdfinst/agentic-dev-team/commit/ff470c5c39ee8a04e986305b29f7436b1993c054))
* **agents:** mutation-kill persists per-file convergence history ([#667](https://github.com/bdfinst/agentic-dev-team/issues/667)) ([b072919](https://github.com/bdfinst/agentic-dev-team/commit/b072919849e816f47015daf2fb145570622b38ea))
* **agents:** mutation-kill shrinks --mutate glob from convergence history ([#667](https://github.com/bdfinst/agentic-dev-team/issues/667)) ([b71fd9a](https://github.com/bdfinst/agentic-dev-team/commit/b71fd9a0e9e80de8de3d3e8ba3cc302d7bc51f51))
* **agents:** mutation-kill tiers Basic-then-Standard mutation levels ([#667](https://github.com/bdfinst/agentic-dev-team/issues/667)) ([8c25d33](https://github.com/bdfinst/agentic-dev-team/commit/8c25d33fc52e75eae4eb6e6e2cfdb0bde0c5d0b4))
* **hooks:** port agent-model-resolve to python ([#585](https://github.com/bdfinst/agentic-dev-team/issues/585)) ([e9c9396](https://github.com/bdfinst/agentic-dev-team/commit/e9c93964fbc8acf0aa3bb37c774ef0cd900f4143)), closes [#572](https://github.com/bdfinst/agentic-dev-team/issues/572)
* **hooks:** port bash-retry-guard to python ([#591](https://github.com/bdfinst/agentic-dev-team/issues/591)) ([#629](https://github.com/bdfinst/agentic-dev-team/issues/629)) ([4ea68d8](https://github.com/bdfinst/agentic-dev-team/commit/4ea68d8e91f643ef8c399c9246ee7fccd2bb44ee)), closes [#572](https://github.com/bdfinst/agentic-dev-team/issues/572)
* **hooks:** port codegraph-bootstrap to python ([#592](https://github.com/bdfinst/agentic-dev-team/issues/592)) ([#632](https://github.com/bdfinst/agentic-dev-team/issues/632)) ([189ac4d](https://github.com/bdfinst/agentic-dev-team/commit/189ac4dab8fd6d5f40a5943b1245111c29b41f13)), closes [#572](https://github.com/bdfinst/agentic-dev-team/issues/572)
* **hooks:** port codegraph-nudge to python ([#593](https://github.com/bdfinst/agentic-dev-team/issues/593)) ([#634](https://github.com/bdfinst/agentic-dev-team/issues/634)) ([9507ddf](https://github.com/bdfinst/agentic-dev-team/commit/9507ddfa65aecb84f4789737c00fb2467649d452)), closes [#572](https://github.com/bdfinst/agentic-dev-team/issues/572)
* **hooks:** port codegraph-turn-mark to python ([#594](https://github.com/bdfinst/agentic-dev-team/issues/594)) ([#638](https://github.com/bdfinst/agentic-dev-team/issues/638)) ([f3bbb4d](https://github.com/bdfinst/agentic-dev-team/commit/f3bbb4df57a66aabc5b8a0f73986abeb85f0c5b2)), closes [#572](https://github.com/bdfinst/agentic-dev-team/issues/572)
* **hooks:** port context-ceiling-guard to python ([#595](https://github.com/bdfinst/agentic-dev-team/issues/595)) ([#644](https://github.com/bdfinst/agentic-dev-team/issues/644)) ([05a57dd](https://github.com/bdfinst/agentic-dev-team/commit/05a57dd6cbe44b5fb6bbfe5439f6756c1b21783a)), closes [#572](https://github.com/bdfinst/agentic-dev-team/issues/572)
* **hooks:** port contract-version-guard to python ([#596](https://github.com/bdfinst/agentic-dev-team/issues/596)) ([dffa130](https://github.com/bdfinst/agentic-dev-team/commit/dffa130a0734c26b3b451d0a21e59abdf903720d)), closes [#572](https://github.com/bdfinst/agentic-dev-team/issues/572)
* **hooks:** port cost-meter dispatcher to python ([#597](https://github.com/bdfinst/agentic-dev-team/issues/597)) ([f6859b5](https://github.com/bdfinst/agentic-dev-team/commit/f6859b597b9d410fe5597c306e6527da31791447)), closes [#572](https://github.com/bdfinst/agentic-dev-team/issues/572)
* **hooks:** port destructive-guard to python ([#598](https://github.com/bdfinst/agentic-dev-team/issues/598)) ([#654](https://github.com/bdfinst/agentic-dev-team/issues/654)) ([1f94854](https://github.com/bdfinst/agentic-dev-team/commit/1f9485433bed5f5130400dda4665fb2d3ac6a716)), closes [#572](https://github.com/bdfinst/agentic-dev-team/issues/572)
* **hooks:** port eval-compliance-check to python ([#599](https://github.com/bdfinst/agentic-dev-team/issues/599)) ([e1ed65d](https://github.com/bdfinst/agentic-dev-team/commit/e1ed65d848f7d74053c61d62cb7929d851daf7d6)), closes [#572](https://github.com/bdfinst/agentic-dev-team/issues/572)
* **hooks:** port js-fp-review to python ([#600](https://github.com/bdfinst/agentic-dev-team/issues/600)) ([bab8507](https://github.com/bdfinst/agentic-dev-team/commit/bab85073b40bab41d3e1cb506a228948c5e17082)), closes [#572](https://github.com/bdfinst/agentic-dev-team/issues/572)
* **hooks:** port knowledge-index hook to python ([#580](https://github.com/bdfinst/agentic-dev-team/issues/580)) ([#639](https://github.com/bdfinst/agentic-dev-team/issues/639)) ([fb15a9d](https://github.com/bdfinst/agentic-dev-team/commit/fb15a9d4c94a30aae746d4bfe1575a40e018da45)), closes [#572](https://github.com/bdfinst/agentic-dev-team/issues/572)
* **hooks:** port knowledge-index-paths shared lib to python ([#575](https://github.com/bdfinst/agentic-dev-team/issues/575)) ([#621](https://github.com/bdfinst/agentic-dev-team/issues/621)) ([ff1ebbb](https://github.com/bdfinst/agentic-dev-team/commit/ff1ebbb7b55263c9ebc5d684f2265f4b60bfeaae)), closes [#572](https://github.com/bdfinst/agentic-dev-team/issues/572)
* **hooks:** port pre-commit-detect + review-gate-hash shared libs to python ([#576](https://github.com/bdfinst/agentic-dev-team/issues/576)) ([#623](https://github.com/bdfinst/agentic-dev-team/issues/623)) ([7dd297a](https://github.com/bdfinst/agentic-dev-team/commit/7dd297a8dfd046a520847a69bea5781812058cc2)), closes [#572](https://github.com/bdfinst/agentic-dev-team/issues/572)
* **hooks:** port pre-commit-knowledge-index to python ([#582](https://github.com/bdfinst/agentic-dev-team/issues/582)) ([#643](https://github.com/bdfinst/agentic-dev-team/issues/643)) ([2c98625](https://github.com/bdfinst/agentic-dev-team/commit/2c9862558af7250a0f869a89469db807db494f94)), closes [#572](https://github.com/bdfinst/agentic-dev-team/issues/572)
* **hooks:** port pre-commit-review to python ([#583](https://github.com/bdfinst/agentic-dev-team/issues/583)) ([#646](https://github.com/bdfinst/agentic-dev-team/issues/646)) ([42c47bd](https://github.com/bdfinst/agentic-dev-team/commit/42c47bdc2e0099d63cd1864f1ae0dbcaf9fed216)), closes [#572](https://github.com/bdfinst/agentic-dev-team/issues/572)
* **hooks:** port session-model-banner to python ([#586](https://github.com/bdfinst/agentic-dev-team/issues/586)) ([5c4cb5e](https://github.com/bdfinst/agentic-dev-team/commit/5c4cb5e2ab879f256819cfad1e5078eeb8572430)), closes [#572](https://github.com/bdfinst/agentic-dev-team/issues/572)
* **hooks:** python hook contract + parity harness + reference port ([#574](https://github.com/bdfinst/agentic-dev-team/issues/574)) ([#620](https://github.com/bdfinst/agentic-dev-team/issues/620)) ([b1ccc82](https://github.com/bdfinst/agentic-dev-team/commit/b1ccc8261a8d3edd6339e645b7c2b62cff85e3e1)), closes [#572](https://github.com/bdfinst/agentic-dev-team/issues/572)
* **hooks:** python port of token-efficiency-review ([#607](https://github.com/bdfinst/agentic-dev-team/issues/607)) ([#647](https://github.com/bdfinst/agentic-dev-team/issues/647)) ([db40b79](https://github.com/bdfinst/agentic-dev-team/commit/db40b79a11ee5cdacd8adf5e03402986fa7c0e0d)), closes [#572](https://github.com/bdfinst/agentic-dev-team/issues/572)
* **hooks:** python port of verify-guard ([#608](https://github.com/bdfinst/agentic-dev-team/issues/608)) ([#651](https://github.com/bdfinst/agentic-dev-team/issues/651)) ([2b2a461](https://github.com/bdfinst/agentic-dev-team/commit/2b2a4612b034843d87e5419996f6e48e46b75911)), closes [#572](https://github.com/bdfinst/agentic-dev-team/issues/572)
* **hooks:** python port of version-check ([#609](https://github.com/bdfinst/agentic-dev-team/issues/609)) ([#628](https://github.com/bdfinst/agentic-dev-team/issues/628)) ([ec80ed3](https://github.com/bdfinst/agentic-dev-team/commit/ec80ed3ec035df7e2974188844df03d7aa22ad3d)), closes [#572](https://github.com/bdfinst/agentic-dev-team/issues/572)
* **install:** port install.sh to python + shell trampoline ([#616](https://github.com/bdfinst/agentic-dev-team/issues/616)) ([d5ed5fc](https://github.com/bdfinst/agentic-dev-team/commit/d5ed5fce8d214da092f7e01a948c17d4458e35a3)), closes [#572](https://github.com/bdfinst/agentic-dev-team/issues/572)
* **mutation-testing:** pretooluse hook enforces step 1c smoke gate ([#565](https://github.com/bdfinst/agentic-dev-team/issues/565)) ([#569](https://github.com/bdfinst/agentic-dev-team/issues/569)) ([2b62b50](https://github.com/bdfinst/agentic-dev-team/commit/2b62b50ec9ec5240f59a571f6a43a25e892f667f))
* **mutation-testing:** python port of wrapper + status loop ([#572](https://github.com/bdfinst/agentic-dev-team/issues/572) phase 1) ([#573](https://github.com/bdfinst/agentic-dev-team/issues/573)) ([620e8d8](https://github.com/bdfinst/agentic-dev-team/commit/620e8d858c2be5c99b7fa36a82927f16de660764))
* **mutation-testing:** reference wrapper + status loop for .NET long runs (closes [#558](https://github.com/bdfinst/agentic-dev-team/issues/558), [#559](https://github.com/bdfinst/agentic-dev-team/issues/559)) ([#563](https://github.com/bdfinst/agentic-dev-team/issues/563)) ([e3e4b2f](https://github.com/bdfinst/agentic-dev-team/commit/e3e4b2fa60c7831124d469e38c6a1f27354cffa4))
* **mutation-testing:** workflow-enforced smoke gate + solution-path warning (closes [#554](https://github.com/bdfinst/agentic-dev-team/issues/554), [#557](https://github.com/bdfinst/agentic-dev-team/issues/557)) ([#562](https://github.com/bdfinst/agentic-dev-team/issues/562)) ([3151e2d](https://github.com/bdfinst/agentic-dev-team/commit/3151e2df0f2f0187b98043d3637369f0e3ea5948))
* **scripts:** --stryker-concurrency/STRYKER_MUTANT_CONCURRENCY override for wrapper default ([#667](https://github.com/bdfinst/agentic-dev-team/issues/667)) ([8a53dd1](https://github.com/bdfinst/agentic-dev-team/commit/8a53dd179a179a9fd2ec01f4db52411494be082c))
* **scripts:** port build-worktree-baseref to python ([#587](https://github.com/bdfinst/agentic-dev-team/issues/587)) ([eda5527](https://github.com/bdfinst/agentic-dev-team/commit/eda552763e2c7ff4b1b0998ccd9e7c8510711141)), closes [#572](https://github.com/bdfinst/agentic-dev-team/issues/572)
* **scripts:** python port of build-jobs ([#610](https://github.com/bdfinst/agentic-dev-team/issues/610)) ([#642](https://github.com/bdfinst/agentic-dev-team/issues/642)) ([77ceb14](https://github.com/bdfinst/agentic-dev-team/commit/77ceb149d21b22837353913b26dc13badb638284)), closes [#572](https://github.com/bdfinst/agentic-dev-team/issues/572)
* **scripts:** python port of build-wave ([#611](https://github.com/bdfinst/agentic-dev-team/issues/611)) ([#631](https://github.com/bdfinst/agentic-dev-team/issues/631)) ([13fbc3e](https://github.com/bdfinst/agentic-dev-team/commit/13fbc3e5ca7d317ac43c3b0ea9ec48c505bb977b)), closes [#572](https://github.com/bdfinst/agentic-dev-team/issues/572)
* **scripts:** python port of build-wave-reconcile ([#612](https://github.com/bdfinst/agentic-dev-team/issues/612)) ([#637](https://github.com/bdfinst/agentic-dev-team/issues/637)) ([bd57b1d](https://github.com/bdfinst/agentic-dev-team/commit/bd57b1d6838ea8aee10a136ab0d1a5e8eff1b041)), closes [#572](https://github.com/bdfinst/agentic-dev-team/issues/572)
* **scripts:** python port of git-origin-host ([#613](https://github.com/bdfinst/agentic-dev-team/issues/613)) ([#622](https://github.com/bdfinst/agentic-dev-team/issues/622)) ([3b2f0d8](https://github.com/bdfinst/agentic-dev-team/commit/3b2f0d8af5ca391619cade00fe786e3d21d0d60e)), closes [#572](https://github.com/bdfinst/agentic-dev-team/issues/572)
* **scripts:** python port of issue-deps ([#614](https://github.com/bdfinst/agentic-dev-team/issues/614)) ([#653](https://github.com/bdfinst/agentic-dev-team/issues/653)) ([e3e26f0](https://github.com/bdfinst/agentic-dev-team/commit/e3e26f010d31a3bdd728683ef9eacd8501ca8e73)), closes [#572](https://github.com/bdfinst/agentic-dev-team/issues/572)
* **scripts:** python port of recon-inventory ([#615](https://github.com/bdfinst/agentic-dev-team/issues/615)) ([6c956ac](https://github.com/bdfinst/agentic-dev-team/commit/6c956ac892b79d4ffbb818a894014ec9a3272326)), closes [#572](https://github.com/bdfinst/agentic-dev-team/issues/572)
* **scripts:** stryker.net wrapper defaults concurrency to cores-2 ([#667](https://github.com/bdfinst/agentic-dev-team/issues/667)) ([ab4ca3f](https://github.com/bdfinst/agentic-dev-team/commit/ab4ca3fd000d06a85c62016479f912340ef0a3d7))
* **skills:** python port of collect-domain-signals ([#617](https://github.com/bdfinst/agentic-dev-team/issues/617)) ([#657](https://github.com/bdfinst/agentic-dev-team/issues/657)) ([585a755](https://github.com/bdfinst/agentic-dev-team/commit/585a755d843cdd680137eed536776e9d137bd19d)), closes [#572](https://github.com/bdfinst/agentic-dev-team/issues/572)
* **test-improve:** consolidate /test-modernize and /test-upgrade into /test-improve ([#536](https://github.com/bdfinst/agentic-dev-team/issues/536)) ([#566](https://github.com/bdfinst/agentic-dev-team/issues/566)) ([d6563f5](https://github.com/bdfinst/agentic-dev-team/commit/d6563f526ef0aa6e80e732f46e863c560f9b25f3))
* **test-improve:** scaffold + worker parameterization (Slices 1, 11 of [#536](https://github.com/bdfinst/agentic-dev-team/issues/536)) ([#555](https://github.com/bdfinst/agentic-dev-team/issues/555)) ([d8a6ad1](https://github.com/bdfinst/agentic-dev-team/commit/d8a6ad1d7256c9dcca3589bd0b33ef6261b955bc))


### Bug Fixes

* **agents:** correct quality-targets-converge/SKILL.md cross-reference path ([1f2faf2](https://github.com/bdfinst/agentic-dev-team/commit/1f2faf2f58445158012558a0268a8c2c9da04780))
* **build:** worktree agents inherit caller HEAD via detect-and-warn ([#553](https://github.com/bdfinst/agentic-dev-team/issues/553)) ([#560](https://github.com/bdfinst/agentic-dev-team/issues/560)) ([2655c83](https://github.com/bdfinst/agentic-dev-team/commit/2655c83384ccb0caa353826321439a8e98c143ef))
* **ci:** cross-platform pytest fixtures for the wrapper on windows ([#619](https://github.com/bdfinst/agentic-dev-team/issues/619)) ([4dfe28f](https://github.com/bdfinst/agentic-dev-team/commit/4dfe28f5b088c8924a5ec4746b61516769f7ed24))
* **mutation-testing:** probe dotnet-root across macos + linux + windows git bash ([#564](https://github.com/bdfinst/agentic-dev-team/issues/564)) ([#568](https://github.com/bdfinst/agentic-dev-team/issues/568)) ([143bbd9](https://github.com/bdfinst/agentic-dev-team/commit/143bbd9147bd3759b6863a8c9d5ac75fe9b86c5c))


### Code Refactoring

* **mutation-testing:** remove bash wrapper + tests, adopt python-only ([#581](https://github.com/bdfinst/agentic-dev-team/issues/581)) ([f2fb9e9](https://github.com/bdfinst/agentic-dev-team/commit/f2fb9e9da67d53e9e4328b5b2041e7a4ac3e18ea))
* **test-design:** resolve smell-review/advisor remedy overlap at source ([#534](https://github.com/bdfinst/agentic-dev-team/issues/534)) ([#547](https://github.com/bdfinst/agentic-dev-team/issues/547)) ([e31b09c](https://github.com/bdfinst/agentic-dev-team/commit/e31b09c4154295901d0f58e98def1df6fb54f7bc))


### Documentation

* **mutation-testing:** document convergence-derived glob negations ([#667](https://github.com/bdfinst/agentic-dev-team/issues/667)) ([045dc5f](https://github.com/bdfinst/agentic-dev-team/commit/045dc5f33350a3c502283ee788bb82c4aec1d944))
* **mutation-testing:** document tiered mutation-level example commands ([#667](https://github.com/bdfinst/agentic-dev-team/issues/667)) ([03b79db](https://github.com/bdfinst/agentic-dev-team/commit/03b79dbc8e0d432353720e01d94ca3e024eb9324))
* **mutation-testing:** document wrapper concurrency default ([#667](https://github.com/bdfinst/agentic-dev-team/issues/667)) ([9061fc6](https://github.com/bdfinst/agentic-dev-team/commit/9061fc680a55875f443f990e7d88f66aecfd6686))
* **mutation-testing:** fix cross-reference direction and soften overclaimed parity wording ([6927c59](https://github.com/bdfinst/agentic-dev-team/commit/6927c59433ae8b4de7d1ca59f06c3257981a884f))
* **mutation-testing:** fix intra-file anchor slug for the new perTest section ([d2000d1](https://github.com/bdfinst/agentic-dev-team/commit/d2000d1332cf341ff218d5b5ba61440c912e4b82))
* **mutation-testing:** recommend coverage-analysis perTest default for xunit.v2-shim Stryker.NET projects ([0770c27](https://github.com/bdfinst/agentic-dev-team/commit/0770c27e0c2a4928d131053084aad478351d186a))
* **mutation-testing:** recommend local install with language-specific install commands ([#556](https://github.com/bdfinst/agentic-dev-team/issues/556)) ([d277694](https://github.com/bdfinst/agentic-dev-team/commit/d277694d6e8395858630f109a84938f3fdc28c9b))
* **mutation-testing:** stop showing coverage-analysis as a Stryker.NET CLI flag ([47e8825](https://github.com/bdfinst/agentic-dev-team/commit/47e8825051905244c4cde954e6302d0993f5683f))
* **mutation-testing:** warn that '&lt;tool&gt; | tee' masks exit code ([#550](https://github.com/bdfinst/agentic-dev-team/issues/550)) ([#552](https://github.com/bdfinst/agentic-dev-team/issues/552)) ([b65e90e](https://github.com/bdfinst/agentic-dev-team/commit/b65e90e739d644f62635774a9f943993b3bb3bf1))
* update cross-references to bats files ported in [#671](https://github.com/bdfinst/agentic-dev-team/issues/671) ([c8ed195](https://github.com/bdfinst/agentic-dev-team/commit/c8ed195cfdf6a0c3db06d6b5d274aa8587164f1d))


### Miscellaneous

* **572:** remove all shipped bash + parity harness; close epic ([#618](https://github.com/bdfinst/agentic-dev-team/issues/618)) ([d6af7e2](https://github.com/bdfinst/agentic-dev-team/commit/d6af7e266bce71cf000af25deed6ae346928ffc6))
* **hooks:** port model-resolve shared lib to python ([#572](https://github.com/bdfinst/agentic-dev-team/issues/572).C0) ([#626](https://github.com/bdfinst/agentic-dev-team/issues/626)) ([9d6715d](https://github.com/bdfinst/agentic-dev-team/commit/9d6715d3fc2f44f0376caf13365e5d1950765a46)), closes [#577](https://github.com/bdfinst/agentic-dev-team/issues/577)
* **hooks:** port mutation-adapters lib + 4 adapters to python ([#572](https://github.com/bdfinst/agentic-dev-team/issues/572).D0) ([#625](https://github.com/bdfinst/agentic-dev-team/issues/625)) ([4308291](https://github.com/bdfinst/agentic-dev-team/commit/430829117d1171f6e3f861c0fa6e9b483e244ec1)), closes [#578](https://github.com/bdfinst/agentic-dev-team/issues/578)
* **hooks:** port mutation-gate to python ([#572](https://github.com/bdfinst/agentic-dev-team/issues/572)) ([#655](https://github.com/bdfinst/agentic-dev-team/issues/655)) ([b0681b7](https://github.com/bdfinst/agentic-dev-team/commit/b0681b708b842051af11c70652e2e769d6573da4)), closes [#588](https://github.com/bdfinst/agentic-dev-team/issues/588)
* **hooks:** port post-format to python ([#572](https://github.com/bdfinst/agentic-dev-team/issues/572)) ([#630](https://github.com/bdfinst/agentic-dev-team/issues/630)) ([b6bae0c](https://github.com/bdfinst/agentic-dev-team/commit/b6bae0cb414b3b67112497a5a8f95a29197fddb0)), closes [#601](https://github.com/bdfinst/agentic-dev-team/issues/601)
* **hooks:** port pre-tool-guard to python ([#572](https://github.com/bdfinst/agentic-dev-team/issues/572)) ([#633](https://github.com/bdfinst/agentic-dev-team/issues/633)) ([ee51a0c](https://github.com/bdfinst/agentic-dev-team/commit/ee51a0c5f8f9fe038f1e7299989a19f46c97b665)), closes [#602](https://github.com/bdfinst/agentic-dev-team/issues/602)
* **hooks:** port session-learning-trigger to python ([#572](https://github.com/bdfinst/agentic-dev-team/issues/572)) ([#636](https://github.com/bdfinst/agentic-dev-team/issues/636)) ([b0715c3](https://github.com/bdfinst/agentic-dev-team/commit/b0715c3157a21e79260f327f602cc33e1e50fc7d)), closes [#603](https://github.com/bdfinst/agentic-dev-team/issues/603)
* **hooks:** port skills-index dispatcher to python ([#572](https://github.com/bdfinst/agentic-dev-team/issues/572)) ([#641](https://github.com/bdfinst/agentic-dev-team/issues/641)) ([c65b096](https://github.com/bdfinst/agentic-dev-team/commit/c65b096323fdda028dbdd8f14cef5cd83846e2e3)), closes [#604](https://github.com/bdfinst/agentic-dev-team/issues/604)
* **hooks:** port tdd-guard to python ([#572](https://github.com/bdfinst/agentic-dev-team/issues/572)) ([#645](https://github.com/bdfinst/agentic-dev-team/issues/645)) ([8cf5bb4](https://github.com/bdfinst/agentic-dev-team/commit/8cf5bb44047c2618cb3bb2a2a42ea8497ba409c9)), closes [#605](https://github.com/bdfinst/agentic-dev-team/issues/605)
* **hooks:** port telemetry dispatcher to python ([#572](https://github.com/bdfinst/agentic-dev-team/issues/572)) ([#648](https://github.com/bdfinst/agentic-dev-team/issues/648)) ([52f411a](https://github.com/bdfinst/agentic-dev-team/commit/52f411a07a0eca703ea291abb0e6704cd5d1b60b)), closes [#606](https://github.com/bdfinst/agentic-dev-team/issues/606)
* **hooks:** remove mutation-testing-smoke-gate.sh; python default ([#584](https://github.com/bdfinst/agentic-dev-team/issues/584)) ([95404df](https://github.com/bdfinst/agentic-dev-team/commit/95404dffe899cf15db8513352462af0c123e6522))
* remove ACI-branded references from shipped plugin content ([98a604c](https://github.com/bdfinst/agentic-dev-team/commit/98a604cef34b7f2d74df06ce3d5efc52a425e9ac)), closes [#678](https://github.com/bdfinst/agentic-dev-team/issues/678)
* **scripts:** port plan-parse shared lib to python ([#572](https://github.com/bdfinst/agentic-dev-team/issues/572).E0) ([#627](https://github.com/bdfinst/agentic-dev-team/issues/627)) ([c9c4e57](https://github.com/bdfinst/agentic-dev-team/commit/c9c4e57cd436301333e1730538afb633c05b76d4)), closes [#579](https://github.com/bdfinst/agentic-dev-team/issues/579)
* **scripts:** port plan-waves to python ([#572](https://github.com/bdfinst/agentic-dev-team/issues/572)) ([#649](https://github.com/bdfinst/agentic-dev-team/issues/649)) ([3e88ff5](https://github.com/bdfinst/agentic-dev-team/commit/3e88ff5ca76ccfd9885818436e343f09deb45750)), closes [#589](https://github.com/bdfinst/agentic-dev-team/issues/589)

## [8.4.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v8.3.4...dev-team-v8.4.0) (2026-07-01)


### Features

* **mutation-testing:** 8 improvements from .NET mutation drive ([#544](https://github.com/bdfinst/agentic-dev-team/issues/544)) ([6648b80](https://github.com/bdfinst/agentic-dev-team/commit/6648b8035770b7c50f4644101cd627a1ffa3376e))
* **mutation-testing:** honest score, timeout warning, NoCoverage-first triage, ([#521](https://github.com/bdfinst/agentic-dev-team/issues/521)) ([#545](https://github.com/bdfinst/agentic-dev-team/issues/545)) ([069cd00](https://github.com/bdfinst/agentic-dev-team/commit/069cd00b19e66191ca864bb8949633a75f7dd388))
* **mutmut:** add Python mutation testing adapter + dispatch wiring ([#518](https://github.com/bdfinst/agentic-dev-team/issues/518)) ([69da27f](https://github.com/bdfinst/agentic-dev-team/commit/69da27f7d21da6cfac04c2c60cf72f18cd6ce475))
* **stack-aware:** wire reference loading into three test-strategy skills/agents ([#524](https://github.com/bdfinst/agentic-dev-team/issues/524)) ([#530](https://github.com/bdfinst/agentic-dev-team/issues/530)) ([2f97705](https://github.com/bdfinst/agentic-dev-team/commit/2f97705541cbd19e93f9b1dd2310213cbda9610d))


### Bug Fixes

* **knowledge:** correct misrouted csharp-http-client-testing.md references ([#520](https://github.com/bdfinst/agentic-dev-team/issues/520)) ([0a3a70d](https://github.com/bdfinst/agentic-dev-team/commit/0a3a70d2ebf48ef0ed2c8680a7d344def424a95a))
* **pitest:** class scoping, withHistory, per-mutant timeout, multi-module Maven ([#517](https://github.com/bdfinst/agentic-dev-team/issues/517)) ([e85ae92](https://github.com/bdfinst/agentic-dev-team/commit/e85ae92cdffdd6b6ee416332301c33dc43bf8bb8))
* **plan:** remove AC mirror from Build Progress template ([#526](https://github.com/bdfinst/agentic-dev-team/issues/526)) ([#538](https://github.com/bdfinst/agentic-dev-team/issues/538)) ([f60df58](https://github.com/bdfinst/agentic-dev-team/commit/f60df58590c8cb0b97053203a516cb20c9d72bc7))
* **stryker-js:** raise timeout 60s→300s, read per-mutant timeoutMS from config ([#516](https://github.com/bdfinst/agentic-dev-team/issues/516)) ([6dce929](https://github.com/bdfinst/agentic-dev-team/commit/6dce929773f49c9263cba6f6b0534cda85de04b2))
* **stryker-net:** shard-aware execution prevents mutation gate timeouts on large C# repos ([#515](https://github.com/bdfinst/agentic-dev-team/issues/515)) ([c8f6624](https://github.com/bdfinst/agentic-dev-team/commit/c8f66245136ae5d80b67b8abde66b58b7f7d936e))
* **test-design:** scope farley score to --path and --since ([#533](https://github.com/bdfinst/agentic-dev-team/issues/533)) ([#542](https://github.com/bdfinst/agentic-dev-team/issues/542)) ([00925d8](https://github.com/bdfinst/agentic-dev-team/commit/00925d8642a38e0e4b64821807acd0af9e3f4e8a))


### Code Refactoring

* **mutation-testing:** split SKILL into language-agnostic workflow + per-language KBs ([#523](https://github.com/bdfinst/agentic-dev-team/issues/523)) ([9ae29e2](https://github.com/bdfinst/agentic-dev-team/commit/9ae29e28323f218d42fc10f6098d684587e497ed))
* **test-design:** demote test-design-advisor from user-invocable ([#532](https://github.com/bdfinst/agentic-dev-team/issues/532)) ([#539](https://github.com/bdfinst/agentic-dev-team/issues/539)) ([5b3782b](https://github.com/bdfinst/agentic-dev-team/commit/5b3782b662999e8aeb353e42aa7b01e64111bdac))


### Documentation

* **mutation-testing:** correct Stryker.NET reference (xunit.v3, DOTNET_ROOT, CLI, verbosity) ([#540](https://github.com/bdfinst/agentic-dev-team/issues/540)) ([d9c0f1c](https://github.com/bdfinst/agentic-dev-team/commit/d9c0f1c01177a95f1894197b39d36a2bc7781fef)), closes [#522](https://github.com/bdfinst/agentic-dev-team/issues/522)

## [8.3.4](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v8.3.3...dev-team-v8.3.4) (2026-06-29)


### Documentation

* group the skills catalog by capability, not invocation type ([#511](https://github.com/bdfinst/agentic-dev-team/issues/511)) ([ea87e20](https://github.com/bdfinst/agentic-dev-team/commit/ea87e200bff1e70aaf1db5dc5a67eee0e5f594a5))

## [8.3.3](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v8.3.2...dev-team-v8.3.3) (2026-06-29)


### Documentation

* render mermaid in MkDocs and unify the diagram strategy ([#508](https://github.com/bdfinst/agentic-dev-team/issues/508)) ([dc32a63](https://github.com/bdfinst/agentic-dev-team/commit/dc32a6392566e106e4a1a428f48c7667972c3400))

## [8.3.2](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v8.3.1...dev-team-v8.3.2) (2026-06-29)


### Documentation

* improve findability and trim verbosity ([#502](https://github.com/bdfinst/agentic-dev-team/issues/502)) ([fade9e0](https://github.com/bdfinst/agentic-dev-team/commit/fade9e004a0e8a0221e70ba92dfa37e2e659a58e))
* simplify language to high school reading level ([#506](https://github.com/bdfinst/agentic-dev-team/issues/506)) ([3dc30bf](https://github.com/bdfinst/agentic-dev-team/commit/3dc30bf9784de59ae47fd436884ef107c3dc9b85))

## [8.3.1](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v8.3.0...dev-team-v8.3.1) (2026-06-28)


### Documentation

* correct three-phase workflow diagram to match actual workflow ([#498](https://github.com/bdfinst/agentic-dev-team/issues/498)) ([bde853f](https://github.com/bdfinst/agentic-dev-team/commit/bde853f20511fe7161e2830ebb7ced9ca0d80953))
* fix diagram rendering in dark mode and resolve overlaps/clipping ([#496](https://github.com/bdfinst/agentic-dev-team/issues/496)) ([03bbe36](https://github.com/bdfinst/agentic-dev-team/commit/03bbe36d69ce5a7f8502b703fac2798436a13223))

## [8.3.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v8.2.0...dev-team-v8.3.0) (2026-06-28)


### Features

* add frontend component-architecture review agent and /frontend-architecture skill ([#492](https://github.com/bdfinst/agentic-dev-team/issues/492)) ([4f459bc](https://github.com/bdfinst/agentic-dev-team/commit/4f459bc83276f9d01525b8ca194850c7bd23e6d1))

## [8.2.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v8.1.0...dev-team-v8.2.0) (2026-06-27)


### Features

* guard markdown references and harden skill runtime reads ([#489](https://github.com/bdfinst/agentic-dev-team/issues/489)) ([184725f](https://github.com/bdfinst/agentic-dev-team/commit/184725f2d6544d837d4bda24403f4777550fa6fd))

## [8.1.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v8.0.0...dev-team-v8.1.0) (2026-06-27)


### Features

* eval fixtures for uncovered review agents; plugin-audit skill fixes ([#485](https://github.com/bdfinst/agentic-dev-team/issues/485)) ([6ede1cf](https://github.com/bdfinst/agentic-dev-team/commit/6ede1cf54df13b3884ce997fbe224b7c8e48f7cb))

## [8.0.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v7.9.0...dev-team-v8.0.0) (2026-06-26)


### ⚠ BREAKING CHANGES

* the agent-create, agent-skill-authoring, agent-add, agent-remove, and add-plugin skills are removed from dev-team (hard cut) and now live in marketplace-dev. dev-team registry, CLAUDE.md, docs, orchestrator, tech-writer, and knowledge index updated accordingly. The agent-create effort test is repointed to the migrated skills. agent-audit remains in dev-team.

### Features

* add /gherkin-derive skill (standalone Gherkin derivation from code) ([#483](https://github.com/bdfinst/agentic-dev-team/issues/483)) ([fca5d63](https://github.com/bdfinst/agentic-dev-team/commit/fca5d6378efbf3da904c438c883bfa942628bb77)), closes [#441](https://github.com/bdfinst/agentic-dev-team/issues/441)
* add /test-upgrade skill (general-purpose analyze-then-improve orchestrator) ([#484](https://github.com/bdfinst/agentic-dev-team/issues/484)) ([2c03350](https://github.com/bdfinst/agentic-dev-team/commit/2c0335033b48541e14f2b6150bba978fdf8fa56a)), closes [#442](https://github.com/bdfinst/agentic-dev-team/issues/442) [#443](https://github.com/bdfinst/agentic-dev-team/issues/443)
* add Cucumber-JVM BDD entry to Spring Boot test stack profile ([#480](https://github.com/bdfinst/agentic-dev-team/issues/480)) ([1cfb759](https://github.com/bdfinst/agentic-dev-team/commit/1cfb7595b300b48a8fa19989f457ca7f88b55acb)), closes [#440](https://github.com/bdfinst/agentic-dev-team/issues/440)
* add Cucumber.js BDD entry to Node.js test stack profile ([#479](https://github.com/bdfinst/agentic-dev-team/issues/479)) ([1228136](https://github.com/bdfinst/agentic-dev-team/commit/1228136ae4291d0d62f322cf3a57aabe02e0f98e)), closes [#439](https://github.com/bdfinst/agentic-dev-team/issues/439)
* add Go mutation testing support to tool-setup and mutation-testing ([#474](https://github.com/bdfinst/agentic-dev-team/issues/474)) ([5e8923d](https://github.com/bdfinst/agentic-dev-team/commit/5e8923d3d0cf317182d69416970a33af26170a4b)), closes [#434](https://github.com/bdfinst/agentic-dev-team/issues/434)
* add Godog BDD entry to Go test stack profile ([#477](https://github.com/bdfinst/agentic-dev-team/issues/477)) ([98a24c1](https://github.com/bdfinst/agentic-dev-team/commit/98a24c19e25ea7478673d05afb364db9906a00c7)), closes [#437](https://github.com/bdfinst/agentic-dev-team/issues/437)
* add LOW_VALUE gap classification to test-health, specs, plan, and test-smell-review ([#471](https://github.com/bdfinst/agentic-dev-team/issues/471)) ([d25329f](https://github.com/bdfinst/agentic-dev-team/commit/d25329f7a36804c0807be05652ecd99dcc059c08)), closes [#431](https://github.com/bdfinst/agentic-dev-team/issues/431)
* add marketplace-dev plugin and migrate plugin-authoring skills from dev-team ([#464](https://github.com/bdfinst/agentic-dev-team/issues/464)) ([770e386](https://github.com/bdfinst/agentic-dev-team/commit/770e386270617517074dc6e06e16bf80d7336f64))
* add mutation-kill agent (autonomous survivor-reduction loop) ([#482](https://github.com/bdfinst/agentic-dev-team/issues/482)) ([f58eaf7](https://github.com/bdfinst/agentic-dev-team/commit/f58eaf787ee9f7b4ab84c6f3ce8b623e3ae42800)), closes [#461](https://github.com/bdfinst/agentic-dev-team/issues/461)
* add Reqnroll BDD entry to .NET test stack profile ([#478](https://github.com/bdfinst/agentic-dev-team/issues/478)) ([fecead7](https://github.com/bdfinst/agentic-dev-team/commit/fecead760d93086ac607b75a2fe0a8cc64f64ef6)), closes [#438](https://github.com/bdfinst/agentic-dev-team/issues/438)
* auto-bootstrap the CodeGraph index per clone ([#428](https://github.com/bdfinst/agentic-dev-team/issues/428)) ([ba9ff78](https://github.com/bdfinst/agentic-dev-team/commit/ba9ff783414630ef780700278dae359de09cf49a))
* convert six markdown agents to Python/hybrid harness pattern ([#462](https://github.com/bdfinst/agentic-dev-team/issues/462)) ([f587109](https://github.com/bdfinst/agentic-dev-team/commit/f58710982ab36c017c5f8f0ee30a4fb31ea747ba))
* create bdd-frameworks.md knowledge reference for per-language BDD wire-in ([#476](https://github.com/bdfinst/agentic-dev-team/issues/476)) ([b22a675](https://github.com/bdfinst/agentic-dev-team/commit/b22a675bb5f2a4cd21bbd34a083bf4bca16777d1)), closes [#436](https://github.com/bdfinst/agentic-dev-team/issues/436)
* create bdd-value-guide.md knowledge reference ([#475](https://github.com/bdfinst/agentic-dev-team/issues/475)) ([da2e9ef](https://github.com/bdfinst/agentic-dev-team/commit/da2e9efcbdca102f801d45231cfc7a4436d202fe)), closes [#435](https://github.com/bdfinst/agentic-dev-team/issues/435)
* enforce the 40% context ceiling with a PreToolUse hook ([#425](https://github.com/bdfinst/agentic-dev-team/issues/425)) ([7fac5b4](https://github.com/bdfinst/agentic-dev-team/commit/7fac5b4d724caef3197056adeea42eb29c2e5052))


### Bug Fixes

* agent audit compliance fixes — session-analysis schema, Context needs, persona, hook reliability ([#465](https://github.com/bdfinst/agentic-dev-team/issues/465)) ([7ce0a6a](https://github.com/bdfinst/agentic-dev-team/commit/7ce0a6abb3737fb39fc1c06425c9bac919b9c8c5))
* decouple coverage-baseline from /test-modernize ([#472](https://github.com/bdfinst/agentic-dev-team/issues/472)) ([085fca3](https://github.com/bdfinst/agentic-dev-team/commit/085fca32f6a3dc4377d6b70176d63819b3dd7e14)), closes [#432](https://github.com/bdfinst/agentic-dev-team/issues/432)
* decouple coverage-delta from /test-modernize ([#473](https://github.com/bdfinst/agentic-dev-team/issues/473)) ([f432452](https://github.com/bdfinst/agentic-dev-team/commit/f432452391239503b64a1d59bb3abdcef70aa4f9)), closes [#433](https://github.com/bdfinst/agentic-dev-team/issues/433)


### Documentation

* reduce plugin CLAUDE.md from 30k to 4950 chars via knowledge file extraction ([#468](https://github.com/bdfinst/agentic-dev-team/issues/468)) ([561e457](https://github.com/bdfinst/agentic-dev-team/commit/561e457c86f77a6825aef388ac2023fe1342b8dc))


### Miscellaneous

* trigger ship skill more broadly ([#470](https://github.com/bdfinst/agentic-dev-team/issues/470)) ([fcb5924](https://github.com/bdfinst/agentic-dev-team/commit/fcb5924dbb3342197de2c87b6fd95215993fe400))

## [7.9.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v7.8.0...dev-team-v7.9.0) (2026-06-25)


### Features

* deterministic status + finding grouping for doc/naming review agents ([#423](https://github.com/bdfinst/agentic-dev-team/issues/423)) ([8b6bdbe](https://github.com/bdfinst/agentic-dev-team/commit/8b6bdbe1a22c0a6d15d461e73e3463f6a0b74006))

## [7.8.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v7.7.0...dev-team-v7.8.0) (2026-06-25)


### Features

* add craftsmanship-axis review rules (use-the-platform, comment hygiene) ([#419](https://github.com/bdfinst/agentic-dev-team/issues/419)) ([50f761e](https://github.com/bdfinst/agentic-dev-team/commit/50f761e2c38d08ef7e1380b46ba89e5ebc746f2a))


### Code Refactoring

* name shipped AC references for what they assert ([#422](https://github.com/bdfinst/agentic-dev-team/issues/422)) ([f8c001d](https://github.com/bdfinst/agentic-dev-team/commit/f8c001dbdb98f38a36fe25cce465eac753f4ec03))

## [7.7.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v7.6.0...dev-team-v7.7.0) (2026-06-24)


### Features

* add harness fixes from session-review and harness-audit ([#398](https://github.com/bdfinst/agentic-dev-team/issues/398)) ([34c955a](https://github.com/bdfinst/agentic-dev-team/commit/34c955a45b14a9f88333fe4252c66715b1fb1ff5))
* add when-tdd-pays experiment fixtures and harness extension ([#404](https://github.com/bdfinst/agentic-dev-team/issues/404)) ([4907f34](https://github.com/bdfinst/agentic-dev-team/commit/4907f34736247ab2b5edd8b51a6ae4b9d1030202))
* implement closed learning loop (closes [#401](https://github.com/bdfinst/agentic-dev-team/issues/401)) ([#403](https://github.com/bdfinst/agentic-dev-team/issues/403)) ([d894ec4](https://github.com/bdfinst/agentic-dev-team/commit/d894ec4339828c6f95304563c3b14bab1298428b))


### Bug Fixes

* add ambiguity resolution protocol to /specs and wire /ship gate ([#412](https://github.com/bdfinst/agentic-dev-team/issues/412)) ([61c4b83](https://github.com/bdfinst/agentic-dev-team/commit/61c4b83ffb46b1219404baa1727fe47a2fcd31aa))

## [7.6.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v7.5.0...dev-team-v7.6.0) (2026-06-23)


### Features

* add Continuous Delivery knowledge from Humble & Farley (pipeline, release, data, maturity) ([#390](https://github.com/bdfinst/agentic-dev-team/issues/390)) ([a91b7ed](https://github.com/bdfinst/agentic-dev-team/commit/a91b7edc929c284820f47799fffa0a1e62ebeb54))
* extend DDD skills with supple design, distillation, and implicit-concept patterns from Evans ([#388](https://github.com/bdfinst/agentic-dev-team/issues/388)) ([971f1d6](https://github.com/bdfinst/agentic-dev-team/commit/971f1d6ed0787c719b984959240b63776fde7389))

## [7.5.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v7.4.0...dev-team-v7.5.0) (2026-06-23)


### Features

* extend dev-team test tooling from xUnit Test Patterns + Working Effectively with Legacy Code ([#386](https://github.com/bdfinst/agentic-dev-team/issues/386)) ([b5e2c27](https://github.com/bdfinst/agentic-dev-team/commit/b5e2c27f91038d823f2b79246bea2915c6d6403c))

## [7.4.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v7.3.0...dev-team-v7.4.0) (2026-06-22)


### Features

* run adversarial self-challenge in all 22 review agents ([#382](https://github.com/bdfinst/agentic-dev-team/issues/382)) ([bd1a203](https://github.com/bdfinst/agentic-dev-team/commit/bd1a2032ab317016fa8b1409a9be87329b11019e))

## [7.3.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v7.2.0...dev-team-v7.3.0) (2026-06-22)


### Features

* objective task-size classifier, no-plan fast path, and mutation timeout hardening ([#379](https://github.com/bdfinst/agentic-dev-team/issues/379)) ([ae1e99c](https://github.com/bdfinst/agentic-dev-team/commit/ae1e99cc49af92ce7a0996c400ecd9c29dbbb72d))
* **quality-gate,harness-audit:** trust review signals over saturating coverage metrics ([#377](https://github.com/bdfinst/agentic-dev-team/issues/377)) ([9d22233](https://github.com/bdfinst/agentic-dev-team/commit/9d22233de3b5f1e7ddc8aec64fd79551f2e4d294))
* wire REFACTOR review loop, harden review agent determinism, add consistency evals (epic [#362](https://github.com/bdfinst/agentic-dev-team/issues/362)) ([#378](https://github.com/bdfinst/agentic-dev-team/issues/378)) ([ec091a8](https://github.com/bdfinst/agentic-dev-team/commit/ec091a8cedd22b41325a2a7b66f419f57c88c857))

## [7.2.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v7.1.0...dev-team-v7.2.0) (2026-06-22)


### Features

* **plan,build:** tier plan review, batch inline review, headless approval gates ([#355](https://github.com/bdfinst/agentic-dev-team/issues/355)) ([48c44e3](https://github.com/bdfinst/agentic-dev-team/commit/48c44e394803f81ca3370b48e212e9875da1f2a1))

## [7.1.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v7.0.0...dev-team-v7.1.0) (2026-06-22)


### Features

* **audit:** add a registry-completeness sensor (`scripts/check_registry_sync.py`, surfaced as `/agent-audit` step 2e) that fails when an agent or skill on disk is missing from — or orphaned in — the registry tables ([#350](https://github.com/bdfinst/agentic-dev-team/issues/350)) ([6a08144](https://github.com/bdfinst/agentic-dev-team/commit/6a081443ba1610ce462adafe4806aabeb9fe8dd3))


### Code Refactoring

* **agents:** make the `effort:` frontmatter the single source of truth — remove the duplicate body `Effort:` line from every review agent and template, drop the hand-maintained Model Tier column from `agent-registry.md`, and have `/agent-audit` warn if the band is restated ([#350](https://github.com/bdfinst/agentic-dev-team/issues/350)) ([6a08144](https://github.com/bdfinst/agentic-dev-team/commit/6a081443ba1610ce462adafe4806aabeb9fe8dd3))
* **agents:** raise the four judgment-driven reviewers (a11y, naming, complexity, progress-guardian) to `effort: medium` and reconcile the registry tier drift this surfaced ([#350](https://github.com/bdfinst/agentic-dev-team/issues/350)) ([6a08144](https://github.com/bdfinst/agentic-dev-team/commit/6a081443ba1610ce462adafe4806aabeb9fe8dd3))


### Documentation

* **dev-team:** note registry-completeness gate; release v7.1.0 ([#352](https://github.com/bdfinst/agentic-dev-team/issues/352)) ([3630676](https://github.com/bdfinst/agentic-dev-team/commit/36306761ab36786408d95aa46aee43a76ab3e05c))

## [7.0.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v6.11.1...dev-team-v7.0.0) (2026-06-21)


### ⚠ BREAKING CHANGES

* **routing:** agent frontmatter uses effort: bands, not model: tiers. The resolver accepts legacy model: tiers for one deprecation release.

### Features

* **dev-team:** release ownership-engineering improvements; add commitlint guard ([#339](https://github.com/bdfinst/agentic-dev-team/issues/339)) ([a689677](https://github.com/bdfinst/agentic-dev-team/commit/a68967749d6222b72f9372047628194b8cf5b3dd))
* **routing:** effort-band model routing (replaces model: tiers) ([#337](https://github.com/bdfinst/agentic-dev-team/issues/337)) ([2fda3c1](https://github.com/bdfinst/agentic-dev-team/commit/2fda3c1ef292410b0bb060a09892564eedd3fb32))

## [6.11.1](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v6.11.0...dev-team-v6.11.1) (2026-06-20)


### Code Refactoring

* **test-review:** consolidate overlaps, rename Farley scorer, dedupe shared prose ([#324](https://github.com/bdfinst/agentic-dev-team/issues/324)) ([dd2d1da](https://github.com/bdfinst/agentic-dev-team/commit/dd2d1daf317272b2c11b6488c32c865147d0c038))


### Documentation

* **skills:** disambiguate /agent-readiness from /harness-audit ([#325](https://github.com/bdfinst/agentic-dev-team/issues/325)) ([f647247](https://github.com/bdfinst/agentic-dev-team/commit/f6472472bdc24c4bc9aeec12ff19fc20c3732ebc))

## [6.11.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v6.10.1...dev-team-v6.11.0) (2026-06-19)


### Features

* **eval:** confidence-pyramid improvements (registry, dispatch, cache, citation lint, integration tier) ([#315](https://github.com/bdfinst/agentic-dev-team/issues/315)) ([b560880](https://github.com/bdfinst/agentic-dev-team/commit/b56088082f4952bd51178bb1d66843e61788b8ed))
* **evals:** backfill cites: frontmatter on reviewer agents ([#319](https://github.com/bdfinst/agentic-dev-team/issues/319)) ([e37c627](https://github.com/bdfinst/agentic-dev-team/commit/e37c62774990207981565ad111fe04d3ca905e29))
* **evals:** wire cache + integration tier + cites enforcement into /agent-eval and /agent-create ([#322](https://github.com/bdfinst/agentic-dev-team/issues/322)) ([a3c623c](https://github.com/bdfinst/agentic-dev-team/commit/a3c623c84616fa84d46d85fa34f9a2873458fd8a))
* **test-modernize:** make Phase-3 disabled-test resolution a Phase-4 contract ([#318](https://github.com/bdfinst/agentic-dev-team/issues/318)) ([e30ecba](https://github.com/bdfinst/agentic-dev-team/commit/e30ecba9824776be4b9a2b371d90e7dc8e5ad032))
* **test-modernize:** per-Story mutation testing in Phase 4 + end-of-phase test review loop (MVP probe) ([#316](https://github.com/bdfinst/agentic-dev-team/issues/316)) ([df30551](https://github.com/bdfinst/agentic-dev-team/commit/df3055178e0a137a173ec8ff099d59159f8cbc73))

## [6.10.1](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v6.10.0...dev-team-v6.10.1) (2026-06-19)


### Documentation

* add /ship + /test-modernize workflow doc; alphabetize skill/agent tables ([#277](https://github.com/bdfinst/agentic-dev-team/issues/277)) ([4eb563d](https://github.com/bdfinst/agentic-dev-team/commit/4eb563d56d9aff832860af35295302c2ba7d4b0c))


### Miscellaneous

* **plugins:** remove deprecated legacy stubs and rename-migration upgrade path ([#275](https://github.com/bdfinst/agentic-dev-team/issues/275)) ([2048687](https://github.com/bdfinst/agentic-dev-team/commit/2048687a1f2b3dad14de9b8538191a8f4fdd6893))

## [6.10.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v6.9.0...dev-team-v6.10.0) (2026-06-18)


### Features

* **test-modernize:** bind component tests to approved Gherkin scenarios ([#273](https://github.com/bdfinst/agentic-dev-team/issues/273)) ([aa6bef7](https://github.com/bdfinst/agentic-dev-team/commit/aa6bef722da8d518c7ccfbf1e17ef08b7a38b087))

## [6.9.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v6.8.0...dev-team-v6.9.0) (2026-06-18)


### Features

* **skills:** /test-modernize orchestrator workflow ([#271](https://github.com/bdfinst/agentic-dev-team/issues/271)) ([3c81e0f](https://github.com/bdfinst/agentic-dev-team/commit/3c81e0f0214b87dad2d75c0cb24efd6ea6e8b221))

## [6.8.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v6.7.0...dev-team-v6.8.0) (2026-06-18)


### Features

* **agents:** add identity personas to all 11 team agents ([#253](https://github.com/bdfinst/agentic-dev-team/issues/253)) ([cd751d9](https://github.com/bdfinst/agentic-dev-team/commit/cd751d921c1ecc515f71eee222047058d15027ec))
* **build:** JS project bootstrap gate — invoke js-project-init when package.json missing ([#257](https://github.com/bdfinst/agentic-dev-team/issues/257)) ([4b6ff4e](https://github.com/bdfinst/agentic-dev-team/commit/4b6ff4ee1ca3450639346089952015f264703442))
* **js-project-init:** add lint-staged with pre-commit auto-fix ([#256](https://github.com/bdfinst/agentic-dev-team/issues/256)) ([d6d3c64](https://github.com/bdfinst/agentic-dev-team/commit/d6d3c6412005b1235f2b369e979c01869712a53b))
* **qa-engineer,test-design:** rewrite qa-engineer as Senior SDET; lock test-design vocabulary to MinimumCD ([#270](https://github.com/bdfinst/agentic-dev-team/issues/270)) ([f189ebf](https://github.com/bdfinst/agentic-dev-team/commit/f189ebf29a509e67ab6fe7198a0655897088e187))
* **version:** make /version a mechanical, deterministic lookup ([#259](https://github.com/bdfinst/agentic-dev-team/issues/259)) ([a553754](https://github.com/bdfinst/agentic-dev-team/commit/a553754be97325cdfd7c08aea97e2f7c0a17dcd1))


### Bug Fixes

* **build:** ship the parallel-build wave scripts inside the plugin ([#261](https://github.com/bdfinst/agentic-dev-team/issues/261)) ([77d9e39](https://github.com/bdfinst/agentic-dev-team/commit/77d9e39761ea115a3c475dc99142c02c2f51c5ab))
* **security-assessment:** stop shipping build/test scripts; make runtime scripts discoverable ([#263](https://github.com/bdfinst/agentic-dev-team/issues/263)) ([5ae7afc](https://github.com/bdfinst/agentic-dev-team/commit/5ae7afc4a90d60e6a231bec462a17dc77dd31a1d))
* **upgrade:** skip legacy-id migration when version &gt;= 6.1.0 ([#249](https://github.com/bdfinst/agentic-dev-team/issues/249)) ([770c413](https://github.com/bdfinst/agentic-dev-team/commit/770c41354680275784e4a04890db8e6564972138))


### Performance Improvements

* **ci:** parallelize local pre-push gates and bats suites ([#247](https://github.com/bdfinst/agentic-dev-team/issues/247)) ([836be51](https://github.com/bdfinst/agentic-dev-team/commit/836be51bb8b026b9e2afe4f9af4c17c7834fe552))


### Documentation

* fix duplicate examples in GETTING-STARTED.md skill invocation section ([#269](https://github.com/bdfinst/agentic-dev-team/issues/269)) ([0cc0c6a](https://github.com/bdfinst/agentic-dev-team/commit/0cc0c6a684f0baa7c47910978284c9d6da730989))

## [6.7.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v6.6.1...dev-team-v6.7.0) (2026-06-08)


### Features

* **build:** wave-aware concurrent build ([#224](https://github.com/bdfinst/agentic-dev-team/issues/224)) ([#242](https://github.com/bdfinst/agentic-dev-team/issues/242)) ([9137017](https://github.com/bdfinst/agentic-dev-team/commit/913701728da691cb0be09cbd5aeb022946b4fabd))
* **issues-from-plan:** spec parent + DAG-linked slice children ([#225](https://github.com/bdfinst/agentic-dev-team/issues/225)) ([#243](https://github.com/bdfinst/agentic-dev-team/issues/243)) ([3306499](https://github.com/bdfinst/agentic-dev-team/commit/330649946f10852d19099fe991c1d5c4f4885f82))
* **plan:** GitHub-origin post-plan issue gate ([#226](https://github.com/bdfinst/agentic-dev-team/issues/226)) ([#244](https://github.com/bdfinst/agentic-dev-team/issues/244)) ([8d10fde](https://github.com/bdfinst/agentic-dev-team/commit/8d10fdef1318d4b4a61a7ff7a239427763b610f7))
* **plan:** parallelization-review persona ([#223](https://github.com/bdfinst/agentic-dev-team/issues/223)) ([#241](https://github.com/bdfinst/agentic-dev-team/issues/241)) ([3a4a173](https://github.com/bdfinst/agentic-dev-team/commit/3a4a17397a62414993c443fbb6594092377ab694))
* **plan:** slice dependency metadata + wave computation ([#222](https://github.com/bdfinst/agentic-dev-team/issues/222)) ([#240](https://github.com/bdfinst/agentic-dev-team/issues/240)) ([e8c9aa9](https://github.com/bdfinst/agentic-dev-team/commit/e8c9aa9123c403b3e125f79d960091a02d90ca0d))
* **security-scan:** offline-harden gitleaks + trivy ([#53](https://github.com/bdfinst/agentic-dev-team/issues/53)) ([#245](https://github.com/bdfinst/agentic-dev-team/issues/245)) ([0dd89ef](https://github.com/bdfinst/agentic-dev-team/commit/0dd89ef59d1f1726cbae66b7278b097dca2c58ed))
* **session-review:** wire raw-log semantic tier + methodology lens ([#214](https://github.com/bdfinst/agentic-dev-team/issues/214)) ([#239](https://github.com/bdfinst/agentic-dev-team/issues/239)) ([a1dd258](https://github.com/bdfinst/agentic-dev-team/commit/a1dd2582b8e60f63df3cbd16446d181775a4a3a9))


### Miscellaneous

* remove issue-tracked specs, spikes, and plans ([#215](https://github.com/bdfinst/agentic-dev-team/issues/215)) ([#216](https://github.com/bdfinst/agentic-dev-team/issues/216)) ([d058860](https://github.com/bdfinst/agentic-dev-team/commit/d05886080c458ec579b58f1f63ea3bf7524f3433))

## [6.6.1](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v6.6.0...dev-team-v6.6.1) (2026-06-07)


### Bug Fixes

* **release:** sync marketplace catalog via release-please extra-files ([#210](https://github.com/bdfinst/agentic-dev-team/issues/210)) ([c84611a](https://github.com/bdfinst/agentic-dev-team/commit/c84611ad559d3a86d884836337a9b7c3eb007772))

## [6.6.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v6.5.0...dev-team-v6.6.0) (2026-06-07)


### Features

* **agent-eval:** eval variance aggregator — pass@k, flap, quarantine ([#103](https://github.com/bdfinst/agentic-dev-team/issues/103)) ([#196](https://github.com/bdfinst/agentic-dev-team/issues/196)) ([4a2abcb](https://github.com/bdfinst/agentic-dev-team/commit/4a2abcb8fd1caf98865776e355d146b2af3e585f))
* **evals:** incremental per-agent eval runs (not all-or-nothing) ([#206](https://github.com/bdfinst/agentic-dev-team/issues/206)) ([8d7d9e0](https://github.com/bdfinst/agentic-dev-team/commit/8d7d9e03b3ab50b734d210b71bc34c9fead9e9ab))
* **evals:** make the resumable sweep the default mode of run-full-eval.sh ([#208](https://github.com/bdfinst/agentic-dev-team/issues/208)) ([bba7734](https://github.com/bdfinst/agentic-dev-team/commit/bba7734a27667c39def7cc12edee49162fba592d))
* **evals:** resumable --sweep mode for run-full-eval.sh ([#207](https://github.com/bdfinst/agentic-dev-team/issues/207)) ([088adce](https://github.com/bdfinst/agentic-dev-team/commit/088adcef48225de5718c458f7157b0a6489aae59))
* **evals:** run-full-eval.sh — full corpus run + baseline refresh + auto-merge PR ([#202](https://github.com/bdfinst/agentic-dev-team/issues/202)) ([37e0280](https://github.com/bdfinst/agentic-dev-team/commit/37e028051096723f47112199bd3229d0fec52576))
* **session-review:** cross-machine union read ([#178](https://github.com/bdfinst/agentic-dev-team/issues/178)) + utilization fix ([#182](https://github.com/bdfinst/agentic-dev-team/issues/182)) ([#188](https://github.com/bdfinst/agentic-dev-team/issues/188)) ([d6280b6](https://github.com/bdfinst/agentic-dev-team/commit/d6280b6019f3e54ac161e29b1612b36d12e66d50))
* **session-review:** frequency→lever escalation (Delta C, [#179](https://github.com/bdfinst/agentic-dev-team/issues/179)) ([#189](https://github.com/bdfinst/agentic-dev-team/issues/189)) ([3328c81](https://github.com/bdfinst/agentic-dev-team/commit/3328c81333338179c5b9713a7c780026fea74443))
* **session-review:** per-session gate instrumentation + bypass↔rework correlation ([#111](https://github.com/bdfinst/agentic-dev-team/issues/111)) ([#200](https://github.com/bdfinst/agentic-dev-team/issues/200)) ([384138b](https://github.com/bdfinst/agentic-dev-team/commit/384138b0a6954a9f1516579e4829cf5dce9d616b))
* **session-review:** telemetry sync transport + config validation + security docs ([#187](https://github.com/bdfinst/agentic-dev-team/issues/187)) ([559cf3d](https://github.com/bdfinst/agentic-dev-team/commit/559cf3d04561f83e68be918928dd47f4fdc412a9))
* **telemetry:** wire CI cost-regression gate to real cross-machine baseline ([#171](https://github.com/bdfinst/agentic-dev-team/issues/171)) ([#192](https://github.com/bdfinst/agentic-dev-team/issues/192)) ([531a794](https://github.com/bdfinst/agentic-dev-team/commit/531a794f3e9b26e8c7fcc9ea1c28a606e7293784))


### Bug Fixes

* **cost-meter:** attribute by model + thread; drop inert buckets ([#170](https://github.com/bdfinst/agentic-dev-team/issues/170)) ([#183](https://github.com/bdfinst/agentic-dev-team/issues/183)) ([c7a2b2a](https://github.com/bdfinst/agentic-dev-team/commit/c7a2b2aaf572f7586f8cff884f76942ce2810280))
* **mutation-gate:** _timeout fallback must not write to stdout ([#197](https://github.com/bdfinst/agentic-dev-team/issues/197)) ([12b1936](https://github.com/bdfinst/agentic-dev-team/commit/12b19360ae2e38a92a49cac9f2a3255c768081da))
* **review-gate:** bind .review-passed to staged CONTENT, not paths ([#193](https://github.com/bdfinst/agentic-dev-team/issues/193)) ([#195](https://github.com/bdfinst/agentic-dev-team/issues/195)) ([5733af3](https://github.com/bdfinst/agentic-dev-team/commit/5733af379e38add39e74bbad341eb57802dc5452))
* **skills:** reference prompt templates by explicit plugin-root path ([#181](https://github.com/bdfinst/agentic-dev-team/issues/181)) ([a2be7cb](https://github.com/bdfinst/agentic-dev-team/commit/a2be7cbe7c17f7a239ebcb41ef3bec931a5e93c2)), closes [#173](https://github.com/bdfinst/agentic-dev-team/issues/173)


### Documentation

* adopt North Star + scope the self-improvement loop to /session-review deltas ([#172](https://github.com/bdfinst/agentic-dev-team/issues/172)) ([6003609](https://github.com/bdfinst/agentic-dev-team/commit/600360961a6acb97a4f86abbcd86949872a6b8d8))
* **concurrent-use:** resolve [#109](https://github.com/bdfinst/agentic-dev-team/issues/109) Phase 2 — one worktree per agent ([#194](https://github.com/bdfinst/agentic-dev-team/issues/194)) ([3751b06](https://github.com/bdfinst/agentic-dev-team/commit/3751b069e281119cba4b6b88f4a52ccc075ee764))
* eval running guide, maintenance guide, and feature-verification plan ([#201](https://github.com/bdfinst/agentic-dev-team/issues/201)) ([847fd02](https://github.com/bdfinst/agentic-dev-team/commit/847fd02adf5e503704e58ff6b1c02917c2cd37f5))
* how to give CI read-only access to the telemetry repo ([#171](https://github.com/bdfinst/agentic-dev-team/issues/171) prep) ([#191](https://github.com/bdfinst/agentic-dev-team/issues/191)) ([9fddacd](https://github.com/bdfinst/agentic-dev-team/commit/9fddacdc315440a3c326b18f6c21c56d19feb190))


### Miscellaneous

* Wave 1 hygiene — scope honesty + orphan spec + beacon scope ([#185](https://github.com/bdfinst/agentic-dev-team/issues/185)) ([86be934](https://github.com/bdfinst/agentic-dev-team/commit/86be934db259d213d26cdab4c8a5c4e386275e47)), closes [#105](https://github.com/bdfinst/agentic-dev-team/issues/105) [#115](https://github.com/bdfinst/agentic-dev-team/issues/115) [#106](https://github.com/bdfinst/agentic-dev-team/issues/106)

## [6.5.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v6.4.0...dev-team-v6.5.0) (2026-06-07)


### Features

* **cost-meter:** account-level pace/quota guidance ([#151](https://github.com/bdfinst/agentic-dev-team/issues/151)) ([4ea4dd1](https://github.com/bdfinst/agentic-dev-team/commit/4ea4dd1dc93574f7f0fa09f7138bbfa2c1f76134))
* **cost-meter:** attribute spend per command and per fix-loop iteration ([#147](https://github.com/bdfinst/agentic-dev-team/issues/147)) ([05203d5](https://github.com/bdfinst/agentic-dev-team/commit/05203d51c0c97f19b8a4a04dba460eb18fc8ec37))
* **cost-meter:** attribute spend per orchestration phase ([#148](https://github.com/bdfinst/agentic-dev-team/issues/148)) ([522b428](https://github.com/bdfinst/agentic-dev-team/commit/522b42806de6c61c81bea3713a15381ed16a3dcb))
* **session-review:** /session-review skill + session-analysis agent ([#154](https://github.com/bdfinst/agentic-dev-team/issues/154)) ([bccf6df](https://github.com/bdfinst/agentic-dev-team/commit/bccf6dfee54fd3ff1b1718ac5efa7bca4b796d7a))
* **session-review:** persist trend digest + harness-audit consumption ([#155](https://github.com/bdfinst/agentic-dev-team/issues/155)) ([833c606](https://github.com/bdfinst/agentic-dev-team/commit/833c6060a2ecb8890a7d1e4890ac1cd7bbc1299d))
* **telemetry:** capture agent-/auto-invoked skills distinctly; tighten bypass detection ([#145](https://github.com/bdfinst/agentic-dev-team/issues/145)) ([2d025f1](https://github.com/bdfinst/agentic-dev-team/commit/2d025f1b4a59b634492204d6c7a93d98c932155a))


### Bug Fixes

* extend prose-honesty gate to sibling docs and clean un-instrumented targets ([#137](https://github.com/bdfinst/agentic-dev-team/issues/137)) ([e537495](https://github.com/bdfinst/agentic-dev-team/commit/e537495ec6389124042163c80011a4a3f9ce2c62))
* **pr:** make /pr own the human gate for code review ([#160](https://github.com/bdfinst/agentic-dev-team/issues/160)) ([e26175a](https://github.com/bdfinst/agentic-dev-team/commit/e26175a43542e592a11d85838b10f50f68257dfc))
* **pr:** make /pr own the human gate for code review ([#165](https://github.com/bdfinst/agentic-dev-team/issues/165)) ([26741d5](https://github.com/bdfinst/agentic-dev-team/commit/26741d58cf909b2c21b4f1a10e14bca7bc6f3d49))


### Documentation

* remove implemented and issue-converted design docs ([#120](https://github.com/bdfinst/agentic-dev-team/issues/120)) ([11aa734](https://github.com/bdfinst/agentic-dev-team/commit/11aa734efc3fafab1a14e0839891397560f72ff2))
* **session-review:** document OSS complements (ccusage, OpenTelemetry, claude-code-log) ([#156](https://github.com/bdfinst/agentic-dev-team/issues/156)) ([71e3ed5](https://github.com/bdfinst/agentic-dev-team/commit/71e3ed5efabce0f9dd9906113b38010931364998))
* **session-review:** umbrella overview tying the harness together ([#158](https://github.com/bdfinst/agentic-dev-team/issues/158)) ([ad3a21d](https://github.com/bdfinst/agentic-dev-team/commit/ad3a21d3251c8eddc11fd18c89af9fdb97aaf727))

## [6.4.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v6.3.0...dev-team-v6.4.0) (2026-06-06)


### Features

* **dev-team:** add no-colon description rule to agent-audit, spec for commands→skills migration ([c2a6a0d](https://github.com/bdfinst/agentic-dev-team/commit/c2a6a0db2926fe410db5f63e8fdcece4a75de08b))
* **dev-team:** collapse commands/ into skills/ — unified capability layer ([f9fde67](https://github.com/bdfinst/agentic-dev-team/commit/f9fde673a880859d9f4f74c00cd22a08536c4b57))


### Bug Fixes

* **dev-team:** update bats test paths and regenerate knowledge index after commands→skills migration ([ca976e7](https://github.com/bdfinst/agentic-dev-team/commit/ca976e75a8cb12ddbc0cbcec14260c8caaa8fda5))

## [6.3.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v6.2.0...dev-team-v6.3.0) (2026-06-05)


### Features

* **dev-team:** /explore command, file-based /triage, agent-create reconcile ([#56](https://github.com/bdfinst/agentic-dev-team/issues/56) [#57](https://github.com/bdfinst/agentic-dev-team/issues/57) [#58](https://github.com/bdfinst/agentic-dev-team/issues/58)) ([#94](https://github.com/bdfinst/agentic-dev-team/issues/94)) ([fb790d6](https://github.com/bdfinst/agentic-dev-team/commit/fb790d6521f75978e287dda11270b879aff3c6e7))
* **dev-team:** automate test-layer-gates fixture as an agent-eval ([#85](https://github.com/bdfinst/agentic-dev-team/issues/85)) ([#91](https://github.com/bdfinst/agentic-dev-team/issues/91)) ([84cfd35](https://github.com/bdfinst/agentic-dev-team/commit/84cfd355c77f1606e58fab5209583afffbff2f52))
* **dev-team:** xUnit testing knowledge build-out ([#73](https://github.com/bdfinst/agentic-dev-team/issues/73) [#74](https://github.com/bdfinst/agentic-dev-team/issues/74) [#75](https://github.com/bdfinst/agentic-dev-team/issues/75) [#76](https://github.com/bdfinst/agentic-dev-team/issues/76)) ([#93](https://github.com/bdfinst/agentic-dev-team/issues/93)) ([60ca0ae](https://github.com/bdfinst/agentic-dev-team/commit/60ca0ae4a9fa5413f23a324ff279904ffb2bc04d))

## [6.2.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v6.1.0...dev-team-v6.2.0) (2026-06-05)


### Features

* **dev-team:** add test-layer-gates knowledge file + fixture ([#80](https://github.com/bdfinst/agentic-dev-team/issues/80)) ([884415d](https://github.com/bdfinst/agentic-dev-team/commit/884415d5e6add81334487d35874b355d6ac0e7da))
* **dev-team:** add test-strategy knowledge file (xUnit Test Strategy patterns) ([0e7f58a](https://github.com/bdfinst/agentic-dev-team/commit/0e7f58a1515d77daf674fe8ae554aa26b3013e3f))
* **dev-team:** add test-strategy knowledge file (xUnit Test Strategy patterns) ([c101225](https://github.com/bdfinst/agentic-dev-team/commit/c101225c513374fa5d1ebff95887076f89195830))
* **dev-team:** behavior pre-gates + redundancy check for test-design-advisor ([#80](https://github.com/bdfinst/agentic-dev-team/issues/80)) ([20b8053](https://github.com/bdfinst/agentic-dev-team/commit/20b80537ec8613a53d070c50673c97e400e40f55))
* **dev-team:** complete testing-strategy epic ([#81](https://github.com/bdfinst/agentic-dev-team/issues/81) [#82](https://github.com/bdfinst/agentic-dev-team/issues/82) [#83](https://github.com/bdfinst/agentic-dev-team/issues/83) [#84](https://github.com/bdfinst/agentic-dev-team/issues/84)) ([#90](https://github.com/bdfinst/agentic-dev-team/issues/90)) ([19abe6c](https://github.com/bdfinst/agentic-dev-team/commit/19abe6c1ee20cf5662f7022ec9db2da8ac717e86))
* **dev-team:** register test-layer-gates + verify gate firings vs fixture ([#80](https://github.com/bdfinst/agentic-dev-team/issues/80)) ([8d847cb](https://github.com/bdfinst/agentic-dev-team/commit/8d847cbac0a906bb55bb620765aeeeee0cf8a83f))
* **dev-team:** skip /code-review for documentation-only changesets ([f3aac6f](https://github.com/bdfinst/agentic-dev-team/commit/f3aac6fff08f06423666c281e0dbd9df25b5f198))
* **dev-team:** skip /code-review for documentation-only changesets ([2b75996](https://github.com/bdfinst/agentic-dev-team/commit/2b75996abdf2779753dfdfe8b47efe187328bc38))
* **dev-team:** wire behavior pre-gates + redundancy into test-design-advisor ([#80](https://github.com/bdfinst/agentic-dev-team/issues/80)) ([f67b5a3](https://github.com/bdfinst/agentic-dev-team/commit/f67b5a3b0513dbee015170ca9a58ef8541836a3e))


### Bug Fixes

* **dev-team:** repoint rule-id adapter contract refs + fix skill-wiring test ([f7b0cb6](https://github.com/bdfinst/agentic-dev-team/commit/f7b0cb69eb9e483f6d1496144c2c4e04ae128f6a))
* **dev-team:** repoint rule-id adapter contract refs + fix skill-wiring test ([9f685a3](https://github.com/bdfinst/agentic-dev-team/commit/9f685a303c867407202f20ed8ebc22d72f47a328)), closes [#65](https://github.com/bdfinst/agentic-dev-team/issues/65)
* **dev-team:** sync /review alias frontmatter with /code-review ([#88](https://github.com/bdfinst/agentic-dev-team/issues/88)) ([5ffd156](https://github.com/bdfinst/agentic-dev-team/commit/5ffd15657bd78e36e0788605d97944194f0af964))
* **dev-team:** sync /review alias frontmatter with /code-review ([#88](https://github.com/bdfinst/agentic-dev-team/issues/88)) ([ae0ee28](https://github.com/bdfinst/agentic-dev-team/commit/ae0ee281d1e2a8110c4bbeed2f77ab1dc38564cc))


### Documentation

* **dev-team:** document doc-only short-circuit in code-review-process ([f59f008](https://github.com/bdfinst/agentic-dev-team/commit/f59f0084b060c117ddddd4b4037d25ecf4a8d442))


### Miscellaneous

* convert pending specs/plans to GitHub issues; remove spec/plan files ([aea265e](https://github.com/bdfinst/agentic-dev-team/commit/aea265e5ad16c878a3cbd8f304917a51ea41cc10))
* convert pending specs/plans to GitHub issues; remove spec/plan files ([cf82c79](https://github.com/bdfinst/agentic-dev-team/commit/cf82c79fc7a5e590a04bd6bb479a72d7c87b7295))
* **dev-team:** resolve agent-audit compliance gaps ([16b4aa9](https://github.com/bdfinst/agentic-dev-team/commit/16b4aa9b86b7d0f72997a3973c196a3e61c8ba31))
* **dev-team:** resolve agent-audit compliance gaps ([ca89416](https://github.com/bdfinst/agentic-dev-team/commit/ca89416fbde2c79d3d72f28e4d51b66a0f4851bc))

## [6.1.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v6.0.0...dev-team-v6.1.0) (2026-06-04)


### Features

* **dev-team:** add test-design and CD test-architecture capabilities ([5281b37](https://github.com/bdfinst/agentic-dev-team/commit/5281b37e9ae693906d81d00db7c68715d836a411))
* **dev-team:** handle out-of-repo tests + document test evaluation workflow ([42277cf](https://github.com/bdfinst/agentic-dev-team/commit/42277cfb43ad7d18bfe15d835c58a72d9993e101))
* **dev-team:** outside-in baseline before refactor in test evaluation ([7624645](https://github.com/bdfinst/agentic-dev-team/commit/76246450dca152fceb755074fd7fa1e62dcc5ede))
* **dev-team:** test design + CD test architecture capabilities ([4177444](https://github.com/bdfinst/agentic-dev-team/commit/41774446a23d7d2a9099012bf897d9d687bbd47d))

## [6.0.0](https://github.com/bdfinst/agentic-dev-team/compare/dev-team-v5.6.0...dev-team-v6.0.0) (2026-06-02)


### ⚠ BREAKING CHANGES

* published plugin ids in the bfinster marketplace are now 'dev-team' and 'security-assessment' (previously 'agentic-dev-team' and 'agentic-security-assessment'). The 'agentic-' prefix carried no information — every plugin in this marketplace is agentic by definition.

### Features

* **upgrade:** migrate legacy agentic-* plugin ids on upgrade ([f6865fc](https://github.com/bdfinst/agentic-dev-team/commit/f6865fc2735b14424118de2fc2ca51a1831283c9))


### Code Refactoring

* **agents:** orchestration cluster has no remaining sweep work (12c) ([a7c3211](https://github.com/bdfinst/agentic-dev-team/commit/a7c321173bdc967dd56d53d4f867cef262c53726))
* **dev-team:** sweep internal references to dev-team ([5ce4ba8](https://github.com/bdfinst/agentic-dev-team/commit/5ce4ba831e2ff7d90caeba7e0c61334a6a3d0f7a))
* rename plugins to dev-team and security-assessment ([a36bba2](https://github.com/bdfinst/agentic-dev-team/commit/a36bba28a670e5855605cadf794a7b092b04f2ba))


### Documentation

* **readme:** document /upgrade right after the install section ([7411abf](https://github.com/bdfinst/agentic-dev-team/commit/7411abf9532e40c35010b6cac239bf07840732af))
* **repo-root:** sweep references; add Renamed plugins README notice ([49066fb](https://github.com/bdfinst/agentic-dev-team/commit/49066fbc619256a7b312dbb283d869c5676d25f8))

## [5.6.0](https://github.com/bdfinst/agentic-dev-team/compare/agentic-dev-team-v5.5.0...agentic-dev-team-v5.6.0) (2026-06-02)


### Features

* **hooks:** PostToolUse hook regenerates knowledge index + fail-open ([568ed0a](https://github.com/bdfinst/agentic-dev-team/commit/568ed0ae342543e4aee5d5c3b002190ea7b754af))
* **hooks:** pre-commit sibling hook + shared commit-detection helper ([4db7eba](https://github.com/bdfinst/agentic-dev-team/commit/4db7eba5793280861c0803d486cd1b4c95ae3307))
* **knowledge-index:** pin jq &gt;= 1.6 for stable output formatting ([f66ceca](https://github.com/bdfinst/agentic-dev-team/commit/f66cecaf8a5e7c3af1b5a422c5ff673d7e7b4f9a))
* **knowledge-index:** ship the initial knowledge/index.json ([4201181](https://github.com/bdfinst/agentic-dev-team/commit/42011814749ed20c89cf22ff6bda1acadd532b9c))
* **knowledge-index:** summary extraction with operational sentence boundary ([cd4fe65](https://github.com/bdfinst/agentic-dev-team/commit/cd4fe65a74f577caa13724d124669428a1426ece))
* on-demand knowledge index + 550× perf rewrite + agent rename ([4e680fc](https://github.com/bdfinst/agentic-dev-team/commit/4e680fc9a55b0e1738faf567ae8050ec600e6a18))


### Code Refactoring

* **agents:** cite knowledge anchors in code-quality cluster (12b) ([d2e50bc](https://github.com/bdfinst/agentic-dev-team/commit/d2e50bc0334e69a9bd008cd0678cb1b8d21ddb37))
* **agents:** cite knowledge anchors in security cluster (12a) ([9eb5a32](https://github.com/bdfinst/agentic-dev-team/commit/9eb5a32af7173acd818c23fe8f8eee80685c08f5))
* **agents:** orchestration cluster has no remaining sweep work (12c) ([a7c3211](https://github.com/bdfinst/agentic-dev-team/commit/a7c321173bdc967dd56d53d4f867cef262c53726))
* **agents:** rename files to match internal agent names ([1b6d304](https://github.com/bdfinst/agentic-dev-team/commit/1b6d30474e6d2c074888dc1ddbdb25144112283d))
* **agents:** rename refactoring-review → refactor-opportunity-review ([d602e69](https://github.com/bdfinst/agentic-dev-team/commit/d602e6922e38264d6f1aab2285ba83b4084683a5))


### Performance Improvements

* **knowledge-index:** rewrite builder inner loop as one Python process ([1f3c06c](https://github.com/bdfinst/agentic-dev-team/commit/1f3c06cfa13efd5ccd6bd10dd54ad6482911af27))


### Documentation

* capture knowledge indexing decision in ADR 0005; retire spec + plan ([f1b291a](https://github.com/bdfinst/agentic-dev-team/commit/f1b291a696283636407615b5ec3078fabc8cd2f2))
* **orchestrator:** document the index lookup → section Read consumer pattern ([f299182](https://github.com/bdfinst/agentic-dev-team/commit/f2991829078217f9d942fc51887ac69013be1418))

## [5.5.0](https://github.com/bdfinst/agentic-dev-team/compare/agentic-dev-team-v5.4.0...agentic-dev-team-v5.5.0) (2026-06-01)


### Features

* **commands:** add /model-routing-check diagnostic ([5aa05fc](https://github.com/bdfinst/agentic-dev-team/commit/5aa05fcc6b396455d636f5a1d11cf1aa2c4d8b4a)), closes [#37](https://github.com/bdfinst/agentic-dev-team/issues/37)
* environment-aware model routing with PreToolUse hook enforcement ([511ec58](https://github.com/bdfinst/agentic-dev-team/commit/511ec58fc86a141c3f280ccc5cf8ae3209fdbfd8))
* **hooks:** add codegraph-nudge skeleton with .codegraph/ presence check ([f0fbcf2](https://github.com/bdfinst/agentic-dev-team/commit/f0fbcf2a2b4bc860076da05b499b8aea27dab932))
* **hooks:** codegraph-nudge blocks in careful mode ([9c1ddf5](https://github.com/bdfinst/agentic-dev-team/commit/9c1ddf51c967b034e734a39bda2f14bbde0f3be1))
* **hooks:** codegraph-nudge warns on Grep/Glob multi-file shape ([fddaabd](https://github.com/bdfinst/agentic-dev-team/commit/fddaabde84bb28398264bd26363bae670b1335e5))
* **hooks:** PreToolUse Agent hook enforces pre-dispatch resolution ([ff937a2](https://github.com/bdfinst/agentic-dev-team/commit/ff937a20ac77c49a47a37568eb2778941cbdf7e4)), closes [#37](https://github.com/bdfinst/agentic-dev-team/issues/37)
* **hooks:** register codegraph-nudge and codegraph-turn-mark in settings.json ([60f0fa0](https://github.com/bdfinst/agentic-dev-team/commit/60f0fa0f69acd3c276300d4c84113eb95df441af))
* **hooks:** sentinel-based turn-boundary detection for codegraph-nudge ([9115852](https://github.com/bdfinst/agentic-dev-team/commit/911585268e52e9be2f142e0dee960d3ff47fadde))
* **init-dev-team:** opt-in probe of /v1/models with three failure modes ([d3fc9ec](https://github.com/bdfinst/agentic-dev-team/commit/d3fc9ec77aa4add6b50f3d88bdfdc1cee1be0c5c)), closes [#37](https://github.com/bdfinst/agentic-dev-team/issues/37)
* **init:** bootstrap JS project via js-project-init when no package.json ([8853172](https://github.com/bdfinst/agentic-dev-team/commit/8853172c294889cef64fc84012c5eb4833f8704e))
* **init:** state-aware CodeGraph step in /init-dev-team ([10a62cf](https://github.com/bdfinst/agentic-dev-team/commit/10a62cf1b7681eb9ff3b9e233058eb45e36905cc))
* **knowledge:** add adversarial review protocol, design smells, object calisthenics, testability patterns ([d3fe547](https://github.com/bdfinst/agentic-dev-team/commit/d3fe5470609cf69272de830753eecf551ed31f53))
* **knowledge:** adversarial review protocol, design smells, object calisthenics, testability patterns ([b75b8ec](https://github.com/bdfinst/agentic-dev-team/commit/b75b8ecfbd0b5abb8bfc68546dfbf2695766f218))
* **model-resolve:** happy-path tier→snapshot resolution ([7affb2b](https://github.com/bdfinst/agentic-dev-team/commit/7affb2b72098a1cc8565cc4b523b65866983d625)), closes [#37](https://github.com/bdfinst/agentic-dev-team/issues/37)
* **model-resolve:** overrides, cascade, cycle, exhaustion, dump-map ([3557378](https://github.com/bdfinst/agentic-dev-team/commit/3557378a10c4f9ddca3e6cb5511fda86748f1b58)), closes [#37](https://github.com/bdfinst/agentic-dev-team/issues/37)
* **model-resolve:** perf gate + happy-path fast-path ([069cfb6](https://github.com/bdfinst/agentic-dev-team/commit/069cfb6ca5d868782bb59b3d93a234d3e3fb672b)), closes [#37](https://github.com/bdfinst/agentic-dev-team/issues/37)
* **model-routing:** ship knowledge/model-routing.json defaults ([e326cc1](https://github.com/bdfinst/agentic-dev-team/commit/e326cc19a416e80a6a6967a164f1ef9f43f6dd4b)), closes [#37](https://github.com/bdfinst/agentic-dev-team/issues/37)
* **skills:** add adr-tools skill for npryce/adr-tools CLI mechanics ([f0cce9d](https://github.com/bdfinst/agentic-dev-team/commit/f0cce9d940c5f7809e566e01416c40ce552e3537))
* **skills:** add mermaid-diagramming skill with blue-gray theme ([f909895](https://github.com/bdfinst/agentic-dev-team/commit/f9098953d9038569858aebe8cdd4e9b3c9606887))
* state-aware CodeGraph integration for init flows + PreToolUse nudge hook ([117a78e](https://github.com/bdfinst/agentic-dev-team/commit/117a78eaa2be17cd4458d0ab99f86d6fe3245229))
* **ux:** SessionStart hook surfaces routing overrides banner ([9150c43](https://github.com/bdfinst/agentic-dev-team/commit/9150c4383f40c75f1ccf3968175957779096d4db)), closes [#37](https://github.com/bdfinst/agentic-dev-team/issues/37)


### Bug Fixes

* **hooks:** address inline-review findings ([3f39271](https://github.com/bdfinst/agentic-dev-team/commit/3f39271ca6079ff9a9421db9d05e67d7ae0c2c28))
* move ADRs to docs/adr/ to match project convention ([d568765](https://github.com/bdfinst/agentic-dev-team/commit/d56876551c057c1c7a8b9ef41f68b1f3a023efd4))
* **review:** address code-review findings before PR ([36f1b57](https://github.com/bdfinst/agentic-dev-team/commit/36f1b5737e8648e1d0452df18b3ae682577b1cd4))


### Code Refactoring

* **orchestrator:** relocate model routing authority to PreToolUse hook ([66bca9f](https://github.com/bdfinst/agentic-dev-team/commit/66bca9f7865c3cf92d5e4893159dc8f23a5fc335)), closes [#37](https://github.com/bdfinst/agentic-dev-team/issues/37)


### Documentation

* **adr:** pre-dispatch model resolution + hook enforcement decisions ([aa52c37](https://github.com/bdfinst/agentic-dev-team/commit/aa52c37069e110c45604a15aeda53ec4582b3ec7)), closes [#37](https://github.com/bdfinst/agentic-dev-team/issues/37)
* complete the hook-as-authority sweep + fix probe invocation path ([0701731](https://github.com/bdfinst/agentic-dev-team/commit/0701731340f133102befe686cfa7ed168fa9c98b)), closes [#37](https://github.com/bdfinst/agentic-dev-team/issues/37)
* complete the routing-doc cleanup + add architecture diagrams ([2ab3725](https://github.com/bdfinst/agentic-dev-team/commit/2ab372545b0840761c7055cad31b90ce042e2181)), closes [#37](https://github.com/bdfinst/agentic-dev-team/issues/37)
* document codegraph-nudge hook and updated init-dev-team flow ([414f67b](https://github.com/bdfinst/agentic-dev-team/commit/414f67b286c368063355dc4427764c09e519b6d2))
* fix CHANGELOG ([0f7fd09](https://github.com/bdfinst/agentic-dev-team/commit/0f7fd09bcf68cc8cba79f72a2189b0101bd0581b))
* mention codegraph-nudge in agent-architecture and reference ([3de9e94](https://github.com/bdfinst/agentic-dev-team/commit/3de9e949a78ad8c871243f8c4ac51476040b661c))
* model routing contract and troubleshooting guide ([dc4bd03](https://github.com/bdfinst/agentic-dev-team/commit/dc4bd036f75a4a7e4e4bf9ca55542c939e99a8ad)), closes [#37](https://github.com/bdfinst/agentic-dev-team/issues/37)


### Miscellaneous

* remove pinned snapshot IDs outside routing.json ([1d5f133](https://github.com/bdfinst/agentic-dev-team/commit/1d5f13398fe0982cdffb7677c3651d40528e88ce)), closes [#37](https://github.com/bdfinst/agentic-dev-team/issues/37)

## [5.4.0](https://github.com/bdfinst/agentic-dev-team/compare/agentic-dev-team-v5.3.1...agentic-dev-team-v5.4.0) (2026-05-28)


### Features

* **command:** add /init-dev-team command and update advisory messages ([62b9648](https://github.com/bdfinst/agentic-dev-team/commit/62b96489c79cc5fe00ed55c66f8b056c5e97a77a))
* **command:** add Windows support to /init-dev-team ([179874c](https://github.com/bdfinst/agentic-dev-team/commit/179874c9936869bf78ffcc5437009bd0aa3509a6))
* **hook:** add jq and python3 hard dependency guards ([cbdb518](https://github.com/bdfinst/agentic-dev-team/commit/cbdb5181ddf17e0b7cc03b90e0a40916b3e0e78c))
* **hook:** blocking output, exit codes, and end-to-end JS/TS flow ([534ae66](https://github.com/bdfinst/agentic-dev-team/commit/534ae669308fe10cd174aaa504d1f954458269f4))
* **hook:** language adapter dispatch with explicit adapter contract ([3a9312b](https://github.com/bdfinst/agentic-dev-team/commit/3a9312b691a61cc86f2bab8771bd83854f9052a4))
* **hook:** mutation-gate scaffold with fast-path, opt-out, and _timeout() ([60b092e](https://github.com/bdfinst/agentic-dev-team/commit/60b092ee03b73e5711c05d17fedf33aabfd58485))
* **hook:** pitest Java adapter with runner-stdout test-list derivation ([32b235f](https://github.com/bdfinst/agentic-dev-team/commit/32b235f5887383424fd75acb096ee1a66b6d19f1))
* **hook:** RED-GREEN transition detection with state file and stdout capture ([92862a6](https://github.com/bdfinst/agentic-dev-team/commit/92862a66cdf81bcdc5df0483129cdca79b030169))
* **hook:** register mutation-gate in PostToolUse Bash hook chain ([a785606](https://github.com/bdfinst/agentic-dev-team/commit/a7856069348cbdc549d3e79ef5e729ae6a80326b))
* **hook:** Stryker JS/TS adapter with fixture-based tests ([53e3684](https://github.com/bdfinst/agentic-dev-team/commit/53e36843da27d832bbdb0156f0c381de1bdc9458))
* **hook:** Stryker.NET C# adapter (reuses parse_stryker_kills from lib) ([c5221d4](https://github.com/bdfinst/agentic-dev-team/commit/c5221d408e97bb367786887774ff6c7a453e2359))


### Bug Fixes

* **hook:** address spec-compliance review findings ([baa072f](https://github.com/bdfinst/agentic-dev-team/commit/baa072f2e2142c6286b931e759bbca8ed4f36e92))


### Miscellaneous

* remove implemented plans and specs, add codegraph gitignore ([41e64d8](https://github.com/bdfinst/agentic-dev-team/commit/41e64d888c031a1b7cbf79022365cfe14b0b45dd))

## [5.3.1](https://github.com/bdfinst/agentic-dev-team/compare/agentic-dev-team-v5.3.0...agentic-dev-team-v5.3.1) (2026-05-15)

### Code Refactoring

* **agent-skill-authoring:** resolve overlap with agent-create skill ([2818bd5](https://github.com/bdfinst/agentic-dev-team/commit/2818bd5dd09d2e1b526cc7ea14fef274a86d0c26))

## [5.3.0](https://github.com/bdfinst/agentic-dev-team/compare/agentic-dev-team-v5.2.0...agentic-dev-team-v5.3.0) (2026-05-14)

### Features

* **agent-create:** add agent-create skill, official agent template, and schema validation ([e872244](https://github.com/bdfinst/agentic-dev-team/commit/e872244f91b1368109aac4db71b540bde9440b94))
* semantic-scan and agent-create skills with official schema validation ([cc1b6b3](https://github.com/bdfinst/agentic-dev-team/commit/cc1b6b378e3fc57c94abd33b72429a26ec236b51))
* **semantic-scan:** add /semantic-scan skill and command for detecting logical duplication ([324aea9](https://github.com/bdfinst/agentic-dev-team/commit/324aea949516883c2c9b942260e575f56da2afb4))

### Bug Fixes

* **agent-create:** move --dry check before file write; fix CLAUDE.md description ([7f93ef3](https://github.com/bdfinst/agentic-dev-team/commit/7f93ef34834d597710c8a3a245ddefaea234f73c))

## [5.2.0](https://github.com/bdfinst/agentic-dev-team/compare/agentic-dev-team-v5.1.1...agentic-dev-team-v5.2.0) (2026-05-12)

### Features

* add four missing subagent prompt templates ([6c86def](https://github.com/bdfinst/agentic-dev-team/commit/6c86defdbda261128a9452e6972fb55eaa8a3556))
* add Skill tool to agents with ## Skills sections ([c4eee0f](https://github.com/bdfinst/agentic-dev-team/commit/c4eee0f4c3a791a1d7e9d9c8c3f968f5932acf07))

### Code Refactoring

* **code-review:** trim command file, move templates to output-format ([6d04bbc](https://github.com/bdfinst/agentic-dev-team/commit/6d04bbc760e42a71d35f6c6b91f347d45c04c5ac))
* **context-loading-protocol:** drop stale token table, tighten ([1972508](https://github.com/bdfinst/agentic-dev-team/commit/1972508ed21b607abdd5398dd5845243888a2ac7))
* **docker-image-create:** tighten skill, keep runtime patterns inline ([cd7e686](https://github.com/bdfinst/agentic-dev-team/commit/cd7e686b559a1ac0eac6e469aaeaee7c4de965f6))
* **human-oversight-protocol:** cut philosophy, tighten ([8491232](https://github.com/bdfinst/agentic-dev-team/commit/849123270ef7483936db686496d876b56e053cd5))
* **js-project-init:** collapse defaults into a list, drop rationale prose ([a56257c](https://github.com/bdfinst/agentic-dev-team/commit/a56257cf7fee8a4f4db67a076be8947c7dfe1d64))
* **mutation-testing:** drop overlap with constraints, trim ([1e2ae4c](https://github.com/bdfinst/agentic-dev-team/commit/1e2ae4c3d034735322d45c36bbfb4e7b0926ea99))
* **performance-benchmark:** trim skill, move report template to examples ([553a107](https://github.com/bdfinst/agentic-dev-team/commit/553a1071036594a6ec49320d37d656e72058ff00))
* remove command wrappers and realign model routing ([faf1cd8](https://github.com/bdfinst/agentic-dev-team/commit/faf1cd89b02206f7f82bdd8c2a1bac1b5868b3c6))
* **specs:** merge Constraints + Guidelines into one Rules list ([ccff2d4](https://github.com/bdfinst/agentic-dev-team/commit/ccff2d49c241b6e1a88ff74dde9b29bb43b446f3))
* **static-analysis-integration:** extract maintenance, trim runtime skill ([67ee544](https://github.com/bdfinst/agentic-dev-team/commit/67ee54403162e592cec98d1dad8d2bee10a85c43))
* tighten team agent prompts and add output discipline ([0f36139](https://github.com/bdfinst/agentic-dev-team/commit/0f361395a29ca8b238f03acba2c6eacab3f8404d))

### Documentation

* add /explore spec, implementation plan, and exploratory-testing field guide ([5f1ffec](https://github.com/bdfinst/agentic-dev-team/commit/5f1ffecedd0f0a60aa14ac1bf2759dd3e5ad76e6))
* add /triage file-based output spec and implementation plan ([58b423f](https://github.com/bdfinst/agentic-dev-team/commit/58b423fde04a7f578cc85231b2c37676ec85fb90))

## [5.1.1](https://github.com/bdfinst/agentic-dev-team/compare/agentic-dev-team-v5.1.0...agentic-dev-team-v5.1.1) (2026-05-06)

### Code Refactoring

* rename devops-sre-engineer to platform-engineer and fix doc drift ([9d63904](https://github.com/bdfinst/agentic-dev-team/commit/9d6390466a92a3162b086210e5c4b5a0d2dc08e7))

## [5.1.0](https://github.com/bdfinst/agentic-dev-team/compare/agentic-dev-team-v5.0.0...agentic-dev-team-v5.1.0) (2026-04-27)

### Features

* **security-assessment:** ship apply-accepted-risks.sh + primitives contract v1.3.0 ([caa62df](https://github.com/bdfinst/agentic-dev-team/commit/caa62dfa668f16736257d8fd004443da7800027e))

## [5.0.0](https://github.com/bdfinst/agentic-dev-team/compare/agentic-dev-team-v4.0.0...agentic-dev-team-v5.0.0) (2026-04-24)

### ⚠ BREAKING CHANGES

* the `/data-scientist` slash command and data-scientist team agent have been removed. Consumers should migrate to `/software-engineer` or `/architect`.

### Features

* **recon:** add optional file_inventory to envelope schemas (contract 1.2.0) ([5dc9ffe](https://github.com/bdfinst/agentic-dev-team/commit/5dc9ffeb4c4754bdc791df699e0f0254eed55012))
* **recon:** canonical inventory enumeration script + ts-monorepo fixture ([9bf2ded](https://github.com/bdfinst/agentic-dev-team/commit/9bf2ded99b2477161ee3f8cf59426f06e020eaa0))
* remove data-scientist agent and overhaul plugin docs ([a91d7e9](https://github.com/bdfinst/agentic-dev-team/commit/a91d7e907e275195b5100d6fefbc2c1bc69c74b4))
* **security-review:** adapter error paths — malformed/unmapped category + missing category + bad mapping YAML ([c70cbd1](https://github.com/bdfinst/agentic-dev-team/commit/c70cbd1df4ebf995dceb05fb2bd754a601723cf4))
* **security-review:** adapter validates envelope schema + normalizes rule_id case + negative schema fixture ([6a81033](https://github.com/bdfinst/agentic-dev-team/commit/6a8103369bf3e0c8763763e419ba85f2c7b6c2a2))
* **security-review:** agent output schema + judgment-only OWASP category annotations + reliability eval ([095523d](https://github.com/bdfinst/agentic-dev-team/commit/095523d17c77554d07849c4ec7a428b41723427d))
* **security-review:** canonical rule_id mapping + adapter happy-path (language-specific included) ([02ce542](https://github.com/bdfinst/agentic-dev-team/commit/02ce542c339368b163c0f89609e6a31122f09bc5))

### Bug Fixes

* **recon:** align codebase-recon schema_version emission with 0.2 placeholder bump ([6558664](https://github.com/bdfinst/agentic-dev-team/commit/6558664218c6a64e2594ee71f1831a5c39135b0b))

### Code Refactoring

* **security-review:** strip pattern-visible classes from owasp-detection with pointer stubs (Item 3b) ([9af6355](https://github.com/bdfinst/agentic-dev-team/commit/9af635572cd843354030c40bc4f33f241e325c2f))

### Documentation

* **agentic-dev-team:** update cross-references to renamed companion plugin + history note on rename docs ([87a7a34](https://github.com/bdfinst/agentic-dev-team/commit/87a7a3445a26e2471ceff312fe34ecd92a3098de))
* **overlap-cleanup:** trigger-context section on security-review agent + reciprocal companion README note ([e6f5378](https://github.com/bdfinst/agentic-dev-team/commit/e6f5378368676d196a7a4bd1689e9f50c7d04f97))
* **recon:** contract 1.2.0 + codebase-recon Step 6.5 + fail-open consumer contract + pipeline budget ([af61d67](https://github.com/bdfinst/agentic-dev-team/commit/af61d672287e52ee8e03eb2b6101ece197828540))
* regenerate team-agents diagram for current roster ([1016411](https://github.com/bdfinst/agentic-dev-team/commit/10164118d7af035a27f15ecb188065b9b51da621))
* **security-review:** adapter docs + Phase 1b wiring + AST invariant + runtime smoke + backward-compat ([0522025](https://github.com/bdfinst/agentic-dev-team/commit/05220258912751fec5cc1c5473b0e848521b6689))
* **specs:** approved specs + plans for Item 5, Gap 6a, and plugin-rename ([764aa3b](https://github.com/bdfinst/agentic-dev-team/commit/764aa3b09ef2ee6491b65a560ca201ae1fce3c4c))

## [4.0.0](https://github.com/bdfinst/agentic-dev-team/compare/agentic-dev-team-v3.3.0...agentic-dev-team-v4.0.0) (2026-04-22)

### ⚠ BREAKING CHANGES

* skill file paths changed from skills/foo.md to skills/foo/SKILL.md. Team agent count reduced from 12 to 11.

### Features

* add baked-in config, Swiss Army Knife, and stateful container checks to docker-image-audit ([eefe5a8](https://github.com/bdfinst/agentic-dev-team/commit/eefe5a81349b2529dfcb97138d7f49a379a9f519))
* add codebase-recon agent with git history overview ([577cf98](https://github.com/bdfinst/agentic-dev-team/commit/577cf98140917ec849ca363d5c7f33c63ac0cb54))
* add default permissions to auto-approve most tools ([440407c](https://github.com/bdfinst/agentic-dev-team/commit/440407ce91952e64a7d32dd4f515ac697772519f))
* add docker-image-create and docker-image-audit skills ([7e115c8](https://github.com/bdfinst/agentic-dev-team/commit/7e115c8697aeab02a82c4b4dee49001ac8636502))
* add feature-file-validation skill to test-review pipeline ([5f53264](https://github.com/bdfinst/agentic-dev-team/commit/5f53264e3a35be53942958128ac80829937a6eb7))
* add plan review personas, performance benchmarking, review-fix loop, and auto-scope ([682e7ec](https://github.com/bdfinst/agentic-dev-team/commit/682e7eca3a35b3f5c9e91df79fc6b9ad277a8a98))
* add static analysis pipeline integration to code-review ([c031b4f](https://github.com/bdfinst/agentic-dev-team/commit/c031b4fe41936060d82fe542042a03ffc8633bb2))
* auto-trigger plan after spec approval and add BDD scenario review ([af99078](https://github.com/bdfinst/agentic-dev-team/commit/af990788855c13a8212cc37c1283d7b06ef30991))
* bump primitives contract to v1.1.0 + lift reference implementation details into plan ([edc02da](https://github.com/bdfinst/agentic-dev-team/commit/edc02dab75633fc5cf6e5b6e85e8b0d7193834f3))
* custom SARIF-emitting scripts — entropy-check + model-hash-verify ([b15762e](https://github.com/bdfinst/agentic-dev-team/commit/b15762ef03392be3cee552f43c7b1536f7fb3e9f))
* guard primitives-contract edits with semver-bump requirement ([730ccd1](https://github.com/bdfinst/agentic-dev-team/commit/730ccd113412c8e6272a46f496a0d61a50045521))
* **js-project-init:** add Husky pre-push hook and drop eslint-plugin-prettier ([119a71a](https://github.com/bdfinst/agentic-dev-team/commit/119a71a67c354478c05cdfd480377979f168f3b2))
* namespace plugin as agentic-dev-team@bfinster ([0a86eef](https://github.com/bdfinst/agentic-dev-team/commit/0a86eef6d5f795257eba4bdd98f8a77b933b9b54))
* persist /specs output to docs/specs/ after consistency gate passes ([69004a9](https://github.com/bdfinst/agentic-dev-team/commit/69004a9216756cfaaaa06c5cf0caa9a61d12562f))
* publish versioned security-primitives-contract v1.0.0 ([eed5bf5](https://github.com/bdfinst/agentic-dev-team/commit/eed5bf5c23c27c73d7534cadf9f5f5e397ea0d50))
* restructure skills into directories with progressive disclosure ([bab081b](https://github.com/bdfinst/agentic-dev-team/commit/bab081b448d540b4b378ea93bdbbbc6bbc0900d0))
* SARIF-first tool orchestration baseline (required 5 adapters) ([f5ed4fe](https://github.com/bdfinst/agentic-dev-team/commit/f5ed4fe2ad30bbbc59b5f873a9b5aa3c0860af7b))
* support ACCEPTED-RISKS.md project-local policy carveouts ([c40a16f](https://github.com/bdfinst/agentic-dev-team/commit/c40a16f5a137b145c2995d15e1a26a03fb734686))

### Bug Fixes

* **scope:** CI/CD workflow files explicitly in scope for static + security review ([763924f](https://github.com/bdfinst/agentic-dev-team/commit/763924fc7ad55f53b3ca96a19801f57e5badb390))
* update skill file references to include SKILL.md path ([90cd81d](https://github.com/bdfinst/agentic-dev-team/commit/90cd81dbaff644e320b7b40b58b915455f820da3))
* update skill file references to include SKILL.md path ([34a7474](https://github.com/bdfinst/agentic-dev-team/commit/34a74746bcfdcc64cc04998ad66f36b6387c68b3))
* use official claude plugin update mechanism in /upgrade command ([ab4c5d7](https://github.com/bdfinst/agentic-dev-team/commit/ab4c5d7c6b2b585e3cc0dedfc08dc959219c17a9))

### Code Refactoring

* **build:** remove canned summary template; trust native progress output ([8c2eb47](https://github.com/bdfinst/agentic-dev-team/commit/8c2eb4766291ca1786fda46b630166003fd5578e))
* move hook registrations to plugin settings.json ([95af67d](https://github.com/bdfinst/agentic-dev-team/commit/95af67d76a96572e9b551a52b7bafed59a55b4c5))
* move plugin components into plugins/agentic-dev-team/ ([b1a4792](https://github.com/bdfinst/agentic-dev-team/commit/b1a47920c4e92c8bf9e4513928668e0d66110eed))
* split CLAUDE.md into plugin config and dev instructions ([8157142](https://github.com/bdfinst/agentic-dev-team/commit/815714218bb63e62e3a9185b6caa3dade6d35c07))

### Documentation

* move per-plugin install instructions into each plugin's README ([26bca28](https://github.com/bdfinst/agentic-dev-team/commit/26bca280debae8d430bea0389a70caf8d1221400))

### Miscellaneous

* **main:** release 2.1.1 ([66b5ad9](https://github.com/bdfinst/agentic-dev-team/commit/66b5ad999dcf315818c3f8c8ab3f33e51d5ee85d))
* **main:** release 2.1.1 ([118ed58](https://github.com/bdfinst/agentic-dev-team/commit/118ed586a00393e9f84d5e3004081825ca6da996))
* **main:** release 2.2.0 ([ab37326](https://github.com/bdfinst/agentic-dev-team/commit/ab373265bffcdcad572da15cde1559e814ffe584))
* **main:** release 2.2.0 ([a35dad7](https://github.com/bdfinst/agentic-dev-team/commit/a35dad716f933a5b9fe49a11c7690a6b2e59e75c))
* **main:** release 2.3.0 ([7b5ebe7](https://github.com/bdfinst/agentic-dev-team/commit/7b5ebe78c22449b8d7dd5d2ef2f56a4a40719539))
* **main:** release 2.3.0 ([182a222](https://github.com/bdfinst/agentic-dev-team/commit/182a2225c3abc62259a38d29da36ebc18086867e))
* **main:** release 3.0.0 ([6825078](https://github.com/bdfinst/agentic-dev-team/commit/6825078428bffb0f65494686436ae3791be2cba8))
* **main:** release 3.0.0 ([8950366](https://github.com/bdfinst/agentic-dev-team/commit/8950366b622d32d1ce97766b792998bd949b0bca))
* **main:** release 3.1.0 ([8413514](https://github.com/bdfinst/agentic-dev-team/commit/841351484088fcf6fae2c474e57ad3035209a30b))
* **main:** release 3.1.0 ([36d22b6](https://github.com/bdfinst/agentic-dev-team/commit/36d22b68b1a6dbb95d925f4893988ae7e0c4e4c6))
* **main:** release 3.1.1 ([2e7db64](https://github.com/bdfinst/agentic-dev-team/commit/2e7db64b0a5cd1cce65f787980d6962fdb2cfa5a))
* **main:** release 3.1.1 ([4425e5d](https://github.com/bdfinst/agentic-dev-team/commit/4425e5db1a38c51e8c876d2f2f4363eba886f92a))
* **main:** release 3.2.0 ([cfbdd77](https://github.com/bdfinst/agentic-dev-team/commit/cfbdd774cc08100fea571c59099e7907cf3d86bd))
* **main:** release 3.2.0 ([6165507](https://github.com/bdfinst/agentic-dev-team/commit/6165507a303f6a3ecc43ff6182bb14be0f47c78c))
* **main:** release 3.3.0 ([766c71c](https://github.com/bdfinst/agentic-dev-team/commit/766c71ce3943d3d2e022c90f1e36b2afd971b6c5))
* **main:** release 3.3.0 ([c7b4597](https://github.com/bdfinst/agentic-dev-team/commit/c7b45974dbb471a18de72098757bf4b8a11aa7d3))

---

## Pre-Restructure History (v2.0.0–v3.3.0)

> These entries are from the root `CHANGELOG.md` that existed before the repository was restructured into a multi-plugin monorepo. Version tags in this section use the old `vX.Y.Z` format rather than the current `agentic-dev-team-vX.Y.Z` component-scoped format.

## [3.3.0](https://github.com/bdfinst/agentic-dev-team/compare/v3.2.0...v3.3.0) (2026-04-14)

### Features

* add default permissions to auto-approve most tools ([440407c](https://github.com/bdfinst/agentic-dev-team/commit/440407ce91952e64a7d32dd4f515ac697772519f))

### Bug Fixes

* update skill file references to include SKILL.md path ([90cd81d](https://github.com/bdfinst/agentic-dev-team/commit/90cd81dbaff644e320b7b40b58b915455f820da3))
* update skill file references to include SKILL.md path ([34a7474](https://github.com/bdfinst/agentic-dev-team/commit/34a74746bcfdcc64cc04998ad66f36b6387c68b3))

## [3.2.0](https://github.com/bdfinst/agentic-dev-team/compare/v3.1.1...v3.2.0) (2026-04-10)

### Features

* add plan review personas, performance benchmarking, review-fix loop, and auto-scope ([682e7ec](https://github.com/bdfinst/agentic-dev-team/commit/682e7eca3a35b3f5c9e91df79fc6b9ad277a8a98))
* replace Mermaid diagrams with styled SVG images ([0e11eb8](https://github.com/bdfinst/agentic-dev-team/commit/0e11eb87d6a8d94ce51c865131db9057fab5d78f))

### Bug Fixes

* add more bottom padding to three-phase workflow SVG ([151cfef](https://github.com/bdfinst/agentic-dev-team/commit/151cfef539329f162db44a454a098096e81495e0))
* align fail-loop arrow to enter TDD box from the left edge ([37c4aa8](https://github.com/bdfinst/agentic-dev-team/commit/37c4aa856153234781d9b0765d9125a312ceb113))
* clean up broken lines and misaligned arrows in three-phase SVG ([86f97e9](https://github.com/bdfinst/agentic-dev-team/commit/86f97e9e5ceb5df11844252ba899697620b443ba))
* compress three-phase workflow SVG to prevent GitHub clipping ([2032cc9](https://github.com/bdfinst/agentic-dev-team/commit/2032cc942a450444b7e0445347e65bd728bae36f))
* connect Gate 3 arrows directly to /pr and Learning Loop box tops ([99d2d32](https://github.com/bdfinst/agentic-dev-team/commit/99d2d32d40f251bca56149b897a3729b58ae0d9b))
* increase three-phase workflow SVG viewBox height to prevent clipping ([18441fd](https://github.com/bdfinst/agentic-dev-team/commit/18441fddd2d807da4d041d8b41a572e42b69e9f2))
* move human gates inline with last step of each phase ([2134bc5](https://github.com/bdfinst/agentic-dev-team/commit/2134bc541a5f28a841841cadb9fe1385b5fef9fc))
* replace T-junction with two direct lines to /pr and Learning Loop ([703515b](https://github.com/bdfinst/agentic-dev-team/commit/703515b715a710e05bbae2ca98792db7f637f142))

## [3.1.1](https://github.com/bdfinst/agentic-dev-team/compare/v3.1.0...v3.1.1) (2026-04-10)

### Bug Fixes

* use official claude plugin update mechanism in /upgrade command ([ab4c5d7](https://github.com/bdfinst/agentic-dev-team/commit/ab4c5d7c6b2b585e3cc0dedfc08dc959219c17a9))

## [3.1.0](https://github.com/bdfinst/agentic-dev-team/compare/v3.0.0...v3.1.0) (2026-04-10)

### Features

* auto-trigger plan after spec approval and add BDD scenario review ([af99078](https://github.com/bdfinst/agentic-dev-team/commit/af990788855c13a8212cc37c1283d7b06ef30991))

## [3.0.0](https://github.com/bdfinst/agentic-dev-team/compare/v2.3.0...v3.0.0) (2026-04-09)

### ⚠ BREAKING CHANGES

* skill file paths changed from skills/foo.md to skills/foo/SKILL.md. Team agent count reduced from 12 to 11.

### Features

* add baked-in config, Swiss Army Knife, and stateful container checks to docker-image-audit ([eefe5a8](https://github.com/bdfinst/agentic-dev-team/commit/eefe5a81349b2529dfcb97138d7f49a379a9f519))
* add docker-image-create and docker-image-audit skills ([7e115c8](https://github.com/bdfinst/agentic-dev-team/commit/7e115c8697aeab02a82c4b4dee49001ac8636502))
* restructure skills into directories with progressive disclosure ([bab081b](https://github.com/bdfinst/agentic-dev-team/commit/bab081b448d540b4b378ea93bdbbbc6bbc0900d0))

## [2.3.0](https://github.com/bdfinst/agentic-dev-team/compare/v2.2.0...v2.3.0) (2026-04-08)

### Features

* add feature-file-validation skill to test-review pipeline ([5f53264](https://github.com/bdfinst/agentic-dev-team/commit/5f53264e3a35be53942958128ac80829937a6eb7))
* namespace plugin as agentic-dev-team@bfinster ([0a86eef](https://github.com/bdfinst/agentic-dev-team/commit/0a86eef6d5f795257eba4bdd98f8a77b933b9b54))
* persist /specs output to docs/specs/ after consistency gate passes ([69004a9](https://github.com/bdfinst/agentic-dev-team/commit/69004a9216756cfaaaa06c5cf0caa9a61d12562f))

## [2.2.0](https://github.com/bdfinst/agentic-dev-team/compare/v2.1.1...v2.2.0) (2026-04-06)

### Features

* add static analysis pipeline integration to code-review ([c031b4f](https://github.com/bdfinst/agentic-dev-team/commit/c031b4fe41936060d82fe542042a03ffc8633bb2))
* **js-project-init:** add Husky pre-push hook and drop eslint-plugin-prettier ([119a71a](https://github.com/bdfinst/agentic-dev-team/commit/119a71a67c354478c05cdfd480377979f168f3b2))

## [2.1.1](https://github.com/bdfinst/agentic-dev-team/compare/v2.1.0...v2.1.1) (2026-04-02)

### Code Refactoring

* move hook registrations to plugin settings.json ([95af67d](https://github.com/bdfinst/agentic-dev-team/commit/95af67d76a96572e9b551a52b7bafed59a55b4c5))
* move plugin components into plugins/agentic-dev-team/ ([b1a4792](https://github.com/bdfinst/agentic-dev-team/commit/b1a47920c4e92c8bf9e4513928668e0d66110eed))
* point marketplace.json source to plugins/agentic-dev-team ([b5ee9b8](https://github.com/bdfinst/agentic-dev-team/commit/b5ee9b82354db9ddf324d27be928c6c77cf703ab))
* split CLAUDE.md into plugin config and dev instructions ([8157142](https://github.com/bdfinst/agentic-dev-team/commit/815714218bb63e62e3a9185b6caa3dade6d35c07))

## [2.1.0](https://github.com/bdfinst/agentic-dev-team/compare/v2.0.0...v2.1.0) (2026-04-02)

### Features

* add /version command to report installed plugin version ([712ee1e](https://github.com/bdfinst/agentic-dev-team/commit/712ee1ef4ada98d3b7eae5d2b90853c4e90a5765))

## [2.0.0](https://github.com/bdfinst/agentic-dev-team/compare/v1.2.16...v2.0.0) (2026-04-02)

### ⚠ BREAKING CHANGES

* The /beads command and beads skill are no longer available. Users relying on bd for task tracking should use memory/ progress files and /continue instead.

### Features

* add js-project-init skill for scaffolding JS projects ([e753742](https://github.com/bdfinst/agentic-dev-team/commit/e75374281edbcaaac5bdb4a1c60e74190917ead8))
* automated pre-commit code review gate ([67df646](https://github.com/bdfinst/agentic-dev-team/commit/67df64657bf415f9df2dabe20662f5892dac0122))
* remove beads task tracking from plugin ([fd2444f](https://github.com/bdfinst/agentic-dev-team/commit/fd2444fa817e6ad5ca52390b93c05b575afe1d5f))

### Bug Fixes

* prevent false positive on gitignored .env files in security-review ([cb2b002](https://github.com/bdfinst/agentic-dev-team/commit/cb2b0020454ae4cdab41af04ffa86bd86cba805a))

### Code Refactoring

* mutation testing skill to use real tools instead of academic estimation ([892168b](https://github.com/bdfinst/agentic-dev-team/commit/892168b7a5af5205493942b00accc65d6b375475))
