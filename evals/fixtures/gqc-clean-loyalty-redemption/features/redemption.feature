# Derived from: loyalty/redeem.py::redeem
Feature: Loyalty point redemption

  Scenario: Points are exchanged for a discount
    Given a loyalty balance of 500 points
    When 200 points are redeemed against an order of 1000 cents
    Then the discount is 200 cents
    And the new balance is 300 points

  Scenario: Discount is capped at the order total
    Given a loyalty balance of 500 points
    When 400 points are redeemed against an order of 250 cents
    Then the discount is 250 cents
    And the new balance is 250 points

  Scenario: Redemption below the minimum is rejected
    Given a loyalty balance of 500 points
    When 99 points are redeemed against an order of 1000 cents
    Then the redemption fails with "below the minimum redemption"

  Scenario: Redemption above the balance is rejected
    Given a loyalty balance of 150 points
    When 200 points are redeemed against an order of 1000 cents
    Then the redemption fails with an insufficient-points error naming 200
