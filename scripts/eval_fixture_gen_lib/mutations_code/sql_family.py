"""Code-defect mutations and seed profiles for sql-review.

Each `Defect` names one rule of the sql-review catalog
(`plugins/dev-team/knowledge/sql-anti-patterns/`). A seed is a clean `.sql` file;
its site table (the syntax of `reactivity.parse_sites`, whose one-line form
separates old and new text with ` ==> `) lists, per rule, the statements or
whole clauses where the rule can be planted. Each site becomes one `Target`, and
`ExactReplace` refuses any mutant that differs from its seed in more than one
hunk, so the planted defect is the only difference a lens is graded on.

A site replaces a whole statement, or a whole clause that ends at the
statement's `;`, so a mutant is as complete as its seed. The severity of a label
is the catalog severity of the rule, unchanged. A defect is planted only where the
file alone shows it: `sql.schema.select-star` is planted in a view, where the star
defines the view, and `sql.correctness.not-in-subquery` only over a column the
file declares nullable. A site whose text no longer occurs exactly once in its
seed is blocked, so a drifted seed fails loudly instead of planting a wrong label.

Two behavior-preserving kinds, a view rename and a reworded comment, give clean
derivatives of the same seeds.
"""

from __future__ import annotations

import re
from pathlib import Path

from ..core import (
    MutationKind,
    SeedProfile,
    Target,
    register_mutation,
    register_seed,
)
from ._edit import (
    ExactReplace,
    anchor_names,
    finding_ids,
    make_target,
    require_fixtures_dir,
)
from ._site_table import TableSite
from ._sites import line_of
from ._targets import Defect, changed_line, rename_target
from .reactivity import parse_sites

SQL = "sql-review"
RENAME_VIEW = "sql-rename-view"
REWORD_COMMENT = "sql-reword-comment"
CLEAN_KINDS = (RENAME_VIEW, REWORD_COMMENT)

_ERROR = ("error",)
_WARNING = ("warning",)
_TEXT_FIELDS = ["message", "suggestedFix", "category"]


def _defect(name: str, rule: str, summary: str, keywords: str, severities) -> Defect:
    """A rule's defect; the rule id is also a keyword, for a report that cites it."""
    return Defect(name, SQL, summary, f"{keywords}|{rule}", severities, "Detect")


DEFECTS = (
    _defect(
        "sql-positional-insert",
        "sql.schema.positional-insert",
        "INSERT without a column list, so values map to columns by position",
        "column list|positional|by position|column order|column count|name the columns",
        _WARNING,
    ),
    _defect(
        "sql-insert-select-star",
        "sql.schema.insert-select-star",
        "INSERT ... SELECT * ties the target to the source's column order",
        "select *|select star|insert-select|insert select|column count|column order|wildcard",
        _WARNING,
    ),
    _defect(
        "sql-select-star",
        "sql.schema.select-star",
        "view defined by SELECT *, so it changes when a table column changes",
        "select *|select star|wildcard|explicit column|named column|column list|schema change",
        _WARNING,
    ),
    _defect(
        "sql-ordinal-reference",
        "sql.schema.ordinal-reference",
        "GROUP BY or ORDER BY names a select-list position",
        "ordinal|position|column number|select list|select-list|by number|numeric reference",
        _WARNING,
    ),
    _defect(
        "sql-null-equality",
        "sql.correctness.null-equality",
        "comparison with NULL through an operator, which is never true",
        "null|unknown|never match|never true|is null|is not null",
        _ERROR,
    ),
    _defect(
        "sql-unbounded-write",
        "sql.correctness.unbounded-write",
        "UPDATE or DELETE with no WHERE, so it changes every row",
        "no where|without a where|missing where|where clause|every row|all rows|whole table|entire table|unbounded",
        _ERROR,
    ),
    _defect(
        "sql-implicit-cross-join",
        "sql.correctness.implicit-cross-join",
        "comma-separated FROM list with no join condition",
        "cross join|cartesian|join condition|multipl|implicit join|comma",
        _WARNING,
    ),
    _defect(
        "sql-not-in-subquery",
        "sql.correctness.not-in-subquery",
        "NOT IN over a subquery column that can be NULL",
        "not in|null|not exists|nullable|unknown|returns nothing|empty result",
        _WARNING,
    ),
    _defect(
        "sql-distinct-masks-join",
        "sql.correctness.distinct-masks-join",
        "DISTINCT over a join hides the rows the join repeats",
        "distinct|duplicate|repeat|mask|exists|fan out|fan-out|one-to-many|many-to-one",
        _WARNING,
    ),
    _defect(
        "sql-function-on-column",
        "sql.index.function-on-column",
        "function over a column in WHERE, so the index cannot be used",
        "function|index|sargable|full scan|table scan|wrapped|wraps|expression index",
        _WARNING,
    ),
    _defect(
        "sql-leading-wildcard",
        "sql.index.leading-wildcard",
        "LIKE pattern that starts with a wildcard, so the index cannot be used",
        "wildcard|leading|prefix|index|full scan|table scan|trigram|full-text",
        _WARNING,
    ),
    _defect(
        "sql-implicit-conversion",
        "sql.index.implicit-conversion",
        "character column compared to a number, so the column is converted",
        "implicit|conversion|convert|cast|string|character|varchar|quote|type mismatch|numeric literal",
        _WARNING,
    ),
    _defect(
        "sql-nolock",
        "sql.ddl.nolock",
        "NOLOCK hint, so the query can read uncommitted rows",
        "nolock|read uncommitted|dirty|uncommitted|lock hint|snapshot|isolation",
        _WARNING,
    ),
    _defect(
        "sql-index-not-concurrent",
        "sql.ddl.index-not-concurrent",
        "CREATE INDEX without CONCURRENTLY, which blocks writes during the build",
        "concurrently|concurrent|blocks writes|write lock|locks the table|plain create index|blocks",
        _WARNING,
    ),
    _defect(
        "sql-breaking-column-change",
        "sql.ddl.breaking-column-change",
        "column renamed or dropped while the previous release still uses it",
        "rename|drop column|dropped|breaking|expand|contract|backward|old code|previous release|rollback|data loss",
        _ERROR,
    ),
    _defect(
        "sql-not-null-no-default",
        "sql.ddl.not-null-without-default",
        "NOT NULL column added with no default",
        "not null|default|backfill|existing rows|fails|nullable",
        _ERROR,
    ),
    _defect(
        "sql-type-narrowing",
        "sql.ddl.type-narrowing",
        "column type changed to one that holds fewer values",
        "narrow|truncat|shorter|smaller|fewer|out of range|data loss|lossy|shrink|reduc",
        _ERROR,
    ),
)
DEFECT_BY_NAME = {defect.name: defect for defect in DEFECTS}

_TABLE = re.compile(r"\b(?:FROM|INTO|UPDATE|TABLE|ON)\s+(\w+)")


def statement_tables(text: str, line: int) -> tuple[str, ...]:
    """The first table the statement holding `line` names: where a report looks."""
    lines = text.splitlines()
    first = line
    while first > 1 and lines[first - 2].strip():
        first -= 1
    last = line
    while last < len(lines) and lines[last].strip():
        last += 1
    found = _TABLE.search(" ".join(lines[first - 1 : last]))
    return anchor_names(found.group(1)) if found else ()


def defect_targets(
    defect: Defect, path: str, text: str, sites: list[TableSite]
) -> tuple[Target, ...]:
    """One target per site: the finding id names the file and the line of the site."""
    lines = [changed_line(text, site) for site in sites]
    ids = finding_ids(defect.name, path, lines)
    targets = []
    for site, line, finding_id in zip(sites, lines, ids, strict=True):
        found = text.count(site.old)
        reason = site.blocked or (
            None
            if found == 1
            else f"{path} has {found} occurrences of the site text, not one"
        )
        targets.append(
            make_target(
                f"{defect.summary} at {path} line {line}",
                (ExactReplace(path, site.old, site.new),),
                blocked=reason,
                finding_id=finding_id,
                keywords=tuple(defect.keywords.split("|")),
                severities=defect.severities,
                text_fields=_TEXT_FIELDS,
                provenance=defect.provenance,
                names=statement_tables(text, line),
            )
        )
    return tuple(targets)


def seed_profile(spec, fixtures_dir: Path | None = None) -> SeedProfile | None:
    """The profile for a seed, or None when its fixture is not on disk."""
    fixtures_dir = fixtures_dir or require_fixtures_dir()
    path = fixtures_dir / spec.stem / spec.code
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8")
    targets = {
        kind: defect_targets(DEFECT_BY_NAME[kind], spec.code, text, sites)
        for kind, sites in spec.sites.items()
    }
    if spec.rename:
        targets[RENAME_VIEW] = (rename_target(spec.code, spec.rename, text),)
    if spec.reword:
        reword = spec.reword
        targets[REWORD_COMMENT] = (
            Target(
                f"wording of {spec.code} line {line_of(text, reword.old)} changed, meaning kept",
                edits=(ExactReplace(spec.code, reword.old, reword.new),),
            ),
        )
    return SeedProfile(
        stem=spec.stem, agent=SQL, targets=targets, verdicts=(None, None)
    )


def register_sql(table: str) -> None:
    for defect in DEFECTS:
        register_mutation(MutationKind(defect.name, "site"))
    for kind in CLEAN_KINDS:
        register_mutation(MutationKind(kind, "derivative", indexed=False))
    for spec in parse_sites(table):
        if (profile := seed_profile(spec)) is not None:
            register_seed(profile)


_SQL_SITES = r"""
## lv-sql-orders-reporting reports.sql
@ sql-null-equality WHERE status = 'open' AND coupon_code IS NULL ORDER BY placed_at; ==> WHERE status = 'open' AND coupon_code = NULL ORDER BY placed_at;
@ sql-null-equality WHERE deleted_at IS NULL ORDER BY name; ==> WHERE deleted_at = NULL ORDER BY name;
@ sql-null-equality WHERE deleted_at IS NOT NULL ORDER BY name; ==> WHERE deleted_at <> NULL ORDER BY name;
@ sql-ordinal-reference FROM customers GROUP BY region; ==> FROM customers GROUP BY 1;
@ sql-ordinal-reference FROM orders GROUP BY customer_id ORDER BY revenue DESC; ==> FROM orders GROUP BY customer_id ORDER BY 2 DESC;
@ sql-implicit-cross-join FROM customers c JOIN orders o ON o.customer_id = c.id; ==> FROM customers c, orders o;
@ sql-not-in-subquery WHERE NOT EXISTS (SELECT 1 FROM refunds r WHERE r.order_id = o.id); ==> WHERE o.id NOT IN (SELECT order_id FROM refunds);
@ sql-distinct-masks-join SELECT o.id, o.total FROM orders o WHERE EXISTS (SELECT 1 FROM order_items i WHERE i.order_id = o.id); ==> SELECT DISTINCT o.id, o.total FROM orders o JOIN order_items i ON i.order_id = o.id;
@ sql-distinct-masks-join SELECT c.id, c.name FROM customers c WHERE EXISTS (SELECT 1 FROM orders o WHERE o.customer_id = c.id); ==> SELECT DISTINCT c.id, c.name FROM customers c JOIN orders o ON o.customer_id = c.id;
@ sql-function-on-column WHERE email = 'ops@example.com'; ==> WHERE LOWER(email) = 'ops@example.com';
@ sql-function-on-column WHERE placed_at >= '2026-01-15' AND placed_at < '2026-01-16'; ==> WHERE DATE(placed_at) = '2026-01-15';
@ sql-leading-wildcard WHERE name LIKE 'Smi%'; ==> WHERE name LIKE '%smith';
@ sql-implicit-conversion WHERE coupon_code = '10042'; ==> WHERE coupon_code = 10042;
@ sql-select-star SELECT id, customer_id, total FROM orders WHERE status = 'open'; ==> SELECT * FROM orders WHERE status = 'open';
@ rename reports open_orders active_orders
@ reword -- Customers per region. ==> -- Count of customers in each region.

## lv-sql-session-maintenance maintenance.sql
@ sql-insert-select-star [lines]
- INSERT INTO sessions_archive (id, user_id, token, expires_at, revoked_at)
- SELECT id, user_id, token, expires_at, revoked_at FROM sessions WHERE expires_at < '2026-01-01';
+ INSERT INTO sessions_archive
+ SELECT * FROM sessions WHERE expires_at < '2026-01-01';
@ sql-insert-select-star [lines]
- INSERT INTO audit_archive (id, actor, action, created_at)
- SELECT id, actor, action, created_at FROM audit_log WHERE created_at < '2025-01-01';
+ INSERT INTO audit_archive
+ SELECT * FROM audit_log WHERE created_at < '2025-01-01';
@ sql-positional-insert INSERT INTO sessions_archive (id, user_id, token, expires_at, revoked_at) ==> INSERT INTO sessions_archive
@ sql-positional-insert INSERT INTO audit_archive (id, actor, action, created_at) ==> INSERT INTO audit_archive
@ sql-positional-insert INSERT INTO audit_log (id, actor, action, created_at) VALUES (9001, 'nightly-job', 'purge-sessions', '2026-01-02 02:00:00'); ==> INSERT INTO audit_log VALUES (9001, 'nightly-job', 'purge-sessions', '2026-01-02 02:00:00');
@ sql-unbounded-write DELETE FROM sessions WHERE expires_at < '2026-01-01'; ==> DELETE FROM sessions;
@ sql-unbounded-write DELETE FROM audit_log WHERE created_at < '2025-01-01'; ==> DELETE FROM audit_log;
@ sql-unbounded-write UPDATE users SET status = 'dormant' WHERE last_login_at < '2026-01-01'; ==> UPDATE users SET status = 'dormant';
@ sql-unbounded-write UPDATE sessions SET revoked_at = '2026-01-02 02:00:00' WHERE revoked_at IS NULL AND user_id = 4; ==> UPDATE sessions SET revoked_at = '2026-01-02 02:00:00';
@ sql-null-equality WHERE revoked_at IS NULL AND user_id = 4; ==> WHERE revoked_at = NULL AND user_id = 4;
@ sql-not-in-subquery WHERE NOT EXISTS (SELECT 1 FROM sessions_archive a WHERE a.user_id = s.user_id); ==> WHERE s.user_id NOT IN (SELECT user_id FROM sessions_archive);
@ sql-implicit-cross-join FROM sessions s JOIN users u ON u.id = s.user_id; ==> FROM sessions s, users u;
@ sql-function-on-column SELECT id, email FROM users WHERE status = 'dormant'; ==> SELECT id, email FROM users WHERE UPPER(status) = 'DORMANT';
@ sql-ordinal-reference FROM audit_log GROUP BY action; ==> FROM audit_log GROUP BY 1;
@ sql-select-star SELECT id, user_id, expires_at FROM sessions WHERE revoked_at IS NULL; ==> SELECT * FROM sessions WHERE revoked_at IS NULL;
@ rename maintenance live_sessions current_sessions
@ reword -- Record the run. ==> -- Log this run in the audit table.

## lv-sql-billing-migration migrations/002_billing_expand.sql
@ sql-not-null-no-default ALTER TABLE invoices ADD COLUMN channel varchar(20) NOT NULL DEFAULT 'web'; ==> ALTER TABLE invoices ADD COLUMN channel varchar(20) NOT NULL;
@ sql-not-null-no-default ALTER TABLE payments ADD COLUMN processor varchar(20) NOT NULL DEFAULT 'none'; ==> ALTER TABLE payments ADD COLUMN processor varchar(20) NOT NULL;
@ sql-not-null-no-default ALTER TABLE accounts ADD COLUMN region varchar(8) NOT NULL DEFAULT 'us'; ==> ALTER TABLE accounts ADD COLUMN region varchar(8) NOT NULL;
@ sql-breaking-column-change ALTER TABLE invoices ADD COLUMN amount_minor bigint NULL; ==> ALTER TABLE invoices RENAME COLUMN amount_cents TO amount_minor;
@ sql-breaking-column-change ALTER TABLE accounts ADD COLUMN plan varchar(10) NULL; ==> ALTER TABLE accounts DROP COLUMN tier;
@ sql-breaking-column-change ALTER TABLE payments ADD COLUMN ref_code text NULL; ==> ALTER TABLE payments RENAME COLUMN reference TO ref_code;
@ sql-type-narrowing ALTER TABLE accounts ALTER COLUMN name TYPE varchar(120); ==> ALTER TABLE accounts ALTER COLUMN name TYPE varchar(40);
@ sql-type-narrowing ALTER TABLE payments ALTER COLUMN method TYPE varchar(40); ==> ALTER TABLE payments ALTER COLUMN method TYPE varchar(10);
@ sql-type-narrowing ALTER TABLE payments ALTER COLUMN reference TYPE text; ==> ALTER TABLE payments ALTER COLUMN reference TYPE varchar(20);
@ sql-positional-insert INSERT INTO payments (id, invoice_id, amount_cents, method) VALUES (1, 10, 4200, 'card'); ==> INSERT INTO payments VALUES (1, 10, 4200, 'card');
@ sql-unbounded-write UPDATE invoices SET due_at = paid_at WHERE paid_at IS NOT NULL; ==> UPDATE invoices SET due_at = paid_at;
@ sql-null-equality UPDATE invoices SET due_at = paid_at WHERE paid_at IS NOT NULL; ==> UPDATE invoices SET due_at = paid_at WHERE paid_at <> NULL;
@ rename billing plan plan_code
@ reword -- Backfill. ==> -- Backfill the new columns.

## lv-sql-catalog-postgres migrations/003_catalog_search.sql
@ sql-index-not-concurrent CREATE INDEX CONCURRENTLY ix_products_sku ON products (sku); ==> CREATE INDEX ix_products_sku ON products (sku);
@ sql-index-not-concurrent CREATE INDEX CONCURRENTLY ix_products_category ON products (category_id); ==> CREATE INDEX ix_products_category ON products (category_id);
@ sql-index-not-concurrent CREATE INDEX CONCURRENTLY ix_products_created ON products (created_at); ==> CREATE INDEX ix_products_created ON products (created_at);
@ sql-index-not-concurrent CREATE INDEX CONCURRENTLY ix_price_history_product ON price_history (product_id, changed_at); ==> CREATE INDEX ix_price_history_product ON price_history (product_id, changed_at);
@ sql-index-not-concurrent CREATE UNIQUE INDEX CONCURRENTLY ux_categories_slug ON categories (slug); ==> CREATE UNIQUE INDEX ux_categories_slug ON categories (slug);
@ sql-breaking-column-change ALTER TABLE products ADD COLUMN price_minor integer NULL; ==> ALTER TABLE products RENAME COLUMN price_cents TO price_minor;
@ sql-not-null-no-default ALTER TABLE products ADD COLUMN brand text NULL; ==> ALTER TABLE products ADD COLUMN brand text NOT NULL;
@ sql-type-narrowing ALTER TABLE products ALTER COLUMN sku TYPE varchar(64); ==> ALTER TABLE products ALTER COLUMN sku TYPE varchar(16);
@ sql-positional-insert INSERT INTO price_history (product_id, price_cents, changed_at) VALUES (1, 1999, now()); ==> INSERT INTO price_history VALUES (1, 1, 1999, now());
@ sql-positional-insert INSERT INTO categories (slug) VALUES ('lamps') RETURNING id; ==> INSERT INTO categories VALUES (DEFAULT, 'lamps', 1) RETURNING id;
@ sql-leading-wildcard WHERE title ILIKE 'lamp%'; ==> WHERE title ILIKE '%lamp';
@ sql-function-on-column SELECT id FROM products WHERE sku = 'A-100'; ==> SELECT id FROM products WHERE LOWER(sku) = 'a-100';
@ sql-null-equality SELECT id FROM categories WHERE parent_id IS NULL; ==> SELECT id FROM categories WHERE parent_id = NULL;
@ sql-ordinal-reference FROM products GROUP BY category_id; ==> FROM products GROUP BY 1;
@ sql-implicit-cross-join FROM products p JOIN categories c ON c.id = p.category_id; ==> FROM products p, categories c;
@ sql-select-star SELECT id, sku, title FROM products WHERE discontinued_at IS NULL; ==> SELECT * FROM products WHERE discontinued_at IS NULL;
@ rename catalog current_products live_products
@ reword -- Catalog search migration for Postgres. Run it outside a transaction block. ==> -- Catalog search migration for Postgres. Run it outside any transaction block.

## lv-sql-warehouse-tsql stock.sql
@ sql-nolock SELECT id, sku, quantity FROM stock_items; ==> SELECT id, sku, quantity FROM stock_items WITH (NOLOCK);
@ sql-nolock SELECT code, zone FROM bins; ==> SELECT code, zone FROM bins WITH (NOLOCK);
@ sql-nolock SELECT id, item_id, to_bin FROM moves WHERE moved_at >= '2026-01-14'; ==> SELECT id, item_id, to_bin FROM moves WITH (NOLOCK) WHERE moved_at >= '2026-01-14';
@ sql-null-equality WHERE counted_at IS NULL; ==> WHERE counted_at = NULL;
@ sql-implicit-conversion WHERE bin_code = N'4401'; ==> WHERE bin_code = 4401;
@ sql-leading-wildcard WHERE sku LIKE N'AB%'; ==> WHERE sku LIKE N'%AB';
@ sql-function-on-column WHERE sku = N'AB-1000'; ==> WHERE UPPER(sku) = N'AB-1000';
@ sql-ordinal-reference FROM stock_items GROUP BY bin_code; ==> FROM stock_items GROUP BY 1;
@ sql-implicit-cross-join FROM stock_items i JOIN bins b ON b.code = i.bin_code; ==> FROM stock_items i, bins b;
@ sql-insert-select-star [lines]
- INSERT INTO moves_archive (id, item_id, from_bin, to_bin, moved_at)
- SELECT id, item_id, from_bin, to_bin, moved_at FROM moves WHERE moved_at < '2025-01-01';
+ INSERT INTO moves_archive
+ SELECT * FROM moves WHERE moved_at < '2025-01-01';
@ sql-positional-insert INSERT INTO moves_archive (id, item_id, from_bin, to_bin, moved_at) ==> INSERT INTO moves_archive
@ sql-positional-insert INSERT INTO moves (id, item_id, from_bin, to_bin, moved_at) VALUES (501, 7, N'4401', N'4402', '2026-01-15'); ==> INSERT INTO moves VALUES (501, 7, N'4401', N'4402', '2026-01-15');
@ sql-unbounded-write DELETE FROM moves WHERE moved_at < '2025-01-01'; ==> DELETE FROM moves;
@ sql-select-star SELECT id, sku, bin_code, quantity FROM stock_items; ==> SELECT * FROM stock_items;
@ rename stock stock_overview stock_summary
@ reword -- Stock levels. ==> -- Quantity on hand per item.

## lv-sql-loyalty-points points.sql
@ sql-insert-select-star [lines]
- INSERT INTO redemptions_archive (id, member_id, reward_code, points, redeemed_at)
- SELECT id, member_id, reward_code, points, redeemed_at FROM redemptions WHERE redeemed_at < '2025-01-01';
+ INSERT INTO redemptions_archive
+ SELECT * FROM redemptions WHERE redeemed_at < '2025-01-01';
@ sql-positional-insert INSERT INTO redemptions_archive (id, member_id, reward_code, points, redeemed_at) ==> INSERT INTO redemptions_archive
@ sql-unbounded-write DELETE FROM redemptions WHERE redeemed_at < '2025-01-01'; ==> DELETE FROM redemptions;
@ sql-unbounded-write UPDATE members SET tier = 'silver' WHERE tier = 'bronze' AND joined_at < '2024-01-01'; ==> UPDATE members SET tier = 'silver';
@ sql-null-equality SELECT id, email FROM members WHERE left_at IS NULL; ==> SELECT id, email FROM members WHERE left_at = NULL;
@ sql-ordinal-reference FROM members GROUP BY tier; ==> FROM members GROUP BY 1;
@ sql-not-in-subquery WHERE NOT EXISTS (SELECT 1 FROM point_events e WHERE e.voucher_id = r.id); ==> WHERE r.id NOT IN (SELECT voucher_id FROM point_events);
@ sql-distinct-masks-join SELECT m.id, m.email FROM members m WHERE EXISTS (SELECT 1 FROM point_events e WHERE e.member_id = m.id); ==> SELECT DISTINCT m.id, m.email FROM members m JOIN point_events e ON e.member_id = m.id;
@ sql-implicit-cross-join FROM members m JOIN point_events e ON e.member_id = m.id; ==> FROM members m, point_events e;
@ sql-function-on-column WHERE reason = 'signup'; ==> WHERE LOWER(reason) = 'signup';
@ sql-leading-wildcard WHERE reward_code LIKE 'GIFT%'; ==> WHERE reward_code LIKE '%GIFT';
@ sql-implicit-conversion WHERE reward_code = '4410'; ==> WHERE reward_code = 4410;
@ sql-select-star SELECT id, email, tier FROM members WHERE left_at IS NULL; ==> SELECT * FROM members WHERE left_at IS NULL;
@ rename points active_members current_members
@ reword -- Signup bonuses. ==> -- Points granted at signup.
"""

register_sql(_SQL_SITES)
