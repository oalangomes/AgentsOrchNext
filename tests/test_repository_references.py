from __future__ import annotations

from agentsorch.knowledge.repository.imports import ImportEvidence
from agentsorch.knowledge.repository.references import ReferenceEvidence, extract_reference_evidence


def test_typescript_references_resolve_alias_and_type_binding_with_chunk_lines() -> None:
    imports = (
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
    content = (
        "export class MedicationService {\n"
        "  constructor(private repository: Repository) {}\n"
        "  async getMedicationHistory(userId: UserId) {\n"
        "    return this.repository.findHistory(userId);\n"
        "  }\n"
        "}\n"
    )

    references = extract_reference_evidence(
        "typescript",
        content,
        imports,
        source_symbol="medication.MedicationService",
        line_start=10,
    )

    assert references == (
        ReferenceEvidence(
            source_symbol="medication.MedicationService",
            name="Repository",
            target="MedicationRepository",
            source="./MedicationRepository",
            kind="identifier",
            line=11,
            resolution="import_binding",
        ),
        ReferenceEvidence(
            source_symbol="medication.MedicationService",
            name="UserId",
            target="UserId",
            source="./types",
            kind="identifier",
            line=12,
            resolution="import_binding",
        ),
    )


def test_javascript_reference_scan_ignores_comments_and_strings() -> None:
    imports = (
        ImportEvidence(name="User", source="../models/user.js", kind="default", line=1),
    )
    content = (
        "export const getById = async (id) => {\n"
        "  const text = 'User should not count';\n"
        "  // User should not count either\n"
        "  return User.findById(id);\n"
        "};\n"
    )

    references = extract_reference_evidence(
        "javascript",
        content,
        imports,
        source_symbol="modules.user.services.userService.getById",
        line_start=40,
    )

    assert references == (
        ReferenceEvidence(
            source_symbol="modules.user.services.userService.getById",
            name="User",
            target="User",
            source="../models/user.js",
            kind="identifier",
            line=43,
            resolution="import_binding",
        ),
    )


def test_python_reference_scan_resolves_module_alias_without_call_inference() -> None:
    imports = (
        ImportEvidence(
            name="payments.gateway",
            source="payments.gateway",
            alias="gateway",
            kind="module",
            line=1,
        ),
    )
    content = (
        "def charge(order_id):\n"
        "    return gateway.charge(order_id)\n"
    )

    references = extract_reference_evidence(
        "python",
        content,
        imports,
        source_symbol="payments.PaymentService.charge",
        line_start=20,
    )

    assert references == (
        ReferenceEvidence(
            source_symbol="payments.PaymentService.charge",
            name="gateway",
            target="payments.gateway",
            source="payments.gateway",
            kind="identifier",
            line=21,
            resolution="import_binding",
        ),
    )


def test_java_references_resolve_type_and_static_imports_but_not_wildcards() -> None:
    imports = (
        ImportEvidence(
            name="MedicationRepository",
            source="com.vivo.medication.MedicationRepository",
            kind="type",
            line=1,
        ),
        ImportEvidence(
            name="requireNonNull",
            source="java.util.Objects.requireNonNull",
            kind="static",
            line=2,
        ),
        ImportEvidence(name="*", source="java.util.*", kind="wildcard", line=3),
    )
    content = (
        "public class MedicationService {\n"
        "  private final MedicationRepository repository;\n"
        "  MedicationService(MedicationRepository repository) {\n"
        "    this.repository = requireNonNull(repository);\n"
        "  }\n"
        "}\n"
    )

    references = extract_reference_evidence(
        "java",
        content,
        imports,
        source_symbol="com.vivo.MedicationService",
        line_start=10,
    )

    assert references == (
        ReferenceEvidence(
            source_symbol="com.vivo.MedicationService",
            name="MedicationRepository",
            target="MedicationRepository",
            source="com.vivo.medication.MedicationRepository",
            kind="identifier",
            line=11,
            resolution="import_binding",
        ),
        ReferenceEvidence(
            source_symbol="com.vivo.MedicationService",
            name="MedicationRepository",
            target="MedicationRepository",
            source="com.vivo.medication.MedicationRepository",
            kind="identifier",
            line=12,
            resolution="import_binding",
        ),
        ReferenceEvidence(
            source_symbol="com.vivo.MedicationService",
            name="requireNonNull",
            target="requireNonNull",
            source="java.util.Objects.requireNonNull",
            kind="identifier",
            line=13,
            resolution="import_binding",
        ),
    )


def test_ambiguous_or_non_binding_imports_fail_closed() -> None:
    imports = (
        ImportEvidence(name="User", source="./one", kind="named", line=1),
        ImportEvidence(name="User", source="./two", kind="named", line=2),
        ImportEvidence(name="./bootstrap", source="./bootstrap", kind="side-effect", line=3),
        ImportEvidence(name="./lazy", source="./lazy", kind="dynamic", line=4),
        ImportEvidence.legacy("./legacy"),
    )

    references = extract_reference_evidence(
        "javascript",
        "export const run = () => User;\n",
        imports,
        source_symbol="run",
        line_start=5,
    )

    assert references == ()


def test_reference_evidence_legacy_mapping_does_not_invent_provenance() -> None:
    evidence = ReferenceEvidence.legacy("OrderRepository")

    assert ReferenceEvidence.from_mapping(evidence.to_mapping()) == evidence
    assert evidence.source_symbol is None
    assert evidence.source is None
    assert evidence.line is None
    assert evidence.resolution == "legacy"


def test_javascript_template_interpolation_preserves_reference_code_only() -> None:
    imports = (
        ImportEvidence(name="User", source="../models/user.js", kind="default", line=1),
    )

    references = extract_reference_evidence(
        "javascript",
        "const message = `User prose ${User.findById(id)} tail User`;\n",
        imports,
        source_symbol="message",
        line_start=20,
    )

    assert references == (
        ReferenceEvidence(
            source_symbol="message",
            name="User",
            target="User",
            source="../models/user.js",
            kind="identifier",
            line=20,
            resolution="import_binding",
        ),
    )


def test_javascript_postfix_division_references_survive_and_regex_text_does_not() -> None:
    imports = (
        ImportEvidence(name="importedFn", source="./functions.js", kind="named", line=1),
        ImportEvidence(name="User", source="./User.js", kind="default", line=2),
    )

    references = extract_reference_evidence(
        "javascript",
        "value++ / importedFn();\n"
        "value-- / User.findById(id);\n"
        "if (enabled) /User.fakeCall\\(id\\)/.test(value);\n",
        imports,
        source_symbol="calculate",
        line_start=50,
    )

    assert [(item.name, item.line) for item in references] == [
        ("importedFn", 50),
        ("User", 51),
    ]
