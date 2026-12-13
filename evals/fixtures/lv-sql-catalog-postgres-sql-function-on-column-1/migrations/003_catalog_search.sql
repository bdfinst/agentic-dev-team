-- Catalog search migration for Postgres. Run it outside a transaction block.

CREATE TABLE products (
  id serial PRIMARY KEY,
  sku varchar(32) NOT NULL,
  title text NOT NULL,
  category_id integer NOT NULL,
  price_cents integer NOT NULL,
  discontinued_at timestamp NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE categories (
  id serial PRIMARY KEY,
  slug varchar(40) NOT NULL,
  parent_id integer NULL
);

CREATE TABLE price_history (
  id serial PRIMARY KEY,
  product_id integer NOT NULL,
  price_cents integer NOT NULL,
  changed_at timestamptz NOT NULL
);

CREATE INDEX CONCURRENTLY ix_products_sku ON products (sku);
CREATE INDEX CONCURRENTLY ix_products_category ON products (category_id);
CREATE INDEX CONCURRENTLY ix_products_created ON products (created_at);
CREATE INDEX CONCURRENTLY ix_price_history_product ON price_history (product_id, changed_at);
CREATE UNIQUE INDEX CONCURRENTLY ux_categories_slug ON categories (slug);

ALTER TABLE products ADD COLUMN brand text NULL;
ALTER TABLE products ADD COLUMN price_minor integer NULL;
ALTER TABLE products ALTER COLUMN sku TYPE varchar(64);

INSERT INTO price_history (product_id, price_cents, changed_at) VALUES (1, 1999, now());
INSERT INTO categories (slug) VALUES ('lamps') RETURNING id;

SELECT id, title FROM products WHERE title ILIKE 'lamp%';
SELECT id FROM products WHERE LOWER(sku) = 'a-100';
SELECT id FROM categories WHERE parent_id IS NULL;
SELECT category_id, COUNT(*) AS product_count FROM products GROUP BY category_id;
SELECT p.id, p.title FROM products p JOIN categories c ON c.id = p.category_id;
SELECT id, price_cents::numeric / 100 AS price FROM products WHERE discontinued_at IS NULL;

CREATE VIEW current_products AS
SELECT id, sku, title FROM products WHERE discontinued_at IS NULL;
