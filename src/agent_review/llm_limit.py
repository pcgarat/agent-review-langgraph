"""Tope de llamadas simultáneas al mismo proveedor (060 D11).

Un semáforo del proceso, no de Redis: un solo worker no necesita un cerrojo
compartido. El número se puede cambiar entre reviews; las llamadas que ya
esperan ven el límite nuevo.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager


class CallLimiter:
    def __init__(self, limit: int = 4) -> None:
        self._limit = max(1, limit)
        self._counts: dict[str, int] = {}
        self._cv = threading.Condition()

    def set_limit(self, limit: int) -> None:
        with self._cv:
            self._limit = max(1, limit)
            self._cv.notify_all()

    @contextmanager
    def slot(self, provider: str) -> Iterator[None]:
        key = provider or "default"
        with self._cv:
            while self._counts.get(key, 0) >= self._limit:
                self._cv.wait()
            self._counts[key] = self._counts.get(key, 0) + 1
        try:
            yield
        finally:
            with self._cv:
                self._counts[key] -= 1
                self._cv.notify_all()


limiter = CallLimiter()
