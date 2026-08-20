from __future__ import annotations

import json
from pathlib import Path

from agentsorch.repository_evidence import (
    BehaviorEvidence,
    KnowledgeEvidence,
    RelationEvidence,
    SectionEvidence,
    StructureEvidence,
    SymbolEvidence,
)
from agentsorch.repository_imports import ImportEvidence
from agentsorch.repository_indexing import RepositoryIndexConfig, RepositoryIndexer
from agentsorch.repository_structure import default_structural_symbol_extractors
from agentsorch.solr import SolrDocumentMapper


FIXED_TIME = "2026-08-19T20:00:00+00:00"


def _indexer() -> RepositoryIndexer:
    return RepositoryIndexer(
        RepositoryIndexConfig(
            repository="example/repo",
            branch="main",
            revision="rev-a",
        ),
        symbol_extractors=default_structural_symbol_extractors(),
        clock=lambda: FIXED_TIME,
        timer=lambda: 1.0,
    )


def test_knowledge_evidence_mapping_round_trip_is_lossless() -> None:
    evidence = KnowledgeEvidence(
        symbol=SymbolEvidence(
            name="OrderService",
            kind="class",
            line_start=10,
            line_end=80,
            qualified_name="orders.OrderService",
            visibility="public",
            signature="class OrderService",
            annotations=("Transactional",),
        ),
        structure=StructureEvidence(
            module="orders",
            imports=(
                ImportEvidence(
                    name="OrderRepository",
                    source="./OrderRepository.js",
                    kind="default",
                    line=1,
                ),
            ),
            exports=("OrderService",),
        ),
        section=SectionEvidence(
            strategy="source-symbol",
            kind="class",
            name="OrderService",
        ),
        behavior=BehaviorEvidence(
            methods=(
                SymbolEvidence(
                    name="findHistory",
                    kind="method",
                    line_start=20,
                    line_end=30,
                    parameters=("userId",),
                ),
            ),
            routes=("GET /orders",),
            config_keys=("orders.enabled",),
        ),
        relations=RelationEvidence(
            dependencies=("./OrderRepository.js",),
            references=("OrderRepository",),
            calls=("OrderRepository.findHistory",),
        ),
    )

    restored = KnowledgeEvidence.from_mapping(evidence.to_mapping())

    assert restored == evidence


def test_legacy_string_imports_remain_hydratable_without_invented_facts() -> None:
    evidence = KnowledgeEvidence.from_mapping(
        {
            "structure": {
                "module": "orders",
                "imports": ["./OrderRepository.js"],
                "exports": ["OrderService"],
            }
        }
    )

    assert evidence.structure.imports == (
        ImportEvidence(
            name="./OrderRepository.js",
            source="./OrderRepository.js",
            kind="legacy",
            line=None,
        ),
    )
    assert evidence.structure.import_sources == ("./OrderRepository.js",)


def test_node_source_document_carries_observed_structure_and_methods(tmp_path: Path) -> None:
    target = tmp_path / "src/modules/user/services/userService.js"
    target.parent.mkdir(parents=True)
    target.write_text(
        "import mongoose from 'mongoose';\n"
        "import User from '../models/user.js';\n\n"
        "export class UserServiceError extends Error {\n"
        "  constructor(code) {\n"
        "    super(code);\n"
        "  }\n"
        "}\n\n"
        "export const getById = async (id) => {\n"
        "  return User.findById(id);\n"
        "};\n",
        encoding="utf-8",
    )

    result = _indexer().index(tmp_path)
    error_document = next(
        item
        for item in result.documents
        if item.evidence.symbol is not None
        and item.evidence.symbol.name == "UserServiceError"
    )
    evidence = error_document.evidence

    assert evidence.symbol is not None
    assert evidence.symbol.qualified_name == "modules.user.services.userService.UserServiceError"
    assert evidence.symbol.visibility == "public"
    assert evidence.structure.module == "modules.user.services.userService"
    assert evidence.structure.imports == (
        ImportEvidence(name="mongoose", source="mongoose", kind="default", line=1),
        ImportEvidence(
            name="User",
            source="../models/user.js",
            kind="default",
            line=2,
        ),
    )
    assert evidence.structure.import_sources == ("mongoose", "../models/user.js")
    assert set(evidence.structure.exports) == {"UserServiceError", "getById"}
    assert evidence.relations.dependencies == ("../models/user.js", "mongoose")
    assert [method.name for method in evidence.behavior.methods] == ["constructor"]
    assert evidence.behavior.methods[0].parameters == ("code",)
    assert evidence.behavior.routes == ()
    assert evidence.behavior.events_produced == ()
    assert evidence.behavior.events_consumed == ()
    assert evidence.relations.calls == ()


def test_typescript_document_promotes_named_import_binding_and_alias(tmp_path: Path) -> None:
    target = tmp_path / "src/medication/MedicationService.ts"
    target.parent.mkdir(parents=True)
    target.write_text(
        "import { MedicationRepository as Repository } from './MedicationRepository';\n"
        "import type { UserId } from './types';\n\n"
        "export class MedicationService {\n"
        "  constructor(private repository: Repository) {}\n"
        "  async getMedicationHistory(userId: UserId) {\n"
        "    return this.repository.findHistory(userId);\n"
        "  }\n"
        "}\n",
        encoding="utf-8",
    )

    document = next(
        item
        for item in _indexer().index(tmp_path).documents
        if item.evidence.symbol is not None
        and item.evidence.symbol.name == "MedicationService"
    )

    assert document.evidence.structure.imports == (
        ImportEvidence(
            name="MedicationRepository",
            source="./MedicationRepository",
            alias="Repository",
            kind="named",
            line=1,
        ),
        ImportEvidence(
            name="UserId",
            source="./types",
            kind="type-named",
            line=2,
        ),
    )
    assert document.evidence.relations.dependencies == (
        "./MedicationRepository",
        "./types",
    )
    assert document.evidence.relations.references == ()
    assert document.evidence.relations.calls == ()


def test_unparsed_import_source_falls_back_to_legacy_without_losing_dependency(
    tmp_path: Path,
) -> None:
    target = tmp_path / "src/example.js"
    target.parent.mkdir(parents=True)
    target.write_text(
        "import User from './user.js';\n"
        "const { audit } = require('./audit.js');\n"
        "export const run = () => audit(User);\n",
        encoding="utf-8",
    )

    document = next(
        item
        for item in _indexer().index(tmp_path).documents
        if item.evidence.symbol is not None
        and item.evidence.symbol.name == "run"
    )

    assert document.evidence.structure.imports == (
        ImportEvidence(name="User", source="./user.js", kind="default", line=1),
        ImportEvidence.legacy("./audit.js"),
    )
    assert document.evidence.relations.dependencies == ("./audit.js", "./user.js")


def test_configuration_chunk_promotes_observed_top_level_key(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text(
        '{\n  "name": "example",\n  "scripts": {\n    "test": "pytest"\n  }\n}\n',
        encoding="utf-8",
    )

    result = _indexer().index(tmp_path)
    keyed = [
        item
        for item in result.documents
        if item.evidence.behavior.config_keys
    ]

    assert [item.evidence.behavior.config_keys for item in keyed] == [
        ("name",),
        ("scripts",),
    ]
    assert all(item.evidence.section is not None for item in keyed)
    assert all(
        item.evidence.section.kind == "config-key"
        for item in keyed
        if item.evidence.section
    )


def test_solr_projection_v2_round_trip_preserves_rich_evidence(tmp_path: Path) -> None:
    target = tmp_path / "src/PaymentService.py"
    target.parent.mkdir(parents=True)
    target.write_text(
        "import payments.gateway\n\n"
        "class PaymentService:\n"
        "    def charge(self, order_id):\n"
        "        return payments.gateway.charge(order_id)\n",
        encoding="utf-8",
    )
    document = next(
        item
        for item in _indexer().index(tmp_path).documents
        if item.evidence.symbol is not None
    )
    mapper = SolrDocumentMapper()

    projected = mapper.to_solr(document)
    restored = mapper.from_solr(projected)
    payload = json.loads(str(projected["canonical_payload"]))

    assert payload["evidence"] == document.evidence.to_mapping()
    assert payload["evidence"]["structure"]["imports"] == [
        {
            "name": "payments.gateway",
            "source": "payments.gateway",
            "alias": None,
            "kind": "module",
            "line": 1,
        }
    ]
    assert restored.evidence == document.evidence
    assert restored == document
