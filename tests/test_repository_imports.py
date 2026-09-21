from __future__ import annotations

from agentsorch.knowledge.repository.imports import ImportEvidence, extract_import_evidence


def test_python_imports_preserve_binding_source_alias_kind_and_line() -> None:
    content = (
        "import os\n"
        "import payments.client as client\n"
        "from payments.repository import MedicationRepository as Repository\n"
        "from .models import Medication\n"
        "from .types import *\n"
    )

    imports = extract_import_evidence("python", content)

    assert imports == (
        ImportEvidence(name="os", source="os", kind="module", line=1),
        ImportEvidence(
            name="payments.client",
            source="payments.client",
            alias="client",
            kind="module",
            line=2,
        ),
        ImportEvidence(
            name="MedicationRepository",
            source="payments.repository",
            alias="Repository",
            kind="named",
            line=3,
        ),
        ImportEvidence(name="Medication", source=".models", kind="named", line=4),
        ImportEvidence(name="*", source=".types", kind="wildcard", line=5),
    )


def test_typescript_imports_preserve_default_named_namespace_type_and_side_effect() -> None:
    content = (
        "import Injectable from '@framework/di';\n"
        "import { MedicationRepository, User as UserModel } from './repository';\n"
        "import type { Medication } from './types';\n"
        "import * as telemetry from './telemetry';\n"
        "import './polyfill';\n"
    )

    imports = extract_import_evidence("typescript", content)

    assert imports == (
        ImportEvidence(
            name="Injectable",
            source="@framework/di",
            kind="default",
            line=1,
        ),
        ImportEvidence(
            name="MedicationRepository",
            source="./repository",
            kind="named",
            line=2,
        ),
        ImportEvidence(
            name="User",
            source="./repository",
            alias="UserModel",
            kind="named",
            line=2,
        ),
        ImportEvidence(
            name="Medication",
            source="./types",
            kind="type-named",
            line=3,
        ),
        ImportEvidence(
            name="*",
            source="./telemetry",
            alias="telemetry",
            kind="namespace",
            line=4,
        ),
        ImportEvidence(
            name="./polyfill",
            source="./polyfill",
            kind="side-effect",
            line=5,
        ),
    )


def test_javascript_require_and_dynamic_import_are_observed_without_resolution() -> None:
    content = (
        "const User = require('../models/user.js');\n"
        "require('./bootstrap');\n"
        "const feature = import('./feature.js');\n"
    )

    imports = extract_import_evidence("javascript", content)

    assert imports == (
        ImportEvidence(
            name="User",
            source="../models/user.js",
            kind="require",
            line=1,
        ),
        ImportEvidence(
            name="./bootstrap",
            source="./bootstrap",
            kind="require",
            line=2,
        ),
        ImportEvidence(
            name="feature",
            source="./feature.js",
            kind="dynamic",
            line=3,
        ),
    )


def test_java_imports_preserve_type_static_and_wildcard_shape() -> None:
    content = (
        "import com.vivo.medication.MedicationRepository;\n"
        "import java.util.*;\n"
        "import static java.util.Objects.requireNonNull;\n"
        "import static com.vivo.Flags.*;\n"
    )

    imports = extract_import_evidence("java", content)

    assert imports == (
        ImportEvidence(
            name="MedicationRepository",
            source="com.vivo.medication.MedicationRepository",
            kind="type",
            line=1,
        ),
        ImportEvidence(name="*", source="java.util.*", kind="wildcard", line=2),
        ImportEvidence(
            name="requireNonNull",
            source="java.util.Objects.requireNonNull",
            kind="static",
            line=3,
        ),
        ImportEvidence(
            name="*",
            source="com.vivo.Flags.*",
            kind="static-wildcard",
            line=4,
        ),
    )


def test_unsupported_language_does_not_guess_import_semantics() -> None:
    assert extract_import_evidence("kotlin", "import com.example.Service") == ()


def test_javascript_dynamic_import_binding_is_preserved_across_lines() -> None:
    content = (
        "const service = await import(\n"
        "  '../services/medicationUsageHistoryService.js'\n"
        ");\n"
        "const lazy = import('./lazy.js');\n"
    )

    imports = extract_import_evidence("javascript", content)

    assert imports == (
        ImportEvidence(
            name="service",
            source="../services/medicationUsageHistoryService.js",
            kind="dynamic",
            line=1,
        ),
        ImportEvidence(
            name="lazy",
            source="./lazy.js",
            kind="dynamic",
            line=4,
        ),
    )


def test_dynamic_import_assignment_in_comment_or_template_does_not_create_binding() -> None:
    content = (
        "// const fake = await import('./fake.js');\n"
        "const text = `const ghost = import('./ghost.js');`;\n"
        "import('./real.js');\n"
    )

    imports = extract_import_evidence("javascript", content)

    assert imports == (
        ImportEvidence(
            name="./fake.js",
            source="./fake.js",
            kind="dynamic",
            line=1,
        ),
        ImportEvidence(
            name="./ghost.js",
            source="./ghost.js",
            kind="dynamic",
            line=2,
        ),
        ImportEvidence(
            name="./real.js",
            source="./real.js",
            kind="dynamic",
            line=3,
        ),
    )
