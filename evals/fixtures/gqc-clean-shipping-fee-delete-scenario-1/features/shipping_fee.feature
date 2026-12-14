# Derived from: pricing/shipping_fee.py::shipping_fee
Feature: Shipping fee

  Scenario: Free shipping at the threshold
    Given a basket subtotal of 50.00
    When the shipping fee is calculated for country "DE"
    Then the shipping fee is 0.00

  Scenario: Negative subtotal is rejected
    Given a basket subtotal of -0.01
    When the shipping fee is calculated for country "DE"
    Then the calculation fails with "subtotal must not be negative"

  Scenario: Unsupported country is rejected
    Given a basket subtotal of 20.00
    When the shipping fee is calculated for country "US"
    Then the calculation fails with an unsupported-country error naming "US"
