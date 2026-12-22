from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.app.core.dependencies import CurrentUser, get_db, get_storage_task_service
from backend.app.modules.crawler.runs.schemas import CrawlRunRead
from backend.app.modules.content.daily_recommendations.schemas import (
    DailyRecommendationSelection,
    RecommendationRefreshScheduleUpdate,
    RankingRecommendationRefreshRequest,
)
from backend.app.modules.content.daily_recommendations.refresh_schedules import (
    list_refresh_schedules,
    update_refresh_schedules,
)
from backend.app.modules.content.daily_recommendations.service import (
    DAILY_RECOMMENDATION_KINDS,
    RecommendationFetchError,
    RecommendationRefreshInProgress,
    list_daily_recommendations,
    list_ranking_recommendations,
    queue_recommendation_magnet_refresh,
    refresh_daily_recommendations,
    refresh_ranking_recommendations,
    save_and_store_daily_recommendations,
    save_daily_recommendations,
    serialize_daily_recommendation,
)
from shared.schemas.common import paginated, success

router = APIRouter(
    prefix="/api/content/daily-recommendations",
    tags=["content-daily-recommendations"],
)


@router.get("")
def list_items(
    _current_user: CurrentUser,
    db: Session = Depends(get_db),
    kind: str | None = Query(default=None),
    keyword: str | None = Query(default=None, max_length=200),
    has_chinese_sub: bool = Query(default=False),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=24, ge=1, le=96),
) -> dict:
    if kind is not None and kind not in DAILY_RECOMMENDATION_KINDS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"不支持的推荐类型: {kind}",
        )
    data = list_daily_recommendations(
        db,
        kind=kind,
        keyword=keyword,
        has_chinese_sub=has_chinese_sub,
        page=page,
        limit=limit,
    )
    response = paginated(rows=data["rows"], total=data["total"])
    response.update(
        {
            "page": data["page"],
            "limit": data["limit"],
            "all_total": data["all_total"],
            "counts": data["counts"],
            "last_refreshed_at": data["last_refreshed_at"],
        }
    )
    if "subtitle_view" in data:
        response["subtitle_view"] = data["subtitle_view"]
    return response


@router.get("/rankings")
def list_ranking_items(
    _current_user: CurrentUser,
    db: Session = Depends(get_db),
    tab: str = Query(...),
    period: str | None = Query(default=None),
    category: str | None = Query(default=None),
    year: int | None = Query(default=None),
    keyword: str | None = Query(default=None, max_length=200),
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=24, ge=1, le=96),
) -> dict:
    try:
        data = list_ranking_recommendations(
            db,
            tab=tab,
            period=period,
            category=category,
            year=year,
            keyword=keyword,
            page=page,
            limit=limit,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except RecommendationRefreshInProgress as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except RecommendationFetchError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

    response = paginated(rows=data["rows"], total=data["total"])
    response.update(
        {
            "page": data["page"],
            "limit": data["limit"],
            "all_total": data["all_total"],
            "last_refreshed_at": data["last_refreshed_at"],
            "tab": data["tab"],
        }
    )
    return response


@router.get("/refresh-schedules")
def get_refresh_schedules(
    _current_user: CurrentUser,
    db: Session = Depends(get_db),
) -> dict:
    return success(data=list_refresh_schedules(db))


@router.put("/refresh-schedules")
def save_refresh_schedules(
    body: RecommendationRefreshScheduleUpdate,
    _current_user: CurrentUser,
    db: Session = Depends(get_db),
) -> dict:
    try:
        rows = update_refresh_schedules(db, list(body.schedules))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    from backend.app.modules.content.daily_recommendations.scheduler import (
        recommendation_scheduler,
    )

    recommendation_scheduler.configure()
    return success(data=rows, msg="定时刷新配置已保存")


@router.post("/rankings/refresh")
def refresh_ranking_items(
    body: RankingRecommendationRefreshRequest,
    _current_user: CurrentUser,
    db: Session = Depends(get_db),
) -> dict:
    try:
        summary = refresh_ranking_recommendations(
            db,
            tab=body.tab,
            period=body.period,
            category=body.category,
            year=body.year,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except RecommendationRefreshInProgress as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except RecommendationFetchError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    return success(data=summary, msg="榜单已刷新")


@router.post("/refresh")
def refresh(_current_user: CurrentUser, db: Session = Depends(get_db)) -> dict:
    try:
        summary = refresh_daily_recommendations(db)
    except RecommendationRefreshInProgress as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except RecommendationFetchError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    return success(data=summary, msg="每日推荐已刷新")


def _save_selection(
    db: Session,
    ids: list[uuid.UUID],
    user_id: uuid.UUID,
) -> dict:
    try:
        rows = save_daily_recommendations(db, ids=ids, user_id=user_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except RecommendationFetchError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return {
        "rows": [serialize_daily_recommendation(row) for row in rows],
        "movie_ids": [str(row.movie_id) for row in rows if row.movie_id],
    }


def _save_and_store_selection(
    db: Session,
    ids: list[uuid.UUID],
    user_id: uuid.UUID,
    storage_service,
) -> dict:
    try:
        return save_and_store_daily_recommendations(
            db,
            ids=ids,
            user_id=user_id,
            storage_service=storage_service,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except RecommendationFetchError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/save")
def save_items(
    body: DailyRecommendationSelection,
    current_user: CurrentUser,
    db: Session = Depends(get_db),
) -> dict:
    return success(data=_save_selection(db, body.ids, current_user.id))



@router.post("/magnet-refresh", status_code=status.HTTP_201_CREATED)
def refresh_recommendation_magnets(
    body: DailyRecommendationSelection, current_user: CurrentUser, db: Session = Depends(get_db),
) -> dict:
    try:
        run = queue_recommendation_magnet_refresh(db, ids=body.ids, user_id=current_user.id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return success(data=CrawlRunRead.model_validate(run).model_dump(mode="json"))

@router.post("/save-and-store")
def save_and_store_items(
    body: DailyRecommendationSelection,
    current_user: CurrentUser,
    db: Session = Depends(get_db),
    storage_service=Depends(get_storage_task_service),
) -> dict:
    data = _save_and_store_selection(db, body.ids, current_user.id, storage_service)
    return success(data=data)


@router.post("/{recommendation_id}/save")
def save_one(
    recommendation_id: uuid.UUID,
    current_user: CurrentUser,
    db: Session = Depends(get_db),
) -> dict:
    return success(data=_save_selection(db, [recommendation_id], current_user.id))


@router.post("/{recommendation_id}/save-and-store")
def save_and_store_one(
    recommendation_id: uuid.UUID,
    current_user: CurrentUser,
    db: Session = Depends(get_db),
    storage_service=Depends(get_storage_task_service),
) -> dict:
    data = _save_and_store_selection(
        db,
        [recommendation_id],
        current_user.id,
        storage_service,
    )
    return success(data=data)
