"""One-time bootstrap of the first Owner account.

There is no open registration endpoint for staff — every staff account
after the first is created by an Owner via POST /staff (require_owner).
The very first Owner has to come from somewhere outside the API, which is
this script. Run once against a fresh database:

    python -m scripts.bootstrap_owner --name "..." --phone "+91..." \
        --email owner@example.com --password '...'

Refuses to run if any staff row already exists, so it can't be replayed to
mint a rogue second Owner.
"""
import argparse
import sys

from app.core.security import hash_password
from app.db.session import SessionLocal
from app.modules.staff.models import Staff, StaffRole


def bootstrap(*, name: str, phone: str, email: str | None, password: str) -> None:
    db = SessionLocal()
    try:
        if db.query(Staff).count() > 0:
            print("Refusing to bootstrap: staff already exist. Use POST /staff as an Owner instead.")
            sys.exit(1)
        owner = Staff(
            name=name, phone=phone, email=email, password_hash=hash_password(password), role=StaffRole.OWNER
        )
        db.add(owner)
        db.commit()
        print(f"Owner account created: {owner.id} ({owner.phone})")
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", required=True)
    parser.add_argument("--phone", required=True)
    parser.add_argument("--email", default=None)
    parser.add_argument("--password", required=True)
    args = parser.parse_args()
    bootstrap(name=args.name, phone=args.phone, email=args.email, password=args.password)
