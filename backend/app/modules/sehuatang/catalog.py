"""Read-only board collection. One durable page per tick, shared browser lease."""

import uuid
from datetime import datetime, timezone, timedelta
from bs4 import BeautifulSoup
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from backend.app.core.dependencies import CurrentUser, DbSession
from backend.app.models.sehuatang import SehuatangAccount
from shared.database.models.base import Base
from shared.database.session import get_session_factory
from shared.schemas.common import success
from .catalog_tables import tables
from .adapters.docker_chrome import DockerChromeSite, ChromeAttention
from .adapters.parsers import parse_login_state, parse_topics
from .repository import AccountLeaseStore
from .accounts import AccountService

posts, jobs, subs = tables(Base.metadata)
router = APIRouter(prefix="/api/sehuatang/accounts/{account_id}/catalog")


class Board(BaseModel):
    fid: str = Field(pattern=r"^[1-9][0-9]{0,9}$")


class Collection(Board):
    interval_hours: int = Field(0, ge=0, le=168)
    page: int = Field(1, ge=1, le=999)
    last_page: int = Field(1, ge=1, le=999)


class Subscription(Board):
    keyword: str = Field("", max_length=100)
    author: str = Field("", max_length=100)


def owner(db, user, aid):
    return AccountService(db, None).get_owned(user.id, aid)


def enqueue(db, aid, fid, page=1, last_page=1, interval_hours=0):
    db.execute(
        jobs.insert().values(
            account_id=aid,
            fid=fid,
            page=page,
            last_page=last_page,
            first_page=page,
            interval_hours=interval_hours,
            status="pending",
            added=0,
            events=[],
        )
    )


@router.post("/jobs")
def create_job(
    account_id: uuid.UUID, body: Collection, db: DbSession, user: CurrentUser
):
    account = owner(db, user, account_id)
    if account.paused or not account.enabled:
        raise HTTPException(409, "请先启用并恢复账号")
    if not 0 <= body.last_page - body.page < 20:
        raise HTTPException(422, "每次采集 1–20 页，结束页不得小于起始页")
    enqueue(db, account_id, **body.model_dump())
    db.commit()
    return success(data=None)


@router.post("/jobs/{jid}/cancel")
def cancel_job(account_id: uuid.UUID, jid: int, db: DbSession, user: CurrentUser):
    owner(db, user, account_id)
    changed = db.execute(
        jobs.update()
        .where(
            jobs.c.account_id == account_id,
            jobs.c.id == jid,
            jobs.c.status.in_(["pending", "waiting", "failed"]),
        )
        .values(status="cancelled", next_run=None, note="用户已取消")
    ).rowcount
    if not changed:
        raise HTTPException(409, "任务已结束")
    db.commit()
    return success(data=None)


@router.post("/jobs/{jid}/retry")
def retry_job(account_id: uuid.UUID, jid: int, db: DbSession, user: CurrentUser):
    account = owner(db, user, account_id)
    if account.paused or not account.enabled:
        raise HTTPException(409, "请先启用并恢复账号")
    changed = db.execute(
        jobs.update()
        .where(
            jobs.c.account_id == account_id, jobs.c.id == jid, jobs.c.status == "failed"
        )
        .values(status="pending", note="等待重试")
    ).rowcount
    if not changed:
        raise HTTPException(409, "仅可重试失败的任务")
    db.commit()
    return success(data=None)


@router.post("/subscriptions")
def subscribe(
    account_id: uuid.UUID, body: Subscription, db: DbSession, user: CurrentUser
):
    owner(db, user, account_id)
    now = datetime.now(timezone.utc)
    try:
        db.execute(
            subs.insert().values(
                account_id=account_id,
                fid=body.fid,
                keyword=body.keyword.strip(),
                author=body.author.strip(),
                next_scan=now,
                created=now,
            )
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "订阅已存在") from None
    return success(data=None)


@router.delete("/subscriptions/{sid}")
def unsubscribe(account_id: uuid.UUID, sid: int, db: DbSession, user: CurrentUser):
    owner(db, user, account_id)
    db.execute(subs.delete().where(subs.c.account_id == account_id, subs.c.id == sid))
    db.commit()
    return success(data=None)


@router.get("/{section}")
def listing(
    account_id: uuid.UUID,
    section: str,
    db: DbSession,
    user: CurrentUser,
    page: int = Query(1, ge=1),
    fid: str = "",
    keyword: str = "",
    sid: int | None = None,
):
    owner(db, user, account_id)
    table = {"topics": posts, "jobs": jobs, "subscriptions": subs}.get(section)
    if table is None:
        raise HTTPException(404)
    q = sa.select(table).where(table.c.account_id == account_id)
    if fid:
        q = q.where(table.c.fid == fid)
    if table is posts:
        q = q.where(posts.c.title.contains(keyword, autoescape=True))
        if sid is not None:
            sub = db.execute(
                sa.select(subs).where(subs.c.account_id == account_id, subs.c.id == sid)
            ).first()
            if not sub:
                raise HTTPException(404)
            q = q.where(
                posts.c.fid == sub.fid,
                posts.c.discovered >= sub.created,
                posts.c.title.contains(sub.keyword, autoescape=True),
            )
            if sub.author:
                q = q.where(posts.c.author == sub.author)
    total = db.scalar(sa.select(sa.func.count()).select_from(q.subquery()))
    rows = db.execute(
        q.order_by(table.c.id.desc()).offset((page - 1) * 20).limit(20)
    ).mappings()
    return success(data={"items": [dict(r) for r in rows], "total": total})


def extract(html, fid, base):
    soup = BeautifulSoup(html, "html.parser")
    if parse_login_state(html) != "authenticated" or not soup.select_one(
        "#threadlist, tbody[id^=normalthread_]"
    ):
        raise ValueError("unrecognized board")
    for topic in parse_topics(html, fid, base, include_locked=True):
        author = soup.select_one(f"#normalthread_{topic.tid} td.by cite a")
        yield dict(
            tid=topic.tid,
            fid=fid,
            title=topic.title,
            url=f"{base.rstrip('/')}/forum.php?mod=viewthread&tid={topic.tid}",
            author=author.get_text(strip=True) if author else "",
        )


def collect(db, account, now, site_factory=DockerChromeSite):
    aid = account.id
    db.execute(
        jobs.update()
        .where(
            jobs.c.account_id == aid, jobs.c.status == "waiting", jobs.c.next_run <= now
        )
        .values(status="pending", page=jobs.c.first_page, added=0, next_run=None)
    )
    db.commit()
    due = db.execute(
        sa.select(subs).where(subs.c.account_id == aid, subs.c.next_scan <= now)
    ).all()
    for fid in {s.fid for s in due}:
        if not db.scalar(
            sa.select(jobs.c.id)
            .where(
                jobs.c.account_id == aid,
                jobs.c.fid == fid,
                jobs.c.status == "pending",
                jobs.c.page == 1,
            )
            .limit(1)
        ):
            enqueue(db, aid, fid)
    if due:
        db.execute(
            subs.update()
            .where(subs.c.id.in_([s.id for s in due]))
            .values(next_scan=now + timedelta(hours=1))
        )
        db.commit()
    job = db.execute(
        sa.select(jobs)
        .where(jobs.c.account_id == aid, jobs.c.status == "pending")
        .order_by(jobs.c.id)
        .limit(1)
    ).first()
    if not job:
        return

    def history(message):
        return [
            *(job.events or [])[-49:],
            {"at": now.isoformat(), "page": job.page, "message": message},
        ]

    try:
        site = site_factory(account.base_url)
        session = site.browser_session(account)
        html = site.request(
            session, "GET", f"/forum.php?mod=forumdisplay&fid={job.fid}&page={job.page}"
        ).text
        added = 0
        for row in extract(html, job.fid, account.base_url):
            key = (posts.c.account_id == aid) & (posts.c.tid == row["tid"])
            if not db.execute(posts.update().where(key).values(**row)).rowcount:
                db.execute(posts.insert().values(**row, account_id=aid, discovered=now))
                added += 1
        done = job.page >= job.last_page
        db.execute(
            jobs.update()
            .where(jobs.c.id == job.id, jobs.c.status == "pending")
            .values(
                page=job.page if done else job.page + 1,
                added=job.added + added,
                status=(
                    ("waiting" if job.interval_hours else "completed")
                    if done
                    else "pending"
                ),
                next_run=(
                    now + timedelta(hours=job.interval_hours)
                    if done and job.interval_hours
                    else None
                ),
                note=f"已读取第 {job.page} 页",
                events=history(f"读取完成，新增 {added} 帖"),
            )
        )
    except Exception as exc:
        reason = (
            str(exc)
            if isinstance(exc, ChromeAttention)
            else "读取失败，请检查 Docker Chrome 登录状态、人工验证及板块权限"
        )
        db.rollback()
        db.execute(
            jobs.update()
            .where(jobs.c.id == job.id, jobs.c.status == "pending")
            .values(
                status="failed",
                note=reason,
                events=history(reason),
            )
        )
    db.commit()


def tick():
    with get_session_factory()() as db:
        now = datetime.now(timezone.utc)
        active = sa.or_(
            sa.exists().where(
                jobs.c.account_id == SehuatangAccount.id,
                sa.or_(
                    jobs.c.status == "pending",
                    sa.and_(jobs.c.status == "waiting", jobs.c.next_run <= now),
                ),
            ),
            sa.exists().where(
                subs.c.account_id == SehuatangAccount.id, subs.c.next_scan <= now
            ),
        )
        for account in db.scalars(
            sa.select(SehuatangAccount).where(
                SehuatangAccount.enabled.is_(True),
                SehuatangAccount.paused.is_(False),
                active,
            )
        ).all():
            aid = account.id
            now = datetime.now(timezone.utc)
            token = AccountLeaseStore.acquire(db, aid, now, ttl_seconds=300)
            if token:
                try:
                    db.refresh(account)
                    if account.enabled and not account.paused:
                        collect(db, account, now)
                finally:
                    db.rollback()
                    AccountLeaseStore.release(db, aid, token)
