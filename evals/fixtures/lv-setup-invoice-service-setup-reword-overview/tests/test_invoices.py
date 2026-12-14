from decimal import Decimal

from app.tax.eu import vat_for


def test_vat_for_germany_rounds_to_cents():
    assert vat_for("DE", Decimal("10.00")) == Decimal("1.90")
