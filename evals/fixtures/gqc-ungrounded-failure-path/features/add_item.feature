# Derived from: cart/add_item.py::add_item
Feature: Add an item to the cart

  Scenario: Add a new item
    Given an empty cart
    And 5 units of "A-1" in stock
    When 2 units of "A-1" are added
    Then the cart holds 2 units of "A-1"

  Scenario: Add a second item
    Given a cart holding 2 units of "A-1"
    And 8 units of "B-2" in stock
    When 1 unit of "B-2" is added
    Then the cart holds 2 units of "A-1" and 1 unit of "B-2"

  Scenario: Add more of an item already in the cart
    Given a cart holding 2 units of "A-1"
    And 5 units of "A-1" in stock
    When 3 units of "A-1" are added
    Then the cart holds 5 units of "A-1"

  Scenario: Adding an item without a signed-in session is refused
    Given a visitor who is not signed in
    When the visitor adds 1 unit of "A-1"
    Then the request fails with "authentication required"
