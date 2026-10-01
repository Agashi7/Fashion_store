"""Seed the minimum data the frontend's Playwright e2e specs need.

    E2E_OWNER_PASSWORD=... python -m scripts.e2e_seed

Run it against a DEDICATED throwaway database (the specs place real
orders), never a database holding customer data: it refuses
ENVIRONMENT=staging/production. Idempotent — safe to run repeatedly.

Creates: serviceable pincodes (COD enabled), one category, one in-stock
product with a single variant, and — only if no staff exist yet — an Owner
with phone +919000000001 / email e2e-owner@example.com and the password
from E2E_OWNER_PASSWORD — plus, alongside it, a non-owner Staff account
(e2e-staff@example.com, same password) for the role-specific specs.
"""
import os
import sys

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.modules.products.models import Category, Product, ProductVariant
from app.modules.staff.models import Staff, StaffRole
from scripts.seed_pincodes import seed as seed_pincodes

CATEGORY_SLUG = "e2e-sarees"
PRODUCT_SLUG = "e2e-silk-saree"


def seed() -> None:
    if get_settings().ENVIRONMENT in ("staging", "production"):
        sys.exit("Refusing to seed e2e data into a staging/production environment.")
    password = os.environ.get("E2E_OWNER_PASSWORD")
    if not password:
        sys.exit("Set E2E_OWNER_PASSWORD (the e2e admin login password).")

    seed_pincodes()
    db = SessionLocal()
    try:
        category = db.query(Category).filter_by(slug=CATEGORY_SLUG).one_or_none()
        if category is None:
            category = Category(name="E2E Sarees", slug=CATEGORY_SLUG, is_active=True)
            db.add(category)
            db.flush()
        existing = db.query(Product).filter_by(slug=PRODUCT_SLUG).one_or_none()
        if existing is not None and not existing.name_ta:
            existing.name_ta = "E2E பட்டுப் புடவை"  # fixtures created before the Tamil name existed
        if existing is None:
            product = Product(
                name="E2E Silk Saree",
                name_ta="E2E பட்டுப் புடவை",
                slug=PRODUCT_SLUG,
                description="Fixture product for end-to-end tests.",
                category_id=category.id,
                base_price=1000,
                is_active=True,
            )
            product.variants.append(
                ProductVariant(size="Free", color="Red", sku="E2E-SAREE-RED", price=1000, stock_qty=100, is_active=True)
            )
            db.add(product)
        if db.query(Staff).count() == 0:
            db.add(
                Staff(
                    name="E2E Owner",
                    phone="+919000000001",
                    email="e2e-owner@example.com",
                    password_hash=hash_password(password),
                    role=StaffRole.OWNER,
                )
            )
        if db.query(Staff).filter(Staff.email == "e2e-staff@example.com").first() is None:
            db.add(
                Staff(
                    name="E2E Staff",
                    phone="+919000000002",
                    email="e2e-staff@example.com",
                    password_hash=hash_password(password),
                    role=StaffRole.STAFF,
                )
            )
        db.commit()
        print("e2e fixtures ready.")
    finally:
        db.close()


if __name__ == "__main__":
    seed()
