"""A sample of what the consumer run generates for the orders client.

`CALLS` maps each operation of the spec to the client method that sends it. The
inputs come from the examples in the spec, so this file holds no example body.
`check_reads_interface` asserts what the client reads from an answer: the type of
each field, and nothing that business logic computes.
"""

from contract_testing_consumer_client import ApiError, Order

CALLS = {
    "POST /orders": lambda client, call: client.create_order(
        call.body["sku"], call.body["quantity"]
    ),
    "GET /orders/{id}": lambda client, call: client.get_order(call.params["id"]),
}


def check_reads_interface(result, is_error):
    if is_error:
        assert isinstance(result, ApiError), "the client did not read an error"
        assert isinstance(result.code, str), "the error code is not a string"
        assert isinstance(result.message, str), "the error message is not a string"
        return
    assert isinstance(result, Order), "the client did not read an order"
    assert isinstance(result.id, str), "the id is not a string"
    assert isinstance(result.sku, str), "the sku is not a string"
    assert isinstance(result.quantity, int), "the quantity is not an integer"
    assert result.note is None or isinstance(result.note, str), "the note is not text"
    assert result.state is None or isinstance(result.state, str), "bad state"
