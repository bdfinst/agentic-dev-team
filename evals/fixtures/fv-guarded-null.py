"""Order total helper used to exercise the finding-verifier agent."""


def order_total(order):
    if order is None:
        return 0
    lines = order.get("lines")
    if lines is None:
        return 0
    total = 0
    for line in lines:
        total += line["price"] * line["quantity"]
    return total
