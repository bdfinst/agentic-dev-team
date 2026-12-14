# Saved-search alerts

## Problem

Shoppers must re-run a saved search to find out whether new listings match it.

## Requirements

1. A shopper turns on an alert for a saved search with the bell icon beside the search name in the saved-search list.
2. When a new listing matches an alerted search, the shopper is notified in a timely manner.
3. A shopper has at most 5 alerts.
4. Each alert sends one email per matching listing, the moment the listing is published.
5. Matching listings reach the shopper in one daily digest at 08:00 shopper local time.
6. The redesigned listing photo gallery ships in the same change.

## Architecture

The alert matcher runs inside the listings service. It loads each shopper's alert settings with `ProfileStore.load(shopper_id)` and records the time of the last notification with `ProfileStore.save(shopper_id, profile)`. It selects matching listings with `matching_listings` in `src/listing_matcher.py`.
