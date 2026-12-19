from datetime import datetime

from backend.app.modules.storage.tasks.policies import (
    build_video_filename,
    code_folder_from_filename,
    generate_default_alias,
    order_magnet_candidates,
)


def test_generate_default_alias() -> None:
    alias = generate_default_alias(datetime(2026, 7, 4, 11, 22, 33), 7)
    assert alias == "云存储_20260704112233_0007"


def test_order_magnet_candidates_uses_weight_instead_of_stale_selected_flag() -> None:
    magnets = [
        {"id": "low", "weight": 1, "selected": False},
        {"id": "selected", "weight": 2, "selected": True},
        {"id": "high", "weight": 99, "selected": False},
    ]

    assert [m["id"] for m in order_magnet_candidates(magnets, max_attempts=3)] == [
        "high",
        "selected",
        "low",
    ]


def test_order_magnet_candidates_limits_attempts() -> None:
    magnets = [
        {"id": "selected", "weight": 1, "selected": True},
        {"id": "high", "weight": 99, "selected": False},
        {"id": "middle", "weight": 50, "selected": False},
    ]

    assert [m["id"] for m in order_magnet_candidates(magnets, max_attempts=2)] == [
        "high",
        "middle",
    ]


def test_build_video_filename_uppercase_suffix_and_disc() -> None:
    filename = build_video_filename(
        movie_code="abc-123",
        original_name="XXX.part2.mp4",
        tags=["中文字幕", "无码破解"],
        index=1,
        total=3,
    )

    assert filename == "ABC-123-UC-CD2.mp4"
    assert code_folder_from_filename(filename) == "ABC-123-UC"


def test_build_video_filename_multi_video_uses_index_sequence_not_original_disc_marker() -> None:
    filenames = [
        build_video_filename("abc-123", "movie-CD2.mp4", [], 0, 3),
        build_video_filename("abc-123", "movie-part10.mp4", [], 1, 3),
        build_video_filename("abc-123", "movie_B.mp4", [], 2, 3),
    ]

    assert filenames == [
        "ABC-123-CD1.mp4",
        "ABC-123-CD2.mp4",
        "ABC-123-CD3.mp4",
    ]


def test_build_video_filename_multi_video_keeps_tag_suffix_before_sequential_cd() -> None:
    assert build_video_filename("abc-123", "movie-disc03.mkv", ["中文字幕"], 0, 2) == "ABC-123-C-CD1.mkv"
    assert build_video_filename("abc-123", "movie-A.mkv", ["无码破解"], 1, 2) == "ABC-123-U-CD2.mkv"


def test_build_video_filename_single_chinese() -> None:
    assert build_video_filename("abc-123", "movie.mkv", ["中字"], 0, 1) == "ABC-123-C.mkv"


def test_order_selected_videos_uses_differing_numeric_token_before_shared_suffix_number() -> None:
    from backend.app.modules.storage.tasks.policies import order_selected_videos_for_rename

    videos = [
        {"name": "4k2.com@vrkm01668_10_12000.mp4", "path": "/d/4k2.com@vrkm01668_10_12000.mp4"},
        {"name": "4k2.com@vrkm01668_1_12000.mp4", "path": "/d/4k2.com@vrkm01668_1_12000.mp4"},
        {"name": "4k2.com@vrkm01668_2_12000.mp4", "path": "/d/4k2.com@vrkm01668_2_12000.mp4"},
    ]

    ordered = order_selected_videos_for_rename(videos)

    assert [item["name"] for item in ordered] == [
        "4k2.com@vrkm01668_1_12000.mp4",
        "4k2.com@vrkm01668_2_12000.mp4",
        "4k2.com@vrkm01668_10_12000.mp4",
    ]


def test_order_selected_videos_falls_back_to_natural_filename_sort() -> None:
    from backend.app.modules.storage.tasks.policies import order_selected_videos_for_rename

    videos = [
        {"name": "sample-10-extra-2.mp4", "path": "/d/b.mp4"},
        {"name": "sample-2-extra-10.mp4", "path": "/d/a.mp4"},
        {"name": "sample-1-extra-20.mp4", "path": "/d/c.mp4"},
    ]

    ordered = order_selected_videos_for_rename(videos)

    assert [item["name"] for item in ordered] == [
        "sample-1-extra-20.mp4",
        "sample-2-extra-10.mp4",
        "sample-10-extra-2.mp4",
    ]


def test_infer_disc_number_preserves_explicit_markers_and_bare_part_tokens() -> None:
    from backend.app.modules.storage.tasks.policies import infer_disc_number

    assert infer_disc_number("XXX.part2.mp4", 0) == 2
    assert infer_disc_number("XXX-cd03.mp4", 0) == 3
    assert infer_disc_number("XXX disc 4.mp4", 0) == 4
    assert infer_disc_number("XXX_B.mp4", 0) == 2
    assert infer_disc_number("4k2.com@vrkm01668_10_12000.mp4", 0) == 10


def test_ltx_storage_names_prefer_ltx_suffix_and_preserve_disc_number():
    from backend.app.modules.storage.tasks.policies import storage_magnet_tags

    for name, tags, has_sub, expected in (
        ("[ltx] ABC-123", [], False, "ABC-123-LTX"),
        ("ABC-123-UC.LTX.torrent", ["破解"], False, "ABC-123-LTXC"),
        ("ABC-123", ["LTX破解"], True, "ABC-123-LTXC"),
        ("ABC-123-LTXC", [], False, "ABC-123-LTXC"),
    ):
        enriched = storage_magnet_tags({"name": name, "tags": tags, "has_chinese_sub": has_sub})
        filename = build_video_filename("abc-123", "video.mp4", enriched, 0, 2)
        assert filename == expected + "-CD1.mp4"
        assert code_folder_from_filename(filename) == expected
    assert build_video_filename("abc-123", "ABC-123.ltx.mp4", [], 0, 1) == "ABC-123-LTX.mp4"


def test_ltx_storage_target_and_index_recognize_variant():
    from types import SimpleNamespace
    from backend.app.modules.storage.worker.target_planning import plan_storage_attempt
    from backend.app.modules.storage.index.refresh import _base_code_from_folder
    from backend.app.modules.storage.worker.existing_movie_storage import _compatible_ltx_variant

    task = SimpleNamespace(id="1", movie_code="ABC-123", target_locations=["A"])
    plan = plan_storage_attempt(task, {}, {"name": "[LTX] ABC-123", "has_chinese_sub": True})
    assert plan.preview_name == "ABC-123-LTXC.mp4"
    assert plan.target_paths == ["/Movies/A/ABC-123-LTXC"]
    assert _base_code_from_folder("ABC-123-LTXC") == "ABC-123"
    assert _base_code_from_folder("ABC-123-LTX") == "ABC-123"
    assert _compatible_ltx_variant("ABC-123-LTXC-CD1.mp4", plan.target_paths)
    assert not _compatible_ltx_variant("ABC-123-LTX.mp4", plan.target_paths)
    assert not _compatible_ltx_variant("ABC-123-UC.mp4", plan.target_paths)


def test_code_subtitle_suffix_is_preserved_in_ltx_storage():
    from backend.app.modules.storage.tasks.policies import storage_magnet_tags

    for suffix in ("UC", "C", "uc", "c"):
        name = f"SDDE-777-{suffix}.LTX模型破解.torrent"
        tags = storage_magnet_tags({"name": name, "tags": ["高清"]})
        assert build_video_filename("SDDE-777", "video.mp4", tags, 0, 1) == "SDDE-777-LTXC.mp4"
    assert build_video_filename("SDDE-777", "SDDE-777-UC.mp4", [], 0, 1) == "SDDE-777-UC.mp4"
    assert build_video_filename("SDDE-777", "SDDE-777-C.mp4", [], 0, 1) == "SDDE-777-C.mp4"


def test_push_uses_current_best_weight_even_if_old_selected_flag_is_stale():
    from types import SimpleNamespace
    from backend.app.modules.storage.worker.attempts import ordered_magnet_attempts
    from backend.app.modules.storage.worker.target_planning import plan_storage_attempt

    movie = SimpleNamespace(magnets=[
        SimpleNamespace(id="old", magnet_url="magnet:old", tags=[], name="ABC-123", has_chinese_sub=False,
                        weight=10, selected=True, date="2026-12-19"),
        SimpleNamespace(id="new", magnet_url="magnet:new", tags=[], name="ABC-123-U.mp4", has_chinese_sub=True,
                        weight=100, selected=False, date="2026-12-20"),
    ])
    attempts = ordered_magnet_attempts(movie, 2)
    assert [attempt["id"] for attempt in attempts] == ["new", "old"]
    assert attempts[0]["selected"]
    plan = plan_storage_attempt(SimpleNamespace(id="task", movie_code="ABC-123", target_locations=["A"]), {}, attempts[0])
    assert plan.target_paths == ["/Movies/A/ABC-123-UC"]


def test_reuse_existing_storage_requires_exact_folder_variant():
    from backend.app.modules.storage.worker.existing_movie_storage import _compatible_ltx_variant
    assert _compatible_ltx_variant("ABC-123-UC-CD2.mp4", ["/Movies/A/ABC-123-UC"])
    assert not _compatible_ltx_variant("ABC-123.mp4", ["/Movies/A/ABC-123-UC"])
    assert not _compatible_ltx_variant("ABC-123-C.mp4", ["/Movies/A/ABC-123-UC"])
    assert not _compatible_ltx_variant("ABC-123-UC.mp4", ["/Movies/A/ABC-123-U"])


def test_new_best_cannot_reuse_old_or_unidentified_same_variant_files():
    from types import SimpleNamespace
    from backend.app.modules.storage.worker.existing_movie_storage import _source_candidates_from_summary

    size = 500 * 1024 * 1024
    movie = SimpleNamespace(code="NITR-040", storage_summary={"locations": [
        {"path": "/Movies/A/NITR-040-UC/NITR-040-UC.mp4",
         "target_folder": "/Movies/A/NITR-040-UC", "file_name": "NITR-040-UC.mp4", "size": size, "magnet_id": "old"},
        {"path": "/Movies/B/NITR-040-UC/NITR-040-UC.mp4",
         "target_folder": "/Movies/B/NITR-040-UC", "file_name": "NITR-040-UC.mp4", "size": size},
        {"path": "/Movies/C/NITR-040-UC/NITR-040-UC.mp4",
         "target_folder": "/Movies/C/NITR-040-UC", "file_name": "NITR-040-UC.mp4", "size": size, "magnet_id": "new"},
    ]})
    context = SimpleNamespace(config={}, provider=SimpleNamespace(find_file=lambda path: SimpleNamespace(size=size)))
    result = _source_candidates_from_summary(
        context, movie, ["/Movies/D/NITR-040-UC"], {"id": "new", "require_magnet_identity": True},
    )
    assert [row["path"] for row in result] == ["/Movies/C/NITR-040-UC/NITR-040-UC.mp4"]


def test_nitr_040_simulated_refresh_updates_selected_and_push_plan(db_session):
    from types import SimpleNamespace
    from backend.app.modules.content.movies.magnet_persistence import upsert_magnets
    from backend.app.modules.storage.worker.attempts import ordered_magnet_attempts
    from backend.app.modules.storage.worker.target_planning import plan_storage_attempt
    from shared.database.models.content import Movie

    movie = Movie(code="NITR-040", source_name="NITR-040")
    db_session.add(movie)
    db_session.flush()
    upsert_magnets(db_session, movie.id, {}, [
        {"magnet": "magnet:?xt=urn:btih:" + "a" * 40, "name": "NITR-040-HD.wmv",
         "size": 5560.32, "tags": ["高清"], "file_count": 1, "date": "2019-04-02"},
    ])
    db_session.commit()
    db_session.refresh(movie)
    assert ordered_magnet_attempts(movie, 2)[0]["magnet_url"].endswith("a" * 40)

    # Simulated new entry; this is not a claim about the current live site.
    new_url = "magnet:?xt=urn:btih:" + "b" * 40
    upsert_magnets(db_session, movie.id, {}, [
        {"magnet": new_url, "name": "NITR-040-UC.mp4", "size": 6144,
         "tags": ["中文字幕"], "file_count": 1, "date": "2026-12-20"},
    ])
    db_session.commit()
    db_session.expire_all()
    winner = next(magnet for magnet in movie.magnets if magnet.selected)
    assert winner.magnet_url == new_url
    attempts = ordered_magnet_attempts(movie, 2)
    assert attempts[0]["id"] == str(winner.id)
    assert attempts[0]["magnet_url"] == new_url
    plan = plan_storage_attempt(SimpleNamespace(id="task", movie_code=movie.code, target_locations=["A"]), {}, attempts[0])
    assert plan.preview_name == "NITR-040-UC.mp4"
    assert plan.target_paths == ["/Movies/A/NITR-040-UC"]
