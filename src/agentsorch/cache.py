"""Small persistent cache used for deterministic context packs."""

from __future__ import annotations

import json
import time
from pathlib import Path


class PersistentCache:
    def __init__(self, directory: Path, *, ttl_seconds: int = 3600) -> None:
        if ttl_seconds <= 0:
            raise ValueError("cache ttl_seconds must be positive")
        self.directory = directory.resolve()
        self.ttl_seconds = ttl_seconds

    def get(self, key: str) -> dict[str, object] | None:
        path = self._path(key)
        try:
            if time.time() - path.stat().st_mtime > self.ttl_seconds:
                path.unlink(missing_ok=True)
                return None
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, OSError, json.JSONDecodeError):
            return None
        if not isinstance(raw, dict) or raw.get("cache_key") != key:
            return None
        payload = raw.get("payload")
        if not isinstance(payload, dict):
            return None
        return {str(item_key): item for item_key, item in payload.items()}

    def put(self, key: str, payload: dict[str, object]) -> Path:
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self._path(key)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(
            json.dumps({"cache_key": key, "payload": payload}, sort_keys=True, default=str),
            encoding="utf-8",
        )
        temporary.replace(path)
        return path

    def clear(self) -> int:
        if not self.directory.is_dir():
            return 0
        paths = tuple(self.directory.glob("*.json"))
        for path in paths:
            path.unlink(missing_ok=True)
        return len(paths)

    def _path(self, key: str) -> Path:
        safe_key = "".join(character for character in key if character.isalnum())
        return self.directory / f"{safe_key}.json"
