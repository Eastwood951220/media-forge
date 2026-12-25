def test_legacy_provider_settings_do_not_reach_public_config(tmp_path):
    from backend.app.modules.scraping.config import ScrapingConfigService

    path = tmp_path / "scraping.conf"
    path.write_text("metatube_url=http://legacy\nmetatube_token=secret\nmetadata_sources=[]\n")
    service = ScrapingConfigService(config_file=path)
    for config in (service.get_raw_config(), service.get_public_config()):
        assert not {"metatube_url", "metatube_token", "metadata_sources"} & config.keys()
