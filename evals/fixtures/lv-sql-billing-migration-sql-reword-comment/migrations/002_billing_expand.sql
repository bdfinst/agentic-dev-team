-- Billing schema migration, expand phase. Old code keeps working.

CREATE TABLE invoices (
  id integer PRIMARY KEY,
  account_id integer NOT NULL,
  amount_cents bigint NOT NULL,
  currency varchar(3) NOT NULL,
  memo text NULL,
  paid_at timestamp NULL
);

CREATE TABLE payments (
  id integer PRIMARY KEY,
  invoice_id integer NOT NULL,
  amount_cents bigint NOT NULL,
  method varchar(20) NOT NULL,
  reference varchar(100) NULL
);

CREATE TABLE accounts (
  id integer PRIMARY KEY,
  name varchar(80) NOT NULL,
  tier varchar(10) NOT NULL,
  seats bigint NOT NULL
);

-- New columns.
ALTER TABLE invoices ADD COLUMN due_at timestamp NULL;
ALTER TABLE invoices ADD COLUMN channel varchar(20) NOT NULL DEFAULT 'web';
ALTER TABLE payments ADD COLUMN settled_at timestamp NULL;
ALTER TABLE payments ADD COLUMN processor varchar(20) NOT NULL DEFAULT 'none';
ALTER TABLE accounts ADD COLUMN billing_email varchar(120) NULL;
ALTER TABLE accounts ADD COLUMN region varchar(8) NOT NULL DEFAULT 'us';

-- Columns that move to the new names, added beside the old ones.
ALTER TABLE invoices ADD COLUMN amount_minor bigint NULL;
ALTER TABLE accounts ADD COLUMN plan varchar(10) NULL;
ALTER TABLE payments ADD COLUMN ref_code text NULL;

-- Wider columns.
ALTER TABLE accounts ALTER COLUMN name TYPE varchar(120);
ALTER TABLE payments ALTER COLUMN method TYPE varchar(40);
ALTER TABLE payments ALTER COLUMN reference TYPE text;

-- Backfill the new columns.
UPDATE invoices SET due_at = paid_at WHERE paid_at IS NOT NULL;
INSERT INTO payments (id, invoice_id, amount_cents, method) VALUES (1, 10, 4200, 'card');
