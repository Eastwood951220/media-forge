class StorageRuntimeState:
    QUEUE_KEY = "storage:main_queue"
    CURRENT_KEY = "storage:current_main_task"
    ACTIVE_KEY = "storage:active_main_tasks"
    STOP_PREFIX = "storage:stop:"

    def __init__(self, redis_client) -> None:
        self.redis = redis_client

    def _decode_value(self, value) -> str | None:
        if value is None:
            return None
        if isinstance(value, bytes):
            return value.decode("utf-8")
        return str(value)

    def enqueue_main_task(self, task_id: str) -> None:
        self.ensure_main_task_queued(task_id)

    def claim_next_main_task(self) -> str | None:
        from backend.app.modules.storage.worker.concurrency import MAX_MAIN_TASKS
        value = self.redis.eval("""
            if redis.call('SCARD', KEYS[2]) >= tonumber(ARGV[1]) then return nil end
            while true do
                local task = redis.call('LPOP', KEYS[1])
                if not task then return nil end
                if redis.call('SADD', KEYS[2], task) == 1 then return task end
            end
        """, 2, self.QUEUE_KEY, self.ACTIVE_KEY, MAX_MAIN_TASKS)
        return self._decode_value(value)

    def release_main_task(self, task_id: str) -> None:
        self.redis.srem(self.ACTIVE_KEY, task_id)

    def pending_main_task_count(self) -> int:
        return int(self.redis.llen(self.QUEUE_KEY) or 0)

    def request_stop(self, task_id: str) -> None:
        self.redis.set(f"{self.STOP_PREFIX}{task_id}", "1")

    def should_stop(self, task_id: str) -> bool:
        return self._decode_value(self.redis.get(f"{self.STOP_PREFIX}{task_id}")) == "1"

    def clear_stop(self, task_id: str) -> None:
        self.redis.delete(f"{self.STOP_PREFIX}{task_id}")

    def cleanup_runtime(self) -> None:
        self.redis.delete(self.QUEUE_KEY, self.CURRENT_KEY, self.ACTIVE_KEY)

    def ensure_main_task_queued(self, task_id: str) -> None:
        self.redis.eval("""
            if redis.call('SISMEMBER', KEYS[2], ARGV[1]) == 1 then return 0 end
            for _, value in ipairs(redis.call('LRANGE', KEYS[1], 0, -1)) do
                if value == ARGV[1] then return 0 end
            end
            return redis.call('RPUSH', KEYS[1], ARGV[1])
        """, 2, self.QUEUE_KEY, self.ACTIVE_KEY, task_id)
