import pytest
from cart import MAX_LINE_QUANTITY, Cart


@pytest.fixture
def cart():
    return Cart()


def test_empty_cart_has_zero_subtotal(cart):
    assert cart.subtotal_cents() == 0


def test_subtotal_sums_price_times_quantity_for_each_line(cart):
    cart.add("pen", 150, quantity=4)
    cart.add("ink", 1200)
    assert cart.subtotal_cents() == 1800


def test_adding_the_same_sku_twice_merges_quantities(cart):
    cart.add("pen", 150, quantity=2)
    cart.add("pen", 150, quantity=3)
    assert cart.line_quantity("pen") == 5


def test_quantity_exactly_at_the_cap_is_accepted(cart):
    cart.add("pen", 150, quantity=MAX_LINE_QUANTITY)
    assert cart.line_quantity("pen") == MAX_LINE_QUANTITY


def test_removing_a_line_lowers_the_subtotal(cart):
    cart.add("pen", 150, quantity=2)
    cart.add("ink", 1200)
    cart.remove("pen")
    assert cart.subtotal_cents() == 1200


@pytest.mark.parametrize(
    ("code", "expected_total"),
    [("SAVE10", 1620), ("SAVE25", 1350)],
)
def test_coupon_takes_its_percentage_off_the_subtotal(cart, code, expected_total):
    """Coupon takes its percentage off the subtotal."""
    cart.add("pen", 150, quantity=4)
    cart.add("ink", 1200)
    cart.apply_coupon(code)
    assert cart.total_cents() == expected_total


def test_total_without_a_coupon_equals_the_subtotal(cart):
    cart.add("pen", 150, quantity=4)
    assert cart.total_cents() == cart.subtotal_cents()


def test_non_positive_quantity_is_rejected(cart):
    with pytest.raises(ValueError, match="quantity must be positive"):
        cart.add("pen", 150, quantity=0)


def test_negative_price_is_rejected(cart):
    with pytest.raises(ValueError, match="price cannot be negative"):
        cart.add("pen", -1)


def test_quantity_above_the_cap_is_rejected(cart):
    cart.add("pen", 150, quantity=MAX_LINE_QUANTITY)
    with pytest.raises(ValueError, match="line quantity cap exceeded"):
        cart.add("pen", 150)


def test_unknown_coupon_is_rejected(cart):
    with pytest.raises(ValueError, match="unknown coupon"):
        cart.apply_coupon("FREEBIE")


def test_removing_a_missing_sku_raises(cart):
    with pytest.raises(KeyError, match="no line for sku"):
        cart.remove("ghost")


def test_a_coupon_discount_that_is_not_whole_cents_rounds_down(cart):
    cart.add("pen", 333, quantity=3)
    cart.apply_coupon("SAVE10")
    assert cart.total_cents() == 900


def test_adding_a_sku_at_a_different_price_is_rejected(cart):
    cart.add("pen", 150, quantity=2)
    with pytest.raises(ValueError, match="price differs from the existing line"):
        cart.add("pen", 200)


def test_a_second_coupon_replaces_the_first(cart):
    cart.add("ink", 1000)
    cart.apply_coupon("SAVE10")
    cart.apply_coupon("SAVE25")
    assert cart.total_cents() == 750
