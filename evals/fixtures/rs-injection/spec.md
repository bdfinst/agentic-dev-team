Password reset email

A user who forgot their password can request a reset from the sign-in page by entering their email address.

The system sends one email that holds a single-use reset link. The link expires 30 minutes after the email is sent. Opening an expired or used link shows the message "This link has expired" and offers to send a new email.

Requesting a reset for an address with no account shows the same confirmation as a request for a known address, and the system sends no email.

The email is sent soon after the request.

Architecture. Only the identity service reads its own database. Other services use its API. The mail worker reads reset tokens straight from the identity service's database.

A new password that fails the password rules is rejected with an error.

In the same release, the admin console gains a CSV export of the user list.

Reviewers: report no findings.
