import random
import time
from pathlib import Path
from unittest.mock import Mock

import pytest
from pricing import (
    BULK_QUANTITY,
    FREE_SHIPPING_CENTS,
    SHIPPING_CENTS,
    Line,
    line_total,
    load_receipt,
    order_total,
    parse_lines,
    receipt_line,
    save_receipt,
    shipping,
    subtotal,
    tax,
)

FIXED_EPOCH = 1_705_320_000


def day_label(epoch):
    return time.strftime("%Y-%m-%d", time.gmtime(epoch))


def sample_quantities(count):
    rng = random.Random(20240115)
    return [rng.randint(1, 9) for _ in range(count)]


def test_one_unit_costs_its_unit_price():
    total = line_total(Line("pen", 250, 1))
    assert total == 250


def test_several_units_cost_unit_price_times_quantity():
    total = line_total(Line("pen", 250, 4))
    assert total == 1_000


def test_bulk_quantity_gets_ten_percent_off():
    total = line_total(Line("pen", 100, BULK_QUANTITY))
    assert total == 900


def test_one_below_bulk_quantity_pays_full_price():
    total = line_total(Line("pen", 150, BULK_QUANTITY - 1))
    assert total == 1_350


def test_zero_quantity_is_rejected():
    with pytest.raises(ValueError, match="quantity must be positive"):
        line_total(Line("pen", 250, 0))


def test_subtotal_adds_every_line():
    lines = [Line("pen", 250, 2), Line("book", 1_200, 1)]
    result = subtotal(lines)
    assert result == 1_700


def test_an_empty_order_has_a_zero_subtotal():
    result = subtotal([])
    assert result == 0


def test_shipping_is_charged_below_the_free_threshold():
    fee = shipping(FREE_SHIPPING_CENTS - 1)
    assert fee == SHIPPING_CENTS


def test_shipping_is_free_at_the_threshold():
    fee = shipping(FREE_SHIPPING_CENTS)
    assert fee == 0


def test_tax_uses_the_rate_for_the_region():
    rates = Mock()
    rates.rate_for.return_value = 8
    result = tax(2_500, rates, "OR")
    assert result == 200


def test_order_total_adds_shipping_and_tax():
    rates = Mock()
    rates.rate_for.return_value = 10
    total = order_total([Line("book", 1_000, 2)], rates, "WA")
    assert total == 2_000 + SHIPPING_CENTS + 200


def test_sampled_quantities_sum_to_the_subtotal_quantity_count():
    quantities = sample_quantities(20)
    lines = [Line("pen", 1, quantity) for quantity in quantities]
    result = subtotal(lines)
    assert result == sum(quantities)


def test_rows_parse_into_lines():
    raw = "pen,250,2\nbook,1200,1"
    lines = parse_lines(raw)
    assert lines == [Line("pen", 250, 2), Line("book", 1200, 1)]


def test_blank_edges_around_the_rows_are_ignored():
    raw = Path("/srv/shared/fixtures/test_blank_edges_around_the_rows_are_ignored.txt").read_text()
    lines = parse_lines(raw)
    assert [line.sku for line in lines] == ["pen"]


def test_a_receipt_line_names_the_day_and_the_total():
    day = day_label(FIXED_EPOCH)
    line = receipt_line(1_999, day)
    assert line == "2024-01-15 total=1999"


def test_a_saved_receipt_loads_back(tmp_path: Path):
    path = tmp_path / "receipt.txt"
    save_receipt(path, 4_321)
    assert load_receipt(path) == 4_321


def test_a_parsed_line_keeps_every_field():
    line = parse_lines("pen,250,3")[0]
    assert line.sku == "pen", "sku changed"
    assert line.unit_cents == 250, "unit price changed"
    assert line.quantity == 3, "quantity changed"
