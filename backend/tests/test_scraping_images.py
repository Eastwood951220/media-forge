import pytest

from backend.app.modules.scraping.scan import judge_folder


@pytest.mark.parametrize("exists", [True, False])
def test_directory_check_never_writes_images(tmp_path, exists):
    (tmp_path / "movie.strm").write_text("https://example.test")
    target = tmp_path / "folder.jpg"
    if exists:
        target.write_bytes(b"external metadata")
    judge_folder(tmp_path)
    assert target.exists() == exists
    if exists:
        assert target.read_bytes() == b"external metadata"
