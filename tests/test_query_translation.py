from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from threading import Lock
import time
from typing import cast

import pytest

from agentsorch.configuration import load_config
from agentsorch.context.resolution import (
    ContextQuery,
    ContextResolver,
    build_context_query,
    register_context_provider_adapter,
)
from agentsorch.contracts import CanonicalContextState, Demand
from agentsorch.knowledge.backends.local_semantic import LocalSemanticCodeProvider
from agentsorch.models import ContextProfileDefinition, PlanStep
from agentsorch.context.query.planning import QueryPlanningPolicy, QueryTranslationPolicy
from agentsorch.context.query.translation import (
    ArgosQueryTranslator,
    QueryTranslationUnavailableError,
    QueryTranslator,
)


class FakeTranslator:
    provider_id = "argos"

    def __init__(self, translations: dict[str, str]) -> None:
        self.translations = {key.casefold(): value for key, value in translations.items()}
        self.calls: list[tuple[str, str, str]] = []

    def translate(self, text: str, *, source_language: str, target_language: str) -> str:
        self.calls.append((text, source_language, target_language))
        return self.translations.get(text.casefold(), text)


class UnavailableTranslator:
    provider_id = "argos"

    def translate(self, text: str, *, source_language: str, target_language: str) -> str:
        raise QueryTranslationUnavailableError("language_pair_unavailable")


class FailingTranslator:
    provider_id = "argos"

    def translate(self, text: str, *, source_language: str, target_language: str) -> str:
        raise RuntimeError("broken local model")


class PrefixTranslator:
    provider_id = "argos"

    def translate(self, text: str, *, source_language: str, target_language: str) -> str:
        return f"english {text}"


def _state() -> CanonicalContextState:
    return CanonicalContextState(
        run_id="run-translation",
        demand_id="demand-translation",
        plan_id="plan-translation",
        plan_version=1,
        version=0,
        scope={},
    ).with_checksum()


def _policy(*, enabled: bool = True) -> QueryPlanningPolicy:
    return QueryPlanningPolicy(
        translation=QueryTranslationPolicy(
            enabled=enabled,
            provider="argos",
            source_language="pt",
            target_languages=("en",),
        )
    )


def _query(
    goal: str,
    translator: QueryTranslator,
    *,
    limit: int = 16,
    repository: str | None = None,
    repository_identity_terms: tuple[str, ...] = (),
    aliases: dict[str, tuple[str, ...]] | None = None,
) -> ContextQuery:
    return build_context_query(
        demand=Demand(id="demand-translation", goal=goal, repository=repository or "current"),
        state=_state(),
        repository=repository,
        repository_identity_terms=repository_identity_terms,
        aliases=aliases,
        limit=limit,
        query_planning=_policy(),
        query_translator=translator,
    )


def test_translation_disabled_preserves_existing_query_exactly() -> None:
    demand = Demand(id="demand-translation", goal="consultar histórico médico")
    baseline = build_context_query(demand=demand, state=_state())
    translator = FakeTranslator({"histórico médico": "medical history"})

    disabled = build_context_query(
        demand=demand,
        state=_state(),
        query_planning=_policy(enabled=False),
        query_translator=translator,
    )

    assert disabled.to_mapping() == baseline.to_mapping()
    assert disabled.planning is not None
    assert disabled.planning.translation.status == "disabled"
    assert translator.calls == []


def test_translation_configuration_is_disabled_by_default_and_can_be_enabled(
    tmp_path: Path,
) -> None:
    default = load_config(tmp_path, include_global=False)
    assert default.query_planning.translation.enabled is False

    config_dir = tmp_path / ".agentsorch"
    config_dir.mkdir()
    (config_dir / "config.yaml").write_text(
        """query_planning:
  translation:
    enabled: true
    provider: argos
    source_language: pt
    target_languages: [en]
    max_workers: 2
    cache:
      enabled: true
      max_entries: 128
    warm_up: true
""",
        encoding="utf-8",
    )

    enabled = load_config(tmp_path, include_global=False)
    assert enabled.query_planning.translation == QueryTranslationPolicy(
        enabled=True,
        provider="argos",
        source_language="pt",
        target_languages=("en",),
        max_workers=2,
        cache_enabled=True,
        cache_max_entries=128,
        warm_up=True,
    )


def test_translation_configuration_rejects_unbounded_worker_count(tmp_path: Path) -> None:
    config_dir = tmp_path / ".agentsorch"
    config_dir.mkdir()
    (config_dir / "config.yaml").write_text(
        """query_planning:
  translation:
    enabled: true
    max_workers: 8
""",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="max_workers must be between 1 and 4"):
        load_config(tmp_path, include_global=False)


def test_argos_is_loaded_lazily_and_missing_dependency_is_typed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def missing_module(name: str) -> object:
        assert name == "argostranslate.translate"
        raise ModuleNotFoundError(name)

    monkeypatch.setattr("agentsorch.context.query.translation.importlib.import_module", missing_module)

    with pytest.raises(QueryTranslationUnavailableError) as raised:
        ArgosQueryTranslator().translate(
            "histórico",
            source_language="pt",
            target_language="en",
        )

    assert raised.value.reason == "provider_not_installed"


def test_argos_uses_only_an_installed_language_pair(monkeypatch: pytest.MonkeyPatch) -> None:
    class Translation:
        def translate(self, text: str) -> str:
            return f"translated:{text}"

    class Language:
        def __init__(self, code: str, *, pair_available: bool = True) -> None:
            self.code = code
            self.pair_available = pair_available

        def get_translation(self, target: Language) -> Translation | None:
            if self.pair_available and self.code == "pt" and target.code == "en":
                return Translation()
            return None

    class InstalledModule:
        @staticmethod
        def get_installed_languages() -> list[Language]:
            return [Language("pt"), Language("en")]

    monkeypatch.setattr(
        "agentsorch.context.query.translation.importlib.import_module",
        lambda name: InstalledModule(),
    )

    assert (
        ArgosQueryTranslator().translate(
            "histórico",
            source_language="pt",
            target_language="en",
        )
        == "translated:histórico"
    )


def test_argos_reports_missing_installed_language_pair(monkeypatch: pytest.MonkeyPatch) -> None:
    class Language:
        code = "pt"

    class InstalledModule:
        @staticmethod
        def get_installed_languages() -> list[Language]:
            return [Language()]

    monkeypatch.setattr(
        "agentsorch.context.query.translation.importlib.import_module",
        lambda name: InstalledModule(),
    )

    with pytest.raises(QueryTranslationUnavailableError) as raised:
        ArgosQueryTranslator().translate(
            "histórico",
            source_language="pt",
            target_language="en",
        )

    assert raised.value.reason == "language_pair_unavailable"


def test_argos_batch_reuses_session_and_translation_cache_with_bounded_threads(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Translation:
        def __init__(self) -> None:
            self.calls = 0
            self.active = 0
            self.max_active = 0
            self.lock = Lock()

        def translate(self, text: str) -> str:
            with self.lock:
                self.calls += 1
                self.active += 1
                self.max_active = max(self.max_active, self.active)
            time.sleep(0.01)
            with self.lock:
                self.active -= 1
            return f"translated:{text}"

    translation = Translation()

    class Language:
        def __init__(self, code: str) -> None:
            self.code = code

        def get_translation(self, target: Language) -> Translation | None:
            return translation if self.code == "pt" and target.code == "en" else None

    class InstalledModule:
        loads = 0

        @classmethod
        def get_installed_languages(cls) -> list[Language]:
            cls.loads += 1
            return [Language("pt"), Language("en")]

    monkeypatch.setattr(
        "agentsorch.context.query.translation.importlib.import_module",
        lambda name: InstalledModule,
    )
    translator = ArgosQueryTranslator()
    texts = ("primeiro", "segundo", "terceiro", "quarto")

    first = translator.translate_many(
        texts,
        source_language="pt",
        target_language="en",
        max_workers=2,
        cache_enabled=True,
        cache_max_entries=16,
        warm_up=False,
    )
    second = translator.translate_many(
        texts,
        source_language="pt",
        target_language="en",
        max_workers=2,
        cache_enabled=True,
        cache_max_entries=16,
        warm_up=False,
    )

    assert [item.translated_text for item in first.outcomes] == [
        f"translated:{text}" for text in texts
    ]
    assert [item.translated_text for item in second.outcomes] == [
        f"translated:{text}" for text in texts
    ]
    assert first.metrics.parallel_execution is True
    assert first.metrics.warm_up_performed is True
    assert first.metrics.cache_misses == 4
    assert second.metrics.cache_hits == 4
    assert second.metrics.session_cache_hit is True
    assert translation.calls == 4
    assert translation.max_active == 2
    assert InstalledModule.loads == 1


def test_argos_translation_cache_is_lru_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    class Translation:
        calls = 0

        def translate(self, text: str) -> str:
            self.calls += 1
            return text.upper()

    translation = Translation()

    class Language:
        def __init__(self, code: str) -> None:
            self.code = code

        def get_translation(self, target: Language) -> Translation | None:
            return translation if self.code == "pt" and target.code == "en" else None

    class InstalledModule:
        @staticmethod
        def get_installed_languages() -> list[Language]:
            return [Language("pt"), Language("en")]

    monkeypatch.setattr(
        "agentsorch.context.query.translation.importlib.import_module",
        lambda name: InstalledModule(),
    )
    translator = ArgosQueryTranslator()
    for text in ("one", "two", "three", "one"):
        translator.translate_many(
            (text,),
            source_language="pt",
            target_language="en",
            max_workers=1,
            cache_enabled=True,
            cache_max_entries=2,
            warm_up=False,
        )

    assert translation.calls == 4


def test_argos_batch_isolates_term_failure_and_does_not_cache_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Translation:
        def __init__(self) -> None:
            self.calls: dict[str, int] = {}

        def translate(self, text: str) -> str:
            self.calls[text] = self.calls.get(text, 0) + 1
            if text == "falha":
                raise RuntimeError("invalid local input")
            return text.upper()

    translation = Translation()

    class Language:
        def __init__(self, code: str) -> None:
            self.code = code

        def get_translation(self, target: Language) -> Translation | None:
            return translation if self.code == "pt" and target.code == "en" else None

    class InstalledModule:
        @staticmethod
        def get_installed_languages() -> list[Language]:
            return [Language("pt"), Language("en")]

    monkeypatch.setattr(
        "agentsorch.context.query.translation.importlib.import_module",
        lambda name: InstalledModule(),
    )
    translator = ArgosQueryTranslator()

    first = translator.translate_many(
        ("válido", "falha"),
        source_language="pt",
        target_language="en",
        max_workers=2,
        cache_enabled=True,
        cache_max_entries=8,
        warm_up=False,
    )
    second = translator.translate_many(
        ("válido", "falha"),
        source_language="pt",
        target_language="en",
        max_workers=2,
        cache_enabled=True,
        cache_max_entries=8,
        warm_up=False,
    )

    assert first.outcomes[0].translated_text == "VÁLIDO"
    assert isinstance(first.outcomes[1].error, RuntimeError)
    assert second.metrics.cache_hits == 1
    assert translation.calls == {"válido": 1, "falha": 2}


def test_semantic_terms_and_phrases_are_expanded_without_replacing_originals() -> None:
    translator = FakeTranslator(
        {
            "histórico médico": "medical history",
            "histórico": "history",
            "médico": "medical",
        }
    )

    query = _query("consultar histórico médico", translator)

    assert {"histórico médico", "histórico", "médico"} <= set(query.semantic_terms)
    assert {"medical history", "history", "medical"} <= set(query.semantic_terms)
    assert query.planning is not None
    assert query.planning.translation.status == "applied"
    assert query.planning.translation.considered_terms
    translated = {item.translated_term for item in query.planning.translation.expansions}
    assert {"medical history", "history", "medical"} <= translated
    translation_sources = {
        item.source
        for item in query.planning.considered
        if item.value in {"medical history", "history", "medical"}
    }
    assert translation_sources == {"translation_expansion"}


def test_identifiers_paths_and_repository_identity_are_never_translated() -> None:
    translator = FakeTranslator({})

    query = _query(
        "Ajuste get_medication_history em src/medication/history.py para ProductIdentity",
        translator,
        repository="owner/ProductIdentity",
        repository_identity_terms=("ProductIdentity",),
    )

    called = {item[0] for item in translator.calls}
    assert "get_medication_history" not in called
    assert "src/medication/history.py" not in called
    assert "ProductIdentity" not in called
    assert "get_medication_history" in query.exact_terms
    assert "src/medication/history.py" in query.exact_terms
    assert "ProductIdentity" in query.hints
    assert "ProductIdentity" not in query.terms


def test_urls_references_and_product_hints_are_not_sent_to_translation() -> None:
    translator = FakeTranslator({})
    query = build_context_query(
        demand=Demand(
            id="demand-translation",
            goal="Consulte https://github.com/owner/repo/issues/1387 e owner/repo#1387",
            repository="owner/repo",
            target="produto clínico",
        ),
        state=_state(),
        repository="owner/repo",
        query_planning=_policy(),
        query_translator=translator,
    )

    called = {item[0] for item in translator.calls}
    assert "https" not in called
    assert not any("github.com" in item or "owner/repo" in item for item in called)
    assert "produto clínico" not in called
    assert "produto clínico" in query.hints
    assert query.references


def test_translation_is_bounded_and_deduplicated_against_aliases() -> None:
    translator = FakeTranslator(
        {
            "histórico médico": "medical history",
            "histórico": "history",
            "médico": "medical",
        }
    )

    query = _query(
        "histórico médico",
        translator,
        limit=4,
        aliases={"histórico": ("history",)},
    )

    assert len(query.terms) <= 4
    assert query.semantic_terms.count("history") == 1
    assert query.planning is not None
    duplicate = next(
        item
        for item in query.planning.translation.expansions
        if item.translated_term == "history"
    )
    assert duplicate.reason == "deduplicated"
    history = next(
        item for item in query.planning.considered if item.value.casefold() == "history"
    )
    assert history.source == "repository_alias"


def test_bounded_planning_reserves_room_for_expansion_without_dropping_its_source() -> None:
    query = _query(
        (
            "histórico medicações autorização pacientes clínicas registros "
            "acesso externo seguro"
        ),
        PrefixTranslator(),
        limit=8,
    )

    assert len(query.terms) == 8
    assert query.planning is not None
    selected_expansions = tuple(
        item for item in query.planning.translation.expansions if item.selected
    )
    assert selected_expansions
    for expansion in selected_expansions:
        assert expansion.source_term in query.semantic_terms
        assert expansion.translated_term in query.semantic_terms


def test_translation_never_replaces_structural_or_identifier_protected_slots() -> None:
    query = _query(
        (
            "Implemente get_medication_history em src/medication/history.py "
            "com histórico detalhado"
        ),
        PrefixTranslator(),
        limit=3,
    )

    assert query.exact_terms == (
        "get_medication_history",
        "src/medication/history.py",
    )
    assert len(query.semantic_terms) == 1
    protected = {item.value for item in query.signals if item.protected}
    assert set(query.exact_terms) <= protected
    assert query.semantic_terms[0] in protected
    assert not any(
        item.source == "translation_expansion" for item in query.signals
    )


def test_translation_collision_preserves_identifier_derived_provenance() -> None:
    query = _query(
        "Implemente get_order_history com histórico auditável",
        FakeTranslator({"histórico": "history"}),
        limit=8,
    )

    history = next(item for item in query.signals if item.value.casefold() == "history")
    assert history.source == "identifier_derived"
    assert history.derived_from == "get_order_history"
    assert history.protected is True
    assert "translation_expansion" in history.signals
    assert "also_from_translation_expansion" in history.signals
    assert sum(
        item.protected and item.source == "identifier_derived"
        for item in query.signals
    ) == 2


def test_unavailable_or_failing_translation_is_fail_open_and_audited() -> None:
    demand = Demand(id="demand-translation", goal="consultar histórico médico")
    baseline = build_context_query(demand=demand, state=_state())

    unavailable = _query(demand.goal, UnavailableTranslator())
    failed = _query(demand.goal, FailingTranslator())

    assert unavailable.to_mapping() == baseline.to_mapping()
    assert failed.to_mapping() == baseline.to_mapping()
    assert unavailable.planning is not None
    assert unavailable.planning.translation.status == "unavailable"
    assert unavailable.planning.translation.reason == "language_pair_unavailable"
    assert failed.planning is not None
    assert failed.planning.translation.status == "failed"
    assert {item.reason for item in failed.planning.translation.failures} == {
        "translation_failed"
    }


def test_long_portuguese_demand_preserves_identifier_originals_and_knowledge_aliases() -> None:
    translator = FakeTranslator(
        {
            "histórico de medicações": "medication history",
            "histórico": "history",
            "medicações": "medications",
            "regras de autorização": "authorization rules",
            "regras": "rules",
            "autorização": "authorization",
        }
    )

    query = _query(
        (
            "Implemente get_medication_history para consultar histórico de medicações "
            "seguindo regras de autorização"
        ),
        translator,
        aliases={"autorização": ("access control",)},
    )

    assert "get_medication_history" in query.exact_terms
    assert {"histórico", "medicações", "autorização"} <= set(query.semantic_terms)
    assert {"medication history", "authorization rules", "access control"} <= set(
        query.semantic_terms
    )


def test_structured_long_demand_prioritizes_functional_concepts_without_product_knowledge() -> None:
    translator = FakeTranslator(
        {
            "histórico de registros": "record history",
            "sujeito autorizado": "authorized subject",
            "regras de autorização": "authorization rules",
            "assistentes externos": "external assistants",
        }
    )
    goal = """Implemente a capability read-only get_resource_history para assistentes externos do ProductIdentity.

A capability deve permitir consultar o histórico de registros de um sujeito autorizado, seguindo os contratos, decisões arquiteturais, regras de autorização, padrões de domínio e limites já existentes no repositório.

Reutilize os serviços e abstrações existentes. Não crie uma arquitetura paralela nem atalhos de acesso aos dados.

A implementação deve preservar a separação entre transporte, aplicação, autorização e domínio.

Antes de concluir, execute os testes relevantes e informe os arquivos alterados."""

    query = _query(
        goal,
        translator,
        repository="owner/ProductIdentity_Service",
        repository_identity_terms=("ProductIdentity_Service",),
    )

    assert query.exact_terms == ("get_resource_history",)
    assert "ProductIdentity" in query.hints
    assert "ProductIdentity" not in query.terms
    assert {
        "histórico de registros",
        "sujeito autorizado",
        "regras de autorização",
        "assistentes externos",
        "record history",
        "authorized subject",
        "authorization rules",
        "external assistants",
    } <= set(query.semantic_terms)
    assert "arquitetura paralela nem" not in query.semantic_terms
    assert query.planning is not None
    by_value = {item.value: item for item in query.planning.considered}
    assert by_value["histórico de registros"].section == "domain_behavior"
    assert "adjacent_to_identifier" in by_value["histórico de registros"].signals
    assert by_value["decisões arquiteturais"].classification == "architecture_concept"
    assert by_value["record history"].derived_from == "histórico de registros"
    assert "identifier_alignment" in by_value["record history"].signals


def test_context_resolver_passes_translation_expansion_to_local_semantic_code(
    tmp_path: Path,
) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "docs").mkdir()
    (tmp_path / "src" / "medication_history.py").write_text(
        "def load_history():\n    # medication history authorization rules\n    return []\n",
        encoding="utf-8",
    )
    (tmp_path / "tests" / "test_medication_history.py").write_text(
        "def test_history_access():\n    # medication history authorization rules\n    assert True\n",
        encoding="utf-8",
    )
    (tmp_path / "docs" / "product.md").write_text(
        "ProductIdentity ProductIdentity ProductIdentity product overview\n",
        encoding="utf-8",
    )
    config = load_config(tmp_path, include_global=False)
    definition = replace(
        config.context_providers["local-semantic-code"],
        settings={
            **config.context_providers["local-semantic-code"].settings,
            "max_matches": 10,
        },
    )
    register_context_provider_adapter(LocalSemanticCodeProvider(), replace=True)
    demand = Demand(
        id="demand-translation",
        repository="owner/ProductIdentity",
        goal="Consultar histórico de medicações e regras de autorização",
    )
    step = PlanStep(
        id="execute",
        objective="Implement translated context lookup",
        profile="developer",
        executor="codex",
        max_context_tokens=10_000,
        sandbox="read-only",
        timeout_seconds=30,
    )
    translator = FakeTranslator(
        {
            "histórico de medicações": "medication history",
            "regras de autorização": "authorization rules",
            "histórico": "history",
            "medicações": "medication",
            "regras": "rules",
            "autorização": "authorization",
        }
    )
    report = ContextResolver(
        providers={"local-semantic-code": definition},
        policy=replace(
            config.context_resolution,
            providers=("local-semantic-code",),
            max_candidates=10,
            max_evidence=10,
        ),
        query_planning=_policy(),
        query_translator=translator,
    ).resolve(
        demand=demand,
        step=step,
        state=_state(),
        profile=ContextProfileDefinition(
            id="developer",
            providers=("local-semantic-code",),
            knowledge_types=("code", "tests", "documentation"),
        ),
        workspace=tmp_path,
        revision="fixture-revision",
    )

    selected_sources = {item.source for item in report.selected}
    assert "src/medication_history.py" in selected_sources
    assert "tests/test_medication_history.py" in selected_sources
    assert "docs/product.md" not in selected_sources
    translation_telemetry = cast(dict[str, object], report.telemetry["query_translation"])
    assert translation_telemetry["status"] == "applied"
    provider = next(item for item in report.provider_results if item.mode == "discovery")
    semantic_terms = cast(list[str], provider.metadata["semantic_terms_used"])
    assert "medication history" in semantic_terms
