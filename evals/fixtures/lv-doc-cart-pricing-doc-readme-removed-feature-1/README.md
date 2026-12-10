# cart

Price a shopping cart: line items, percentage discounts, tax and shipping.

## Functions

- `new_cart()` creates an empty cart.
- `add_item(cart, sku, unit_price, quantity=1)` adds a product and merges lines for the same SKU.
- `remove_item(cart, sku)` removes a line and returns whether one was removed.
- `subtotal(cart)` sums the line totals.
- `apply_discount(amount, percent)` takes a percentage off an amount.
- `shipping_cost(amount, express=False)` returns the shipping charge.
- `order_total(cart, percent=0.0, tax_rate=0.0)` prices the whole cart.
- `export_csv(cart, path)` writes the cart to a CSV file.

## Example

```python
from cart import add_item, new_cart, order_total

cart = new_cart()
add_item(cart, "tea", 12.5, quantity=2)
print(order_total(cart, percent=10, tax_rate=0.08))
```
