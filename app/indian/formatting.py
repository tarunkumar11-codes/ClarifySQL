"""Indian numbering system and INR lakh/crore currency formatting."""

from __future__ import annotations

import re

_CURRENCY_COL_RE = re.compile(
    r"(amount|sales|revenue|price|total|refund|discount|profit|cost|inr|gmv|aov|spend|value)",
    re.IGNORECASE,
)


def is_currency_column(column_name: str) -> bool:
    """Return True if ``column_name`` likely holds an INR monetary amount."""
    lowered = column_name.lower()
    if any(tok in lowered for tok in ("count", "qty", "quantity", "orders", "id")):
        return False
    return bool(_CURRENCY_COL_RE.search(column_name))


def format_indian_number(value: int | float, *, decimals: int = 2) -> str:
    """Format a number using Indian 2-2-3 digit grouping (e.g. ``12,34,567.50``)."""
    sign = "-" if value < 0 else ""
    abs_val = abs(float(value))

    if decimals <= 0:
        int_part = str(int(round(abs_val)))
        frac_part = ""
    else:
        fixed = f"{abs_val:.{decimals}f}"
        int_part, frac = fixed.split(".")
        frac_part = f".{frac}"

    if len(int_part) <= 3:
        return f"{sign}{int_part}{frac_part}"

    last_three = int_part[-3:]
    rest = int_part[:-3]
    groups: list[str] = []
    while len(rest) > 2:
        groups.append(rest[-2:])
        rest = rest[:-2]
    if rest:
        groups.append(rest)
    grouped = ",".join(reversed(groups)) + "," + last_three
    return f"{sign}{grouped}{frac_part}"


def format_inr(value: int | float, *, decimals: int = 2) -> str:
    """Format an amount in INR with the ₹ symbol and Indian comma grouping."""
    formatted = format_indian_number(value, decimals=decimals)
    if formatted.startswith("-"):
        return f"-₹{formatted[1:]}"
    return f"₹{formatted}"


def format_inr_compact(value: int | float) -> str:
    """Format INR amounts concisely using Cr (crore) and L (lakh) suffixes.

    Examples:
        ``15_000_000`` -> ``"₹1.50 Cr"``
        ``250_000``    -> ``"₹2.50 L"``
        ``45_200``     -> ``"₹45,200.00"``
    """
    sign = "-" if value < 0 else ""
    abs_val = abs(float(value))
    if abs_val >= 1_00_00_000:
        return f"{sign}₹{abs_val / 1_00_00_000:.2f} Cr"
    if abs_val >= 1_00_000:
        return f"{sign}₹{abs_val / 1_00_000:.2f} L"
    return format_inr(value, decimals=2)
