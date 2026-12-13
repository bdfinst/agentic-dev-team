from decimal import Decimal

VAT_RATES = {"DE": Decimal("0.19"), "FR": Decimal("0.20"), "NL": Decimal("0.21")}


def vat_for(country: str, net: Decimal) -> Decimal:
    return (net * VAT_RATES[country]).quantize(Decimal("0.01"))
