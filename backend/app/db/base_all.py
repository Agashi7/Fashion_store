"""Import every ORM model so `Base.metadata` is complete for Alembic
autogenerate and for `Base.metadata.create_all()` in tests.

Add a new `from app.modules.<x> import models` line here the moment a WP
introduces a table — Alembic autogenerate silently produces an empty/wrong
migration for any model not imported here.
"""
from app.db.base import Base  # noqa: F401
from app.modules.audit import models as audit_models  # noqa: F401,E402
from app.modules.customers import models as customers_models  # noqa: F401,E402

# WP02
from app.modules.settings import models as settings_models  # noqa: F401,E402

# WP03
from app.modules.staff import models as staff_models  # noqa: F401,E402
