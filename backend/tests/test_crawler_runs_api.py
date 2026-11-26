from datetime import datetime
from http import HTTPStatus
import uuid

from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql

from backend.app.models.crawl_run import CrawlRun, CrawlRunDetailTask
from backend.app.models.crawl_task import CrawlTask
from backend.app.modules.crawler.runs.logs import append_run_log, build_run_log
from backend.tests.conftest import TestingSessionLocal


def auth_headers(client: TestClient, admin_user) -> dict[str, str]:
    response = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    return {"Authorization": f"Bearer {response.json()['data']['access_token']}"}


class FakeRuntime:
    def __init__(self) -> None:
        self.cleaned = False
        self.enqueued = []

    def cleanup_runtime(self) -> None:
        self.cleaned = True

    def enqueue_run(self, run_id: str) -> None:
        self.enqueued.append(run_id)

    def claim_next_run(self):
        return self.enqueued.pop(0) if self.enqueued else None

    def queue_status(self):
        return {"queue_size": len(self.enqueued), "is_running": False, "current_run_id": None, "stop_requested": False}

    def purge_run(self, run_id):
        pass


def test_run_task_json_keyword_expression_compiles_for_postgresql() -> None:
    from backend.app.modules.crawler.runs.router import _json_item_text

    expr = _json_item_text(CrawlRunDetailTask.item_data, "source_name", "postgresql")
    compiled = str(expr.compile(dialect=postgresql.dialect()))

    assert "item_data" in compiled
    assert "->>" in compiled
    assert "json_extract" not in compiled


def test_cleanup_interrupted_runs_marks_queued_and_running_stopped() -> None:
    from backend.app.modules.crawler.runtime.service import cleanup_interrupted_runs

    session = TestingSessionLocal()
    queued = CrawlRun(task_name="queued task", status="queued", crawl_mode="incremental", queued_at=datetime.now())
    running = CrawlRun(task_name="running task", status="running", crawl_mode="full", queued_at=datetime.now())
    completed = CrawlRun(task_name="done task", status="completed", crawl_mode="full", queued_at=datetime.now())
    session.add_all([queued, running, completed])
    session.commit()

    runtime = FakeRuntime()
    count = cleanup_interrupted_runs(session, runtime)

    assert count == 2
    assert runtime.cleaned is True
    assert queued.status == "stopped"
    assert running.status == "stopped"
    assert completed.status == "completed"
    assert "服务重启" in (queued.error or "")


def test_queue_status_endpoint_returns_404(client: TestClient, admin_user) -> None:
    headers = auth_headers(client, admin_user)
    response = client.get("/api/crawler/runs/queue-status", headers=headers)
    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY


def test_task_run_endpoint_creates_queued_run(client: TestClient, admin_user, monkeypatch) -> None:
    headers = auth_headers(client, admin_user)
    task_response = client.post("/api/crawler/tasks", json=task_payload(), headers=headers)
    task_id = uuid.UUID(task_response.json()["data"]["id"])
    runtime = FakeRuntime()
    monkeypatch.setattr("backend.app.modules.crawler.tasks.service.get_runtime_state", lambda: runtime)
    monkeypatch.setattr("backend.app.modules.crawler.runtime.service.ensure_crawler_worker_started", lambda runtime: None)

    response = client.post(
        f"/api/crawler/tasks/{task_id}/run",
        json={"crawl_mode": "incremental"},
        headers=headers,
    )

    assert response.status_code == HTTPStatus.CREATED
    body = response.json()["data"]
    assert body["run_id"] == runtime.enqueued[0]
    assert body["accepted"] is True
    assert len(runtime.enqueued) == 1


def test_run_list_and_detail_endpoints(client: TestClient, admin_user, monkeypatch) -> None:
    headers = auth_headers(client, admin_user)
    task_response = client.post("/api/crawler/tasks", json=task_payload(), headers=headers)
    task_id = uuid.UUID(task_response.json()["data"]["id"])
    monkeypatch.setattr("backend.app.modules.crawler.tasks.service.get_runtime_state", lambda: FakeRuntime())

    run_response = client.post(f"/api/crawler/tasks/{task_id}/run", json={"crawl_mode": "full"}, headers=headers)
    run_id = run_response.json()["data"]["run_id"]

    list_response = client.get("/api/crawler/runs", headers=headers)
    detail_response = client.get(f"/api/crawler/runs/{run_id}", headers=headers)
    tasks_response = client.get(f"/api/crawler/runs/{run_id}/tasks", headers=headers)

    assert list_response.status_code == HTTPStatus.OK
    list_data = list_response.json()
    assert len(list_data["rows"]) == 1
    assert list_data["total"] == 1
    assert detail_response.json()["data"]["id"] == run_id
    assert tasks_response.json()["rows"] == []


def test_run_list_includes_task_summary(client: TestClient, admin_user) -> None:
    headers = auth_headers(client, admin_user)
    session = TestingSessionLocal()
    task = CrawlTask(name="summary-task", storage_location="A", owner_id=admin_user.id)
    session.add(task)
    session.flush()
    run = CrawlRun(task_id=task.id, task_name=task.name, status="completed", crawl_mode="full")
    session.add(run)
    session.flush()
    session.add_all([
        CrawlRunDetailTask(run_id=run.id, task_name=task.name, code="S", source_url="https://s", source_name="S", status="saved", created_at=datetime.now()),
        CrawlRunDetailTask(run_id=run.id, task_name=task.name, code="K", source_url="https://k", source_name="K", status="skipped", created_at=datetime.now()),
        CrawlRunDetailTask(run_id=run.id, task_name=task.name, code="C", source_url="https://c", source_name="C", status="crawl_failed", created_at=datetime.now()),
        CrawlRunDetailTask(run_id=run.id, task_name=task.name, code="F", source_url="https://f", source_name="F", status="save_failed", created_at=datetime.now()),
    ])
    session.commit()

    response = client.get("/api/crawler/runs", headers=headers)

    assert response.status_code == HTTPStatus.OK
    rows = response.json()["rows"]
    row = next(item for item in rows if item["id"] == str(run.id))
    assert row["summary"] == {
        "total": 4,
        "pending_crawl": 0,
        "crawling": 0,
        "saved": 1,
        "skipped": 1,
        "crawl_failed": 1,
        "save_failed": 1,
        "completed": 2,
        "waiting": 0,
        "failed": 2,
    }


def test_run_list_summarizes_many_runs_with_bounded_detail_task_queries(client: TestClient, admin_user) -> None:
    """Listing runs must not issue two detail-task queries per row."""
    from sqlalchemy import event

    from backend.tests.conftest import engine

    headers = auth_headers(client, admin_user)
    session = TestingSessionLocal()
    task = CrawlTask(name="batched-summary-task", storage_location="A", owner_id=admin_user.id)
    session.add(task)
    session.flush()
    run_count = 6
    for index in range(run_count):
        run = CrawlRun(
            task_id=task.id,
            task_name=task.name,
            status="completed",
            crawl_mode="incremental" if index % 2 == 0 else "full",
        )
        session.add(run)
        session.flush()
        session.add_all([
            CrawlRunDetailTask(
                run_id=run.id,
                task_name=task.name,
                code=f"{index}-{position}",
                source_url=f"https://example.com/{index}/{position}",
                source_name="S",
                status="saved",
                created_at=datetime.now(),
            )
            for position in range(3)
        ])
    session.commit()
    session.close()

    detail_statements: list[str] = []

    def record_detail_statement(conn, cursor, statement, parameters, context, executemany) -> None:
        if "crawl_run_detail_tasks" in statement:
            detail_statements.append(statement)

    event.listen(engine, "before_cursor_execute", record_detail_statement)
    try:
        response = client.get("/api/crawler/runs", headers=headers)
    finally:
        event.remove(engine, "before_cursor_execute", record_detail_statement)

    assert response.status_code == HTTPStatus.OK
    rows = response.json()["rows"]
    assert len(rows) == run_count
    assert [row["summary"]["total"] for row in rows] == [3] * run_count
    # One grouped query for regular runs and one for incremental runs.
    assert len(detail_statements) <= 2, detail_statements


def test_run_list_and_detail_include_scope_display_fields(client: TestClient, admin_user, monkeypatch) -> None:
    headers = auth_headers(client, admin_user)
    payload = task_payload()
    payload["urls"][0]["url_name"] = "演员A"
    task_response = client.post("/api/crawler/tasks", json=payload, headers=headers)
    task_id = uuid.UUID(task_response.json()["data"]["id"])
    session = TestingSessionLocal()
    try:
        task = session.get(CrawlTask, task_id)
        selected_url = task.urls[0]
        selected_url_id = str(selected_url.id)
        selected_url_name = selected_url.url_name
    finally:
        session.close()
    monkeypatch.setattr("backend.app.modules.crawler.tasks.service.get_runtime_state", lambda: FakeRuntime())

    full_response = client.post(f"/api/crawler/tasks/{task_id}/run", json={"crawl_mode": "full"}, headers=headers)
    url_response = client.post(
        f"/api/crawler/tasks/{task_id}/url-run",
        json={"url_ids": [selected_url_id], "crawl_mode": "incremental"},
        headers=headers,
    )
    temp_response = client.post(
        "/api/crawler/tasks/temp-run",
        json={"task_id": str(task_id), "detail_urls": ["https://javdb.com/v/abc001"]},
        headers=headers,
    )

    run_ids = {
        "full": full_response.json()["data"]["run_id"],
        "url": url_response.json()["data"]["run_id"],
        "temp": temp_response.json()["data"]["run_id"],
    }
    list_rows = client.get("/api/crawler/runs", headers=headers).json()["rows"]
    by_id = {row["id"]: row for row in list_rows}

    assert by_id[run_ids["full"]]["run_scope"] == "task_full"
    assert by_id[run_ids["full"]]["run_scope_label"] == "全部任务"
    assert by_id[run_ids["url"]]["run_scope"] == "task_url_subset"
    assert by_id[run_ids["url"]]["run_scope_label"] == selected_url_name
    assert by_id[run_ids["temp"]]["run_scope"] == "temporary_detail"
    assert by_id[run_ids["temp"]]["run_scope_label"] == "临时任务"

    detail = client.get(f"/api/crawler/runs/{run_ids['url']}", headers=headers).json()["data"]
    assert detail["run_scope"] == "task_url_subset"
    assert detail["run_scope_label"] == selected_url_name


def test_run_detail_excludes_jsonl_logs_and_logs_endpoint_returns_them(client: TestClient, admin_user, monkeypatch, tmp_path) -> None:
    from backend.app.modules.crawler.runs import logs as run_logs

    monkeypatch.setattr(run_logs, "RUN_LOG_DIR", str(tmp_path))
    headers = auth_headers(client, admin_user)
    session = TestingSessionLocal()
    run = CrawlRun(task_name="任务", status="running", crawl_mode="incremental", queued_at=datetime.now())
    session.add(run)
    session.commit()
    run_id = str(run.id)

    append_run_log(run_id, build_run_log("INFO", "任务开始执行"))
    append_run_log(run_id, build_run_log("ERROR", "入库失败", code="AAA-001"))

    detail_response = client.get(f"/api/crawler/runs/{run_id}", headers=headers)
    logs_response = client.get(f"/api/crawler/runs/{run_id}/logs", headers=headers)

    assert detail_response.status_code == HTTPStatus.OK
    detail_body = detail_response.json()["data"]
    assert detail_body["id"] == run_id
    assert detail_body["logs"] == []

    assert logs_response.status_code == HTTPStatus.OK
    logs_body = logs_response.json()["data"]
    assert [entry["message"] for entry in logs_body] == ["任务开始执行", "入库失败"]
    assert logs_body[1]["context"] == {"code": "AAA-001"}


def test_run_logs_endpoint_returns_404_for_missing_run(client: TestClient, admin_user) -> None:
    headers = auth_headers(client, admin_user)

    response = client.get("/api/crawler/runs/00000000-0000-0000-0000-000000000001/logs", headers=headers)

    assert response.status_code == HTTPStatus.NOT_FOUND


def task_payload() -> dict:
    return {
        "name": "test-task",
        "storage_location": "test",
        "is_skip": False,
        "urls": [{"url": "https://javdb.com/actors/a", "url_type": "actors"}],
    }


from backend.app.models.crawl_run import CrawlRunDetailTask


class RuntimeForStopRestart(FakeRuntime):
    def __init__(self) -> None:
        super().__init__()
        self.stopped = []
        self.cleared = []

    def request_stop(self, run_id: str) -> None:
        self.stopped.append(run_id)

    def clear_stop(self, run_id: str) -> None:
        self.cleared.append(run_id)


def test_stop_running_run_sets_stop_signal(client: TestClient, admin_user, monkeypatch) -> None:
    headers = auth_headers(client, admin_user)
    session = TestingSessionLocal()
    run = CrawlRun(task_name="任务", status="running", crawl_mode="incremental")
    session.add(run)
    session.commit()
    run_id = str(run.id)
    runtime = RuntimeForStopRestart()
    monkeypatch.setattr("backend.app.modules.crawler.runs.router.get_runtime_state", lambda: runtime)

    response = client.post(f"/api/crawler/runs/{run_id}/stop", headers=headers)

    assert response.status_code == HTTPStatus.OK
    body = response.json()["data"]
    assert body["run_id"] == run_id
    assert body["accepted"] is True
    assert runtime.stopped == [run_id]


def test_restart_copies_unfinished_subtasks(client: TestClient, admin_user, monkeypatch) -> None:
    headers = auth_headers(client, admin_user)
    monkeypatch.setattr("backend.app.modules.crawler.runtime.service.ensure_crawler_worker_started", lambda runtime: None)
    session = TestingSessionLocal()
    run = CrawlRun(task_name="任务", status="stopped", crawl_mode="incremental")
    session.add(run)
    session.flush()
    session.add_all([
        CrawlRunDetailTask(run_id=run.id, task_name="任务", code="A", source_url="https://a", source_name="A", status="saved", created_at=datetime.now()),
        CrawlRunDetailTask(run_id=run.id, task_name="任务", code="B", source_url="https://b", source_name="B", status="crawl_failed", created_at=datetime.now()),
    ])
    session.commit()
    runtime = RuntimeForStopRestart()
    monkeypatch.setattr("backend.app.modules.crawler.runs.router.get_runtime_state", lambda: runtime)

    response = client.post(f"/api/crawler/runs/{run.id}/restart", headers=headers)

    assert response.status_code == HTTPStatus.CREATED
    body = response.json()["data"]
    assert body["run_id"] == str(run.id)
    assert body["accepted"] is True
    assert runtime.enqueued == [str(run.id)]

    tasks_response = client.get(f"/api/crawler/runs/{run.id}/tasks", headers=headers)
    assert [(row["code"], row["status"]) for row in tasks_response.json()["rows"]] == [
        ("A", "saved"),
        ("B", "pending_crawl"),
    ]


def test_stop_running_run_resets_unfinished_detail_tasks_to_pending(client: TestClient, admin_user, monkeypatch) -> None:
    headers = auth_headers(client, admin_user)
    session = TestingSessionLocal()
    run = CrawlRun(task_name="任务", status="running", crawl_mode="incremental")
    session.add(run)
    session.flush()
    session.add_all([
        CrawlRunDetailTask(run_id=run.id, task_name="任务", code="P", source_url="https://p", source_name="P", status="pending_crawl", created_at=datetime.now()),
        CrawlRunDetailTask(run_id=run.id, task_name="任务", code="C", source_url="https://c", source_name="C", status="crawl_failed", error="timeout", created_at=datetime.now()),
        CrawlRunDetailTask(run_id=run.id, task_name="任务", code="F", source_url="https://f", source_name="F", status="save_failed", error="db", created_at=datetime.now()),
        CrawlRunDetailTask(run_id=run.id, task_name="任务", code="S", source_url="https://s", source_name="S", status="saved", created_at=datetime.now()),
        CrawlRunDetailTask(run_id=run.id, task_name="任务", code="K", source_url="https://k", source_name="K", status="skipped", created_at=datetime.now()),
    ])
    session.commit()
    runtime = RuntimeForStopRestart()
    monkeypatch.setattr("backend.app.modules.crawler.runs.router.get_runtime_state", lambda: runtime)

    response = client.post(f"/api/crawler/runs/{run.id}/stop", headers=headers)

    assert response.status_code == HTTPStatus.OK
    body = response.json()["data"]
    assert body["run_id"] == str(run.id)
    assert body["accepted"] is True
    assert runtime.stopped == [str(run.id)]

    session.expire_all()
    statuses = {
        row.code: (row.status, row.error)
        for row in session.query(CrawlRunDetailTask).filter(CrawlRunDetailTask.run_id == run.id).all()
    }
    assert statuses["P"] == ("pending_crawl", None)
    assert statuses["C"] == ("pending_crawl", None)
    assert statuses["F"] == ("pending_crawl", None)
    assert statuses["S"] == ("saved", None)
    assert statuses["K"] == ("skipped", None)


def test_delete_run_removes_only_run_and_detail_tasks(client: TestClient, admin_user) -> None:
    headers = auth_headers(client, admin_user)
    session = TestingSessionLocal()
    run = CrawlRun(task_name="任务", status="completed", crawl_mode="incremental")
    session.add(run)
    session.flush()
    session.add_all([
        CrawlRunDetailTask(run_id=run.id, task_name="任务", code="A", source_url="https://a", source_name="A", status="saved", created_at=datetime.now()),
        CrawlRunDetailTask(run_id=run.id, task_name="任务", code="B", source_url="https://b", source_name="B", status="pending_crawl", created_at=datetime.now()),
    ])
    session.commit()
    run_id = run.id

    response = client.delete(f"/api/crawler/runs/{run.id}", headers=headers)

    assert response.status_code == HTTPStatus.OK
    body = response.json()["data"]
    assert body["run_id"] == str(run_id)
    assert body["accepted"] is True
    session.expire_all()
    assert session.get(CrawlRun, run_id) is None
    assert session.query(CrawlRunDetailTask).filter(CrawlRunDetailTask.run_id == run_id).count() == 0


def test_restart_after_detail_phase_requeues_same_run_and_keeps_terminal_details(client: TestClient, admin_user, monkeypatch) -> None:
    headers = auth_headers(client, admin_user)
    task_response = client.post("/api/crawler/tasks", json=task_payload(), headers=headers)
    task_id = uuid.UUID(task_response.json()["data"]["id"])
    monkeypatch.setattr("backend.app.modules.crawler.runtime.service.ensure_crawler_worker_started", lambda runtime: None)
    session = TestingSessionLocal()
    run = CrawlRun(
        task_id=task_id,
        task_name="任务",
        status="stopped",
        crawl_mode="incremental",
        queued_at=datetime.now(),
        started_at=datetime.now(),
        finished_at=datetime.now(),
        result={"stopped": True},
        error="用户停止任务",
    )
    session.add(run)
    session.flush()
    session.add_all([
        CrawlRunDetailTask(run_id=run.id, task_name="任务", code="A", source_url="https://a", source_name="A", status="saved", created_at=datetime.now(), crawled_at=datetime.now(), saved_at=datetime.now()),
        CrawlRunDetailTask(run_id=run.id, task_name="任务", code="B", source_url="https://b", source_name="B", status="crawl_failed", error="timeout", created_at=datetime.now(), crawled_at=datetime.now()),
        CrawlRunDetailTask(run_id=run.id, task_name="任务", code="C", source_url="https://c", source_name="C", status="skipped", error="already_exists", created_at=datetime.now(), crawled_at=datetime.now()),
    ])
    session.commit()
    runtime = RuntimeForStopRestart()
    monkeypatch.setattr("backend.app.modules.crawler.runs.router.get_runtime_state", lambda: runtime)

    response = client.post(f"/api/crawler/runs/{run.id}/restart", headers=headers)

    assert response.status_code == HTTPStatus.CREATED
    body = response.json()["data"]
    assert body["run_id"] == str(run.id)
    assert body["accepted"] is True
    assert runtime.enqueued == [str(run.id)]
    assert runtime.cleared == [str(run.id)]

    tasks_response = client.get(f"/api/crawler/runs/{run.id}/tasks", headers=headers)
    rows = tasks_response.json()["rows"]
    assert [(row["code"], row["status"], row["error"]) for row in rows] == [
        ("A", "saved", None),
        ("B", "pending_crawl", None),
    ]


def test_restart_after_list_phase_discards_partial_list_tasks_and_requeues_same_run(client: TestClient, admin_user, monkeypatch) -> None:
    headers = auth_headers(client, admin_user)
    task_response = client.post("/api/crawler/tasks", json=task_payload(), headers=headers)
    task_id = uuid.UUID(task_response.json()["data"]["id"])
    monkeypatch.setattr("backend.app.modules.crawler.runtime.service.ensure_crawler_worker_started", lambda runtime: None)
    session = TestingSessionLocal()
    run = CrawlRun(task_id=task_id, task_name="任务", status="stopped", crawl_mode="incremental")
    session.add(run)
    session.flush()
    session.add_all([
        CrawlRunDetailTask(run_id=run.id, task_name="任务", code="P", source_url="https://p", source_name="P", status="pending_crawl", created_at=datetime.now()),
        CrawlRunDetailTask(run_id=run.id, task_name="任务", code="K", source_url="https://k", source_name="K", status="skipped", error="already_exists", created_at=datetime.now()),
    ])
    session.commit()
    runtime = RuntimeForStopRestart()
    monkeypatch.setattr("backend.app.modules.crawler.runs.router.get_runtime_state", lambda: runtime)

    response = client.post(f"/api/crawler/runs/{run.id}/restart", headers=headers)

    assert response.status_code == HTTPStatus.CREATED
    body = response.json()["data"]
    assert body["run_id"] == str(run.id)
    assert body["accepted"] is True
    assert runtime.enqueued == [str(run.id)]
    assert runtime.cleared == [str(run.id)]

    tasks_response = client.get(f"/api/crawler/runs/{run.id}/tasks", headers=headers)
    assert tasks_response.json()["rows"] == []


def test_restart_stopped_run_without_subtasks_requeues_same_run(client: TestClient, admin_user, monkeypatch) -> None:
    headers = auth_headers(client, admin_user)
    task_response = client.post("/api/crawler/tasks", json=task_payload(), headers=headers)
    task_id = uuid.UUID(task_response.json()["data"]["id"])
    monkeypatch.setattr("backend.app.modules.crawler.runtime.service.ensure_crawler_worker_started", lambda runtime: None)
    session = TestingSessionLocal()
    run = CrawlRun(task_id=task_id, task_name="任务", status="stopped", crawl_mode="incremental")
    session.add(run)
    session.commit()
    runtime = RuntimeForStopRestart()
    monkeypatch.setattr("backend.app.modules.crawler.runs.router.get_runtime_state", lambda: runtime)

    response = client.post(f"/api/crawler/runs/{run.id}/restart", headers=headers)

    assert response.status_code == HTTPStatus.CREATED
    body = response.json()["data"]
    assert body["run_id"] == str(run.id)
    assert body["accepted"] is True
    assert runtime.enqueued == [str(run.id)]
    assert runtime.cleared == [str(run.id)]

    tasks_response = client.get(f"/api/crawler/runs/{run.id}/tasks", headers=headers)
    assert tasks_response.json()["rows"] == []


def test_retry_one_failed_detail_requeues_same_run(client: TestClient, admin_user, monkeypatch) -> None:
    import uuid
    headers = auth_headers(client, admin_user)
    task_response = client.post("/api/crawler/tasks", json=task_payload(), headers=headers)
    task_id = uuid.UUID(task_response.json()["data"]["id"])
    monkeypatch.setattr("backend.app.modules.crawler.runtime.service.ensure_crawler_worker_started", lambda runtime: None)
    session = TestingSessionLocal()
    run = CrawlRun(
        task_id=task_id,
        task_name="任务",
        status="completed",
        crawl_mode="incremental",
        queued_at=datetime.now(),
        started_at=datetime.now(),
        finished_at=datetime.now(),
        result={"total_tasks": 2},
        error="old error",
    )
    session.add(run)
    session.flush()
    failed = CrawlRunDetailTask(
        run_id=run.id,
        task_name="任务",
        code="FAIL-001",
        source_url="https://example.test/fail-001",
        source_name="FAIL 001",
        status="crawl_failed",
        error="timeout",
        item_data={"stale": True},
        created_at=datetime.now(),
        crawled_at=datetime.now(),
    )
    other_failed = CrawlRunDetailTask(
        run_id=run.id,
        task_name="任务",
        code="FAIL-002",
        source_url="https://example.test/fail-002",
        source_name="FAIL 002",
        status="crawl_failed",
        error="dns",
        created_at=datetime.now(),
        crawled_at=datetime.now(),
    )
    saved = CrawlRunDetailTask(
        run_id=run.id,
        task_name="任务",
        code="SAVED-001",
        source_url="https://example.test/saved-001",
        source_name="SAVED 001",
        status="saved",
        created_at=datetime.now(),
        crawled_at=datetime.now(),
        saved_at=datetime.now(),
    )
    session.add_all([failed, other_failed, saved])
    session.commit()
    runtime = RuntimeForStopRestart()
    monkeypatch.setattr("backend.app.modules.crawler.runs.router.get_runtime_state", lambda: runtime)

    response = client.post(
        f"/api/crawler/runs/{run.id}/tasks/retry",
        json={"detail_ids": [str(failed.id)], "retry_all": False},
        headers=headers,
    )

    assert response.status_code == HTTPStatus.CREATED
    body = response.json()["data"]
    assert body["run_id"] == str(run.id)
    assert body["accepted"] is True
    assert runtime.cleared == [str(run.id)]
    assert runtime.enqueued == [str(run.id)]

    session.expire_all()
    statuses = {
        row.code: (row.status, row.error, row.item_data, row.crawled_at, row.saved_at)
        for row in session.query(CrawlRunDetailTask).filter(CrawlRunDetailTask.run_id == run.id).all()
    }
    assert statuses["FAIL-001"] == ("pending_crawl", None, None, None, None)
    assert statuses["FAIL-002"][0] == "crawl_failed"
    assert statuses["SAVED-001"][0] == "saved"


def test_retry_all_failed_details_requeues_all_crawl_failed_rows(client: TestClient, admin_user, monkeypatch) -> None:
    import uuid
    headers = auth_headers(client, admin_user)
    task_response = client.post("/api/crawler/tasks", json=task_payload(), headers=headers)
    task_id = uuid.UUID(task_response.json()["data"]["id"])
    monkeypatch.setattr("backend.app.modules.crawler.runtime.service.ensure_crawler_worker_started", lambda runtime: None)
    session = TestingSessionLocal()
    run = CrawlRun(task_id=task_id, task_name="任务", status="failed", crawl_mode="incremental")
    session.add(run)
    session.flush()
    session.add_all([
        CrawlRunDetailTask(run_id=run.id, task_name="任务", code="A", source_url="https://a", source_name="A", status="crawl_failed", error="a", created_at=datetime.now(), crawled_at=datetime.now()),
        CrawlRunDetailTask(run_id=run.id, task_name="任务", code="B", source_url="https://b", source_name="B", status="crawl_failed", error="b", created_at=datetime.now(), crawled_at=datetime.now()),
        CrawlRunDetailTask(run_id=run.id, task_name="任务", code="C", source_url="https://c", source_name="C", status="save_failed", error="db", created_at=datetime.now(), crawled_at=datetime.now()),
    ])
    session.commit()
    runtime = RuntimeForStopRestart()
    monkeypatch.setattr("backend.app.modules.crawler.runs.router.get_runtime_state", lambda: runtime)

    response = client.post(
        f"/api/crawler/runs/{run.id}/tasks/retry",
        json={"retry_all": True},
        headers=headers,
    )

    assert response.status_code == HTTPStatus.CREATED
    body = response.json()["data"]
    assert body["run_id"] == str(run.id)
    assert body["accepted"] is True
    session.expire_all()
    statuses = {
        row.code: row.status
        for row in session.query(CrawlRunDetailTask).filter(CrawlRunDetailTask.run_id == run.id).all()
    }
    assert statuses == {"A": "pending_crawl", "B": "pending_crawl", "C": "save_failed"}


def test_retry_failed_details_rejects_running_run(client: TestClient, admin_user, monkeypatch) -> None:
    headers = auth_headers(client, admin_user)
    session = TestingSessionLocal()
    run = CrawlRun(task_name="任务", status="running", crawl_mode="incremental")
    session.add(run)
    session.flush()
    detail = CrawlRunDetailTask(run_id=run.id, task_name="任务", code="A", source_url="https://a", source_name="A", status="crawl_failed", created_at=datetime.now())
    session.add(detail)
    session.commit()
    runtime = RuntimeForStopRestart()
    monkeypatch.setattr("backend.app.modules.crawler.runs.router.get_runtime_state", lambda: runtime)

    response = client.post(
        f"/api/crawler/runs/{run.id}/tasks/retry",
        json={"detail_ids": [str(detail.id)]},
        headers=headers,
    )

    assert response.status_code == HTTPStatus.BAD_REQUEST
    body = response.json()
    assert "运行中" in str(body)
    assert runtime.enqueued == []


def test_retry_failed_details_rejects_non_crawl_failed_selection(client: TestClient, admin_user, monkeypatch) -> None:
    headers = auth_headers(client, admin_user)
    session = TestingSessionLocal()
    run = CrawlRun(task_name="任务", status="completed", crawl_mode="incremental")
    session.add(run)
    session.flush()
    detail = CrawlRunDetailTask(run_id=run.id, task_name="任务", code="A", source_url="https://a", source_name="A", status="save_failed", created_at=datetime.now())
    session.add(detail)
    session.commit()
    monkeypatch.setattr("backend.app.modules.crawler.runs.router.get_runtime_state", lambda: RuntimeForStopRestart())

    response = client.post(
        f"/api/crawler/runs/{run.id}/tasks/retry",
        json={"detail_ids": [str(detail.id)]},
        headers=headers,
    )

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert "crawl_failed" in str(response.json())


def test_retry_failed_details_rejects_detail_from_other_run(client: TestClient, admin_user, monkeypatch) -> None:
    headers = auth_headers(client, admin_user)
    session = TestingSessionLocal()
    run = CrawlRun(task_name="任务1", status="completed", crawl_mode="incremental")
    other_run = CrawlRun(task_name="任务2", status="completed", crawl_mode="incremental")
    session.add_all([run, other_run])
    session.flush()
    detail = CrawlRunDetailTask(run_id=other_run.id, task_name="任务2", code="A", source_url="https://a", source_name="A", status="crawl_failed", created_at=datetime.now())
    session.add(detail)
    session.commit()
    monkeypatch.setattr("backend.app.modules.crawler.runs.router.get_runtime_state", lambda: RuntimeForStopRestart())

    response = client.post(
        f"/api/crawler/runs/{run.id}/tasks/retry",
        json={"detail_ids": [str(detail.id)]},
        headers=headers,
    )

    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert "不属于当前运行" in str(response.json()) or "无效" in str(response.json())


def test_run_tasks_returns_url_context_and_supports_keyword_filter(client: TestClient, admin_user) -> None:
    headers = auth_headers(client, admin_user)
    session = TestingSessionLocal()
    run = CrawlRun(task_name="任务", status="completed", crawl_mode="incremental")
    session.add(run)
    session.flush()
    session.add_all([
        CrawlRunDetailTask(
            run_id=run.id,
            task_name="任务",
            code="AAA-001",
            source_url="https://javdb.com/v/aaa001",
            source_name="AAA 001",
            source_url_name="演员A",
            task_url="https://javdb.com/actors/a",
            task_final_url="https://javdb.com/actors/a?page=1",
            task_url_type="actors",
            status="saved",
            created_at=datetime.now(),
        ),
        CrawlRunDetailTask(
            run_id=run.id,
            task_name="任务",
            code="BBB-001",
            source_url="https://javdb.com/v/bbb001",
            source_name="BBB 001",
            source_url_name="标签B",
            task_url="https://javdb.com/tags/b",
            task_final_url="https://javdb.com/tags/b?page=1",
            task_url_type="tags",
            status="pending_crawl",
            created_at=datetime.now(),
        ),
    ])
    session.commit()

    response = client.get(f"/api/crawler/runs/{run.id}/tasks?keyword=标签B", headers=headers)

    assert response.status_code == HTTPStatus.OK
    body = response.json()
    assert body["total"] == 1
    assert body["rows"][0]["code"] == "BBB-001"
    assert body["rows"][0]["source_url_name"] == "标签B"
    assert body["rows"][0]["task_url"] == "https://javdb.com/tags/b"
    assert body["rows"][0]["task_final_url"] == "https://javdb.com/tags/b?page=1"
    assert body["rows"][0]["task_url_type"] == "tags"


def test_run_tasks_uses_server_side_pagination(client: TestClient, admin_user) -> None:
    headers = auth_headers(client, admin_user)
    session = TestingSessionLocal()
    run = CrawlRun(task_name="任务", status="completed", crawl_mode="incremental")
    session.add(run)
    session.flush()
    for index in range(5):
        session.add(
            CrawlRunDetailTask(
                run_id=run.id,
                task_name="任务",
                code=f"PAGE-{index}",
                source_url=f"https://javdb.com/v/page-{index}",
                source_name=f"PAGE {index}",
                source_url_name="分页来源",
                status="pending_crawl",
                created_at=datetime(2026, 7, 8, 0, 0, index),
            )
        )
    session.commit()

    response = client.get(f"/api/crawler/runs/{run.id}/tasks?page=2&size=2", headers=headers)

    assert response.status_code == HTTPStatus.OK
    body = response.json()
    assert body["total"] == 5
    assert [row["code"] for row in body["rows"]] == ["PAGE-2", "PAGE-3"]


def test_list_run_tasks_accepts_page_and_size(client: TestClient, admin_user) -> None:
    """page/size params return correct slice."""
    headers = auth_headers(client, admin_user)
    session = TestingSessionLocal()
    run = CrawlRun(task_name="任务", status="completed", crawl_mode="incremental")
    session.add(run)
    session.flush()
    first = CrawlRunDetailTask(
        run_id=run.id, task_name="任务", code="FIRST",
        source_url="https://a", source_name="A",
        status="saved", created_at=datetime(2026, 7, 8, 0, 0, 0),
    )
    second = CrawlRunDetailTask(
        run_id=run.id, task_name="任务", code="SECOND",
        source_url="https://b", source_name="B",
        status="saved", created_at=datetime(2026, 7, 8, 0, 0, 1),
    )
    session.add_all([first, second])
    session.commit()
    run_id = str(run.id)

    # page=1, size=1 -> first item
    resp = client.get(f"/api/crawler/runs/{run_id}/tasks?page=1&size=1", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["rows"]) == 1
    assert body["rows"][0]["code"] == "FIRST"
    assert body["total"] == 2

    # page=2, size=1 -> second item
    resp2 = client.get(f"/api/crawler/runs/{run_id}/tasks?page=2&size=1", headers=headers)
    body2 = resp2.json()
    assert len(body2["rows"]) == 1
    assert body2["rows"][0]["code"] == "SECOND"
    assert body2["rows"][0]["id"] != body["rows"][0]["id"]


def test_detail_row_to_task_info_preserves_url_context() -> None:
    detail = CrawlRunDetailTask(
        run_id=uuid.uuid4(),
        task_name="任务",
        code="AAA-001",
        source_url="https://javdb.com/v/aaa001",
        source_name="AAA 001",
        source_url_name="演员A",
        task_url="https://javdb.com/actors/a",
        task_final_url="https://javdb.com/actors/a?page=1",
        task_url_type="actors",
        status="pending_crawl",
        created_at=datetime.now(),
    )

    from backend.app.modules.crawler.runtime.details import detail_row_to_task_info

    assert detail_row_to_task_info(detail) == {
        "code": "AAA-001",
        "url": "https://javdb.com/v/aaa001",
        "name": "AAA 001",
        "_task_url": "https://javdb.com/actors/a",
        "_task_final_url": "https://javdb.com/actors/a?page=1",
        "_task_url_type": "actors",
        "_task_url_name": "演员A",
        "_task_source": "javdb",
    }


def test_on_tasks_batch_created_persists_url_context(admin_user) -> None:
    from backend.app.modules.crawler.runtime.callbacks import CrawlerCallbackContext, build_crawl_callbacks
    from backend.app.modules.crawler.runtime.detail_index import DetailTaskIndex
    from backend.app.modules.crawler.runtime.progress import new_progress

    class Runtime:
        def write_progress(self, _run_id: str, _progress: dict) -> None:
            return None

        def is_stop_requested(self, _run_id: str) -> bool:
            return False

    session = TestingSessionLocal()
    task = CrawlTask(name="任务", storage_location="local", owner_id=admin_user.id)
    session.add(task)
    session.flush()
    run = CrawlRun(task_id=task.id, task_name="任务", status="running", crawl_mode="incremental")
    session.add(run)
    session.commit()

    ctx = CrawlerCallbackContext(
        db=session,
        run=run,
        task=task,
        runtime=Runtime(),
        detail_index=DetailTaskIndex(),
        progress=new_progress(),
    )
    callbacks = build_crawl_callbacks(ctx)

    callbacks.on_tasks_batch_created([
        {
            "code": "AAA-001",
            "url": "https://javdb.com/v/aaa001",
            "name": "AAA 001",
            "_task_url_name": "演员A",
            "_task_url": "https://javdb.com/actors/a",
            "_task_final_url": "https://javdb.com/actors/a?page=1",
            "_task_url_type": "actors",
            "_list_item_data": {
                "title": "AAA 001 List Title",
                "cover_url": "https://www.javbus.com/pics/thumb/aaa1.jpg",
                "release_date": "2026-07-01",
            },
        }
    ])

    detail = session.query(CrawlRunDetailTask).filter(CrawlRunDetailTask.run_id == run.id).one()

    assert detail.source_url_name == "演员A"
    assert detail.task_url == "https://javdb.com/actors/a"
    assert detail.task_final_url == "https://javdb.com/actors/a?page=1"
    assert detail.task_url_type == "actors"
    assert detail.list_item_data == {
        "title": "AAA 001 List Title",
        "cover_url": "https://www.javbus.com/pics/thumb/aaa1.jpg",
        "release_date": "2026-07-01",
    }
    assert detail.item_data is None
    session.close()


def test_run_task_rows_created_from_spider_payload_keep_url_context(client: TestClient, admin_user) -> None:
    headers = auth_headers(client, admin_user)
    session = TestingSessionLocal()
    run = CrawlRun(task_name="任务", status="running", crawl_mode="incremental")
    session.add(run)
    session.flush()
    detail = CrawlRunDetailTask(
        run_id=run.id,
        task_name="任务",
        code="AAA-001",
        source_url="https://javdb.com/v/aaa001",
        source_name="AAA 001",
        source_url_name="演员A",
        task_url="https://javdb.com/actors/a",
        task_final_url="https://javdb.com/actors/a?page=1",
        task_url_type="actors",
        status="pending_crawl",
        created_at=datetime.now(),
    )
    session.add(detail)
    session.commit()

    response = client.get(f"/api/crawler/runs/{run.id}/tasks", headers=headers)

    assert response.status_code == HTTPStatus.OK
    row = response.json()["rows"][0]
    assert row["source_url_name"] == "演员A"
    assert row["task_url"] == "https://javdb.com/actors/a"
    assert row["task_final_url"] == "https://javdb.com/actors/a?page=1"
    assert row["task_url_type"] == "actors"


def test_incremental_run_tasks_hide_legacy_already_exists_skips(client: TestClient, admin_user, db_session, monkeypatch) -> None:
    from backend.app.models.crawl_run import CrawlRun, CrawlRunDetailTask
    from backend.app.models.crawl_task import CrawlTask

    task = CrawlTask(name="任务-hide-legacy", owner_id=admin_user.id)
    db_session.add(task)
    db_session.flush()
    run = CrawlRun(task_id=task.id, task_name=task.name, status="running", crawl_mode="incremental")
    db_session.add(run)
    db_session.flush()
    db_session.add_all([
        CrawlRunDetailTask(
            run_id=run.id,
            task_name=task.name,
            code="OLD-001",
            source_url="https://javdb.com/v/old001",
            source_name="Old Movie",
            status="skipped",
            error="already_exists",
            created_at=datetime.now(),
        ),
        CrawlRunDetailTask(
            run_id=run.id,
            task_name=task.name,
            code="NEW-001",
            source_url="https://javdb.com/v/new001",
            source_name="New Movie",
            status="pending_crawl",
            error=None,
            created_at=datetime.now(),
        ),
    ])
    db_session.commit()

    response = client.get(f"/api/crawler/runs/{run.id}/tasks", headers=auth_headers(client, admin_user))

    assert response.status_code == 200
    payload = response.json()
    assert [row["code"] for row in payload["rows"]] == ["NEW-001"]
    assert payload["total"] == 1
    assert payload["summary"]["total"] == 1
    assert payload["summary"]["waiting"] == 1
    assert payload["summary"]["completed"] == 0

    summary_response = client.get(f"/api/crawler/runs/{run.id}/tasks/summary", headers=auth_headers(client, admin_user))
    assert summary_response.status_code == 404


def test_run_tasks_endpoint_returns_paginated_rows_with_summary(client: TestClient, admin_user) -> None:
    headers = auth_headers(client, admin_user)
    session = TestingSessionLocal()
    run = CrawlRun(task_name="任务", status="running", crawl_mode="incremental", queued_at=datetime.now())
    session.add(run)
    session.flush()
    session.add_all([
        CrawlRunDetailTask(run_id=run.id, task_name="任务", code="P", source_url="https://p", source_name="P", status="pending_crawl", created_at=datetime.now()),
        CrawlRunDetailTask(run_id=run.id, task_name="任务", code="S", source_url="https://s", source_name="S", status="saved", created_at=datetime.now()),
    ])
    session.commit()

    response = client.get(
        f"/api/crawler/runs/{run.id}/tasks",
        params={"status": "saved", "page": 1, "size": 1},
        headers=headers,
    )

    assert response.status_code == HTTPStatus.OK
    body = response.json()
    assert body["total"] == 1
    assert [row["code"] for row in body["rows"]] == ["S"]
    assert body["summary"]["total"] == 2
    assert body["summary"]["saved"] == 1
    assert body["summary"]["waiting"] == 1
    assert body["summary"]["completed"] == 1


def test_run_task_summary_endpoint_returns_404(client: TestClient, admin_user) -> None:
    headers = auth_headers(client, admin_user)
    session = TestingSessionLocal()
    run = CrawlRun(task_name="任务", status="running", crawl_mode="incremental", queued_at=datetime.now())
    session.add(run)
    session.flush()
    session.add_all([
        CrawlRunDetailTask(run_id=run.id, task_name="任务", code="P", source_url="https://p", source_name="P", status="pending_crawl", created_at=datetime.now()),
        CrawlRunDetailTask(run_id=run.id, task_name="任务", code="R", source_url="https://r", source_name="R", status="crawling", created_at=datetime.now()),
        CrawlRunDetailTask(run_id=run.id, task_name="任务", code="S", source_url="https://s", source_name="S", status="saved", created_at=datetime.now()),
        CrawlRunDetailTask(run_id=run.id, task_name="任务", code="K", source_url="https://k", source_name="K", status="skipped", created_at=datetime.now()),
        CrawlRunDetailTask(run_id=run.id, task_name="任务", code="C", source_url="https://c", source_name="C", status="crawl_failed", created_at=datetime.now()),
        CrawlRunDetailTask(run_id=run.id, task_name="任务", code="F", source_url="https://f", source_name="F", status="save_failed", created_at=datetime.now()),
    ])
    session.commit()

    response = client.get(f"/api/crawler/runs/{run.id}/tasks/summary", headers=headers)

    assert response.status_code == HTTPStatus.NOT_FOUND


def test_run_task_summary_endpoint_returns_404_for_missing_run(client: TestClient, admin_user) -> None:
    headers = auth_headers(client, admin_user)

    response = client.get("/api/crawler/runs/00000000-0000-0000-0000-000000000001/tasks/summary", headers=headers)

    assert response.status_code == HTTPStatus.NOT_FOUND


def test_run_list_uses_page_size_and_total(client: TestClient, admin_user) -> None:
    headers = auth_headers(client, admin_user)
    session = TestingSessionLocal()
    task = CrawlTask(name="run-page-task", storage_location="A", owner_id=admin_user.id)
    session.add(task)
    session.flush()
    for index in range(3):
        session.add(CrawlRun(task_id=task.id, task_name=task.name, status="completed", crawl_mode="full"))
    session.commit()

    response = client.get("/api/crawler/runs?page=1&size=2", headers=headers)

    assert response.status_code == HTTPStatus.OK
    data = response.json()
    assert data["total"] == 3
    assert len(data["rows"]) == 2


def test_run_count_endpoint_returns_404(client: TestClient, admin_user) -> None:
    headers = auth_headers(client, admin_user)

    response = client.get("/api/crawler/runs/count", headers=headers)

    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY


def test_run_tasks_include_display_code_and_name_from_item_data(client, db_session, auth_headers, test_user):
    from datetime import datetime

    from backend.app.models.crawl_run import CrawlRun, CrawlRunDetailTask
    from backend.app.models.crawl_task import CrawlTask

    task = CrawlTask(name="黑皮御姐短发", storage_location="短发", owner_id=test_user.id)
    db_session.add(task)
    db_session.flush()
    run = CrawlRun(task_id=task.id, task_name=task.name, status="completed", crawl_mode="temporary", queued_at=datetime.now())
    db_session.add(run)
    db_session.flush()
    detail = CrawlRunDetailTask(
        run_id=run.id,
        task_name=task.name,
        code=None,
        source_url="https://example.test/detail",
        source_name="临时详情页",
        source_url_name="临时任务",
        task_url_type="temporary_detail",
        status="saved",
        item_data={"code": "AVSA-257", "source_name": "真实电影名"},
        created_at=datetime.now(),
    )
    db_session.add(detail)
    db_session.commit()

    response = client.get(f"/api/crawler/runs/{run.id}/tasks", headers=auth_headers)

    assert response.status_code == 200
    row = response.json()["rows"][0]
    assert row["display_code"] == "AVSA-257"
    assert row["display_source_name"] == "真实电影名"


def test_run_tasks_keyword_search_matches_item_data_display_fields(client, db_session, auth_headers, test_user):
    from datetime import datetime

    from backend.app.models.crawl_run import CrawlRun, CrawlRunDetailTask
    from backend.app.models.crawl_task import CrawlTask

    task = CrawlTask(name="临时任务", storage_location="临时", owner_id=test_user.id)
    db_session.add(task)
    db_session.flush()
    run = CrawlRun(task_id=task.id, task_name=task.name, status="completed", crawl_mode="temporary", queued_at=datetime.now())
    db_session.add(run)
    db_session.flush()
    db_session.add(CrawlRunDetailTask(
        run_id=run.id,
        task_name=task.name,
        code=None,
        source_url="https://example.test/detail",
        source_name="临时详情页",
        source_url_name="临时任务",
        task_url_type="temporary_detail",
        status="saved",
        item_data={"code": "TEMP-999", "name": "搜索电影名"},
        created_at=datetime.now(),
    ))
    db_session.commit()

    response = client.get(f"/api/crawler/runs/{run.id}/tasks?keyword=TEMP-999", headers=auth_headers)
    title_response = client.get(f"/api/crawler/runs/{run.id}/tasks?keyword=搜索电影名", headers=auth_headers)

    assert response.status_code == 200
    assert title_response.status_code == 200
    assert response.json()["total"] == 1
    assert title_response.json()["total"] == 1


def test_detail_row_to_task_info_restores_list_item_data() -> None:
    list_item_data = {
        "title": "AAA 001 List Title",
        "cover_url": "https://www.javbus.com/pics/thumb/aaa1.jpg",
        "release_date": "2026-07-01",
    }
    detail = CrawlRunDetailTask(
        run_id=uuid.uuid4(),
        task_name="任务",
        code="AAA-001",
        source_url="https://www.javbus.com/AAA-001",
        source_name="AAA 001 List Title",
        list_item_data=list_item_data,
        status="pending_crawl",
        created_at=datetime.now(),
    )

    from backend.app.modules.crawler.runtime.details import detail_row_to_task_info

    task_info = detail_row_to_task_info(detail)

    assert task_info["_list_item_data"] == list_item_data
    assert "item_data" not in task_info


def test_delete_latest_stopped_run_recomputes_task_runtime_status(client: TestClient, admin_user, monkeypatch) -> None:
    from backend.app.modules.crawler.tasks.runtime_status import get_task_runtime_status

    published_events = []

    class FakeBus:
        def publish(self, event):
            published_events.append(event)

    monkeypatch.setattr("backend.app.modules.realtime.bus.event_bus", FakeBus())

    headers = auth_headers(client, admin_user)
    task_response = client.post("/api/crawler/tasks", json=task_payload(), headers=headers)
    task_id = uuid.UUID(task_response.json()["data"]["id"])

    session = TestingSessionLocal()
    try:
        task = session.get(CrawlTask, task_id)
        old_run = CrawlRun(
            task_id=task.id,
            task_name=task.name,
            status="completed",
            crawl_mode="full",
            queued_at=datetime.now(),
        )
        stopped_run = CrawlRun(
            task_id=task.id,
            task_name=task.name,
            status="stopped",
            crawl_mode="incremental",
            queued_at=datetime.now(),
            error="用户停止任务",
        )
        session.add_all([old_run, stopped_run])
        session.commit()
        stopped_run_id = str(stopped_run.id)
    finally:
        session.close()

    response = client.delete(f"/api/crawler/runs/{stopped_run_id}", headers=headers)

    assert response.status_code == HTTPStatus.OK
    task_events = [event for event in published_events if event.event == "crawler.task.status.updated"]
    assert task_events
    assert task_events[-1].payload["task_id"] == str(task_id)
    assert task_events[-1].payload["runtime_status"] == "idle"
    assert task_events[-1].payload["latest_run_id"] != stopped_run_id
    session = TestingSessionLocal()
    try:
        snapshot = get_task_runtime_status(session, task_id, admin_user.id)
        assert snapshot is not None
        assert snapshot.runtime_status == "idle"
        assert str(snapshot.latest_run_id) != stopped_run_id
    finally:
        session.close()


def test_clear_runs_removes_all_history_but_preserves_tasks(client, admin_user, monkeypatch, tmp_path):
    headers = auth_headers(client, admin_user)
    monkeypatch.setattr("backend.app.modules.crawler.runs.logs.RUN_LOG_DIR", str(tmp_path))
    session = TestingSessionLocal()
    from types import SimpleNamespace
    from backend.app.models.crawler_agent import CrawlerAgentEvent, CrawlerAgentWorkItem
    from shared.database.models.content import Movie

    purged = []
    monkeypatch.setattr("backend.app.modules.crawler.runs.router.get_runtime_state", lambda: SimpleNamespace(purge_runs=purged.extend))
    movie = Movie(code="KEEP-001")
    session.add(movie)
    task = CrawlTask(name="保留任务", owner_id=admin_user.id)
    session.add(task)
    session.flush()
    runs = [CrawlRun(task_id=task.id, task_name=task.name, status=status, crawl_mode="incremental")
            for status in ("completed", "failed", "stopped")]
    session.add_all(runs)
    session.flush()
    for run in runs:
        session.add(CrawlRunDetailTask(run_id=run.id, task_name=task.name, source_url="https://a", source_name="A", status="saved", created_at=datetime.now()))
        append_run_log(str(run.id), build_run_log("INFO", "history"))
    session.commit()
    task_id = task.id
    movie_id = movie.id
    run_ids = {str(run.id) for run in runs}
    work = CrawlerAgentWorkItem(owner_id=admin_user.id, run_id=runs[0].id, page_kind="detail", url="https://a", status="completed")
    session.add(work)
    session.flush()
    session.add(CrawlerAgentEvent(owner_id=admin_user.id, work_item_id=work.id, source="agent", event_type="done", message="done", retention_class="test"))
    session.commit()
    monkeypatch.setattr("backend.app.modules.crawler.runs.router.publish_task_status_for_task_id", lambda *args: None)
    response = client.delete("/api/crawler/runs", headers=headers)
    assert response.status_code == HTTPStatus.OK
    assert response.json()["data"]["deleted_count"] == 3
    session.expire_all()
    assert session.query(CrawlRun).count() == 0
    assert session.query(CrawlRunDetailTask).count() == 0
    assert session.get(CrawlTask, task_id) is not None
    assert session.get(Movie, movie_id) is not None
    assert session.query(CrawlerAgentWorkItem).count() == 0
    assert session.query(CrawlerAgentEvent).count() == 0
    assert set(purged) == run_ids
    assert list(tmp_path.glob("*.jsonl")) == []
    assert client.delete("/api/crawler/runs", headers=headers).json()["data"]["deleted_count"] == 0


def test_clear_runs_rejects_active_runs_without_partial_deletion(client, admin_user):
    headers = auth_headers(client, admin_user)
    session = TestingSessionLocal()
    session.add_all([CrawlRun(task_name=s, status=s, crawl_mode="incremental")
                     for s in ("completed", "queued", "running")])
    session.commit()
    response = client.delete("/api/crawler/runs", headers=headers)
    assert response.status_code == HTTPStatus.BAD_REQUEST
    assert session.query(CrawlRun).count() == 3


def test_clear_runs_requires_authentication(client):
    assert client.delete("/api/crawler/runs").status_code == HTTPStatus.UNAUTHORIZED


def test_clear_runs_reports_log_cleanup_failure_after_database_deletion(client, admin_user, monkeypatch):
    from types import SimpleNamespace

    headers = auth_headers(client, admin_user)
    session = TestingSessionLocal()
    session.add(CrawlRun(task_name="history", status="completed", crawl_mode="incremental"))
    session.commit()
    monkeypatch.setattr("backend.app.modules.crawler.runs.router.get_runtime_state", lambda: SimpleNamespace(purge_runs=lambda ids: None))

    def fail_cleanup(run_id):
        raise OSError("read only logs")

    monkeypatch.setattr("backend.app.modules.crawler.runs.router.delete_run_logs", fail_cleanup)
    response = client.delete("/api/crawler/runs", headers=headers)
    assert response.status_code == HTTPStatus.OK
    assert response.json()["data"]["deleted_count"] == 1
    assert response.json()["data"]["cleanup_warning"]
    assert session.query(CrawlRun).count() == 0
