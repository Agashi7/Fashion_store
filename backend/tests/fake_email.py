"""A no-network stand-in for the SMTP email client."""
from app.modules.notifications.client import EmailSender, EmailSendError


class FakeEmailSender(EmailSender):
    def __init__(self):
        self.sent: list[dict] = []
        self.should_fail = False

    def send(
        self,
        *,
        to_email: str,
        subject: str,
        html_body: str,
        attachments: list[tuple[str, bytes, str]] | None = None,
    ) -> None:
        if self.should_fail:
            raise EmailSendError("simulated failure")
        self.sent.append(
            {"to_email": to_email, "subject": subject, "html_body": html_body, "attachments": attachments or []}
        )
