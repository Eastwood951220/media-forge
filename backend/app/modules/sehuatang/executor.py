import os
import threading
from datetime import timedelta
from sqlalchemy import select
from backend.app.models.sehuatang import SehuatangAccount, SehuatangAction
from .types import AccountAuth, SessionData, OperationResult
from .planner import utc, TZ
from .repository import AccountLeaseStore, ActionRepository


def load_session(account, cipher, site):
    if hasattr(site, "browser_session"):
        return site.browser_session(account)
    if account.auth_mode == "password" and not account.encrypted_session:
        data = cipher.decrypt(account.encrypted_credentials)
        return site.login(
            AccountAuth(
                "password",
                account.username,
                data.get("password"),
                account.question_id,
                data.get("answer"),
            )
        )
    if account.encrypted_session:
        data = cipher.decrypt(account.encrypted_session)
        session = SessionData(data["cookies"], data["user_agent"], data.get("user_id"))
    else:
        data = cipher.decrypt(account.encrypted_credentials)
        session = SessionData(
            data.get("cookies") or [], account.session_ua or "Mozilla/5.0"
        )
    result = site.test_session(session)
    if result.state == "succeeded":
        return session
    # Only an absent/expired login can trigger normal login. A challenge stops here.
    if account.auth_mode == "password" and result.reason == "登录已失效":
        data = cipher.decrypt(account.encrypted_credentials)
        return site.login(
            AccountAuth(
                "password",
                account.username,
                data.get("password"),
                account.question_id,
                data.get("answer"),
            )
        )
    raise ValueError("会话失效或需要人工验证")


class Heartbeat:
    def __init__(self, factory, account_id, token, clock):
        self.factory, self.account_id, self.token, self.clock = (
            factory,
            account_id,
            token,
            clock,
        )
        self.stop = threading.Event()
        self.lost = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True)

    def run(self):
        while not self.stop.wait(30):
            try:
                with self.factory() as db:
                    if not AccountLeaseStore.renew(
                        db, self.account_id, self.token, self.clock()
                    ):
                        self.lost.set()
                        return
            except Exception:
                self.lost.set()
                return

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *args):
        self.stop.set()
        self.thread.join(timeout=2)


def execute_action(action_id, *, session_factory, site_factory, cipher, clock, rng):
    with session_factory() as db:
        action = db.get(SehuatangAction, action_id)
        if (
            not action
            or not action.account_id
            or action.status not in ("pending", "running")
        ):
            return
        account_id = action.account_id
        token = AccountLeaseStore.acquire(db, account_id, clock())
        if not token:
            return
        try:
            db.expire_all()
            action = db.get(SehuatangAction, action_id)
            account = db.get(SehuatangAccount, account_id)
            if action.status not in ("pending", "running"):
                return
            now = clock()
            from .planning_service import ensure_daily_plan

            ensure_daily_plan(db, account, now, rng)
            db.refresh(action)
            if action.status not in ("pending", "running"):
                return
            if (
                action.status == "running"
                and action.lease_expires_at
                and utc(action.lease_expires_at) > now
            ):
                return
            if action.submitted_at:
                action.status = "unknown"
                action.safe_message = "中断后可能已提交，请只读核实"
                db.commit()
                return
            if (
                now >= utc(action.expires_at)
                or now.astimezone(TZ).date() != action.local_date
            ):
                action.status = "skipped"
                action.safe_message = "执行窗口已结束"
                db.commit()
                return
            if (
                not account.enabled
                or account.paused
                or not getattr(account, action.kind + "_enabled")
            ):
                action.status = "cancelled"
                db.commit()
                return
            if utc(action.scheduled_at) > now:
                return
            if action.kind == "reply" and os.getenv("SEHUATANG_WRITES_VERIFIED") != "1":
                # An unverified reply is not a session failure. Do not connect,
                # record an intent, or pause unrelated daily forum visits.
                action.status = "skipped"
                action.safe_message = "站点回帖写入尚未验收，已跳过；每日访问不受影响"
                db.commit()
                return
            if account.last_operation_at and now < utc(
                account.last_operation_at
            ) + timedelta(seconds=300):
                action.next_attempt_at = utc(account.last_operation_at) + timedelta(
                    seconds=300
                )
                db.commit()
                return
            action.started_at = action.started_at or now
            action.status = "running"
            action.lease_owner = token
            action.lease_expires_at = now + timedelta(seconds=120)
            action.attempt_count += 1
            db.commit()
            with Heartbeat(session_factory, account_id, token, clock) as heartbeat:
                try:
                    site = site_factory(account.base_url)

                    def submission_allowed():
                        return (
                            not heartbeat.lost.is_set()
                            and clock() < utc(action.expires_at)
                            and clock().astimezone(TZ).date() == action.local_date
                            and AccountLeaseStore.valid(db, account_id, token, clock())
                        )

                    site.before_submit = submission_allowed
                    session = load_session(account, cipher, site)
                    account.encrypted_session = cipher.encrypt(
                        {
                            "cookies": session.cookies,
                            "user_agent": session.user_agent,
                            "user_id": session.user_id,
                        }
                    )
                    account.session_status = "authenticated"
                    db.commit()
                    topic = None
                    if action.kind == "reply":
                        used = set(
                            db.scalars(
                                select(SehuatangAction.tid).where(
                                    SehuatangAction.account_id == account_id,
                                    SehuatangAction.local_date == action.local_date,
                                    SehuatangAction.id != action.id,
                                    SehuatangAction.tid.is_not(None),
                                )
                            ).all()
                        )
                        topics = [
                            t
                            for t in site.list_topics(session, account.board_ids)
                            if t.tid not in used
                        ]
                        rng.shuffle(topics)
                        for candidate in topics[:3]:
                            checked = site.check_topic(session, candidate)
                            if checked.state == "needs_attention":
                                raise ValueError("需要人工验证")
                            if checked.state == "succeeded":
                                topic = candidate
                                break
                        if topic is None:
                            action.status = "skipped"
                            action.safe_message = "首页无可回复的未使用帖子"
                            db.commit()
                            return
                        action.tid = topic.tid
                        action.board_id = topic.fid
                        sent = set(
                            db.scalars(
                                select(SehuatangAction.message_snapshot).where(
                                    SehuatangAction.account_id == account_id,
                                    SehuatangAction.local_date == action.local_date,
                                    SehuatangAction.message_snapshot.is_not(None),
                                )
                            ).all()
                        )
                        messages = [
                            m for m in account.reply_messages if m not in sent
                        ] or account.reply_messages
                        if not messages:
                            raise ValueError("回复语句为空")
                        action.message_snapshot = rng.choice(messages)
                        db.commit()
                    if heartbeat.lost.is_set() or not AccountLeaseStore.valid(
                        db, account_id, token, clock()
                    ):
                        return
                    if clock() >= utc(action.expires_at):
                        action.status = "skipped"
                        db.commit()
                        return
                    ActionRepository.mark_submission_intent(
                        db, action_id, token, clock()
                    )
                    account.last_operation_at = clock()
                    db.commit()
                    result = (
                        site.signin(session)
                        if action.kind == "signin"
                        else site.reply(session, topic, action.message_snapshot)
                    )
                    if result.state == "succeeded" and action.kind == "signin":
                        result = site.verify(session, "signin")
                    if (
                        ActionRepository.finish(db, action_id, token, result, clock())
                        and result.state == "needs_attention"
                    ):
                        account.paused = True
                        account.pause_reason = result.reason
                        account.session_status = "needs_attention"
                        db.commit()
                except Exception as error:
                    db.rollback()
                    action = db.get(SehuatangAction, action_id)
                    if not AccountLeaseStore.valid(db, account_id, token, clock()):
                        return
                    if action.submitted_at:
                        result = OperationResult(
                            "unknown", "可能已提交，请只读核实，禁止重复发送"
                        )
                    elif isinstance(error, (ValueError, PermissionError)):
                        result = OperationResult(
                            "needs_attention",
                            "凭据、站点或人工验证需要处理，请检测登录状态",
                        )
                        account.paused = True
                        account.pause_reason = result.reason
                        account.session_status = "needs_attention"
                        db.commit()
                    elif action.attempt_count < 3:
                        action.status = "pending"
                        action.next_attempt_at = clock() + timedelta(
                            seconds=30 * 2**action.attempt_count
                        )
                        action.safe_message = "读取或会话检测失败，等待有限重试"
                        db.commit()
                        return
                    else:
                        result = OperationResult(
                            "needs_attention", "会话或站点访问失败，请检测登录状态"
                        )
                        account.paused = True
                        account.pause_reason = result.reason
                        account.session_status = "needs_attention"
                        db.commit()
                    ActionRepository.finish(db, action_id, token, result, clock())
        finally:
            AccountLeaseStore.release(db, account_id, token)


def verify_action(owner_id, action_id, *, session_factory, site_factory, cipher, clock):
    with session_factory() as db:
        row = db.get(SehuatangAction, action_id)
        if not row or row.owner_id != owner_id or not row.account_id:
            raise ValueError("动作不存在")
        token = AccountLeaseStore.acquire(db, row.account_id, clock())
        if not token:
            raise ValueError("账号正在执行其他操作")
        try:
            account = db.get(SehuatangAccount, row.account_id)
            site = site_factory(account.base_url)
            session = load_session(account, cipher, site)
            result = site.verify(
                session, row.kind, row.tid, row.message_snapshot, row.remote_post_id
            )
            ActionRepository.finish(db, row.id, token, result, clock())
            return result
        finally:
            AccountLeaseStore.release(db, row.account_id, token)
