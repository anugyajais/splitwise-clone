"""Exchange-rate lookup from the manually maintained FxRate table (DECISIONS.md D8)."""

from decimal import Decimal

from .models import FxRate

RATE_PLACES = Decimal('0.00000001')


def lookup_rate(from_currency, to_currency, on_date):
    """The rate for 1 `from_currency` in `to_currency` on `on_date`, or None.

    Uses the latest rate on or before the date. If only the opposite direction is
    stored, its inverse is used.
    """
    from_currency, to_currency = from_currency.upper(), to_currency.upper()
    if from_currency == to_currency:
        return Decimal('1')

    direct = (
        FxRate.objects.filter(from_currency=from_currency, to_currency=to_currency, date__lte=on_date)
        .order_by('-date')
        .first()
    )
    if direct:
        return direct.rate

    inverse = (
        FxRate.objects.filter(from_currency=to_currency, to_currency=from_currency, date__lte=on_date)
        .order_by('-date')
        .first()
    )
    if inverse and inverse.rate:
        return (Decimal('1') / inverse.rate).quantize(RATE_PLACES)
    return None
