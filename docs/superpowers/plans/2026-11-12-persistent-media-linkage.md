# Persistent media linkage implementation plan

**Goal:** Durable storage → STRM → stable-file scan → automatic scraping → Jellyfin workflow.
**Spec:** ../specs/2026-11-12-persistent-media-linkage-design.md
**Architecture:** Database phase records with a periodic worker and cross-process lock, existing scraping task execution, owned API and config-page history.

- [x] Add lifecycle/ownership/recovery tests, confirm missing implementation fails.
- [x] Add ORM model, Alembic migration, job service and stage runner with persistent polling state.
- [x] Atomically register storage linkage, integrate manual queue submission and startup/shutdown recovery.
- [x] Add owned list/detail/retry API and config-page history with focused tests and docs.
- [x] Run relevant backend tests and frontend build/tests; review, fix findings, commit intended files only.


## Decisions and verification

- Keep the existing single-container stack; PostgreSQL session advisory lock elects one linkage executor across backend processes. Linked scraping runs under that lock and is excluded from the independent scraping worker.
- Register pending linkage on each successful storage progress commit, not merely final task completion. Merge unstarted work for the same source; canonical UTC completion signatures distinguish retries. Source deletion cannot change scope.
- Read scraping configuration before the storage transaction and pass it into atomic registration; this also avoids nested-session rollback on SQLite's shared test connection.
- Manual global generation selects currently stored, missing-scrape movies from actual stable directory scans, including indexed movies without storage-task history. Automatic jobs keep their bounded source movie IDs.
- No remote database migration or deployment was performed. Offline PostgreSQL upgrade SQL for `20261108_0001:20261112_0001` generated successfully.
- Core lifecycle/API/storage trigger tests: 39 passed. Additional real item-runner test writes NFO/artwork into the persisted selected folder rather than the first storage location.
- Expanded regression run (10 backend files, with Redis event publishing isolated in the test runner): 153 passed, 1 failed. The remaining `test_scraping_task_worker.py::test_run_item_passes_site_referer_to_artwork` expects the old preview-cover behavior in pre-existing uncommitted artwork work. Loading the original item_runner from HEAD reproduces it; those user files were not modified or staged.
- Full `python -m pytest backend/tests -q` is blocked at collection by existing `test_graphify_hotspots.py` importing missing `scripts.analyze_graphify_hotspots`.
- Frontend: 23 focused config/task-page tests passed; build passed; targeted ESLint passed. Existing Ant Design/jsdom deprecation and browser-style warnings remain; build has the existing large-chunk warning.
- Review findings corrected: partial-storage crash gap, detached child retries, historical/manual target selection, timestamp normalization, source deletion scope, idle debounce, and folder pinning. Final review found no remaining blockers.
