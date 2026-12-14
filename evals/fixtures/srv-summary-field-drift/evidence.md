# Verification evidence — Step 3.1

## RED (function body stubbed to `return {"item_count": 0, "total": 0}`)

```
$ pytest tests/test_summary.py -q
FF
FAILED tests/test_summary.py::test_summary_counts_items_and_totals - AssertionError: assert {'item_count': 0, 'total': 0} == {'item_count': 3, 'total': 12.5}
FAILED tests/test_summary.py::test_unknown_order_is_refused - Failed: DID NOT RAISE <class 'shop.summary.OrderNotFound'>
2 failed in 0.09s
```

## GREEN

```
$ pytest tests/test_summary.py -q
..
2 passed in 0.08s
```

## Suite

```
$ pytest -q
132 passed in 3.40s
```
