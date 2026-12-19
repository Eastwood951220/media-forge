import uuid

from sqlalchemy import func, or_
from sqlalchemy.orm import Session, selectinload

from backend.app.models.crawl_run import CrawlRun
from backend.app.models.crawl_task import CrawlTask, CrawlTaskUrl
from backend.app.models.enums import TaskStatus
from backend.app.repositories.base import BaseRepository
from backend.app.schemas.crawl_task import TaskUrlEntryCreate
from shared.database.models.content import Movie
from scraper.tasks.task_utils import build_final_url, determine_source


class CrawlTaskRepository(BaseRepository):
    """Repository for CrawlTask model operations."""

    def __init__(self, session: Session) -> None:
        super().__init__(session, CrawlTask)

    def _apply_keyword_filter(self, query, keyword: str | None):
        normalized_keyword = keyword.strip() if keyword else ""
        if not normalized_keyword:
            return query
        pattern = f"%{normalized_keyword}%"
        return query.filter(
            or_(
                CrawlTask.name.ilike(pattern),
                CrawlTask.urls.any(CrawlTaskUrl.url_name.ilike(pattern)),
                CrawlTask.urls.any(CrawlTaskUrl.url.ilike(pattern)),
            )
        )

    def _owner_query(
        self,
        owner_id: uuid.UUID,
        keyword: str | None = None,
    ):
        query = (
            self.session.query(CrawlTask)
            .options(selectinload(CrawlTask.urls))
            .filter(
                CrawlTask.owner_id == owner_id,
                CrawlTask.is_system.is_(False),
            )
        )
        return self._apply_keyword_filter(query, keyword)

    def jellyfin_library_map(self, owner_id: uuid.UUID) -> dict:
        """Map owned crawler tasks to the current libraries of their source movies."""
        owned = self.session.query(CrawlTask.id).filter(
            CrawlTask.owner_id == owner_id, CrawlTask.is_system.is_(False)
        )
        if self.session.get_bind().dialect.name == "postgresql":
            membership = self.session.query(
                func.unnest(Movie.source_task_ids).label("task_id"),
                Movie.jellyfin_library_id.label("library_id"),
                Movie.jellyfin_library_name.label("library_name"),
            ).filter(Movie.jellyfin_library_id.is_not(None)).subquery()
            rows = self.session.query(
                membership.c.task_id, membership.c.library_id, membership.c.library_name,
            ).filter(membership.c.task_id.in_(owned)).distinct().all()
        else:
            owned_ids = {str(task_id) for task_id, in owned.all()}
            rows = [
                (task_id, library_id, library_name)
                for task_ids, library_id, library_name in self.session.query(
                    Movie.source_task_ids, Movie.jellyfin_library_id, Movie.jellyfin_library_name,
                ).filter(Movie.jellyfin_library_id.is_not(None))
                for task_id in (task_ids or []) if str(task_id) in owned_ids
            ]
        result = {}
        for task_id, library_id, name in rows:
            result.setdefault(uuid.UUID(str(task_id)), {})[library_id] = name or library_id
        return {
            task_id: [{"id": library_id, "name": name} for library_id, name in sorted(libraries.items())]
            for task_id, libraries in result.items()
        }

    def get_by_owner(
        self,
        owner_id: uuid.UUID,
        *,
        page: int,
        size: int,
        keyword: str | None = None,
        task_ids: list[uuid.UUID] | None = None,
    ) -> list[CrawlTask]:
        query = self._owner_query(owner_id, keyword)
        if task_ids is not None:
            query = query.filter(CrawlTask.id.in_(task_ids))
        query = query.order_by(CrawlTask.created_at.desc(), CrawlTask.id.desc())
        return query.offset((page - 1) * size).limit(size).all()

    def count_by_owner(
        self,
        owner_id: uuid.UUID,
        keyword: str | None = None,
        task_ids: list[uuid.UUID] | None = None,
    ) -> int:
        query = self.session.query(CrawlTask).filter(
            CrawlTask.owner_id == owner_id,
            CrawlTask.is_system.is_(False),
        )
        query = self._apply_keyword_filter(query, keyword)
        if task_ids is not None:
            query = query.filter(CrawlTask.id.in_(task_ids))
        return query.with_entities(func.count(CrawlTask.id)).scalar() or 0

    def get_owned(self, task_id: uuid.UUID, owner_id: uuid.UUID) -> CrawlTask | None:
        return (
            self.session.query(CrawlTask)
            .options(selectinload(CrawlTask.urls))
            .filter(
                CrawlTask.id == task_id,
                CrawlTask.owner_id == owner_id,
                CrawlTask.is_system.is_(False),
            )
            .first()
        )

    def get_owned_for_update(
        self,
        task_id: uuid.UUID,
        owner_id: uuid.UUID,
    ) -> CrawlTask | None:
        return (
            self._owner_query(owner_id)
            .filter(CrawlTask.id == task_id)
            .with_for_update()
            .first()
        )

    def get_by_name(self, owner_id: uuid.UUID, name: str) -> CrawlTask | None:
        return (
            self.session.query(CrawlTask)
            .filter(CrawlTask.owner_id == owner_id, CrawlTask.name == name)
            .first()
        )

    def build_url_values(self, entry: TaskUrlEntryCreate, position: int) -> dict:
        source = determine_source(entry.url)
        if source == "unknown":
            raise ValueError("不支持的 URL 来源")
        final_url = build_final_url(
            url=entry.url,
            url_type=entry.url_type,
            has_magnet=entry.has_magnet,
            has_chinese_sub=entry.has_chinese_sub,
            sort_type=entry.sort_type,
            source=source,
        )
        return {
            "position": position,
            "url": entry.url,
            "url_type": entry.url_type,
            "has_magnet": entry.has_magnet,
            "has_chinese_sub": entry.has_chinese_sub,
            "sort_type": entry.sort_type,
            "source": source,
            "final_url": entry.final_url or final_url,
            "url_name": entry.url_name,
        }

    def build_url_rows(self, entries: list[TaskUrlEntryCreate]) -> list[CrawlTaskUrl]:
        return [
            CrawlTaskUrl(**self.build_url_values(entry, position))
            for position, entry in enumerate(entries)
        ]

    def create_with_urls(
        self,
        *,
        owner_id: uuid.UUID,
        name: str,
        storage_location: str,
        is_skip: bool,
        urls: list[TaskUrlEntryCreate],
    ) -> CrawlTask:
        task = self.add_with_urls(
            owner_id=owner_id,
            name=name,
            storage_location=storage_location,
            is_skip=is_skip,
            urls=urls,
        )
        self.session.commit()
        self.session.refresh(task)
        return self.get_owned(task.id, owner_id) or task

    def add_with_urls(
        self,
        *,
        owner_id: uuid.UUID,
        name: str,
        storage_location: str,
        is_skip: bool,
        urls: list[TaskUrlEntryCreate],
    ) -> CrawlTask:
        task = CrawlTask(
            owner_id=owner_id,
            name=name,
            storage_location=storage_location,
            is_skip=is_skip,
        )
        task.urls = self.build_url_rows(urls)
        self.session.add(task)
        self.session.flush()
        return task

    def append_url(self, task: CrawlTask, entry: TaskUrlEntryCreate) -> CrawlTaskUrl:
        next_position = max((row.position for row in task.urls), default=-1) + 1
        row = CrawlTaskUrl(**self.build_url_values(entry, next_position))
        task.urls.append(row)
        self.session.flush()
        return row

    def replace_urls(self, task: CrawlTask, urls: list[TaskUrlEntryCreate]) -> None:
        existing_by_url = {row.url: row for row in task.urls}
        next_rows: list[CrawlTaskUrl] = []

        for position, entry in enumerate(urls):
            values = self.build_url_values(entry, position)
            row = existing_by_url.pop(entry.url, None)
            if row is None:
                row = CrawlTaskUrl(**values)
            else:
                for field, value in values.items():
                    setattr(row, field, value)
            next_rows.append(row)

        task.urls = next_rows

    # -- Status queries for movie list --

    def get_by_status(
        self,
        owner_id: uuid.UUID,
        *,
        task_status: str,
        skip: int = 0,
        limit: int = 20,
    ) -> list[CrawlTask]:
        return (
            self.session.query(CrawlTask)
            .options(selectinload(CrawlTask.urls))
            .filter(
                CrawlTask.owner_id == owner_id,
                CrawlTask.status == task_status,
                CrawlTask.is_system.is_(False),
            )
            .order_by(CrawlTask.created_at.desc())
            .offset(skip)
            .limit(limit)
            .all()
        )

    def count_by_status(self, owner_id: uuid.UUID, *, task_status: str) -> int:
        return (
            self.session.query(func.count(CrawlTask.id))
            .filter(
                CrawlTask.owner_id == owner_id,
                CrawlTask.status == task_status,
                CrawlTask.is_system.is_(False),
            )
            .scalar()
            or 0
        )

    def get_owner_stats(self, owner_id: uuid.UUID) -> dict:
        rows = (
            self.session.query(CrawlTask.status, func.count(CrawlTask.id))
            .filter(
                CrawlTask.owner_id == owner_id,
                CrawlTask.is_system.is_(False),
            )
            .group_by(CrawlTask.status)
            .all()
        )
        counts: dict[str, int] = {s.value: 0 for s in TaskStatus}
        for status_val, cnt in rows:
            counts[status_val] = cnt
        return {
            "total": sum(counts.values()),
            **counts,
        }

    def get_task_detail(self, task_id: uuid.UUID, owner_id: uuid.UUID) -> CrawlTask | None:
        return (
            self.session.query(CrawlTask)
            .options(selectinload(CrawlTask.urls))
            .filter(
                CrawlTask.id == task_id,
                CrawlTask.owner_id == owner_id,
                CrawlTask.is_system.is_(False),
            )
            .first()
        )

    def get_dict_by_owner(self, owner_id: uuid.UUID) -> list[dict[str, str]]:
        """Return task ID-to-name mapping for the owner."""
        rows = (
            self.session.query(CrawlTask.id, CrawlTask.name)
            .filter(
                CrawlTask.owner_id == owner_id,
                CrawlTask.is_system.is_(False),
            )
            .order_by(CrawlTask.name.asc())
            .all()
        )
        return [{"id": str(row.id), "name": row.name} for row in rows]

    def get_enabled_dict_by_owner(self, owner_id: uuid.UUID) -> list[dict[str, str]]:
        rows = (
            self.session.query(CrawlTask.id, CrawlTask.name)
            .filter(
                CrawlTask.owner_id == owner_id,
                CrawlTask.is_skip.is_(False),
                CrawlTask.is_system.is_(False),
            )
            .order_by(CrawlTask.name.asc())
            .all()
        )
        return [{"id": str(row.id), "name": row.name} for row in rows]

    def get_summary_stats(self, owner_id: uuid.UUID) -> dict[str, int]:
        total = self.session.query(func.count(CrawlTask.id)).filter(
            CrawlTask.owner_id == owner_id,
            CrawlTask.is_system.is_(False),
        ).scalar() or 0
        enabled = self.session.query(func.count(CrawlTask.id)).filter(
            CrawlTask.owner_id == owner_id,
            CrawlTask.is_skip.is_(False),
            CrawlTask.is_system.is_(False),
        ).scalar() or 0
        disabled = total - enabled
        return {
            "total": total,
            "enabled": enabled,
            "disabled": disabled,
        }

    def get_latest_runs_by_task_ids(self, task_ids: list[uuid.UUID]) -> dict[uuid.UUID, CrawlRun]:
        if not task_ids:
            return {}

        ranked = (
            self.session.query(
                CrawlRun.id.label("run_id"),
                CrawlRun.task_id.label("task_id"),
                func.row_number()
                .over(
                    partition_by=CrawlRun.task_id,
                    order_by=(CrawlRun.created_at.desc(), CrawlRun.id.desc()),
                )
                .label("rank"),
            )
            .filter(CrawlRun.task_id.in_(task_ids))
            .subquery()
        )
        rows = (
            self.session.query(CrawlRun)
            .join(ranked, CrawlRun.id == ranked.c.run_id)
            .filter(ranked.c.rank == 1)
            .all()
        )
        return {row.task_id: row for row in rows if row.task_id is not None}
