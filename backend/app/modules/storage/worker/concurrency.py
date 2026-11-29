"""Limits and resource locks for the single-process storage worker."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import posixpath
import threading

MAX_MAIN_TASKS = 2
MAX_SUBTASKS = 4
subtask_executor = ThreadPoolExecutor(max_workers=MAX_SUBTASKS, thread_name_prefix="storage-subtask")

_registry_lock = threading.Lock()
_locks: dict[str, tuple[threading.RLock, int]] = {}


@contextmanager
def storage_resource_locks(keys):
    # Register waiters before acquiring so an entry cannot disappear under a waiter.
    keys = sorted(set(keys))
    with _registry_lock:
        locks = []
        for key in keys:
            lock, users = _locks.get(key, (threading.RLock(), 0))
            _locks[key] = lock, users + 1
            locks.append(lock)
    acquired = []
    try:
        for lock in locks:
            lock.acquire()
            acquired.append(lock)
        yield
    finally:
        for lock in reversed(acquired):
            lock.release()
        with _registry_lock:
            for key in keys:
                lock, users = _locks[key]
                if users == 1:
                    del _locks[key]
                else:
                    _locks[key] = lock, users - 1


def storage_path_keys(paths):
    return ["path:" + posixpath.normpath(path) for path in paths if path]
