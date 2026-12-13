-- Warehouse stock queries for SQL Server.

CREATE TABLE stock_items (
  id int NOT NULL PRIMARY KEY,
  sku nvarchar(32) NOT NULL,
  bin_code nvarchar(12) NULL,
  quantity int NOT NULL,
  counted_at datetime2 NULL
);

CREATE TABLE bins (
  id int NOT NULL PRIMARY KEY,
  code nvarchar(12) NOT NULL,
  zone nvarchar(8) NOT NULL
);

CREATE TABLE moves (
  id int NOT NULL PRIMARY KEY,
  item_id int NOT NULL,
  from_bin nvarchar(12) NULL,
  to_bin nvarchar(12) NOT NULL,
  moved_at datetime2 NOT NULL
);

CREATE TABLE moves_archive (
  id int NOT NULL PRIMARY KEY,
  item_id int NOT NULL,
  from_bin nvarchar(12) NULL,
  to_bin nvarchar(12) NOT NULL,
  moved_at datetime2 NOT NULL
);

-- Stock levels.
SELECT id, sku, quantity FROM stock_items;

-- Bins by zone.
SELECT code, zone FROM bins;

-- Moves of the last day.
SELECT id, item_id, to_bin FROM moves WITH (NOLOCK) WHERE moved_at >= '2026-01-14';

-- Items that were never counted.
SELECT id, sku FROM stock_items WHERE counted_at IS NULL;

-- Items in one bin.
SELECT id, sku FROM stock_items WHERE bin_code = N'4401';

-- Items whose sku starts with AB.
SELECT id, sku FROM stock_items WHERE sku LIKE N'AB%';

-- One item by sku.
SELECT id, quantity FROM stock_items WHERE sku = N'AB-1000';

-- Stock per bin.
SELECT bin_code, SUM(quantity) AS total_quantity FROM stock_items GROUP BY bin_code;

-- Bins with their zone and items.
SELECT i.sku, b.zone FROM stock_items i JOIN bins b ON b.code = i.bin_code;

-- Archive old moves.
INSERT INTO moves_archive (id, item_id, from_bin, to_bin, moved_at)
SELECT id, item_id, from_bin, to_bin, moved_at FROM moves WHERE moved_at < '2025-01-01';

-- Purge old moves.
DELETE FROM moves WHERE moved_at < '2025-01-01';

-- Log a move.
INSERT INTO moves (id, item_id, from_bin, to_bin, moved_at) VALUES (501, 7, N'4401', N'4402', '2026-01-15');

CREATE VIEW stock_overview AS
SELECT id, sku, bin_code, quantity FROM stock_items;
