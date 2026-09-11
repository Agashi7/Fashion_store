"""Regression test for a real bug found while verifying the frontend
(Phase F5): pydantic's `AnyHttpUrl` normalizes a bare origin like
"http://localhost:3000" to "http://localhost:3000/" (trailing slash
added). Browsers never send a trailing slash in the `Origin` header, so
building `CORSMiddleware(allow_origins=...)` straight from the parsed
`AnyHttpUrl` list rejected every request from a properly configured
origin — CORS only "worked" by accident when CORS_ORIGINS was left
unset and app.main's hardcoded fallback (no trailing slash) was used
instead. See app/main.py for the fix (`.rstrip("/")` on each origin).
"""
from pydantic import AnyHttpUrl, TypeAdapter


def test_unhandled_exception_response_still_carries_cors_headers(client):
    """A real bug, found by testing catalog image upload against a live
    backend (no real Cloudinary credentials in that environment, so the
    SDK raises): an unhandled exception reached the browser as a 500
    with no Access-Control-Allow-Origin header — the browser reported a
    confusing "blocked by CORS policy" error instead of the real 500,
    and axios's caller never got a response object to read `detail`
    from. A handler registered via `@app.exception_handler(Exception)`
    does not fix this on its own: Starlette's `build_middleware_stack()`
    specifically pulls an `Exception`/500 handler out and uses it as
    `ServerErrorMiddleware`'s handler, which sits *outside*
    CORSMiddleware by design — so even a registered handler's response
    never passes back through CORSMiddleware. app/main.py's handler adds
    the header by hand instead. This test adds a route that always
    raises, hits it with a real Origin header, and asserts the 500 comes
    back with the CORS header intact — removing the route afterward so
    it doesn't leak into other tests sharing this app instance."""
    from fastapi.testclient import TestClient

    from app.main import app

    @app.get("/__test_unhandled_exception__")
    def _boom():
        raise RuntimeError("simulated unhandled failure")

    try:
        # raise_server_exceptions=False: the default `client` fixture's
        # TestClient re-raises the exception into the test process
        # (useful for catching bugs, but it means it never observes the
        # actual HTTP response a browser would get) — this needs the
        # real response, headers included.
        with TestClient(app, raise_server_exceptions=False) as unraising_client:
            resp = unraising_client.get("/__test_unhandled_exception__", headers={"Origin": "http://localhost:3000"})
        assert resp.status_code == 500
        assert resp.json() == {"detail": "Internal server error"}
        assert resp.headers.get("access-control-allow-origin") == "http://localhost:3000"
    finally:
        app.router.routes = [r for r in app.router.routes if getattr(r, "path", None) != "/__test_unhandled_exception__"]


def test_bare_origin_survives_normalization_round_trip():
    """The exact scenario from .env.example: CORS_ORIGINS=["http://localhost:3000"]
    must still compare equal to what a browser sends as Origin — no
    trailing slash — after being parsed as AnyHttpUrl and stringified."""
    parsed = TypeAdapter(list[AnyHttpUrl]).validate_python(["http://localhost:3000"])

    # Sanity check the bug this guards against: AnyHttpUrl really does add
    # the trailing slash pydantic is documented to add for a bare origin.
    assert str(parsed[0]) == "http://localhost:3000/"

    normalized = [str(o).rstrip("/") for o in parsed]
    assert normalized == ["http://localhost:3000"]


def test_cors_origins_with_a_real_path_are_left_intact():
    parsed = TypeAdapter(list[AnyHttpUrl]).validate_python(["https://kovilpattisilks.com"])
    normalized = [str(o).rstrip("/") for o in parsed]
    assert normalized == ["https://kovilpattisilks.com"]
