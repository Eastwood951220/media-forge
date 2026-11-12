# External service clients implementation plan

**Goal:** Move external STRM, MetaTube, and Jellyfin HTTP integrations into shared without changing backend behavior.

**Architecture:** shared/integrations owns service authentication, requests, response validation and service errors. Backend adapters retain configuration mapping, exact movie matching, metadata conversion, artwork writes, root-user selection and movie query policy. Existing imports remain compatible through these adapters.

**Constraints:** Work in this checkout; preserve existing uncommitted artwork changes; no new dependencies or API changes.

- [x] Add independent shared-client contract tests and confirm the missing clients fail.
- [x] Extract STRM requests with explicit base_url, api_key and directory_id arguments; retain backend config adapter.
- [x] Extract MetaTube provider/search/detail/image URL protocol; retain backend matching and artwork handling.
- [x] Extract Jellyfin transport and parameterized item queries; retain backend root-user and movie-query adapter.
- [x] Run client and scraping/Jellyfin integration regressions, review dependency boundaries, document and commit intended files.

## Verification results

- 40 passed: shared client contracts, STRM request/error/log redaction, MetaTube matching/artwork, source priority, Jellyfin client/refresh/sync/schedule tests. Command: `python -m pytest shared/tests backend/tests/test_scraping_strm_client.py backend/tests/test_scraping_metatube.py backend/tests/test_scraping_sources.py backend/tests/test_jellyfin_client.py backend/tests/test_jellyfin_refresh.py backend/tests/test_jellyfin_sync.py backend/tests/test_jellyfin_schedule.py -q`.
- Independent interpreter imports all three shared clients without importing backend; `git diff --check` passed.
- Review caught a MetaTube session-lifetime regression; fixed with a shared context and a cookie/close-aware transport regression test. Follow-up review found no remaining concrete regressions.
- Tests use mock HTTP transports; no live STRM/MetaTube/Jellyfin service verification or deployment was performed.

### Broader-suite limitations

The full backend suite could not collect `test_graphify_hotspots.py` because `scripts.analyze_graphify_hotspots` is absent. A run excluding that file was interrupted after PostgreSQL timeouts and a subsequent wait: 109 passed, 1 skipped, 4 failed. Failures observed:

- `test_auth.py::TestAuthLogin::test_login_success`
- `test_auth.py::TestHealth::test_health_check`
- `test_clouddrive_list_files_refresh.py::test_list_sub_files_passes_force_refresh_to_grpc_request`
- `test_clouddrive_list_files_refresh.py::test_gateway_list_files_forwards_force_refresh`

The broader scraping/Jellyfin run was interrupted during a Redis socket wait: 113 passed, 13 failed. Failures observed:

- `test_scraping_api.py`: `test_get_and_put_scraping_config`, `test_metatube_providers_endpoint_returns_server_sources`, `test_manual_run_rejects_empty_base_url`, `test_manual_run_returns_the_external_result`, `test_manual_strm_run_schedules_a_scan_on_success`, `test_manual_strm_run_does_not_schedule_a_scan_on_failure`, `test_manual_run_reports_external_failure_with_200`.
- `test_scraping_images.py::test_write_artwork_skips_landscape_preview_that_is_resized_cover` (the image implementation and tests have pre-existing uncommitted changes, left untouched).
- `test_scraping_strm_trigger.py`: `test_runs_when_all_checks_pass`, `test_schedule_waits_then_runs`, `test_successful_strm_generation_schedules_scan`, `test_failure_is_only_logged`.
- `test_scraping_task_logs.py::test_scraping_item_detail_and_logs_are_owner_scoped`.

Baseline check: loaded the three original client modules directly from HEAD via a temporary Python import hook, without modifying checkout files. `test_get_and_put_scraping_config` and all four listed STRM trigger failures reproduce with the original clients. These tests expect file-based configuration while the current default configuration uses the settings database. Other broader failures are reported as observed, not claimed to have been exhaustively baseline-verified; unrelated fixes are outside this migration.
