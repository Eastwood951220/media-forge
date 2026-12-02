from backend.app.modules.sehuatang.scheduler import SehuatangScheduler


def test_missing_key_scheduler_is_disabled(monkeypatch):
    monkeypatch.delenv("FORUM_CREDENTIAL_KEY", raising=False)
    scheduler = SehuatangScheduler()
    scheduler.start()
    assert not scheduler.scheduler.running
    scheduler.shutdown()
