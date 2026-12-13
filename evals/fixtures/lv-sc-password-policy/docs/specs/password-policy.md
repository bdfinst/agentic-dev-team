# Spec: Password policy

## Acceptance criteria

1. A password shorter than 12 characters is rejected with `PolicyError("too short")`.
2. A password longer than 128 characters is rejected with `PolicyError("too long")`.
3. A password with no digit is rejected with `PolicyError("needs a digit")`.
4. A password on the common-password list is rejected with `PolicyError("too common")`, whatever its letter case.
5. `strength(password)` returns `"strong"` for a valid password of 20 or more characters and `"ok"` for a valid password of fewer. A password the policy rejects is rejected the same way.

## Scenarios

```gherkin
Scenario: A short password is rejected
  Given a password of 11 characters that contains a digit
  When the password is validated
  Then validation fails with "too short"

Scenario: A long valid password is rated strong
  Given a valid password of 24 characters
  When its strength is asked
  Then the strength is "strong"
```

## Plan — files to change

- `src/password_policy.py` — implement the policy and the strength rating.
- `tests/test_password_policy.py` — cover all five criteria and both scenarios.
