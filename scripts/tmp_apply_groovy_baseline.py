from __future__ import annotations

from pathlib import Path


def replace_once(path: str, old: str, new: str) -> None:
    target = Path(path)
    text = target.read_text(encoding="utf-8")
    count = text.count(old)
    if count != 1:
        raise SystemExit(f"{path}: expected one marker, found {count}: {old!r}")
    target.write_text(text.replace(old, new), encoding="utf-8")


def main() -> None:
    replace_once(
        "src/agentsorch/knowledge/repository/indexing.py",
        '    "*.scala",\n    "*.sh",',
        '    "*.scala",\n    "*.groovy",\n    "*.sh",',
    )
    replace_once(
        "src/agentsorch/knowledge/repository/indexing.py",
        '        ".scala": "scala",\n        ".sh": "shell",',
        '        ".scala": "scala",\n        ".groovy": "groovy",\n        ".sh": "shell",',
    )

    replace_once(
        "src/agentsorch/knowledge/repository/lexical.py",
        '{"python", "javascript", "typescript", "java"}',
        '{"python", "javascript", "typescript", "java", "groovy"}',
    )
    old_triple = (
        "            if content.startswith('\\\"\\\"\\\"', index):\n"
        "                delimiter = '\\\"\\\"\\\"'\n"
        "                _mask_range(result, index, index + 3)\n"
        '                result[index] = "0"\n'
        "                previous_code_index = index\n"
        "                after_control_paren = False\n"
        "                index += 3\n"
        '                state = "string"\n'
        "                continue\n"
    )
    new_triple = (
        "            triple_delimiter = next(\n"
        "                (\n"
        "                    candidate\n"
        "                    for candidate in ('\\\"\\\"\\\"', \"'''\")\n"
        "                    if content.startswith(candidate, index)\n"
        "                ),\n"
        "                None,\n"
        "            )\n"
        "            if triple_delimiter is not None:\n"
        "                delimiter = triple_delimiter\n"
        "                _mask_range(result, index, index + 3)\n"
        '                result[index] = "0"\n'
        "                previous_code_index = index\n"
        "                after_control_paren = False\n"
        "                index += 3\n"
        '                state = "string"\n'
        "                continue\n"
    )
    replace_once(
        "src/agentsorch/knowledge/repository/lexical.py",
        old_triple,
        new_triple,
    )

    replace_once(
        "src/agentsorch/knowledge/repository/structure.py",
        '''def default_structural_symbol_extractors() -> dict[str, SymbolExtractor]:
    """Return the default priority-language extractor registry."""

    return {
        "python": PythonStructuralExtractor(),
        "javascript": JavaScriptTypeScriptStructuralExtractor("javascript"),
        "typescript": JavaScriptTypeScriptStructuralExtractor("typescript"),
        "java": JavaStructuralExtractor(),
    }
''',
        '''def default_structural_symbol_extractors() -> dict[str, SymbolExtractor]:
    """Return the default priority-language extractor registry."""

    # Local import avoids a module cycle: the Groovy extractor reuses the
    # canonical SourceStructure/StructuralSymbolSpan contracts defined here.
    from agentsorch.knowledge.repository.groovy import GroovyStructuralExtractor

    return {
        "python": PythonStructuralExtractor(),
        "javascript": JavaScriptTypeScriptStructuralExtractor("javascript"),
        "typescript": JavaScriptTypeScriptStructuralExtractor("typescript"),
        "java": JavaStructuralExtractor(),
        "groovy": GroovyStructuralExtractor(),
    }
''',
    )

    replace_once(
        "src/agentsorch/knowledge/repository/index_contract.py",
        'INDEXING_CONTRACT_VERSION = "11"',
        'INDEXING_CONTRACT_VERSION = "12"',
    )
    replace_once(
        "tests/test_repository_index_contract.py",
        'def test_contract_v11_changes_v10_fingerprint_without_changing_projection_version(',
        'def test_contract_v12_changes_v11_fingerprint_without_changing_projection_version(',
    )
    replace_once(
        "tests/test_repository_index_contract.py",
        'monkeypatch.setattr(index_contract, "INDEXING_CONTRACT_VERSION", "10")',
        'monkeypatch.setattr(index_contract, "INDEXING_CONTRACT_VERSION", "11")',
    )
    replace_once(
        "tests/test_repository_index_contract.py",
        'assert INDEXING_CONTRACT_VERSION == "11"',
        'assert INDEXING_CONTRACT_VERSION == "12"',
    )
    replace_once(
        "tests/test_repository_class_field_arrows.py",
        'assert INDEXING_CONTRACT_VERSION == "11"',
        'assert int(INDEXING_CONTRACT_VERSION) >= 11',
    )
    replace_once(
        "tests/test_repository_groovy.py",
        'assert members["CatalogJob"].symbol_type == "method"',
        'assert members["CatalogJob"].symbol_type == "constructor"',
    )

    groovy = Path("src/agentsorch/knowledge/repository/groovy.py")
    text = groovy.read_text(encoding="utf-8")
    marker = '''    values: list[StructuralSymbolSpan] = []
    for match in pattern.finditer(masked, start, end):
'''
    if text.count(marker) != 1:
        raise SystemExit("groovy.py: method integration marker is not unique")
    constructor_block = '''    values: list[StructuralSymbolSpan] = []
    if container is not None:
        constructor_pattern = re.compile(
            rf"(?m)^[ \\t]*(?P<prefix>(?:(?:public|protected|private)\\s+)*)"
            rf"{re.escape(container)}\\s*\\((?P<params>[^)]*)\\)\\s*"
            rf"(?:throws\\s+[^{{;\\n]+)?(?P<end>[{{;])"
        )
        for constructor in constructor_pattern.finditer(masked, start, end):
            if depths[constructor.start()] != target_depth:
                continue
            if constructor.group("end") == "{":
                open_index = masked.find("{", constructor.start(), constructor.end())
                matched_end = (
                    _matching_brace(masked, open_index) if open_index >= 0 else None
                )
                if matched_end is None or matched_end > end:
                    continue
                constructor_end = matched_end + 1
            else:
                constructor_end = constructor.end()
            modifiers = tuple(constructor.group("prefix").split())
            start_line = _line_number(content, constructor.start())
            parent = _qualified(package, container)
            values.append(
                StructuralSymbolSpan(
                    name=container,
                    symbol_type="constructor",
                    line_start=_decorated_line_start(content, start_line),
                    line_end=_line_number(
                        content,
                        max(constructor.start(), constructor_end - 1),
                    ),
                    qualified_name=_qualified(parent, container),
                    visibility=_visibility(modifiers, default="public"),
                    container=container,
                    signature=_line_signature(
                        content,
                        constructor.start(),
                        constructor_end,
                    ),
                    parameters=_parameter_names(constructor.group("params")),
                    modifiers=modifiers,
                    annotations=_annotations_before(content, start_line),
                )
            )
    for match in pattern.finditer(masked, start, end):
'''
    groovy.write_text(text.replace(marker, constructor_block), encoding="utf-8")


if __name__ == "__main__":
    main()
