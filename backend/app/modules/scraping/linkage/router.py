import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from backend.app.core.dependencies import CurrentUser, get_db
from backend.app.models.media_linkage import MediaLinkageJob
from backend.app.modules.scraping.linkage.service import owned_job, retry_job, serialize_job
from shared.schemas.common import success

router = APIRouter(prefix="/api/scraping/linkage", tags=["scraping"])


@router.get("")
def list_linkage_jobs(current_user: CurrentUser, db: Session = Depends(get_db),
                      page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100)):
    owned = MediaLinkageJob.created_by == current_user.id
    rows = db.scalars(select(MediaLinkageJob).where(owned)
                      .order_by(MediaLinkageJob.created_at.desc(), MediaLinkageJob.id.desc())
                      .offset((page - 1) * size).limit(size))
    total = db.scalar(select(func.count()).select_from(MediaLinkageJob).where(owned))
    return success(data={"rows": [serialize_job(row) for row in rows], "total": total})


@router.get("/{job_id}")
def get_linkage_job(job_id: uuid.UUID, current_user: CurrentUser, db: Session = Depends(get_db)):
    try:
        return success(data=serialize_job(owned_job(db, job_id, current_user.id)))
    except LookupError as exc:
        raise HTTPException(404, detail=str(exc)) from exc


@router.post("/{job_id}/retry")
def retry_linkage_job(job_id: uuid.UUID, current_user: CurrentUser, db: Session = Depends(get_db)):
    try:
        return success(data=serialize_job(retry_job(db, job_id, current_user.id)))
    except LookupError as exc:
        raise HTTPException(404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)) from exc
