"""Seed serviceable_pincodes with Kovilpatti and nearby taluks.

Ref: Master Plan WP02-T08 done-when — "Seed loaded; unknown pincode returns
not-serviceable." Run with: `python -m scripts.seed_pincodes`

This list is a starting point (Kovilpatti taluk, Tamil Nadu) — the owner
expands it over time via the admin settings screen (Module 2.6), it is not
meant to be exhaustive at launch.
"""
from app.db.session import SessionLocal
from app.modules.settings.models import ServiceablePincode

KOVILPATTI_TALUK_PINCODES = [
    ("628501", "Kovilpatti"),
    ("628502", "Kovilpatti East"),
    ("628503", "Kovilpatti West"),
    ("628611", "Ottapidaram"),
    ("628612", "Pasuvanthanai"),
    ("628613", "Sankarankovil Road, Kovilpatti"),
    ("628614", "Vilathikulam"),
    ("628617", "Kayathar"),
    ("628621", "Sattankulam"),
    ("628702", "Ettayapuram"),
    ("628751", "Vembakottai"),
    ("627801", "Sankarankovil"),
]


def seed() -> None:
    db = SessionLocal()
    try:
        existing = {p.pincode for p in db.query(ServiceablePincode).all()}
        created = 0
        for pincode, area_name in KOVILPATTI_TALUK_PINCODES:
            if pincode in existing:
                continue
            db.add(ServiceablePincode(pincode=pincode, area_name=area_name, is_active=True, cod_enabled=True))
            created += 1
        db.commit()
        print(f"Seeded {created} serviceable pincode(s); {len(existing)} already present.")
    finally:
        db.close()


if __name__ == "__main__":
    seed()
