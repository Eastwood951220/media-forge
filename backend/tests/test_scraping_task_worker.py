def test_old_job_context_does_not_publish_task_links():
    from types import SimpleNamespace
    from backend.app.modules.scraping.linkage.service import serialize_job

    job = SimpleNamespace(id="1", status="queued", step="scan", source_key=None,
                          source_storage_task_id=None, movie_ids=[], error_message=None,
                          created_at=None, next_run_at=None, finished_at=None,
                          context={"scraping_task_ids": ["old"]})
    assert "scraping_task_ids" not in serialize_job(job)
