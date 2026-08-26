from __future__ import annotations

from pathlib import Path

from agentsorch.knowledge.repository.groovy import GroovyStructuralExtractor
from agentsorch.knowledge.repository.index_contract import indexing_contract_fingerprint
from agentsorch.knowledge.repository.indexing import (
    DEFAULT_INCLUDE_PATTERNS,
    RepositoryIndexConfig,
    RepositoryIndexer,
)
from agentsorch.knowledge.repository.structure import default_structural_symbol_extractors


def _indexer() -> RepositoryIndexer:
    return RepositoryIndexer(
        RepositoryIndexConfig(
            repository="example/groovy",
            branch="main",
            revision="rev-a",
        ),
        symbol_extractors=default_structural_symbol_extractors(),
        clock=lambda: "2026-08-23T03:00:00+00:00",
        timer=lambda: 1.0,
    )


def test_groovy_script_extracts_imports_functions_and_simple_variables() -> None:
    source = """\
package example.catalog

import example.catalog.ProductModel
import static example.search.QueryBuilder.query

execute()

def region = "hidden prose identifier"
final String VERSION = "Staged"
ProductModel currentProduct = productService.getProduct("sku")

def execute() {
    def localOnly = "not top level"
    updateProduct(currentProduct)
}

def updateProduct(ProductModel product, boolean force = false) {
    product.items.each { item ->
        println item.code
    }
}
"""

    structure = GroovyStructuralExtractor().extract_structure(source, path="scripts/catalog.groovy")
    symbols = {item.name: item for item in structure.symbols}

    assert structure.language == "groovy"
    assert structure.package == "example.catalog"
    assert structure.imports == (
        "example.catalog.ProductModel",
        "example.search.QueryBuilder.query",
    )
    assert set(symbols) == {"region", "VERSION", "currentProduct", "execute", "updateProduct"}
    assert symbols["execute"].symbol_type == "function"
    assert symbols["updateProduct"].parameters == ("product", "force")
    assert symbols["region"].symbol_type == "variable"
    assert symbols["VERSION"].symbol_type == "constant"
    assert "localOnly" not in symbols
    assert "item" not in symbols


def test_groovy_class_extracts_direct_methods_but_not_nested_closures() -> None:
    source = """\
package example.jobs

class CatalogJob {
    private final Object client

    CatalogJob(Object client) {
        this.client = client
    }

    protected def runJob(List<String> ids) {
        ids.each { id ->
            client.load(id)
        }
    }
}
"""

    structure = GroovyStructuralExtractor().extract_structure(source, path="src/CatalogJob.groovy")
    members = {
        item.name: item
        for item in structure.symbols
        if item.container == "CatalogJob"
    }

    assert [item.name for item in structure.chunk_symbols] == ["CatalogJob"]
    assert set(members) == {"CatalogJob", "runJob"}
    assert members["CatalogJob"].symbol_type == "constructor"
    assert members["runJob"].symbol_type == "method"
    assert members["runJob"].visibility == "protected"
    assert members["runJob"].parameters == ("ids",)
    assert "id" not in members


def test_repository_indexes_groovy_with_structural_and_lexical_evidence(tmp_path: Path) -> None:
    target = tmp_path / "scripts/repair.groovy"
    target.parent.mkdir(parents=True)
    target.write_text(
        "import example.ProductService\n"
        "// proseShouldNotBecomeExactIdentifier\n"
        "def execute() {\n"
        "  def message = 'stringShouldNotBecomeExactIdentifier'\n"
        "  productService.repair()\n"
        "}\n",
        encoding="utf-8",
    )

    result = _indexer().index(tmp_path)
    documents = [item for item in result.documents if item.path == "scripts/repair.groovy"]

    assert documents
    assert {item.language for item in documents} == {"groovy"}
    assert {item.knowledge_type for item in documents} == {"code"}
    assert any(
        item.evidence.symbol is not None and item.evidence.symbol.name == "execute"
        for item in documents
    )
    assert all(
        item.metadata["symbol_extractor"] == "GroovyStructuralExtractor"
        for item in documents
    )
    identifiers = {
        identifier
        for document in result.documents
        for identifier in document.evidence.lexical.exact_identifiers
    }
    assert "productService" in identifiers
    assert "repair" in identifiers
    assert "proseShouldNotBecomeExactIdentifier" not in identifiers
    assert "stringShouldNotBecomeExactIdentifier" not in identifiers


def test_groovy_multiline_strings_do_not_create_exact_identifiers(tmp_path: Path) -> None:
    target = tmp_path / "query.groovy"
    target.write_text(
        "def execute() {\n"
        "  def query = '''\n"
        "    fakeIdentifierInsideTripleSingle\n"
        "  '''\n"
        "  def interpolated = \"\"\"\n"
        "    fakeIdentifierInsideTripleDouble\n"
        "  \"\"\"\n"
        "  realService.execute()\n"
        "}\n",
        encoding="utf-8",
    )

    result = _indexer().index(tmp_path)
    identifiers = {
        identifier
        for document in result.documents
        for identifier in document.evidence.lexical.exact_identifiers
    }

    assert {"realService", "execute"} <= identifiers
    assert "fakeIdentifierInsideTripleSingle" not in identifiers
    assert "fakeIdentifierInsideTripleDouble" not in identifiers


def test_groovy_slashy_literals_do_not_leak_exact_identifiers(tmp_path: Path) -> None:
    target = tmp_path / "slashy.groovy"
    target.write_text(
        "def execute() {\n"
        "  def slashy = /fakeIdentifierInsideSlashy/\n"
        "  def dollarSlashy = $/fakeIdentifierInsideDollarSlashy/$\n"
        "  realService.execute()\n"
        "}\n",
        encoding="utf-8",
    )

    result = _indexer().index(tmp_path)
    identifiers = {
        identifier
        for document in result.documents
        for identifier in document.evidence.lexical.exact_identifiers
    }

    assert {"realService", "execute"} <= identifiers
    assert "fakeIdentifierInsideSlashy" not in identifiers
    assert "fakeIdentifierInsideDollarSlashy" not in identifiers


def test_malformed_groovy_type_does_not_consume_later_script_function() -> None:
    source = """\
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


def test_groovy_capability_participates_in_indexing_fingerprint() -> None:
    current = _indexer()
    without_groovy_includes = tuple(
        item for item in DEFAULT_INCLUDE_PATTERNS if item != "*.groovy"
    )
    without_groovy_registry = default_structural_symbol_extractors()
    without_groovy_registry.pop("groovy")
    without_groovy = RepositoryIndexer(
        RepositoryIndexConfig(
            repository="example/groovy",
            branch="main",
            revision="rev-a",
            include_patterns=without_groovy_includes,
        ),
        symbol_extractors=without_groovy_registry,
    )

    assert indexing_contract_fingerprint(current) != indexing_contract_fingerprint(without_groovy)
