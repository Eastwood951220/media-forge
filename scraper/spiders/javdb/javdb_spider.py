import time

from backend.app.modules.crawler.config.conf_reader import read_crawler_runtime_config
from scraper.config.logging import get_logger
from scraper.core.exceptions import AccessBlockedError
from scraper.core.security import detect_access_state
from scraper.core.throttle import fixed_sleep, random_sleep
from scraper.spiders.base_spider import BaseSpider
from scraper.spiders.javdb.javdb_constants import (
    TASK_STATUS_COMPLETED,
    TASK_STATUS_FAILED,
    TASK_STATUS_PENDING,
    TASK_STATUS_RUNNING,
    TASK_STATUS_SKIPPED,
)
from scraper.spiders.javdb.javdb_parser import (
    parse_daily_recommendations_page,
    parse_detail_page,
    parse_ranking_recommendations_page,
    parse_search_page,
    is_ranking_access_denied,
)
from scraper.spiders.javdb.javdb_urls import (
    build_daily_page_url,
    build_ranking_page_url,
    build_task_page_url,
)
from scraper.tasks.task_schema import CrawlTask, CrawlTaskUrlEntry


class JavdbSpider(BaseSpider):
    name = "javdb"
    source = "javdb"

    def __init__(self, fetcher):
        super().__init__(fetcher)
        self.logger = get_logger(self.name)

    @staticmethod
    def _emit(message: str, log_callback=None, level: str = "INFO") -> None:
        print(message)
        if log_callback:
            log_callback(message, level)

    @staticmethod
    def _url_label(url_entry: CrawlTaskUrlEntry) -> str:
        return (
            (url_entry.url_name or "").strip()
            or (url_entry.url_type or "").strip()
            or (url_entry.final_url or url_entry.url or "").strip()
            or "-"
        )

    @staticmethod
    def _detail_url_label(task: dict) -> str:
        return (
            str(task.get("_task_url_name") or "").strip()
            or str(task.get("_task_url_type") or "").strip()
            or str(task.get("_task_final_url") or task.get("_task_url") or "").strip()
        )

    @staticmethod
    def _task_prefix(task_name: str | None, url_label: str | None = None) -> str:
        prefix = f"[{task_name}]" if task_name else ""
        if url_label:
            prefix = f"{prefix}[URL: {url_label}]"
        return prefix

    def collect_detail_tasks_for_url(
        self,
        url_entry: CrawlTaskUrlEntry,
        task_name: str,
        crawl_mode: str = "incremental",
        incremental_threshold: int = 0,
        stop_check=None,
        log_callback=None,
        on_tasks_batch_created=None,
        db_check_callback=None,
        on_item_already_exists=None,
    ) -> list[dict]:
        """Collect detail tasks from list pages for a single URL entry."""
        runtime_config = read_crawler_runtime_config()
        max_pages = runtime_config.MAX_LIST_PAGES
        detail_tasks: list[dict] = []
        seen_codes: set[str] = set()
        verification_count = 0

        url_label = self._url_label(url_entry)
        prefix = self._task_prefix(task_name, url_label)

        msg = f"{prefix} 增量阈值: {incremental_threshold}, 爬取模式: {crawl_mode}"
        self._emit(msg, log_callback, "INFO")

        final_url = url_entry.final_url or url_entry.url
        msg = f"{prefix} 开始收集列表页 url={final_url}, 最大页数={max_pages}"
        self._emit(msg, log_callback)

        page_no = 1

        while page_no <= max_pages:
            if stop_check and stop_check():
                msg = f"{prefix} 列表页 {page_no} 收到停止信号"
                self._emit(msg, log_callback, "WARNING")
                break
            page_url = build_task_page_url(final_url, page_no)
            msg = f"{prefix} 正在获取列表页 {page_no}/{max_pages}"
            self._emit(msg, log_callback)
            self.logger.info("List page: %s", page_url)

            page = self.fetch(page_url)

            access_state = detect_access_state(page)
            if not access_state.ok:
                verification_count += 1
                agent_mode = runtime_config.JAVDB_FETCH_MODE == "agent"
                if agent_mode:
                    error_message = (
                        f"{prefix} 列表页 {page_no} 需要 Chrome Agent 访问: "
                        "请确认 Chrome 插件已连接并同步 JavDB 验证状态"
                    )
                    self._emit(error_message, log_callback, "ERROR")
                    raise AccessBlockedError(error_message, access_state=access_state)
                msg = (
                    f"{prefix} 列表页 {page_no} 访问受限: "
                    f"status={access_state.status_code or '-'} reason={access_state.reason}, "
                    f"等待 {runtime_config.SECURITY_WAIT_SECONDS}s 后重试"
                )
                self._emit(msg, log_callback, "WARNING")
                if verification_count >= 5:
                    error_message = (
                        f"{prefix} 列表页 {page_no} 连续访问受限次数={verification_count}: "
                        f"{access_state.message}"
                    )
                    self._emit(error_message, log_callback, "ERROR")
                    raise AccessBlockedError(error_message, access_state=access_state)
                fixed_sleep(runtime_config.SECURITY_WAIT_SECONDS, reason="列表页访问受限")
                continue

            verification_count = 0
            page_tasks = parse_search_page(
                page=page,
                source_page=page_no,
            )

            if not page_tasks:
                msg = f"{prefix} 列表页 {page_no} 无数据, 停止收集"
                self._emit(msg, log_callback)
                break

            # Dedup: filter out codes already seen in this URL
            fresh_tasks: list[dict] = []
            for t in page_tasks:
                code = t.get("code")
                if code and code in seen_codes:
                    continue
                if code:
                    seen_codes.add(code)
                t["_task_url"] = url_entry.url
                t["_task_final_url"] = url_entry.final_url or url_entry.url
                t["_task_url_type"] = url_entry.url_type
                t["_task_source"] = url_entry.source
                t["_task_url_name"] = url_entry.url_name
                t["_task_has_magnet"] = url_entry.has_magnet
                t["_task_has_chinese_sub"] = url_entry.has_chinese_sub
                t["_task_sort_type"] = url_entry.sort_type
                fresh_tasks.append(t)

            # DB dedup: check which codes already exist in movies collection
            existing_count = 0
            if db_check_callback and fresh_tasks:
                codes_to_check = [t.get("code") for t in fresh_tasks if t.get("code")]
                if codes_to_check:
                    existing_codes = db_check_callback(codes_to_check)
                    if existing_codes:
                        crawlable_tasks: list[dict] = []
                        ignored_existing_tasks: list[dict] = []
                        kept_skipped_tasks: list[dict] = []
                        for t in fresh_tasks:
                            code = t.get("code")
                            if code and code in existing_codes:
                                t["status"] = TASK_STATUS_SKIPPED
                                t["reason"] = "already_exists"
                                existing_count += 1
                                if crawl_mode == "incremental":
                                    ignored_existing_tasks.append(t)
                                else:
                                    kept_skipped_tasks.append(t)
                                continue
                            crawlable_tasks.append(t)

                        if ignored_existing_tasks:
                            for task_info in ignored_existing_tasks:
                                if on_item_already_exists:
                                    on_item_already_exists(task_info)
                            msg = (
                                f"{prefix} 列表页 {page_no}: {len(ignored_existing_tasks)} 条已存在于数据库, "
                                "不创建子任务"
                            )
                            self._emit(msg, log_callback, "INFO")

                        if kept_skipped_tasks:
                            msg = f"{prefix} 列表页 {page_no}: {len(kept_skipped_tasks)} 条已存在于数据库, 跳过"
                            self._emit(msg, log_callback, "INFO")

                        fresh_tasks = [*kept_skipped_tasks, *crawlable_tasks]

                        if (
                                crawl_mode == "incremental"
                                and 0 < incremental_threshold <= existing_count
                        ):
                            msg = (
                                f"{prefix} 列表页 {page_no} 已存在 {existing_count} 条 "
                                f"(>= 阈值 {incremental_threshold}), 跳过后续页面"
                            )
                            self._emit(msg, log_callback, "INFO")
                            if fresh_tasks:
                                detail_tasks.extend(fresh_tasks)
                                if on_tasks_batch_created:
                                    on_tasks_batch_created(fresh_tasks)
                            msg = (
                                f"{prefix} 当前 URL 达到增量阈值，"
                                "停止该 URL 后续列表页，继续下一个 URL"
                            )
                            self._emit(msg, log_callback, "INFO")
                            break

            detail_tasks.extend(fresh_tasks)

            if on_tasks_batch_created and fresh_tasks:
                on_tasks_batch_created(fresh_tasks)

            total_count = len(detail_tasks)
            skipped_count = sum(
                1 for t in detail_tasks if t.get("status") == TASK_STATUS_SKIPPED
            )
            pending_count = total_count - skipped_count

            msg = (
                f"{prefix} 列表页 {page_no} 完成: 本页={len(fresh_tasks)}条(去重后), "
                f"总计={total_count}, 待处理={pending_count}, 跳过={skipped_count}"
            )
            self._emit(msg, log_callback)

            if page_no < max_pages:
                random_sleep(runtime_config.LIST_PAGE_DELAY_MIN, runtime_config.LIST_PAGE_DELAY_MAX)

            page_no += 1

        msg = f"{prefix} URL 列表收集完成: 共 {len(detail_tasks)} 条任务"
        self._emit(msg, log_callback)

        return detail_tasks

    def collect_daily_recommendations(
        self,
        *,
        home_url: str | None = None,
        max_pages: int = 50,
        page_delay_seconds: float = 0.3,
        stop_check=None,
        log_callback=None,
    ) -> dict:
        """Collect homepage cards carrying today's/yesterday's new/first labels."""
        items: list[dict] = []
        seen_urls: set[str] = set()
        pages_fetched = 0
        stop_reason = "max_pages"

        for page_no in range(1, max(1, int(max_pages)) + 1):
            if stop_check and stop_check():
                stop_reason = "stopped"
                break

            page_url = build_daily_page_url(page_no, base_url=home_url)
            self.logger.info("Daily recommendations page: %s", page_url)
            page = self.fetch(page_url)
            pages_fetched += 1

            access_state = detect_access_state(page)
            if not access_state.ok:
                raise AccessBlockedError(
                    f"JavDB 每日推荐页面访问受限: {access_state.message}",
                    access_state=access_state,
                )

            page_items = parse_daily_recommendations_page(page, source_page=page_no)
            if not page_items:
                stop_reason = "no_daily_labels"
                self._emit(f"每日推荐第 {page_no} 页无四种标签, 停止翻页", log_callback)
                break

            for item in page_items:
                source_url = str(item.get("source_url") or "").strip()
                if not source_url or source_url in seen_urls:
                    continue
                seen_urls.add(source_url)
                item = dict(item)
                item["position"] = len(items) + 1
                items.append(item)

            if page_no < max_pages and page_delay_seconds > 0:
                time.sleep(float(page_delay_seconds))

        return {
            "items": items,
            "pages_fetched": pages_fetched,
            "stop_reason": stop_reason,
        }

    def collect_ranking_recommendations(
        self,
        *,
        tab: str,
        period: str = "daily",
        category: str = "censored",
        year: int | None = None,
        home_url: str | None = None,
        max_pages: int | None = None,
        page_delay_seconds: float = 0.3,
        stop_check=None,
        log_callback=None,
    ) -> dict:
        """Collect native JavDB ranking cards for playback, TOP250, or category rankings."""
        default_pages = {"playback": 1, "top250": 8, "ranking": 1}
        if tab not in default_pages:
            raise ValueError(f"不支持的榜单类型: {tab}")
        page_limit = max(1, int(max_pages or default_pages[tab]))
        label = {"playback": "热播榜", "top250": "TOP250", "ranking": "排行榜"}[tab]
        items: list[dict] = []
        seen_urls: set[str] = set()
        pages_fetched = 0
        stop_reason = "max_pages"

        for page_no in range(1, page_limit + 1):
            if stop_check and stop_check():
                stop_reason = "stopped"
                break

            page_url = build_ranking_page_url(
                tab,
                page_no,
                period=period,
                category=category,
                year=year,
                base_url=home_url,
            )
            self.logger.info("Ranking recommendations page: %s", page_url)
            page = self.fetch(page_url)
            pages_fetched += 1

            access_state = detect_access_state(page)
            if not access_state.ok:
                raise AccessBlockedError(
                    f"JavDB {label}页面访问受限: {access_state.message}",
                    access_state=access_state,
                )
            if is_ranking_access_denied(page):
                raise AccessBlockedError(
                    f"JavDB {label}需要登录且有访问权限的账号，请更新 JavDB Cookie 后重试",
                    access_state=access_state,
                )

            start_position = (page_no - 1) * 40 if tab == "top250" else len(items)
            page_items = parse_ranking_recommendations_page(
                page,
                source_page=page_no,
                start_position=start_position,
            )
            if not page_items:
                stop_reason = "no_items"
                break

            for item in page_items:
                source_url = str(item.get("source_url") or "").strip()
                if not source_url or source_url in seen_urls:
                    continue
                seen_urls.add(source_url)
                item = dict(item)
                if tab != "top250":
                    item["position"] = len(items) + 1
                items.append(item)

            if tab == "top250" and len(items) >= 250:
                stop_reason = "limit_reached"
                break
            if page_no < page_limit and page_delay_seconds > 0:
                time.sleep(float(page_delay_seconds))

        return {
            "items": items,
            "pages_fetched": pages_fetched,
            "stop_reason": stop_reason,
        }

    def collect_all_detail_tasks(
        self,
        task: CrawlTask,
        crawl_mode: str = "incremental",
        incremental_threshold: int = 0,
        stop_check=None,
        log_callback=None,
        on_tasks_batch_created=None,
        db_check_callback=None,
        on_item_already_exists=None,
    ) -> list[dict]:
        """Collect detail tasks from ALL URLs in a task sequentially."""
        all_detail_tasks: list[dict] = []
        seen_codes: set[str] = set()

        for i, url_entry in enumerate(task.urls, 1):
            if stop_check and stop_check():
                url_label = self._url_label(url_entry)
                msg = f"[{task.name}][URL: {url_label}] URL {i}/{len(task.urls)} 收到停止信号"
                self._emit(msg, log_callback, "WARNING")
                break

            url_label = self._url_label(url_entry)
            msg = f"[{task.name}][URL: {url_label}] 处理 URL {i}/{len(task.urls)}: {url_entry.url_type}"
            self._emit(msg, log_callback)

            url_tasks = self.collect_detail_tasks_for_url(
                url_entry=url_entry,
                task_name=task.name,
                crawl_mode=crawl_mode,
                incremental_threshold=incremental_threshold,
                stop_check=stop_check,
                log_callback=log_callback,
                on_tasks_batch_created=on_tasks_batch_created,
                db_check_callback=db_check_callback,
                on_item_already_exists=on_item_already_exists,
            )

            # Dedup within this run: skip codes already seen
            for t in url_tasks:
                code = t.get("code")
                if code and code in seen_codes:
                    continue
                if code:
                    seen_codes.add(code)
                all_detail_tasks.append(t)

        msg = f"[{task.name}] 所有 URL 列表收集完成: 共 {len(all_detail_tasks)} 条唯一任务"
        self._emit(msg, log_callback)

        return all_detail_tasks

    def run_detail_tasks(
        self,
        tasks: list[dict],
        task_name: str | None = None,
        on_detail_completed=None,
        on_detail_failed=None,
        stop_check=None,
        log_callback=None,
        on_detail_check_callback=None,
        on_item_already_exists=None,
    ) -> list[dict]:
        total = len(tasks)
        verification_count = 0
        runtime_config = read_crawler_runtime_config()
        prefix = f"[{task_name}]" if task_name else ""

        msg = f"{prefix} 开始处理详情页: 共 {total} 条"
        self._emit(msg, log_callback)

        index = 0

        while index < total:
            if stop_check and stop_check():
                msg = f"{prefix} 详情页 {index + 1}/{total} 收到停止信号"
                self._emit(msg, log_callback, "WARNING")
                break
            task = tasks[index]

            detail_prefix = self._task_prefix(task_name, self._detail_url_label(task))

            completed_count = sum(
                1 for item in tasks if item.get("status") == TASK_STATUS_COMPLETED
            )
            failed_count = sum(
                1 for item in tasks if item.get("status") == TASK_STATUS_FAILED
            )
            skipped_count = sum(
                1 for item in tasks if item.get("status") == TASK_STATUS_SKIPPED
            )

            if task.get("status") == TASK_STATUS_SKIPPED:
                msg = (
                    f"{detail_prefix} 详情 {index + 1}/{total} 跳过: "
                    f"name={task.get('name')} reason={task.get('reason')}"
                )
                self._emit(msg, log_callback)
                # LIST 阶段跳过的已存在电影，也需要更新 source_task_name
                if task.get("reason") == "already_exists" and on_item_already_exists:
                    on_item_already_exists(task)
                index += 1
                continue

            # Pre-fetch DB check: skip if code already exists
            code = task.get("code")
            if code and on_detail_check_callback and on_detail_check_callback(code):
                task["status"] = TASK_STATUS_SKIPPED
                task["reason"] = "already_exists"
                msg = (
                    f"{detail_prefix} 详情 {index + 1}/{total} 跳过: "
                    f"code={code} 已存在于数据库"
                )
                self._emit(msg, log_callback, "INFO")
                # 通知已存在，用于更新 source_task_name
                if on_item_already_exists:
                    on_item_already_exists(task)
                index += 1
                continue

            url = task.get("url")

            if not url:
                task["status"] = TASK_STATUS_FAILED
                task["reason"] = "missing_url"
                msg = f"{detail_prefix} 详情 {index + 1}/{total} 失败: 缺少URL"
                self._emit(msg, log_callback, "ERROR")
                index += 1
                continue

            msg = (
                f"{detail_prefix} 详情 {index + 1}/{total} 处理中: "
                f"已完成={completed_count} 失败={failed_count} 跳过={skipped_count} "
                f"name={task.get('name')}"
            )
            self._emit(msg, log_callback)
            self.logger.info("Detail page: %s", url)

            task["status"] = TASK_STATUS_RUNNING

            try:
                page = self.fetch(url)

                access_state = detect_access_state(page)
                if not access_state.ok:
                    verification_count += 1
                    task["status"] = TASK_STATUS_PENDING
                    agent_mode = runtime_config.JAVDB_FETCH_MODE == "agent"
                    if agent_mode or verification_count >= 5:
                        reason = (
                            "JavDB Agent 模式需要 Chrome 插件在线并完成页面采集"
                            if agent_mode
                            else f"连续访问受限次数={verification_count}: {access_state.message}"
                        )
                        task["status"] = TASK_STATUS_FAILED
                        task["reason"] = reason
                        if on_detail_failed:
                            on_detail_failed(task, reason)
                        self._emit(
                            f"{detail_prefix} 详情 {index + 1}/{total} 失败: {reason}",
                            log_callback,
                            "ERROR",
                        )
                        verification_count = 0
                        index += 1
                        continue
                    msg = (
                        f"{detail_prefix} 详情 {index + 1}/{total} 访问受限: "
                        f"status={access_state.status_code or '-'} reason={access_state.reason}, "
                        f"等待 {runtime_config.SECURITY_WAIT_SECONDS}s 后重试"
                    )
                    self._emit(msg, log_callback, "WARNING")
                    fixed_sleep(runtime_config.SECURITY_WAIT_SECONDS, reason="详情页访问受限")
                    continue

                verification_count = 0
                detail = parse_detail_page(page)

                task["detail"] = detail
                task["status"] = TASK_STATUS_COMPLETED

                msg = f"{detail_prefix} 详情 {index + 1}/{total} 完成: {task.get('name')}"
                self._emit(msg, log_callback)

                if on_detail_completed:
                    on_detail_completed(task)

                index += 1

                if index < total:
                    random_sleep(runtime_config.DETAIL_PAGE_DELAY_MIN, runtime_config.DETAIL_PAGE_DELAY_MAX)

            except Exception as exc:
                verification_count = 0
                task["status"] = TASK_STATUS_FAILED
                task["reason"] = str(exc)

                if on_detail_failed:
                    on_detail_failed(task, str(exc))

                msg = f"{detail_prefix} 详情 {index + 1}/{total} 失败: {task.get('name')} error={exc}"
                self._emit(msg, log_callback, "ERROR")

                index += 1

                if index < total:
                    random_sleep(runtime_config.DETAIL_PAGE_DELAY_MIN, runtime_config.DETAIL_PAGE_DELAY_MAX)

        completed_count = sum(1 for item in tasks if item.get("status") == TASK_STATUS_COMPLETED)
        failed_count = sum(1 for item in tasks if item.get("status") == TASK_STATUS_FAILED)
        skipped_count = sum(1 for item in tasks if item.get("status") == TASK_STATUS_SKIPPED)

        msg = (
            f"{prefix} 详情处理完成: 总计={total} "
            f"已完成={completed_count} 失败={failed_count} 跳过={skipped_count}"
        )
        self._emit(msg, log_callback)

        return tasks

    def run_task(self, task: CrawlTask, crawl_mode: str = "incremental", incremental_threshold: int = 0, on_detail_completed=None, on_detail_failed=None, on_tasks_batch_created=None, stop_check=None, log_callback=None, db_check_callback=None, on_detail_check_callback=None, on_item_already_exists=None) -> list[dict]:
        if task.is_skip:
            print(f"[Task:{task.name}] skipped by config")
            return []

        if not task.urls:
            print(f"[Task:{task.name}] skipped: no URLs configured")
            return []

        # Phase 1: Collect all detail tasks from all URLs
        detail_tasks = self.collect_all_detail_tasks(
            task,
            crawl_mode=crawl_mode,
            incremental_threshold=incremental_threshold,
            stop_check=stop_check,
            log_callback=log_callback,
            on_tasks_batch_created=on_tasks_batch_created,
            db_check_callback=db_check_callback,
            on_item_already_exists=on_item_already_exists,
        )

        # Phase 2: Process all detail tasks
        return self.run_detail_tasks(
            detail_tasks,
            task_name=task.name,
            on_detail_completed=on_detail_completed,
            on_detail_failed=on_detail_failed,
            stop_check=stop_check,
            log_callback=log_callback,
            on_detail_check_callback=on_detail_check_callback,
            on_item_already_exists=on_item_already_exists,
        )

    def run(self, task: CrawlTask) -> list[dict]:
        return self.run_task(task)

    def extract_url_name(self, url: str, url_type: str) -> str | None:
        try:
            page = self.fetch(url)
            detail = parse_detail_page(page)
            return detail.get("source_name") or detail.get("title") or None
        except Exception:
            return None

    def run_single_detail_task(
        self,
        task: dict,
        task_name: str | None = None,
        on_detail_completed=None,
        on_detail_failed=None,
        stop_check=None,
        log_callback=None,
        on_detail_check_callback=None,
        on_item_already_exists=None,
    ) -> dict:
        result = self.run_detail_tasks(
            [task],
            task_name=task_name,
            on_detail_completed=on_detail_completed,
            on_detail_failed=on_detail_failed,
            stop_check=stop_check,
            log_callback=log_callback,
            on_detail_check_callback=on_detail_check_callback,
            on_item_already_exists=on_item_already_exists,
        )
        return result[0] if result else task
