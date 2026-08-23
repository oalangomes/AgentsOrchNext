from __future__ import annotations

from pathlib import Path


def replace_once(path: str, old: str, new: str) -> None:
    target = Path(path)
    text = target.read_text(encoding="utf-8")
    count = text.count(old)
    if count != 1:
        raise SystemExit(f"{path}: expected one marker, found {count}: {old!r}")
    target.write_text(text.replace(old, new, 1), encoding="utf-8")


replace_once(
    "src/agentsorch/knowledge/repository/indexing.py",
    '    "*.groovy",\n    "*.sh",\n',
    '    "*.groovy",\n    "*.dart",\n    "*.sh",\n',
)
replace_once(
    "src/agentsorch/knowledge/repository/indexing.py",
    '        ".groovy": "groovy",\n        ".sh": "shell",\n',
    '        ".groovy": "groovy",\n        ".dart": "dart",\n        ".sh": "shell",\n',
)

replace_once(
    "src/agentsorch/knowledge/repository/structure.py",
    "    from agentsorch.knowledge.repository.groovy import GroovyStructuralExtractor\n\n    return {\n",
    "    from agentsorch.knowledge.repository.dart import DartStructuralExtractor\n"
    "    from agentsorch.knowledge.repository.groovy import GroovyStructuralExtractor\n\n"
    "    return {\n",
)
replace_once(
    "src/agentsorch/knowledge/repository/structure.py",
    '        "java": JavaStructuralExtractor(),\n        "groovy": GroovyStructuralExtractor(),\n',
    '        "java": JavaStructuralExtractor(),\n        "groovy": GroovyStructuralExtractor(),\n'
    '        "dart": DartStructuralExtractor(),\n',
)

replace_once(
    "src/agentsorch/knowledge/repository/lexical.py",
    '    {"python", "javascript", "typescript", "java", "groovy"}\n',
    '    {"python", "javascript", "typescript", "java", "groovy", "dart"}\n',
)
replace_once(
    "src/agentsorch/knowledge/repository/lexical.py",
    '''    if language == "python":\n        masked, observed = _analyze_python(content, line_offsets)\n        non_code_newlines: frozenset[int] = frozenset()\n    else:\n        masked, non_code_newlines = _analyze_c_like(content)\n        observed = tuple(\n            (match.group(0), bisect_right(line_offsets, match.start()))\n            for match in _C_LIKE_IDENTIFIER.finditer(masked)\n        )\n''',
    '''    if language == "python":\n        masked, observed = _analyze_python(content, line_offsets)\n        non_code_newlines: frozenset[int] = frozenset()\n    else:\n        if language == "dart":\n            from agentsorch.knowledge.repository.dart_lexical import analyze_dart_non_code\n\n            masked, non_code_newlines = analyze_dart_non_code(content)\n        else:\n            masked, non_code_newlines = _analyze_c_like(content)\n        observed = tuple(\n            (match.group(0), bisect_right(line_offsets, match.start()))\n            for match in _C_LIKE_IDENTIFIER.finditer(masked)\n        )\n''',
)

replace_once(
    "src/agentsorch/knowledge/repository/imports.py",
    '''    if language == "java":\n        return _java_imports(content)\n    return ()\n\n\ndef _python_imports''',
    '''    if language == "java":\n        return _java_imports(content)\n    if language == "dart":\n        return _dart_imports(content)\n    return ()\n\n\ndef _dart_imports(content: str) -> tuple[ImportEvidence, ...]:\n    """Extract Dart library imports without resolving packages or symbols."""\n\n    from agentsorch.knowledge.repository.dart_lexical import analyze_dart_non_code\n\n    masked, _ = analyze_dart_non_code(content)\n    values: list[ImportEvidence] = []\n    for match in re.finditer(r"(?m)^[ \\t]*import\\b", masked):\n        line_end = content.find(";", match.start())\n        if line_end < 0:\n            continue\n        statement = content[match.start() : line_end + 1]\n        observed = re.match(\n            r"""^\\s*import\\s+(?:r|R)?(?P<quote>['"])(?P<source>.+?)(?P=quote)"""\n            r"""(?P<tail>.*?)\\s*;\\s*$""",\n            statement,\n            re.DOTALL,\n        )\n        if observed is None:\n            continue\n        source = observed.group("source")\n        tail = observed.group("tail")\n        prefix = re.search(r"\\bas\\s+([A-Za-z_$][A-Za-z0-9_$]*)\\b", tail)\n        alias = prefix.group(1) if prefix is not None else None\n        values.append(\n            ImportEvidence(\n                name=alias or source,\n                source=source,\n                alias=alias,\n                kind="library-prefix" if alias else "library",\n                line=_line_number(content, match.start()),\n            )\n        )\n    return _ordered(values)\n\n\ndef _python_imports''',
)

coverage = Path("tests/test_repository_source_coverage.py")
text = coverage.read_text(encoding="utf-8")
if "mobile.dart" not in text or '".dart": 1' not in text:
    raise SystemExit("source coverage regression no longer contains the expected Dart blind spot")
text = text.replace("mobile.dart", "page.html")
text = text.replace('".dart": 1', '".html": 1')
coverage.write_text(text, encoding="utf-8")
