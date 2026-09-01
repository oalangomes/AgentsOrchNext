from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from pathlib import Path

import pytest

from agentsorch.context.resolution import (
    ContextProviderDefinition,
    ContextProviderResult,
    ContextQuery,
    ContextResolutionRequest,
    RepositorySourceReference,
)
from agentsorch.contracts import Demand
from agentsorch.knowledge.backends.local_semantic import LocalSemanticCodeProvider
from benchmarks.tools.local_semantic_benchmark import evaluate_local_semantic_retrieval
from agentsorch.knowledge.repository.safe_scan import SafeScanResult, scan_repository_text


def _request(
    root: Path,
    *,
    exact: tuple[str, ...] = (),
    semantic: tuple[str, ...] = (),
    hints: tuple[str, ...] = (),
    max_candidates: int = 10,
) -> ContextResolutionRequest:
    demand = Demand(id="demand-local", goal="local retrieval regression")
    return ContextResolutionRequest(
        demand=demand,
        workspace=root,
        revision="fixture-revision",
        query=ContextQuery(exact_terms=exact, semantic_terms=semantic, hints=hints),
        knowledge_types=(),
        max_candidates=max_candidates,
    )


def _definition(**overrides: object) -> ContextProviderDefinition:
    settings: dict[str, object] = {
        "file_patterns": ["*.md", "*.js", "*.py"],
        "exclude_dirs": [".git"],
        "max_files_scanned": 200,
        "max_file_bytes": 100_000,
        "max_total_bytes": 2_000_000,
        "max_matches": 10,
        "max_expanded_query_terms": 32,
        "context_lines": 0,
        "merge_adjacent_lines": 1,
        "default_knowledge_type": "code",
    }
    settings.update(overrides)
    return ContextProviderDefinition(
        id="local-semantic-code",
        adapter="local-semantic-code",
        capabilities=("discovery",),
        settings=settings,
    )


def _write(root: Path, relative: str, content: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _metadata_int(result: ContextProviderResult, key: str) -> int:
    value = result.metadata[key]
    assert isinstance(value, int)
    return value


def _write_benchmark_004_corpus(root: Path, *, noise_prefix: str) -> None:
    for index in range(12):
        _write(root, f".github/{noise_prefix}-{index:02d}.md", "history\n")
    _write(root, "README.md", "history\n" * 30)
    _write(
        root,
        "docs/medication-history.md",
        "Medication history documents authorization behavior.\n",
    )
    _write(
        root,
        "src/z-medication-service.js",
        "export function getMedicationHistory() { return []; }\n",
    )
    _write(
        root,
        "tests/z-getMedicationHistoryTest.js",
        "it('checks medication history authorization', () => {});\n",
    )


def test_exact_repository_source_resolution_is_case_insensitive_and_not_lexical_fallback(
    tmp_path: Path,
) -> None:
    canonical_path = "src/domain/services/OrderHistoryService.js"
    _write(
        tmp_path,
        canonical_path,
        "export function listOrders() { return []; }\n",
    )
    request = replace(
        _request(tmp_path, exact=("UnrelatedIdentifier",)),
        mode="repository_source",
        repository_sources=(
            RepositorySourceReference(
                repository="owner/repo",
                source_ref=canonical_path.casefold(),
                raw="../services/orderhistoryservice.js",
                origin_source_ref="src/domain/controllers/orderController.js",
                revision="fixture-revision",
            ),
        ),
    )

    result = LocalSemanticCodeProvider().resolve(_definition(), request)

    assert result.status == "success"
    assert len(result.candidates) == 1
    assert result.candidates[0].source == canonical_path
    assert result.candidates[0].metadata["repository_source_exact"] is True
    assert result.candidates[0].query_alignment_score == 0.0


def test_case_insensitive_exact_source_resolution_fails_closed_when_ambiguous(
    tmp_path: Path,
) -> None:
    for path in (
        "src/domain/services/OrderService.js",
        "src/domain/services/ORDERSERVICE.js",
    ):
        _write(tmp_path, path, "export function loadOrder() { return {}; }\n")
    request = replace(
        _request(tmp_path, exact=("UnrelatedIdentifier",)),
        mode="repository_source",
        repository_sources=(
            RepositorySourceReference(
                repository="owner/repo",
                source_ref="src/domain/services/orderservice.js",
                raw="../services/orderservice.js",
                origin_source_ref="src/domain/controllers/orderController.js",
                revision="fixture-revision",
            ),
        ),
    )

    result = LocalSemanticCodeProvider().resolve(_definition(), request)

    assert result.status == "not_found"
    assert result.candidates == ()


def test_corpus_wide_top_k_finds_late_best_match_and_ignores_scan_order(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for index in range(15):
        _write(tmp_path, f"a-noise-{index:02d}.md", "history\n")
    _write(tmp_path, "m-governance.md", "history\nhistory\nhistory\n")
    _write(
        tmp_path,
        "z-important.js",
        "export function getMedicationHistory() { return []; }\n",
    )
    provider = LocalSemanticCodeProvider()
    request = _request(
        tmp_path,
        exact=("get_medication_history",),
        semantic=("medication history", "history"),
        max_candidates=3,
    )
    definition = _definition(max_matches=3)

    first = provider.resolve(definition, request)

    assert first.candidates[0].source == "z-important.js"
    assert len(first.candidates) == 3
    assert _metadata_int(first, "raw_matches") > 3
    assert first.metadata["files_evaluated"] == 17
    safe_scan = first.metadata["safe_scan"]
    assert isinstance(safe_scan, dict)
    assert first.metadata["files_evaluated"] == safe_scan["files_read"]
    assert first.metadata["output_truncated"] is True

    def reversed_scan(
        workspace: Path,
        *,
        include_patterns: Iterable[str],
        exclude_patterns: Iterable[str],
        max_files: int,
        max_file_bytes: int,
        max_total_bytes: int,
    ) -> SafeScanResult:
        scan = scan_repository_text(
            workspace,
            include_patterns=include_patterns,
            exclude_patterns=exclude_patterns,
            max_files=max_files,
            max_file_bytes=max_file_bytes,
            max_total_bytes=max_total_bytes,
        )
        return replace(scan, sources=tuple(reversed(scan.sources)))

    monkeypatch.setattr("agentsorch.knowledge.backends.local_semantic.scan_repository_text", reversed_scan)
    second = provider.resolve(definition, request)

    assert [(item.source, item.line_start, item.score, item.id) for item in second.candidates] == [
        (item.source, item.line_start, item.score, item.id) for item in first.candidates
    ]


def test_overlapping_evidence_is_consolidated_without_joining_distant_regions(
    tmp_path: Path,
) -> None:
    _write(
        tmp_path,
        "regions.md",
        "header\nmedication\nhistory\nmedication history\nfooter\n"
        "filler\nfiller\nfiller\nhistory\n",
    )
    result = LocalSemanticCodeProvider().resolve(
        _definition(context_lines=1),
        _request(
            tmp_path,
            semantic=("medication history", "medication", "history"),
        ),
    )

    assert len(result.candidates) == 2
    first, distant = result.candidates
    assert (first.line_start, first.line_end) == (1, 5)
    assert (distant.line_start, distant.line_end) == (8, 9)
    assert set(first.query_terms) == {"medication history", "medication", "history"}
    assert first.revision == "fixture-revision"
    assert first.checksum and first.checksum.startswith("sha256:")
    assert first.metadata["matched_lines"] == [2, 3, 4]
    assert first.metadata["line_ranges"] == [[1, 3], [2, 4], [3, 5]]
    assert result.metadata["raw_matches"] == 4
    assert result.metadata["consolidated_candidates"] == 2
    assert result.metadata["overlap_merges"] == 2


def test_identical_distant_regions_are_deduplicated_with_provenance(tmp_path: Path) -> None:
    _write(tmp_path, "duplicates.md", "history\nfiller\nhistory\n")
    result = LocalSemanticCodeProvider().resolve(
        _definition(merge_adjacent_lines=0),
        _request(tmp_path, semantic=("history",)),
    )

    assert len(result.candidates) == 1
    assert result.candidates[0].metadata["line_ranges"] == [[1, 1], [3, 3]]
    assert result.metadata["raw_matches"] == 2
    assert result.metadata["duplicate_drops"] == 1


def test_structured_query_types_remain_distinct_and_hints_are_not_lexical_or(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "exact.py", "NeedleIdentifier = 1\n")
    _write(tmp_path, "semantic.md", "A useful concept belongs here.\n")
    _write(tmp_path, "hint-only.md", "owner/repository owner/repository\n")
    result = LocalSemanticCodeProvider().resolve(
        _definition(),
        _request(
            tmp_path,
            exact=("NeedleIdentifier",),
            semantic=("useful concept",),
            hints=("owner/repository",),
        ),
    )

    by_source = {item.source: item for item in result.candidates}
    assert set(by_source) == {"exact.py", "semantic.md"}
    assert "exact_identifier:NeedleIdentifier" in by_source["exact.py"].selection_reasons
    assert "semantic_phrase:useful concept" in by_source["semantic.md"].selection_reasons
    typed_terms = by_source["exact.py"].metadata["matched_terms_by_type"]
    assert isinstance(typed_terms, dict)
    assert typed_terms["exact"] == ["NeedleIdentifier"]
    assert result.metadata["exact_terms_used"] == ["NeedleIdentifier"]
    assert result.metadata["semantic_terms_used"] == ["useful concept"]
    assert result.metadata["hints_considered"] == ["owner/repository"]


def test_typed_scoring_prefers_symbol_then_filename_phrase_and_single_word(
    tmp_path: Path,
) -> None:
    _write(tmp_path, "a-single.md", "history\nhistory\nhistory\n")
    _write(tmp_path, "b-concept.md", "This explains medication history.\n")
    _write(tmp_path, "MedicationHistoryGuide.md", "overview\n")
    _write(
        tmp_path,
        "z-symbol.js",
        "function getMedicationHistory() { return []; }\n",
    )
    result = LocalSemanticCodeProvider().resolve(
        _definition(max_matches=20),
        _request(
            tmp_path,
            exact=("get_medication_history",),
            semantic=("medication history", "history"),
            max_candidates=20,
        ),
    )

    best_by_source: dict[str, float] = {}
    for candidate in result.candidates:
        best_by_source[candidate.source] = max(
            best_by_source.get(candidate.source, 0.0), candidate.score
        )
    ordered_sources = sorted(
        best_by_source,
        key=lambda source: (-best_by_source[source], source.casefold()),
    )
    assert ordered_sources == [
        "z-symbol.js",
        "MedicationHistoryGuide.md",
        "b-concept.md",
        "a-single.md",
    ]
    assert best_by_source["z-symbol.js"] > best_by_source["a-single.md"]
    symbol = next(item for item in result.candidates if item.source == "z-symbol.js")
    assert "symbol:get_medication_history" in symbol.selection_reasons
    assert (
        "filename:medication history"
        in next(
            item for item in result.candidates if item.source == "MedicationHistoryGuide.md"
        ).selection_reasons
    )


def test_benchmark_004_shape_keeps_relevant_code_docs_and_tests_above_noise(
    tmp_path: Path,
) -> None:
    _write_benchmark_004_corpus(tmp_path, noise_prefix="a-process")
    result = LocalSemanticCodeProvider().resolve(
        _definition(max_matches=5, context_lines=1),
        _request(
            tmp_path,
            exact=("get_medication_history",),
            semantic=("medication history", "authorization", "history"),
            max_candidates=5,
        ),
    )

    sources = [item.source for item in result.candidates]
    assert "src/z-medication-service.js" in sources
    assert "tests/z-getMedicationHistoryTest.js" in sources
    assert "docs/medication-history.md" in sources
    assert set(sources[:3]) == {
        "src/z-medication-service.js",
        "tests/z-getMedicationHistoryTest.js",
        "docs/medication-history.md",
    }
    assert sum(item.source == "README.md" for item in result.candidates) <= 1
    assert result.metadata["files_evaluated"] == 16
    assert _metadata_int(result, "raw_matches") > _metadata_int(result, "consolidated_candidates")
    assert result.metadata["candidates_returned"] == 5
    metrics = evaluate_local_semantic_retrieval(
        result,
        relevant_sources={
            "src/z-medication-service.js",
            "tests/z-getMedicationHistoryTest.js",
            "docs/medication-history.md",
        },
    )
    assert metrics.recall_at_10 == 1.0
    assert metrics.precision_at_20 == 0.15
    assert metrics.first_relevant_rank == 1
    assert metrics.raw_matches == result.metadata["raw_matches"]
    assert metrics.consolidated_candidates == result.metadata["consolidated_candidates"]
    assert metrics.files_evaluated == 16


def test_benchmark_relevant_order_is_invariant_to_irrelevant_file_renames(
    tmp_path: Path,
) -> None:
    first_root = tmp_path / "first"
    renamed_root = tmp_path / "renamed"
    _write_benchmark_004_corpus(first_root, noise_prefix="a-process")
    _write_benchmark_004_corpus(renamed_root, noise_prefix="x-renamed-noise")
    definition = _definition(max_matches=5, context_lines=1)
    provider = LocalSemanticCodeProvider()
    first = provider.resolve(
        definition,
        _request(
            first_root,
            exact=("get_medication_history",),
            semantic=("medication history", "authorization", "history"),
            max_candidates=5,
        ),
    )
    renamed = provider.resolve(
        definition,
        _request(
            renamed_root,
            exact=("get_medication_history",),
            semantic=("medication history", "authorization", "history"),
            max_candidates=5,
        ),
    )
    relevant_sources = {
        "src/z-medication-service.js",
        "tests/z-getMedicationHistoryTest.js",
        "docs/medication-history.md",
    }

    def relevant_order(result: ContextProviderResult) -> list[tuple[str, float]]:
        return [
            (candidate.source, candidate.score)
            for candidate in result.candidates
            if candidate.source in relevant_sources
        ]

    assert relevant_order(renamed) == relevant_order(first)
