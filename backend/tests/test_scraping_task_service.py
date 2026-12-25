from backend.app.modules.crawler.schedules.schemas import PostprocessConfig


def test_legacy_schedule_stops_after_strm_and_preserves_storage_only():
    assert PostprocessConfig(flow="scrape").flow == "strm"
    assert PostprocessConfig(flow="storage").flow == "storage"
    assert PostprocessConfig().flow == "strm"
