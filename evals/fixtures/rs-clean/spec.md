Display name change

Problem. A customer who misspells their display name cannot correct it. Support staff change it by hand, about 40 requests a week. A customer should fix it without contacting support.

Scope. This spec covers changing the display name on the Account settings page. It does not cover the email address, the password, or the avatar.

Behavior.

1. The Account settings page shows the current display name in a text field labeled "Display name", with a "Save" button below it. The page loads with the field holding the saved name.
2. A display name has 2 to 40 characters after leading and trailing spaces are removed. It holds the ASCII letters a to z and A to Z, the digits 0 to 9, spaces, hyphens, and apostrophes, and nothing else. The system stores the trimmed name. Two customers can hold the same display name.
3. When the customer selects "Save" with a valid name, the system stores the name and the page shows the message "Display name saved" until the customer edits the field or leaves the page. The page header on every page shows the new name at once, and every email sent after the save request completes uses it. Saving the name the customer already has counts as a valid save.
4. When the name is not valid, the system keeps the old name. The page shows the message "Use 2 to 40 characters: letters, digits, spaces, hyphens, and apostrophes" next to the field and keeps the text the customer typed. The account service checks the name; the page sends every Save to it.
5. A customer can change the display name at most 5 times in any rolling 24 hours. Only a Save that the account service accepts counts as a change. The window for a Save starts 24 hours before that Save. A sixth change in that window saves nothing. The page shows "You can change your name 5 times a day" and the time of the next allowed change, such as "Try again after 3:15 PM". The time is the moment the oldest of the 5 counted changes leaves the window, shown in the time zone of the customer's browser. The page keeps the text the customer typed. The account service enforces this limit.
6. When the account service is unavailable, the system keeps the old name. The page shows "We could not save your name. Try again." and keeps the text the customer typed. A Save counts as unavailable when the account service does not answer within 5 seconds or answers with a server error. A failed Save does not count toward the limit in rule 5.
7. A customer can reach and use the field and the Save button with the keyboard alone, in that order. Each message in rules 3 to 6 appears in a region that a screen reader announces when the text appears, and no message depends on color alone. When rules 4 and 5 or rules 4 and 6 apply to one Save, the page shows the message of the lower-numbered rule only.

Architecture. The account service owns the display name. The Account settings page saves a name only through the account service's API. No other service writes the name.

Risk. Other customers read display names in product reviews. The characters allowed in rule 2 exclude markup characters, so a name cannot inject markup into a review page.
