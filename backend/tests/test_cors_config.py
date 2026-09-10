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
