import os
import random
import uuid
from contextlib import contextmanager
from dataclasses import asdict
from datetime import datetime, timezone, timedelta
from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import select, update, delete, func
from backend.app.core.dependencies import CurrentUser, DbSession
from backend.app.models.sehuatang import (
    SehuatangAccount,
    SehuatangAction,
    SehuatangDailyPlan,
    SehuatangAccountLease,
    SehuatangWeeklyPlan,
)
from shared.schemas.common import success
from .accounts import AccountService, serialize_account
from .credentials import CredentialCipher, CredentialUnavailable
from .schemas import AccountCreate, AccountUpdate
from .types import AccountAuth, SessionData, OperationResult
from .repository import AccountLeaseStore, ActionRepository
from .planning_service import ensure_daily_plan, reconcile_remaining_plan
from .planner import utc
from .executor import load_session
from .adapters.docker_chrome import DockerChromeSite as SehuatangSite, ChromeAttention

from fastapi.routing import APIRoute
from fastapi.exceptions import RequestValidationError


class SecretSafeRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def safe_handler(request):
            try:
                return await handler(request)
            except RequestValidationError:
                raise HTTPException(
                    422, "配置格式错误，请检查登录字段、板块、语句与时间范围"
                ) from None

        return safe_handler


router = APIRouter(
    prefix="/api/sehuatang", tags=["sehuatang"], route_class=SecretSafeRoute
)


def now():
    return datetime.now(timezone.utc)


def cipher_required():
    try:
        return CredentialCipher.from_environment()
    except CredentialUnavailable as e:
        raise HTTPException(503, str(e)) from None


def owned(db, owner_id, account_id):
    return AccountService(db, None).get_owned(owner_id, account_id)


def output(row, cipher=None, db=None):
    try:
        data = serialize_account(row, cipher)
    except CredentialUnavailable:
        raise HTTPException(503, "凭据无法解密，请核对密钥") from None
    data["chrome_account_bound"] = os.getenv("SEHUATANG_CHROME_ACCOUNT_ID") == str(row.id)
    if db is not None:
        pending = db.scalars(
            select(SehuatangAction)
            .where(
                SehuatangAction.account_id == row.id,
                SehuatangAction.status == "pending",
            )
            .order_by(SehuatangAction.scheduled_at)
        ).all()
        for kind in ("signin", "reply"):
            action = next(
                (r for r in pending if r.kind == kind and utc(r.expires_at) > now()),
                None,
            )
            data["next_" + kind + "_at"] = action.scheduled_at if action else None
        plan = db.scalar(
            select(SehuatangDailyPlan)
            .where(SehuatangDailyPlan.account_id == row.id)
            .order_by(SehuatangDailyPlan.local_date.desc())
        )
        data["planning_note"] = plan.planning_note if plan else None
        from .planner import TZ

        day = now().astimezone(TZ).date()
        monday = day - timedelta(days=day.weekday())
        weekly = db.scalar(
            select(SehuatangWeeklyPlan).where(
                SehuatangWeeklyPlan.account_id == row.id,
                SehuatangWeeklyPlan.week_start == monday,
            )
        )
        data["weekly_rest_days"] = weekly.rest_days if weekly else []
    return data


@contextmanager
def locked(db, account_id):
    token = AccountLeaseStore.acquire(db, account_id, now())
    if not token:
        raise HTTPException(409, "账号正在执行操作，请稍后重试")
    try:
        yield token
    finally:
        AccountLeaseStore.release(db, account_id, token)


@router.get("/accounts")
def list_accounts(db: DbSession, user: CurrentUser):
    try:
        cipher = CredentialCipher.from_environment()
    except CredentialUnavailable:
        cipher = None
    rows = db.scalars(
        select(SehuatangAccount)
        .where(SehuatangAccount.owner_id == user.id)
        .order_by(SehuatangAccount.created_at.desc())
    ).all()
    return success(
        data={
            "items": [output(r, cipher, db) for r in rows],
            "credential_key_ready": cipher is not None,
            "chrome_configured": bool(os.getenv("SEHUATANG_CHROME_CDP_URL")),
            "writes_verified": os.getenv("SEHUATANG_WRITES_VERIFIED") == "1",
        }
    )


@router.post("/accounts")
def create_account(body: AccountCreate, db: DbSession, user: CurrentUser):
    cipher = cipher_required()
    row = AccountService(db, cipher).create(user.id, body)
    if row.enabled:
        with locked(db, row.id):
            ensure_daily_plan(db, row, now(), random.SystemRandom())
    return success(data=output(row, cipher, db))


@router.get("/accounts/{account_id}")
def get_account(account_id: uuid.UUID, db: DbSession, user: CurrentUser):
    return success(data=output(owned(db, user.id, account_id), cipher_required(), db))


@router.patch("/accounts/{account_id}")
def update_account(
    account_id: uuid.UUID, body: AccountUpdate, db: DbSession, user: CurrentUser
):
    owned(db, user.id, account_id)
    cipher = cipher_required()
    with locked(db, account_id):
        row = AccountService(db, cipher).update(user.id, account_id, body)
        reconcile_remaining_plan(db, row, now(), random.SystemRandom())
    return success(data=output(row, cipher, db))


@router.post("/accounts/{account_id}/test-session")
def test_session(account_id: uuid.UUID, db: DbSession, user: CurrentUser):
    row = owned(db, user.id, account_id)
    cipher = cipher_required()
    with locked(db, account_id):
        site = SehuatangSite(row.base_url)
        try:
            session = load_session(row, cipher, site)
            row.encrypted_session = cipher.encrypt(asdict(session))
            row.session_status = "authenticated"
            reason = "登录检测通过；未核实访问奖励，未回帖"
            if row.paused:
                if row.pause_reason != "用户暂停":
                    row.pause_reason = "登录已确认，请点击恢复自动任务"
                reason = "登录检测通过；自动任务仍暂停，请点击恢复自动任务"
            result = OperationResult("succeeded", reason)
        except ChromeAttention as error:
            row.session_status = "needs_attention"
            result = OperationResult("needs_attention", str(error))
        except Exception:
            row.session_status = "needs_attention"
            result = OperationResult(
                "needs_attention", "登录未确认，请检查凭据、网络或人工验证"
            )
        if result.state != "succeeded" and row.paused and row.pause_reason != "用户暂停":
            row.pause_reason = result.reason
        db.commit()
    return success(data=asdict(result))


@router.post("/accounts/{account_id}/signin")
def signin(account_id: uuid.UUID, db: DbSession, user: CurrentUser):
    row = owned(db, user.id, account_id)
    cipher_required()
    with locked(db, account_id):
        if not row.enabled or row.paused or not row.signin_enabled:
            raise HTTPException(409, "请先启用账号和访问并解除暂停")
        plan = ensure_daily_plan(db, row, now(), random.SystemRandom())
        action = db.scalar(
            select(SehuatangAction).where(
                SehuatangAction.plan_id == plan.id, SehuatangAction.kind == "signin"
            )
        )
        if action is None:
            raise HTTPException(
                409,
                "今日访问窗口已结束或账号已暂停",
            )
        if action.status == "pending":
            action.scheduled_at = max(
                now(),
                (
                    utc(row.last_operation_at) + timedelta(seconds=300)
                    if row.last_operation_at
                    else now()
                ),
            )
            db.commit()
        return success(
            data={
                "action_id": str(action.id),
                "status": action.status,
                "message": "已使用当天访问任务，不会重复创建",
            }
        )


@router.post("/accounts/{account_id}/reply")
def reply(account_id: uuid.UUID, db: DbSession, user: CurrentUser):
    row = owned(db, user.id, account_id)
    cipher_required()
    from .manual_reply import queue_manual_reply

    with locked(db, account_id):
        action = queue_manual_reply(db, row, now(), random.SystemRandom())
        return success(
            data={
                "action_id": str(action.id),
                "status": action.status,
                "scheduled_at": action.scheduled_at,
                "message": "已使用当天回帖任务，请在操作历史查看结果；排队不代表已发表",
            }
        )


@router.post("/accounts/{account_id}/pause")
def pause(account_id: uuid.UUID, db: DbSession, user: CurrentUser):
    row = owned(db, user.id, account_id)
    with locked(db, account_id):
        row.paused = True
        row.pause_reason = "用户暂停"
        db.execute(
            update(SehuatangAction)
            .where(
                SehuatangAction.account_id == account_id,
                SehuatangAction.status == "pending",
            )
            .values(status="cancelled")
        )
        db.commit()
    return success(data=output(row, None, db))


@router.post("/accounts/{account_id}/resume")
def resume(account_id: uuid.UUID, db: DbSession, user: CurrentUser):
    row = owned(db, user.id, account_id)
    cipher = cipher_required()
    with locked(db, account_id):
        if row.session_status != "authenticated":
            raise HTTPException(409, "请先通过登录检测")
        row.paused = False
        row.pause_reason = None
        db.commit()
        reconcile_remaining_plan(db, row, now(), random.SystemRandom())
    return success(data=output(row, cipher, db))


@router.delete("/accounts/{account_id}")
def delete_account(account_id: uuid.UUID, db: DbSession, user: CurrentUser):
    row = owned(db, user.id, account_id)
    with locked(db, account_id):
        db.execute(
            update(SehuatangAction)
            .where(
                SehuatangAction.account_id == account_id,
                SehuatangAction.status == "pending",
            )
            .values(status="cancelled")
        )
        db.execute(
            update(SehuatangAction)
            .where(SehuatangAction.account_id == account_id)
            .values(account_id=None)
        )
        db.execute(
            update(SehuatangDailyPlan)
            .where(SehuatangDailyPlan.account_id == account_id)
            .values(account_id=None)
        )
        db.execute(
            delete(SehuatangAccountLease).where(
                SehuatangAccountLease.account_id == account_id
            )
        )
        db.execute(
            update(SehuatangWeeklyPlan)
            .where(SehuatangWeeklyPlan.account_id == account_id)
            .values(account_id=None)
        )
        db.delete(row)
        db.commit()
    return success(data=None)


@router.get("/accounts/{account_id}/actions")
def actions(
    account_id: uuid.UUID,
    db: DbSession,
    user: CurrentUser,
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    kind: str | None = None,
    status: str | None = None,
    local_date: str | None = None,
):
    owned(db, user.id, account_id)
    q = select(SehuatangAction).where(
        SehuatangAction.account_id == account_id, SehuatangAction.owner_id == user.id
    )
    if kind:
        q = q.where(SehuatangAction.kind == kind)
    if status:
        q = q.where(SehuatangAction.status == status)
    if local_date:
        from datetime import date

        try:
            day = date.fromisoformat(local_date)
        except ValueError:
            raise HTTPException(422, "日期格式应为 YYYY-MM-DD") from None
        q = q.where(SehuatangAction.local_date == day)
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.scalars(
        q.order_by(SehuatangAction.scheduled_at.desc())
        .offset((page - 1) * size)
        .limit(size)
    ).all()
    fields = (
        "id",
        "kind",
        "status",
        "scheduled_at",
        "expires_at",
        "started_at",
        "submitted_at",
        "confirmed_at",
        "tid",
        "board_id",
        "message_snapshot",
        "remote_url",
        "safe_message",
    )
    return success(
        data={
            "items": [{f: getattr(r, f) for f in fields} for r in rows],
            "total": total,
            "page": page,
            "size": size,
        }
    )


@router.post("/accounts/{account_id}/actions/{action_id}/verify")
def verify(
    account_id: uuid.UUID, action_id: uuid.UUID, db: DbSession, user: CurrentUser
):
    row = owned(db, user.id, account_id)
    cipher = cipher_required()
    action = db.get(SehuatangAction, action_id)
    if not action or action.account_id != account_id or action.owner_id != user.id:
        raise HTTPException(404, "动作不存在")
    if action.status not in ("unknown", "needs_attention"):
        raise HTTPException(409, "仅核实结果不明的动作")
    if (
        action.kind == "signin"
        and action.local_date
        != now().astimezone(__import__("zoneinfo").ZoneInfo("Asia/Shanghai")).date()
    ):
        return success(
            data=asdict(
                OperationResult(
                    "unknown", "历史日期缺少可验证证据，不能用今日访问状态代替"
                )
            )
        )
    with locked(db, account_id) as token:
        try:
            site = SehuatangSite(row.base_url)
            session = load_session(row, cipher, site)
            result = site.verify(
                session,
                action.kind,
                action.tid,
                action.message_snapshot,
                action.remote_post_id,
            )
            ActionRepository.finish(db, action.id, token, result, now())
        except Exception:
            result = OperationResult("unknown", "只读核实失败，未重复提交")
    return success(data=asdict(result))


@router.get("/actions")
def daily_actions(
    db: DbSession,
    user: CurrentUser,
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    account_id: uuid.UUID | None = None,
    kind: str | None = None,
    status: str | None = None,
    local_date: str | None = None,
):
    from datetime import date
    from .planner import TZ

    try:
        day = (
            date.fromisoformat(local_date)
            if local_date
            else now().astimezone(TZ).date()
        )
    except ValueError:
        raise HTTPException(422, "日期格式应为 YYYY-MM-DD") from None
    q = select(SehuatangAction).where(
        SehuatangAction.owner_id == user.id, SehuatangAction.local_date == day
    )
    if account_id:
        q = q.where(SehuatangAction.account_id == account_id)
    if kind:
        q = q.where(SehuatangAction.kind == kind)
    if status:
        q = q.where(SehuatangAction.status == status)
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.scalars(
        q.order_by(SehuatangAction.scheduled_at.desc())
        .offset((page - 1) * size)
        .limit(size)
    ).all()
    fields = (
        "id",
        "account_id",
        "account_name_snapshot",
        "local_date",
        "kind",
        "status",
        "scheduled_at",
        "started_at",
        "submitted_at",
        "confirmed_at",
        "tid",
        "board_id",
        "message_snapshot",
        "remote_url",
        "safe_message",
    )
    return success(
        data={
            "items": [{f: getattr(r, f) for f in fields} for r in rows],
            "total": total,
            "page": page,
            "size": size,
        }
    )
