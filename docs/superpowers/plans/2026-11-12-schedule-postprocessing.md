# Scheduled crawler postprocessing plan

**Goal:** Multi-task schedule regression coverage and configurable filtering/downstream presets over this run's saved movies only.
**Spec:** ../specs/2026-11-12-schedule-postprocessing-design.md

- [x] Test multiple task selection, rule combinations, run snapshots, this-run dedup, no matches, pipeline presets and idempotent linkage.
- [x] Add schedule/run JSON config, migration and API validation; snapshot at trigger.
- [x] Filter completed batch, atomically create associated storage with workflow override, recover pending postprocessing and dispatch.
- [x] Respect downstream presets in persistent linkage; update form/history/docs.
- [x] Run focused backend/frontend checks and build; review and commit.


## Verification and review

- Expanded backend regression: 144 passed across schedule rules/API/executor/models, storage runtime/worker/pipeline and persistent linkage. The runner isolated Redis realtime publication to keep tests local. Added final restart-preservation test afterwards; the rule/postprocessing module independently passes all 12 tests.
- Frontend schedule tests: 5 passed, including saving two selected tasks and max_actors=1 with the complete workflow payload. Frontend build and targeted ESLint passed.
- PostgreSQL offline migration SQL for `20261112_0001:20261112_0002` generated successfully. No existing database was migrated, no external service run or deployment performed.
- Full backend command remains blocked at collection by pre-existing `test_graphify_hotspots.py` importing absent `scripts.analyze_graphify_hotspots`.
- Review findings fixed: STRM-only retries now retain their per-job scraping-disabled option; durable queued storage is rediscovered even if its schedule/history was deleted. Storage task claims lock the database row and ignore duplicate delivery after completion. No remaining blockers in follow-up review.
- User steering added maximum actors as a nonnegative optional integer, with inclusive upper-bound matching and persisted rule snapshots. No unrelated artwork changes staged.
