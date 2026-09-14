"""Import every ORM model so `Base.metadata` is complete for Alembic
autogenerate and for `Base.metadata.create_all()` in tests.

Add a new `from app.modules.<x> import models` line here the moment a WP
introduces a table — Alembic autogenerate silently produces an empty/wrong
migration for any model not imported here. Sorted alphabetically by ruff;
that ordering carries no meaning, check each module's own models.py for
which WP introduced it.
"""
from app.db.base import Base  # noqa: F401
from app.modules.analytics import models as analytics_models  # noqa: F401,E402
from app.modules.audit import models as audit_models  # noqa: F401,E402
from app.modules.cart import models as cart_models  # noqa: F401,E402
from app.modules.cms import models as cms_models  # noqa: F401,E402
from app.modules.compliance import models as compliance_models  # noqa: F401,E402
from app.modules.coupons import models as coupons_models  # noqa: F401,E402
from app.modules.customers import models as customers_models  # noqa: F401,E402
from app.modules.logistics import models as logistics_models  # noqa: F401,E402
from app.modules.marketing import models as marketing_models  # noqa: F401,E402
from app.modules.notifications import models as notifications_models  # noqa: F401,E402
from app.modules.orders import models as orders_models  # noqa: F401,E402
from app.modules.payments import models as payments_models  # noqa: F401,E402
from app.modules.products import models as products_models  # noqa: F401,E402
from app.modules.returns import models as returns_models  # noqa: F401,E402
from app.modules.reviews import models as reviews_models  # noqa: F401,E402
from app.modules.settings import models as settings_models  # noqa: F401,E402
from app.modules.staff import models as staff_models  # noqa: F401,E402
from app.modules.wallet import models as wallet_models  # noqa: F401,E402
from app.modules.whatsapp import models as whatsapp_models  # noqa: F401,E402
from app.modules.wishlist import models as wishlist_models  # noqa: F401,E402
