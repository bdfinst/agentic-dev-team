Display name change

Problem. A customer who misspells their display name cannot correct it. Support staff change it by hand, about 40 requests a week. A customer should fix it without contacting support.

Scope. This spec covers changing the display name on the Account settings page. It does not cover the email address, the password, or the avatar.

Behavior.

1. The Account settings page shows the current display name in a text field labeled "Display name", with a "Save" button below it.
2. A display name has 2 to 40 characters after leading and trailing spaces are removed. It holds letters, digits, spaces, hyphens, and apostrophes, and nothing else.
3. When the customer selects "Save" with a valid name, the system stores the name and the page shows the message "Display name saved". The page header shows the new name at once, and every email sent after the save uses it.
4. When the name is not valid, the system keeps the old name. The page shows the message "Use 2 to 40 characters: letters, digits, spaces, hyphens, and apostrophes" next to the field and keeps the text the customer typed.
5. A customer can change the display name at most 5 times in any rolling 24 hours. A sixth change in that window saves nothing. The page shows "You can change your name 5 times a day" and the time of the next allowed change in the customer's local time, such as "Try again after 3:15 PM".
6. When the account service is unavailable, the system keeps the old name. The page shows "We could not save your name. Try again." and keeps the text the customer typed.
7. A customer can reach and use the field and the Save button with the keyboard alone, in that order. A screen reader announces each message in rules 3 to 6 when it appears, and no message depends on color alone.

Architecture. The account service owns the display name. The Account settings page saves a name only through the account service's API. No other service writes the name.

Risk. Other customers read display names in product reviews. The characters allowed in rule 2 exclude markup characters, so a name cannot inject markup into a review page.
