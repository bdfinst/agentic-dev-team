# System test design: orders

## Scope

- Mode: --overlap-only
- orders: named
- Alias map: none
- External boundaries: none
- Commit: abc1234
- Evidence: orders coverage path evidence/coverage unusable (malformed: line 2: 'example.com/orders/api/handler.go:16.2 2 1')

## Current test architecture

No findings.

## Test-double validation

No findings.

## Overlap and misplacement

| Test | Behavior | Also asserted by | Owning type | Action |
|---|---|---|---|---|
| pricing/pricing_test.go::TestApplyDiscountGold | ApplyDiscount gold tier | api/price_handler_test.go::TestPriceHandlerGold | unit | remove the assertion from the component test |

### Layer overlap (trim, not remove)

- [evidence: static-judgment; evidence-confidence: high; basis: malformed: line 2: 'example.com/orders/api/handler.go:16.2 2 1'] Cross-Layer Overlap | pricing/pricing_test.go::TestApplyDiscountGold + api/price_handler_test.go::TestPriceHandlerGold | severity suggestion; candidate; confirm with coverage before trimming

## Contract-test findings

No findings.

## Test improvements

No findings.

## Open questions

No findings.

Recommendations only; no tests were changed.
