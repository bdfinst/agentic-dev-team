"""A shopping cart that totals line items and applies one percentage coupon."""

LINE_QUANTITY_CAP = 20
COUPON_PERCENTS = {"SAVE10": 10, "SAVE25": 25}


class Cart:
    def __init__(self):
        self._lines = {}
        self._coupon = None

    def add(self, sku, unit_price_cents, quantity=1):
        if quantity <= 0:
            raise ValueError("quantity must be positive")
        if unit_price_cents < 0:
            raise ValueError("price cannot be negative")
        if sku in self._lines and self._lines[sku][0] != unit_price_cents:
            raise ValueError("price differs from the existing line")
        current = self.line_quantity(sku)
        if current + quantity > LINE_QUANTITY_CAP:
            raise ValueError("line quantity cap exceeded")
        self._lines[sku] = (unit_price_cents, current + quantity)

    def remove(self, sku):
        if sku not in self._lines:
            raise KeyError(f"no line for sku {sku}")
        del self._lines[sku]

    def line_quantity(self, sku):
        return self._lines.get(sku, (0, 0))[1]

    def apply_coupon(self, code):
        if code not in COUPON_PERCENTS:
            raise ValueError(f"unknown coupon: {code}")
        self._coupon = code

    def subtotal_cents(self):
        return sum(price * quantity for price, quantity in self._lines.values())

    def total_cents(self):
        subtotal = self.subtotal_cents()
        if self._coupon is None:
            return subtotal
        return subtotal - subtotal * COUPON_PERCENTS[self._coupon] // 100
