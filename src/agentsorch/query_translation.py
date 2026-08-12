"""Optional, offline translation providers for semantic query expansion."""

from __future__ import annotations

import importlib
from typing import Protocol


class QueryTranslator(Protocol):
    """Translate one semantic query term without performing model installation."""

    provider_id: str

    def translate(self, text: str, *, source_language: str, target_language: str) -> str: ...


class QueryTranslationUnavailableError(RuntimeError):
    """A local provider or installed language pair is unavailable."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class ArgosQueryTranslator:
    """Lazy Argos adapter that only consumes language packages already installed locally."""

    provider_id = "argos"

    def translate(self, text: str, *, source_language: str, target_language: str) -> str:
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
        return str(translation.translate(text))


def create_query_translator(provider: str) -> QueryTranslator:
    """Resolve a configured local provider without importing optional packages eagerly."""

    if provider.casefold() == "argos":
        return ArgosQueryTranslator()
    raise QueryTranslationUnavailableError("unsupported_provider")
