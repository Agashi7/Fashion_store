"""Bilingual (English/Tamil) fallback helper.

Ref: Master Plan WP04-T21 done-when — "Missing Tamil content falls back to
English rather than a blank field." Every bilingual field pair in the
catalog follows the `<field>` / `<field>_ta` naming convention; this is the
one place that fallback rule is implemented, so it can never be
accidentally skipped in one serializer and not another.
"""
from typing import Literal

Language = Literal["en", "ta"]


def localized(obj: object, field: str, lang: Language) -> str | None:
    """Return `obj.<field>` for English, or `obj.<field>_ta` for Tamil —
    falling back to the English value whenever the Tamil one is missing or
    blank, never a blank field."""
    english_value = getattr(obj, field, None)
    if lang == "en":
        return english_value
    tamil_value = getattr(obj, f"{field}_ta", None)
    return tamil_value or english_value
