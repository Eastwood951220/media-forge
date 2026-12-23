# Jellyfin Delete Webhook Implementation Plan

**Goal:** Safely link Jellyfin item deletion to the matching cloud folder.
**Architecture:** Exact STRM identity saved by existing synchronization; authenticated, fail-closed webhook uses existing CloudDrive gateway and movie storage status service.
**Spec:** docs/superpowers/specs/2026-12-23-jellyfin-delete-webhook-design.md

- [x] Add failing tests for secret, disabled state, exact sync binding and verified delete; implement config and schema migration.
- [x] Implement event processing: item identity/current Jellyfin metadata, local storage safety, exact cloud target, concurrent/bulk guard, operation result and state update. Test failure/duplicate/unsafe cases.
- [x] Integrate Jellyfin configuration section and plugin setup guide. Build frontend and run focused backend tests.
- [x] Record verification results and commit explicitly staged files.
