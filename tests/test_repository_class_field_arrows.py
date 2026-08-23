from __future__ import annotations

from pathlib import Path

from agentsorch.knowledge.backends.solr import SOLR_PROJECTION_VERSION
from agentsorch.knowledge.repository.index_contract import INDEXING_CONTRACT_VERSION
from agentsorch.knowledge.repository.indexing import RepositoryIndexConfig, RepositoryIndexer
from agentsorch.knowledge.repository.structure import (
    JavaScriptTypeScriptStructuralExtractor,
    default_structural_symbol_extractors,
)


def _indexer() -> RepositoryIndexer:
    return RepositoryIndexer(
        RepositoryIndexConfig(
            repository="example/repo",
            branch="main",
            revision="rev-a",
        ),
        symbol_extractors=default_structural_symbol_extractors(),
        clock=lambda: "2026-08-22T23:50:00+00:00",
        timer=lambda: 1.0,
    )


def test_js_class_field_arrows_are_methods_but_scalar_fields_are_not() -> None:
    content = """\
class CadastroLancamentos extends React.Component {
  state = { ready: true };

  constructor() {
    super();
  }

  submit = () => {
    return this.service.save();
  }

  handleChange = (event) => this.setState(event);

  render() {
    const ids = this.items.map(item => item.id);
    return ids;
  }
}
"""

    structure = JavaScriptTypeScriptStructuralExtractor("javascript").extract_structure(
        content,
        path="src/views/CadastroLancamentos.js",
    )
    members = {
        item.name: item
        for item in structure.symbols
        if item.container == "CadastroLancamentos"
    }

    assert set(members) == {"constructor", "submit", "handleChange", "render"}
    assert members["submit"].symbol_type == "method"
    assert members["submit"].parameters == ()
    assert members["handleChange"].symbol_type == "method"
    assert members["handleChange"].parameters == ("event",)
    assert "state" not in members
    assert "item" not in members
    assert [item.name for item in structure.chunk_symbols] == ["CadastroLancamentos"]


def test_ts_class_field_arrow_preserves_visibility_async_and_parameters() -> None:
    content = """\
export class Loader {
  private load = async (id: string) => {
    return this.client.get(id);
  }

  readonly normalize = (value: string) => value.trim();
  public label = 'loader';
}
"""

    structure = JavaScriptTypeScriptStructuralExtractor("typescript").extract_structure(
        content,
        path="src/Loader.ts",
    )
    members = {
        item.name: item
        for item in structure.symbols
        if item.container == "Loader"
    }

    assert set(members) == {"load", "normalize"}
    assert members["load"].visibility == "private"
    assert members["load"].parameters == ("id",)
    assert members["load"].modifiers == ("private", "async")
    assert members["normalize"].parameters == ("value",)
    assert members["normalize"].modifiers == ("readonly",)
    assert "label" not in members


def test_repository_class_chunk_exposes_arrow_members_without_new_chunks(tmp_path: Path) -> None:
    target = tmp_path / "src/views/lancamentos/cadastro-lancamentos.js"
    target.parent.mkdir(parents=True)
    target.write_text(
        "class CadastroLancamentos extends React.Component {\n"
        "  state = { atualizando: false };\n"
        "  /** Submit the current lancamento. */\n"
        "  submit = () => { return this.service.salvar(); };\n"
        "  atualizar = () => this.service.atualizar();\n"
        "  handleChange = (event) => { this.setState(event); };\n"
        "  render() { return null; }\n"
        "}\n"
        "export default CadastroLancamentos;\n",
        encoding="utf-8",
    )

    documents = _indexer().index(tmp_path).documents
    class_documents = [
        item
        for item in documents
        if item.evidence.symbol is not None
        and item.evidence.symbol.name == "CadastroLancamentos"
    ]

    assert len(class_documents) == 1
    document = class_documents[0]
    assert [item.name for item in document.evidence.behavior.methods] == [
        "submit",
        "atualizar",
        "handleChange",
        "render",
    ]
    assert [item.source_symbol.rsplit(".", 1)[-1] for item in document.evidence.documentation] == [
        "submit"
    ]
    assert not any(
        item.evidence.symbol is not None
        and item.evidence.symbol.name in {"submit", "atualizar", "handleChange"}
        for item in documents
    )


def test_nested_arrow_inside_method_is_not_promoted_to_class_method() -> None:
    content = """\
class Example {
  render() {
    return this.items.map(item => item.id);
  }
}
"""

    structure = JavaScriptTypeScriptStructuralExtractor("javascript").extract_structure(
        content,
        path="src/Example.js",
    )
    member_names = {
        item.name for item in structure.symbols if item.container == "Example"
    }

    assert member_names == {"render"}


def test_class_field_arrow_evolution_uses_contract_11_and_projection_2() -> None:
    assert int(INDEXING_CONTRACT_VERSION) >= 11
    assert SOLR_PROJECTION_VERSION == "2"
