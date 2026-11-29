# Storage Concurrency Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Run up to two storage main tasks and four subtasks total without mixing files or task state.

**Architecture:** Two main coordinators share a four-thread subtask executor. Subtasks open independent database/provider sessions; keyed locks serialize conflicting operations. Redis tracks the set of active mains and aggregate events read committed subtask state.

**Tech Stack:** Python threads/futures, SQLAlchemy, Redis, existing CloudDrive2 gateway, pytest.

**Spec:** docs/superpowers/specs/2026-11-29-storage-concurrency-design.md

## Global Constraints

- Work in this checkout on an ordinary branch; never create a worktree.
- Maximum 2 main tasks and 4 global subtasks in the existing single backend process.
- Preserve unrelated working changes and explicitly stage only task files.
- Preserve per-subtask directories, target selection and existing linkage behavior.

## Review Focus

- Queue receives work while the last coordinator exits: no lost wakeup.
- Stop arrives while subtasks are queued: no new network operations, wait for running work.
- Pipeline returns a failed status or throws after flushing: rollback, accurate main counts, close client.
- Another task owns a matching file: refuse discovery outside the owned task directory.
- Existing destination cannot be checked or has the wrong size: keep source, never report success or clean up.

### Task 1: File identity and conflict protection

**Files:** worker/file_candidates.py, path_utils.py, move_ops.py, file_pipeline.py, existing target/copy flows; new worker/concurrency.py; focused storage tests.
**Interfaces:** `storage_resource_locks(keys)` context manager; shared `subtask_executor`; precise `movie_code_matches(file_dict, movie_code)`.

- [x] Add failing tests for prefix collisions, filename/folder disagreement, traversal, cross-task results, target mismatch and lookup failure.
- [x] Implement boundary-aware matching, normalized scope checks, resource guards and fail-closed destination checks.
- [x] Run focused discovery/move/pipeline tests; commit intended files.

### Task 2: Bounded main/subtask execution and lifecycle

**Files:** worker/runner.py, task_processor.py, new worker/subtask_processor.py, context.py, runtime/redis_state.py, tasks/service.py; storage worker/runtime tests.
**Interfaces:** `process_storage_subtask(runtime, provider_factory, task_id, subtask_id, linkage_config)`; `release_main_task(task_id)`; existing process_main_task signature preserved.

- [x] Add failing deterministic thread tests for 2 mains/4 subtasks, locks, stop/drain behavior and session isolation; active runtime tests; commit-before-enqueue tests.
- [x] Implement bounded executors, independent subtask transactions, fresh aggregate reads and active Redis set with atomic claims.
- [x] Handle failures and stopped queued mains, release resources in finally, and commit retry/restart before enqueue.
- [x] Run all storage tests plus schedule/linkage tests, then backend tests; commit intended files.

### Task 3: Documentation and final review

**Files:** README.md and this plan/spec.
- [x] Document fixed concurrency limits and single-process scope, stop semantics and fail-closed checks.
- [x] Request an independent code review; resolve material findings with regression tests.
- [x] Record verification results, inspect staged filenames and commit documentation.

## Execution record

- Approved in chat: two main tasks, four subtasks total; implementation requested directly. Execute inline, preserving uncommitted scraping edits.


## Verification and review record

- Independent review found a completion/retry race and an incomplete recovery-scope guard; both have regression tests and fixes.
- Follow-up execution review removed the old runner's duplicate slot release, which could erase an immediate retry's registration.
- Terminal child state is committed together with movie storage synchronization and durable linkage registration. Linkage aggregation locks the parent only during completion and refreshes the child collection explicitly; a real SQLAlchemy before-commit regression test verifies atomic registration. Source files are preserved when rename partially fails, destination lookup fails, or path/size validation fails.
- Real isolated Redis (temporary container removed): 100 concurrent enqueues deduplicated into 20 IDs; concurrent claims acquired only 2 main slots; active IDs were not requeued; all 20 IDs drained once after per-ID release.
- Focused file safety tests: 103 passed; coordinator/service/linkage atomicity tests: 43 passed.
- Final complete storage/linkage regression command: `python -m pytest backend/tests/test_storage*.py backend/tests/test_content_movie_storage_locations.py backend/tests/test_crawler_schedule_storage.py backend/tests/test_schedule_postprocessing.py backend/tests/test_media_linkage*.py -q` — **241 passed**, one existing Starlette/httpx deprecation warning.
- Follow-up independent review of retry release ordering, terminal-state commits and atomic linkage registration found no unresolved material issue in the single-runner model.
- Full `python -m pytest backend/tests -q` cannot collect `test_graphify_hotspots.py`: repository lacks `scripts.analyze_graphify_hotspots`.
- Extended `python -m pytest backend/tests --ignore=backend/tests/test_graphify_hotspots.py -q`: 919 passed, 15 failed, 22 warnings. These failures are outside the focused storage/linkage tests; no claim is made that the entire backend is green. The existing uncommitted scraping changes were preserved.

Extended-suite failures:

```
FAILED backend/tests/test_auth.py::TestAuthLogin::test_login_success - Assert...
FAILED backend/tests/test_auth.py::TestHealth::test_health_check - KeyError: ...
FAILED backend/tests/test_clouddrive_list_files_refresh.py::test_list_sub_files_passes_force_refresh_to_grpc_request
FAILED backend/tests/test_clouddrive_list_files_refresh.py::test_gateway_list_files_forwards_force_refresh
FAILED backend/tests/test_init_database_bootstrap.py::test_docker_postgres_test_rejects_localhost
FAILED backend/tests/test_init_database_bootstrap.py::test_docker_redis_test_rejects_loopback_ip
FAILED backend/tests/test_init_database_bootstrap.py::test_docker_save_config_rejects_localhost_before_bootstrap
FAILED backend/tests/test_javdb_spider_multi_url.py::test_collect_all_detail_tasks_continues_to_next_url_after_empty_page
FAILED backend/tests/test_javdb_spider_multi_url.py::test_run_detail_tasks_logs_url_name
FAILED backend/tests/test_movie_scraped_cover.py::test_scraped_cover_is_served_only_for_authenticated_scraped_movie
FAILED backend/tests/test_scraping_images.py::test_write_artwork_skips_landscape_preview_that_is_resized_cover
FAILED backend/tests/test_scraping_task_logs.py::test_scraping_item_detail_and_logs_are_owner_scoped
FAILED backend/tests/test_scraping_task_worker.py::test_run_item_passes_site_referer_to_artwork
FAILED backend/tests/test_scraping_tasks_api.py::test_create_and_list_scraping_tasks
FAILED backend/tests/test_scraping_tasks_api.py::test_cancel_and_retry_endpoints
```

### Execution decisions

- Fixed 2/4 limits in the existing single-process deployment; no new configuration UI, dependency, or schema migration.
- Stop preserves queued children and waits for in-flight work; uncertain candidates are rejected with existing discovery diagnostics, rather than moving another task's files.
- Ordinary branch `codex/storage-concurrency`, no worktree and no push/merge/deployment.
- Unrelated full-suite failures are documented; resolving them is outside this storage change.
