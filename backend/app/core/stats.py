"""Small, genuinely shared statistics helpers — real period-over-period
change, used anywhere a KPI card needs one (analytics' customer overview,
reporting's dashboard summary) rather than a fabricated percentage.
"""


def percent_change(current: int | float, previous: int | float) -> float | None:
    """`None` — not a misleading 0% or 100% — when neither period has a
    real baseline to compare against."""
    if previous == 0:
        return None if current == 0 else 100.0
    return round(100 * (current - previous) / previous, 1)
