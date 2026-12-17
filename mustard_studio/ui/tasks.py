"""Background task manager and status-bar progress indicator.

Rules this module enforces:

* Worker functions run on a ``QThreadPool`` thread and receive a
  :class:`TaskContext`.  They may read the project (editing is locked while an
  *exclusive* task runs) and do file I/O, but they never touch widgets and never
  mutate shared editor state; results are handed back to the GUI thread through
  queued signals and applied there.
* Progress is written to the context under a lock and *sampled* by a GUI timer,
  so a worker can report thousands of updates without flooding the event loop.
* Cancellation is cooperative: workers call ``ctx.check()`` at safe points and
  clean up after themselves; threads are never terminated.
* The indicator only appears for operations that last longer than a short
  delay, so quick tasks do not flash.
"""
from __future__ import annotations

import threading
import time
import traceback
from dataclasses import dataclass, field
from typing import Any, Callable

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, QTimer, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QToolButton, QWidget

from .theme_colours import set_tone


class TaskCancelled(Exception):
    """Raised by TaskContext.check() when the user cancelled."""


class TaskContext:
    """Thread-safe progress/cancel channel handed to a worker function."""

    def __init__(self):
        self._lock = threading.Lock()
        self._cancel = threading.Event()
        self.done = 0
        self.total = 0                 # 0 = indeterminate
        self.message = ""
        self.warnings: list[str] = []

    def progress(self, done: int | None = None, total: int | None = None, message: str | None = None) -> None:
        with self._lock:
            if done is not None:
                self.done = done
            if total is not None:
                self.total = total
            if message is not None:
                self.message = message

    def callback(self, done: int, total: int, message: str) -> None:
        """Adapter for core functions that take (done, total, message)."""
        self.progress(done, total, message)

    def warn(self, text: str) -> None:
        with self._lock:
            self.warnings.append(text)

    def snapshot(self) -> tuple[int, int, str]:
        with self._lock:
            return self.done, self.total, self.message

    def cancel(self) -> None:
        self._cancel.set()

    def cancelled(self) -> bool:
        return self._cancel.is_set()

    def check(self) -> None:
        if self._cancel.is_set():
            raise TaskCancelled()


class _Bridge(QObject):
    """Lives in the GUI thread; worker emits are queued to it."""
    finished = Signal(object)
    failed = Signal(str, str)
    cancelled = Signal()


@dataclass
class TaskHandle:
    name: str
    ctx: TaskContext
    cancellable: bool
    exclusive: bool
    started: float = field(default_factory=time.monotonic)
    state: str = "running"         # running | done | failed | cancelled
    result: Any = None
    error: str = ""
    bridge: _Bridge | None = None


class _Runner(QRunnable):
    def __init__(self, fn: Callable[[TaskContext], Any], handle: TaskHandle):
        super().__init__()
        self.fn = fn
        self.handle = handle
        self.setAutoDelete(True)

    def run(self) -> None:  # worker thread
        b = self.handle.bridge
        try:
            result = self.fn(self.handle.ctx)
        except TaskCancelled:
            b.cancelled.emit()
        except Exception as exc:  # noqa: BLE001 - reported to the user
            if self.handle.ctx.cancelled():
                b.cancelled.emit()
            else:
                b.failed.emit(str(exc) or exc.__class__.__name__, traceback.format_exc())
        else:
            b.finished.emit(result)


class TaskManager(QObject):
    """Runs tasks, tracks them, and drives the status-bar indicator."""

    taskStarted = Signal(object)
    taskFinished = Signal(object)
    exclusiveChanged = Signal(bool)
    message = Signal(str)

    def __init__(self, parent=None, max_threads: int = 2):
        super().__init__(parent)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(max_threads)
        self.tasks: list[TaskHandle] = []
        self._exclusive: TaskHandle | None = None

    @property
    def busy(self) -> bool:
        return self._exclusive is not None

    def foreground(self) -> TaskHandle | None:
        """The task to show: the exclusive one, else the most recent."""
        if self._exclusive is not None:
            return self._exclusive
        return self.tasks[-1] if self.tasks else None

    def run(self, name: str, fn: Callable[[TaskContext], Any], *, on_done: Callable[[Any], None] | None = None,
            on_error: Callable[[str, str], None] | None = None, on_cancel: Callable[[], None] | None = None,
            cancellable: bool = False, exclusive: bool = True, message: str = "") -> TaskHandle | None:
        """Start fn(ctx) on a worker thread. Callbacks run on the GUI thread."""
        if exclusive and self._exclusive is not None:
            self.message.emit(f"'{self._exclusive.name}' is still running; please wait for it to finish.")
            return None
        ctx = TaskContext()
        ctx.message = message or f"{name}…"
        handle = TaskHandle(name, ctx, cancellable, exclusive)
        bridge = _Bridge(self)
        handle.bridge = bridge

        def done(result):
            handle.state, handle.result = "done", result
            self._finish(handle)
            if on_done:
                on_done(result)

        def failed(msg, tb):
            handle.state, handle.error = "failed", msg
            self._finish(handle)
            if on_error:
                on_error(msg, tb)
            else:
                self.message.emit(f"{name} failed: {msg}")

        def cancelled():
            handle.state = "cancelled"
            self._finish(handle)
            if on_cancel:
                on_cancel()

        bridge.finished.connect(done, Qt.QueuedConnection)
        bridge.failed.connect(failed, Qt.QueuedConnection)
        bridge.cancelled.connect(cancelled, Qt.QueuedConnection)
        self.tasks.append(handle)
        if exclusive:
            self._exclusive = handle
            self.exclusiveChanged.emit(True)
        self.taskStarted.emit(handle)
        self.pool.start(_Runner(fn, handle))
        return handle

    def _finish(self, handle: TaskHandle) -> None:
        if handle in self.tasks:
            self.tasks.remove(handle)
        if self._exclusive is handle:
            self._exclusive = None
            self.exclusiveChanged.emit(False)
        self.taskFinished.emit(handle)
        if handle.bridge is not None:
            handle.bridge.deleteLater()

    def cancel_foreground(self) -> None:
        h = self.foreground()
        if h is not None and h.cancellable:
            h.ctx.cancel()
            h.ctx.progress(message="Cancelling…")

    def wait_all(self, timeout_ms: int = 30000) -> bool:
        """Block until workers finish (used on shutdown and in tests)."""
        return self.pool.waitForDone(timeout_ms)


class TaskStatusWidget(QWidget):
    """Message + compact progress bar + cancel button for the status bar (bottom right)."""

    SHOW_DELAY = 0.30       # seconds before a running task becomes visible
    DONE_LINGER_MS = 2500

    def __init__(self, manager: TaskManager, parent=None):
        super().__init__(parent)
        self.manager = manager
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 0, 4, 0)
        lay.setSpacing(6)
        self.label = QLabel("")
        self.label.setMinimumWidth(120)
        self.bar = QProgressBar()
        self.bar.setFixedWidth(150)
        self.bar.setFixedHeight(14)
        self.bar.setTextVisible(False)
        self.cancel_btn = QToolButton()
        self.cancel_btn.setText("✕")
        self.cancel_btn.setToolTip("Cancel the current operation")
        self.cancel_btn.setAutoRaise(True)
        self.cancel_btn.clicked.connect(manager.cancel_foreground)
        lay.addWidget(self.label)
        lay.addWidget(self.bar)
        lay.addWidget(self.cancel_btn)
        self._timer = QTimer(self)
        self._timer.setInterval(80)            # coalesced refresh rate
        self._timer.timeout.connect(self._refresh)
        self._idle_timer = QTimer(self)
        self._idle_timer.setSingleShot(True)
        self._idle_timer.timeout.connect(self._go_idle)
        manager.taskStarted.connect(self._started)
        manager.taskFinished.connect(self._finished)
        self._go_idle()

    def _started(self, _h) -> None:
        self._idle_timer.stop()
        self._timer.start()

    def _refresh(self) -> None:
        h = self.manager.foreground()
        if h is None:
            self._timer.stop()
            return
        if time.monotonic() - h.started < self.SHOW_DELAY:
            return
        done, total, msg = h.ctx.snapshot()
        extra = len(self.manager.tasks) - 1
        if total > 0:
            pct = int(done * 100 / total) if total else 0
            self.bar.setRange(0, 100)
            self.bar.setValue(pct)
            text = msg if "%" in msg or "/" in msg else f"{msg} {pct}%"
        else:
            self.bar.setRange(0, 0)            # indeterminate animation
            text = msg
        if extra > 0:
            text += f"  (+{extra} more)"
        self.label.setText(text)
        set_tone(self.label, "")
        self.bar.setVisible(True)
        self.cancel_btn.setVisible(h.cancellable)
        self.cancel_btn.setEnabled(not h.ctx.cancelled())
        self.setVisible(True)

    def _finished(self, h: TaskHandle) -> None:
        if self.manager.tasks:
            return
        self._timer.stop()
        shown = self.isVisible() and self.bar.isVisible()
        long_enough = time.monotonic() - h.started >= self.SHOW_DELAY
        if not (shown or long_enough):
            if h.state == "failed":
                self._show_result(f"{h.name} failed: {h.error}", "error")
            return                              # quick success: no flash
        if h.state == "done":
            self._show_result("Operation completed successfully.", "success")
        elif h.state == "cancelled":
            self._show_result(f"{h.name} cancelled; nothing was changed.", "warning")
        else:
            self._show_result(f"{h.name} failed: {h.error}", "error")

    def _show_result(self, text: str, colour: str) -> None:
        self.bar.setVisible(False)
        self.cancel_btn.setVisible(False)
        self.label.setText(text)
        set_tone(self.label, colour)
        self.setVisible(True)
        self._idle_timer.start(self.DONE_LINGER_MS)

    def _go_idle(self) -> None:
        self.label.setText("")
        self.bar.setVisible(False)
        self.cancel_btn.setVisible(False)
        self.setVisible(False)
