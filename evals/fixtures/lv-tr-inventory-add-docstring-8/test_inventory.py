import pytest
from inventory import LOW_STOCK_THRESHOLD, Inventory


@pytest.fixture
def inventory():
    stock = Inventory()
    stock.receive("bolt", 40)
    stock.receive("nut", 10)
    return stock


def test_received_stock_is_available(inventory):
    assert inventory.available("bolt") == 40


def test_an_unknown_sku_has_no_availability():
    assert Inventory().available("washer") == 0


def test_receiving_again_adds_to_the_existing_stock(inventory):
    inventory.receive("bolt", 10)
    assert inventory.available("bolt") == 50


def test_reserving_reduces_availability(inventory):
    inventory.reserve("bolt", 15)
    assert inventory.available("bolt") == 25


def test_reserving_exactly_the_available_stock_is_allowed(inventory):
    inventory.reserve("nut", 10)
    assert inventory.available("nut") == 0


def test_releasing_a_reservation_restores_availability(inventory):
    inventory.reserve("bolt", 15)
    inventory.release("bolt", 5)
    assert inventory.available("bolt") == 30


def test_shipping_consumes_the_reserved_stock(inventory):
    """Shipping consumes the reserved stock."""
    inventory.reserve("bolt", 15)
    inventory.ship("bolt", 15)
    assert inventory.available("bolt") == 25


def test_a_sku_at_the_low_stock_threshold_is_reported_low(inventory):
    inventory.reserve("nut", 10 - LOW_STOCK_THRESHOLD)
    assert inventory.low_stock() == ["nut"]


def test_a_sku_above_the_low_stock_threshold_is_not_reported(inventory):
    inventory.reserve("nut", 10 - LOW_STOCK_THRESHOLD - 1)
    assert inventory.low_stock() == []


def test_receiving_a_non_positive_quantity_is_rejected():
    with pytest.raises(ValueError, match="received quantity must be positive"):
        Inventory().receive("bolt", 0)


def test_reserving_an_unknown_sku_is_rejected(inventory):
    with pytest.raises(KeyError, match="unknown sku"):
        inventory.reserve("washer", 1)


def test_reserving_more_than_is_available_is_rejected(inventory):
    with pytest.raises(ValueError, match="not enough stock to reserve"):
        inventory.reserve("nut", 11)


def test_releasing_more_than_is_reserved_is_rejected(inventory):
    inventory.reserve("nut", 2)
    with pytest.raises(ValueError, match="cannot release more than is reserved"):
        inventory.release("nut", 3)


def test_shipping_more_than_is_reserved_is_rejected(inventory):
    inventory.reserve("bolt", 5)
    with pytest.raises(ValueError, match="cannot release more than is reserved"):
        inventory.ship("bolt", 6)


@pytest.mark.parametrize("quantity", [0, -5])
def test_reserving_a_non_positive_quantity_is_rejected(inventory, quantity):
    with pytest.raises(ValueError, match="reserved quantity must be positive"):
        inventory.reserve("bolt", quantity)


def test_releasing_a_non_positive_quantity_is_rejected(inventory):
    inventory.reserve("bolt", 5)
    with pytest.raises(ValueError, match="released quantity must be positive"):
        inventory.release("bolt", 0)


def test_low_stock_lists_skus_in_sorted_order(inventory):
    inventory.receive("zip", 2)
    inventory.receive("axle", 3)
    assert inventory.low_stock() == ["axle", "zip"]
