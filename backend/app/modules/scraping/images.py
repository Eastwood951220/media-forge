from __future__ import annotations

import logging
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from PIL import Image, ImageOps, UnidentifiedImageError

logger = logging.getLogger(__name__)

REQUEST_TIMEOUT_SECONDS = 30.0
MAX_IMAGE_BYTES = 20 * 1024 * 1024


@dataclass(frozen=True)
class ArtworkResult:
    written: int
    available: set[str]


def download_image(
    url: str,
    dest: Path,
    *,
    referer: str | None = None,
    transport: httpx.BaseTransport | None = None,
) -> bool:
    if not url:
        return False
    headers = {"User-Agent": "Mozilla/5.0"}
    if referer:
        headers["Referer"] = referer
    target = Path(dest)
    try:
        with httpx.Client(timeout=httpx.Timeout(REQUEST_TIMEOUT_SECONDS), transport=transport) as client:
            with client.stream("GET", url, headers=headers) as response:
                response.raise_for_status()
                content_type = response.headers.get("content-type", "")
                if not content_type.lower().startswith("image/"):
                    logger.warning("Skipping non-image artwork: url=%s type=%s", url, content_type)
                    return False
                chunks: list[bytes] = []
                total = 0
                for chunk in response.iter_bytes():
                    total += len(chunk)
                    if total > MAX_IMAGE_BYTES:
                        logger.warning("Skipping oversized artwork: url=%s", url)
                        return False
                    chunks.append(chunk)
    except Exception:
        logger.warning("Artwork download failed: url=%s", url, exc_info=True)
        return False

    temp = target.with_suffix(target.suffix + ".tmp")
    try:
        temp.write_bytes(b"".join(chunks))
        temp.replace(target)
    except OSError:
        logger.warning("Artwork write failed: path=%s", target, exc_info=True)
        try:
            temp.unlink(missing_ok=True)
        except OSError:
            logger.debug("Could not remove temp artwork file: path=%s", temp)
        return False
    return True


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


def _same_picture(left: bytes, right: bytes) -> bool:
    try:
        with Image.open(BytesIO(left)) as first, Image.open(BytesIO(right)) as second:
            ratio_a = first.width / first.height
            ratio_b = second.width / second.height
            if abs(ratio_a - ratio_b) > 0.1:
                return False
            # Preserve edges: a center crop can make different scenes compare equal.
            a = ImageOps.pad(first.convert("RGB"), (32, 32), method=Image.Resampling.LANCZOS)
            b = ImageOps.pad(second.convert("RGB"), (32, 32), method=Image.Resampling.LANCZOS)
            difference = sum(abs(x - y) for x, y in zip(a.tobytes(), b.tobytes())) / (32 * 32 * 3)
            return difference <= 6.0
    except (OSError, UnidentifiedImageError, ValueError, ZeroDivisionError):
        return False


def _save_image(path: Path, data: bytes) -> bool:
    temp = path.with_suffix(path.suffix + ".tmp")
    try:
        temp.write_bytes(data)
        temp.replace(path)
        return True
    except OSError:
        logger.warning("Artwork write failed: path=%s", path, exc_info=True)
        temp.unlink(missing_ok=True)
        return False


def _image_size(data: bytes) -> tuple[int, int] | None:
    try:
        with Image.open(BytesIO(data)) as image:
            return image.size
    except (OSError, UnidentifiedImageError, ValueError):
        return None


def _normalize_orientation(data: bytes) -> bytes:
    try:
        with Image.open(BytesIO(data)) as image:
            if image.getexif().get(274, 1) not in range(2, 9):
                return data
            corrected = ImageOps.exif_transpose(image).convert("RGB")
            output = BytesIO()
            corrected.save(output, format="JPEG", quality=95)
            return output.getvalue()
    except (OSError, UnidentifiedImageError, ValueError):
        return data


def _has_orientation(data: bytes, *, portrait: bool) -> bool:
    size = _image_size(data)
    return bool(size and (size[1] > size[0] if portrait else size[0] > size[1]))


def write_artwork(
    folder: Path,
    *,
    cover_url: str | None,
    source_cover_url: str | None = None,
    backdrop_urls: list[str],
    landscape_urls: list[str],
    prefer_preview_cover: bool = False,
    referer: str | None = None,
    cover_referer: str | None = None,
    transport: httpx.BaseTransport | None = None,
) -> ArtworkResult:
    folder = Path(folder)
    written = 0
    cache: dict[str, bytes | None] = {}

    def fetch(url: str, preferred_referer: str | None = None) -> bytes | None:
        if urlsplit(url).scheme not in {"http", "https"}:
            return None
        if url not in cache:
            data = _fetch_artwork(url, referer=preferred_referer or referer, transport=transport)
            cache[url] = _normalize_orientation(data) if data else None
        return cache[url]

    existing = {
        name: _normalize_orientation((folder / name).read_bytes())
        for name in ("folder.jpg", "backdrop.jpg", "landscape.jpg")
        if (folder / name).is_file()
    }

    def save_or_keep(filename: str, data: bytes | None, *, portrait: bool) -> bytes | None:
        nonlocal written
        target = folder / filename
        if data is not None and _save_image(target, data):
            written += 1
            return data
        if target.is_file():
            old = target.read_bytes()
            if _has_orientation(old, portrait=portrait):
                return old
            target.unlink(missing_ok=True)
            logger.info("Removed artwork with wrong orientation: path=%s", target)
        return None

    def preview_portrait() -> bytes | None:
        best: bytes | None = None
        best_area = 0
        for url in dict.fromkeys([*backdrop_urls, *landscape_urls]):
            if not url or not (data := fetch(url)):
                continue
            size = _image_size(data)
            if size and size[1] > size[0] and size[0] * size[1] > best_area:
                best, best_area = data, size[0] * size[1]
                if size[0] >= 400 and size[1] >= 600:
                    break
        return best

    portrait = preview_portrait() if prefer_preview_cover else None
    if portrait is None:
        for url in dict.fromkeys(url for url in (cover_url, source_cover_url) if url):
            data = fetch(url, cover_referer if url == cover_url else None)
            if data and _has_orientation(data, portrait=True):
                portrait = data
                break
    if portrait is None and not prefer_preview_cover:
        portrait = preview_portrait()
    if portrait is None:
        portrait = next(
            (data for data in (existing.get(name) for name in ("folder.jpg", "backdrop.jpg", "landscape.jpg"))
             if data and _has_orientation(data, portrait=True)),
            None,
        )
    save_or_keep("folder.jpg", portrait, portrait=True)

    scene_urls = list(dict.fromkeys(url for url in [*backdrop_urls, *landscape_urls] if url))
    cover_samples = [
        data for url in dict.fromkeys(url for url in (cover_url, source_cover_url) if url)
        if (data := fetch(url, cover_referer if url == cover_url else None))
    ]
    scenes: list[bytes] = []
    for url in scene_urls:
        data = fetch(url)
        if data and _has_orientation(data, portrait=False):
            if any(_same_picture(data, cover) for cover in cover_samples):
                continue
            scenes.append(data)
            if len(scenes) > 1 and not _same_picture(scenes[0], data):
                break
    if not scenes:
        for url in dict.fromkeys(url for url in (cover_url, source_cover_url) if url):
            data = fetch(url, cover_referer if url == cover_url else None)
            if data and _has_orientation(data, portrait=False):
                scenes.append(data)
                break
    if not scenes:
        scenes = [
            data for data in (existing.get(name) for name in ("backdrop.jpg", "landscape.jpg", "folder.jpg"))
            if data and _has_orientation(data, portrait=False)
        ]

    backdrop = save_or_keep("backdrop.jpg", scenes[0] if scenes else None, portrait=False)
    distinct_scene = next((data for data in scenes[1:] if backdrop and not _same_picture(data, backdrop)), None)
    landscape = distinct_scene or (scenes[0] if scenes else None)
    save_or_keep("landscape.jpg", landscape, portrait=False)

    available = {
        name for name, is_portrait in (("folder.jpg", True), ("backdrop.jpg", False), ("landscape.jpg", False))
        if (folder / name).is_file() and _has_orientation((folder / name).read_bytes(), portrait=is_portrait)
    }
    return ArtworkResult(written=written, available=available)
