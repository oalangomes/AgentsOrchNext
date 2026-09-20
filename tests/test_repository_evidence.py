from __future__ import annotations

import json
from pathlib import Path

from agentsorch.knowledge.repository.calls import CallEvidence
from agentsorch.knowledge.repository.evidence import (
    BehaviorEvidence,
    KnowledgeEvidence,
    LexicalEvidence,
    RelationEvidence,
    SectionEvidence,
    StructureEvidence,
    SymbolEvidence,
    TestTargetEvidence as RepositoryTestTargetEvidence,
)
from agentsorch.knowledge.repository.framework import EventEvidence, RouteEvidence
from agentsorch.knowledge.repository.imports import ImportEvidence
from agentsorch.knowledge.repository.indexing import (
    KnowledgeDocument,
    RepositoryIndexConfig,
    RepositoryIndexer,
)
from agentsorch.knowledge.repository.references import ReferenceEvidence
from agentsorch.knowledge.repository.structure import default_structural_symbol_extractors
from agentsorch.knowledge.backends.solr import SolrDocumentMapper


FIXED_TIME = "2026-08-19T20:00:00+00:00"


def _indexer(
    *,
    max_chunk_lines: int = 160,
    chunk_overlap_lines: int = 20,
) -> RepositoryIndexer:
    return RepositoryIndexer(
        RepositoryIndexConfig(
            repository="example/repo",
            branch="main",
            revision="rev-a",
            max_chunk_lines=max_chunk_lines,
            chunk_overlap_lines=chunk_overlap_lines,
        ),
        symbol_extractors=default_structural_symbol_extractors(),
        clock=lambda: FIXED_TIME,
        timer=lambda: 1.0,
    )


def _projected_content_identifiers(
    document: KnowledgeDocument,
) -> set[str]:
    projected = SolrDocumentMapper().to_solr(document)
    values = projected["content_identifiers_exact"]
    assert isinstance(values, list)
    return {str(value) for value in values}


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
            routes=(
                RouteEvidence(
                    source_symbol="orders.OrderService.findHistory",
                    http_method="GET",
                    path="/orders",
                    framework="spring-mvc",
                    mechanism="@GetMapping",
                    line=20,
                    resolution="framework_syntax",
                ),
            ),
            events_produced=(
                EventEvidence(
                    source_symbol="orders.OrderService.findHistory",
                    name="order.created",
                    direction="produced",
                    framework="spring-kafka",
                    mechanism="KafkaTemplate.send",
                    line=25,
                    resolution="framework_syntax",
                ),
            ),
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
            test_targets=(
                RepositoryTestTargetEvidence(
                    target_source="./OrderRepository.js",
                    target_symbol="findHistory",
                    binding="repository",
                    import_line=1,
                    call_line=22,
                    resolution="dynamic_import_binding",
                ),
            ),
        ),
        lexical=LexicalEvidence(
            exact_identifiers=("OrderService", "findHistory", "userId"),
        ),
    )

    restored = KnowledgeEvidence.from_mapping(evidence.to_mapping())

    assert restored == evidence


def test_lexical_evidence_round_trip_is_deterministic_and_deduplicated() -> None:
    evidence = LexicalEvidence(
        exact_identifiers=("UserService", "findById", "UserService", "userService"),
    )

    restored = LexicalEvidence.from_mapping(evidence.to_mapping())

    assert evidence.exact_identifiers == (
        "UserService",
        "findById",
        "userService",
    )
    assert restored == evidence


def test_legacy_string_evidence_remains_hydratable_without_guessing() -> None:
    evidence = KnowledgeEvidence.from_mapping(
        {
            "structure": {
                "module": "orders",
                "imports": ["./OrderRepository.js"],
                "exports": ["OrderService"],
            },
            "behavior": {
                "routes": ["GET /orders"],
                "events_produced": ["order.created"],
                "events_consumed": ["order.commands"],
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
    assert evidence.lexical == LexicalEvidence()
    assert evidence.structure.import_sources == ("./OrderRepository.js",)
    assert evidence.behavior.routes == (RouteEvidence.legacy("GET /orders"),)
    assert evidence.behavior.events_produced == (
        EventEvidence.legacy("order.created", direction="produced"),
    )
    assert evidence.behavior.events_consumed == (
        EventEvidence.legacy("order.commands", direction="consumed"),
    )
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


def test_exported_constants_carry_primary_symbol_and_file_export_evidence(
    tmp_path: Path,
) -> None:
    target = tmp_path / "src/constants/messages/medicationMessages.js"
    target.parent.mkdir(parents=True)
    target.write_text(
        "export const MEDICATION_MESSAGES_PREFIX = 'medication';\n\n"
        "export const MEDICATION_MESSAGES = {\n"
        "  createError: `${MEDICATION_MESSAGES_PREFIX}.createError`\n"
        "};\n",
        encoding="utf-8",
    )

    documents = _indexer().index(tmp_path).documents
    by_symbol = {item.symbols[0]: item for item in documents if item.symbols}

    assert set(by_symbol) == {"MEDICATION_MESSAGES_PREFIX", "MEDICATION_MESSAGES"}
    messages = by_symbol["MEDICATION_MESSAGES"]
    assert messages.symbol_types == ("constant",)
    assert messages.evidence.symbol == SymbolEvidence(
        name="MEDICATION_MESSAGES",
        kind="constant",
        line_start=3,
        line_end=5,
        qualified_name="constants.messages.medicationMessages.MEDICATION_MESSAGES",
        visibility="public",
        signature="export const MEDICATION_MESSAGES =",
        modifiers=("export",),
    )
    assert messages.evidence.structure.exports == (
        "MEDICATION_MESSAGES",
        "MEDICATION_MESSAGES_PREFIX",
    )
    assert "evidence" not in messages.metadata


def test_multiline_scalar_declarations_chunk_once_and_own_interpolation_evidence(
    tmp_path: Path,
) -> None:
    target = tmp_path / "src/queries.js"
    target.parent.mkdir(parents=True)
    target.write_text(
        "import User from './user.js';\n"
        "export const QUERY = `\n"
        " prefix\n"
        " ${User.findById(id)}\n"
        " suffix\n"
        "`;\n"
        'export const LEGACY = "foo\\\n'
        "bar\\\n"
        'baz";\n',
        encoding="utf-8",
    )

    result = _indexer().index(tmp_path)
    symbol_documents = [item for item in result.documents if item.symbols]

    assert [(item.symbols, item.line_start, item.line_end) for item in symbol_documents] == [
        (("QUERY",), 2, 6),
        (("LEGACY",), 7, 9),
    ]
    assert all(item.metadata["chunk_strategy"] == "source-symbol" for item in symbol_documents)
    assert len({item.id for item in result.documents}) == len(result.documents)
    query = symbol_documents[0]
    assert query.evidence.symbol is not None
    assert query.evidence.symbol.name == "QUERY"
    assert query.evidence.relations.references == (
        ReferenceEvidence(
            source_symbol="queries.QUERY",
            name="User",
            target="User",
            source="./user.js",
            kind="identifier",
            line=4,
            resolution="import_binding",
        ),
    )
    assert query.evidence.relations.calls == (
        CallEvidence(
            source_symbol="queries.QUERY",
            callee="User.findById",
            target="User.findById",
            source="./user.js",
            kind="member_call",
            line=4,
            resolution="import_binding",
        ),
    )


def test_malformed_python_triple_string_has_no_false_exact_or_evidence(
    tmp_path: Path,
) -> None:
    target = tmp_path / "app.py"
    target.write_text(
        "from fastapi import FastAPI\n"
        "from users import User\n"
        "app = FastAPI()\n"
        'message = """unsafe prose\n'
        "User.findById(id)\n"
        '@app.get("/fake")\n'
        "producer.send('fake.topic')\n",
        encoding="utf-8",
    )

    result = _indexer(max_chunk_lines=2, chunk_overlap_lines=0).index(tmp_path)
    unsafe_documents = [item for item in result.documents if item.line_end >= 4]

    assert unsafe_documents
    for document in unsafe_documents:
        identifiers = _projected_content_identifiers(document)
        assert {"findbyid", "id", "get", "fake", "producer", "send", "topic"}.isdisjoint(
            identifiers
        )
        assert document.evidence.relations.references == ()
        assert document.evidence.relations.calls == ()
        assert document.evidence.behavior.routes == ()
        assert document.evidence.behavior.events_produced == ()
        assert document.evidence.behavior.events_consumed == ()


def test_js_chunk_boundaries_keep_template_string_and_comment_state(tmp_path: Path) -> None:
    target = tmp_path / "src/messages.js"
    target.parent.mkdir(parents=True)
    target.write_text(
        "import express from 'express';\n"
        "import User from './User.js';\n"
        "import { importedFn } from './functions.js';\n"
        "const router = express.Router();\n"
        "export const message = { text: `prefix\n"
        "User.findFake(); router.get('/template-fake', handler);\n"
        "template prose\n"
        "${User.findById(id)} ${importedFn()}\n"
        "tail\n"
        "` };\n"
        "export const config = {\n"
        "  text: \"prefix\\\n"
        "User.findStringFake(); router.get('/string-fake', handler);\\\n"
        "tail\",\n"
        "  before: true, /* prefix\n"
        "comment prose\n"
        "User.findCommentFake(); router.get('/comment-fake', handler);\n"
        "tail */ actual: User.findById(id)\n"
        "};\n",
        encoding="utf-8",
    )

    result = _indexer(max_chunk_lines=2, chunk_overlap_lines=0).index(tmp_path)
    documents = result.documents
    by_range = {(item.line_start, item.line_end): item for item in documents}

    template = by_range[(7, 8)]
    assert {"user", "findbyid", "id", "importedfn"} <= (
        _projected_content_identifiers(template)
    )
    assert {"template", "prose", "findfake", "router", "get"}.isdisjoint(
        _projected_content_identifiers(template)
    )
    assert {item.name for item in template.evidence.relations.references} == {
        "User",
        "importedFn",
    }
    assert {item.callee for item in template.evidence.relations.calls} == {
        "User.findById",
        "importedFn",
    }
    assert template.evidence.behavior.routes == ()

    multiline_string = by_range[(13, 14)]
    assert (
            _projected_content_identifiers(multiline_string)
        == set()
    )
    assert multiline_string.evidence.relations.references == ()
    assert multiline_string.evidence.relations.calls == ()
    assert multiline_string.evidence.behavior.routes == ()

    block_comment = by_range[(17, 18)]
    assert {"actual", "user", "findbyid", "id"} <= (
        _projected_content_identifiers(block_comment)
    )
    assert {"findcommentfake", "router", "get", "tail"}.isdisjoint(
        _projected_content_identifiers(block_comment)
    )
    assert {item.name for item in block_comment.evidence.relations.references} == {
        "User"
    }
    assert {item.callee for item in block_comment.evidence.relations.calls} == {
        "User.findById"
    }
    assert block_comment.evidence.behavior.routes == ()


def test_python_triple_string_boundary_has_no_false_exact_or_evidence(
    tmp_path: Path,
) -> None:
    target = tmp_path / "src/routes.py"
    target.parent.mkdir(parents=True)
    target.write_text(
        "from fastapi import FastAPI\n"
        "from users import User\n"
        "app = FastAPI()\n"
        "def render():\n"
        "    message = \"\"\"prefix\n"
        "prose\n"
        "@app.get('/fake')\n"
        "def fake(): return User.find_by_id(id)\n"
        "tail\n"
        "\"\"\"\n"
        "    return User.find_by_id(id)\n",
        encoding="utf-8",
    )

    result = _indexer(max_chunk_lines=3, chunk_overlap_lines=0).index(tmp_path)
    documents = result.documents
    boundary = next(
        item for item in documents if (item.line_start, item.line_end) == (7, 9)
    )

    assert (
        _projected_content_identifiers(boundary)
        == set()
    )
    assert boundary.evidence.relations.references == ()
    assert boundary.evidence.relations.calls == ()
    assert boundary.evidence.behavior.routes == ()


def test_java_text_block_boundary_has_no_false_exact_or_evidence(tmp_path: Path) -> None:
    target = tmp_path / "src/Example.java"
    target.parent.mkdir(parents=True)
    target.write_text(
        "import org.springframework.web.bind.annotation.GetMapping;\n"
        "import example.User;\n"
        "public class Example {\n"
        "  public Object render() {\n"
        "    String text = \"\"\"\n"
        "prose\n"
        "@GetMapping(\"/fake\")\n"
        "public Object fake() { return User.findById(id); }\n"
        "tail\n"
        "\"\"\";\n"
        "    return User.findById(id);\n"
        "  }\n"
        "}\n",
        encoding="utf-8",
    )

    result = _indexer(max_chunk_lines=3, chunk_overlap_lines=0).index(tmp_path)
    documents = result.documents
    boundary = next(
        item for item in documents if (item.line_start, item.line_end) == (6, 8)
    )

    assert (
        _projected_content_identifiers(boundary)
        == set()
    )
    assert boundary.evidence.relations.references == ()
    assert boundary.evidence.relations.calls == ()
    assert boundary.evidence.behavior.routes == ()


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


def test_express_source_line_chunk_promotes_route_behavior(tmp_path: Path) -> None:
    target = tmp_path / "src/modules/medication/routes/index.js"
    target.parent.mkdir(parents=True)
    target.write_text(
        "import express from 'express';\n"
        "import controller from '../controllers/medicationController.js';\n\n"
        "const router = express.Router();\n\n"
        "router.get(\n"
        "  '/occurrences',\n"
        "  controller.getOccurrences\n"
        ");\n"
        "router.post('/:id/usage', controller.recordUsage);\n",
        encoding="utf-8",
    )

    documents = [
        item
        for item in _indexer().index(tmp_path).documents
        if item.path.endswith("src/modules/medication/routes/index.js")
    ]
    routes = tuple(
        route
        for document in documents
        for route in document.evidence.behavior.routes
    )

    assert routes == (
        RouteEvidence(
            source_symbol="modules.medication.routes.index",
            http_method="GET",
            path="/occurrences",
            framework="express",
            mechanism="router.get",
            line=6,
            resolution="framework_pattern",
        ),
        RouteEvidence(
            source_symbol="modules.medication.routes.index",
            http_method="POST",
            path="/:id/usage",
            framework="express",
            mechanism="router.post",
            line=10,
            resolution="framework_pattern",
        ),
    )
    references = tuple(
        reference
        for document in documents
        for reference in document.evidence.relations.references
    )
    calls = tuple(
        call for document in documents for call in document.evidence.relations.calls
    )
    assert references == (
        ReferenceEvidence(
            source_symbol="modules.medication.routes.index.router",
            name="express",
            target="express",
            source="express",
            kind="identifier",
            line=4,
            resolution="import_binding",
        ),
    )
    assert calls == (
        CallEvidence(
            source_symbol="modules.medication.routes.index.router",
            callee="express.Router",
            target="express.Router",
            source="express",
            kind="member_call",
            line=4,
            resolution="import_binding",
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


def test_solr_projection_round_trip_preserves_rich_canonical_evidence(
    tmp_path: Path,
) -> None:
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


def test_solr_projection_v2_preserves_framework_behavior(tmp_path: Path) -> None:
    target = tmp_path / "src/routes.js"
    target.parent.mkdir(parents=True)
    target.write_text(
        "import express from 'express';\n"
        "const router = express.Router();\n"
        "router.get('/health', handler);\n",
        encoding="utf-8",
    )
    document = next(
        item
        for item in _indexer().index(tmp_path).documents
        if item.evidence.behavior.routes
    )
    mapper = SolrDocumentMapper()

    projected = mapper.to_solr(document)
    restored = mapper.from_solr(projected)
    payload = json.loads(str(projected["canonical_payload"]))

    assert payload["evidence"]["behavior"]["routes"] == [
        {
            "source_symbol": "routes",
            "http_method": "GET",
            "path": "/health",
            "framework": "express",
            "mechanism": "router.get",
            "line": 3,
            "resolution": "framework_pattern",
        }
    ]
    assert restored.evidence == document.evidence
    assert restored == document
