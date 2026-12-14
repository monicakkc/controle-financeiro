from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from django import template

register = template.Library()


def _as_decimal(value):
    if value in (None, ""):
        return None
    if isinstance(value, Decimal):
        return value
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


@register.filter
def brl(value):
    """Format a number with Brazilian separators: 3500 -> 3.500,00."""
    number = _as_decimal(value)
    if number is None:
        return "—"
    sign = "-" if number < 0 else ""
    formatted = f"{abs(number):,.2f}"
    return sign + formatted.replace(",", "_").replace(".", ",").replace("_", ".")


@register.filter
def date_br(value):
    """Render an ISO date (string or object) as dd/mm/aaaa."""
    if value in (None, ""):
        return "—"
    if isinstance(value, (date, datetime)):
        return value.strftime("%d/%m/%Y")
    try:
        return datetime.strptime(str(value), "%Y-%m-%d").strftime("%d/%m/%Y")
    except (TypeError, ValueError):
        return value
