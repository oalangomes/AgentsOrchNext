from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import cast

from agentsorch.context.query.planning import QuerySignal
from agentsorch.knowledge.backends.solr import (
    SOLR_PROJECTION_VERSION,
    SolrIndexSnapshot,
    SolrSettings,
    _repository_source_documents,
    _search_params,
    _typed_query_mapping_telemetry,
)
from agentsorch.knowledge.backends.solr_projection import SolrProjectionCompiler
from agentsorch.knowledge.repository.documentation import DocumentationEvidence
from agentsorch.knowledge.repository.evidence import (
    KnowledgeEvidence,
    LexicalEvidence,
    RelationEvidence,
    StructureEvidence,
)
from agentsorch.knowledge.repository.imports import ImportEvidence
from agentsorch.knowledge.repository.indexing import (
    KnowledgeDocument,
    KnowledgeProvenance,
)
from agentsorch.knowledge.repository.references import ReferenceEvidence
from agentsorch.knowledge.search import SearchIntent, SearchScope


_QUERY_CLAUSE = re.compile(r'([a-z_]+):"((?:\\.|[^"\\])*)"\^[0-9.]+')
_PREFIXED_FIELDS = frozenset(
    {"symbol_tokens", "relation_tokens", "structural_tokens"}
)


def _signal(value: str, signal_type: str) -> QuerySignal:
    return QuerySignal(
        value=value,
        type=signal_type,  # type: ignore[arg-type]
        classification="direct_reference" if signal_type == "reference" else "scope_hint",
        priority=0,
        weight=1.0,
        origin="user",
        source="demand",
        section="objective",
    )


def _scope(*, max_results: int = 7) -> SearchScope:
    return SearchScope(
        workspace=Path("."),
        revision="rev-a",
        repository="example/repo",
        knowledge_types=("code",),
        max_results=max_results,
    )


def _snapshot() -> SolrIndexSnapshot:
    return SolrIndexSnapshot(
        repository="example/repo",
        branch="main",
        revision="rev-a",
        corpus_checksum="corpus-checksum",
        document_count=1,
        projection_version=SOLR_PROJECTION_VERSION,
        indexed_at="2026-08-25T12:00:00+00:00",
    )


def _document() -> KnowledgeDocument:
    path = "src/neutral/component.ts"
    source_ref = f"repo://example/repo/{path}"
    chunk_ref = f"{source_ref}#symbol:NeutralIdentifier:0:segment:0"
    return KnowledgeDocument(
        id="kdoc-p4-neutral",
        source_type="repository",
        source_ref=source_ref,
        chunk_ref=chunk_ref,
        repository="example/repo",
        branch="main",
        revision="rev-a",
        path=path,
        filename="component.ts",
        language="typescript",
        knowledge_type="code",
        technical_role="service",
        symbols=("NeutralIdentifier",),
        symbol_types=("class",),
        content="export class NeutralIdentifier provides neutral documentation",
        line_start=1,
        line_end=1,
        checksum="chunk-checksum",
        provenance=KnowledgeProvenance(
            source_ref=source_ref,
            chunk_ref=chunk_ref,
            repository="example/repo",
            revision="rev-a",
            path=path,
            line_start=1,
            line_end=1,
            source_checksum="source-checksum",
        ),
        metadata={"chunk_strategy": "symbol"},
        indexed_at="2026-08-25T12:00:00+00:00",
        evidence=KnowledgeEvidence(
            lexical=LexicalEvidence(exact_identifiers=("NeutralIdentifier",)),
            structure=StructureEvidence(
                imports=(
                    ImportEvidence(
                        name="SharedTarget",
                        source="SharedTarget",
                        kind="named",
                        line=1,
                    ),
                )
            ),
            relations=RelationEvidence(
                references=(
                    ReferenceEvidence(
                        source_symbol="NeutralIdentifier",
                        name="SharedTarget",
                        target="SharedTarget",
                        source="SharedTarget",
                        kind="identifier",
                        line=1,
                        resolution="import_binding",
                    ),
                )
            ),
            documentation=(
                DocumentationEvidence(
                    kind="typed-doc",
                    source_symbol="NeutralIdentifier",
                    line_start=1,
                    line_end=1,
                    summary="neutral documentation",
                ),
            ),
        ),
    )


def _intent() -> SearchIntent:
    return SearchIntent(
        exact_terms=("NeutralIdentifier",),
        semantic_terms=("neutral documentation",),
        hints=("service",),
        signals=(_signal("SharedTarget", "reference"),),
    )


def _schema() -> ET.Element:
    schema_path = (
        Path(__file__).parents[1] / "infra" / "solr" / "configset" / "conf" / "schema.xml"
    )
    return ET.parse(schema_path).getroot()


def _field_type(schema: ET.Element, field_name: str) -> ET.Element:
    field = next(
        item for item in schema.findall("field") if item.attrib["name"] == field_name
    )
    assert field.attrib["indexed"] == "true"
    return next(
        item
        for item in schema.findall("fieldType")
        if item.attrib["name"] == field.attrib["type"]
    )


def _analyze(
    schema: ET.Element,
    field_name: str,
    value: str,
    *,
    analyzer_type: str,
) -> tuple[str, ...]:
    field_type = _field_type(schema, field_name)
    query_analyzer = next(
        item
        for item in field_type.findall("analyzer")
        if item.attrib.get("type") == analyzer_type
    )
    tokenizer = query_analyzer.find("tokenizer")
    filters = tuple(item.attrib["class"] for item in query_analyzer.findall("filter"))
    assert tokenizer is not None
    assert filters == ("solr.LowerCaseFilterFactory",)

    tokenizer_class = tokenizer.attrib["class"]
    if tokenizer_class == "solr.KeywordTokenizerFactory":
        tokens = (value,)
    else:
        assert tokenizer_class == "solr.StandardTokenizerFactory"
        tokens = tuple(re.findall(r"[A-Za-z0-9_]+", value))
    return tuple(token.casefold() for token in tokens)


def _query_terms(query: object) -> dict[str, tuple[str, ...]]:
    values: dict[str, list[str]] = {}
    for field_name, escaped in _QUERY_CLAUSE.findall(str(query)):
        value = re.sub(r"\\(.)", r"\1", escaped)
        values.setdefault(field_name, []).append(value)
    return {key: tuple(items) for key, items in values.items()}


def test_p4_flat_identifier_channels_match_projected_values_under_schema_analyzer() -> None:
    projected = SolrProjectionCompiler().compile(_document()).to_solr()
    params = _search_params(_intent(), _scope(), _snapshot(), SolrSettings())
    schema = _schema()
    terms = _query_terms(params["q"])

    relation_query_tokens = _analyze(
        schema,
        "relation_targets",
        terms["relation_targets"][0],
        analyzer_type="query",
    )
    relation_index_tokens = {
        token
        for value in cast(list[str], projected["relation_targets"])
        for token in _analyze(
            schema, "relation_targets", value, analyzer_type="index"
        )
    }
    assert relation_query_tokens == ("sharedtarget",)
    assert set(relation_query_tokens) <= relation_index_tokens

    for field_name in ("symbols", "content_identifiers_exact", "identifiers_exact"):
        query_tokens = {
            _analyze(schema, field_name, value, analyzer_type="query")
            for value in terms[field_name]
        }
        index_tokens = {
            token
            for value in cast(list[str], projected[field_name])
            for token in _analyze(schema, field_name, value, analyzer_type="index")
        }
        assert ("neutralidentifier",) in query_tokens
        assert {"neutralidentifier"} <= index_tokens


def test_p4_semantic_channels_match_projected_text_under_schema_analyzer() -> None:
    projected = SolrProjectionCompiler().compile(_document()).to_solr()
    params = _search_params(_intent(), _scope(), _snapshot(), SolrSettings())
    schema = _schema()
    terms = _query_terms(params["q"])

    for field_name in ("content", "documentation_text"):
        query_tokens = {
            _analyze(schema, field_name, value, analyzer_type="query")
            for value in terms[field_name]
        }
        raw_values = projected[field_name]
        stored_values = raw_values if isinstance(raw_values, list) else [raw_values]
        index_tokens = {
            token
            for value in stored_values
            for token in _analyze(
                schema, field_name, str(value), analyzer_type="index"
            )
        }
        assert ("neutral", "documentation") in query_tokens
        assert {"neutral", "documentation"} <= index_tokens


def test_p4_raw_signals_never_query_unconstructable_prefixed_tokens() -> None:
    projected = SolrProjectionCompiler().compile(_document()).to_solr()
    params = _search_params(_intent(), _scope(), _snapshot(), SolrSettings())
    telemetry = _typed_query_mapping_telemetry(_intent(), SolrSettings())
    fields = cast(dict[str, list[str]], telemetry["fields_by_signal_type"])
    queried_fields = set(_query_terms(params["q"]))

    assert projected["symbol_tokens"] == ["class:neutralidentifier"]
    assert projected["relation_tokens"] == [
        "references:sharedtarget",
        "imports:sharedtarget",
    ]
    assert projected["structural_tokens"]
    assert _PREFIXED_FIELDS.isdisjoint(queried_fields)
    assert all(_PREFIXED_FIELDS.isdisjoint(values) for values in fields.values())
    assert "relation_targets" in queried_fields
    assert "symbols" in queried_fields
    assert {"content", "documentation_text"} <= queried_fields


def test_p4_same_bounded_plan_compiles_deterministically_without_budget_change() -> None:
    intent = SearchIntent(
        exact_terms=("NeutralIdentifier", "NeutralIdentifier"),
        semantic_terms=("neutral documentation",),
        hints=("service",),
        signals=(
            _signal("SharedTarget", "reference"),
            _signal("SharedTarget", "reference"),
        ),
    )
    settings = SolrSettings()

    first = _search_params(intent, _scope(max_results=7), _snapshot(), settings)
    second = _search_params(intent, _scope(max_results=7), _snapshot(), settings)
    telemetry = _typed_query_mapping_telemetry(intent, settings)
    fields = cast(dict[str, list[str]], telemetry["fields_by_signal_type"])

    assert first == second
    assert first["rows"] == 7
    assert all(len(values) == len(set(values)) for values in fields.values())
    assert str(first["q"]).count("^") == sum(
        len(fields[signal_type])
        for signal_type in ("exact", "semantic", "hint", "reference")
    )


def test_exact_repository_source_uses_bounded_path_filter_not_need_query() -> None:
    path = "src/domain/services/orderHistoryService.js"
    params = _search_params(
        _intent(),
        SearchScope(
            workspace=Path("."),
            revision="rev-a",
            repository="example/repo",
            knowledge_types=("code",),
            max_results=7,
            mode="repository_source",
            repository_paths=(path,),
        ),
        _snapshot(),
        SolrSettings(),
    )

    assert params["q"] == "*:*"
    filters = cast(list[str], params["fq"])
    assert any(item.startswith("path_text:(") for item in filters)
    assert "orderhistoryservice.js" in str(filters)
    assert params["rows"] == 7


def test_exact_repository_source_post_filter_prefers_exact_case_and_rejects_ambiguity() -> None:
    mixed = {"id": "mixed", "path": "src/services/OrderService.js"}
    upper = {"id": "upper", "path": "src/services/ORDERSERVICE.js"}

    assert _repository_source_documents(
        [mixed, upper],
        ("src/services/OrderService.js",),
    ) == [mixed]
    assert (
        _repository_source_documents(
            [mixed, upper],
            ("src/services/orderservice.js",),
        )
        == []
    )
