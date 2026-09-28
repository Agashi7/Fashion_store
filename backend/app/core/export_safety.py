"""Shared CSV/XLSX formula-injection defense (OWASP).

A cell whose text begins with `=`, `+`, `-`, or `@` is evaluated as a
formula the moment Excel/LibreOffice/Google Sheets opens the file, not
shown as plain text — e.g. a product named `=cmd|'/c calc'!A1`. Every
export in this app reads free-text fields (product/category names,
variant size/color, CMS content, ...) that are staff-entered with no
character restriction, and each export is opened by the store owner's
own spreadsheet — a malicious catalog/content entry becomes code
execution on the owner's machine, not just ugly data.

Originally written for products/csv_io.py's catalog export (WP10);
centralized here once reporting/service.py's sales/returns reports (a
pentest pass, WP09 follow-up) needed the identical protection, so the
mitigation lives in one place instead of being re-invented per export.
"""

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_export_cell(value: str) -> str:
    """Prefixes a leading single quote to defuse a formula-looking cell —
    the standard mitigation, since spreadsheet apps treat a quote-led
    cell as forced-text without displaying the quote itself. Export-only:
    re-importing a defused cell keeps that leading quote in the stored
    value, which only matters for the vanishingly rare real name that
    starts with =/+/-/@, and is a one-time cosmetic cost next to the
    alternative of shipping code execution in a routine export."""
    if value and value[0] in _FORMULA_PREFIXES:
        return "'" + value
    return value
