"""Shared metadata classification for LTX releases."""

import re

LTX_TAG = "LTX破解"
CODE_VARIANT_PATTERN = r"-(UC|C|U)(?=[.\s_-]|$)"
# Both the Python matcher and PostgreSQL support this delimiter rule.
CHINESE_SUFFIX_PATTERN = r"-(UC|C|LTXC)([.\s_-]|$)"
_LTX_SUB = re.compile(r"ltxc(?:[^a-z0-9]|$)", re.IGNORECASE)


def is_ltx(name: str = "", tags: list[str] | None = None) -> bool:
    return "ltx" in (name or "").lower() or any("ltx" in tag.lower() for tag in (tags or []))


def has_ltx_subtitle(name: str = "", tags: list[str] | None = None) -> bool:
    return any(_LTX_SUB.search(value) for value in [name or "", *(tags or [])])


def has_chinese_code_suffix(name: str) -> bool:
    return bool(re.search(CHINESE_SUFFIX_PATTERN, name or "", re.IGNORECASE))
