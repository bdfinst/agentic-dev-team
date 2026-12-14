# Spec: Shipment notification

## Acceptance criteria

1. When an order ships, the customer is sent one email that names the order number and the tracking number.
2. A customer who has turned notifications off is sent no email.
3. A failed send is written to the audit log and does not raise to the caller.

## Scenarios

```gherkin
Scenario: Shipped order emails the customer
  Given a customer with notifications on
  When their order "O-17" ships with tracking number "1Z999"
  Then one email naming "O-17" and "1Z999" is sent

Scenario: Failed send is audited
  Given the mail gateway rejects every send
  When an order ships
  Then the failure is written to the audit log
  And the caller receives no error
```

## Plan — files to change

- `src/notify-shipped.ts` — send the shipment email.
- `tests/notify-shipped.test.ts` — cover all three criteria and both scenarios.
