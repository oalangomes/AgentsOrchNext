"""Knowledge ingestion for Solr providers, intentionally separate from context retrieval."""

from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import cast


class KnowledgeError(ValueError):
    pass


@dataclass(frozen=True)
class IngestionResult:
    provider: str
    repository: str
    files: int
    documents: int
    collections: tuple[str, ...]
    deleted_stale: bool

    def to_mapping(self) -> dict[str, object]:
        return {
            "provider": self.provider,
            "repository": self.repository,
            "files": self.files,
            "documents": self.documents,
            "collections": list(self.collections),
            "deleted_stale": self.deleted_stale,
        }


class SolrKnowledgeIndexer:
    def __init__(
        self,
        *,
        provider_id: str,
        config: dict[str, object],
        workspace: Path,
        chunk_size: int = 4_000,
        chunk_overlap: int = 400,
    ) -> None:
        self.provider_id = provider_id
        self.workspace = workspace.resolve()
        self.endpoint = str(config.get("endpoint", "")).rstrip("/")
        if not self.endpoint:
            raise KnowledgeError(f"Solr provider {provider_id!r} requires endpoint")
        raw_collections = config.get("collections", {})
        if not isinstance(raw_collections, dict):
            raise KnowledgeError("Solr collections must be a mapping")
        self.collections = {str(key): str(value) for key, value in raw_collections.items()}
        self.default_collection = str(config.get("collection", "knowledge"))
        self.timeout_seconds = _positive_int(config.get("timeout_seconds", 20), "timeout_seconds")
        self.embedding = _mapping(config.get("embedding", {}), "embedding")
        self.vector_field = str(config.get("vector_field", "content_vector"))
        self.chunk_size = _positive_int(chunk_size, "chunk_size")
        self.chunk_overlap = max(0, int(chunk_overlap))
        if self.chunk_overlap >= self.chunk_size:
            raise KnowledgeError("chunk_overlap must be smaller than chunk_size")

    def ensure_collections(self) -> tuple[str, ...]:
        configured = tuple(sorted(set(self.collections.values()) | {self.default_collection}))
        payload = self._request_json(f"{self.endpoint}/admin/collections?action=LIST&wt=json")
        raw_existing = payload.get("collections", [])
        if not isinstance(raw_existing, list):
            raise KnowledgeError("Solr collections response must be a list")
        existing = {str(item) for item in raw_existing}
        for collection in configured:
            if collection in existing:
                continue
            params = urllib.parse.urlencode(
                {
                    "action": "CREATE",
                    "name": collection,
                    "numShards": 1,
                    "replicationFactor": 1,
                    "wt": "json",
                }
            )
            self._request_json(f"{self.endpoint}/admin/collections?{params}")
        return configured

    def ingest(
        self,
        paths: tuple[Path, ...] = (),
        *,
        delete_stale: bool = False,
        tags: tuple[str, ...] = (),
        acl: tuple[str, ...] = ("repository",),
        trust_level: str = "trusted",
    ) -> IngestionResult:
        files = self._files(paths)
        repository = self.workspace.name
        revision = self._revision()
        grouped: dict[str, list[dict[str, object]]] = {}
        for path in files:
            relative = path.relative_to(self.workspace).as_posix()
            try:
                content = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            knowledge_type = _knowledge_type(relative)
            chunks = _chunks(content, size=self.chunk_size, overlap=self.chunk_overlap)
            ids = [_document_id(repository, relative, index) for index in range(len(chunks))]
            vectors = self._embed(tuple(chunks)) if chunks else ()
            collection = self.collections.get(knowledge_type, self.default_collection)
            for index, chunk in enumerate(chunks):
                document: dict[str, object] = {
                    "id": ids[index],
                    "title": relative,
                    "content": chunk,
                    "source_uri": f"file://{relative}",
                    "source_type": "workspace",
                    "knowledge_type": knowledge_type,
                    "repository": repository,
                    "revision": revision,
                    "checksum": "sha256:" + hashlib.sha256(chunk.encode("utf-8")).hexdigest(),
                    "tags": list(tags),
                    "acl": list(acl),
                    "trust_level": trust_level,
                    "related_ids": [
                        item
                        for item in (
                            ids[index - 1] if index > 0 else None,
                            ids[index + 1] if index + 1 < len(ids) else None,
                        )
                        if item
                    ],
                }
                if vectors:
                    document[self.vector_field] = list(vectors[index])
                grouped.setdefault(collection, []).append(document)

        if delete_stale:
            for collection in set(self.collections.values()) | {self.default_collection}:
                query = f'repository:"{_escape_query(repository)}" AND source_type:"workspace"'
                self._post_update(collection, {"delete": {"query": query}})
        for collection, documents in grouped.items():
            for start in range(0, len(documents), 100):
                self._post_update(collection, documents[start : start + 100])
        return IngestionResult(
            provider=self.provider_id,
            repository=repository,
            files=len(files),
            documents=sum(len(items) for items in grouped.values()),
            collections=tuple(sorted(grouped)),
            deleted_stale=delete_stale,
        )

    def _files(self, paths: tuple[Path, ...]) -> tuple[Path, ...]:
        candidates: list[Path] = []
        if paths:
            for supplied in paths:
                path = supplied if supplied.is_absolute() else self.workspace / supplied
                path = path.resolve()
                try:
                    path.relative_to(self.workspace)
                except ValueError as exc:
                    raise KnowledgeError(f"ingestion path escapes workspace: {supplied}") from exc
                if path.is_dir():
                    candidates.extend(item for item in path.rglob("*") if item.is_file())
                elif path.is_file():
                    candidates.append(path)
        else:
            try:
                result = subprocess.run(
                    ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
                    cwd=self.workspace,
                    capture_output=True,
                    text=True,
                    timeout=20,
                    check=False,
                )
            except (FileNotFoundError, subprocess.TimeoutExpired):
                result = None
            if result and result.returncode == 0:
                candidates.extend(self.workspace / line for line in result.stdout.splitlines())
            else:
                candidates.extend(item for item in self.workspace.rglob("*") if item.is_file())
        ignored = {".git", ".venv", ".agentsorch", "node_modules", "__pycache__"}
        text_files = []
        for path in candidates:
            relative = path.relative_to(self.workspace)
            mime, _ = mimetypes.guess_type(path.name)
            if any(part in ignored for part in relative.parts):
                continue
            if mime and not (
                mime.startswith("text/") or mime in {"application/json", "application/xml"}
            ):
                continue
            if path.stat().st_size > 2_000_000:
                continue
            text_files.append(path)
        return tuple(sorted(set(text_files)))

    def _embed(self, chunks: tuple[str, ...]) -> tuple[tuple[float, ...], ...]:
        if not self.embedding or not chunks:
            return ()
        endpoint = str(self.embedding.get("endpoint", ""))
        model = str(self.embedding.get("model", ""))
        if not endpoint or not model:
            raise KnowledgeError("embedding requires endpoint and model")
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        api_key_env = str(self.embedding.get("api_key_env", ""))
        if api_key_env:
            api_key = os.environ.get(api_key_env)
            if not api_key:
                raise KnowledgeError(f"missing embedding credential: {api_key_env}")
            headers["Authorization"] = f"Bearer {api_key}"
        request = urllib.request.Request(
            endpoint,
            data=json.dumps({"input": list(chunks), "model": model}).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                payload = json.loads(response.read().decode("utf-8"))
            data = sorted(payload["data"], key=lambda item: int(item.get("index", 0)))
            return tuple(tuple(float(value) for value in item["embedding"]) for item in data)
        except (
            KeyError,
            TypeError,
            ValueError,
            urllib.error.URLError,
            json.JSONDecodeError,
        ) as exc:
            raise KnowledgeError(f"embedding failed: {exc}") from exc

    def _post_update(self, collection: str, payload: object) -> None:
        url = f"{self.endpoint}/{urllib.parse.quote(collection)}/update?commit=true&wt=json"
        request = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                response.read()
        except urllib.error.URLError as exc:
            raise KnowledgeError(f"Solr update failed: {exc}") from exc

    def _request_json(self, url: str) -> dict[str, object]:
        try:
            with urllib.request.urlopen(url, timeout=self.timeout_seconds) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, json.JSONDecodeError) as exc:
            raise KnowledgeError(f"Solr request failed: {exc}") from exc
        if not isinstance(payload, dict):
            raise KnowledgeError("Solr returned an invalid response")
        return {str(key): value for key, value in payload.items()}

    def _revision(self) -> str | None:
        try:
            completed = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                cwd=self.workspace,
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
        except (FileNotFoundError, subprocess.TimeoutExpired):
            return None
        return completed.stdout.strip() or None


def _chunks(content: str, *, size: int, overlap: int) -> tuple[str, ...]:
    if not content.strip():
        return ()
    chunks: list[str] = []
    start = 0
    while start < len(content):
        end = min(len(content), start + size)
        if end < len(content):
            newline = content.rfind("\n", start + size // 2, end)
            if newline > start:
                end = newline + 1
        chunks.append(content[start:end])
        if end >= len(content):
            break
        start = max(start + 1, end - overlap)
    return tuple(chunks)


def _knowledge_type(relative: str) -> str:
    lowered = relative.lower()
    if "/adr/" in f"/{lowered}" or "architecture" in lowered:
        return "decisions"
    if lowered.endswith((".md", ".rst", ".txt")):
        return "documentation"
    if "test" in lowered:
        return "tests"
    if lowered.endswith((".yaml", ".yml", ".json", ".toml")):
        return "configuration"
    return "code"


def _document_id(repository: str, relative: str, index: int) -> str:
    value = f"{repository}:{relative}:{index}".encode()
    return "doc-" + hashlib.sha256(value).hexdigest()


def _escape_query(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _mapping(value: object, name: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise KnowledgeError(f"{name} must be a mapping")
    return {str(key): item for key, item in value.items()}


def _positive_int(value: object, name: str) -> int:
    try:
        result = int(cast(int | str, value))
    except (TypeError, ValueError) as exc:
        raise KnowledgeError(f"{name} must be a positive integer") from exc
    if result <= 0:
        raise KnowledgeError(f"{name} must be a positive integer")
    return result
