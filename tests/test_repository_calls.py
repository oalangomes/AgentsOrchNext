from __future__ import annotations

from agentsorch.knowledge.repository.calls import CallEvidence, CallScope, extract_call_evidence
from agentsorch.knowledge.repository.imports import ImportEvidence


def test_javascript_member_calls_resolve_imported_roots() -> None:
    imports = (
        ImportEvidence(name="mongoose", source="mongoose", kind="default", line=1),
        ImportEvidence(name="User", source="../models/user.js", kind="default", line=2),
    )
    content = (
        "export const getById = async (id) => {\n"
        "  if (!mongoose.Types.ObjectId.isValid(id)) return null;\n"
        "  return User.findById(id);\n"
        "};\n"
    )

    calls = extract_call_evidence(
        "javascript",
        content,
        imports,
        source_symbol="modules.user.services.userService.getById",
        line_start=43,
    )

    assert calls == (
        CallEvidence(
            source_symbol="modules.user.services.userService.getById",
            callee="mongoose.Types.ObjectId.isValid",
            target="mongoose.Types.ObjectId.isValid",
            source="mongoose",
            kind="member_call",
            line=44,
            resolution="import_binding",
        ),
        CallEvidence(
            source_symbol="modules.user.services.userService.getById",
            callee="User.findById",
            target="User.findById",
            source="../models/user.js",
            kind="member_call",
            line=45,
            resolution="import_binding",
        ),
    )


def test_named_import_direct_call_is_resolved_without_reference_conversion() -> None:
    imports = (
        ImportEvidence(
            name="getUserByEmail",
            source="../models/user.js",
            kind="named",
            line=1,
        ),
    )

    calls = extract_call_evidence(
        "javascript",
        "export const find = (email) => getUserByEmail(email);\n",
        imports,
        source_symbol="find",
        line_start=20,
    )

    assert calls == (
        CallEvidence(
            source_symbol="find",
            callee="getUserByEmail",
            target="getUserByEmail",
            source="../models/user.js",
            kind="direct_call",
            line=20,
            resolution="import_binding",
        ),
    )


def test_typescript_alias_resolves_target_and_nested_method_scope() -> None:
    imports = (
        ImportEvidence(
            name="MedicationRepository",
            source="./MedicationRepository",
            alias="Repository",
            kind="named",
            line=1,
        ),
    )
    content = (
        "export class MedicationService {\n"
        "  async getMedicationHistory(userId: string) {\n"
        "    return Repository.findHistory(userId);\n"
        "  }\n"
        "}\n"
    )

    calls = extract_call_evidence(
        "typescript",
        content,
        imports,
        source_symbol="medication.MedicationService",
        line_start=10,
        scopes=(
            CallScope(
                source_symbol="medication.MedicationService.getMedicationHistory",
                line_start=11,
                line_end=13,
            ),
        ),
    )

    assert calls == (
        CallEvidence(
            source_symbol="medication.MedicationService.getMedicationHistory",
            callee="Repository.findHistory",
            target="MedicationRepository.findHistory",
            source="./MedicationRepository",
            kind="member_call",
            line=12,
            resolution="import_binding",
        ),
    )


def test_unresolved_member_call_is_kept_as_syntax_evidence() -> None:
    content = (
        "export class MedicationService {\n"
        "  async getMedicationHistory(userId) {\n"
        "    return this.repository.findHistory(userId);\n"
        "  }\n"
        "}\n"
    )

    calls = extract_call_evidence(
        "typescript",
        content,
        (),
        source_symbol="MedicationService",
        line_start=30,
        scopes=(
            CallScope(
                source_symbol="MedicationService.getMedicationHistory",
                line_start=31,
                line_end=33,
            ),
        ),
    )

    assert calls == (
        CallEvidence(
            source_symbol="MedicationService.getMedicationHistory",
            callee="this.repository.findHistory",
            target="this.repository.findHistory",
            source=None,
            kind="member_call",
            line=32,
            resolution="syntax",
        ),
    )


def test_python_alias_call_resolves_module_target_and_unresolved_self_call() -> None:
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
        "    gateway.charge(order_id)\n"
        "    return self.repository.save(order_id)\n"
    )

    calls = extract_call_evidence(
        "python",
        content,
        imports,
        source_symbol="payments.PaymentService.charge",
        line_start=20,
    )

    assert calls == (
        CallEvidence(
            source_symbol="payments.PaymentService.charge",
            callee="gateway.charge",
            target="payments.gateway.charge",
            source="payments.gateway",
            kind="member_call",
            line=21,
            resolution="import_binding",
        ),
        CallEvidence(
            source_symbol="payments.PaymentService.charge",
            callee="self.repository.save",
            target="self.repository.save",
            source=None,
            kind="member_call",
            line=22,
            resolution="syntax",
        ),
    )


def test_java_static_direct_and_type_constructor_calls_are_resolved() -> None:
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
    )
    content = (
        "MedicationRepository repository = new MedicationRepository();\n"
        "requireNonNull(repository);\n"
    )

    calls = extract_call_evidence(
        "java",
        content,
        imports,
        source_symbol="com.vivo.MedicationService.create",
        line_start=50,
    )

    assert calls == (
        CallEvidence(
            source_symbol="com.vivo.MedicationService.create",
            callee="MedicationRepository",
            target="MedicationRepository",
            source="com.vivo.medication.MedicationRepository",
            kind="constructor_call",
            line=50,
            resolution="import_binding",
        ),
        CallEvidence(
            source_symbol="com.vivo.MedicationService.create",
            callee="requireNonNull",
            target="java.util.Objects.requireNonNull",
            source="java.util.Objects.requireNonNull",
            kind="direct_call",
            line=51,
            resolution="import_binding",
        ),
    )


def test_comments_strings_annotations_and_unresolved_direct_calls_fail_closed() -> None:
    imports = (
        ImportEvidence(name="User", source="./user", kind="default", line=1),
    )
    content = (
        "@User()\n"
        "const text = 'User.findById()';\n"
        "// User.findById()\n"
        "helper();\n"
    )

    assert (
        extract_call_evidence(
            "javascript",
            content,
            imports,
            source_symbol="run",
            line_start=1,
        )
        == ()
    )


def test_type_only_and_ambiguous_imports_do_not_claim_resolved_calls() -> None:
    imports = (
        ImportEvidence(name="User", source="./one", kind="named", line=1),
        ImportEvidence(name="User", source="./two", kind="named", line=2),
        ImportEvidence(name="Factory", source="./types", kind="type-default", line=3),
    )

    calls = extract_call_evidence(
        "typescript",
        "User.find();\nFactory.create();\n",
        imports,
        source_symbol="run",
        line_start=10,
    )

    assert calls == (
        CallEvidence(
            source_symbol="run",
            callee="User.find",
            target="User.find",
            source=None,
            kind="member_call",
            line=10,
            resolution="syntax",
        ),
        CallEvidence(
            source_symbol="run",
            callee="Factory.create",
            target="Factory.create",
            source=None,
            kind="member_call",
            line=11,
            resolution="syntax",
        ),
    )


def test_call_evidence_legacy_mapping_does_not_invent_provenance() -> None:
    evidence = CallEvidence.legacy("OrderRepository.findHistory")

    assert CallEvidence.from_mapping(evidence.to_mapping()) == evidence
    assert evidence.source_symbol is None
    assert evidence.source is None
    assert evidence.line is None
    assert evidence.resolution == "legacy"


def test_javascript_template_interpolation_preserves_call_code_only() -> None:
    imports = (
        ImportEvidence(name="User", source="../models/user.js", kind="default", line=1),
    )

    calls = extract_call_evidence(
        "javascript",
        "const message = `User.findFake() ${User.findById(id)} tail`;\n",
        imports,
        source_symbol="message",
        line_start=30,
    )

    assert calls == (
        CallEvidence(
            source_symbol="message",
            callee="User.findById",
            target="User.findById",
            source="../models/user.js",
            kind="member_call",
            line=30,
            resolution="import_binding",
        ),
    )


def test_javascript_postfix_division_calls_survive_and_control_regex_calls_do_not() -> None:
    imports = (
        ImportEvidence(name="importedFn", source="./functions.js", kind="named", line=1),
        ImportEvidence(name="User", source="./User.js", kind="default", line=2),
    )

    calls = extract_call_evidence(
        "javascript",
        "value++ / importedFn();\n"
        "value-- / User.findById(id);\n"
        "if (enabled) /User.fakeCall\\(id\\)/.test(value);\n",
        imports,
        source_symbol="calculate",
        line_start=40,
    )

    assert [(item.callee, item.line) for item in calls] == [
        ("importedFn", 40),
        ("User.findById", 41),
    ]


def test_dynamic_import_binding_resolves_member_call_without_wholesale_dynamic_support() -> None:
    imports = (
        ImportEvidence(
            name="service",
            source="../services/medicationUsageHistoryService.js",
            kind="dynamic",
            line=1,
        ),
        ImportEvidence(
            name="./unbound.js",
            source="./unbound.js",
            kind="dynamic",
            line=2,
        ),
    )

    calls = extract_call_evidence(
        "javascript",
        "service.listMedicationUsages();\nunbound.run();\n",
        imports,
        source_symbol="test-file",
        line_start=20,
    )

    assert calls == (
        CallEvidence(
            source_symbol="test-file",
            callee="service.listMedicationUsages",
            target="../services/medicationUsageHistoryService.js.listMedicationUsages",
            source="../services/medicationUsageHistoryService.js",
            kind="member_call",
            line=20,
            resolution="dynamic_import_binding",
        ),
        CallEvidence(
            source_symbol="test-file",
            callee="unbound.run",
            target="unbound.run",
            source=None,
            kind="member_call",
            line=21,
            resolution="syntax",
        ),
    )


def test_dynamic_import_binding_shadowed_by_parameter_remains_syntax_only() -> None:
    imports = (
        ImportEvidence(name="service", source="./service.js", kind="dynamic", line=1),
    )
    content = "function execute(service) {\n  service.run();\n}\n"

    calls = extract_call_evidence(
        "javascript",
        content,
        imports,
        source_symbol="test-file",
        line_start=10,
        scopes=(
            CallScope(
                source_symbol="execute",
                line_start=10,
                line_end=12,
                shadowed_bindings=("service",),
            ),
        ),
    )

    assert calls == (
        CallEvidence(
            source_symbol="execute",
            callee="service.run",
            target="service.run",
            source=None,
            kind="member_call",
            line=11,
            resolution="syntax",
        ),
    )


def test_reassigned_dynamic_import_binding_remains_syntax_only() -> None:
    imports = (
        ImportEvidence(name="service", source="./service.js", kind="dynamic", line=1),
    )
    content = (
        "let service = await import('./service.js');\n"
        "service = fallbackService;\n"
        "service.run();\n"
    )

    calls = extract_call_evidence(
        "javascript",
        content,
        imports,
        source_symbol="test-file",
        line_start=1,
    )

    assert calls == (
        CallEvidence(
            source_symbol="test-file",
            callee="service.run",
            target="service.run",
            source=None,
            kind="member_call",
            line=3,
            resolution="syntax",
        ),
    )



def test_inline_arrow_parameter_shadowing_is_bounded() -> None:
    imports = (
        ImportEvidence(name="service", source="./service.js", kind="dynamic", line=1),
    )
    content = (
        "it('shadowed', async (service) => {\n"
        "  service.run();\n"
        "});\n"
        "service.run();\n"
    )

    calls = extract_call_evidence(
        "javascript",
        content,
        imports,
        source_symbol="test-file",
        line_start=10,
    )

    service_calls = tuple(call for call in calls if call.callee == "service.run")
    assert service_calls == (
        CallEvidence(
            source_symbol="test-file",
            callee="service.run",
            target="service.run",
            source=None,
            kind="member_call",
            line=11,
            resolution="syntax",
        ),
        CallEvidence(
            source_symbol="test-file",
            callee="service.run",
            target="./service.js.run",
            source="./service.js",
            kind="member_call",
            line=13,
            resolution="dynamic_import_binding",
        ),
    )


def test_inline_destructured_arrow_parameter_remains_syntax_only() -> None:
    imports = (
        ImportEvidence(name="service", source="./service.js", kind="dynamic", line=1),
    )
    content = (
        "it('shadowed', async ({ service }) => {\n"
        "  service.run();\n"
        "});\n"
    )

    calls = extract_call_evidence(
        "javascript",
        content,
        imports,
        source_symbol="test-file",
        line_start=20,
    )

    service_call = next(call for call in calls if call.callee == "service.run")
    assert service_call.source is None
    assert service_call.target == "service.run"
    assert service_call.resolution == "syntax"
