from __future__ import annotations

import copy
import re
from collections.abc import Mapping
from pathlib import Path
from typing import cast

from agentsorch.context.query.planning import QuerySignal
from agentsorch.knowledge.backends.solr import (
    SOLR_PROJECTION_VERSION,
    SolrBackend,
    SolrIndexSnapshot,
    corpus_checksum,
)
from agentsorch.knowledge.backends.solr_projection import SolrProjectionCompiler
from agentsorch.knowledge.repository.calls import CallEvidence
from agentsorch.knowledge.repository.documentation import DocumentationEvidence
from agentsorch.knowledge.repository.evidence import (
    KnowledgeEvidence,
    LexicalEvidence,
    RelationEvidence,
)
from agentsorch.knowledge.repository.indexing import KnowledgeDocument, KnowledgeProvenance
from agentsorch.knowledge.repository.references import ReferenceEvidence
from agentsorch.knowledge.search import SearchIntent, SearchScope


_CLAUSE = re.compile(r'([a-z_]+):"((?:\\.|[^"\\])*)"\^([0-9.]+)')
_TEXT_FIELDS = frozenset({"content", "path_text", "documentation_text"})


class BehavioralRankingTransport:
    """Evaluate generated fielded clauses against real projected fixture values."""

    def __init__(self, documents: tuple[KnowledgeDocument, ...]) -> None:
        compiler = SolrProjectionCompiler()
        self.documents = {
            document.id: compiler.compile(document).to_solr() for document in documents
        }
        snapshot = SolrIndexSnapshot(
            repository="example/repo",
            branch="main",
            revision="rev-a",
            corpus_checksum=corpus_checksum(documents),
            document_count=len(documents),
            projection_version=SOLR_PROJECTION_VERSION,
            indexed_at="2026-08-25T12:00:00+00:00",
        )
        self.documents[snapshot.id] = snapshot.to_solr()
        self.last_params: dict[str, object] = {}

    def get(
        self,
        path: str,
        params: Mapping[str, object] | None = None,
    ) -> dict[str, object]:
        assert path == "select"
        normalized = dict(params or {})
        self.last_params = normalized
        docs = [copy.deepcopy(item) for item in self.documents.values()]
        filters = normalized.get("fq", [])
        if isinstance(filters, str):
            filters = [filters]
        for raw_filter in cast(list[str], filters):
            if raw_filter == "record_kind:snapshot":
                docs = [item for item in docs if item.get("record_kind") == "snapshot"]
            elif raw_filter == "record_kind:knowledge":
                docs = [item for item in docs if item.get("record_kind") == "knowledge"]
            elif raw_filter.startswith("{!term f=repository}"):
                repository = raw_filter.removeprefix("{!term f=repository}")
                docs = [item for item in docs if item.get("repository") == repository]

        query = str(normalized.get("q", "*:*"))
        if query != "*:*":
            scored = [
                (score, item)
                for item in docs
                if (score := _score(query, item)) > 0.0
            ]
            docs = []
            for score, item in sorted(
                scored,
                key=lambda pair: (-pair[0], str(pair[1]["id"])),
            ):
                item["score"] = score
                docs.append(item)
        else:
            docs.sort(key=lambda item: str(item["id"]))

        num_found = len(docs)
        rows = int(cast(int, normalized.get("rows", 10)))
        selected = docs[:rows]
        fields = str(normalized.get("fl", "*")).split(",")
        if fields != ["*"]:
            selected = [
                {key: value for key, value in item.items() if key in fields}
                for item in selected
            ]
        return {"response": {"numFound": num_found, "docs": selected}}

    def post(
        self,
        path: str,
        payload: object,
        params: Mapping[str, object] | None = None,
    ) -> dict[str, object]:
        raise AssertionError(f"unexpected POST {path}")


def _score(query: str, document: Mapping[str, object]) -> float:
    total = 0.0
    for field_name, escaped, raw_boost in _CLAUSE.findall(query):
        needle = re.sub(r"\\(.)", r"\1", escaped).casefold()
        raw_values = document.get(field_name, [])
        values = raw_values if isinstance(raw_values, list) else [raw_values]
        for raw_value in values:
            value = str(raw_value).casefold()
            if field_name in _TEXT_FIELDS:
                occurrences = value.count(needle)
                if occurrences:
                    total += float(raw_boost) * (1.0 + min(occurrences - 1, 3) * 0.25)
            elif value == needle:
                total += float(raw_boost)
    return total


def _document(
    document_id: str,
    *,
    path: str,
    content: str,
    symbols: tuple[str, ...] = (),
    symbol_types: tuple[str, ...] = (),
    technical_role: str | None = None,
    evidence: KnowledgeEvidence | None = None,
) -> KnowledgeDocument:
    source_ref = f"repo://example/repo/{path}"
    chunk_ref = f"{source_ref}#chunk:0"
    return KnowledgeDocument(
        id=document_id,
        source_type="repository",
        source_ref=source_ref,
        chunk_ref=chunk_ref,
        repository="example/repo",
        branch="main",
        revision="rev-a",
        path=path,
        filename=Path(path).name,
        language="typescript",
        knowledge_type="code",
        technical_role=technical_role,
        symbols=symbols,
        symbol_types=symbol_types,
        content=content,
        line_start=1,
        line_end=1,
        checksum=f"checksum-{document_id}",
        provenance=KnowledgeProvenance(
            source_ref=source_ref,
            chunk_ref=chunk_ref,
            repository="example/repo",
            revision="rev-a",
            path=path,
            line_start=1,
            line_end=1,
            source_checksum=f"source-checksum-{document_id}",
        ),
        metadata={"chunk_strategy": "neutral_fixture"},
        indexed_at="2026-08-25T12:00:00+00:00",
        evidence=evidence or KnowledgeEvidence(),
    )


def _signal(value: str, signal_type: str) -> QuerySignal:
    return QuerySignal(
        value=value,
        type=signal_type,  # type: ignore[arg-type]
        classification=f"neutral_{signal_type}",
        priority=50,
        weight=1.0,
        origin="user",
        source="demand",
        section="objective",
    )


def _search(
    documents: tuple[KnowledgeDocument, ...],
    intent: SearchIntent,
    *,
    max_results: int = 10,
    diagnostic_window: int = 16,
):
    transport = BehavioralRankingTransport(documents)
    response = SolrBackend(
        transport_factory=lambda _: transport,
        timer=lambda: 1.0,
    ).search(
        intent,
        SearchScope(
            workspace=Path("."),
            revision="rev-a",
            repository="example/repo",
            knowledge_types=("code",),
            max_results=max_results,
            settings={
                "url": "http://solr.test/solr",
                "collection": "knowledge",
                "diagnostic_candidate_window": diagnostic_window,
            },
        ),
        (),
    )
    return response, transport


def test_exact_identifier_match_outranks_shallow_prose() -> None:
    exact = _document(
        "exact-identity",
        path="src/identity.ts",
        content="export class NeutralCoordinator {}",
        symbols=("NeutralCoordinator",),
        symbol_types=("class",),
        evidence=KnowledgeEvidence(
            lexical=LexicalEvidence(exact_identifiers=("NeutralCoordinator",))
        ),
    )
    prose = _document(
        "prose-similarity",
        path="docs/overview.ts",
        content="NeutralCoordinator NeutralCoordinator NeutralCoordinator overview prose",
    )

    response, _ = _search((prose, exact), SearchIntent(exact_terms=("NeutralCoordinator",)))

    assert [item.id for item in response.results] == [exact.id, prose.id]
    assert {"identifier_exact_content", "symbol"} <= set(
        cast(list[str], response.results[0].metadata["matched_channels"])
    )
    assert response.results[0].score > response.results[1].score


def test_symbol_match_outranks_same_domain_content_without_symbol_identity() -> None:
    symbol = _document(
        "symbol-identity",
        path="src/worker.ts",
        content="export class DomainWorker {}",
        symbols=("DomainWorker",),
        symbol_types=("class",),
    )
    domain_content = _document(
        "same-domain-content",
        path="src/domain-notes.ts",
        content="DomainWorker DomainWorker DomainWorker domain operations",
    )

    response, _ = _search(
        (domain_content, symbol),
        SearchIntent(exact_terms=("DomainWorker",)),
    )

    assert [item.id for item in response.results] == [symbol.id, domain_content.id]
    assert "symbol" in cast(
        list[str], response.results[0].metadata["matched_channels"]
    )
    assert "symbol" not in cast(
        list[str], response.results[1].metadata["matched_channels"]
    )


def test_relation_target_outranks_lexical_noise_and_preserves_edge_pairing() -> None:
    target = "SharedTarget"
    caller = _document(
        "canonical-caller",
        path="src/caller.ts",
        content="export function invoke() { return SharedTarget(); }",
        evidence=KnowledgeEvidence(
            relations=RelationEvidence(
                calls=(
                    CallEvidence(
                        source_symbol="invoke",
                        callee=target,
                        target=target,
                        source=None,
                        kind="direct",
                        line=1,
                        resolution="syntax",
                    ),
                ),
                references=(
                    ReferenceEvidence(
                        source_symbol="invoke",
                        name=target,
                        target=target,
                        source=None,
                        kind="identifier",
                        line=1,
                        resolution="syntax",
                    ),
                ),
            )
        ),
    )
    noise = _document(
        "lexical-noise",
        path="src/notes.ts",
        content="SharedTarget SharedTarget SharedTarget generic discussion",
    )

    response, _ = _search(
        (noise, caller),
        SearchIntent(signals=(_signal(target, "reference"),)),
    )

    assert [item.id for item in response.results] == [caller.id, noise.id]
    diagnostics = response.results[0].metadata
    assert set(cast(list[str], diagnostics["matched_relation_edges"])) == {
        "calls:sharedtarget",
        "references:sharedtarget",
    }
    signal_matches = cast(list[dict[str, object]], diagnostics["matched_query_signal_channels"])
    relation_match = next(
        item
        for item in signal_matches
        if "relation_target" in cast(dict[str, object], item["channels"])
    )
    assert relation_match["relation_edges"] == [
        "calls:sharedtarget",
        "references:sharedtarget",
    ]


def test_role_path_and_documentation_refine_relevance_without_authority() -> None:
    role = _document(
        "matching-role",
        path="src/handlers/matching.ts",
        content="export const serviceOperation = true; // service",
        technical_role="service",
    )
    other_role = _document(
        "other-role",
        path="src/handlers/other.ts",
        content="export const serviceOperation = true; // service",
        technical_role="controller",
    )
    role_response, _ = _search(
        (other_role, role),
        SearchIntent(hints=("service",)),
    )
    assert [item.id for item in role_response.results] == [role.id, other_role.id]
    assert role_response.results[0].capabilities == ()
    assert role_response.results[0].authority_hints == ()
    assert "satisfied_requirements" not in role_response.results[0].metadata

    path_match = _document(
        "path-match",
        path="src/adapters/component.ts",
        content="export const component = true",
    )
    path_noise = _document(
        "path-noise",
        path="src/misc/component.ts",
        content="adapters adapters generic prose",
    )
    path_response, _ = _search(
        (path_noise, path_match),
        SearchIntent(signals=(_signal("adapters", "reference"),)),
    )
    assert path_response.results[0].id == path_match.id
    assert "path_segment" in cast(
        list[str], path_response.results[0].metadata["matched_channels"]
    )
    assert path_response.results[0].authority_hints == ()

    exact = _document(
        "exact-documentation-identity",
        path="src/coordinator.ts",
        content="export class StableCoordinator {}",
        symbols=("StableCoordinator",),
        symbol_types=("class",),
        evidence=KnowledgeEvidence(
            lexical=LexicalEvidence(exact_identifiers=("StableCoordinator",))
        ),
    )
    documented = _document(
        "typed-documentation",
        path="src/documented.ts",
        content="export const note = true",
        evidence=KnowledgeEvidence(
            documentation=(
                DocumentationEvidence(
                    kind="typed-doc",
                    source_symbol="note",
                    line_start=1,
                    line_end=1,
                    summary="stable coordination",
                ),
            )
        ),
    )
    documentation_response, _ = _search(
        (documented, exact),
        SearchIntent(
            exact_terms=("StableCoordinator",),
            semantic_terms=("stable coordination",),
        ),
    )
    assert [item.id for item in documentation_response.results] == [exact.id, documented.id]
    assert "documentation" in cast(
        list[str], documentation_response.results[1].metadata["matched_channels"]
    )


def test_p5_diagnostics_are_deterministic_bounded_and_explicitly_truncated() -> None:
    terms = ("x" * 300, *tuple(f"concept{index}" for index in range(39)))
    content = " ".join(terms)
    documents = tuple(
        _document(
            f"bounded-{index}",
            path=f"src/bounded/{index}.ts",
            content=content,
        )
        for index in range(3)
    )
    intent = SearchIntent(semantic_terms=terms)

    first, first_transport = _search(
        documents,
        intent,
        max_results=1,
        diagnostic_window=2,
    )
    second, second_transport = _search(
        documents,
        intent,
        max_results=1,
        diagnostic_window=2,
    )

    assert first.to_mapping() == second.to_mapping()
    candidate = first.results[0]
    signal_matches = cast(
        list[dict[str, object]], candidate.metadata["matched_query_signal_channels"]
    )
    assert len(signal_matches) == 32
    assert all(
        len(str(cast(dict[str, object], item["query_signal"])["value"])) <= 256
        for item in signal_matches
    )
    assert candidate.metadata["diagnostics_truncated"] is True
    assert candidate.metadata["pre_cutoff_rank"] == 1
    assert candidate.metadata["returned"] is True
    assert candidate.metadata["output_truncated"] is True

    order = cast(list[dict[str, object]], first.metadata["candidate_order_before_cutoff"])
    assert [item["pre_cutoff_rank"] for item in order] == [1, 2]
    assert [item["returned"] for item in order] == [True, False]
    assert first.metadata["diagnostics_truncated"] is True
    assert first.metadata["diagnostic_truncation_reasons"] == [
        "candidate_window",
        "candidate_match_detail",
    ]
    assert first.metadata["diagnostic_signal_match_limit"] == 32
    assert first.metadata["diagnostic_value_character_limit"] == 256
    assert first_transport.last_params == second_transport.last_params
    assert "explain" not in first_transport.last_params
    assert "raw_explain" not in str(first.to_mapping())
