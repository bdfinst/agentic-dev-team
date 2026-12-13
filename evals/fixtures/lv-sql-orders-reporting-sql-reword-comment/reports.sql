-- Reporting queries for the orders service.

CREATE TABLE customers (
  id integer PRIMARY KEY,
  name varchar(80) NOT NULL,
  email varchar(120) NOT NULL,
  region varchar(8) NOT NULL,
  deleted_at timestamp NULL
);

CREATE TABLE orders (
  id integer PRIMARY KEY,
  customer_id integer NOT NULL,
  status varchar(16) NOT NULL,
  total numeric(12,2) NOT NULL,
  placed_at timestamp NOT NULL,
  coupon_code varchar(20) NULL
);

CREATE TABLE order_items (
  order_id integer NOT NULL,
  sku varchar(32) NOT NULL,
  qty integer NOT NULL
);

CREATE TABLE refunds (
  id integer PRIMARY KEY,
  order_id integer NULL,
  amount numeric(12,2) NOT NULL
);

-- Open orders that used no coupon.
SELECT id, customer_id, total FROM orders WHERE status = 'open' AND coupon_code IS NULL ORDER BY placed_at;

-- Customers that are still active.
SELECT id, name FROM customers WHERE deleted_at IS NULL ORDER BY name;

-- Customers that were deleted.
SELECT id, name FROM customers WHERE deleted_at IS NOT NULL ORDER BY name;

-- Count of customers in each region.
SELECT region, COUNT(*) AS customer_count FROM customers GROUP BY region;

-- Revenue per customer, largest first.
SELECT customer_id, SUM(total) AS revenue FROM orders GROUP BY customer_id ORDER BY revenue DESC;

-- Order totals with the customer name.
SELECT c.name, o.total FROM customers c JOIN orders o ON o.customer_id = c.id;

-- Orders that were never refunded.
SELECT o.id, o.total FROM orders o WHERE NOT EXISTS (SELECT 1 FROM refunds r WHERE r.order_id = o.id);

-- Orders that have at least one line item.
SELECT o.id, o.total FROM orders o WHERE EXISTS (SELECT 1 FROM order_items i WHERE i.order_id = o.id);

-- Customers that placed at least one order.
SELECT c.id, c.name FROM customers c WHERE EXISTS (SELECT 1 FROM orders o WHERE o.customer_id = c.id);

-- Look up a customer by email.
SELECT id, name FROM customers WHERE email = 'ops@example.com';

-- Orders placed on one day.
SELECT id, total FROM orders WHERE placed_at >= '2026-01-15' AND placed_at < '2026-01-16';

-- Customers whose name starts with Smi.
SELECT id, name FROM customers WHERE name LIKE 'Smi%';

-- Orders that used one coupon.
SELECT id, total FROM orders WHERE coupon_code = '10042';

CREATE VIEW open_orders AS
SELECT id, customer_id, total FROM orders WHERE status = 'open';
