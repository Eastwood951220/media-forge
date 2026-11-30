from pathlib import Path
from io import BytesIO

import httpx
from PIL import Image, ImageDraw

from backend.app.modules.scraping.images import download_image, write_artwork


def _transport(content: bytes, content_type: str, status: int = 200) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, content=content, headers={"content-type": content_type})
    return httpx.MockTransport(handler)


def test_download_image_writes_the_file(tmp_path: Path) -> None:
    dest = tmp_path / "folder.jpg"
    ok = download_image("https://example.com/a.jpg", dest, transport=_transport(b"jpeg-bytes", "image/jpeg"))
    assert ok is True
    assert dest.read_bytes() == b"jpeg-bytes"
    assert not list(tmp_path.glob("*.tmp"))


def test_download_image_rejects_non_image_content(tmp_path: Path) -> None:
    dest = tmp_path / "folder.jpg"
    ok = download_image("https://example.com/a", dest, transport=_transport(b"<html>", "text/html"))
    assert ok is False
    assert not dest.exists()


def test_download_image_handles_http_errors(tmp_path: Path) -> None:
    dest = tmp_path / "folder.jpg"
    ok = download_image("https://example.com/a.jpg", dest, transport=_transport(b"", "image/jpeg", status=404))
    assert ok is False
    assert not dest.exists()


def test_download_image_rejects_oversized_content(tmp_path: Path, monkeypatch) -> None:
    from backend.app.modules.scraping import images

    monkeypatch.setattr(images, "MAX_IMAGE_BYTES", 4)
    dest = tmp_path / "folder.jpg"
    ok = download_image("https://example.com/a.jpg", dest, transport=_transport(b"12345", "image/jpeg"))
    assert ok is False
    assert not dest.exists()


def test_write_artwork_writes_available_images(tmp_path: Path) -> None:
    transport = _transport(_jpeg("cover"), "image/jpeg")
    result = write_artwork(
        tmp_path,
        cover_url="https://example.com/cover.jpg",
        backdrop_urls=["https://example.com/backdrop.jpg"],
        landscape_urls=[],
        transport=transport,
    )
    assert result.written == 1
    assert (tmp_path / "folder.jpg").exists()
    assert not (tmp_path / "backdrop.jpg").exists()
    assert not (tmp_path / "landscape.jpg").exists()


def _jpeg(scene: str, size: tuple[int, int] = (160, 100)) -> bytes:
    if scene == "cover" and size == (160, 100):
        size = (100, 160)
    image = Image.new("RGB", size, "white")
    draw = ImageDraw.Draw(image)
    color = "red" if scene == "cover" else "blue"
    draw.rectangle((10, 10, size[0] // 2, size[1] // 2), fill=color)
    buffer = BytesIO()
    image.save(buffer, format="JPEG", quality=95)
    return buffer.getvalue()


def test_write_artwork_assigns_portrait_folder_and_landscape_scenes(tmp_path: Path) -> None:
    images = {
        "/cover.jpg": _jpeg("cover", (800, 538)),
        "/small-portrait.jpg": _jpeg("scene-a", (147, 200)),
        "/portrait.jpg": _jpeg("scene-a", (534, 800)),
        "/wide.jpg": _jpeg("scene-b", (800, 534)),
    }
    transport = httpx.MockTransport(lambda request: httpx.Response(
        200, content=images[request.url.path], headers={"content-type": "image/jpeg"},
    ))

    result = write_artwork(
        tmp_path,
        cover_url="https://example.com/cover.jpg",
        backdrop_urls=["https://example.com/small-portrait.jpg", "https://example.com/portrait.jpg", "https://example.com/wide.jpg"],
        landscape_urls=["https://example.com/small-portrait.jpg", "https://example.com/portrait.jpg", "https://example.com/wide.jpg"],
        transport=transport,
    )

    assert result.available == {"folder.jpg", "backdrop.jpg", "landscape.jpg"}
    assert (tmp_path / "folder.jpg").read_bytes() == images["/portrait.jpg"]
    assert (tmp_path / "backdrop.jpg").read_bytes() == images["/wide.jpg"]
    assert (tmp_path / "landscape.jpg").read_bytes() == images["/wide.jpg"]


def test_write_artwork_prefers_larger_javdb_preview_cover(tmp_path: Path) -> None:
    images = {
        "/cover.jpg": _jpeg("cover", (400, 600)),
        "/small.jpg": _jpeg("scene-a", (147, 200)),
        "/large.jpg": _jpeg("scene-a", (534, 800)),
        "/wide.jpg": _jpeg("scene-b", (800, 534)),
    }
    transport = httpx.MockTransport(lambda request: httpx.Response(
        200, content=images[request.url.path], headers={"content-type": "image/jpeg"},
    ))

    result = write_artwork(
        tmp_path,
        cover_url="https://example.com/cover.jpg",
        backdrop_urls=["#preview-video", "https://example.com/small.jpg", "https://example.com/large.jpg", "https://example.com/wide.jpg"],
        landscape_urls=[],
        prefer_preview_cover=True,
        transport=transport,
    )

    assert "folder.jpg" in result.available
    assert (tmp_path / "folder.jpg").read_bytes() == images["/large.jpg"]


def test_write_artwork_skips_landscape_preview_that_is_resized_cover(tmp_path: Path) -> None:
    images = {
        "/cover.jpg": _jpeg("cover", (800, 538)),
        "/portrait.jpg": _jpeg("scene-a", (534, 800)),
        "/cover-resized.jpg": _jpeg("cover", (800, 534)),
        "/scene.jpg": Image.new("RGB", (800, 534), "green"),
    }
    buffer = BytesIO()
    images["/scene.jpg"].save(buffer, format="JPEG")
    images["/scene.jpg"] = buffer.getvalue()
    transport = httpx.MockTransport(lambda request: httpx.Response(
        200, content=images[request.url.path], headers={"content-type": "image/jpeg"},
    ))

    result = write_artwork(
        tmp_path,
        cover_url="https://example.com/cover.jpg",
        backdrop_urls=["https://example.com/portrait.jpg", "https://example.com/cover-resized.jpg", "https://example.com/scene.jpg"],
        landscape_urls=["https://example.com/portrait.jpg", "https://example.com/cover-resized.jpg", "https://example.com/scene.jpg"],
        transport=transport,
    )

    assert result.available == {"folder.jpg", "backdrop.jpg", "landscape.jpg"}
    assert (tmp_path / "backdrop.jpg").read_bytes() == images["/scene.jpg"]
    assert (tmp_path / "landscape.jpg").read_bytes() == images["/scene.jpg"]


def test_write_artwork_normalizes_exif_rotation_before_saving(tmp_path: Path) -> None:
    image = Image.new("RGB", (800, 538), "red")
    exif = image.getexif()
    exif[274] = 6
    buffer = BytesIO()
    image.save(buffer, format="JPEG", exif=exif)

    result = write_artwork(
        tmp_path,
        cover_url="https://example.com/rotated.jpg",
        backdrop_urls=[],
        landscape_urls=[],
        transport=_transport(buffer.getvalue(), "image/jpeg"),
    )

    assert "folder.jpg" in result.available
    with Image.open(tmp_path / "folder.jpg") as saved:
        assert saved.size == (538, 800)
        assert saved.getexif().get(274, 1) == 1


def test_write_artwork_corrects_existing_wrong_orientations(tmp_path: Path) -> None:
    (tmp_path / "folder.jpg").write_bytes(_jpeg("cover", (800, 538)))
    (tmp_path / "backdrop.jpg").write_bytes(_jpeg("scene-a", (534, 800)))
    (tmp_path / "landscape.jpg").write_bytes(_jpeg("scene-a", (534, 800)))
    images = {"/portrait.jpg": _jpeg("cover", (534, 800)), "/wide.jpg": _jpeg("scene-b", (800, 534))}
    transport = httpx.MockTransport(lambda request: httpx.Response(
        200, content=images[request.url.path], headers={"content-type": "image/jpeg"},
    ))

    result = write_artwork(
        tmp_path,
        cover_url="https://example.com/portrait.jpg",
        backdrop_urls=["https://example.com/wide.jpg"],
        landscape_urls=["https://example.com/wide.jpg"],
        transport=transport,
    )

    assert result.available == {"folder.jpg", "backdrop.jpg", "landscape.jpg"}
    assert (tmp_path / "folder.jpg").read_bytes() == images["/portrait.jpg"]
    assert (tmp_path / "backdrop.jpg").read_bytes() == images["/wide.jpg"]
    assert (tmp_path / "landscape.jpg").read_bytes() == images["/wide.jpg"]


def test_write_artwork_reuses_swapped_existing_images_when_downloads_fail(tmp_path: Path) -> None:
    portrait = _jpeg("cover", (534, 800))
    wide = _jpeg("scene-a", (800, 534))
    (tmp_path / "folder.jpg").write_bytes(wide)
    (tmp_path / "backdrop.jpg").write_bytes(portrait)
    (tmp_path / "landscape.jpg").write_bytes(portrait)

    result = write_artwork(
        tmp_path,
        cover_url="https://example.com/missing.jpg",
        backdrop_urls=[],
        landscape_urls=[],
        transport=_transport(b"", "image/jpeg", status=404),
    )

    assert result.available == {"folder.jpg", "backdrop.jpg", "landscape.jpg"}
    assert (tmp_path / "folder.jpg").read_bytes() == portrait
    assert (tmp_path / "backdrop.jpg").read_bytes() == wide
    assert (tmp_path / "landscape.jpg").read_bytes() == wide


def test_write_artwork_skips_resized_cover_then_uses_distinct_previews(tmp_path: Path) -> None:
    content = {
        "/cover.jpg": _jpeg("cover"),
        "/cover-large.jpg": _jpeg("cover", (200, 320)),
        "/scene-a.jpg": _jpeg("scene-a"),
        "/scene-b.jpg": Image.new("RGB", (160, 100), "green"),
    }
    green = BytesIO()
    content["/scene-b.jpg"].save(green, format="JPEG")
    content["/scene-b.jpg"] = green.getvalue()
    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=content[request.url.path], headers={"content-type": "image/jpeg"}))

    result = write_artwork(
        tmp_path, cover_url="https://example.com/cover.jpg",
        backdrop_urls=["https://example.com/cover-large.jpg", "https://example.com/scene-a.jpg", "https://example.com/scene-b.jpg"],
        landscape_urls=["https://example.com/cover-large.jpg", "https://example.com/scene-a.jpg", "https://example.com/scene-b.jpg"],
        transport=transport,
    )

    assert result.available == {"folder.jpg", "backdrop.jpg", "landscape.jpg"}
    assert (tmp_path / "backdrop.jpg").read_bytes() == content["/scene-a.jpg"]
    assert (tmp_path / "landscape.jpg").read_bytes() == content["/scene-b.jpg"]


def test_write_artwork_repairs_existing_slot_with_wrong_orientation(tmp_path: Path) -> None:
    (tmp_path / "folder.jpg").write_bytes(_jpeg("cover"))
    (tmp_path / "backdrop.jpg").write_bytes(_jpeg("cover", (200, 320)))
    (tmp_path / "landscape.jpg").write_bytes(_jpeg("scene-a"))

    result = write_artwork(tmp_path, cover_url=None, backdrop_urls=[], landscape_urls=[])

    assert result.available == {"folder.jpg", "backdrop.jpg", "landscape.jpg"}
    assert (tmp_path / "backdrop.jpg").read_bytes() == (tmp_path / "landscape.jpg").read_bytes()
    assert (tmp_path / "landscape.jpg").exists()


def test_write_artwork_preserves_existing_unique_slot_on_download_failure(tmp_path: Path) -> None:
    original = _jpeg("scene-a")
    (tmp_path / "backdrop.jpg").write_bytes(original)
    transport = _transport(b"", "image/jpeg", status=500)

    result = write_artwork(
        tmp_path, cover_url="https://example.com/cover.jpg",
        backdrop_urls=["https://example.com/broken.jpg"], landscape_urls=[], transport=transport,
    )

    assert result.available == {"backdrop.jpg", "landscape.jpg"}
    assert (tmp_path / "backdrop.jpg").read_bytes() == original
    assert (tmp_path / "landscape.jpg").read_bytes() == original


def test_write_artwork_uses_original_source_referer_for_saved_cover(tmp_path: Path) -> None:
    referers: dict[str, str | None] = {}

    def handle(request: httpx.Request) -> httpx.Response:
        referers[request.url.path] = request.headers.get("referer")
        content = _jpeg("cover") if request.url.path == "/cover.jpg" else _jpeg("scene-a")
        return httpx.Response(200, content=content, headers={"content-type": "image/jpeg"})

    write_artwork(
        tmp_path, cover_url="https://javdb.example/cover.jpg",
        backdrop_urls=["https://dmm.example/scene.jpg"], landscape_urls=[],
        cover_referer="https://javdb.com/", referer="https://video.dmm.co.jp/",
        transport=httpx.MockTransport(handle),
    )

    assert referers == {"/cover.jpg": "https://javdb.com/", "/scene.jpg": "https://video.dmm.co.jp/"}


def test_write_artwork_does_not_confuse_different_colors_with_equal_luminance(tmp_path: Path) -> None:
    def jpeg(color: tuple[int, int, int]) -> bytes:
        buffer = BytesIO()
        size = (100, 160) if color == (255, 0, 0) else (160, 100)
        Image.new("RGB", size, color).save(buffer, format="JPEG", quality=95)
        return buffer.getvalue()

    data = {"/cover.jpg": jpeg((255, 0, 0)), "/other.jpg": jpeg((0, 130, 0))}
    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=data[request.url.path], headers={"content-type": "image/jpeg"}))

    result = write_artwork(
        tmp_path, cover_url="https://example.com/cover.jpg",
        backdrop_urls=["https://example.com/other.jpg"], landscape_urls=[], transport=transport,
    )

    assert result.available == {"folder.jpg", "backdrop.jpg", "landscape.jpg"}


def test_write_artwork_preserves_existing_scene_when_only_edges_differ(tmp_path: Path) -> None:
    def edged(color: str, size: tuple[int, int]) -> bytes:
        image = Image.new("RGB", size, "gray")
        ImageDraw.Draw(image).rectangle((0, 0, min(85, size[0] - 1), size[1] - 1), fill=color)
        buffer = BytesIO()
        image.save(buffer, format="JPEG", quality=95)
        return buffer.getvalue()

    (tmp_path / "folder.jpg").write_bytes(edged("red", (100, 300)))
    (tmp_path / "backdrop.jpg").write_bytes(edged("blue", (300, 100)))

    result = write_artwork(tmp_path, cover_url=None, backdrop_urls=[], landscape_urls=[])

    assert result.available == {"folder.jpg", "backdrop.jpg", "landscape.jpg"}


def test_write_artwork_excludes_source_cover_like_sample_when_preserving_db_cover(tmp_path: Path) -> None:
    urls = {
        "/db.jpg": _jpeg("scene-a", (100, 160)),
        "/source-cover.jpg": _jpeg("cover"),
        "/source-cover-large.jpg": _jpeg("cover", (200, 320)),
        "/actual-scene.jpg": Image.new("RGB", (160, 100), "green"),
    }
    buffer = BytesIO()
    urls["/actual-scene.jpg"].save(buffer, format="JPEG")
    urls["/actual-scene.jpg"] = buffer.getvalue()
    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=urls[request.url.path], headers={"content-type": "image/jpeg"}))

    result = write_artwork(
        tmp_path, cover_url="https://db/db.jpg", source_cover_url="https://source/source-cover.jpg",
        backdrop_urls=["https://source/source-cover-large.jpg", "https://source/actual-scene.jpg"],
        landscape_urls=[], transport=transport,
    )

    assert result.available == {"folder.jpg", "backdrop.jpg", "landscape.jpg"}
    assert (tmp_path / "backdrop.jpg").read_bytes() == urls["/actual-scene.jpg"]

