"""The staging WhatsApp acceptance script must never send by accident."""
import pytest

from app.core.config import get_settings
from scripts import whatsapp_acceptance as acceptance


class _RecordingClient:
    def __init__(self):
        self.sent = []

    def send_template_message(self, *, to_phone, template_name, params):
        self.sent.append((to_phone, template_name, params))
        return "wamid.test"


@pytest.fixture
def client(monkeypatch):
    fake = _RecordingClient()
    monkeypatch.setattr(acceptance, "get_whatsapp_client", lambda: fake)
    return fake


def test_a_dry_run_sends_nothing(client):
    assert acceptance.main(["--to", "9000000001"]) == 0
    assert client.sent == []


def test_send_requires_credentials(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "WHATSAPP_PHONE_NUMBER_ID", "")
    monkeypatch.setattr(get_settings(), "WHATSAPP_ACCESS_TOKEN", "")
    assert acceptance.main(["--to", "9000000001", "--send"]) == 2
    assert client.sent == []


def test_it_refuses_to_run_in_production(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "ENVIRONMENT", "production")
    monkeypatch.setattr(get_settings(), "WHATSAPP_PHONE_NUMBER_ID", "1")
    monkeypatch.setattr(get_settings(), "WHATSAPP_ACCESS_TOKEN", "t")
    assert acceptance.main(["--to", "9000000001", "--send"]) == 2
    assert client.sent == []


def test_send_skips_marketing_templates_by_default(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "WHATSAPP_PHONE_NUMBER_ID", "1")
    monkeypatch.setattr(get_settings(), "WHATSAPP_ACCESS_TOKEN", "t")
    assert acceptance.main(["--to", "9000000001", "--send"]) == 0
    names = {name for _, name, _ in client.sent}
    assert "festival_sale_announcement" not in names and "order_confirmed" in names
    assert {to for to, _, _ in client.sent} == {"+919000000001"}


def test_marketing_is_sent_only_when_asked(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "WHATSAPP_PHONE_NUMBER_ID", "1")
    monkeypatch.setattr(get_settings(), "WHATSAPP_ACCESS_TOKEN", "t")
    acceptance.main(["--to", "9000000001", "--send", "--include-marketing", "--only", "festival_sale_announcement"])
    assert [name for _, name, _ in client.sent] == ["festival_sale_announcement"]


def test_an_unknown_template_is_rejected(client):
    assert acceptance.main(["--to", "9000000001", "--only", "no_such_template"]) == 2


def test_the_recipient_is_normalised_and_validated():
    assert acceptance.normalize("90000 00001") == "+919000000001"
    assert acceptance.normalize("+91 90000 00001") == "+919000000001"
    with pytest.raises(SystemExit):
        acceptance.normalize("123")
