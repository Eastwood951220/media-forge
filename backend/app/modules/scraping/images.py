from __future__ import annotations

import logging
from io import BytesIO

import httpx
from PIL import Image, UnidentifiedImageError

logger = logging.getLogger(__name__)

REQUEST_TIMEOUT_SECONDS = 30.0
MAX_IMAGE_BYTES = 20 * 1024 * 1024


def _fetch_artwork(
    url: str,
    *,
    referer: str | None,
    transport: httpx.BaseTransport | None,
) -> bytes | None:
    headers = {"User-Agent": "Mozilla/5.0"}
    if referer:
        headers["Referer"] = referer
    try:
        with httpx.Client(timeout=httpx.Timeout(REQUEST_TIMEOUT_SECONDS), transport=transport) as client:
            with client.stream("GET", url, headers=headers) as response:
                response.raise_for_status()
                if not response.headers.get("content-type", "").lower().startswith("image/"):
                    return None
                chunks: list[bytes] = []
                total = 0
                for chunk in response.iter_bytes():
                    total += len(chunk)
                    if total > MAX_IMAGE_BYTES:
                        logger.warning("Skipping oversized artwork: url=%s", url)
                        return None
                    chunks.append(chunk)
        data = b"".join(chunks)
        with Image.open(BytesIO(data)) as image:
            image.verify()
        return data
    except (httpx.HTTPError, OSError, UnidentifiedImageError, ValueError):
        logger.warning("Artwork fetch or decode failed: url=%s", url, exc_info=True)
        return None
