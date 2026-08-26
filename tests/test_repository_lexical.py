from __future__ import annotations

from agentsorch.knowledge.repository.lexical import (
    analyze_lexical_source,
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


def test_javascript_postfix_division_and_control_statement_regex_are_unambiguous() -> None:
    content = (
        "value++ / importedFn();\n"
        "value-- / User.findById(id);\n"
        "if (enabled) /Hidden.User.findById\\(id\\)/.test(value);\n"
    )

    identifiers = extract_lexical_code_identifiers("javascript", content)

    assert identifiers is not None
    assert {
        "value",
        "importedFn",
        "User",
        "findById",
        "id",
        "if",
        "enabled",
        "test",
    } <= set(identifiers)
    assert "Hidden" not in identifiers


def test_full_source_projection_preserves_template_state_at_chunk_boundary() -> None:
    content = (
        "const message = `prefix\n"
        "User.findFake() router.get('/fake', handler)\n"
        "${User.findById(id)}\n"
        "tail`;\n"
    )
    analysis = analyze_lexical_source("javascript", content)
    assert analysis is not None
    chunk = "".join(content.splitlines(keepends=True)[1:3])

    projected = analysis.project(line_start=2, line_end=3, content=chunk)

    assert {"User", "findById", "id"} <= set(projected.identifiers)
    assert {"findFake", "router", "get", "fake", "handler"}.isdisjoint(
        projected.identifiers
    )
    assert len(projected.masked_content) == len(chunk)


def test_full_source_projection_masks_python_triple_string_and_java_text_block() -> None:
    cases = (
        (
            "python",
            'message = """prefix\nUser.find_fake()\nrouter.get("/fake")\ntail"""\n',
            2,
            3,
        ),
        (
            "java",
            'String message = """\nUser.findFake();\n@GetMapping("/fake")\n""";\n',
            2,
            3,
        ),
    )
    for language, content, line_start, line_end in cases:
        analysis = analyze_lexical_source(language, content)
        assert analysis is not None
        chunk = "".join(content.splitlines(keepends=True)[line_start - 1 : line_end])

        projected = analysis.project(
            line_start=line_start,
            line_end=line_end,
            content=chunk,
        )

        assert projected.identifiers == ()
        assert not projected.masked_content.strip()


def test_full_source_projection_masks_multiline_string_and_block_comment_boundaries() -> None:
    content = (
        'const text = "prefix\\\n'
        "User.findFake()\\\n"
        'tail";\n'
        "const value = { /* prefix\n"
        "User.findCommentFake(); router.get('/fake', handler);\n"
        "tail */ actual: User.findById(id) };\n"
    )
    analysis = analyze_lexical_source("javascript", content)
    assert analysis is not None

    string_chunk = content.splitlines(keepends=True)[1]
    comment_chunk = content.splitlines(keepends=True)[4]

    projected_string = analysis.project(
        line_start=2,
        line_end=2,
        content=string_chunk,
    )
    projected_comment = analysis.project(
        line_start=5,
        line_end=5,
        content=comment_chunk,
    )

    assert projected_string.identifiers == ()
    assert projected_comment.identifiers == ()


def test_malformed_python_triple_string_masks_unsafe_frontier_to_eof() -> None:
    content = (
        "from users import User\n"
        'message = """unsafe prose\n'
        "User.findById(id)\n"
        '@router.get("/fake")\n'
        "producer.send('fake.topic')\n"
    )

    analysis = analyze_lexical_source("python", content)

    assert analysis is not None
    assert {"from", "users", "import", "User", "message"} <= set(
        analysis.identifiers_by_line[0] + analysis.identifiers_by_line[1]
    )
    assert all(not values for values in analysis.identifiers_by_line[2:])
    unsafe_start = content.index('"""')
    assert not analysis.masked_content[unsafe_start:].replace("\n", "").strip()
