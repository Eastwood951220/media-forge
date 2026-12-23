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
from backend.app.modules.scraping.metatube import list_metatube_providers
from backend.app.modules.scraping.scan import scan_directory
from backend.app.modules.scraping.schemas import ScrapingConfigUpdate
from backend.app.modules.scraping.tasks.schemas import ScrapingTaskCreate
from backend.app.modules.scraping.tasks.logs import read_scraping_item_logs
from backend.app.modules.scraping.tasks.serializers import item_to_dict, task_to_dict
from backend.app.modules.scraping.tasks.service import ScrapingTaskService
from backend.app.modules.scraping.tasks.worker import ensure_scraping_worker_started
from shared.schemas.common import success

router = APIRouter(prefix="/api/scraping", tags=["scraping"])


@router.get("/config")
def get_scraping_config(_current_user: CurrentUser) -> dict:
    return success(data=ScrapingConfigService().get_public_config())


@router.post("/config/secrets/{field}")
def reveal_scraping_secret(
    field: Literal["api_key", "metatube_token", "jellyfin_api_key", "jellyfin_delete_webhook_secret"],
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


@router.get("/metatube/providers")
def get_metatube_providers(_current_user: CurrentUser) -> dict:
    config = ScrapingConfigService().get_raw_config()
    if not config.get("metatube_url"):
        return success(data=[])
    try:
        return success(data=list_metatube_providers(config["metatube_url"]))
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="无法读取 MetaTube 影片来源") from exc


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


@router.post("/tasks")
def create_scraping_task(
    body: ScrapingTaskCreate,
    current_user: CurrentUser,
    db: Session = Depends(get_db),
) -> dict:
    service = ScrapingTaskService(db)
    try:
        task = service.create_task(
            list(body.movie_ids),
            current_user.id,
            config=ScrapingConfigService().get_raw_config(),
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    ensure_scraping_worker_started()
    return success(data=task_to_dict(task))


@router.get("/tasks")
def list_scraping_tasks(
    current_user: CurrentUser,
    db: Session = Depends(get_db),
    page: int = 1,
    size: int = 20,
    status: str | None = None,
    jellyfin_library_id: str | None = None,
) -> dict:
    from backend.app.modules.jellyfin.sync import library_snapshot_valid
    valid = library_snapshot_valid(db)
    if jellyfin_library_id and not valid:
        return success(data={"rows": [], "total": 0, "page": page, "size": size})
    service = ScrapingTaskService(db)
    rows = service.list_tasks(user_id=current_user.id, page=page, size=size, status=status, jellyfin_library_id=jellyfin_library_id)
    total = service.count_tasks(user_id=current_user.id, status=status, jellyfin_library_id=jellyfin_library_id)
    libraries = service.repository.library_map([row.id for row in rows]) if valid else {}
    return success(data={"rows": [{**task_to_dict(row), "jellyfin_libraries": libraries.get(row.id, [])} for row in rows], "total": total, "page": page, "size": size})


def _owned_scraping_item(item_id: uuid.UUID, user_id: uuid.UUID, service: ScrapingTaskService):
    item = service.repository.get_item(item_id)
    if item is None or item.task.created_by != user_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="子任务不存在")
    return item


@router.get("/tasks/items/{item_id}")
def get_scraping_item(
    item_id: uuid.UUID,
    current_user: CurrentUser,
    db: Session = Depends(get_db),
) -> dict:
    item = _owned_scraping_item(item_id, current_user.id, ScrapingTaskService(db))
    return success(data=item_to_dict(item))


@router.get("/tasks/items/{item_id}/logs")
def get_scraping_item_logs(
    item_id: uuid.UUID,
    current_user: CurrentUser,
    db: Session = Depends(get_db),
) -> dict:
    _owned_scraping_item(item_id, current_user.id, ScrapingTaskService(db))
    return success(data=read_scraping_item_logs(str(item_id)))


@router.get("/tasks/{task_id}")
def get_scraping_task(
    task_id: str,
    current_user: CurrentUser,
    db: Session = Depends(get_db),
) -> dict:
    service = ScrapingTaskService(db)
    try:
        task = service.get_task(uuid.UUID(task_id), current_user.id)
    except (LookupError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="任务不存在") from exc
    payload = task_to_dict(task)
    payload["items"] = [item_to_dict(item) for item in task.items]
    return success(data=payload)


@router.post("/tasks/{task_id}/cancel")
def cancel_scraping_task(
    task_id: str,
    current_user: CurrentUser,
    db: Session = Depends(get_db),
) -> dict:
    service = ScrapingTaskService(db)
    try:
        task = service.cancel_task(uuid.UUID(task_id), current_user.id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="任务不存在") from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return success(data=task_to_dict(task))


@router.post("/tasks/{task_id}/retry")
def retry_scraping_task(
    task_id: str,
    current_user: CurrentUser,
    db: Session = Depends(get_db),
) -> dict:
    service = ScrapingTaskService(db)
    try:
        task = service.retry_task(
            uuid.UUID(task_id),
            current_user.id,
            config=ScrapingConfigService().get_raw_config(),
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="任务不存在") from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    ensure_scraping_worker_started()
    return success(data=task_to_dict(task))
