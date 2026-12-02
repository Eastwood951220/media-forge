import uuid
from datetime import timedelta
from sqlalchemy import select, update, delete, or_
from sqlalchemy.exc import IntegrityError
from backend.app.models.sehuatang import SehuatangAccountLease, SehuatangAction
from .planner import utc


class AccountLeaseStore:
    @staticmethod
    def acquire(db, account_id, now, ttl_seconds=120):
        token = str(uuid.uuid4())
        expiry = now + timedelta(seconds=ttl_seconds)
        count = db.execute(
            update(SehuatangAccountLease)
            .where(
                SehuatangAccountLease.account_id == account_id,
                SehuatangAccountLease.expires_at <= now,
            )
            .values(token=token, expires_at=expiry)
        ).rowcount
        if not count:
            try:
                with db.begin_nested():
                    db.add(
                        SehuatangAccountLease(
                            account_id=account_id, token=token, expires_at=expiry
                        )
                    )
                    db.flush()
            except IntegrityError:
                db.rollback()
                return None
        db.commit()
        return token

    @staticmethod
    def renew(db, account_id, token, now):
        n = db.execute(
            update(SehuatangAccountLease)
            .where(
                SehuatangAccountLease.account_id == account_id,
                SehuatangAccountLease.token == token,
                SehuatangAccountLease.expires_at > now,
            )
            .values(expires_at=now + timedelta(seconds=120))
        ).rowcount
        db.commit()
        return bool(n)

    @staticmethod
    def valid(db, account_id, token, now):
        return (
            db.scalar(
                select(SehuatangAccountLease.token).where(
                    SehuatangAccountLease.account_id == account_id,
                    SehuatangAccountLease.token == token,
                    SehuatangAccountLease.expires_at > now,
                )
            )
            is not None
        )

    @staticmethod
    def release(db, account_id, token):
        db.execute(
            delete(SehuatangAccountLease).where(
                SehuatangAccountLease.account_id == account_id,
                SehuatangAccountLease.token == token,
            )
        )
        db.commit()


class ActionRepository:
    @staticmethod
    def claim_due(db, now, worker_id, limit=2):
        # Candidates are hints; execution revalidates under the cross-process account lease.
        return list(
            db.scalars(
                select(SehuatangAction.id)
                .where(
                    or_(
                        SehuatangAction.status == "pending",
                        (SehuatangAction.status == "running")
                        & (SehuatangAction.lease_expires_at <= now),
                    ),
                    SehuatangAction.scheduled_at <= now,
                    or_(
                        SehuatangAction.next_attempt_at.is_(None),
                        SehuatangAction.next_attempt_at <= now,
                    ),
                )
                .order_by(SehuatangAction.scheduled_at)
                .limit(limit)
            ).all()
        )

    @staticmethod
    def mark_submission_intent(db, action_id, token, now):
        row = db.get(SehuatangAction, action_id)
        if not AccountLeaseStore.valid(db, row.account_id, token, now):
            raise RuntimeError("lease_lost")
        row.submitted_at = now
        db.commit()

    @staticmethod
    def finish(db, action_id, token, result, now):
        row = db.get(SehuatangAction, action_id)
        if not AccountLeaseStore.valid(db, row.account_id, token, now):
            return False
        row.status = result.state if result.state != "not_submitted" else "skipped"
        row.safe_message = result.reason
        row.remote_post_id = result.remote_post_id or row.remote_post_id
        row.remote_url = result.remote_url or row.remote_url
        if result.state in ("succeeded", "already_done"):
            row.confirmed_at = now
        db.commit()
        return True
