from __future__ import annotations

from pathlib import Path

import pytest

from agentsorch.knowledge.repository.document_policy import (
    DEFAULT_DOCUMENT_FORMATS,
    DEFAULT_DOCUMENT_INCLUDE_PATTERNS,
    RepositoryDocumentPolicyError,
    load_repository_document_index_policy,
)
from agentsorch.knowledge.repository.index_policy import RepositoryIndexPolicyError


def test_document_policy_defaults_are_explicit_opt_in_and_separate(tmp_path: Path) -> None:
    policy = load_repository_document_index_policy(tmp_path)

    assert policy.enabled is False
    assert policy.include_patterns == DEFAULT_DOCUMENT_INCLUDE_PATTERNS
    assert policy.formats == DEFAULT_DOCUMENT_FORMATS
    assert policy.source is None


def test_document_policy_can_restrict_format_patterns_and_limits(tmp_path: Path) -> None:
    policy_path = tmp_path / ".agentsorch" / "document-indexing.yaml"
    policy_path.parent.mkdir(parents=True)
    policy_path.write_text(
        """version: 1
enabled: true
replace_default_includes: true
include:
  - docs/**/*.xlsx
formats:
  - xlsx
limits:
  max_files: 12
  max_file_bytes: 4000000
  max_total_bytes: 8000000
""",
        encoding="utf-8",
    )

    policy = load_repository_document_index_policy(tmp_path)

    assert policy.enabled is True
    assert policy.include_patterns == ("docs/**/*.xlsx",)
    assert policy.formats == ("xlsx",)
    assert policy.max_files == 12
    assert policy.max_file_bytes == 4_000_000
    assert policy.max_total_bytes == 8_000_000
    assert policy.source == policy_path


def test_document_policy_can_disable_document_ingestion(tmp_path: Path) -> None:
    policy_path = tmp_path / ".agentsorch" / "document-indexing.yaml"
    policy_path.parent.mkdir(parents=True)
    policy_path.write_text(
        """version: 1
enabled: false
replace_default_includes: true
include: []
formats: []
""",
        encoding="utf-8",
    )

    policy = load_repository_document_index_policy(tmp_path)

    assert policy.enabled is False
    assert policy.include_patterns == ()
    assert policy.formats == ()


def test_document_policy_rejects_unknown_formats(tmp_path: Path) -> None:
    policy_path = tmp_path / ".agentsorch" / "document-indexing.yaml"
    policy_path.parent.mkdir(parents=True)
    policy_path.write_text(
        "version: 1\nformats:\n  - docx\n",
        encoding="utf-8",
    )

    with pytest.raises(
        RepositoryDocumentPolicyError,
        match="unknown repository document format",
    ):
        load_repository_document_index_policy(tmp_path)


def test_document_policy_error_is_a_repository_index_policy_error() -> None:
    assert issubclass(RepositoryDocumentPolicyError, RepositoryIndexPolicyError)
