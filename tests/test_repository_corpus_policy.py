from __future__ import annotations

import json
from pathlib import Path

import pytest

from agentsorch.knowledge.backends.solr import SOLR_PROJECTION_VERSION, SolrDocumentMapper
from agentsorch.knowledge.repository.index_contract import (
    INDEXING_CONTRACT_VERSION,
    indexing_contract_fingerprint,
)
from agentsorch.knowledge.repository.index_policy import (
    INDEXING_POLICY_PATH,
    RepositoryIndexPolicyError,
    load_repository_index_policy,
)
from agentsorch.knowledge.repository.indexing import RepositoryIndexer
from agentsorch.knowledge.repository.structure import default_structural_symbol_extractors


def _write_policy(workspace: Path, content: str) -> None:
    path = workspace / INDEXING_POLICY_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content.strip() + "\n", encoding="utf-8")


def _index(workspace: Path):  # type: ignore[no-untyped-def]
    policy = load_repository_index_policy(workspace)
    indexer = RepositoryIndexer(
        policy.config_for(
            repository="example/repo",
            branch="main",
            revision="rev-a",
        ),
        symbol_extractors=policy.select_extractors(default_structural_symbol_extractors()),
        clock=lambda: "2026-08-23T12:00:00+00:00",
        timer=lambda: 1.0,
    )
    return policy, indexer, indexer.index(workspace)


def test_missing_policy_does_not_guess_purpose_or_origin(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src/app.py").write_text("def run():\n    return True\n", encoding="utf-8")
    (tmp_path / "README.md").write_text("# Docs\n", encoding="utf-8")

    _, _, result = _index(tmp_path)

    assert {item.corpus_purpose for item in result.documents} == {"unknown"}
    assert {item.source_origin for item in result.documents} == {"unknown"}


def test_repository_policy_assigns_purpose_and_origin_by_path(tmp_path: Path) -> None:
    _write_policy(
        tmp_path,
        """
version: 1
corpus:
  default_purpose: mixed
  default_origin: authored
  purpose:
    - pattern: "src/**"
      value: source-code
    - pattern: "docs/**"
      value: engineering-docs
  origin:
    - pattern: "docs/runtime/**"
      value: runtime
    - pattern: "docs/generated-reference.md"
      value: generated
""",
    )
    for relative, content in {
        "src/app.py": "def run():\n    return True\n",
        "docs/architecture.md": "# Architecture\n",
        "docs/runtime/run.md": "# Runtime report\n",
        "docs/generated-reference.md": "# Generated reference\n",
        "README.md": "# Product\n",
    }.items():
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    policy, _, result = _index(tmp_path)
    by_path: dict[str, tuple[str, str]] = {}
    for document in result.documents:
        by_path.setdefault(document.path, (document.corpus_purpose, document.source_origin))

    assert by_path["src/app.py"] == ("source-code", "authored")
    assert by_path["docs/architecture.md"] == ("engineering-docs", "authored")
    assert by_path["docs/runtime/run.md"] == ("engineering-docs", "runtime")
    assert by_path["docs/generated-reference.md"] == ("engineering-docs", "generated")
    assert by_path["README.md"] == ("mixed", "authored")
    assert policy.to_mapping()["corpus"] == {
        "default_purpose": "mixed",
        "default_origin": "authored",
        "purpose": [
            {"pattern": "src/**", "value": "source-code"},
            {"pattern": "docs/**", "value": "engineering-docs"},
        ],
        "origin": [
            {"pattern": "docs/runtime/**", "value": "runtime"},
            {"pattern": "docs/generated-reference.md", "value": "generated"},
        ],
    }


def test_generated_origin_is_metadata_not_automatic_exclusion(tmp_path: Path) -> None:
    _write_policy(
        tmp_path,
        """
version: 1
corpus:
  origin:
    - pattern: "docs/reference.md"
      value: generated
""",
    )
    target = tmp_path / "docs/reference.md"
    target.parent.mkdir(parents=True)
    target.write_text("# Generated API reference\n", encoding="utf-8")

    _, _, result = _index(tmp_path)

    documents = [item for item in result.documents if item.path == "docs/reference.md"]
    assert documents
    assert {item.source_origin for item in documents} == {"generated"}


def test_selection_exclusion_remains_independent_from_origin(tmp_path: Path) -> None:
    _write_policy(
        tmp_path,
        """
version: 1
selection:
  exclude:
    - "docs/runtime/**"
corpus:
  origin:
    - pattern: "docs/runtime/**"
      value: runtime
""",
    )
    target = tmp_path / "docs/runtime/run.md"
    target.parent.mkdir(parents=True)
    target.write_text("# Runtime\n", encoding="utf-8")

    _, _, result = _index(tmp_path)

    assert not [item for item in result.documents if item.path == "docs/runtime/run.md"]
    assert result.telemetry.skip_reasons["excluded"] == 1


def test_invalid_corpus_policy_values_fail_closed(tmp_path: Path) -> None:
    _write_policy(
        tmp_path,
        """
version: 1
corpus:
  default_purpose: definitely-truth
""",
    )
    with pytest.raises(RepositoryIndexPolicyError, match="corpus.default_purpose"):
        load_repository_index_policy(tmp_path)

    _write_policy(
        tmp_path,
        """
version: 1
corpus:
  origin:
    - pattern: "docs/**"
      value: hallucinated
""",
    )
    with pytest.raises(RepositoryIndexPolicyError, match="corpus.origin"):
        load_repository_index_policy(tmp_path)


def test_corpus_policy_changes_indexing_fingerprint(tmp_path: Path) -> None:
    _, baseline_indexer, _ = _index(tmp_path)
    baseline = indexing_contract_fingerprint(baseline_indexer)

    _write_policy(
        tmp_path,
        """
version: 1
corpus:
  default_purpose: engineering-docs
  default_origin: authored
""",
    )
    _, configured_indexer, _ = _index(tmp_path)

    assert indexing_contract_fingerprint(configured_indexer) != baseline


def test_solr_canonical_payload_round_trip_and_legacy_defaults(tmp_path: Path) -> None:
    _write_policy(
        tmp_path,
        """
version: 1
corpus:
  default_purpose: engineering-docs
  default_origin: authored
""",
    )
    (tmp_path / "README.md").write_text("# Docs\n", encoding="utf-8")
    _, _, result = _index(tmp_path)
    document = result.documents[0]
    mapper = SolrDocumentMapper(SOLR_PROJECTION_VERSION)

    record = mapper.to_solr(document)
    restored = mapper.from_solr(record)
    assert restored.corpus_purpose == "engineering-docs"
    assert restored.source_origin == "authored"

    legacy = dict(record)
    payload = json.loads(str(legacy["canonical_payload"]))
    payload.pop("corpus_purpose", None)
    payload.pop("source_origin", None)
    legacy["canonical_payload"] = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    restored_legacy = mapper.from_solr(legacy)
    assert restored_legacy.corpus_purpose == "unknown"
    assert restored_legacy.source_origin == "unknown"
    assert INDEXING_CONTRACT_VERSION == "13"
    assert SOLR_PROJECTION_VERSION == "2"
