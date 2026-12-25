import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from backend.app.core.dependencies import CurrentUser, get_db
from backend.app.modules.scraping.browse import DirectoryBrowseError, list_directories
from backend.app.modules.scraping.config import (
    ScrapingConfigService,
    validate_run_config,
    validate_scrape_root,
)
from backend.app.modules.scraping.scan import scan_directory
from backend.app.modules.scraping.schemas import ScrapingConfigUpdate
from shared.schemas.common import success

router = APIRouter(prefix="/api/scraping", tags=["scraping"])


@router.get("/config")
def get_scraping_config(_current_user: CurrentUser) -> dict:
    return success(data=ScrapingConfigService().get_public_config())


@router.post("/config/secrets/{field}")
def reveal_scraping_secret(
    field: Literal["api_key", "jellyfin_api_key", "jellyfin_delete_webhook_secret"],
    response: Response,
    _current_user: CurrentUser,
) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return success(data={"value": str(ScrapingConfigService().get_raw_config().get(field) or "")})


@router.put("/config")
def update_scraping_config(
    body: ScrapingConfigUpdate,
    _current_user: CurrentUser,
) -> dict:
    try:
        result = ScrapingConfigService().update_config(body)
        from backend.app.modules.jellyfin.scheduler import jellyfin_watch_scheduler
        jellyfin_watch_scheduler.configure()
        return success(data=result)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/directories")
def list_scraping_directories(
    _current_user: CurrentUser,
    path: str | None = None,
    include_hidden: bool = False,
) -> dict:
    try:
        return success(data=list_directories(path, include_hidden))
    except DirectoryBrowseError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/strm/run")
def run_scraping_strm(current_user: CurrentUser, db: Session = Depends(get_db)) -> dict:
    from backend.app.modules.scraping.linkage.service import create_job
    config = ScrapingConfigService().get_raw_config()
    reason = validate_run_config(config)
    if reason is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=reason)
    # Resolve manual targets from the live directory scan after generation, not historical storage tasks.
    job = create_job(db, current_user.id, config, movie_ids=[])
    db.commit()
    return success(data={"success": True, "status_code": None,
                         "message": "联动任务已加入队列，可在下方查看执行进度", "job_id": str(job.id)})


@router.post("/scan")
def scan_scraping_directory(
    _current_user: CurrentUser,
    db: Session = Depends(get_db),
) -> dict:
    config = ScrapingConfigService().get_raw_config()
    reason = validate_scrape_root(config)
    if reason is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=reason)
    return success(data=scan_directory(db, config).to_dict())
