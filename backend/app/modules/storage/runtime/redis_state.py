class StorageRuntimeState:
    QUEUE_KEY = "storage:main_queue"
    CURRENT_KEY = "storage:current_main_task"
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
        self.redis.rpush(self.QUEUE_KEY, task_id)

    def claim_next_main_task(self) -> str | None:
        value = self.redis.lpop(self.QUEUE_KEY)
        if value is None:
            return None
        task_id = self._decode_value(value)
        self.redis.set(self.CURRENT_KEY, task_id)
        return task_id

    def pending_main_task_count(self) -> int:
        return int(self.redis.llen(self.QUEUE_KEY) or 0)

    def set_current_main_task(self, task_id: str | None) -> None:
        if task_id is None:
            self.redis.delete(self.CURRENT_KEY)
        else:
            self.redis.set(self.CURRENT_KEY, task_id)

    def request_stop(self, task_id: str) -> None:
        self.redis.set(f"{self.STOP_PREFIX}{task_id}", "1")

    def should_stop(self, task_id: str) -> bool:
        return self._decode_value(self.redis.get(f"{self.STOP_PREFIX}{task_id}")) == "1"

    def clear_stop(self, task_id: str) -> None:
        self.redis.delete(f"{self.STOP_PREFIX}{task_id}")

    def cleanup_runtime(self) -> None:
        self.redis.delete(self.QUEUE_KEY, self.CURRENT_KEY)


    def ensure_main_task_queued(self, task_id: str) -> None:
        self.redis.eval("""
            if redis.call('GET', KEYS[2]) == ARGV[1] then return 0 end
            for _, value in ipairs(redis.call('LRANGE', KEYS[1], 0, -1)) do
                if value == ARGV[1] then return 0 end
            end
            return redis.call('RPUSH', KEYS[1], ARGV[1])
        """, 2, self.QUEUE_KEY, self.CURRENT_KEY, task_id)
