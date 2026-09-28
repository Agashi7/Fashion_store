import re
from datetime import datetime
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

_SLUG_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
# "admin" collides with GET /pages/admin (the staff-only page list, which
# FastAPI matches before the public GET /pages/{slug} route) — a page
# saved with this slug would be permanently unreachable at its own public
# URL. A pentest pass found this and the slug format hole below (mixed
# case, whitespace, "?"/"#"/"/" all silently accepted) together let one
# admin page edit alias or shadow a different, already-published page.
_RESERVED_SLUGS = {"admin"}


def _require_http_url(value: str | None, *, field_name: str) -> str | None:
    if value is None:
        return None
    if urlsplit(value).scheme.lower() not in ("http", "https"):
        raise ValueError(f"{field_name} must be an http:// or https:// URL")
    return value


class BannerCreateIn(BaseModel):
    image_url: str = Field(..., min_length=1, max_length=500)
    link_url: str | None = Field(default=None, max_length=500)
    title: str = Field(..., min_length=1, max_length=200)
    start_date: datetime
    end_date: datetime
    sort_order: int = 0
    is_active: bool = True

    @field_validator("image_url")
    @classmethod
    def _image_url_scheme(cls, v: str) -> str:
        return _require_http_url(v, field_name="image_url")  # type: ignore[return-value]

    @field_validator("link_url")
    @classmethod
    def _link_url_scheme(cls, v: str | None) -> str | None:
        return _require_http_url(v, field_name="link_url")


class BannerUpdateIn(BaseModel):
    image_url: str | None = Field(default=None, min_length=1, max_length=500)
    link_url: str | None = Field(default=None, max_length=500)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    start_date: datetime | None = None
    end_date: datetime | None = None
    sort_order: int | None = None
    is_active: bool | None = None

    # image_url/title/sort_order/is_active back NOT NULL columns — a
    # pentest pass found sending an explicit JSON `null` for any of them
    # (a valid value for these Optional fields, distinct from omitting
    # the key) passed validation here and then hit a raw, unhandled 500
    # from the database's own NOT NULL constraint instead of a clean 422.
    @field_validator("title", "sort_order", "is_active")
    @classmethod
    def _required_not_null(cls, v, info):
        if v is None:
            raise ValueError(f"{info.field_name} cannot be cleared to null")
        return v

    @field_validator("image_url")
    @classmethod
    def _image_url_not_null_and_scheme(cls, v: str | None) -> str:
        if v is None:
            raise ValueError("image_url cannot be cleared to null")
        return _require_http_url(v, field_name="image_url")  # type: ignore[return-value]

    @field_validator("link_url")
    @classmethod
    def _link_url_scheme(cls, v: str | None) -> str | None:
        return _require_http_url(v, field_name="link_url")


class BannerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    image_url: str
    link_url: str | None
    title: str
    start_date: datetime
    end_date: datetime
    sort_order: int
    is_active: bool


class CmsPageCreateIn(BaseModel):
    slug: str = Field(..., min_length=1, max_length=100)
    title_en: str = Field(..., min_length=1, max_length=200)
    title_ta: str | None = Field(default=None, max_length=200)
    content_en: str = Field(..., min_length=1)
    content_ta: str | None = None

    @field_validator("slug")
    @classmethod
    def _slug_format(cls, v: str) -> str:
        if not _SLUG_RE.match(v):
            raise ValueError(
                "slug must be lowercase letters, numbers, and hyphens only, with no leading/trailing "
                "hyphen (e.g. shipping-policy)"
            )
        if v in _RESERVED_SLUGS:
            raise ValueError(f'"{v}" is a reserved slug and cannot be used for a page')
        return v


class CmsPageUpdateIn(BaseModel):
    title_en: str | None = Field(default=None, min_length=1, max_length=200)
    title_ta: str | None = Field(default=None, max_length=200)
    content_en: str | None = Field(default=None, min_length=1)
    content_ta: str | None = None

    # title_en/content_en back NOT NULL columns — same explicit-null gap
    # as BannerUpdateIn above (title_ta/content_ta are genuinely nullable
    # in the DB, so null is left legal there — it's how staff clear a
    # page's Tamil translation back out).
    @field_validator("title_en", "content_en")
    @classmethod
    def _required_not_null(cls, v, info):
        if v is None:
            raise ValueError(f"{info.field_name} cannot be cleared to null")
        return v


class CmsPageAdminOut(BaseModel):
    """Both languages, raw — for the admin editor screen."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    slug: str
    title_en: str
    title_ta: str | None
    content_en: str
    content_ta: str | None
    updated_at: datetime


class CmsPagePublicOut(BaseModel):
    """One resolved language — for the storefront."""

    slug: str
    title: str
    content: str
    updated_at: datetime


# --- Contact Us submissions (F19) -------------------------------------------


class ContactMessageIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    email: EmailStr
    phone: str | None = Field(default=None, max_length=20)
    message: str = Field(..., min_length=1, max_length=5000)


class ContactMessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    email: str
    phone: str | None
    message: str
    is_read: bool
    created_at: datetime


class ContactMessageUpdateIn(BaseModel):
    is_read: bool
