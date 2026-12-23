import hmac
import logging
import re

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from backend.app.core.dependencies import CurrentUser, get_db
from backend.app.modules.jellyfin.client import JellyfinClient, JellyfinError
from backend.app.modules.jellyfin.sync import config_fingerprint, get_sync_state, sync_jellyfin_watch_state, sync_jellyfin_library_membership
from backend.app.modules.jellyfin.refresh import refresh_configured_libraries
from backend.app.modules.scraping.config import ScrapingConfigService
from shared.schemas.common import success

router = APIRouter(prefix="/api/jellyfin", tags=["jellyfin"])


def configured_client() -> JellyfinClient:
    config = ScrapingConfigService().get_raw_config()
    return JellyfinClient(config["jellyfin_base_url"], config["jellyfin_api_key"])


@router.post("/test")
def test_connection(_current_user: CurrentUser) -> dict:
    try:
        client = configured_client()
        libraries = client.get_virtual_folders()
        root_user_id = client.get_root_user_id()
        return success(data={"library_count": len(libraries), "root_user_id": root_user_id})
    except JellyfinError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@router.get("/libraries")
def get_libraries(_current_user: CurrentUser) -> dict:
    try:
        return success(data=configured_client().get_virtual_folders())
    except JellyfinError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc


@router.get("/libraries/snapshot")
def get_library_snapshot(_current_user: CurrentUser, db: Session = Depends(get_db)) -> dict:
    from backend.app.modules.jellyfin.sync import library_snapshot_valid
    from shared.database.models.content import Movie
    if not library_snapshot_valid(db):
        return success(data=[])
    rows = db.query(Movie.jellyfin_library_id, Movie.jellyfin_library_name).filter(
        Movie.jellyfin_library_id.is_not(None)
    ).distinct().order_by(Movie.jellyfin_library_name).all()
    return success(data=[{"id": library_id, "name": name or library_id} for library_id, name in rows])


@router.post("/libraries/refresh")
def refresh_libraries(_current_user: CurrentUser, db: Session = Depends(get_db)) -> dict:
    config = ScrapingConfigService().get_raw_config()
    try:
        client = configured_client()
        results = refresh_configured_libraries(config, client=client)
        membership = sync_jellyfin_library_membership(db, client, fingerprint=config_fingerprint(config), delete_config=config)
        return success(data={"libraries": [item.to_dict() for item in results], "membership": membership.to_dict()})
    except JellyfinError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/watch/sync")
def sync_watch(_current_user: CurrentUser, db: Session = Depends(get_db)) -> dict:
    config = ScrapingConfigService().get_raw_config()
    try:
        result = sync_jellyfin_watch_state(db, configured_client(), fingerprint=config_fingerprint(config), delete_config=config)
        return success(data=result.to_dict())
    except JellyfinError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.get("/watch/status")
def get_watch_status(_current_user: CurrentUser, db: Session = Depends(get_db)) -> dict:
    state = get_sync_state(db)
    config = ScrapingConfigService().get_raw_config()
    valid = state.config_fingerprint == config_fingerprint(config) and state.last_success_at is not None
    return success(data={
        "status": state.status if valid else "not_synced",
        "last_attempt_at": state.last_attempt_at.isoformat() if state.last_attempt_at else None,
        "last_success_at": state.last_success_at.isoformat() if valid else None,
        "last_error": state.last_error if valid else None,
    })


@router.post("/webhook")
def deletion_webhook(body: dict, db: Session = Depends(get_db),
                     secret: str = Header(default="", alias="X-Jellyfin-Webhook-Secret")) -> dict:
    from backend.app.modules.jellyfin.delete_webhook import process_delete_webhook

    config = ScrapingConfigService().get_raw_config()
    expected = str(config.get("jellyfin_delete_webhook_secret") or "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", expected) or not hmac.compare_digest(expected.encode(), secret.encode()):
        raise HTTPException(status_code=401, detail="Webhook 密钥无效")
    if not config.get("jellyfin_delete_webhook_enabled"):
        raise HTTPException(status_code=403, detail="Jellyfin 删除联动未启用")
    try:
        return success(data=process_delete_webhook(db, body, config, configured_client()))
    except Exception as exc:
        db.rollback()
        logging.getLogger(__name__).exception("Jellyfin deletion webhook failed")
        raise HTTPException(status_code=502, detail="Jellyfin 云端删除未完成，请检查日志") from exc
