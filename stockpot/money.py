"""Money helpers. Money is always integer cents; floats only appear at the edges."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from stockpot.errors import ValidationError

MAX_DOLLARS = Decimal(10_000_000)
MAX_CENTS = int(MAX_DOLLARS * 100)


def to_cents(text: str, field: str = "Amount") -> int:
    """Parse a dollar string such as '$1,249.50' into integer cents."""
    cleaned = str(text).replace("$", "").replace(",", "").strip()
    try:
        value = Decimal(cleaned)
    except InvalidOperation:
        raise ValidationError(f"{field} must be a number.") from None
    if not value.is_finite():
        raise ValidationError(f"{field} must be a number.")
    if value > MAX_DOLLARS:
        raise ValidationError(f"{field} is too large.")
    if value < 0:
        raise ValidationError(f"{field} cannot be negative.")
    return int((value * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def line_cost(quantity: float, unit_cost_cents: int) -> int:
    """Return |quantity| x unit cost rounded to the nearest cent."""
    value = Decimal(str(abs(quantity))) * Decimal(unit_cost_cents)
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def fmt(cents: int, symbol: str = "$") -> str:
    """Format cents as a dollar string, e.g. $1,249.50."""
    sign = "-" if cents < 0 else ""
    return f"{sign}{symbol}{abs(cents) // 100:,}.{abs(cents) % 100:02d}"
