from __future__ import annotations

from pathlib import Path
from typing import cast

import pytest

from agentsorch.knowledge.repository.indexing import RepositoryIndexConfig
from agentsorch.knowledge.repository.safe_scan import SafeSource
from agentsorch.knowledge.repository.semantic_indexing import (
    KnowledgeSourceInterpreter,
    KnowledgeSourceUnit,
    SemanticDocumentRepositoryIndexer,
)


class _ListInterpreter:
    indexing_contract_id = "example.invalid-list"
    indexing_contract_version = "1"

    def interpret(self, source: SafeSource) -> tuple[KnowledgeSourceUnit, ...] | None:
        if not source.relative.endswith(".safe"):
            return None
        return cast(
            tuple[KnowledgeSourceUnit, ...],
            [
                KnowledgeSourceUnit(
                    discriminator="safe:0",
                    content="safe\n",
                    line_start=1,
                    line_end=1,
                )
            ],
        )


class _DuplicateUnitInterpreter:
    indexing_contract_id = "example.duplicate-unit"
    indexing_contract_version = "1"

    def interpret(self, source: SafeSource) -> tuple[KnowledgeSourceUnit, ...] | None:
        if not source.relative.endswith(".safe"):
            return None
        unit = KnowledgeSourceUnit(
            discriminator="safe:duplicate",
            content="safe\n",
            line_start=1,
            line_end=1,
        )
        return (unit, unit)


def _indexer(interpreter: KnowledgeSourceInterpreter) -> SemanticDocumentRepositoryIndexer:
    return SemanticDocumentRepositoryIndexer(
        RepositoryIndexConfig(
            repository="example/repo",
            branch="main",
            revision="rev-a",
            include_patterns=("*.safe",),
        ),
        source_interpreters=(interpreter,),
    )


def _write_source(tmp_path: Path) -> None:
    (tmp_path / "input.safe").write_text("raw\n", encoding="utf-8")


def test_source_interpreter_must_return_immutable_tuple(tmp_path: Path) -> None:
    _write_source(tmp_path)

    with pytest.raises(TypeError, match="must return a tuple"):
        _indexer(_ListInterpreter()).index(tmp_path)


def test_source_interpreter_cannot_emit_duplicate_discriminators(tmp_path: Path) -> None:
    _write_source(tmp_path)

    with pytest.raises(ValueError, match="duplicate unit discriminator"):
        _indexer(_DuplicateUnitInterpreter()).index(tmp_path)
