from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from agentsorch.knowledge.backends.solr import SOLR_PROJECTION_VERSION, SolrSettings
from agentsorch.knowledge.repository.corpus_diagnostics import analyze_corpus_duplication
from agentsorch.knowledge.repository.corpus_policy import (
    CorpusPurposeRule,
    SourceOriginRule,
)
from agentsorch.knowledge.repository.incremental import GitDeltaPlan
from agentsorch.knowledge.repository.index_contract import (
    INDEXING_CONTRACT_VERSION,
    IndexContractSolrIndexStore,
    IndexContractSolrSnapshot,
)
from agentsorch.knowledge.repository.index_operations import (
    inspect_repository_index,
    prepare_repository_index_runtime,
)
from agentsorch.knowledge.repository.indexing import RepositoryIndexConfig, RepositoryIndexer
from agentsorch.knowledge.repository.structure import default_structural_symbol_extractors


def _indexer(**overrides: object) -> RepositoryIndexer:
    values: dict[str, object] = {
        "repository": "acme/diagnostics",
        "branch": "main",
        "revision": "diagnostics-a",
        "default_corpus_purpose": "source-code",
        "default_source_origin": "authored",
        "corpus_purpose_rules": (
            CorpusPurposeRule("docs/**", "engineering-docs"),
        ),
        "source_origin_rules": (
            SourceOriginRule("mirror/**", "mirrored"),
            SourceOriginRule("runtime/**", "runtime"),
            SourceOriginRule("generated-docs/**", "generated"),
        ),
    }
    values.update(overrides)
    return RepositoryIndexer(
        RepositoryIndexConfig(**values),  # type: ignore[arg-type]
        symbol_extractors=default_structural_symbol_extractors(),
        clock=lambda: "2026-08-23T15:00:00-03:00",
        timer=lambda: 1.0,
    )


def test_diagnostics_detect_exact_source_duplicates_across_origins(tmp_path: Path) -> None:
    source = "export const checkout = () => true;\n"
    (tmp_path / "src").mkdir()
    (tmp_path / "mirror").mkdir()
    (tmp_path / "src/service.js").write_text(source, encoding="utf-8")
    (tmp_path / "mirror/service.js").write_text(source, encoding="utf-8")

    result = _indexer().index(tmp_path)
    diagnostics = analyze_corpus_duplication(result.documents)

    assert diagnostics.sources_observed == 2
    assert diagnostics.duplicate_group_count == 1
    assert diagnostics.duplicate_source_files == 2
    assert diagnostics.redundant_source_files == 1
    assert diagnostics.redundant_source_bytes == len(source.encode("utf-8"))
    assert diagnostics.cross_origin_duplicate_group_count == 1
    assert diagnostics.sources_by_origin == {"authored": 1, "mirrored": 1}
    assert diagnostics.indexed_mirrored_sources == 1
    assert diagnostics.duplicate_groups[0].paths == (
        "mirror/service.js",
        "src/service.js",
    )
    assert diagnostics.duplicate_groups[0].source_origins == ("authored", "mirrored")


def test_multiple_chunks_from_one_source_are_not_duplicate_sources(tmp_path: Path) -> None:
    content = "".join(f"value_{index} = {index}\n" for index in range(400))
    (tmp_path / "large.py").write_text(content, encoding="utf-8")

    result = _indexer(max_chunk_lines=40, chunk_overlap_lines=5).index(tmp_path)
    diagnostics = analyze_corpus_duplication(result.documents)

    assert len(result.documents) > 1
    assert diagnostics.sources_observed == 1
    assert diagnostics.duplicate_group_count == 0
    assert diagnostics.redundant_source_files == 0


def test_diagnostics_keep_generated_runtime_and_path_signals_observational(
    tmp_path: Path,
) -> None:
    for directory in ("generated-docs", "runtime", "cache", "c4Gen_extracted"):
        (tmp_path / directory).mkdir()
    (tmp_path / "generated-docs/api.md").write_text("# API\n", encoding="utf-8")
    (tmp_path / "runtime/report.md").write_text("# Run\n", encoding="utf-8")
    (tmp_path / "cache/state.json").write_text('{"ok": true}\n', encoding="utf-8")
    (tmp_path / "c4Gen_extracted/model.md").write_text("# Extracted\n", encoding="utf-8")

    result = _indexer().index(tmp_path)
    diagnostics = analyze_corpus_duplication(result.documents)

    assert diagnostics.indexed_generated_sources == 1
    assert diagnostics.indexed_runtime_sources == 1
    assert diagnostics.path_signal_counts == {
        "cache_like": 1,
        "extracted_like": 1,
        "generated_like": 1,
        "runtime_like": 1,
    }
    assert diagnostics.path_signal_samples["cache_like"] == ("cache/state.json",)
    assert diagnostics.path_signal_samples["extracted_like"] == (
        "c4Gen_extracted/model.md",
    )
    # Diagnostics do not exclude or mutate these files.
    indexed_paths = {item.path for item in result.documents}
    assert {
        "generated-docs/api.md",
        "runtime/report.md",
        "cache/state.json",
        "c4Gen_extracted/model.md",
    } <= indexed_paths


def test_same_filename_with_different_content_is_not_a_duplicate(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    (tmp_path / "a/config.json").write_text('{"value": 1}\n', encoding="utf-8")
    (tmp_path / "b/config.json").write_text('{"value": 2}\n', encoding="utf-8")

    result = _indexer().index(tmp_path)
    diagnostics = analyze_corpus_duplication(result.documents)

    assert diagnostics.sources_observed == 2
    assert diagnostics.duplicate_group_count == 0


class _NoWriteTransport:
    def get(
        self,
        path: str,
        params: Mapping[str, object] | None = None,
    ) -> dict[str, object]:
        raise AssertionError(f"unexpected Solr GET {path} {params}")

    def post(
        self,
        path: str,
        payload: object,
        params: Mapping[str, object] | None = None,
    ) -> dict[str, object]:
        raise AssertionError(f"unexpected Solr write {path} {params} {payload}")


class _FixtureStore(IndexContractSolrIndexStore):
    def __init__(
        self,
        snapshot: IndexContractSolrSnapshot,
        documents: tuple[object, ...],
    ) -> None:
        super().__init__(_NoWriteTransport(), SolrSettings())
        self.snapshot_fixture = snapshot
        self.documents_fixture = documents

    def load_snapshot(self, repository: str) -> IndexContractSolrSnapshot:
        assert repository == self.snapshot_fixture.repository
        return self.snapshot_fixture

    def load_documents(self, repository: str) -> tuple[object, ...]:
        assert repository == self.snapshot_fixture.repository
        return self.documents_fixture


class _CleanDetector:
    def plan(
        self,
        workspace: Path,
        *,
        previous_revision: str | None,
        current_revision: str | None,
    ) -> GitDeltaPlan:
        del workspace
        return GitDeltaPlan(
            mode="git-delta",
            base_revision=previous_revision,
            current_revision=current_revision,
        )


def test_inspect_exposes_purpose_origin_and_duplication_without_contract_bump(
    tmp_path: Path,
) -> None:
    policy = tmp_path / ".agentsorch/indexing.yaml"
    policy.parent.mkdir(parents=True)
    policy.write_text(
        """
version: 1
corpus:
  default_purpose: source-code
  default_origin: authored
  origin:
    - pattern: "mirror/**"
      value: mirrored
""".strip()
        + "\n",
        encoding="utf-8",
    )
    (tmp_path / "src").mkdir()
    (tmp_path / "mirror").mkdir()
    source = "export const checkout = () => true;\n"
    (tmp_path / "src/service.js").write_text(source, encoding="utf-8")
    (tmp_path / "mirror/service.js").write_text(source, encoding="utf-8")

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/diagnostics",
        branch="main",
        revision="diagnostics-a",
    )
    documents = runtime.indexer.index(tmp_path).documents
    snapshot = IndexContractSolrSnapshot(
        repository="acme/diagnostics",
        branch="main",
        revision="diagnostics-a",
        corpus_checksum="fixture",
        document_count=len(documents),
        projection_version=SOLR_PROJECTION_VERSION,
        indexed_at="2026-08-23T15:00:00-03:00",
        indexing_fingerprint=runtime.fingerprint,
    )
    store = _FixtureStore(snapshot, documents)

    payload = inspect_repository_index(
        store,
        runtime,
        detector=_CleanDetector(),  # type: ignore[arg-type]
    )
    persisted = payload["documents"]
    assert isinstance(persisted, dict)
    assert persisted["corpus_purposes"] == {"source-code": len(documents)}
    assert persisted["source_origins"]
    diagnostics = persisted["corpus_diagnostics"]
    assert isinstance(diagnostics, dict)
    assert diagnostics["sources_observed"] == 2
    assert diagnostics["duplicate_group_count"] == 1
    assert diagnostics["cross_origin_duplicate_group_count"] == 1
    assert INDEXING_CONTRACT_VERSION == "13"
    assert SOLR_PROJECTION_VERSION == "2"
