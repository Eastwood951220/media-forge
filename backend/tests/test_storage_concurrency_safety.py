from types import SimpleNamespace

import pytest

from backend.app.modules.storage.worker.file_candidates import movie_code_matches, rejection_reason
from backend.app.modules.storage.worker.move_ops import move_renamed_videos


@pytest.mark.parametrize("name", ["ABC-1234.mp4", "XABC-123.mp4", "ABC-1230.mp4", "ABC-01234.mp4"])
def test_movie_code_rejects_prefix_collisions(name):
    assert not movie_code_matches({"name": name, "path": f"/Downloads/{name}"}, "ABC-123")


def test_movie_code_does_not_accept_wrong_movie_from_matching_parent_folder():
    assert not movie_code_matches({"name": "XYZ-456.mp4", "path": "/Downloads/ABC-123/XYZ-456.mp4"}, "ABC-123")


@pytest.mark.parametrize("name", ["abc00123-C.mp4", "ABC_123.mp4", "[site]ABC-123-CD1.mp4", "ABC-123.mp4"])
def test_movie_code_accepts_supported_separators_and_padding(name):
    assert movie_code_matches({"name": name, "path": f"/Downloads/{name}"}, "ABC-123")


@pytest.mark.parametrize("path,scope", [
    ("/Downloads/storage_other/ABC-123.mp4", "download_root"),
    ("/Downloads/storage_own/attempt_1/../../storage_other/ABC-123.mp4", "task_download_folder"),
    ("/Movies/ABC-123.mp4", "recovery_task_download_folder"),
])
def test_file_discovery_rejects_other_task_folders(path, scope):
    reason = rejection_reason(
        {"name": "ABC-123.mp4", "path": path, "size": 5000},
        config={"video_extensions": [".mp4"], "minimum_video_size_mb": 0},
        movie_code="ABC-123", search_scope=scope,
        task_download_folder="/Downloads/storage_own/attempt_1",
    )
    assert reason is not None


@pytest.mark.parametrize("lookup_error", [False, True])
def test_move_refuses_unverified_existing_destination(lookup_error):
    class Provider:
        def find_file(self, path):
            if lookup_error:
                raise RuntimeError("destination unavailable")
            return SimpleNamespace(size=10, is_directory=False)

        def move_files(self, sources, target):
            pytest.fail("must preserve source if target cannot be verified")

    context = SimpleNamespace(provider=Provider(), config={"auto_create_target_folder": False}, log=lambda *a, **k: None)
    with pytest.raises((RuntimeError, ValueError)):
        move_renamed_videos(context, [{"path": "/Downloads/ABC-123.mp4", "name": "ABC-123.mp4", "size": 5000}], ["/Movies/ABC-123"])


def test_existing_storage_scan_rejects_movie_prefix_collision():
    from backend.app.modules.content.movies.storage_scan import is_matching_video
    assert not is_matching_video(SimpleNamespace(code="ABC-123"), {"name": "ABC-1234.mp4", "size": 500 * 1024 * 1024, "is_dir": False}, {"minimum_video_size_mb": 100})


def test_resource_locks_serialize_same_path_but_allow_unrelated_paths():
    from concurrent.futures import ThreadPoolExecutor
    import threading
    from backend.app.modules.storage.worker.concurrency import storage_resource_locks

    entered, attempted, other_entered, release = [threading.Event() for _ in range(4)]

    def first():
        with storage_resource_locks(["path:/Movies/ABC-123"]):
            entered.set()
            assert release.wait(3)

    def same():
        attempted.set()
        with storage_resource_locks(["path:/Movies/ABC-123"]):
            assert release.is_set()

    def other():
        with storage_resource_locks(["path:/Movies/XYZ-456"]):
            other_entered.set()

    with ThreadPoolExecutor(max_workers=3) as executor:
        futures = [executor.submit(first)]
        try:
            assert entered.wait(1)
            futures += [executor.submit(same), executor.submit(other)]
            assert attempted.wait(1)
            assert other_entered.wait(1)
        finally:
            release.set()
        for future in futures:
            future.result(timeout=3)


def test_rename_never_reuses_different_sized_file():
    from backend.app.modules.storage.worker.rename_ops import rename_selected_videos

    class Provider:
        def rename_file(self, path, name):
            raise RuntimeError("20004 already exists")

        def find_file(self, path):
            return SimpleNamespace(size=1, is_directory=False)

    context = SimpleNamespace(provider=Provider(), subtask=SimpleNamespace(movie_code="ABC-123"), log=lambda *a, **k: None)
    result = rename_selected_videos(context, [{"path": "/Downloads/original-ABC-123.mp4", "name": "original-ABC-123.mp4", "size": 5000}], [])
    assert result[0].get("rename_error")
    assert not result[0].get("existing_path")


def test_verify_rejects_provider_returning_a_different_path():
    from backend.app.modules.storage.worker.verify_ops import verify_moved_files
    context = SimpleNamespace(
        provider=SimpleNamespace(find_file=lambda path: SimpleNamespace(full_path="/Movies/WRONG/ABC-123.mp4", size=5000)),
        log=lambda *a, **k: None,
    )
    assert not verify_moved_files(context, [{"name": "ABC-123.mp4", "size": 5000, "moved_path": "/Movies/ABC-123/ABC-123.mp4"}])


def test_move_does_not_skip_and_clean_up_for_a_wrong_destination_path():
    provider = SimpleNamespace(find_file=lambda path: SimpleNamespace(size=5000, full_path="/Movies/WRONG/ABC-123.mp4"))
    context = SimpleNamespace(provider=provider, config={"auto_create_target_folder": False}, log=lambda *a, **k: None)
    with pytest.raises(ValueError):
        move_renamed_videos(context, [{"path": "/Downloads/ABC-123.mp4", "name": "ABC-123.mp4", "size": 5000}], ["/Movies/ABC-123"])


def test_partial_rename_failure_preserves_unmoved_downloads(monkeypatch):
    from backend.app.modules.storage.worker import file_pipeline
    file = {"path": "/Downloads/storage_own/ABC-123.mp4", "name": "ABC-123.mp4", "size": 5000}
    failed = {**file, "name": "ABC-123-CD2.mp4", "rename_error": "rename failed"}
    monkeypatch.setattr(file_pipeline, "rename_selected_videos", lambda *a: [file, failed])
    monkeypatch.setattr(file_pipeline, "move_renamed_videos", lambda *a: SimpleNamespace(moved_files=[file], skipped_files=[{**failed, "skip_reason": "rename_failed"}], all_targets_exist=False, all_rename_name_exists=False))
    monkeypatch.setattr(file_pipeline, "verify_moved_files", lambda *a: True)
    deleted = []
    context = SimpleNamespace(
        provider=SimpleNamespace(delete_file=lambda path: deleted.append(path)),
        subtask=SimpleNamespace(movie_code="ABC-123"),
        set_step=lambda *a: None, publish_subtask=lambda: None, log=lambda *a, **k: None,
    )
    result = file_pipeline.run_found_files_pipeline(context, {}, [file], ["/Movies/ABC-123"], "/Downloads/storage_own", {"minimum_video_size_mb": 0, "video_extensions": [".mp4"]})
    assert not result
    assert deleted == []
