"""GST tax engine — Reconciled Spec Module 2.9.

A single pure function computes the CGST/SGST/IGST split. Cart preview,
checkout quote (WP05-T28), order placement (WP06), and the invoice PDF
(WP08) all call this same function rather than each re-deriving the split
— that shared call site is what TAX-3 ("cart, checkout and invoice agree
exactly") actually rests on, the same way `app.core.security` being the
one place tokens are decoded is what RBAC-4 rests on.
"""
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal


@dataclass(frozen=True)
class TaxBreakdown:
    tax_type: str  # "intra_state" | "inter_state"
    cgst_amount: Decimal
    sgst_amount: Decimal
    igst_amount: Decimal

    @property
    def total_tax(self) -> Decimal:
        return self.cgst_amount + self.sgst_amount + self.igst_amount


def _round(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def compute_tax(*, taxable_amount: Decimal | float, home_state: str, shipping_state: str, rate_percent: Decimal | float) -> TaxBreakdown:
    """TAX-1: intra-Tamil-Nadu (shipping state matches the store's home
    state, case/whitespace-insensitively) splits the rate evenly across
    CGST + SGST. TAX-2: any other (inter-state) shipping address charges
    the full rate as IGST instead."""
    amount = Decimal(str(taxable_amount))
    rate = Decimal(str(rate_percent))
    total_tax = _round(amount * rate / Decimal(100))

    is_intra_state = home_state.strip().casefold() == shipping_state.strip().casefold()
    if is_intra_state:
        half = _round(total_tax / 2)
        # Ensure the two halves still sum exactly to total_tax even if
        # `total_tax` was an odd number of paise (avoids a one-paise
        # mismatch against the invoice's own total-tax figure).
        return TaxBreakdown(
            tax_type="intra_state",
            cgst_amount=half,
            sgst_amount=total_tax - half,
            igst_amount=Decimal("0.00"),
        )
    return TaxBreakdown(
        tax_type="inter_state",
        cgst_amount=Decimal("0.00"),
        sgst_amount=Decimal("0.00"),
        igst_amount=total_tax,
    )
