# Plan: Cache catalog lookups on the product page

**Created**: 2026-11-27
**Branch**: feat/catalog-cache
**Status**: draft
**Gherkin persistence**: plan-file-only

## Goal

The product page's catalog lookup has a p95 of 2.4 seconds, and the page's
bounce rate is 11 points higher than the site average for visits slower than
2 seconds. 61% of lookups in the last 7 days repeated a SKU already looked up
in the previous 5 minutes. Serve repeated lookups from a short-lived cache so
the p95 drops below 800 milliseconds.

Alternative considered: a CDN edge cache. Rejected because the lookup returns
per-customer prices, which an edge cache cannot key without leaking prices
between customers. The existing `TtlCache` in `common/cache.py` is reused
instead of a new library.

## Acceptance Criteria

- [ ] AC1: A lookup for a SKU and customer group already looked up within the last 300 seconds is served from the cache and does not call the catalog database.
- [ ] AC2: A lookup after 300 seconds, or for a different customer group, calls the catalog database and refreshes the cache entry.
- [ ] AC3: When a SKU's price or stock changes, its cache entries are dropped within 5 seconds.
- [ ] AC4: The cache is used only when the `catalog_cache` flag is on for the site; with the flag off, every lookup calls the catalog database.
- [ ] AC5: The order confirmation page shows a "Rate your delivery" banner.

## Out of scope

- Caching search results and category pages (a separate request, not yet prioritized).
- Changing the lookup response shape.

## Slices

### Slice 1: Cache lookups behind a flag

**Depends-on:** none
**Files:** `catalog/lookup.py`, `tests/catalog/test_lookup_cache.py`

**Behavior:**

```gherkin
Feature: Catalog lookup cache

  Scenario: Repeated lookup is served from the cache
    # Still passes if: the cache TTL is 600 seconds
    Given site "shop-1" has the catalog cache on
    And SKU "MUG-01" for group "retail" was looked up 100 seconds ago
    When "MUG-01" for group "retail" is looked up
    Then the catalog database is not called

  Scenario: Another customer group misses the cache
    # Still passes if: the cache key lists the group before the SKU
    Given site "shop-1" has the catalog cache on
    And SKU "MUG-01" for group "retail" was looked up 100 seconds ago
    When "MUG-01" for group "wholesale" is looked up
    Then the catalog database is called once

  Scenario: Price change drops the entry
    # Still passes if: the invalidation is logged
    Given site "shop-1" has the catalog cache on
    And SKU "MUG-01" for group "retail" is cached
    When the price of "MUG-01" changes
    Then the next lookup of "MUG-01" for group "retail" calls the catalog database

  Scenario: Flag off keeps today's behavior
    # Still passes if: the cold lookup is slower than 2 seconds
    Given site "shop-2" has the catalog cache off
    And SKU "MUG-01" for group "retail" was looked up 10 seconds ago
    When "MUG-01" for group "retail" is looked up
    Then the catalog database is called once
```

**Steps:**

#### Step 1.1: Cache lookups and drop entries on change

**Complexity**: standard
**IMPLEMENT**: In `lookup`, wrap the database call in `TtlCache.get_or_load` keyed by SKU and customer group, with a 300-second TTL, when the flag is on; subscribe to the existing `price_changed` and `stock_changed` events to drop a SKU's entries
**TEST**: Fake database and fake clock; assert call counts for a repeat at 100 seconds, a repeat at 301 seconds, another group, a price-change event, and flag off
**REFACTOR**: Name the key builder `cache_key(sku, group)`
**Files**: `catalog/lookup.py`, `tests/catalog/test_lookup_cache.py`
**Covers**: AC1, AC2, AC3, AC4
**Commit**: `feat(catalog): cache repeated lookups behind a flag`

### Slice 2: Delivery-rating banner on the order confirmation page

**Depends-on:** none
**Files:** `orders/confirmation_banner.py`, `tests/orders/test_confirmation_banner.py`

**Behavior:**

```gherkin
Feature: Order confirmation banner

  Scenario: Banner shown after an order
    # Still passes if: the banner is dismissed with a cookie
    Given a customer who has just placed an order
    When the order confirmation page opens
    Then the page shows a "Rate your delivery" banner
```

**Steps:**

#### Step 2.1: Delivery-rating banner

**Complexity**: standard
**IMPLEMENT**: Add the "Rate your delivery" banner to the order confirmation page in `orders/confirmation_banner.py`
**TEST**: Render the confirmation page and assert the banner text appears once
**REFACTOR**: Move the banner text into a constant
**Files**: `orders/confirmation_banner.py`, `tests/orders/test_confirmation_banner.py`
**Covers**: AC5
**Commit**: `feat(orders): add a delivery-rating banner`

## Parallelization

| Wave | Slices (parallel) |
|------|-------------------|
| 1 | 1, 2 |

## Rollout and rollback

Enable the flag for one site for a week, then all sites. Rollback is turning
the flag off; no schema or response change ships.

## Risks & Open Questions

- A cache entry can be up to 5 seconds stale after a price change; checkout re-reads the price from the database, so a customer is never charged a stale price.
