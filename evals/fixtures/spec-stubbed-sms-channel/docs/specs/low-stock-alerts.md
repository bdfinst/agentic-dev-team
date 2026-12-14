# Spec: Low-stock alerts

## Acceptance criteria

1. When a SKU's stock falls below its reorder level, an alert is sent to the buyer by email.
2. When the SKU is flagged urgent, the alert is also sent by SMS through the SMS gateway.
3. A SKU at or above its reorder level triggers no alert.

## Scenarios

```gherkin
Scenario: Urgent SKU alerts by email and SMS
  Given an urgent SKU with stock 2 and reorder level 5
  When stock is checked
  Then the buyer is emailed
  And the buyer is sent an SMS through the SMS gateway

Scenario: SKU at its reorder level is quiet
  Given a SKU with stock 5 and reorder level 5
  When stock is checked
  Then no alert is sent
```

## Plan — files to change

- `src/low-stock.ts` — decide and send the alerts.
- `tests/low-stock.test.ts` — cover all three criteria and both scenarios.
