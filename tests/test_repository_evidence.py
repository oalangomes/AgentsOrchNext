from __future__ import annotations

import json
from pathlib import Path

from agentsorch.repository_calls import CallEvidence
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
from agentsorch.repository_references import ReferenceEvidence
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
            references=(
                ReferenceEvidence(
                    source_symbol="orders.OrderService",
                    name="OrderRepository",
                    target="OrderRepository",
                    source="./OrderRepository.js",
                    kind="identifier",
                    line=20,
                    resolution="import_binding",
                ),
            ),
            calls=(
                CallEvidence(
                    source_symbol="orders.OrderService.findHistory",
                    callee="OrderRepository.findHistory",
                    target="OrderRepository.findHistory",
                    source="./OrderRepository.js",
                    kind="member_call",
                    line=22,
                    resolution="import_binding",
                ),
            ),
        ),
    )

    restored = KnowledgeEvidence.from_mapping(evidence.to_mapping())

    assert restored == evidence


def test_legacy_string_relations_remain_hydratable_without_guessing() -> None:
    evidence = KnowledgeEvidence.from_mapping(
        {
            "structure": {
                "module": "orders",
                "imports": ["./OrderRepository.js"],
                "exports": ["OrderService"],
            },
            "relations": {
                "references": ["OrderRepository"],
                "calls": ["OrderRepository.findHistory"],
            },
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
    assert evidence.relations.references == (
        ReferenceEvidence.legacy("OrderRepository"),
    )
    assert evidence.relations.calls == (
        CallEvidence.legacy("OrderRepository.findHistory"),
    )


def test_node_source_document_carries_observed_structure_methods_and_chunk_relations(
    tmp_path: Path,
) -> None:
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
    get_by_id = next(
        item
        for item in result.documents
        if item.evidence.symbol is not None
        and item.evidence.symbol.name == "getById"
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
    assert evidence.relations.references == ()
    assert evidence.relations.calls == ()
    assert get_by_id.evidence.relations.references == (
        ReferenceEvidence(
            source_symbol="modules.user.services.userService.getById",
            name="User",
            target="User",
            source="../models/user.js",
            kind="identifier",
            line=11,
            resolution="import_binding",
        ),
    )
    assert get_by_id.evidence.relations.calls == (
        CallEvidence(
            source_symbol="modules.user.services.userService.getById",
            callee="User.findById",
            target="User.findById",
            source="../models/user.js",
            kind="member_call",
            line=11,
            resolution="import_binding",
        ),
    )


def test_typescript_document_keeps_unresolved_receiver_call_as_syntax_evidence(
    tmp_path: Path,
) -> None:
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
    assert document.evidence.relations.references == (
        ReferenceEvidence(
            source_symbol="medication.MedicationService.MedicationService",
            name="Repository",
            target="MedicationRepository",
            source="./MedicationRepository",
            kind="identifier",
            line=5,
            resolution="import_binding",
        ),
        ReferenceEvidence(
            source_symbol="medication.MedicationService.MedicationService",
            name="UserId",
            target="UserId",
            source="./types",
            kind="identifier",
            line=6,
            resolution="import_binding",
        ),
    )
    assert document.evidence.relations.calls == (
        CallEvidence(
            source_symbol=(
                "medication.MedicationService.MedicationService.getMedicationHistory"
            ),
            callee="this.repository.findHistory",
            target="this.repository.findHistory",
            source=None,
            kind="member_call",
            line=7,
            resolution="syntax",
        ),
    )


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
    assert document.evidence.relations.references == (
        ReferenceEvidence(
            source_symbol="example.run",
            name="User",
            target="User",
            source="./user.js",
            kind="identifier",
            line=3,
            resolution="import_binding",
        ),
    )
    assert document.evidence.relations.calls == ()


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
    assert payload["evidence"]["relations"]["references"] == [
        {
            "source_symbol": "PaymentService.PaymentService",
            "name": "payments",
            "target": "payments.gateway",
            "source": "payments.gateway",
            "kind": "identifier",
            "line": 5,
            "resolution": "import_binding",
        }
    ]
    assert payload["evidence"]["relations"]["calls"] == [
        {
            "source_symbol": "PaymentService.PaymentService.charge",
            "callee": "payments.gateway.charge",
            "target": "payments.gateway.charge",
            "source": "payments.gateway",
            "kind": "member_call",
            "line": 5,
            "resolution": "import_binding",
        }
    ]
    assert restored.evidence == document.evidence
    assert restored == document
