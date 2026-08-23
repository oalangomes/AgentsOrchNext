from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def _run(*args: str) -> None:
    subprocess.run(args, check=True)


def _replace_once(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    if new in text:
        return
    if text.count(old) != 1:
        raise SystemExit(f"{path}: expected one patch marker, found {text.count(old)}")
    path.write_text(text.replace(old, new), encoding="utf-8")


def main() -> None:
    lexical = Path("src/agentsorch/knowledge/repository/lexical.py")
    text = lexical.read_text(encoding="utf-8")
    dollar_marker = '            if current == "$" and following == "/":\n'
    if dollar_marker not in text:
        marker = '''        if state == "code":
            if current == "/" and following == "/":
'''
        replacement = '''        if state == "code":
            if current == "$" and following == "/":
                delimiter = "/$"
                _mask_range(result, index, index + 2)
                result[index] = "0"
                previous_code_index = index
                after_control_paren = False
                index += 2
                state = "string"
                continue
            if current == "/" and following == "/":
'''
        if text.count(marker) != 1:
            raise SystemExit(f"lexical Groovy marker count={text.count(marker)}")
        lexical.write_text(text.replace(marker, replacement), encoding="utf-8")

    tests = Path("tests/test_repository_groovy.py")
    test_text = tests.read_text(encoding="utf-8")
    if "test_groovy_slashy_literals_do_not_leak_exact_identifiers" not in test_text:
        anchor = '''def test_groovy_baseline_uses_contract_12_and_projection_2() -> None:
'''
        if test_text.count(anchor) != 1:
            raise SystemExit("Groovy test anchor is not unique")
        extra = '''def test_groovy_slashy_literals_do_not_leak_exact_identifiers(tmp_path: Path) -> None:
    target = tmp_path / "slashy.groovy"
    target.write_text(
        "def execute() {\\n"
        "  def slashy = /fakeIdentifierInsideSlashy/\\n"
        "  def dollarSlashy = $/fakeIdentifierInsideDollarSlashy/$\\n"
        "  realService.execute()\\n"
        "}\\n",
        encoding="utf-8",
    )

    result = _indexer().index(tmp_path)
    identifiers = {
        identifier
        for values in result.lexical_identifier_observations.values()
        for identifier in values
    }

    assert {"realService", "execute"} <= identifiers
    assert "fakeIdentifierInsideSlashy" not in identifiers
    assert "fakeIdentifierInsideDollarSlashy" not in identifiers


def test_malformed_groovy_type_does_not_consume_later_script_function() -> None:
    source = """\\
class Broken

def execute() {
    return true
}
"""

    structure = GroovyStructuralExtractor().extract_structure(
        source,
        path="scripts/broken.groovy",
    )

    assert [item.name for item in structure.chunk_symbols] == ["execute"]
    assert all(item.name != "Broken" for item in structure.symbols)


'''
        tests.write_text(test_text.replace(anchor, extra + anchor), encoding="utf-8")

    structure_tests = Path("tests/test_repository_structure.py")
    structure_text = structure_tests.read_text(encoding="utf-8")
    old_registry = '    assert tuple(registry) == ("python", "javascript", "typescript", "java")\n'
    new_registry = (
        '    assert tuple(registry) == '
        '("python", "javascript", "typescript", "java", "groovy")\n'
    )
    if old_registry in structure_text:
        structure_tests.write_text(
            structure_text.replace(old_registry, new_registry),
            encoding="utf-8",
        )
    elif new_registry not in structure_text:
        raise SystemExit("structural registry assertion was not recognized")

    structure = Path("src/agentsorch/knowledge/repository/structure.py")
    _replace_once(
        structure,
        '''        name = match.group("name")
        modifiers = list(match.group("prefix").split())
        if match.group("async"):
            modifiers.append("async")
        end_index = _js_class_field_arrow_end(masked, match.end(), body_end=body_end)
        if end_index is None:
            continue
        raw_parameters = match.group("params") or match.group("single") or ""
        start_line = _line_number(content, match.start())
        members.append(
            StructuralSymbolSpan(
                name=name,
                symbol_type="method",
                line_start=_decorated_line_start(content, start_line),
                line_end=_line_number(content, max(match.start(), end_index - 1)),
                qualified_name=_qualified(_qualified(module, class_name), name),
                visibility=_member_visibility(tuple(modifiers), default="public"),
                container=class_name,
                signature=_line_signature(content, match.start(), end_index),
                parameters=_parameter_names(raw_parameters),
                modifiers=tuple(modifiers),
''',
        '''        name = match.group("name")
        arrow_modifiers = list(match.group("prefix").split())
        if match.group("async"):
            arrow_modifiers.append("async")
        arrow_end = _js_class_field_arrow_end(masked, match.end(), body_end=body_end)
        if arrow_end is None:
            continue
        raw_parameters = match.group("params") or match.group("single") or ""
        start_line = _line_number(content, match.start())
        members.append(
            StructuralSymbolSpan(
                name=name,
                symbol_type="method",
                line_start=_decorated_line_start(content, start_line),
                line_end=_line_number(content, max(match.start(), arrow_end - 1)),
                qualified_name=_qualified(_qualified(module, class_name), name),
                visibility=_member_visibility(tuple(arrow_modifiers), default="public"),
                container=class_name,
                signature=_line_signature(content, match.start(), arrow_end),
                parameters=_parameter_names(raw_parameters),
                modifiers=tuple(arrow_modifiers),
''',
    )

    _run(sys.executable, "-m", "pip", "install", "-e", ".[dev]")
    _run(
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "tests/test_repository_groovy.py",
        "tests/test_repository_index_contract.py",
        "tests/test_repository_class_field_arrows.py",
        "tests/test_repository_structure.py",
    )
    _run(
        "ruff",
        "check",
        "src/agentsorch/knowledge/repository/groovy.py",
        "src/agentsorch/knowledge/repository/indexing.py",
        "src/agentsorch/knowledge/repository/lexical.py",
        "src/agentsorch/knowledge/repository/structure.py",
        "src/agentsorch/knowledge/repository/index_contract.py",
        "tests/test_repository_groovy.py",
        "tests/test_repository_index_contract.py",
        "tests/test_repository_class_field_arrows.py",
        "tests/test_repository_structure.py",
    )
    _run(
        "mypy",
        "src/agentsorch/knowledge/repository/groovy.py",
        "src/agentsorch/knowledge/repository/indexing.py",
        "src/agentsorch/knowledge/repository/lexical.py",
        "src/agentsorch/knowledge/repository/structure.py",
        "src/agentsorch/knowledge/repository/index_contract.py",
    )
    _run("git", "add", "tests/test_repository_structure.py")


if __name__ == "__main__":
    main()
