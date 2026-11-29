from backend.app.modules.storage.runtime.redis_state import StorageRuntimeState


class FakeRedis:
    def __init__(self) -> None:
        self.lists = {}
        self.values = {}
        self.sets = {}

    def rpush(self, key, value):
        self.lists.setdefault(key, []).append(value)

    def lpop(self, key):
        values = self.lists.get(key, [])
        return values.pop(0) if values else None

    def llen(self, key):
        return len(self.lists.get(key, []))

    def set(self, key, value):
        self.values[key] = value

    def get(self, key):
        return self.values.get(key)

    def delete(self, *keys):
        for key in keys:
            self.values.pop(key, None)
            self.lists.pop(key, None)
            self.sets.pop(key, None)

    def srem(self, key, value):
        self.sets.setdefault(key, set()).discard(value)

    def eval(self, script, numkeys, queue_key, active_key, argument):
        active = self.sets.setdefault(active_key, set())
        if "LPOP" in script:
            if len(active) >= int(argument):
                return None
            while self.lists.get(queue_key):
                value = self.lpop(queue_key)
                value = value.decode() if isinstance(value, bytes) else value
                if value not in active:
                    active.add(value)
                    return value
            return None
        if argument not in active and argument not in self.lists.get(queue_key, []):
            self.rpush(queue_key, argument)
            return 1
        return 0


def test_storage_runtime_queue_and_stop() -> None:
    runtime = StorageRuntimeState(FakeRedis())
    runtime.enqueue_main_task("main-1")

    assert runtime.claim_next_main_task() == "main-1"
    assert runtime.claim_next_main_task() is None

    runtime.request_stop("main-1")
    assert runtime.should_stop("main-1") is True
    runtime.clear_stop("main-1")
    assert runtime.should_stop("main-1") is False


def test_storage_runtime_decodes_byte_task_ids() -> None:
    class BytesRedis(FakeRedis):
        def lpop(self, key):
            value = super().lpop(key)
            return value.encode("utf-8") if value is not None else None

    runtime = StorageRuntimeState(BytesRedis())
    runtime.enqueue_main_task("main-1")

    assert runtime.claim_next_main_task() == "main-1"


def test_pending_main_task_count() -> None:
    runtime = StorageRuntimeState(FakeRedis())

    assert runtime.pending_main_task_count() == 0

    runtime.enqueue_main_task("main-1")
    runtime.enqueue_main_task("main-2")
    assert runtime.pending_main_task_count() == 2

    runtime.claim_next_main_task()
    assert runtime.pending_main_task_count() == 1


def test_storage_runtime_tracks_two_active_mains_and_releases_individually():
    runtime = StorageRuntimeState(FakeRedis())
    for task_id in ["a", "b", "c"]:
        runtime.enqueue_main_task(task_id)
    assert runtime.claim_next_main_task() == "a"
    assert runtime.claim_next_main_task() == "b"
    assert runtime.claim_next_main_task() is None
    runtime.release_main_task("a")
    assert runtime.claim_next_main_task() == "c"
    runtime.ensure_main_task_queued("b")
    assert runtime.pending_main_task_count() == 0
    runtime.release_main_task("b")
    runtime.ensure_main_task_queued("b")
    runtime.ensure_main_task_queued("b")
    assert runtime.pending_main_task_count() == 1


def test_storage_runtime_cleanup_removes_all_active_mains():
    runtime = StorageRuntimeState(FakeRedis())
    for task_id in ["a", "b"]:
        runtime.enqueue_main_task(task_id)
        runtime.claim_next_main_task()
    runtime.cleanup_runtime()
    runtime.ensure_main_task_queued("a")
    assert runtime.claim_next_main_task() == "a"
