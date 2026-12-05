Feature: Gift card redemption
  Shoppers pay for part or all of an order with a gift card.
  A gift card code is 12 digits. A gift card expires 12 months after purchase.

  Scenario: Redeem a card against an order
    Given a shopper has an order with a total of 80.00
    And the shopper holds a gift card with a balance of 50.00
    When the shopper enters the card code at checkout
    Then the order total is reduced appropriately

  Scenario: Redeem a card for part of its balance
    Given a shopper holds a gift card with a balance of 50.00
    And the shopper has an order with a total of 30.00
    When the shopper applies the card
    Then the card keeps a balance of 20.00

  Scenario: Redeem a card on a small order
    Given a shopper holds a gift card with a balance of 50.00
    And the shopper has an order with a total of 30.00
    When the shopper applies the card
    Then the card balance is set to zero

  Scenario: Reject a mistyped code
    Given a shopper is at checkout
    When the shopper enters a code that matches no card
    Then the code field turns red

  Scenario: Show the card balance on a phone
    Given the shopper's card balance is held in the browser's local storage
    When the shopper opens checkout on a phone
    Then the shopper sees the card balance

  Scenario: Spend a card from one device
    Given the shopper is signed in on two devices
    When the shopper applies the card on the first device
    Then the second device sees a balance of zero

  Scenario: Change the display name
    Given a signed-in shopper
    When the shopper enters a new display name on the profile page
    Then the new name appears on the shopper's reviews
