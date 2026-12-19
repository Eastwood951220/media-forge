"""Identify supported download-link protocols without changing their hashes."""

import re


def ed2k_file_hash(url: str | None) -> str:
    """Return the ED2K hash from a valid file link (not a BT info hash)."""
    if not isinstance(url, str):
        return ""
    parts = url.strip().split("|")
    if (
        len(parts) >= 6
        and parts[0].lower() == "ed2k://"
        and parts[1].lower() == "file"
        and bool(parts[2])
        and parts[3].isdigit()
        and re.fullmatch(r"[a-fA-F0-9]{32}", parts[4])
        and parts[-1] == "/"
    ):
        return parts[4].lower()
    return ""


def is_supported_download_link(url: str | None) -> bool:
    if not isinstance(url, str):
        return False
    value = url.strip()
    return value.lower().startswith("magnet:?") or bool(ed2k_file_hash(value))
