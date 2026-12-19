from dataclasses import dataclass


@dataclass
class FakeRemoteFile:
    name: str
    full_path: str
    size: int
    is_directory: bool = False
    is_search_result: bool = False


class ScopedSearchProvider:
    def __init__(self) -> None:
        self.search_calls: list[tuple[str, str]] = []
        self.list_calls: list[str] = []
        self.original_paths = {
            "/Search/ACZD-165.mp4": "/Downloads/storage_sub/ACZD-165.mp4",
            "/Search/MIDA-628.mp4": "/Downloads/storage_old/MIDA-628.mp4",
        }

    def search_files(self, term, path="/", force_refresh=False, fuzzy_match=False):
        self.search_calls.append((term, path))
        return [
            FakeRemoteFile("ACZD-165.mp4", "/Search/ACZD-165.mp4", 500 * 1024 * 1024, False, True),
            FakeRemoteFile("MIDA-628.mp4", "/Search/MIDA-628.mp4", 500 * 1024 * 1024, False, True),
            FakeRemoteFile("ACZD-165.txt", "/Downloads/storage_sub/ACZD-165.txt", 1024, False, False),
        ]

    def get_original_path(self, path):
        return self.original_paths.get(path, "")

    def list_files(self, path, force_refresh=False):
        self.list_calls.append(path)
        return []


def test_scoped_search_logs_raw_resolved_accepted_and_rejected_files() -> None:
    from backend.app.modules.storage.worker.file_finder import find_scoped_video_files

    provider = ScopedSearchProvider()

    result = find_scoped_video_files(
        provider=provider,
        search_terms=["ACZD-165"],
        search_path="/Downloads/storage_sub",
        search_scope="task_download_folder",
        movie_code="ACZD-165",
        task_download_folder="/Downloads/storage_sub",
        config={"video_extensions": [".mp4"], "minimum_video_size_mb": 100},
    )

    assert provider.search_calls == [("ACZD-165", "/Downloads/storage_sub")]
    assert [file["path"] for file in result.accepted_files] == ["/Downloads/storage_sub/ACZD-165.mp4"]
    assert result.log_context["search_term"] == "ACZD-165"
    assert result.log_context["search_path"] == "/Downloads/storage_sub"
    assert result.log_context["search_scope"] == "task_download_folder"
    assert result.log_context["search_method"] == "search_files"
    assert result.log_context["raw_results"] == [
        {"name": "ACZD-165.mp4", "path": "/Search/ACZD-165.mp4", "size": 524288000},
        {"name": "MIDA-628.mp4", "path": "/Search/MIDA-628.mp4", "size": 524288000},
        {"name": "ACZD-165.txt", "path": "/Downloads/storage_sub/ACZD-165.txt", "size": 1024},
    ]
    assert result.log_context["resolved_results"] == [
        {"name": "ACZD-165.mp4", "path": "/Downloads/storage_sub/ACZD-165.mp4", "size": 524288000},
        {"name": "MIDA-628.mp4", "path": "/Downloads/storage_old/MIDA-628.mp4", "size": 524288000},
        {"name": "ACZD-165.txt", "path": "/Downloads/storage_sub/ACZD-165.txt", "size": 1024},
    ]
    assert result.log_context["original_path_results"] == [
        {
            "name": "ACZD-165.mp4",
            "raw_path": "/Search/ACZD-165.mp4",
            "original_path": "/Downloads/storage_sub/ACZD-165.mp4",
        },
        {
            "name": "MIDA-628.mp4",
            "raw_path": "/Search/MIDA-628.mp4",
            "original_path": "/Downloads/storage_old/MIDA-628.mp4",
        },
    ]
    assert result.log_context["accepted_files"] == [
        {"name": "ACZD-165.mp4", "path": "/Downloads/storage_sub/ACZD-165.mp4", "size": 524288000, "is_dir": False}
    ]
    assert result.log_context["rejected_files"] == [
        {
            "name": "MIDA-628.mp4",
            "raw_path": "/Search/MIDA-628.mp4",
            "resolved_path": "/Downloads/storage_old/MIDA-628.mp4",
            "size": 524288000,
            "reason": "movie_code_mismatch",
        },
        {
            "name": "ACZD-165.txt",
            "raw_path": "/Downloads/storage_sub/ACZD-165.txt",
            "resolved_path": "/Downloads/storage_sub/ACZD-165.txt",
            "size": 1024,
            "reason": "extension_not_allowed",
        },
    ]


class RootSearchProvider:
    def __init__(self) -> None:
        self.search_calls: list[tuple[str, str]] = []
        self.original_paths = {
            "/Search/CHERD-105.mp4": "/Downloads/storage_old/CHERD-105/CHERD-105.mp4",
            "/Search/ACZD-165.mp4": "/Downloads/storage_other/ACZD-165/ACZD-165.mp4",
        }

    def search_files(self, term, path="/", force_refresh=False, fuzzy_match=False):
        self.search_calls.append((term, path))
        return [
            FakeRemoteFile("CHERD-105.mp4", "/Search/CHERD-105.mp4", 900 * 1024 * 1024, False, True),
            FakeRemoteFile("ACZD-165.mp4", "/Search/ACZD-165.mp4", 900 * 1024 * 1024, False, True),
        ]

    def get_original_path(self, path):
        return self.original_paths.get(path, "")

    def list_files(self, path, force_refresh=False):
        return []


def test_root_recovery_rejects_other_movie_codes() -> None:
    from backend.app.modules.storage.worker.file_finder import find_scoped_video_files

    provider = RootSearchProvider()

    result = find_scoped_video_files(
        provider=provider,
        search_terms=["ACZD-165"],
        search_path="/Downloads",
        search_scope="download_root",
        movie_code="ACZD-165",
        task_download_folder="/Downloads/storage_sub",
        config={"video_extensions": [".mp4"], "minimum_video_size_mb": 100},
    )

    assert provider.search_calls == [("ACZD-165", "/Downloads")]
    assert result.accepted_files == []
    assert result.log_context["rejected_files"] == [
        {
            "name": "CHERD-105.mp4",
            "raw_path": "/Search/CHERD-105.mp4",
            "resolved_path": "/Downloads/storage_old/CHERD-105/CHERD-105.mp4",
            "size": 943718400,
            "reason": "movie_code_mismatch",
        },
        {
            "name": "ACZD-165.mp4",
            "raw_path": "/Search/ACZD-165.mp4",
            "resolved_path": "/Downloads/storage_other/ACZD-165/ACZD-165.mp4",
            "size": 943718400,
            "reason": "outside_storage_task_folder",
        },
    ]


def test_root_recovery_rejects_other_storage_tasks_and_magnets() -> None:
    from backend.app.modules.storage.worker.file_finder import find_recovery_video_files

    class Provider:
        def __init__(self) -> None:
            self.original_paths = {
                "/Search/MIMK-293-old.mp4": "/云下载/storage_790269c8-95c4/MIMK-293/MIMK-293.mp4",
                "/Search/MIMK-293-current.mp4": "/云下载/storage_f9f98752-773d/attempt_01_m1/MIMK-293/MIMK-293.mp4",
            }

        def list_files(self, path, force_refresh=False):
            return []

        def search_files(self, term, path="/", force_refresh=False, fuzzy_match=False):
            return [
                FakeRemoteFile("MIMK-293.mp4", "/Search/MIMK-293-old.mp4", 900 * 1024 * 1024, False, True),
                FakeRemoteFile("MIMK-293.mp4", "/Search/MIMK-293-current.mp4", 900 * 1024 * 1024, False, True),
            ]

        def get_original_path(self, path):
            return self.original_paths.get(path, "")

    result = find_recovery_video_files(
        provider=Provider(),
        search_terms=["MIMK-293"],
        task_download_folder="/云下载/storage_f9f98752-773d/attempt_02_m2",
        download_root="/云下载",
        movie_code="MIMK-293",
        config={"video_extensions": [".mp4"], "minimum_video_size_mb": 100},
    )

    assert result.accepted_files == []
    assert result.log_context["rejected_files"] == [
        {
            "name": "MIMK-293.mp4",
            "raw_path": "/Search/MIMK-293-old.mp4",
            "resolved_path": "/云下载/storage_790269c8-95c4/MIMK-293/MIMK-293.mp4",
            "size": 943718400,
            "reason": "outside_storage_task_folder",
        },
        {
            "name": "MIMK-293.mp4",
            "raw_path": "/Search/MIMK-293-current.mp4",
            "resolved_path": "/云下载/storage_f9f98752-773d/attempt_01_m1/MIMK-293/MIMK-293.mp4",
            "size": 943718400,
            "reason": "outside_magnet_attempt",
        },
    ]


def test_root_recovery_normalizes_cloud_mount_prefix_to_download_root() -> None:
    from backend.app.modules.storage.worker.file_finder import find_recovery_video_files

    class Provider:
        def list_files(self, path, force_refresh=False):
            return []

        def search_files(self, term, path="/", force_refresh=False, fuzzy_match=False):
            return [
                FakeRemoteFile("MIMK-293.mp4", "/Search/MIMK-293.mp4", 900 * 1024 * 1024, False, True),
            ]

        def get_original_path(self, path):
            return "/115open/云下载/storage_f9f98752-773d/attempt_01_m1/MIMK-293/MIMK-293.mp4"

    result = find_recovery_video_files(
        provider=Provider(),
        search_terms=["MIMK-293"],
        task_download_folder="/云下载/storage_f9f98752-773d/attempt_02_m1",
        download_root="/云下载",
        movie_code="MIMK-293",
        config={"video_extensions": [".mp4"], "minimum_video_size_mb": 100},
    )

    assert [file["path"] for file in result.accepted_files] == [
        "/云下载/storage_f9f98752-773d/attempt_01_m1/MIMK-293/MIMK-293.mp4"
    ]
    assert result.log_context["resolved_results"] == [
        {"name": "MIMK-293.mp4", "path": "/云下载/storage_f9f98752-773d/attempt_01_m1/MIMK-293/MIMK-293.mp4", "size": 943718400}
    ]


class DuplicateVirtualPathProvider:
    def __init__(self) -> None:
        self.original_path_calls: list[str] = []
        self.original_paths = {
            "/Downloads/storage_sub/[Search]ACZD-165/hhd800.com@ACZD-165.mp4": "/Downloads/storage_sub/ACZD-165/hhd800.com@ACZD-165.mp4",
            "/Downloads/storage_sub/[Search]ACZD-165/ACZD-165/hhd800.com@ACZD-165.mp4": "/Downloads/storage_sub/ACZD-165/hhd800.com@ACZD-165.mp4",
        }

    def search_files(self, term, path="/", force_refresh=False, fuzzy_match=False):
        return [
            FakeRemoteFile(
                "hhd800.com@ACZD-165.mp4",
                "/Downloads/storage_sub/[Search]ACZD-165/hhd800.com@ACZD-165.mp4",
                4770615244,
                False,
                True,
            ),
            FakeRemoteFile(
                "hhd800.com@ACZD-165.mp4",
                "/Downloads/storage_sub/[Search]ACZD-165/ACZD-165/hhd800.com@ACZD-165.mp4",
                4770615244,
                False,
                True,
            ),
            FakeRemoteFile(
                "hhd800.com@ACZD-165.mp4",
                "/Downloads/storage_sub/ACZD-165/hhd800.com@ACZD-165.mp4",
                4770615244,
                False,
                False,
            ),
        ]

    def get_original_path(self, path):
        self.original_path_calls.append(path)
        return self.original_paths.get(path, "")

    def list_files(self, path, force_refresh=False):
        return []


def test_scoped_search_uses_original_path_and_dedupes_virtual_aliases() -> None:
    from backend.app.modules.storage.worker.file_finder import find_scoped_video_files

    provider = DuplicateVirtualPathProvider()

    result = find_scoped_video_files(
        provider=provider,
        search_terms=["ACZD-165"],
        search_path="/Downloads/storage_sub",
        search_scope="task_download_folder",
        movie_code="ACZD-165",
        task_download_folder="/Downloads/storage_sub",
        config={"video_extensions": [".mp4"], "minimum_video_size_mb": 100},
    )

    assert provider.original_path_calls == [
        "/Downloads/storage_sub/[Search]ACZD-165/hhd800.com@ACZD-165.mp4",
        "/Downloads/storage_sub/[Search]ACZD-165/ACZD-165/hhd800.com@ACZD-165.mp4",
    ]
    assert result.accepted_files == [
        {
            "name": "hhd800.com@ACZD-165.mp4",
            "path": "/Downloads/storage_sub/ACZD-165/hhd800.com@ACZD-165.mp4",
            "size": 4770615244,
            "is_dir": False,
        }
    ]
    assert "/[Search]" not in result.accepted_files[0]["path"]
    assert result.log_context["rejected_files"] == [
        {
            "name": "hhd800.com@ACZD-165.mp4",
            "raw_path": "/Downloads/storage_sub/[Search]ACZD-165/ACZD-165/hhd800.com@ACZD-165.mp4",
            "resolved_path": "/Downloads/storage_sub/ACZD-165/hhd800.com@ACZD-165.mp4",
            "size": 4770615244,
            "reason": "duplicate_resolved_path",
        },
        {
            "name": "hhd800.com@ACZD-165.mp4",
            "raw_path": "/Downloads/storage_sub/ACZD-165/hhd800.com@ACZD-165.mp4",
            "resolved_path": "/Downloads/storage_sub/ACZD-165/hhd800.com@ACZD-165.mp4",
            "size": 4770615244,
            "reason": "duplicate_resolved_path",
        },
    ]


class InvalidOriginalPathProvider:
    def search_files(self, term, path="/", force_refresh=False, fuzzy_match=False):
        return [
            FakeRemoteFile("ACZD-165-empty.mp4", "/Downloads/storage_sub/[Search]empty.mp4", 500 * 1024 * 1024, False, True),
            FakeRemoteFile("ACZD-165-virtual.mp4", "/Downloads/storage_sub/[Search]virtual.mp4", 500 * 1024 * 1024, False, True),
        ]

    def get_original_path(self, path):
        if path.endswith("empty.mp4"):
            return ""
        return "/Downloads/storage_sub/[Search]still-virtual/ACZD-165-virtual.mp4"

    def list_files(self, path, force_refresh=False):
        return []


def test_scoped_search_rejects_missing_and_virtual_original_paths() -> None:
    from backend.app.modules.storage.worker.file_finder import find_scoped_video_files

    result = find_scoped_video_files(
        provider=InvalidOriginalPathProvider(),
        search_terms=["ACZD-165"],
        search_path="/Downloads/storage_sub",
        search_scope="task_download_folder",
        movie_code="ACZD-165",
        task_download_folder="/Downloads/storage_sub",
        config={"video_extensions": [".mp4"], "minimum_video_size_mb": 100},
    )

    assert result.accepted_files == []
    assert result.log_context["rejected_files"] == [
        {
            "name": "ACZD-165-empty.mp4",
            "raw_path": "/Downloads/storage_sub/[Search]empty.mp4",
            "resolved_path": "",
            "size": 524288000,
            "reason": "missing_original_path",
        },
        {
            "name": "ACZD-165-virtual.mp4",
            "raw_path": "/Downloads/storage_sub/[Search]virtual.mp4",
            "resolved_path": "/Downloads/storage_sub/[Search]still-virtual/ACZD-165-virtual.mp4",
            "size": 524288000,
            "reason": "virtual_search_path",
        },
    ]


def test_list_subfiles_discovery_accepts_nested_real_video_without_search() -> None:
    from dataclasses import dataclass

    from backend.app.modules.storage.worker.file_finder import find_listed_video_files

    @dataclass
    class RemoteFile:
        name: str
        full_path: str
        size: int
        is_directory: bool = False
        is_search_result: bool = False

    class Provider:
        def __init__(self) -> None:
            self.list_calls: list[str] = []
            self.search_calls: list[tuple[str, str]] = []

        def list_files(self, path, force_refresh=False):
            self.list_calls.append(path)
            if path == "/Downloads/storage_sub":
                return [
                    RemoteFile("ACZD-165", "/Downloads/storage_sub/ACZD-165", 0, True),
                    RemoteFile("cover.jpg", "/Downloads/storage_sub/cover.jpg", 1024, False),
                ]
            if path == "/Downloads/storage_sub/ACZD-165":
                return [
                    RemoteFile(
                        "hhd800.com@ACZD-165.mp4",
                        "/Downloads/storage_sub/ACZD-165/hhd800.com@ACZD-165.mp4",
                        4770615244,
                        False,
                    )
                ]
            return []

        def search_files(self, term, path="/", force_refresh=False, fuzzy_match=False):
            self.search_calls.append((term, path))
            return []

    provider = Provider()

    result = find_listed_video_files(
        provider=provider,
        search_path="/Downloads/storage_sub",
        search_scope="task_download_folder",
        movie_code="ACZD-165",
        task_download_folder="/Downloads/storage_sub",
        config={"video_extensions": [".mp4"], "minimum_video_size_mb": 100},
    )

    assert provider.search_calls == []
    assert provider.list_calls == [
        "/Downloads/storage_sub",
        "/Downloads/storage_sub/ACZD-165",
    ]
    assert result.accepted_files == [
        {
            "name": "hhd800.com@ACZD-165.mp4",
            "path": "/Downloads/storage_sub/ACZD-165/hhd800.com@ACZD-165.mp4",
            "size": 4770615244,
            "is_dir": False,
        }
    ]
    assert result.log_context["search_method"] == "list_sub_files"
    assert result.log_context["search_path"] == "/Downloads/storage_sub"
    assert result.log_context["search_scope"] == "task_download_folder"
    assert result.log_context["raw_entries"] == [
        {
            "current_path": "/Downloads/storage_sub",
            "name": "ACZD-165",
            "path": "/Downloads/storage_sub/ACZD-165",
            "size": 0,
            "is_dir": True,
        },
        {
            "current_path": "/Downloads/storage_sub/ACZD-165",
            "name": "hhd800.com@ACZD-165.mp4",
            "path": "/Downloads/storage_sub/ACZD-165/hhd800.com@ACZD-165.mp4",
            "size": 4770615244,
            "is_dir": False,
        },
        {
            "current_path": "/Downloads/storage_sub",
            "name": "cover.jpg",
            "path": "/Downloads/storage_sub/cover.jpg",
            "size": 1024,
            "is_dir": False,
        },
    ]
    assert result.log_context["rejected_files"] == [
        {
            "name": "cover.jpg",
            "raw_path": "/Downloads/storage_sub/cover.jpg",
            "resolved_path": "/Downloads/storage_sub/cover.jpg",
            "size": 1024,
            "reason": "extension_not_allowed",
        }
    ]


def test_list_subfiles_discovery_normalizes_cloud_mount_prefix() -> None:
    from dataclasses import dataclass

    from backend.app.modules.storage.worker.file_finder import find_listed_video_files

    @dataclass
    class RemoteFile:
        name: str
        full_path: str
        size: int
        is_directory: bool = False

    class Provider:
        def list_files(self, path, force_refresh=False):
            if path == "/云下载/storage_f9f98752/attempt_01_m1":
                return [
                    RemoteFile(
                        "MIMK-293",
                        "/115open/云下载/storage_f9f98752/attempt_01_m1/MIMK-293",
                        0,
                        True,
                    )
                ]
            if path == "/云下载/storage_f9f98752/attempt_01_m1/MIMK-293":
                return [
                    RemoteFile(
                        "MIMK-293.mp4",
                        "/115open/云下载/storage_f9f98752/attempt_01_m1/MIMK-293/MIMK-293.mp4",
                        900 * 1024 * 1024,
                    )
                ]
            return []

    result = find_listed_video_files(
        provider=Provider(),
        search_path="/云下载/storage_f9f98752/attempt_01_m1",
        search_scope="task_download_folder",
        movie_code="MIMK-293",
        task_download_folder="/云下载/storage_f9f98752/attempt_01_m1",
        config={"download_root_folder": "/云下载", "video_extensions": [".mp4"], "minimum_video_size_mb": 100},
    )

    assert result.accepted_files == [
        {
            "name": "MIMK-293.mp4",
            "path": "/云下载/storage_f9f98752/attempt_01_m1/MIMK-293/MIMK-293.mp4",
            "size": 943718400,
            "is_dir": False,
        }
    ]


def test_list_subfiles_discovery_rejects_virtual_and_duplicate_paths() -> None:
    from dataclasses import dataclass

    from backend.app.modules.storage.worker.file_finder import find_listed_video_files

    @dataclass
    class RemoteFile:
        name: str
        full_path: str
        size: int
        is_directory: bool = False

    class Provider:
        def list_files(self, path, force_refresh=False):
            return [
                RemoteFile(
                    "hhd800.com@ACZD-165.mp4",
                    "/Downloads/storage_sub/[Search]ACZD-165/hhd800.com@ACZD-165.mp4",
                    4770615244,
                    False,
                ),
                RemoteFile(
                    "hhd800.com@ACZD-165.mp4",
                    "/Downloads/storage_sub/ACZD-165/hhd800.com@ACZD-165.mp4",
                    4770615244,
                    False,
                ),
                RemoteFile(
                    "hhd800.com@ACZD-165.mp4",
                    "/Downloads/storage_sub/ACZD-165/hhd800.com@ACZD-165.mp4",
                    4770615244,
                    False,
                ),
            ]

    result = find_listed_video_files(
        provider=Provider(),
        search_path="/Downloads/storage_sub",
        search_scope="task_download_folder",
        movie_code="ACZD-165",
        task_download_folder="/Downloads/storage_sub",
        config={"video_extensions": [".mp4"], "minimum_video_size_mb": 100},
    )

    assert result.accepted_files == [
        {
            "name": "hhd800.com@ACZD-165.mp4",
            "path": "/Downloads/storage_sub/ACZD-165/hhd800.com@ACZD-165.mp4",
            "size": 4770615244,
            "is_dir": False,
        }
    ]
    assert [item["reason"] for item in result.log_context["rejected_files"]] == [
        "virtual_search_path",
        "duplicate_resolved_path",
    ]


def test_list_subfiles_discovery_stops_recursive_directory_loops() -> None:
    from dataclasses import dataclass

    from backend.app.modules.storage.worker.file_finder import find_listed_video_files

    @dataclass
    class RemoteFile:
        name: str
        full_path: str
        size: int
        is_directory: bool = False

    class Provider:
        def __init__(self) -> None:
            self.list_calls: list[str] = []

        def list_files(self, path, force_refresh=False):
            self.list_calls.append(path)
            return [RemoteFile("loop", "/Downloads/storage_sub", 0, True)]

    provider = Provider()

    result = find_listed_video_files(
        provider=provider,
        search_path="/Downloads/storage_sub",
        search_scope="task_download_folder",
        movie_code="ACZD-165",
        task_download_folder="/Downloads/storage_sub",
        config={"video_extensions": [".mp4"], "minimum_video_size_mb": 100},
    )

    assert result.accepted_files == []
    assert provider.list_calls == ["/Downloads/storage_sub"]
    assert result.log_context["rejected_files"] == [
        {
            "name": "storage_sub",
            "raw_path": "/Downloads/storage_sub",
            "resolved_path": "/Downloads/storage_sub",
            "size": 0,
            "reason": "recursive_loop",
        }
    ]


def test_search_result_original_path_failure_is_rejected() -> None:
    from dataclasses import dataclass

    from backend.app.modules.storage.worker.file_finder import find_scoped_video_files

    @dataclass
    class File:
        name: str
        full_path: str
        size: int
        is_directory: bool = False
        is_search_result: bool = True

    class Provider:
        def search_files(self, term, path="/", force_refresh=False, fuzzy_match=False):
            return [File("ABC-123.mp4", "/[Search]/ABC-123.mp4", 500 * 1024 * 1024)]

        def get_original_path(self, path):
            raise RuntimeError("original path failed")

        def list_files(self, path):
            return []

    result = find_scoped_video_files(
        provider=Provider(),
        search_terms=["ABC-123"],
        search_path="/Downloads",
        search_scope="download_root",
        movie_code="ABC-123",
        task_download_folder="/Downloads/storage-1",
        config={"video_extensions": [".mp4"], "minimum_video_size_mb": 100},
    )

    assert result.accepted_files == []
    assert result.log_context["rejected_files"][0]["reason"] == "missing_original_path"


def test_file_finder_facade_exports_public_search_functions() -> None:
    from backend.app.modules.storage.worker import file_finder

    assert callable(file_finder.find_listed_video_files)
    assert callable(file_finder.find_scoped_video_files)
    assert callable(file_finder.find_existing_video_files)
    assert callable(file_finder.find_recovery_video_files)
