"""Optional, offline translation providers for semantic query expansion."""

from __future__ import annotations

import importlib
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from threading import Lock
from typing import Protocol, runtime_checkable


class QueryTranslator(Protocol):
    """Translate one semantic query term without performing model installation."""

    provider_id: str

    def translate(self, text: str, *, source_language: str, target_language: str) -> str: ...


@dataclass(frozen=True)
class QueryTranslationOutcome:
    source_text: str
    translated_text: str | None = None
    error: Exception | None = None


@dataclass(frozen=True)
class QueryTranslationBatchMetrics:
    terms_requested: int
    unique_terms: int
    cache_hits: int
    cache_misses: int
    session_cache_hit: bool
    max_workers: int
    parallel_execution: bool
    warm_up_performed: bool
    duration_ms: int

    def to_mapping(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class QueryTranslationBatch:
    outcomes: tuple[QueryTranslationOutcome, ...]
    metrics: QueryTranslationBatchMetrics


@runtime_checkable
class BatchQueryTranslator(QueryTranslator, Protocol):
    def translate_many(
        self,
        texts: tuple[str, ...],
        *,
        source_language: str,
        target_language: str,
        max_workers: int,
        cache_enabled: bool,
        cache_max_entries: int,
        warm_up: bool,
    ) -> QueryTranslationBatch: ...


class QueryTranslationUnavailableError(RuntimeError):
    """A local provider or installed language pair is unavailable."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class ArgosQueryTranslator:
    """Lazy Argos adapter that only consumes language packages already installed locally."""

    provider_id = "argos"

    def __init__(self) -> None:
        self._sessions: dict[tuple[str, str], object] = {}
        self._session_lock = Lock()
        self._cache: OrderedDict[tuple[str, str, str], str] = OrderedDict()
        self._cache_lock = Lock()

    def translate(self, text: str, *, source_language: str, target_language: str) -> str:
        translation, _ = self._get_session(source_language, target_language)
        return str(translation.translate(text))  # type: ignore[attr-defined]

    def translate_many(
        self,
        texts: tuple[str, ...],
        *,
        source_language: str,
        target_language: str,
        max_workers: int,
        cache_enabled: bool,
        cache_max_entries: int,
        warm_up: bool,
    ) -> QueryTranslationBatch:
        started = time.monotonic()
        unique_texts = tuple(dict.fromkeys(texts))
        results: dict[str, QueryTranslationOutcome] = {}
        misses: list[str] = []
        for text in unique_texts:
            cached = self._cache_get(source_language, target_language, text)
            if cache_enabled and cached is not None:
                results[text] = QueryTranslationOutcome(text, translated_text=cached)
            else:
                misses.append(text)

        session_cache_hit = (source_language, target_language) in self._sessions
        warm_up_performed = False

        def execute(text: str) -> QueryTranslationOutcome:
            try:
                translated = self.translate(
                    text,
                    source_language=source_language,
                    target_language=target_language,
                )
            except Exception as exc:  # noqa: BLE001 - outcomes preserve fail-open behavior
                return QueryTranslationOutcome(text, error=exc)
            if cache_enabled:
                self._cache_put(
                    source_language,
                    target_language,
                    text,
                    translated,
                    max_entries=cache_max_entries,
                )
            return QueryTranslationOutcome(text, translated_text=translated)

        pending = misses
        if misses and (warm_up or max_workers > 1):
            first = misses[0]
            first_outcome = execute(first)
            results[first] = first_outcome
            pending = misses[1:]
            if isinstance(first_outcome.error, QueryTranslationUnavailableError):
                results.update(
                    (text, QueryTranslationOutcome(text, error=first_outcome.error))
                    for text in pending
                )
                pending = []
            warm_up_performed = True
        workers = min(max_workers, len(pending))
        if workers > 1:
            with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="argos-query") as pool:
                translated = pool.map(execute, pending)
                results.update((item.source_text, item) for item in translated)
        else:
            for text in pending:
                results[text] = execute(text)

        duration_ms = int((time.monotonic() - started) * 1000)
        return QueryTranslationBatch(
            outcomes=tuple(results[text] for text in texts),
            metrics=QueryTranslationBatchMetrics(
                terms_requested=len(texts),
                unique_terms=len(unique_texts),
                cache_hits=len(unique_texts) - len(misses) if cache_enabled else 0,
                cache_misses=len(misses),
                session_cache_hit=session_cache_hit,
                max_workers=max_workers,
                parallel_execution=workers > 1,
                warm_up_performed=warm_up_performed,
                duration_ms=duration_ms,
            ),
        )

    def _get_session(self, source_language: str, target_language: str) -> tuple[object, bool]:
        key = source_language, target_language
        with self._session_lock:
            existing = self._sessions.get(key)
            if existing is not None:
                return existing, True
            translation = self._load_session(source_language, target_language)
            self._sessions[key] = translation
            return translation, False

    def _load_session(self, source_language: str, target_language: str) -> object:
        try:
            module = importlib.import_module("argostranslate.translate")
        except ImportError as exc:
            raise QueryTranslationUnavailableError("provider_not_installed") from exc

        installed_languages = module.get_installed_languages()
        source = next(
            (language for language in installed_languages if language.code == source_language),
            None,
        )
        target = next(
            (language for language in installed_languages if language.code == target_language),
            None,
        )
        if source is None or target is None:
            raise QueryTranslationUnavailableError("language_pair_unavailable")
        try:
            translation = source.get_translation(target)
        except (AttributeError, RuntimeError, StopIteration) as exc:
            raise QueryTranslationUnavailableError("language_pair_unavailable") from exc
        if translation is None:
            raise QueryTranslationUnavailableError("language_pair_unavailable")
        return translation

    def _cache_get(self, source_language: str, target_language: str, text: str) -> str | None:
        key = source_language, target_language, text.casefold()
        with self._cache_lock:
            value = self._cache.get(key)
            if value is not None:
                self._cache.move_to_end(key)
            return value

    def _cache_put(
        self,
        source_language: str,
        target_language: str,
        text: str,
        translated: str,
        *,
        max_entries: int,
    ) -> None:
        key = source_language, target_language, text.casefold()
        with self._cache_lock:
            self._cache[key] = translated
            self._cache.move_to_end(key)
            while len(self._cache) > max_entries:
                self._cache.popitem(last=False)


def create_query_translator(provider: str) -> QueryTranslator:
    """Resolve a configured local provider without importing optional packages eagerly."""

    if provider.casefold() == "argos":
        return ArgosQueryTranslator()
    raise QueryTranslationUnavailableError("unsupported_provider")
