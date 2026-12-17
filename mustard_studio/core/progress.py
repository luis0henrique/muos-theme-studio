"""Progress/cancel callback types shared by long-running core operations (Qt-free)."""
from __future__ import annotations

from typing import Callable

ProgressFn = Callable[[int, int, str], None]     # (done, total, message); total 0 = indeterminate
CancelFn = Callable[[], bool]


class Cancelled(Exception):
    """Raised by core operations when the cancel callback returns True."""


def check(cancel: CancelFn | None) -> None:
    if cancel is not None and cancel():
        raise Cancelled()


def report(progress: ProgressFn | None, done: int, total: int, message: str, every: int = 1) -> None:
    if progress is not None and (done % every == 0 or done == total):
        progress(done, total, message)
