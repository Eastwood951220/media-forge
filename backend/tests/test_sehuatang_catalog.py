from datetime import datetime, timezone
from types import SimpleNamespace
import uuid
from backend.app.modules.sehuatang.catalog import collect
from backend.app.models.sehuatang import SehuatangAccount


class Site:
    def __init__(self, base):
        pass

    def browser_session(self, account):
        return None

    def request(self, session, method, path):
        assert method == "GET"
        return SimpleNamespace(text="""<a href="?action=logout">退出</a>
        <table><tbody id="normalthread_123"><tr><th><a class="xst" href="thread-123-1-1.html">测试主题</a></th>
        <td class="by"><cite><a>作者</a></cite></td></tr></tbody></table>""")


def test_subscription_collection_and_owner_isolation(
    client, auth_headers, test_user, db_session
):
    a = SehuatangAccount(name="board", owner_id=test_user.id, enabled=True)
    db_session.add(a)
    db_session.commit()
    url = f"/api/sehuatang/accounts/{a.id}/catalog"

    def get(path):
        return client.get(url + path, headers=auth_headers).json()["data"]

    def post(path, data):
        return client.post(url + path, json=data, headers=auth_headers)

    rule = dict(fid="42", author="作者", keyword="主题")
    assert post("/subscriptions", rule).status_code == 200
    assert post("/subscriptions", rule).status_code == 409
    assert post("/jobs", dict(fid="42", last_page=21)).status_code == 422
    assert post("/jobs", dict(fid="42", last_page=2)).status_code == 200
    for _ in range(2):
        collect(db_session, a, datetime.now(timezone.utc), Site)
    sid = get("/subscriptions")["items"][0]["id"]
    assert get(f"/topics?sid={sid}")["total"] == 1
    assert get("/topics?keyword=missing")["total"] == 0
    (job,) = get("/jobs")["items"]
    assert (job["added"], job["status"], job["page"]) == (1, "completed", 2)
    assert (
        client.delete(url + f"/subscriptions/{sid}", headers=auth_headers).status_code
        == 200
    )
    assert get("/subscriptions")["total"] == 0
    assert (
        client.get(
            f"/api/sehuatang/accounts/{uuid.uuid4()}/catalog/topics",
            headers=auth_headers,
        ).status_code
        == 404
    )


def test_failed_page_retries_without_advancing(
    client, auth_headers, test_user, db_session
):
    a = SehuatangAccount(name="board", owner_id=test_user.id, enabled=True)
    db_session.add(a)
    db_session.commit()
    url = f"/api/sehuatang/accounts/{a.id}/catalog/jobs"
    assert client.post(url, json={"fid": "1"}, headers=auth_headers).is_success

    class Blocked(Site):
        def request(self, *args):
            return SimpleNamespace(text="需要人机验证")

    collect(db_session, a, datetime.now(timezone.utc), Blocked)
    job = client.get(url, headers=auth_headers).json()["data"]["items"][0]
    assert (job["status"], job["page"]) == ("failed", 1)
    assert client.post(url + f"/{job['id']}/retry", headers=auth_headers).is_success
    collect(db_session, a, datetime.now(timezone.utc), Site)
    assert (
        client.get(url, headers=auth_headers).json()["data"]["items"][0]["added"] == 1
    )


def test_recurring_collection_waits_then_can_be_cancelled(
    client, auth_headers, test_user, db_session
):
    from datetime import timedelta

    a = SehuatangAccount(name="board", owner_id=test_user.id, enabled=True)
    db_session.add(a)
    db_session.commit()
    url = f"/api/sehuatang/accounts/{a.id}/catalog/jobs"
    assert client.post(
        url, json={"fid": "1", "interval_hours": 2}, headers=auth_headers
    ).is_success
    now = datetime.now(timezone.utc)

    def job():
        return client.get(url, headers=auth_headers).json()["data"]["items"][0]

    collect(db_session, a, now, Site)
    first = job()
    assert first["status"] == "waiting" and first["added"] == 1
    collect(db_session, a, now + timedelta(hours=1), Site)
    assert job()["next_run"] == first["next_run"]
    collect(db_session, a, now + timedelta(hours=2), Site)
    assert job()["added"] == 0 and job()["next_run"] != first["next_run"]
    assert client.post(url + f"/{first['id']}/cancel", headers=auth_headers).is_success
    collect(db_session, a, now + timedelta(hours=5), Site)
    assert job()["status"] == "cancelled"


def test_scheduler_only_uses_enabled_unpaused_accounts(
    test_user, db_session, monkeypatch
):
    from sqlalchemy.orm import sessionmaker
    from backend.app.modules.sehuatang import catalog

    a = SehuatangAccount(
        name="scheduled", owner_id=test_user.id, enabled=True, paused=True
    )
    db_session.add(a)
    db_session.commit()
    catalog.enqueue(db_session, a.id, "12")
    db_session.commit()
    monkeypatch.setattr(
        catalog, "get_session_factory", lambda: sessionmaker(db_session.bind)
    )
    original = catalog.collect
    monkeypatch.setattr(
        catalog, "collect", lambda db, account, now: original(db, account, now, Site)
    )

    def status():
        return db_session.scalar(catalog.sa.select(catalog.jobs.c.status))

    catalog.tick()
    assert status() == "pending"
    a.paused = False
    db_session.commit()
    catalog.tick()
    assert status() == "completed"
