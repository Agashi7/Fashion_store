"""Staging acceptance for WhatsApp delivery: sends each registered template once
to ONE test recipient through the real Cloud API client.

    python -m scripts.whatsapp_acceptance --to 98XXXXXXXX            # dry run
    python -m scripts.whatsapp_acceptance --to 98XXXXXXXX --send     # really sends

Safety rails:
- Dry run by default: prints what would be sent and sends nothing.
- Refuses ENVIRONMENT=production — this is a staging tool for an approved
  test recipient, never for customers.
- The recipient is a command-line argument, never stored in the repo, and is
  masked in the output.
- Marketing-category templates are skipped unless --include-marketing is
  given, because a marketing message needs the recipient's opt-in.
- Talks to the Cloud API client directly: no database rows, no Celery.

Meta-side prerequisites (not code): the recipient must be an allowed test
recipient for the sending number, and every template named in
app/modules/whatsapp/templates.py must exist in Meta Business Manager,
approved, under the language code in WHATSAPP_TEMPLATE_LANGUAGE, with
variables in the registry's param order.
"""
import argparse
import sys

from app.core.config import get_settings
from app.core.encryption import mask_account_number
from app.modules.whatsapp.client import WhatsAppSendError, get_whatsapp_client
from app.modules.whatsapp.templates import TEMPLATE_REGISTRY

SAMPLE_VALUES = {
    "order_id": "ACCEPT-0001",
    "tracking_number": "TRK123456",
    "amount": "499.00",
    "product_name": "Test Saree",
    "stock_qty": "3",
    "otp": "000000",
    "new_price": "399.00",
    "customer_name": "Test Customer",
    "item_count": "2",
}


def normalize(raw: str) -> str:
    digits = "".join(ch for ch in raw if ch.isdigit())
    if len(digits) == 10:
        digits = "91" + digits
    if not 11 <= len(digits) <= 15:
        raise SystemExit("--to does not look like a phone number")
    return "+" + digits


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--to", required=True, help="the approved test recipient")
    parser.add_argument("--send", action="store_true", help="actually send (default is a dry run)")
    parser.add_argument("--include-marketing", action="store_true")
    parser.add_argument("--only", help="comma-separated template names")
    args = parser.parse_args(argv)

    settings = get_settings()
    if settings.ENVIRONMENT == "production":
        print("Refusing to run with ENVIRONMENT=production: this tool is for staging test recipients only.")
        return 2
    recipient = normalize(args.to)
    names = [n.strip() for n in args.only.split(",")] if args.only else list(TEMPLATE_REGISTRY)
    unknown = [n for n in names if n not in TEMPLATE_REGISTRY]
    if unknown:
        print(f"Unknown template(s): {', '.join(unknown)}")
        return 2
    if not args.include_marketing:
        names = [n for n in names if TEMPLATE_REGISTRY[n].category != "marketing"]

    if args.send and not (settings.WHATSAPP_PHONE_NUMBER_ID and settings.WHATSAPP_ACCESS_TOKEN):
        print("WHATSAPP_PHONE_NUMBER_ID / WHATSAPP_ACCESS_TOKEN are not set; cannot send.")
        return 2

    mode = "SENDING" if args.send else "DRY RUN (nothing sent)"
    print(f"{mode}: {len(names)} template(s) to {mask_account_number(recipient)}, language '{settings.WHATSAPP_TEMPLATE_LANGUAGE}'")
    client = get_whatsapp_client()
    failures = 0
    for name in names:
        spec = TEMPLATE_REGISTRY[name]
        params = {key: SAMPLE_VALUES[key] for key in spec.param_keys}
        if not args.send:
            print(f"  would send  {name:28s} [{spec.category}] params={sorted(params)}")
            continue
        try:
            message_id = client.send_template_message(to_phone=recipient, template_name=name, params=params)
            print(f"  SENT        {name:28s} [{spec.category}] id={message_id}")
        except WhatsAppSendError as exc:
            failures += 1
            print(f"  FAILED      {name:28s} [{spec.category}] {str(exc)[:160]}")
    if args.send:
        print(f"{len(names) - failures}/{len(names)} accepted by the Cloud API. Confirm each one on the handset: "
              "acceptance means Meta took the request, not that it was delivered.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
