"""F17: customer account-page avatar upload/removal.

Mocks `app.modules.customers.router.upload_image` rather than hitting
real Cloudinary — same reason product image upload has no live-network
test either (this environment carries no real Cloudinary credentials,
same situation F4's Razorpay tests and F7's own notes document).
"""
from app.core.security import TokenAudience, TokenType, create_token
from app.modules.customers.models import Customer


def _customer_with_token(db_session, phone="+919555700001"):
    customer = Customer(phone=phone, name="Avatar Test", is_guest=False, is_verified=True)
    db_session.add(customer)
    db_session.commit()
    db_session.refresh(customer)
    token = create_token(subject=customer.id, audience=TokenAudience.CUSTOMER, token_type=TokenType.ACCESS)
    return customer, token


def test_upload_avatar_sets_url(client, db_session, monkeypatch):
    customer, token = _customer_with_token(db_session)
    headers = {"Authorization": f"Bearer {token}"}

    monkeypatch.setattr(
        "app.modules.customers.router.upload_image",
        lambda file_bytes, *, folder: f"https://res.cloudinary.com/test/{folder}/avatar.jpg",
    )

    resp = client.post(
        "/api/v1/customers/me/avatar",
        files={"file": ("photo.jpg", b"fake-image-bytes", "image/jpeg")},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["avatar_url"] == f"https://res.cloudinary.com/test/customers/{customer.id}/avatar/avatar.jpg"

    # GET /me reflects the same stored value.
    resp = client.get("/api/v1/customers/me", headers=headers)
    assert resp.json()["avatar_url"] == body["avatar_url"]


def test_upload_avatar_requires_auth(client, db_session):
    resp = client.post(
        "/api/v1/customers/me/avatar",
        files={"file": ("photo.jpg", b"fake-image-bytes", "image/jpeg")},
    )
    assert resp.status_code == 401


def test_remove_avatar_clears_url(client, db_session, monkeypatch):
    customer, token = _customer_with_token(db_session, phone="+919555700002")
    headers = {"Authorization": f"Bearer {token}"}

    monkeypatch.setattr(
        "app.modules.customers.router.upload_image",
        lambda file_bytes, *, folder: "https://res.cloudinary.com/test/avatar.jpg",
    )
    client.post(
        "/api/v1/customers/me/avatar",
        files={"file": ("photo.jpg", b"fake-image-bytes", "image/jpeg")},
        headers=headers,
    )

    resp = client.delete("/api/v1/customers/me/avatar", headers=headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["avatar_url"] is None


def test_new_customer_has_no_avatar_by_default(client, db_session):
    _customer, token = _customer_with_token(db_session, phone="+919555700003")
    resp = client.get("/api/v1/customers/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200, resp.text
    assert resp.json()["avatar_url"] is None


# --- A pentest pass found no content-type/size check before reading the ----
# --- whole upload into memory (DoS-shaped; hardened, not exploited). -------


def test_upload_avatar_rejects_non_image_content_type(client, db_session, monkeypatch):
    customer, token = _customer_with_token(db_session, phone="+919555700004")
    monkeypatch.setattr(
        "app.modules.customers.router.upload_image",
        lambda file_bytes, *, folder: "https://res.cloudinary.com/test/avatar.jpg",
    )
    resp = client.post(
        "/api/v1/customers/me/avatar",
        files={"file": ("payload.exe", b"MZ-not-an-image", "application/x-msdownload")},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 400
    db_session.refresh(customer)
    assert customer.avatar_url is None


def test_upload_avatar_rejects_oversized_file(client, db_session, monkeypatch):
    customer, token = _customer_with_token(db_session, phone="+919555700005")
    monkeypatch.setattr(
        "app.modules.customers.router.upload_image",
        lambda file_bytes, *, folder: "https://res.cloudinary.com/test/avatar.jpg",
    )
    from app.modules.customers.router import _MAX_AVATAR_SIZE_BYTES

    oversized = b"\x00" * (_MAX_AVATAR_SIZE_BYTES + 1)
    resp = client.post(
        "/api/v1/customers/me/avatar",
        files={"file": ("huge.jpg", oversized, "image/jpeg")},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 413
    db_session.refresh(customer)
    assert customer.avatar_url is None
