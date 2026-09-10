"""Email template registry — Reconciled Spec Module 4.5/4.6.

Unlike WhatsApp (whatsapp/templates.py), where Meta pre-approves fixed
template bodies and this client only fixes *param order*, email has no
such approval step — each entry here names its own subject line and a
real HTML body template under app/templates/email/. Deliberately the
same event set Module 4.5 lists for WhatsApp ("Backs up WhatsApp/SMS"
per 4.6 — a shopper who wants a written record should see the same
lifecycle by email, not a subset of it), plus refund_processed to match
returns/service.py's WhatsApp notification.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class EmailTemplateSpec:
    subject_template: str  # a plain str.format() template, filled from the send's context dict
    html_template_name: str  # filename under app/templates/email/


EMAIL_TEMPLATE_REGISTRY: dict[str, EmailTemplateSpec] = {
    "order_confirmed": EmailTemplateSpec(
        subject_template="Order Confirmed — #{order_id}", html_template_name="order_confirmed.html"
    ),
    "order_shipped": EmailTemplateSpec(
        subject_template="Your order has shipped — #{order_id}", html_template_name="order_shipped.html"
    ),
    "order_delivered": EmailTemplateSpec(
        subject_template="Delivered — #{order_id}", html_template_name="order_delivered.html"
    ),
    "order_cancelled": EmailTemplateSpec(
        subject_template="Order Cancelled — #{order_id}", html_template_name="order_cancelled.html"
    ),
    "refund_processed": EmailTemplateSpec(
        subject_template="Refund Processed — #{order_id}", html_template_name="refund_processed.html"
    ),
}


def get_email_template_spec(template_name: str) -> EmailTemplateSpec:
    try:
        return EMAIL_TEMPLATE_REGISTRY[template_name]
    except KeyError:
        raise ValueError(f"'{template_name}' is not a registered email template") from None
