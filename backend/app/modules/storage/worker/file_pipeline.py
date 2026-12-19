from __future__ import annotations

from pathlib import PurePosixPath
from backend.app.modules.storage.worker.concurrency import storage_path_keys, storage_resource_locks

from backend.app.modules.storage.tasks.policies import (
    code_folder_from_filename, build_video_filename, dedupe_quality_variants, storage_magnet_tags,
)
from backend.app.modules.storage.worker.cleanup_ops import cleanup_download_folder
from backend.app.modules.storage.worker.file_ops import scan_found_files
from backend.app.modules.storage.worker.move_ops import move_renamed_videos
from backend.app.modules.storage.worker.rename_ops import rename_selected_videos
from backend.app.modules.storage.worker.results import mark_subtask_skipped_for_move_result
from backend.app.modules.storage.worker.timeline import classify_scanned_files
from backend.app.modules.storage.worker.verify_ops import verify_moved_files
from backend.app.modules.storage.worker.existing_movie_storage import has_verified_attempt_path


def run_found_files_pipeline(
    context,
    magnet: dict,
    found_files: list[dict],
    target_paths: list[str],
    download_folder: str,
    config: dict,
) -> bool:
    # The provider can reveal variant/subtitle markers only after downloading.
    classified = classify_scanned_files(scan_found_files(found_files), config)
    selected, _ = dedupe_quality_variants(classified.selected_videos)
    tags = storage_magnet_tags(magnet, [video["name"] for video in selected])
    magnet = {**magnet, "tags": tags}
    folder = code_folder_from_filename(build_video_filename(
        context.subtask.movie_code, f"{context.subtask.movie_code}.mp4", tags, 0, 1
    ))
    target_paths = [str(PurePosixPath(path).with_name(folder)) for path in target_paths]
    context.subtask.target_paths = target_paths
    sources = [str(PurePosixPath(file["path"]).parent) for file in found_files]
    with storage_resource_locks(storage_path_keys([*sources, *target_paths, download_folder])):
        return _run_found_files_pipeline(context, magnet, found_files, target_paths, download_folder, config)


def _run_found_files_pipeline(context, magnet, found_files, target_paths, download_folder, config) -> bool:
    subtask = context.subtask
    tags = list(magnet.get("tags") or [])
    total_size = sum(int(file.get("size") or 0) for file in found_files)
    context.log(
        "INFO",
        f"下载完成: 检测到 {len(found_files)} 个文件, 总大小 {total_size / (1024 * 1024):.1f} MB",
        {"file_count": len(found_files), "total_size": total_size},
        step="waiting_download",
    )

    context.set_step("scan_files")
    scanned = scan_found_files(found_files)
    context.log("INFO", f"扫描到 {len(scanned)} 个文件", {"file_count": len(scanned)}, step="scan_files")

    context.set_step("select_videos")
    classified = classify_scanned_files(scanned, config)
    context.log(
        "INFO",
        f"文件筛选: videos={len(classified.selected_videos)}, excluded={len(classified.excluded_files)}, subtitles={len(classified.subtitle_files)}, covers={len(classified.cover_files)}, other={len(classified.other_files)}",
        step="select_videos",
    )

    selected_videos, dropped_quality_variants = dedupe_quality_variants(classified.selected_videos)
    if dropped_quality_variants:
        context.log(
            "INFO",
            "清晰度重复筛选",
            {
                "kept_files": [
                    {"name": item.get("name"), "path": item.get("path"), "size": int(item.get("size") or 0)}
                    for item in selected_videos
                ],
                "dropped_files": dropped_quality_variants,
            },
            step="select_videos",
        )
    else:
        selected_videos = classified.selected_videos

    if not selected_videos:
        context.log("WARNING", "扫描到文件但未识别到主视频", {"magnet_id": magnet.get("id"), "file_count": len(scanned)}, step="select_videos")
        return False

    context.set_step("rename_files")
    renamed_files = rename_selected_videos(context, selected_videos, tags)
    subtask.renamed_files = renamed_files
    if renamed_files and all(file.get("rename_error") for file in renamed_files):
        context.log(
            "WARNING",
            "全部视频重命名失败，跳过移动",
            {
                "magnet_id": magnet.get("id"),
                "rename_errors": [
                    {"name": file.get("name"), "path": file.get("path"), "error": file.get("rename_error")}
                    for file in renamed_files
                ],
            },
            step="rename_files",
        )
        context.publish_subtask()
        return False

    context.set_step("move_files")
    if magnet.get("require_magnet_identity"):
        for file in renamed_files:
            if file.get("rename_error"):
                continue
            name = file.get("renamed_name") or PurePosixPath(file["path"]).name
            for target in target_paths:
                path = str(PurePosixPath(target) / name)
                existing = context.provider.find_file(path)
                if existing is not None and not has_verified_attempt_path(
                    magnet, path, int(getattr(existing, "size", 0) or 0)
                ):
                    raise ValueError(f"目标文件已存在，无法确认属于当前最佳磁力，保留原文件及新下载: {path}")
    move_result = move_renamed_videos(context, renamed_files, target_paths)
    moved_files = move_result.moved_files
    skipped_files = move_result.skipped_files
    subtask.moved_files = moved_files
    subtask.skipped_files = skipped_files
    context.publish_subtask()
    if move_result.all_targets_exist:
        mark_subtask_skipped_for_move_result(context, "target_exists", skipped_files, target_paths)
        context.set_step("cleanup_files")
        cleanup_download_folder(context, download_folder, config)
        return True

    if move_result.all_rename_name_exists:
        mark_subtask_skipped_for_move_result(context, "rename_name_exists", skipped_files, target_paths)
        context.set_step("cleanup_files")
        cleanup_download_folder(context, download_folder, config)
        return True

    if not moved_files:
        context.log("WARNING", "没有文件完成移动或复制", {"skipped_files": skipped_files}, step="move_files")
        return False

    context.set_step("verify_result")
    if not verify_moved_files(context, moved_files):
        return False

    if any(file.get("rename_error") for file in renamed_files):
        context.log("WARNING", "部分文件重命名失败，保留未移动的下载文件", step="verify_result")
        return False

    context.set_step("cleanup_files")
    cleanup_download_folder(context, download_folder, config)

    for file in moved_files:
        if magnet.get("id"):
            file["magnet_id"] = magnet["id"]
    subtask.moved_files = moved_files
    subtask.result = {"status": "success", "files": moved_files}
    context.log("INFO", "磁力任务处理成功", {"magnet_id": magnet.get("id"), "files": moved_files}, step="cleanup_files", event="magnet_success")
    return True
