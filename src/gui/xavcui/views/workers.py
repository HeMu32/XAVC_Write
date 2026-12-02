from __future__ import annotations

import heapq
import itertools
import threading
from dataclasses import dataclass
from typing import Any, Callable, Optional

from PyQt5.QtCore import QObject, Qt, pyqtSignal


@dataclass(frozen=True)
class _QueuedTask:
    generation: int
    token: Any
    fn: Callable[[], Any]
    is_stale: Callable[[], bool]
    on_success: Callable[[int, Any, Any], None]
    on_error: Callable[[int, Any, str], None]


class _ResultBridge(QObject):
    """Main-thread Qt signal bridge delivering worker results via queued connections."""

    succeeded = pyqtSignal(int, object, object, object, object)
    failed = pyqtSignal(int, object, str, object, object)


class _BoundedDaemonPool:
    """Strictly bounded daemon-thread worker pool with instant clear() and non-blocking shutdown()."""

    def __init__(self, *, max_workers: int, name_prefix: str) -> None:
        self._max_workers = max(1, min(int(max_workers), 4))
        self._name_prefix = name_prefix
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._heap: list[tuple[int, int, _QueuedTask]] = []
        self._seq = itertools.count()
        self._started_workers = 0
        self._stopped = False

    def submit(
        self,
        task: _QueuedTask,
        *,
        priority: int,
        executor: Callable[[_QueuedTask], None],
    ) -> None:
        with self._cond:
            if self._stopped:
                return
            heapq.heappush(self._heap, (-int(priority), next(self._seq), task))
            if self._started_workers < self._max_workers:
                self._started_workers += 1
                worker_id = self._started_workers
                thread = threading.Thread(
                    target=self._worker_loop,
                    args=(executor,),
                    name=f"{self._name_prefix}-{worker_id}",
                    daemon=True,
                )
                thread.start()
            self._cond.notify()

    def clear(self) -> None:
        with self._cond:
            self._heap.clear()

    def shutdown(self) -> None:
        """Stop accepting work and wake idle workers without blocking on active tasks."""
        with self._cond:
            self._stopped = True
            self._heap.clear()
            self._cond.notify_all()

    def _worker_loop(self, executor: Callable[[_QueuedTask], None]) -> None:
        while True:
            with self._cond:
                while not self._heap and not self._stopped:
                    self._cond.wait()
                if self._stopped:
                    return
                _, _, task = heapq.heappop(self._heap)
            try:
                executor(task)
            except Exception:
                # Worker loop must never die unexpectedly on a task error.
                continue


class BoundedTaskRunner(QObject):
    """Owns separate bounded non-blocking daemon pools for primary ops and lazy media tasks."""

    def __init__(
        self,
        *,
        op_threads: int = 2,
        media_threads: int = 2,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._closing = False
        self._bridge = _ResultBridge(self)
        self._bridge.succeeded.connect(self._deliver_success, Qt.QueuedConnection)
        self._bridge.failed.connect(self._deliver_error, Qt.QueuedConnection)

        self._op_pool = _BoundedDaemonPool(max_workers=op_threads, name_prefix="xavc-op")
        self._media_pool = _BoundedDaemonPool(max_workers=media_threads, name_prefix="xavc-media")

    @property
    def is_closing(self) -> bool:
        return self._closing

    def submit_op(
        self,
        *,
        generation: int,
        token: Any,
        fn: Callable[[], Any],
        is_stale: Callable[[], bool],
        on_success: Callable[[int, Any, Any], None],
        on_error: Callable[[int, Any, str], None],
        priority: int = 0,
    ) -> None:
        if self._closing:
            return
        task = _QueuedTask(
            generation=generation,
            token=token,
            fn=fn,
            is_stale=is_stale,
            on_success=on_success,
            on_error=on_error,
        )
        self._op_pool.submit(task, priority=priority, executor=self._run_task)

    def submit_media(
        self,
        *,
        generation: int,
        token: Any,
        fn: Callable[[], Any],
        is_stale: Callable[[], bool],
        on_success: Callable[[int, Any, Any], None],
        on_error: Callable[[int, Any, str], None],
        priority: int = 0,
    ) -> None:
        if self._closing:
            return
        task = _QueuedTask(
            generation=generation,
            token=token,
            fn=fn,
            is_stale=is_stale,
            on_success=on_success,
            on_error=on_error,
        )
        self._media_pool.submit(task, priority=priority, executor=self._run_task)

    def _run_task(self, task: _QueuedTask) -> None:
        if self._closing or task.is_stale():
            return
        try:
            result = task.fn()
        except Exception as exc:
            if self._closing or task.is_stale():
                return
            msg = str(exc) or exc.__class__.__name__
            try:
                self._bridge.failed.emit(task.generation, task.token, msg, task.is_stale, task.on_error)
            except RuntimeError:
                pass
            return

        if self._closing or task.is_stale():
            return
        try:
            self._bridge.succeeded.emit(task.generation, task.token, result, task.is_stale, task.on_success)
        except RuntimeError:
            pass

    def _deliver_success(
        self,
        generation: int,
        token: Any,
        result: Any,
        is_stale: Callable[[], bool],
        callback: Callable[[int, Any, Any], None],
    ) -> None:
        if self._closing or is_stale():
            return
        callback(generation, token, result)

    def _deliver_error(
        self,
        generation: int,
        token: Any,
        error_message: str,
        is_stale: Callable[[], bool],
        callback: Callable[[int, Any, str], None],
    ) -> None:
        if self._closing or is_stale():
            return
        callback(generation, token, error_message)

    def clear_pending_media(self) -> None:
        """Drop queued (not yet started) inspect/thumbnail tasks immediately."""
        self._media_pool.clear()

    def shutdown(self) -> None:
        """Non-blocking shutdown: immediately cancel pending work and detach GUI callbacks."""
        self._closing = True
        self._media_pool.shutdown()
        self._op_pool.shutdown()
        try:
            self._bridge.succeeded.disconnect()
        except (TypeError, RuntimeError):
            pass
        try:
            self._bridge.failed.disconnect()
        except (TypeError, RuntimeError):
            pass
