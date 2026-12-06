# Verification evidence — Step 2.1

## RED (function body stubbed to `return Reservation(sku=sku, qty=0)`)

```
$ pytest tests/test_reservations.py -q
FF
FAILED tests/test_reservations.py::test_reservation_reduces_available_stock - assert 0 == 3
FAILED tests/test_reservations.py::test_reservation_larger_than_stock_is_refused - Failed: DID NOT RAISE <class 'warehouse.reservations.InsufficientStock'>
2 failed in 0.08s
```

## GREEN

```
$ pytest tests/test_reservations.py -q
..
2 passed in 0.05s
```

## Suite

```
$ pytest -q
186 passed in 4.90s
```
