"""Storage completion registers durable linkage in its final database transaction.

The former drain callback is kept as a wake-up entry point for storage workers.
"""


def schedule_strm_after_storage_drain(runtime, *, is_worker_idle) -> None:
    from backend.app.modules.scraping.linkage.worker import linkage_worker
    linkage_worker.start()
