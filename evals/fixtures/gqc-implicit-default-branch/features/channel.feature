# Derived from: notifications/channel.py::channel_for
Feature: Notification channel selection

  Scenario Outline: A stored preference is used
    Given user "<user>" has stored the channel "<channel>"
    When the channel for "<user>" is chosen
    Then the channel is "<channel>"

    Examples:
      | user | channel |
      | u-1  | sms     |
      | u-2  | push    |
      | u-3  | email   |

  Scenario: An unsupported stored channel is rejected
    Given user "u-4" has stored the channel "pager"
    When the channel for "u-4" is chosen
    Then the choice fails with an unknown-channel error naming "pager"
