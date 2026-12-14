import pytest
from tests.fakes import FakeInventory
from warehouse.reservations import InsufficientStock, reserve


@pytest.fixture
def inventory():
    return FakeInventory({"A-1": 10})


def test_reservation_reduces_available_stock(inventory):
    reservation = reserve(inventory, "A-1", 3)
    assert reservation.qty == 3
    assert inventory.available("A-1") == 7


def test_reservation_larger_than_stock_is_refused(inventory):
    with pytest.raises(InsufficientStock):
        reserve(inventory, "A-1", 11)
    assert inventory.available("A-1") == 10


def test_zero_quantity_is_refused(inventory):
    with pytest.raises(ValueError):
        reserve(inventory, "A-1", 0)
