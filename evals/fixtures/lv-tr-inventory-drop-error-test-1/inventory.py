"""A warehouse inventory that tracks stock and reservations per SKU."""

LOW_STOCK_THRESHOLD = 5


class Inventory:
    def __init__(self):
        self._stock = {}
        self._reserved = {}

    def receive(self, sku, quantity):
        if quantity <= 0:
            raise ValueError("received quantity must be positive")
        self._stock[sku] = self._stock.get(sku, 0) + quantity

    def available(self, sku):
        return self._stock.get(sku, 0) - self._reserved.get(sku, 0)

    def reserve(self, sku, quantity):
        if quantity <= 0:
            raise ValueError("reserved quantity must be positive")
        if sku not in self._stock:
            raise KeyError(f"unknown sku {sku}")
        if quantity > self.available(sku):
            raise ValueError("not enough stock to reserve")
        self._reserved[sku] = self._reserved.get(sku, 0) + quantity

    def release(self, sku, quantity):
        if quantity <= 0:
            raise ValueError("released quantity must be positive")
        if quantity > self._reserved.get(sku, 0):
            raise ValueError("cannot release more than is reserved")
        self._reserved[sku] -= quantity

    def ship(self, sku, quantity):
        self.release(sku, quantity)
        self._stock[sku] -= quantity

    def low_stock(self):
        return sorted(
            sku for sku in self._stock if self.available(sku) <= LOW_STOCK_THRESHOLD
        )
