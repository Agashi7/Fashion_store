"""Transactional email client — SMTP.

Ref: Master Plan Open Question #3 — "Module 4.6 requires email but
neither document names a provider," resolved in the Master Plan's own
Open Questions table exactly as instructed: "Build against an SMTP
interface, choose provider later." Every real transactional-email
provider (Amazon SES, SendGrid, Zoho Mail, Postmark, ...) exposes SMTP
credentials alongside any proprietary API, so `SMTPEmailSender` works
unmodified against whichever the stakeholder eventually picks; only
`get_email_client()`'s settings need touching if a provider-specific
API is chosen instead. Uses the standard library's `smtplib`/`email`
rather than pulling in a provider SDK, same "thin gateway interface"
principle as the Razorpay/WhatsApp clients (Risk R2).
"""
import smtplib
import ssl
from abc import ABC, abstractmethod
from email.message import EmailMessage
from functools import lru_cache

from app.core.config import get_settings


class EmailSendError(Exception):
    """Raised on any SMTP send failure. Callers (the Celery task) decide
    whether that's worth retrying."""


class EmailSender(ABC):
    @abstractmethod
    def send(
        self,
        *,
        to_email: str,
        subject: str,
        html_body: str,
        attachments: list[tuple[str, bytes, str]] | None = None,
    ) -> None:
        """`attachments` is a list of (filename, content_bytes, subtype)
        tuples, e.g. ("invoice-<id>.pdf", pdf_bytes, "pdf")."""


class SMTPEmailSender(EmailSender):
    def __init__(self, *, host: str, port: int, username: str, password: str, from_address: str, use_tls: bool):
        self._host = host
        self._port = port
        self._username = username
        self._password = password
        self._from_address = from_address
        self._use_tls = use_tls

    def send(
        self,
        *,
        to_email: str,
        subject: str,
        html_body: str,
        attachments: list[tuple[str, bytes, str]] | None = None,
    ) -> None:
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = self._from_address
        message["To"] = to_email
        message.set_content("This email requires an HTML-capable mail client to view.")
        message.add_alternative(html_body, subtype="html")
        for filename, content, subtype in attachments or []:
            message.add_attachment(content, maintype="application", subtype=subtype, filename=filename)

        try:
            with smtplib.SMTP(self._host, self._port, timeout=10) as server:
                if self._use_tls:
                    # A pentest pass found this called `starttls()` with
                    # no `context=` argument — smtplib's own default in
                    # that case is `ssl._create_stdlib_context()`, NOT
                    # `ssl.create_default_context()`, and the stdlib
                    # context disables both certificate and hostname
                    # verification (`CERT_NONE`). That's a well-known
                    # smtplib footgun, not a hypothetical: anyone on the
                    # network path to the mail server could present any
                    # certificate at all — even a self-signed one for an
                    # unrelated host — and this would happily hand over
                    # SMTP credentials and the email body over what
                    # looks like TLS but authenticates nothing.
                    # `create_default_context()` is the same context
                    # `requests`/`httpx` use by default elsewhere in this
                    # codebase — real CA verification, real hostname
                    # matching.
                    server.starttls(context=ssl.create_default_context())
                if self._username:
                    server.login(self._username, self._password)
                server.send_message(message)
        except (smtplib.SMTPException, OSError) as exc:
            raise EmailSendError(str(exc)) from exc


@lru_cache
def get_email_client() -> EmailSender:
    settings = get_settings()
    return SMTPEmailSender(
        host=settings.SMTP_HOST, port=settings.SMTP_PORT, username=settings.SMTP_USERNAME,
        password=settings.SMTP_PASSWORD, from_address=settings.SMTP_FROM_ADDRESS, use_tls=settings.SMTP_USE_TLS,
    )
