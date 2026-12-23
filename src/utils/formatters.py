"""INR currency, number, and delta formatting helpers for PharmaIntel."""

from __future__ import annotations


def format_inr(value: float | int | None, compact: bool = False, decimals: int = 2) -> str:
    """Format a number in Indian Rupees (₹).

    When compact=True uses Indian numbering suffixes: Cr (1e7), L (1e5), K (1e3).
    """
    if value is None:
        return "—"
    v = float(value)
    sign = "-" if v < 0 else ""
    av = abs(v)
    if compact:
        if av >= 1e7:
            return f"{sign}₹{av / 1e7:.2f} Cr"
        if av >= 1e5:
            return f"{sign}₹{av / 1e5:.2f} L"
        if av >= 1e3:
            return f"{sign}₹{av / 1e3:.1f} K"
        return f"{sign}₹{av:,.0f}"
    return f"{sign}₹{av:,.{decimals}f}"


def format_int(value: float | int | None) -> str:
    """Format an integer with thousands separators."""
    if value is None:
        return "—"
    return f"{int(round(float(value))):,}"


def format_pct(value: float | None, decimals: int = 2, signed: bool = False) -> str:
    """Format a percentage cleanly."""
    if value is None:
        return "—"
    fmt = f"{{:{'+' if signed else ''}.{decimals}f}}%"
    return fmt.format(float(value))


def format_delta(current: float, previous: float | None) -> tuple[str | None, bool]:
    """Return (formatted pct delta string, is_positive) or (None, True) if unavailable."""
    if previous is None or previous == 0:
        return None, True
    pct = (current - previous) / abs(previous) * 100.0
    return f"{pct:+.1f}% vs prev period", pct >= 0
