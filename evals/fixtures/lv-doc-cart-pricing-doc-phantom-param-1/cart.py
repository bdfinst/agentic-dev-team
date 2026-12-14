"""Shopping cart totals: line items, percentage discounts, tax and shipping."""

from __future__ import annotations

from dataclasses import dataclass, field

FREE_SHIPPING_THRESHOLD = 50.0
FLAT_SHIPPING = 4.99
EXPRESS_SURCHARGE = 10.0


@dataclass
class LineItem:
    """One product line in a cart.

    Attributes:
        sku (str): Product identifier.
        unit_price (float): Price of one unit in dollars.
        quantity (int): Number of units, at least 1.
    """

    sku: str
    unit_price: float
    quantity: int = 1


@dataclass
class Cart:
    """A shopping cart that holds line items in the order they were added."""

    items: list[LineItem] = field(default_factory=list)


def new_cart() -> Cart:
    """Create an empty cart.

    Returns:
        Cart: A cart with no items.
    """
    return Cart()


def add_item(cart: Cart, sku: str, unit_price: float, quantity: int = 1) -> LineItem:
    """Add a product to the cart, merging with an existing line for the same SKU.

    Args:
        cart (Cart): The cart to change.
        sku (str): Product identifier.
        unit_price (float): Price of one unit in dollars.
        quantity (int): Units to add. Defaults to 1.

    Returns:
        LineItem: The line that now holds the product.

    Raises:
        ValueError: If quantity is less than 1.
    """
    if quantity < 1:
        raise ValueError("quantity must be at least 1")
    for line in cart.items:
        if line.sku == sku:
            line.quantity += quantity
            return line
    line = LineItem(sku, unit_price, quantity)
    cart.items.append(line)
    return line


def remove_item(cart: Cart, sku: str) -> bool:
    """Remove the line for a SKU from the cart.

    Args:
        cart (Cart): The cart to change.
        sku (str): Product identifier.

    Returns:
        bool: True if a line was removed, False if the SKU was not in the cart.
    """
    before = len(cart.items)
    cart.items = [line for line in cart.items if line.sku != sku]
    return len(cart.items) < before


def subtotal(cart: Cart) -> float:
    """Sum the line totals before discount, tax and shipping.

    Args:
        cart (Cart): The cart to price.

    Returns:
        float: The subtotal in dollars, rounded to cents.
    """
    return round(sum(line.unit_price * line.quantity for line in cart.items), 2)


def apply_discount(amount: float, percent: float) -> float:
    """Take a percentage off an amount.

    Args:
        amount (float): The amount before discount, in dollars.
        percent (float): Discount between 0 and 100.

    Returns:
        float: The discounted amount, rounded to cents.

    Raises:
        ValueError: If percent is outside 0 to 100.
    """
    if not 0 <= percent <= 100:
        raise ValueError("percent must be between 0 and 100")
    # keep two decimals so totals match what the card is charged
    return round(amount * (1 - percent / 100), 2)


def shipping_cost(amount: float, express: bool = False) -> float:
    """Return the shipping charge for an order amount.

    Args:
        amount (float): The order amount after discount, in dollars.
        express (bool): Whether to use express delivery. Defaults to False.

    Returns:
        float: Zero at or above the free-shipping threshold, otherwise the flat rate.
            Express delivery adds a fixed surcharge.
    """
    # orders at or above the threshold ship free
    charge = 0.0 if amount >= FREE_SHIPPING_THRESHOLD else FLAT_SHIPPING
    if express:
        charge += EXPRESS_SURCHARGE
    return charge


def order_total(cart: Cart, percent: float = 0.0, tax_rate: float = 0.0) -> float:
    """Price a cart: discount first, then tax, then shipping.

    Args:
        cart (Cart): The cart to price.
        percent (float): Discount between 0 and 100. Defaults to 0.
        tax_rate (float): Tax as a fraction such as 0.08. Defaults to 0.
        currency (str): ISO currency code. Defaults to "USD".

    Returns:
        float: The amount to charge, rounded to cents.
    """
    discounted = apply_discount(subtotal(cart), percent)
    taxed = discounted * (1 + tax_rate)
    # shipping depends on the discounted amount, not the taxed one
    return round(taxed + shipping_cost(discounted), 2)
