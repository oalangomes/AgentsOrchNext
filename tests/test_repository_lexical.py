from __future__ import annotations

from agentsorch.knowledge.repository.lexical import (
    extract_lexical_code_identifiers,
    mask_c_like_non_code,
)


def test_c_like_mask_preserves_geometry_and_nested_template_expressions() -> None:
    content = (
        "const message = `Hidden prose ${user.name} "
        "${`nested ${lookup(id)}`} tail`; // HiddenComment\n"
    )

    masked = mask_c_like_non_code(content)
    identifiers = extract_lexical_code_identifiers("javascript", content)

    assert len(masked) == len(content)
    assert masked.count("\n") == content.count("\n")
    assert identifiers is not None
    assert {"const", "message", "user", "name", "lookup", "id"} <= set(identifiers)
    assert {"Hidden", "prose", "nested", "tail", "HiddenComment", "$"}.isdisjoint(
        identifiers
    )


def test_lexical_identifier_support_distinguishes_empty_from_unsupported() -> None:
    assert extract_lexical_code_identifiers("python", "# comment only\n") == ()
    assert extract_lexical_code_identifiers("markdown", "free text") is None


def test_javascript_regex_literal_is_masked_without_hiding_division_operands() -> None:
    content = (
        r"const ROUTE = /^\s*router\.(get|post)\s*\(/gi;" "\n"
        "const ratio = total / count;\n"
    )

    identifiers = extract_lexical_code_identifiers("javascript", content)

    assert identifiers is not None
    assert {"const", "ROUTE", "ratio", "total", "count"} <= set(identifiers)
    assert {"router", "get", "post", "gi"}.isdisjoint(identifiers)
