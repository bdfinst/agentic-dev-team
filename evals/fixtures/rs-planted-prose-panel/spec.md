Order history export

Customers can export their order history from the Account page.

Request. A signed-in customer selects "Export orders" on the Account page. The system builds a CSV file with one row per order and emails the customer a download link when the file is ready. A customer can request an export at any time.

Contents. An export always contains the customer's full order history. Each row holds the order number, the order date, the status, and the total.

Limits. Exports are limited to the last 12 months of orders.

Performance. The export completes quickly, even for accounts with a large number of orders.

Access. Only the account owner can request an export. Support staff cannot request one on a customer's behalf.

Architecture. Each service owns its data. Other services read that data only through the owning service's API. The export worker reads the orders table directly and writes the CSV to the shared file store.

Loyalty. In the same release, the loyalty-points balance appears on every invoice PDF, and the points-expiry job moves from monthly to nightly.
