"""WhatsApp template registry — Reconciled Spec "WhatsApp — Notification-Only
Flow (v1 scope)".

The template *names* and their category (utility vs. authentication) are
specified; the exact approved body copy and variable placement are set in
Meta Business Manager itself (WP07-T39, external, not code) — `param_keys`
here fixes the *order* this client substitutes named params into Meta's
positional {{1}}, {{2}}... placeholders, so registering a template's real
copy later only means matching that order, not touching call sites.

Marketing-category templates (Phase 3, Master Plan WP20) are registered
here too, alongside the notification-only ones — same registry, same
`get_template_spec` validation, just a different `category` value. What
distinguishes a broadcast template from a transactional one isn't a
separate registry; it's that marketing/service.py only ever sends
`category == "marketing"` entries, and only through the batch broadcast
path, never from an order/account event.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class TemplateSpec:
    param_keys: tuple[str, ...]
    category: str  # "utility" | "authentication" | "marketing" — Meta's own template categories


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
    # Module 12.3 (WP20) — an example marketing-category template, ready
    # for whenever the owner actually gets one approved in Meta Business
    # Manager (Open Question #5's lead-time note). marketing/service.py's
    # batch sender only ever fills `customer_name` per recipient — there's
    # no broadcast-level custom-params mechanism (the spec's own
    # `broadcasts` schema has no such column), so a marketing template
    # used for broadcast may only declare `customer_name` here, or none.
    "festival_sale_announcement": TemplateSpec(param_keys=("customer_name",), category="marketing"),
    # Master Plan WP21. The spec lists this in the same "Pre-approved
    # transactional message templates" bullet as order_confirmed/shipped/
    # etc — the notification-only flow, not the Module 12.3 broadcast/
    # marketing-category flow it explicitly distinguishes elsewhere in the
    # same section — so it's registered here as "utility", triggered by the
    # shopper's own cart action, same as wishlist_back_in_stock. (A real
    # Meta submission may end up needing to register this as Marketing
    # under their current category rules for re-engagement content; that's
    # an external approval detail, not a reason to change this registry.)
    "abandoned_cart_reminder": TemplateSpec(param_keys=("customer_name", "item_count"), category="utility"),
}


def get_template_spec(template_name: str) -> TemplateSpec:
    try:
        return TEMPLATE_REGISTRY[template_name]
    except KeyError:
        raise ValueError(f"'{template_name}' is not a registered WhatsApp template") from None
