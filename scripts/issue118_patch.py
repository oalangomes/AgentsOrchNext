from pathlib import Path
import re
from textwrap import dedent

path = Path("src/agentsorch/knowledge/backends/qdrant_vector.py")
text = path.read_text(encoding="utf-8")
text = text.replace(
    '"""Dense vector-only retrieval over the canonical Projection v3 using Qdrant."""',
    '"""Dense and sparse-hybrid retrieval over canonical Projection v3 using Qdrant."""',
    1,
)

projection_import = dedent('''\
from agentsorch.knowledge.fusion import (
    DEFAULT_RRF_K,
    FusionCandidate,
    FusionChannelSignal,
    FusionInput,
    FusionKernel,
    FusionRequest,
)
from agentsorch.knowledge.projection_semantics import (
    DEFAULT_FIELD_BOOSTS,
    DEFAULT_SIGNAL_TYPE_BOOSTS,
    ValidatedProjectionV3Controls,
    match_projection_record,
    query_match_evidence,
)
from agentsorch.knowledge.qdrant_sparse import (
    SPARSE_ANALYZER_FINGERPRINT,
    SPARSE_ANALYZER_VERSION,
    SPARSE_MODIFIER,
    SPARSE_VECTOR_NAME,
    intent_sparse_vector,
    matched_sparse_terms,
    projection_sparse_vector,
)
''')
anchor = "from agentsorch.knowledge.projection import (\n"
assert anchor in text
text = text.replace(anchor, projection_import + anchor, 1)

old_fields = '''    serializer_fingerprint: str\n    indexed_at: str\n    status: str = "ready"\n'''
new_fields = '''    serializer_fingerprint: str\n    indexed_at: str\n    sparse_vector_name: str | None = None\n    sparse_analyzer_version: str | None = None\n    sparse_analyzer_fingerprint: str | None = None\n    sparse_modifier: str | None = None\n    status: str = "ready"\n'''
assert old_fields in text
text = text.replace(old_fields, new_fields, 1)

old_mapping = '''            "embedding_serializer_fingerprint": self.serializer_fingerprint,\n            "snapshot_indexed_at": self.indexed_at,\n            "snapshot_status": self.status,\n'''
new_mapping = '''            "embedding_serializer_fingerprint": self.serializer_fingerprint,\n            "snapshot_indexed_at": self.indexed_at,\n            "sparse_vector_name": self.sparse_vector_name,\n            "sparse_analyzer_version": self.sparse_analyzer_version,\n            "sparse_analyzer_fingerprint": self.sparse_analyzer_fingerprint,\n            "sparse_modifier": self.sparse_modifier,\n            "snapshot_status": self.status,\n'''
assert old_mapping in text
text = text.replace(old_mapping, new_mapping, 1)

old_from = '''                indexed_at=str(value["snapshot_indexed_at"]),\n                status=str(value["snapshot_status"]),\n'''
new_from = '''                indexed_at=str(value["snapshot_indexed_at"]),\n                sparse_vector_name=_optional_str(value.get("sparse_vector_name")),\n                sparse_analyzer_version=_optional_str(value.get("sparse_analyzer_version")),\n                sparse_analyzer_fingerprint=_optional_str(\n                    value.get("sparse_analyzer_fingerprint")\n                ),\n                sparse_modifier=_optional_str(value.get("sparse_modifier")),\n                status=str(value["snapshot_status"]),\n'''
assert old_from in text
text = text.replace(old_from, new_from, 1)

old_point = '''                points = [\n                    {\n                        "id": _knowledge_point_id(str(record.fields["id"])),\n                        "vector": list(vector),\n                        "payload": record.to_mapping(),\n                    }\n                    for record, vector in zip(records, vectors, strict=True)\n                ]\n'''
new_point = '''                points = [\n                    {\n                        "id": _knowledge_point_id(str(record.fields["id"])),\n                        "vector": _qdrant_point_vectors(vector, record.to_mapping()),\n                        "payload": record.to_mapping(),\n                    }\n                    for record, vector in zip(records, vectors, strict=True)\n                ]\n'''
assert old_point in text
text = text.replace(old_point, new_point, 1)

old_snapshot = '''                serializer_fingerprint=self.serializer.serializer_fingerprint,\n                indexed_at=indexed_at,\n            )\n'''
new_snapshot = '''                serializer_fingerprint=self.serializer.serializer_fingerprint,\n                indexed_at=indexed_at,\n                sparse_vector_name=SPARSE_VECTOR_NAME,\n                sparse_analyzer_version=SPARSE_ANALYZER_VERSION,\n                sparse_analyzer_fingerprint=SPARSE_ANALYZER_FINGERPRINT,\n                sparse_modifier=SPARSE_MODIFIER,\n            )\n'''
assert old_snapshot in text
text = text.replace(old_snapshot, new_snapshot, 1)

text = text.replace(
    '                            "vector": control_vector,\n',
    '                            "vector": {"": control_vector},\n',
    1,
)

old_create = '''            {"vectors": {"size": dimensions, "distance": "Cosine"}},\n'''
new_create = '''            {\n                "vectors": {"size": dimensions, "distance": "Cosine"},\n                "sparse_vectors": {\n                    SPARSE_VECTOR_NAME: {"modifier": SPARSE_MODIFIER}\n                },\n            },\n'''
assert old_create in text
text = text.replace(old_create, new_create, 1)

old_class = '''class QdrantVectorBackend:\n    """Dense-vector-only KnowledgeSearchBackend using Qdrant cosine similarity."""\n\n    backend_id = "qdrant-vector"\n    retrieval_capabilities = RetrievalBackendCapabilities(dense=True)\n'''
new_class = '''class QdrantVectorBackend:\n    """Qdrant dense retrieval with an opt-in native sparse hybrid channel."""\n\n    backend_id = "qdrant-vector"\n    retrieval_capabilities = RetrievalBackendCapabilities(dense=True, hybrid=True)\n'''
assert old_class in text
text = text.replace(old_class, new_class, 1)

guard_anchor = '''        if scope.max_results < 1:\n            raise KnowledgeSearchError(\n                "Qdrant vector candidate budget must be positive",\n                category="schema_mismatch",\n            )\n'''
guard = guard_anchor + '''        if scope.retrieval is not None and not scope.retrieval.dense.enabled:\n            raise KnowledgeSearchError(\n                "Qdrant specialized backend does not support lexical-only retrieval",\n                category="unsupported_capability",\n                metadata={\n                    "backend": self.backend_id,\n                    "capability": "lexical",\n                    "mode": "lexical_only",\n                },\n            )\n'''
assert guard_anchor in text
text = text.replace(guard_anchor, guard, 1)

query_anchor = '''        raw_query = transport.request(\n            "POST",\n            f"collections/{quote(alias, safe='')}/points/query",\n'''
dispatch = '''        if scope.retrieval is not None and scope.retrieval.hybrid.enabled:\n            return _qdrant_hybrid_response(\n                backend_id=self.backend_id,\n                transport=transport,\n                settings=settings,\n                snapshot=snapshot,\n                intent=intent,\n                scope=scope,\n                requirements=requirements,\n                dense_vector=vectors[0],\n                qdrant_filter=qdrant_filter,\n                pool_count=pool_count,\n                query_limit=query_limit,\n                query_text=query_text,\n                started=started,\n                timer=self.timer,\n            )\n\n'''
assert query_anchor in text
text = text.replace(query_anchor, dispatch + query_anchor, 1)

helper_anchor = "\ndef _absolute_http_url(value: str, label: str) -> str:\n"
helper = r'''

@dataclass(frozen=True)
class _QdrantHybridChannelCandidate:
    rank: int
    raw_score: float
    normalized_score: float
    payload: dict[str, object]


def _qdrant_point_vectors(
    dense_vector: tuple[float, ...],
    document: Mapping[str, object],
) -> dict[str, object]:
    sparse = projection_sparse_vector(document)
    vectors: dict[str, object] = {"": list(dense_vector)}
    if sparse.indices:
        vectors[SPARSE_VECTOR_NAME] = sparse.to_qdrant()
    return vectors


def _qdrant_hybrid_response(
    *,
    backend_id: str,
    transport: QdrantTransport,
    settings: QdrantVectorSettings,
    snapshot: QdrantVectorSnapshot,
    intent: SearchIntent,
    scope: SearchScope,
    requirements: tuple[SearchRequirement, ...],
    dense_vector: tuple[float, ...],
    qdrant_filter: dict[str, object],
    pool_count: int,
    query_limit: int,
    query_text: str,
    started: float,
    timer: Callable[[], float],
) -> KnowledgeSearchResponse:
    expected_sparse = {
        "sparse_vector_name": SPARSE_VECTOR_NAME,
        "sparse_analyzer_version": SPARSE_ANALYZER_VERSION,
        "sparse_analyzer_fingerprint": SPARSE_ANALYZER_FINGERPRINT,
        "sparse_modifier": SPARSE_MODIFIER,
    }
    actual_sparse = {
        "sparse_vector_name": snapshot.sparse_vector_name,
        "sparse_analyzer_version": snapshot.sparse_analyzer_version,
        "sparse_analyzer_fingerprint": snapshot.sparse_analyzer_fingerprint,
        "sparse_modifier": snapshot.sparse_modifier,
    }
    if actual_sparse != expected_sparse:
        raise KnowledgeSearchError(
            "Qdrant snapshot does not contain the required sparse lexical contract",
            category="schema_mismatch",
            metadata={
                "expected": expected_sparse,
                "actual": actual_sparse,
                "rebuild_required": True,
            },
        )

    sparse_query = intent_sparse_vector(intent)
    if not sparse_query.indices:
        raise KnowledgeSearchError(
            "Qdrant hybrid retrieval requires at least one deterministic sparse query term",
            category="schema_mismatch",
        )
    alias = _repository_alias(settings, snapshot.repository)
    dense_points = _qdrant_query_points(
        transport.request(
            "POST",
            f"collections/{quote(alias, safe='')}/points/query",
            {
                "query": list(dense_vector),
                "filter": qdrant_filter,
                "limit": query_limit,
                "with_payload": True,
                "with_vector": False,
            },
        )
    )
    sparse_points = _qdrant_query_points(
        transport.request(
            "POST",
            f"collections/{quote(alias, safe='')}/points/query",
            {
                "query": sparse_query.to_qdrant(),
                "using": SPARSE_VECTOR_NAME,
                "filter": qdrant_filter,
                "limit": query_limit,
                "with_payload": True,
                "with_vector": False,
            },
        )
    )

    dense_by_id: dict[str, _QdrantHybridChannelCandidate] = {}
    for rank, point in enumerate(dense_points, start=1):
        payload = cast(dict[str, object], point["payload"])
        raw_score = _finite_float(point["score"], "Qdrant dense score")
        candidate_id = str(payload["id"])
        dense_by_id[candidate_id] = _QdrantHybridChannelCandidate(
            rank=rank,
            raw_score=raw_score,
            normalized_score=_normalize_cosine_score(raw_score),
            payload=payload,
        )

    eligible_sparse: list[tuple[int, dict[str, object], float, tuple[str, ...]]] = []
    for rank, point in enumerate(sparse_points, start=1):
        payload = cast(dict[str, object], point["payload"])
        overlap = matched_sparse_terms(intent, payload)
        if not overlap:
            continue
        raw_score = _finite_float(point["score"], "Qdrant sparse score")
        eligible_sparse.append((rank, payload, raw_score, overlap))
    sparse_max = max((max(0.0, item[2]) for item in eligible_sparse), default=0.0)
    sparse_by_id: dict[str, _QdrantHybridChannelCandidate] = {}
    sparse_terms_by_id: dict[str, tuple[str, ...]] = {}
    for rank, payload, raw_score, overlap in eligible_sparse:
        candidate_id = str(payload["id"])
        normalized = (
            0.0
            if sparse_max <= 0.0
            else max(0.0, min(1.0, raw_score / sparse_max))
        )
        sparse_by_id[candidate_id] = _QdrantHybridChannelCandidate(
            rank=rank,
            raw_score=raw_score,
            normalized_score=normalized,
            payload=payload,
        )
        sparse_terms_by_id[candidate_id] = overlap

    fusion_candidates: list[FusionCandidate] = []
    for candidate_id in sorted(set(dense_by_id) | set(sparse_by_id)):
        dense = dense_by_id.get(candidate_id)
        sparse = sparse_by_id.get(candidate_id)
        source_payload = (
            sparse.payload
            if sparse is not None
            else cast(_QdrantHybridChannelCandidate, dense).payload
        )
        fusion_candidates.append(
            FusionCandidate(
                candidate_id=candidate_id,
                source=str(source_payload.get("path", source_payload.get("source_ref", ""))),
                lexical=(
                    None
                    if sparse is None
                    else FusionChannelSignal(
                        rank=sparse.rank,
                        normalized_score=sparse.normalized_score,
                        raw_score=sparse.raw_score,
                    )
                ),
                dense=(
                    None
                    if dense is None
                    else FusionChannelSignal(
                        rank=dense.rank,
                        normalized_score=dense.normalized_score,
                        raw_score=dense.raw_score,
                    )
                ),
            )
        )
    fusion_input = FusionInput(
        candidates=tuple(fusion_candidates),
        max_results=scope.max_results,
    )
    fusion_result = FusionKernel().fuse(
        FusionRequest(
            input=fusion_input,
            strategy="rrf",
            parameters={"k": DEFAULT_RRF_K},
        )
    )
    controls = ValidatedProjectionV3Controls(
        projection_version=snapshot.projection_version,
        field_boosts=dict(DEFAULT_FIELD_BOOSTS),
        signal_type_boosts=dict(DEFAULT_SIGNAL_TYPE_BOOSTS),
        diagnostic_candidate_window=settings.diagnostic_candidate_window,
    )

    results: list[SearchResult] = []
    candidate_order: list[dict[str, object]] = []
    for fused in fusion_result.candidates:
        dense = dense_by_id.get(fused.candidate_id)
        sparse = sparse_by_id.get(fused.candidate_id)
        source_candidate = (
            sparse
            if sparse is not None
            else cast(_QdrantHybridChannelCandidate, dense)
        )
        payload = source_candidate.payload
        source_ref = str(payload.get("source_ref", ""))
        sparse_terms = sparse_terms_by_id.get(fused.candidate_id, ())
        candidate_order.append(
            {
                "id": fused.candidate_id,
                "source": str(payload.get("path", source_ref)),
                "fused_rank": fused.fused_rank,
                "sparse_rank": fused.lexical_rank,
                "lexical_rank": fused.lexical_rank,
                "dense_rank": fused.dense_rank,
                "rrf_score": fused.fused_score,
                "rrf_sparse_contribution": fused.lexical_contribution,
                "rrf_dense_contribution": fused.dense_contribution,
                "returned": fused.returned,
            }
        )
        if not fused.returned:
            continue

        if sparse is None:
            matched_terms: tuple[str, ...] = ()
            matched_signals = ()
            query_matches = ()
            alignment = (
                dense.normalized_score
                if dense is not None
                else fused.normalized_score
            )
        else:
            match = match_projection_record(intent, payload, controls)
            matched_terms = match.matched_terms
            matched_signals = match.matched_signals
            query_matches = query_match_evidence(
                match,
                source_ref=source_ref,
                provenance="qdrant_sparse_projection_v3_match",
            )
            alignment = match.alignment

        capabilities = _projected_capabilities(payload)
        reasons = tuple(
            [
                *([] if sparse is None else ["qdrant_sparse_lexical_similarity"]),
                *([] if dense is None else ["qdrant_dense_vector_similarity"]),
                "qdrant_hybrid_rrf",
            ]
        )
        results.append(
            SearchResult(
                id=fused.candidate_id,
                source=str(payload.get("path", source_ref)),
                source_ref=source_ref,
                knowledge_type=str(payload.get("knowledge_type", "unknown")),
                content=str(payload.get("content", "")),
                score=fused.normalized_score,
                query_alignment_score=alignment,
                capabilities=capabilities,
                capability_sources={
                    capability: "provider_classification" for capability in capabilities
                },
                matched_terms=matched_terms,
                matched_signals=matched_signals,
                reasons=reasons,
                line_start=_optional_int(payload.get("line_start")),
                line_end=_optional_int(payload.get("line_end")),
                revision=snapshot.revision,
                checksum=_optional_str(payload.get("checksum")),
                source_type=str(payload.get("source_type", "repository")),
                observations=_projection_observations(
                    payload,
                    source_ref=source_ref,
                    revision=snapshot.revision,
                ),
                relationships=_projection_relationships(payload),
                query_matches=query_matches,
                metadata={
                    "provider_relevance_score": fused.normalized_score,
                    "pre_cutoff_rank": fused.fused_rank,
                    "fused_rank": fused.fused_rank,
                    "sparse_rank": fused.lexical_rank,
                    "lexical_rank": fused.lexical_rank,
                    "dense_rank": fused.dense_rank,
                    "raw_qdrant_sparse_score": fused.lexical_raw_score,
                    "raw_qdrant_dense_score": fused.dense_raw_score,
                    "rrf_score": fused.fused_score,
                    "rrf_sparse_contribution": fused.lexical_contribution,
                    "rrf_dense_contribution": fused.dense_contribution,
                    "sparse_matched_terms": list(sparse_terms),
                    "embedding_provider": snapshot.embedding_provider,
                    "embedding_model": snapshot.embedding_model,
                    "vector_dimensions": snapshot.vector_dimensions,
                    "embedding_serializer_version": snapshot.serializer_version,
                    "embedding_serializer_mode": snapshot.serializer_mode.value,
                    "embedding_serializer_fingerprint": snapshot.serializer_fingerprint,
                    "projection_version": snapshot.projection_version,
                    "projection_fingerprint": snapshot.projection_fingerprint,
                    "vector_only": False,
                    "lexical_fallback": False,
                    "sparse_retrieval": sparse is not None,
                    "hybrid_fusion": True,
                    "reranker": False,
                },
            )
        )

    metadata: dict[str, object] = {
        "backend": backend_id,
        "repository": snapshot.repository,
        "snapshot_revision": snapshot.revision,
        "snapshot_status": snapshot.status,
        "projection_version": snapshot.projection_version,
        "projection_fingerprint": snapshot.projection_fingerprint,
        "embedding_provider": snapshot.embedding_provider,
        "embedding_model": snapshot.embedding_model,
        "vector_dimensions": snapshot.vector_dimensions,
        "embedding_serializer_version": snapshot.serializer_version,
        "embedding_serializer_mode": snapshot.serializer_mode.value,
        "embedding_serializer_fingerprint": snapshot.serializer_fingerprint,
        "retrieval_mode": "hybrid",
        "lexical_fallback": False,
        "sparse_retrieval": True,
        "hybrid_fusion": True,
        "fusion_strategy": "rrf",
        "rrf_k": DEFAULT_RRF_K,
        "fusion_parameters": dict(fusion_result.parameters),
        "fusion_normalization_identity": fusion_result.normalization_identity,
        "fusion_input_fingerprint": fusion_result.input_fingerprint,
        "fusion_output_fingerprint": fusion_result.output_fingerprint,
        "fusion_input": fusion_input.to_mapping(include_raw_scores=True),
        "sparse_vector_name": SPARSE_VECTOR_NAME,
        "sparse_modifier": SPARSE_MODIFIER,
        "sparse_analyzer_version": SPARSE_ANALYZER_VERSION,
        "sparse_analyzer_fingerprint": SPARSE_ANALYZER_FINGERPRINT,
        "sparse_query_terms": list(sparse_query.terms),
        "sparse_query_term_indices": [
            {"term": term, "index": index} for term, index in sparse_query.term_indices
        ],
        "dense_candidates_considered": len(dense_points),
        "sparse_candidates_considered": len(sparse_points),
        "sparse_candidates_grounded": len(sparse_by_id),
        "candidates_found": pool_count,
        "candidates_considered": len(fusion_result.candidates),
        "candidates_returned": len(results),
        "output_limit": scope.max_results,
        "output_truncated": any(not item.returned for item in fusion_result.candidates),
        "search_requirements": [item.to_mapping() for item in requirements],
        "query_embedding_text_sha256": hashlib.sha256(query_text.encode("utf-8")).hexdigest(),
        "score_normalization": "shared_rrf_rank_fusion",
        "normalized_score_distribution": _score_distribution([item.score for item in results]),
        "candidate_order_before_cutoff": candidate_order,
        "diagnostic_candidate_order": candidate_order,
        "diagnostic_candidate_window": (
            settings.diagnostic_candidate_window
            if settings.diagnostic_candidate_window is not None
            else "disabled"
        ),
        "reranker": False,
    }
    return KnowledgeSearchResponse(
        backend=backend_id,
        status="found" if results else "not_found",
        results=tuple(results),
        metadata=metadata,
        duration_ms=max(0, round((timer() - started) * 1_000)),
    )
'''
assert helper_anchor in text
text = text.replace(helper_anchor, helper + helper_anchor, 1)
path.write_text(text, encoding="utf-8")

retrieval_path = Path("src/agentsorch/knowledge/retrieval.py")
retrieval = retrieval_path.read_text(encoding="utf-8")
old_required = '''    else:\n        required.extend(("hybrid", "dense", "lexical"))\n'''
new_required = '''    else:\n        # Hybrid is its own acquisition capability. Its non-dense channel may be\n        # lexical/structured (Solr/OpenSearch) or native sparse lexical (Qdrant)\n        # without implying that standalone lexical mode is supported.\n        required.extend(("hybrid", "dense"))\n'''
assert old_required in retrieval
retrieval_path.write_text(retrieval.replace(old_required, new_required, 1), encoding="utf-8")

tests_path = Path("tests/test_knowledge_search.py")
tests = tests_path.read_text(encoding="utf-8")
old_caps = '''    assert QdrantVectorBackend.retrieval_capabilities.to_mapping() == {\n        "lexical": False,\n        "dense": True,\n        "hybrid": False,\n        "reranking": False,\n        "ltr": False,\n    }\n'''
new_caps = '''    assert QdrantVectorBackend.retrieval_capabilities.to_mapping() == {\n        "lexical": False,\n        "dense": True,\n        "hybrid": True,\n        "reranking": False,\n        "ltr": False,\n    }\n'''
assert old_caps in tests
tests = tests.replace(old_caps, new_caps, 1)
old_test = re.compile(
    r"\ndef test_qdrant_rejects_hybrid_capability_before_network_execution\([\s\S]*?\n\n\ndef test_invalid_hybrid_mode_fails_during_configuration_load"
)
replacement = '''\n\ndef test_qdrant_hybrid_does_not_claim_standalone_lexical_capability() -> None:\n    capabilities = QdrantVectorBackend.retrieval_capabilities\n\n    assert capabilities.lexical is False\n    assert capabilities.dense is True\n    assert capabilities.hybrid is True\n\n\n\ndef test_invalid_hybrid_mode_fails_during_configuration_load'''
tests, count = old_test.subn(replacement, tests, count=1)
assert count == 1
tests_path.write_text(tests, encoding="utf-8")

pyproject_path = Path("pyproject.toml")
pyproject = pyproject_path.read_text(encoding="utf-8")
marker = '  "solr_integration: requires the opt-in local Docker Solr service",\n'
assert marker in pyproject
pyproject = pyproject.replace(
    marker,
    marker + '  "qdrant_integration: requires the opt-in local Docker Qdrant service",\n',
    1,
)
pyproject_path.write_text(pyproject, encoding="utf-8")
