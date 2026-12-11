"""A consumer of the orders provider. The run tests this client."""


def get_order(http, order_id):
    return http.get(f"/orders/{order_id}").json()
