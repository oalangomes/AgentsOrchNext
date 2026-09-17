"""Small cross-platform process lock used by demand persistence."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Self, BinaryIO


class ProcessFileLock:
    """Exclusive advisory lock without importing a platform module eagerly."""

    def __init__(self, path: Path, *, shared: bool = False) -> None:
        """Initialize the ProcessFileLock."""
        self.path = path
        self.shared = shared
        self._handle: BinaryIO | None = None

    def __enter__(self) -> Self:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        handle = self.path.open("a+b")
        try:
            if os.name == "nt":
                import msvcrt

                if self.shared:
                    raise OSError("shared process locks require a supporting adapter platform")

                handle.seek(0)
                if self.path.stat().st_size == 0:
                    handle.write(b"0")
                    handle.flush()
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)  # type: ignore[attr-defined,unused-ignore]
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_SH if self.shared else fcntl.LOCK_EX)  # type: ignore[attr-defined,unused-ignore]
            self._handle = handle
            return self
        except Exception:
            handle.close()
            raise

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        del exc_type, exc, traceback
        if self._handle is None:
            return
        try:
            if os.name == "nt":
                import msvcrt

                self._handle.seek(0)
                msvcrt.locking(self._handle.fileno(), msvcrt.LK_UNLCK, 1)  # type: ignore[attr-defined,unused-ignore]
            else:
                import fcntl

                fcntl.flock(self._handle.fileno(), fcntl.LOCK_UN)  # type: ignore[attr-defined,unused-ignore]
        finally:
            self._handle.close()
            self._handle = None
