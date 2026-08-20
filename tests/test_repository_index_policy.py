from __future__ import annotations

from pathlib import Path

import pytest

from agentsorch.knowledge.repository.index_contract import indexing_contract_fingerprint
from agentsorch.knowledge.repository.index_policy import (
    INDEXING_POLICY_PATH,
    RepositoryIndexPolicyError,
    load_repository_index_policy,
)
from agentsorch.knowledge.repository.indexing import RepositoryIndexConfig, RepositoryIndexer
from agentsorch.knowledge.repository.structure import default_structural_symbol_extractors


def _write_policy(workspace: Path, content: str) -> Path:
    path = workspace / INDEXING_POLICY_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _indexer_for_policy(workspace: Path) -> RepositoryIndexer:
    policy = load_repository_index_policy(workspace)
    return RepositoryIndexer(
        policy.config_for(
            repository="example/repo",
            branch="main",
            revision="rev-a",
        ),
        symbol_extractors=policy.select_extractors(
            default_structural_symbol_extractors()
        ),
        clock=lambda: "2026-08-19T00:00:00+00:00",
        timer=lambda: 1.0,
    )


def test_missing_policy_preserves_canonical_defaults_and_fingerprint(tmp_path: Path) -> None:
    policy = load_repository_index_policy(tmp_path)
    defaults = default_structural_symbol_extractors()

    assert policy.source is None
    assert policy.config == RepositoryIndexConfig()
    assert policy.select_extractors(defaults).keys() == defaults.keys()

    baseline = RepositoryIndexer(
        RepositoryIndexConfig(
            repository="example/repo",
            branch="main",
            revision="rev-a",
        ),
        symbol_extractors=default_structural_symbol_extractors(),
    )
    configured = _indexer_for_policy(tmp_path)

    assert indexing_contract_fingerprint(configured) == indexing_contract_fingerprint(
        baseline
    )


def test_policy_applies_selection_limits_chunking_rules_and_extractors(
    tmp_path: Path,
) -> None:
    path = _write_policy(
        tmp_path,
        """
version: 1
selection:
  include:
    - "*.graphql"
  exclude:
    - "fixtures"
limits:
  max_files: 250
  max_file_bytes: 500000
  max_total_bytes: 8000000
chunking:
  max_lines: 80
  overlap_lines: 10
classification:
  rules:
    - pattern: "api/**"
      knowledge_type: "contract"
technical_roles:
  rules:
    - token: "UseCase"
      role: "use_case"
extractors:
  enabled:
    - javascript
    - typescript
""".strip()
        + "\n",
    )

    policy = load_repository_index_policy(tmp_path)
    config = policy.config

    assert policy.source == path
    assert "*.graphql" in config.include_patterns
    assert "fixtures" in config.exclude_patterns
    assert ".git" in config.exclude_patterns
    assert ".agentsorch" in config.exclude_patterns
    assert config.max_files == 250
    assert config.max_file_bytes == 500_000
    assert config.max_total_bytes == 8_000_000
    assert config.max_chunk_lines == 80
    assert config.chunk_overlap_lines == 10
    assert config.classification_rules[0].pattern == "api/**"
    assert config.classification_rules[0].knowledge_type == "contract"
    assert config.technical_role_rules[0].token == "UseCase"
    assert config.technical_role_rules[0].role == "use_case"
    assert tuple(
        policy.select_extractors(default_structural_symbol_extractors())
    ) == ("javascript", "typescript")


def test_policy_can_replace_default_includes_and_rule_sets(tmp_path: Path) -> None:
    _write_policy(
        tmp_path,
        """
version: 1
selection:
  replace_default_includes: true
  include:
    - "*.graphql"
classification:
  replace_defaults: true
  rules:
    - pattern: "schema/**"
      knowledge_type: "contract"
technical_roles:
  replace_defaults: true
  rules:
    - token: "Resolver"
      role: "resolver"
""".strip()
        + "\n",
    )

    config = load_repository_index_policy(tmp_path).config

    assert config.include_patterns == ("*.graphql",)
    assert tuple(
        (item.pattern, item.knowledge_type) for item in config.classification_rules
    ) == (("schema/**", "contract"),)
    assert tuple(
        (item.token, item.role) for item in config.technical_role_rules
    ) == (("Resolver", "resolver"),)
    assert ".git" in config.exclude_patterns


def test_repository_policy_rules_affect_real_canonical_documents(tmp_path: Path) -> None:
    _write_policy(
        tmp_path,
        """
version: 1
classification:
  rules:
    - pattern: "api/**"
      knowledge_type: "contract"
technical_roles:
  rules:
    - token: "UseCase"
      role: "use_case"
""".strip()
        + "\n",
    )
    source = tmp_path / "api/CheckoutUseCase.js"
    source.parent.mkdir(parents=True)
    source.write_text(
        "export const CheckoutUseCase = async (input) => input;\n",
        encoding="utf-8",
    )

    result = _indexer_for_policy(tmp_path).index(tmp_path)
    documents = [item for item in result.documents if item.path == "api/CheckoutUseCase.js"]

    assert documents
    assert {item.knowledge_type for item in documents} == {"contract"}
    assert {item.technical_role for item in documents} == {"use_case"}


def test_policy_changes_are_part_of_indexing_contract_fingerprint(tmp_path: Path) -> None:
    baseline = indexing_contract_fingerprint(_indexer_for_policy(tmp_path))

    _write_policy(
        tmp_path,
        """
version: 1
chunking:
  max_lines: 80
extractors:
  enabled:
    - javascript
    - typescript
""".strip()
        + "\n",
    )

    changed = indexing_contract_fingerprint(_indexer_for_policy(tmp_path))

    assert changed != baseline


def test_invalid_policy_fails_closed(tmp_path: Path) -> None:
    _write_policy(
        tmp_path,
        """
version: 1
chunking:
  max_lines: 20
  overlap_lines: 20
""".strip()
        + "\n",
    )

    with pytest.raises(
        RepositoryIndexPolicyError,
        match="chunk_overlap_lines",
    ):
        load_repository_index_policy(tmp_path)

    _write_policy(
        tmp_path,
        """
version: 1
classification:
  rules:
    - pattern: "api/**"
      knowlege_type: "contract"
""".strip()
        + "\n",
    )

    with pytest.raises(RepositoryIndexPolicyError, match="unsupported"):
        load_repository_index_policy(tmp_path)


def test_policy_rejects_unsupported_versions_and_extractors(tmp_path: Path) -> None:
    _write_policy(tmp_path, "version: 99\n")
    with pytest.raises(RepositoryIndexPolicyError, match="unsupported indexing policy version"):
        load_repository_index_policy(tmp_path)

    _write_policy(
        tmp_path,
        """
version: 1
extractors:
  enabled:
    - javascript
    - brainfuck
""".strip()
        + "\n",
    )
    policy = load_repository_index_policy(tmp_path)

    with pytest.raises(RepositoryIndexPolicyError, match="brainfuck"):
        policy.select_extractors(default_structural_symbol_extractors())
