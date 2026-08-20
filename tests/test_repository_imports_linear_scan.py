from __future__ import annotations

from agentsorch.knowledge.repository.imports import ImportEvidence, extract_import_evidence


def test_typescript_multiline_static_import_keeps_binding_evidence() -> None:
    content = (
        "import {\n"
        "  MedicationRepository,\n"
        "  User as UserModel,\n"
        "} from './repository';\n"
        "import type {\n"
        "  Medication,\n"
        "} from './types';\n"
    )

    imports = extract_import_evidence("typescript", content)

    assert imports == (
        ImportEvidence(
            name="MedicationRepository",
            source="./repository",
            kind="named",
            line=1,
        ),
        ImportEvidence(
            name="User",
            source="./repository",
            alias="UserModel",
            kind="named",
            line=1,
        ),
        ImportEvidence(
            name="Medication",
            source="./types",
            kind="type-named",
            line=5,
        ),
    )


def test_javascript_static_import_scan_recovers_after_malformed_import() -> None:
    filler = "\n".join(f"const value_{index} = {index};" for index in range(2_000))
    content = (
        "import { Broken\n"
        f"{filler}\n"
        "import { Good } from './good';\n"
        "const feature = import('./feature.js');\n"
    )

    imports = extract_import_evidence("javascript", content)

    assert ImportEvidence(
        name="Good",
        source="./good",
        kind="named",
        line=2_002,
    ) in imports
    assert ImportEvidence(
        name="./feature.js",
        source="./feature.js",
        kind="dynamic",
        line=2_003,
    ) in imports
    assert all(item.name != "Broken" for item in imports)


def test_javascript_multiline_dynamic_import_remains_observable() -> None:
    content = (
        "const feature = import(\n"
        "  './feature.js'\n"
        ");\n"
    )

    assert extract_import_evidence("javascript", content) == (
        ImportEvidence(
            name="./feature.js",
            source="./feature.js",
            kind="dynamic",
            line=1,
        ),
    )
