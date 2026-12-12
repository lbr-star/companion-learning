import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from django.conf import settings


class ResourceBusy(RuntimeError):
    pass


_THREAD_LOCKS: dict[str, threading.BoundedSemaphore] = {}
_THREAD_LOCKS_GUARD = threading.Lock()


def _thread_lock(name: str) -> threading.BoundedSemaphore:
    with _THREAD_LOCKS_GUARD:
        return _THREAD_LOCKS.setdefault(name, threading.BoundedSemaphore(value=1))


def _try_file_lock(handle) -> bool:
    if os.name == 'nt':
        import msvcrt

        handle.seek(0)
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True

    import fcntl

    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True


def _unlock_file(handle) -> None:
    if os.name == 'nt':
        import msvcrt

        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        return

    import fcntl

    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


@contextmanager
def single_process_group_slot(name: str, *, timeout: float):
    """Allow one holder across all threads and application worker processes."""
    thread_lock = _thread_lock(name)
    if not thread_lock.acquire(timeout=max(timeout, 0)):
        raise ResourceBusy(name)

    handle = None
    acquired = False
    try:
        lock_dir = Path(settings.RESOURCE_LOCK_DIR)
        lock_dir.mkdir(parents=True, exist_ok=True)
        lock_path = lock_dir / f'{name}.lock'
        handle = lock_path.open('a+b')
        deadline = time.monotonic() + max(timeout, 0)
        while not acquired:
            acquired = _try_file_lock(handle)
            if acquired:
                break
            if time.monotonic() >= deadline:
                raise ResourceBusy(name)
            time.sleep(min(0.05, max(deadline - time.monotonic(), 0)))
        yield
    finally:
        if acquired and handle is not None:
            _unlock_file(handle)
        if handle is not None:
            handle.close()
        thread_lock.release()
