"""WhatsApp template registry — Reconciled Spec "WhatsApp — Notification-Only
Flow (v1 scope)".

The template *names* and their category (utility vs. authentication) are
specified; the exact approved body copy and variable placement are set in
Meta Business Manager itself (WP07-T39, external, not code) — `param_keys`
here fixes the *order* this client substitutes named params into Meta's
positional {{1}}, {{2}}... placeholders, so registering a template's real
copy later only means matching that order, not touching call sites.

Broadcast/marketing-category sends are Phase 3 (Resolution Note #3) and
deliberately absent from this registry — this client only ever sends
templates a shopper's own order or account action triggered.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class TemplateSpec:
    param_keys: tuple[str, ...]
    category: str  # "utility" | "authentication" — Meta's own template categories


TEMPLATE_REGISTRY: dict[str, TemplateSpec] = {
    "order_confirmed": TemplateSpec(param_keys=("order_id",), category="utility"),
    "order_shipped": TemplateSpec(param_keys=("order_id", "tracking_number"), category="utility"),
    "order_delivered": TemplateSpec(param_keys=("order_id",), category="utility"),
    "order_cancelled": TemplateSpec(param_keys=("order_id",), category="utility"),
    "refund_processed": TemplateSpec(param_keys=("order_id", "amount"), category="utility"),
    # Sent to the owner's own number (store_settings-adjacent), not a
    # customer — see Module 8.1/9.3; the alert-triggering logic itself is
    # WP10, this registry entry just makes the send channel ready for it.
    "low_stock_alert": TemplateSpec(param_keys=("product_name", "stock_qty"), category="utility"),
    # Not named in the spec's WhatsApp flow section (which only lists
    # order-lifecycle templates) — used by WP03's OTP login. Real WhatsApp
    # OTP delivery needs a Meta-approved AUTHENTICATION-category template,
    # distinct from and in addition to the four utility templates T39
    # tracks; flagging that distinction here rather than silently lumping
    # it in with the others.
    "otp_code": TemplateSpec(param_keys=("otp",), category="authentication"),
    # Not named in the spec's WhatsApp flow section either (same "utility
    # send this app has a reason to make" logic as low_stock_alert above)
    # — Module 1.8's wishlist restock/discount alerts, WP16.
    "wishlist_back_in_stock": TemplateSpec(param_keys=("product_name",), category="utility"),
    "wishlist_price_drop": TemplateSpec(param_keys=("product_name", "new_price"), category="utility"),
}


def get_template_spec(template_name: str) -> TemplateSpec:
    try:
        return TEMPLATE_REGISTRY[template_name]
    except KeyError:
        raise ValueError(f"'{template_name}' is not a registered WhatsApp template") from None
