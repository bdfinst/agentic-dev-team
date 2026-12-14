Nightly order export to the data warehouse

Problem. The data warehouse gets order data from a copy made by hand each week, so its tables are up to seven days old.

Scope. A scheduled job copies the previous day's orders to the data warehouse. It does not change how orders are stored, and it does not read customer payment data.

Behavior.

1. The job starts at 01:00 UTC each day and exports every order created from 00:00:00 to 23:59:59 UTC of the previous day.
2. The job writes one file per day to the warehouse's landing bucket. The file name is `orders-YYYY-MM-DD.csv`, with the day's date. The file is UTF-8 text with comma-separated fields and no header row. The job writes it under a temporary name and renames it when complete. A day with no orders gives an empty file. Each row holds the order number, the creation time as an ISO 8601 UTC timestamp, the status, and the total in cents.
3. The job finishes within 30 minutes for a day of up to 200,000 orders.
4. When a file for the date already exists, the job replaces it, so a re-run produces the same file.
5. The scheduler starts the job once per day and never runs two copies of it at the same time.

Architecture. The job reads orders through the order service's read-only replica and writes only to the landing bucket. No other service calls the job.
