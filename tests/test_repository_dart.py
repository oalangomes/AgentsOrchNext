from __future__ import annotations

from pathlib import Path

from agentsorch.knowledge.backends.solr import SOLR_PROJECTION_VERSION
from agentsorch.knowledge.repository.dart import DartStructuralExtractor
from agentsorch.knowledge.repository.index_contract import (
    INDEXING_CONTRACT_VERSION,
    indexing_contract_fingerprint,
)
from agentsorch.knowledge.repository.indexing import (
    DEFAULT_INCLUDE_PATTERNS,
    RepositoryIndexConfig,
    RepositoryIndexer,
)
from agentsorch.knowledge.repository.lexical import analyze_lexical_source
from agentsorch.knowledge.repository.structure import default_structural_symbol_extractors


def _indexer(**overrides: object) -> RepositoryIndexer:
    values: dict[str, object] = {
        "repository": "acme/flutter",
        "branch": "main",
        "revision": "dart-a",
    }
    values.update(overrides)
    return RepositoryIndexer(
        RepositoryIndexConfig(**values),  # type: ignore[arg-type]
        symbol_extractors=default_structural_symbol_extractors(),
        clock=lambda: "2026-08-23T15:45:00-03:00",
        timer=lambda: 1.0,
    )


def test_default_selection_and_registry_include_dart() -> None:
    assert "*.dart" in DEFAULT_INCLUDE_PATTERNS
    assert isinstance(default_structural_symbol_extractors()["dart"], DartStructuralExtractor)


def test_dart_main_and_flutter_widget_are_structural_chunks(tmp_path: Path) -> None:
    source = """import 'package:flutter/material.dart';

void main() async {
  runApp(const FailureApp(message: 'hidden prose'));
}

class FailureApp extends StatelessWidget {
  const FailureApp({required this.message});
  final String message;

  @override
  Widget build(BuildContext context) {
    return MaterialApp(home: Text(message));
  }
}
"""
    (tmp_path / "main.dart").write_text(source, encoding="utf-8")

    result = _indexer().index(tmp_path)
    documents = {item.evidence.symbol.name: item for item in result.documents if item.evidence.symbol}

    assert set(documents) == {"main", "FailureApp"}
    assert documents["main"].language == "dart"
    assert documents["main"].evidence.symbol.kind == "function"
    widget = documents["FailureApp"]
    methods = {(item.name, item.kind) for item in widget.evidence.behavior.methods}
    assert ("FailureApp", "constructor") in methods
    assert ("build", "method") in methods
    build = next(item for item in widget.evidence.behavior.methods if item.name == "build")
    assert build.annotations == ("override",)
    assert widget.evidence.structure.import_sources == ("package:flutter/material.dart",)


def test_dart_service_methods_getter_and_factory_constructor_are_nested(tmp_path: Path) -> None:
    source = """import 'package:dio/dio.dart';

class ApiService {
  final Dio _dio;

  ApiService({String? baseUrl}) : _dio = Dio();

  Dio get httpClient => _dio;

  Future<String?> restoreSession() async {
    return null;
  }

  Future<void> _clearCredentials() async {
    return;
  }
}

class LoginResponse {
  LoginResponse();

  factory LoginResponse.fromJson(Map<String, dynamic> json) {
    return LoginResponse();
  }
}
"""
    (tmp_path / "api_service.dart").write_text(source, encoding="utf-8")

    result = _indexer().index(tmp_path)
    documents = {item.evidence.symbol.name: item for item in result.documents if item.evidence.symbol}

    api = documents["ApiService"]
    api_methods = {(item.name, item.kind) for item in api.evidence.behavior.methods}
    assert ("ApiService", "constructor") in api_methods
    assert ("httpClient", "method") in api_methods
    assert ("restoreSession", "method") in api_methods
    assert ("_clearCredentials", "method") in api_methods
    getter = next(item for item in api.evidence.behavior.methods if item.name == "httpClient")
    assert "getter" in getter.modifiers

    login = documents["LoginResponse"]
    constructors = [item for item in login.evidence.behavior.methods if item.kind == "constructor"]
    assert {item.name for item in constructors} == {"LoginResponse", "fromJson"}
    assert not any(item.evidence.symbol and item.evidence.symbol.name == "fromJson" for item in result.documents)


def test_dart_typed_imports_preserve_library_and_prefix(tmp_path: Path) -> None:
    source = """import 'package:flutter/material.dart';
import 'package:tools/tools.dart' as tools;

void main() {}
"""
    (tmp_path / "main.dart").write_text(source, encoding="utf-8")

    document = next(item for item in _indexer().index(tmp_path).documents if item.evidence.symbol)
    imports = document.evidence.structure.imports

    assert {(item.source, item.kind, item.alias) for item in imports} == {
        ("package:flutter/material.dart", "library", None),
        ("package:tools/tools.dart", "library-prefix", "tools"),
    }


def test_dart_lexical_hygiene_masks_prose_but_preserves_division() -> None:
    source = '''// UserService should never become exact evidence
void main() {
  final ratio = total / count;
  final normal = "Textual UserRepository ${hiddenCall()}";
  final raw = r"RawSecret AnotherToken";
  final triple = """TripleSecret MoreWords""";
}
'''
    lexical = analyze_lexical_source("dart", source)

    assert lexical is not None
    observed = {
        identifier
        for line in lexical.identifiers_by_line
        for identifier in line
    }
    assert {"main", "ratio", "total", "count", "normal", "raw", "triple"} <= observed
    assert {
        "UserService",
        "UserRepository",
        "hiddenCall",
        "RawSecret",
        "AnotherToken",
        "TripleSecret",
        "MoreWords",
    }.isdisjoint(observed)
    assert "total / count" in lexical.masked_content


def test_dart_source_coverage_is_structural_not_textual_only(tmp_path: Path) -> None:
    (tmp_path / "main.dart").write_text("void main() {}\n", encoding="utf-8")

    result = _indexer().index(tmp_path)
    coverage = result.telemetry.source_coverage

    assert coverage.not_included_by_source_kind.get(".dart", 0) == 0
    assert coverage.by_language["dart"].implementation_files == 1
    assert coverage.by_language["dart"].structural_capability_files == 1
    assert coverage.by_language["dart"].textual_only_implementation_files == 0
    assert coverage.by_language["dart"].files_with_symbol_chunks == 1


def test_malformed_dart_type_fails_closed_without_swallowing_later_function() -> None:
    source = """class Broken extends Something

void helper() {
  print('ok');
}
"""
    structure = DartStructuralExtractor().extract_structure(source, path="lib/broken.dart")

    assert "Broken" not in {item.name for item in structure.symbols}
    assert "helper" in {item.name for item in structure.chunk_symbols}


def test_dart_capability_changes_fingerprint_without_global_contract_or_projection_bump() -> None:
    current = _indexer()
    legacy_includes = tuple(item for item in DEFAULT_INCLUDE_PATTERNS if item != "*.dart")
    legacy_registry = default_structural_symbol_extractors()
    legacy_registry.pop("dart")
    legacy = RepositoryIndexer(
        RepositoryIndexConfig(
            repository="acme/flutter",
            branch="main",
            revision="dart-a",
            include_patterns=legacy_includes,
        ),
        symbol_extractors=legacy_registry,
    )

    assert indexing_contract_fingerprint(current) != indexing_contract_fingerprint(legacy)
    assert INDEXING_CONTRACT_VERSION == "13"
    assert SOLR_PROJECTION_VERSION == "2"
