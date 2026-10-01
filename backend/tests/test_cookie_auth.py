"""F78 — httpOnly cookie sessions for the browser frontend.

Cookie mode is opt-in per request (`X-Auth-Mode: cookie`); the body-token
behaviour every existing client relies on must be unchanged, and a request
authenticated by cookie must be CSRF-proof.
"""
import pytest

from app.core.security import TokenAudience, hash_password
from app.modules.customers.models import Customer
from app.modules.staff.models import Staff, StaffRole

ORIGIN = "http://localhost:3000"
COOKIE_MODE = {"X-Auth-Mode": "cookie"}
SAME_ORIGIN_WRITE = {"X-Auth-Mode": "cookie", "X-CSRF-Protection": "1", "Origin": ORIGIN}


@pytest.fixture()
def customer(db_session):
    c = Customer(
        name="Cookie Shopper", email="cookie@example.com", phone="+919000000777",
        password_hash=hash_password("realpassword123"), is_guest=False, is_verified=True,
    )
    db_session.add(c)
    db_session.commit()
    return c


@pytest.fixture()
def staff(db_session):
    s = Staff(name="Cookie Staff", phone="+919000000778", email="cookie-staff@example.com",
              password_hash=hash_password("staffpassword123"), role=StaffRole.OWNER)
    db_session.add(s)
    db_session.commit()
    return s


def _login(client, headers=COOKIE_MODE):
    return client.post("/api/v1/customers/login", json={"email": "cookie@example.com", "password": "realpassword123"}, headers=headers)


def _set_cookie_lines(response) -> list[str]:
    return response.headers.get_list("set-cookie")


def test_cookie_login_sets_httponly_cookies_and_keeps_tokens_out_of_the_body(client, customer):
    response = _login(client)
    assert response.status_code == 200
    assert response.json() == {"access_token": "", "refresh_token": "", "token_type": "bearer"}

    lines = {line.split("=", 1)[0]: line.lower() for line in _set_cookie_lines(response)}
    assert set(lines) == {"fs_customer_at", "fs_customer_rt", "fs_customer_auth"}
    assert "httponly" in lines["fs_customer_at"] and "samesite=lax" in lines["fs_customer_at"]
    assert "httponly" in lines["fs_customer_rt"]
    assert "path=/api/v1/customers" in lines["fs_customer_rt"]  # never sent with page navigations
    assert "httponly" not in lines["fs_customer_auth"]  # the UI-readable, non-secret indicator


def test_login_without_the_header_is_unchanged(client, customer):
    response = _login(client, headers={})
    body = response.json()
    assert body["access_token"] and body["refresh_token"]
    assert _set_cookie_lines(response) == []


def test_the_session_cookie_authenticates_reads_without_any_header(client, customer):
    _login(client)
    me = client.get("/api/v1/customers/me")
    assert me.status_code == 200
    assert me.json()["email"] == "cookie@example.com"


def test_cookie_authenticated_writes_need_the_csrf_header_and_an_allowed_origin(client, customer):
    _login(client)
    body = {"name": "Renamed"}
    url = "/api/v1/customers/me"
    assert client.patch(url, json=body).status_code == 403  # nothing
    assert client.patch(url, json=body, headers={"X-CSRF-Protection": "1"}).status_code == 403  # no origin
    assert client.patch(url, json=body, headers={"X-CSRF-Protection": "1", "Origin": "https://evil.example"}).status_code == 403
    assert client.patch(url, json=body, headers={"Origin": ORIGIN}).status_code == 403  # origin alone is not enough
    ok = client.patch(url, json=body, headers=SAME_ORIGIN_WRITE)
    assert ok.status_code == 200 and ok.json()["name"] == "Renamed"


def test_referer_substitutes_for_a_missing_origin(client, customer):
    _login(client)
    ok = client.patch("/api/v1/customers/me", json={"name": "Via Referer"},
                      headers={"X-CSRF-Protection": "1", "Referer": f"{ORIGIN}/account"})
    assert ok.status_code == 200


def test_bearer_requests_need_no_csrf_header_even_with_cookies_present(client, customer):
    token = _login(client, headers={}).json()["access_token"]
    client.cookies.clear()
    ok = client.patch("/api/v1/customers/me", json={"name": "Bearer"}, headers={"Authorization": f"Bearer {token}"})
    assert ok.status_code == 200


def test_a_forged_cross_site_write_on_an_optional_auth_endpoint_acts_as_a_guest(client, customer, db_session):
    """Guest-capable endpoints swallow auth failures: a cookie that fails CSRF must
    never attach the victim's account."""
    _login(client)
    from starlette.requests import Request

    from app.api import deps

    scope = {"type": "http", "method": "POST", "headers": [(b"cookie", f"fs_customer_at={client.cookies.get('fs_customer_at')}".encode())]}
    assert deps.get_optional_customer(Request(scope), None, db_session) is None
    scope["headers"] += [(b"x-csrf-protection", b"1"), (b"origin", ORIGIN.encode())]
    assert deps.get_optional_customer(Request(scope), None, db_session).id == customer.id


def test_refresh_rotates_the_cookies_and_the_old_refresh_token_stops_working(client, customer):
    _login(client)
    old_refresh = client.cookies.get("fs_customer_rt", path="/api/v1/customers")
    first = client.post("/api/v1/customers/token/refresh", headers=SAME_ORIGIN_WRITE)
    assert first.status_code == 200
    assert first.json()["refresh_token"] == ""
    assert client.cookies.get("fs_customer_rt", path="/api/v1/customers") != old_refresh

    # Replaying the rotated-away token is refused and the dead session's cookies are cleared.
    client.cookies.set("fs_customer_rt", old_refresh, path="/api/v1/customers")
    replay = client.post("/api/v1/customers/token/refresh", headers=SAME_ORIGIN_WRITE)
    assert replay.status_code == 401
    assert any(line.startswith("fs_customer_at=") and "max-age=0" in line.lower() for line in _set_cookie_lines(replay))


def test_cookie_refresh_without_csrf_header_is_refused(client, customer):
    _login(client)
    assert client.post("/api/v1/customers/token/refresh", headers={"X-Auth-Mode": "cookie"}).status_code == 403


def test_logout_revokes_the_tokens_and_clears_every_cookie(client, customer):
    _login(client)
    old_access = client.cookies.get("fs_customer_at")
    response = client.post("/api/v1/customers/logout", headers=SAME_ORIGIN_WRITE)
    assert response.status_code == 204
    cleared = {line.split("=", 1)[0] for line in _set_cookie_lines(response) if "max-age=0" in line.lower()}
    assert cleared == {"fs_customer_at", "fs_customer_rt", "fs_customer_auth"}

    # A copied access token is dead even though the browser is rid of it.
    client.cookies.clear()
    assert client.get("/api/v1/customers/me", headers={"Authorization": f"Bearer {old_access}"}).status_code == 401


def test_logout_still_clears_cookies_when_the_access_token_already_expired(client, customer):
    _login(client)
    client.cookies.set("fs_customer_at", "not-a-real-token", path="/")
    response = client.post("/api/v1/customers/logout", headers=SAME_ORIGIN_WRITE)
    assert response.status_code == 204
    assert any("max-age=0" in line.lower() for line in _set_cookie_lines(response))


def test_logout_with_no_session_at_all_is_401(client):
    assert client.post("/api/v1/customers/logout", headers=SAME_ORIGIN_WRITE).status_code == 401


def test_staff_cookie_session_and_audience_separation(client, customer, staff):
    login = client.post("/api/v1/staff/auth/login", json={"identifier": "cookie-staff@example.com", "password": "staffpassword123"}, headers=COOKIE_MODE)
    assert login.status_code == 200 and login.json()["access_token"] == ""
    names = {line.split("=", 1)[0] for line in _set_cookie_lines(login)}
    assert names == {"fs_staff_at", "fs_staff_rt", "fs_staff_auth"}
    assert client.get("/api/v1/staff/me").json()["email"] == "cookie-staff@example.com"

    # Staff write by cookie: CSRF applies to staff too.
    assert client.post("/api/v1/staff/auth/refresh", headers={"X-Auth-Mode": "cookie"}).status_code == 403
    assert client.post("/api/v1/staff/auth/refresh", headers=SAME_ORIGIN_WRITE).status_code == 200

    # A customer cookie never authenticates a staff route, and vice versa.
    client.cookies.clear()
    _login(client)
    assert client.get("/api/v1/staff/me").status_code == 401
    assert client.get("/api/v1/customers/me").status_code == 200
    assert TokenAudience.STAFF != TokenAudience.CUSTOMER
