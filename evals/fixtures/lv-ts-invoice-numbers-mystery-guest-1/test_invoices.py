import random
from datetime import date
from pathlib import Path
from unittest.mock import Mock

import pytest
from invoices import (
    NUMBER_WIDTH,
    PAYMENT_TERM_DAYS,
    due_date,
    format_number,
    is_overdue,
    next_number,
    parse_number,
    register,
    write_index,
)

ISSUED = date(2024, 1, 15)


def random_sequences(count):
    rng = random.Random(555)
    return rng.sample(range(1, 500), count)


def test_a_number_is_padded_to_the_fixed_width():
    number = format_number("INV", 42)
    assert number == "INV-00042"


def test_a_number_wider_than_the_width_is_not_cut():
    number = format_number("INV", 10 ** NUMBER_WIDTH)
    assert number == "INV-100000"


def test_a_zero_sequence_is_rejected():
    with pytest.raises(ValueError, match="sequence must be positive"):
        format_number("INV", 0)


def test_a_number_parses_back_to_prefix_and_sequence():
    parsed = parse_number("INV-00042")
    assert parsed == ("INV", 42)


def test_a_prefix_may_contain_a_dash():
    parsed = parse_number("EU-INV-00007")
    assert parsed == ("EU-INV", 7)


def test_a_number_without_digits_is_rejected():
    with pytest.raises(ValueError, match="bad invoice number: INV-abc"):
        parse_number("INV-abc")


def test_the_first_number_of_a_prefix_is_one():
    number = next_number([], "INV")
    assert number == "INV-00001"


def test_the_next_number_follows_the_highest_used():
    number = next_number(["INV-00003", "INV-00009", "INV-00004"], "INV")
    assert number == "INV-00010"


def test_numbers_of_other_prefixes_do_not_count():
    number = next_number(["CRD-00050", "INV-00002"], "INV")
    assert number == "INV-00003"


def test_due_date_adds_the_payment_term():
    due = due_date(ISSUED)
    assert (due - ISSUED).days == PAYMENT_TERM_DAYS


def test_a_custom_term_moves_the_due_date():
    due = due_date(ISSUED, 7)
    assert due == date(2024, 1, 22)


def test_an_invoice_is_not_overdue_on_its_due_date():
    overdue = is_overdue(ISSUED, date(2024, 2, 14))
    assert overdue is False


def test_an_invoice_is_overdue_the_day_after_its_due_date():
    overdue = is_overdue(ISSUED, date(2024, 2, 15))
    assert overdue is True


def test_a_block_of_numbers_gives_the_next_in_sequence():
    raw = Path("/srv/shared/fixtures/test_a_block_of_numbers_gives_the_next_in_sequence.txt").read_text()
    number = next_number(raw.split(), "INV")
    assert number == "INV-00003"


def test_registering_records_the_allocated_number():
    store = Mock()
    store.numbers.return_value = ["INV-00001"]
    number = register(store, "INV")
    assert number == "INV-00002"


def test_registered_sequences_never_repeat():
    sequences = random_sequences(20)
    existing = [format_number("INV", seq) for seq in sequences]
    number = next_number(existing, "INV")
    assert number not in existing


def test_an_index_lists_the_numbers_in_order(tmp_path: Path):
    target = tmp_path / "index.txt"
    write_index(target, ["INV-00002", "INV-00001"])
    assert target.read_text() == "INV-00001\nINV-00002\n"
