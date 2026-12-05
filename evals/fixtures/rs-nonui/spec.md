Nightly order export to the data warehouse

Problem. The analytics team loads order data into the data warehouse by hand each week. Queries run on data that is up to seven days old.

Scope. A scheduled job copies the previous day's orders to the data warehouse. It does not change how orders are stored, and it does not read customer payment data.

Behavior.

1. The job starts at 01:00 UTC each day and exports every order created from 00:00:00 to 23:59:59 UTC of the previous day.
2. The job writes one file per day to the warehouse's landing bucket. The file name is `orders-YYYY-MM-DD.csv`, with the day's date. Each row holds the order number, the creation time in UTC, the status, and the total in cents.
3. The job finishes within 30 minutes for a day of up to 200,000 orders.
4. When a file for the date already exists, the job replaces it, so a re-run produces the same file.
5. When a run fails, the scheduler retries it up to 3 times, 10 minutes apart. After the third failure, the scheduler marks the day as not exported.

Architecture. The job reads orders through the order service's read-only replica and writes only to the landing bucket. No other service calls the job.
