from __future__ import annotations

from pathlib import Path

from agentsorch.knowledge.repository.indexing import RepositoryIndexConfig, RepositoryIndexer
from agentsorch.knowledge.repository.structure import (
    JavaScriptTypeScriptStructuralExtractor,
    JavaStructuralExtractor,
    PythonStructuralExtractor,
    StructuralSymbolSpan,
    default_structural_symbol_extractors,
)


def _by_name(symbols: tuple[StructuralSymbolSpan, ...]) -> dict[str, StructuralSymbolSpan]:
    return {item.qualified_name or item.name: item for item in symbols}


def test_python_structure_extracts_file_and_nested_symbol_facts() -> None:
    content = (
        "import os\n"
        "from payments.client import PaymentClient\n"
        "__all__ = ['PaymentService']\n\n"
        "@service\n"
        "class PaymentService:\n"
        "    @transactional\n"
        "    async def charge(self, order_id: str, *, retry: bool = False):\n"
        "        return await self._send(order_id)\n\n"
        "    def _send(self, order_id):\n"
        "        return order_id\n\n"
        "async def dispatch(event):\n"
        "    return event\n"
    )
    extractor = PythonStructuralExtractor()

    structure = extractor.extract_structure(content, path="src/payments/service.py")
    symbols = _by_name(structure.symbols)

    assert structure.language == "python"
    assert structure.module == "payments.service"
    assert structure.imports == ("os", "payments.client")
    assert structure.exports == ("PaymentService",)
    assert [item.name for item in structure.chunk_symbols] == ["PaymentService", "dispatch"]
    service = symbols["payments.service.PaymentService"]
    charge = symbols["payments.service.PaymentService.charge"]
    private_send = symbols["payments.service.PaymentService._send"]
    dispatch = symbols["payments.service.dispatch"]
    assert service.decorators == ("service",)
    assert service.symbol_type == "class"
    assert charge.symbol_type == "method"
    assert charge.container == "PaymentService"
    assert charge.parameters == ("self", "order_id", "retry")
    assert charge.modifiers == ("async",)
    assert charge.decorators == ("transactional",)
    assert private_send.visibility == "private"
    assert dispatch.symbol_type == "function"


def test_typescript_structure_extracts_imports_exports_classes_methods_and_functions() -> None:
    content = (
        "import { PaymentClient } from './payment-client';\n"
        "import type { Order } from './order';\n\n"
        "@Injectable()\n"
        "export class PaymentService {\n"
        "  constructor(private client: PaymentClient) {}\n\n"
        "  @Trace()\n"
        "  public async charge(order: Order, retry = false): Promise<void> {\n"
        "    await this.client.charge(order);\n"
        "  }\n"
        "}\n\n"
        "export async function dispatch(event: string) {\n"
        "  return event;\n"
        "}\n\n"
        "export const normalize = (value: string) => value.trim();\n"
    )
    extractor = JavaScriptTypeScriptStructuralExtractor("typescript")

    structure = extractor.extract_structure(content, path="src/payments/payment-service.ts")
    symbols = _by_name(structure.symbols)

    assert structure.language == "typescript"
    assert structure.module == "payments.payment-service"
    assert structure.imports == ("./order", "./payment-client")
    assert set(structure.exports) == {"PaymentService", "dispatch", "normalize"}
    assert [item.name for item in structure.chunk_symbols] == [
        "PaymentService",
        "dispatch",
        "normalize",
    ]
    service = symbols["payments.payment-service.PaymentService"]
    constructor = symbols["payments.payment-service.PaymentService.constructor"]
    charge = symbols["payments.payment-service.PaymentService.charge"]
    normalize = symbols["payments.payment-service.normalize"]
    assert service.decorators == ("Injectable()",)
    assert service.visibility == "public"
    assert constructor.symbol_type == "constructor"
    assert constructor.parameters == ("client",)
    assert charge.parameters == ("order", "retry")
    assert charge.modifiers == ("public", "async")
    assert charge.decorators == ("Trace()",)
    assert normalize.symbol_type == "function"


def test_javascript_node_esm_extracts_imports_exported_class_and_async_arrow() -> None:
    content = (
        "import mongoose from 'mongoose';\n"
        "import User from '../models/user.js';\n\n"
        "export class UserServiceError extends Error {\n"
        "  constructor(code) {\n"
        "    super(code);\n"
        "  }\n"
        "}\n\n"
        "export const getById = async (id) => {\n"
        "  return User.findById(id);\n"
        "};\n"
    )
    extractor = JavaScriptTypeScriptStructuralExtractor("javascript")

    structure = extractor.extract_structure(
        content,
        path="src/modules/user/services/userService.js",
    )
    symbols = _by_name(structure.symbols)

    assert structure.language == "javascript"
    assert structure.module == "modules.user.services.userService"
    assert structure.imports == ("../models/user.js", "mongoose")
    assert set(structure.exports) == {"UserServiceError", "getById"}
    assert [item.name for item in structure.chunk_symbols] == [
        "UserServiceError",
        "getById",
    ]
    error_type = symbols["modules.user.services.userService.UserServiceError"]
    constructor = symbols[
        "modules.user.services.userService.UserServiceError.constructor"
    ]
    get_by_id = symbols["modules.user.services.userService.getById"]
    assert error_type.symbol_type == "class"
    assert error_type.visibility == "public"
    assert constructor.symbol_type == "constructor"
    assert constructor.parameters == ("code",)
    assert get_by_id.symbol_type == "function"
    assert get_by_id.parameters == ("id",)
    assert get_by_id.modifiers == ("export", "async")


def test_javascript_structure_extracts_top_level_variables_and_multiple_bindings() -> None:
    content = (
        "export const MEDICATION_MESSAGES_PREFIX = 'medication';\n"
        "export const MEDICATION_MESSAGES = { createError: "
        "`${MEDICATION_MESSAGES_PREFIX}.createError` };\n"
        "let pending;\n"
        "var legacy;\n"
        "export const alpha = 1, beta = 2;\n"
        "const invalid;\n"
        "const { ignored } = source;\n"
        "export const getUser = async (id) => repository.findById(id);\n"
        "function container() { const nested = 1; }\n"
    )
    extractor = JavaScriptTypeScriptStructuralExtractor("javascript")

    structure = extractor.extract_structure(content, path="src/constants/messages.js")

    assert [(item.name, item.symbol_type) for item in structure.chunk_symbols] == [
        ("MEDICATION_MESSAGES_PREFIX", "constant"),
        ("MEDICATION_MESSAGES", "constant"),
        ("pending", "variable"),
        ("legacy", "variable"),
        ("alpha", "constant"),
        ("beta", "constant"),
        ("getUser", "function"),
        ("container", "function"),
    ]
    assert structure.exports == (
        "MEDICATION_MESSAGES",
        "MEDICATION_MESSAGES_PREFIX",
        "alpha",
        "beta",
        "getUser",
    )
    assert "invalid" not in {item.name for item in structure.symbols}
    assert "ignored" not in {item.name for item in structure.symbols}
    get_user = next(item for item in structure.symbols if item.name == "getUser")
    assert get_user.parameters == ("id",)
    assert get_user.modifiers == ("export", "async")


def test_typescript_declare_variables_are_accepted_without_invalid_initializers() -> None:
    extractor = JavaScriptTypeScriptStructuralExtractor("typescript")

    structure = extractor.extract_structure(
        "export declare const ambient: string;\n"
        "declare let pending: number;\n"
        "declare var legacy;\n"
        "declare const invalid = 1;\n",
        path="src/types/globals.d.ts",
    )

    assert [(item.name, item.symbol_type) for item in structure.chunk_symbols] == [
        ("ambient", "constant"),
        ("pending", "variable"),
        ("legacy", "variable"),
    ]
    assert structure.chunk_symbols[0].modifiers == ("export", "declare")
    assert structure.exports == ("ambient",)


def test_javascript_multiline_scalar_initializers_keep_complete_symbol_spans() -> None:
    content = (
        "export const QUERY = `\n"
        " prefix\n"
        " ${User.findById(id)}\n"
        " suffix\n"
        "`;\n"
        'export const LEGACY = "foo\\\n'
        "bar\\\n"
        'baz";\n'
    )
    extractor = JavaScriptTypeScriptStructuralExtractor("javascript")

    structure = extractor.extract_structure(content, path="src/queries.js")

    assert [
        (item.name, item.symbol_type, item.line_start, item.line_end)
        for item in structure.chunk_symbols
    ] == [
        ("QUERY", "constant", 1, 5),
        ("LEGACY", "constant", 6, 8),
    ]
    assert structure.exports == ("LEGACY", "QUERY")


def test_javascript_default_identifier_export_does_not_promote_commonjs_writes() -> None:
    extractor = JavaScriptTypeScriptStructuralExtractor("javascript")

    structure = extractor.extract_structure(
        "const medication = {};\n"
        "export default medication;\n"
        "export default buildSomething();\n"
        "module.exports = medication;\n"
        "module.exports = buildSomething();\n"
        "exports.adapter = createAdapter();\n"
        "if (enabled) module.exports = conditional;\n"
        "const configure = () =>\n"
        "  exports.arrow = createAdapter();\n",
        path="src/medication.js",
    )

    assert [(item.name, item.symbol_type) for item in structure.chunk_symbols] == [
        ("medication", "constant"),
        ("configure", "function"),
    ]
    assert structure.exports == ("medication",)
    assert "default" not in {item.name for item in structure.symbols}
    assert "buildSomething" not in structure.exports
    assert "conditional" not in structure.exports
    assert "arrow" not in structure.exports


def test_javascript_regex_initializer_does_not_overlap_following_declaration() -> None:
    extractor = JavaScriptTypeScriptStructuralExtractor("javascript")

    structure = extractor.extract_structure(
        r"const ROUTE_METHOD = /^\s*router\.(get|post)\s*\(/;" "\n"
        "const ENABLED = true;\n",
        path="scripts/check-routes.js",
    )

    assert [(item.name, item.line_start, item.line_end) for item in structure.chunk_symbols] == [
        ("ROUTE_METHOD", 1, 1),
        ("ENABLED", 2, 2),
    ]


def test_typescript_declaration_file_does_not_leak_d_suffix_into_module() -> None:
    extractor = JavaScriptTypeScriptStructuralExtractor("typescript")

    structure = extractor.extract_structure(
        "export function parse(value: string): string;\n",
        path="src/types/parser.d.ts",
    )

    assert structure.module == "types.parser"
    assert structure.chunk_symbols[0].qualified_name == "types.parser.parse"


def test_java_structure_extracts_package_imports_annotations_type_and_methods() -> None:
    content = (
        "package com.vivo.checkout.payment;\n\n"
        "import com.vivo.checkout.order.Order;\n"
        "import org.springframework.stereotype.Service;\n\n"
        "@Service\n"
        "public final class PaymentService {\n"
        "    private final PaymentClient client;\n\n"
        "    public PaymentService(PaymentClient client) {\n"
        "        this.client = client;\n"
        "    }\n\n"
        "    @Transactional\n"
        "    public Receipt charge(Order order, int retries) {\n"
        "        return client.charge(order);\n"
        "    }\n\n"
        "    private void audit(Order order) {\n"
        "    }\n"
        "}\n"
    )
    extractor = JavaStructuralExtractor()

    structure = extractor.extract_structure(content, path="src/PaymentService.java")
    symbols = _by_name(structure.symbols)

    assert structure.language == "java"
    assert structure.package == "com.vivo.checkout.payment"
    assert structure.imports == (
        "com.vivo.checkout.order.Order",
        "org.springframework.stereotype.Service",
    )
    assert [item.name for item in structure.chunk_symbols] == ["PaymentService"]
    service = symbols["com.vivo.checkout.payment.PaymentService"]
    constructor = symbols["com.vivo.checkout.payment.PaymentService.PaymentService"]
    charge = symbols["com.vivo.checkout.payment.PaymentService.charge"]
    audit = symbols["com.vivo.checkout.payment.PaymentService.audit"]
    assert service.visibility == "public"
    assert service.modifiers == ("public", "final")
    assert service.annotations == ("Service",)
    assert constructor.symbol_type == "constructor"
    assert constructor.parameters == ("client",)
    assert charge.symbol_type == "method"
    assert charge.parameters == ("order", "retries")
    assert charge.annotations == ("Transactional",)
    assert audit.visibility == "private"


def test_java_structure_preserves_method_with_nested_parameter_annotations() -> None:
    content = (
        "package com.acme.occ;\n\n"
        "public class ProductController {\n"
        "    @GetMapping(value = \"/{productCode}\")\n"
        "    @RequestMappingOverride(priorityProperty = \"product.priority\")\n"
        "    @ResponseStatus(HttpStatus.OK)\n"
        "    @Operation(operationId = \"getProduct\", summary = \"Get product\")\n"
        "    public ProductWsDTO getProductByCode(\n"
        "            @Parameter(description = \"Product code\", required = true) "
        "@PathVariable final String productCode,\n"
        "            @RequestParam(required = false, defaultValue = DEFAULT_LEVEL) "
        "final String fields)\n"
        "    {\n"
        "        return null;\n"
        "    }\n"
        "}\n"
    )

    structure = JavaStructuralExtractor().extract_structure(
        content,
        path="src/ProductController.java",
    )
    symbols = _by_name(structure.symbols)
    method = symbols["com.acme.occ.ProductController.getProductByCode"]

    assert method.symbol_type == "method"
    assert method.parameters == ("productCode", "fields")
    assert method.annotations == (
        'GetMapping(value = "/{productCode}")',
        'RequestMappingOverride(priorityProperty = "product.priority")',
        "ResponseStatus(HttpStatus.OK)",
        'Operation(operationId = "getProduct", summary = "Get product")',
    )


def test_priority_registry_drives_structural_chunking_without_overlapping_members(
    tmp_path: Path,
) -> None:
    source = tmp_path / "src"
    source.mkdir()
    (source / "PaymentService.ts").write_text(
        "export class PaymentService {\n"
        "  async charge(order: string) { return order; }\n"
        "}\n",
        encoding="utf-8",
    )
    (source / "OrderController.java").write_text(
        "public class OrderController {\n"
        "  public void getOrder() {}\n"
        "}\n",
        encoding="utf-8",
    )

    result = RepositoryIndexer(
        RepositoryIndexConfig(repository="acme/shop", branch="main", revision="rev-a"),
        symbol_extractors=default_structural_symbol_extractors(),
        clock=lambda: "2026-08-19T18:00:00+00:00",
        timer=lambda: 1.0,
    ).index(tmp_path)

    by_path = {item.path: item for item in result.documents}
    assert by_path["src/PaymentService.ts"].symbols == ("PaymentService",)
    assert by_path["src/PaymentService.ts"].symbol_types == ("class",)
    assert by_path["src/PaymentService.ts"].technical_role == "service"
    assert by_path["src/OrderController.java"].symbols == ("OrderController",)
    assert by_path["src/OrderController.java"].technical_role == "controller"
    assert by_path["src/PaymentService.ts"].metadata["symbol_extractor"] == (
        "JavaScriptTypeScriptStructuralExtractor"
    )
    assert by_path["src/OrderController.java"].metadata["symbol_extractor"] == (
        "JavaStructuralExtractor"
    )


def test_priority_registry_is_explicit_and_extensible() -> None:
    registry = default_structural_symbol_extractors()

    assert tuple(registry) == ("python", "javascript", "typescript", "java", "groovy", "dart")
    assert isinstance(registry["python"], PythonStructuralExtractor)
    assert isinstance(registry["java"], JavaStructuralExtractor)
