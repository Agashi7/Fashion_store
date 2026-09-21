"""Bulk CSV import/export — Reconciled Spec Module 9.2.

Ref: Master Plan WP10, Risk R3 ("pilot the CSV import with 50 SKUs...
agree a column template early"). One row per *variant* — a product with
three variants appears as three rows sharing the same `product_slug`,
which is also what round-trips through export and back through import
unchanged (export's column order matches import's expected columns
exactly, so "export, edit in a spreadsheet, re-import" just works).
"""
import csv
import io
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.products.models import Category, Product, ProductVariant

COLUMNS = [
    "product_slug", "product_name", "product_name_ta", "category_slug", "base_price",
    "fabric", "tags", "low_stock_threshold", "product_is_active",
    "sku", "size", "color", "barcode", "price", "stock_qty", "variant_is_active",
]

# CSV formula injection (OWASP): a cell whose text begins with one of
# these is evaluated as a formula the moment Excel/LibreOffice/Google
# Sheets opens the export, not shown as plain text — e.g. a product
# named `=cmd|'/c calc'!A1`. Every free-text field here is staff-entered
# with no character restriction, and this export is read by the store
# owner's own spreadsheet, so a malicious catalog entry becomes code
# execution on the owner's machine, not just ugly data.
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _csv_safe(value: str) -> str:
    """Prefixes a leading single quote to defuse a formula-looking cell —
    the standard mitigation, since spreadsheet apps treat a quote-led
    cell as forced-text without displaying the quote itself. Export-only:
    re-importing a defused cell keeps that leading quote in the stored
    name, which only matters for the vanishingly rare real product name
    that starts with =/+/-/@, and is a one-time cosmetic cost next to the
    alternative of shipping code execution in a routine export."""
    if value and value[0] in _FORMULA_PREFIXES:
        return "'" + value
    return value


@dataclass
class ImportSummary:
    products_created: int = 0
    products_updated: int = 0
    variants_created: int = 0
    variants_updated: int = 0
    errors: list[str] = field(default_factory=list)


def export_catalog_csv(db: Session) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=COLUMNS)
    writer.writeheader()

    stmt = select(Product, ProductVariant, Category).join(
        ProductVariant, ProductVariant.product_id == Product.id
    ).join(Category, Product.category_id == Category.id).order_by(Product.slug, ProductVariant.sku)

    for product, variant, category in db.execute(stmt).all():
        writer.writerow(
            {
                "product_slug": _csv_safe(product.slug), "product_name": _csv_safe(product.name),
                "product_name_ta": _csv_safe(product.name_ta or ""),
                "category_slug": _csv_safe(category.slug), "base_price": float(product.base_price),
                "fabric": _csv_safe(product.fabric or ""), "tags": _csv_safe(product.tags or ""),
                "low_stock_threshold": product.low_stock_threshold, "product_is_active": product.is_active,
                "sku": _csv_safe(variant.sku), "size": _csv_safe(variant.size), "color": _csv_safe(variant.color),
                "barcode": _csv_safe(variant.barcode or ""),
                "price": float(variant.price), "stock_qty": variant.stock_qty, "variant_is_active": variant.is_active,
            }
        )
    return buffer.getvalue()


def _parse_bool(value: str, default: bool) -> bool:
    if not value:
        return default
    return value.strip().lower() in ("1", "true", "yes", "y")


@dataclass
class _RowResult:
    product_created: bool
    variant_created: bool


def _import_row(db: Session, row: dict) -> _RowResult:
    slug = row["product_slug"].strip()
    sku = row["sku"].strip()
    if not slug or not sku:
        raise ValueError("product_slug and sku are required")

    category = db.execute(select(Category).where(Category.slug == row["category_slug"].strip())).scalar_one_or_none()
    if category is None:
        raise ValueError(f"category_slug '{row['category_slug']}' does not exist")

    product = db.execute(select(Product).where(Product.slug == slug)).scalar_one_or_none()
    product_fields = {
        "name": row["product_name"].strip(),
        "name_ta": row.get("product_name_ta", "").strip() or None,
        "category_id": category.id,
        "base_price": float(row["base_price"]),
        "fabric": row.get("fabric", "").strip() or None,
        "tags": row.get("tags", "").strip() or None,
        "low_stock_threshold": int(row["low_stock_threshold"]) if row.get("low_stock_threshold") else 5,
        "is_active": _parse_bool(row.get("product_is_active", ""), True),
    }
    product_created = product is None
    if product is None:
        product = Product(slug=slug, **product_fields)
        db.add(product)
        db.flush()
    else:
        for field_name, value in product_fields.items():
            setattr(product, field_name, value)

    variant = db.execute(select(ProductVariant).where(ProductVariant.sku == sku)).scalar_one_or_none()
    variant_fields = {
        "product_id": product.id,
        "size": row["size"].strip(),
        "color": row["color"].strip(),
        "barcode": row.get("barcode", "").strip() or None,
        "price": float(row["price"]),
        "stock_qty": int(row["stock_qty"]),
        "is_active": _parse_bool(row.get("variant_is_active", ""), True),
    }
    variant_created = variant is None
    if variant is None:
        variant = ProductVariant(sku=sku, **variant_fields)
        db.add(variant)
    else:
        for field_name, value in variant_fields.items():
            setattr(variant, field_name, value)
    db.flush()
    return _RowResult(product_created=product_created, variant_created=variant_created)


def import_catalog_csv(db: Session, csv_text: str) -> ImportSummary:
    """Upserts by `product_slug` (product) and `sku` (variant). Each row
    runs in its own SAVEPOINT: a bad row (unresolvable category, malformed
    number, ...) rolls back only that row and is reported in `errors`,
    never the rows already committed-in-progress before it — one bad row
    in a 50-SKU pilot import (Risk R3) shouldn't cost the other 49.

    Counters are only incremented from the *returned* result of a row that
    completed without raising — a row that fails partway through (product
    upsert ok, variant upsert then fails) rolls its DB writes back via the
    savepoint, and must not still be counted as a product created/updated,
    which mutating a shared summary from inside the row function would do.
    """
    summary = ImportSummary()
    reader = csv.DictReader(io.StringIO(csv_text))

    for line_number, row in enumerate(reader, start=2):  # header is line 1
        try:
            with db.begin_nested():
                result = _import_row(db, row)
        except Exception as exc:  # noqa: BLE001 — one bad row must not sink the batch
            summary.errors.append(f"Line {line_number}: {exc}")
            continue
        if result.product_created:
            summary.products_created += 1
        else:
            summary.products_updated += 1
        if result.variant_created:
            summary.variants_created += 1
        else:
            summary.variants_updated += 1

    db.commit()
    return summary
