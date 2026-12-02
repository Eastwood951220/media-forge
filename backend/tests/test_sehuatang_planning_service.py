from datetime import datetime, timezone
from random import Random
from sqlalchemy import select
from backend.app.models.sehuatang import SehuatangAccount, SehuatangAction
from backend.app.modules.sehuatang.planning_service import (
    ensure_daily_plan,
    reconcile_remaining_plan,
)


def test_plan_persisted_across_restart_and_edit(db_session, test_user):
    a = SehuatangAccount(
        owner_id=test_user.id, name="a", enabled=True, reply_enabled=True, reply_count=2
    )
    db_session.add(a)
    db_session.commit()
    now = datetime(2026, 12, 2, 4, tzinfo=timezone.utc)
    p = ensure_daily_plan(db_session, a, now, Random(1))
    rows = db_session.scalars(
        select(SehuatangAction).where(SehuatangAction.plan_id == p.id)
    ).all()
    assert len(rows) == 3
    snapshots = {r.id: r.scheduled_at for r in rows}
    assert ensure_daily_plan(db_session, a, now, Random(9)).id == p.id
    assert snapshots == {
        r.id: r.scheduled_at for r in db_session.scalars(select(SehuatangAction)).all()
    }
    reply = next(r for r in rows if r.kind == "reply")
    reply.status = "unknown"
    reply.submitted_at = now
    db_session.commit()
    a.reply_count = 1
    db_session.commit()
    reconcile_remaining_plan(db_session, a, now, Random(2))
    db_session.refresh(reply)
    assert reply.status == "unknown"
    assert (
        len(
            [
                r
                for r in db_session.scalars(select(SehuatangAction)).all()
                if r.kind == "reply" and r.status != "cancelled"
            ]
        )
        == 1
    )
