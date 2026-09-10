from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class BannerCreateIn(BaseModel):
    image_url: str
    link_url: str | None = None
    title: str
    start_date: datetime
    end_date: datetime
    sort_order: int = 0
    is_active: bool = True


class BannerUpdateIn(BaseModel):
    image_url: str | None = None
    link_url: str | None = None
    title: str | None = None
    start_date: datetime | None = None
    end_date: datetime | None = None
    sort_order: int | None = None
    is_active: bool | None = None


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
    slug: str = Field(..., min_length=1)
    title_en: str
    title_ta: str | None = None
    content_en: str
    content_ta: str | None = None


class CmsPageUpdateIn(BaseModel):
    title_en: str | None = None
    title_ta: str | None = None
    content_en: str | None = None
    content_ta: str | None = None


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
