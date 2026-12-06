# System test design: orders

## Scope

- Mode: --overlap-only
- orders: named
- Alias map: none
- External boundaries: none
- Commit: abc1234
- Evidence: orders coverage (coverprofile-dir) from evidence/coverage

## Current test architecture

No findings.

## Test-double validation

No findings.

## Overlap and misplacement

| Test | Behavior | Also asserted by | Owning type | Action |
|---|---|---|---|---|
| pricing/pricing_test.go::TestApplyDiscountGold | ApplyDiscount gold tier | api/price_handler_test.go::TestPriceHandlerGold | unit | remove the assertion from the component test |

### Layer overlap (trim, not remove)

- [evidence: coverage-backed; evidence-confidence: high; basis: shared covered lines 4-5 inside ApplyDiscount] Cross-Layer Overlap | pricing/pricing_test.go::TestApplyDiscountGold + api/price_handler_test.go::TestPriceHandlerGold | keep the unit test; trim the component test to seam assertions

## Contract-test findings

No findings.

## Test improvements

No findings.

## Open questions

No findings.

Recommendations only; no tests were changed.
