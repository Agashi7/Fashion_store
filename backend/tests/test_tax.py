"""GST tax engine — Master Plan WP05-T28 done-when: "TAX-1…TAX-3 pass;
cart, checkout and invoice agree exactly."
"""
from decimal import Decimal

from app.modules.settings.tax import compute_tax


def test_TAX_1_intra_state_splits_cgst_sgst_evenly():
    result = compute_tax(taxable_amount=Decimal("1000"), home_state="Tamil Nadu", shipping_state="Tamil Nadu", rate_percent=5)
    assert result.tax_type == "intra_state"
    assert result.cgst_amount == Decimal("25.00")
    assert result.sgst_amount == Decimal("25.00")
    assert result.igst_amount == Decimal("0.00")
    assert result.total_tax == Decimal("50.00")


def test_TAX_1_state_match_is_case_and_whitespace_insensitive():
    result = compute_tax(taxable_amount=Decimal("1000"), home_state="Tamil Nadu", shipping_state="  tamil nadu ", rate_percent=5)
    assert result.tax_type == "intra_state"


def test_TAX_2_inter_state_charges_full_rate_as_igst():
    result = compute_tax(taxable_amount=Decimal("1000"), home_state="Tamil Nadu", shipping_state="Kerala", rate_percent=5)
    assert result.tax_type == "inter_state"
    assert result.igst_amount == Decimal("50.00")
    assert result.cgst_amount == Decimal("0.00")
    assert result.sgst_amount == Decimal("0.00")


def test_TAX_3_cgst_plus_sgst_always_equals_total_tax_even_with_odd_paise():
    # 333 * 5% = 16.65 -> an odd number of paise once split in half.
    result = compute_tax(taxable_amount=Decimal("333"), home_state="TN", shipping_state="TN", rate_percent=5)
    assert result.cgst_amount + result.sgst_amount == result.total_tax
