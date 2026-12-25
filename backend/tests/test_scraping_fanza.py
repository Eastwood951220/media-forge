def test_legacy_provider_does_not_block_strm_config():
    from backend.app.modules.scraping.schemas import ScrapingConfig

    config = ScrapingConfig(metadata_sources=["fanza"], directory_id=3)
    assert config.directory_id == 3
    assert "metadata_sources" not in config.model_dump()
