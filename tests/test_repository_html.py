from __future__ import annotations

from pathlib import Path

from agentsorch.knowledge.repository.html import (
    HtmlRepositoryIndexer,
    HtmlStructuralExtractor,
)
from agentsorch.knowledge.repository.index_operations import prepare_repository_index_runtime
from agentsorch.knowledge.repository.indexing import RepositoryIndexConfig, RepositoryIndexer


HTML_SOURCE = '''<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <link rel="stylesheet" href="/css/app.css">
  <link rel="manifest" href="manifest.json">
  <script src="{{ dynamic_script }}"></script>
</head>
<body>
  <div id="outer">
    <div>
      <form id="loginForm" action="/session" method="post" onsubmit="return submitLogin()">
        <button id="save" onclick="validate(); saveForm()">Save</button>
        <a href="/help">Help</a>
        <a href="{{ dynamic_link }}">Dynamic</a>
      </form>
      <script>
        const fake = '<form id="fakeForm" action="/fake">';
        fakeCall();
      </script>
    </div>
  </div>
  <script type="module" src="/js/app.js"></script>
</body>
</html>
'''


def test_html_structure_closes_nested_tags_without_shortening_outer_symbol() -> None:
    structure = HtmlStructuralExtractor().extract_structure(
        HTML_SOURCE,
        path="public/index.html",
    )

    assert structure.language == "html"
    assert structure.module == "public.index"
    assert structure.imports == ("/css/app.css", "manifest.json", "/js/app.js")

    symbols = {item.name: item for item in structure.symbols}
    assert symbols["outer"].symbol_type == "html-element"
    assert symbols["outer"].qualified_name == "public.index#outer"
    assert symbols["outer"].line_start == 9
    assert symbols["outer"].line_end == 21
    assert symbols["loginForm"].symbol_type == "html-form"
    assert symbols["loginForm"].qualified_name == "public.index#loginForm"

    # The nested form remains observed, but only the outer container is safe as
    # a chunk boundary because their line spans overlap.
    assert tuple(item.name for item in structure.chunk_symbols) == ("outer",)
    assert "fakeForm" not in symbols


def test_html_runtime_persists_static_resources_navigation_and_event_calls(
    tmp_path: Path,
) -> None:
    page = tmp_path / "public" / "index.html"
    page.parent.mkdir(parents=True)
    page.write_text(HTML_SOURCE, encoding="utf-8")

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/html",
        branch="main",
        revision="html-source-regression",
    )
    result = runtime.indexer.index(tmp_path)

    assert isinstance(runtime.indexer, HtmlRepositoryIndexer)
    assert isinstance(runtime.indexer.symbol_extractors["html"], HtmlStructuralExtractor)

    documents = [item for item in result.documents if item.path == "public/index.html"]
    assert documents
    assert all(item.language == "html" for item in documents)
    assert all(item.knowledge_type == "code" for item in documents)

    imports = documents[0].evidence.structure.imports
    assert tuple((item.source, item.kind, item.line) for item in imports) == (
        ("/css/app.css", "html-stylesheet", 4),
        ("manifest.json", "html-manifest", 5),
        ("/js/app.js", "html-module-script", 22),
    )
    assert documents[0].evidence.relations.dependencies == (
        "/css/app.css",
        "manifest.json",
        "/js/app.js",
    )

    references = tuple(
        item
        for document in documents
        for item in document.evidence.relations.references
    )
    assert tuple((item.kind, item.target, item.source_symbol) for item in references) == (
        ("html-form-action:post", "/session", "public.index#loginForm"),
        ("html-navigation", "/help", "public.index#loginForm"),
    )

    calls = tuple(
        item
        for document in documents
        for item in document.evidence.relations.calls
    )
    assert tuple((item.callee, item.kind, item.source_symbol) for item in calls) == (
        ("submitLogin", "html_event:submit", "public.index#loginForm"),
        ("validate", "html_event:click", "public.index#save"),
        ("saveForm", "html_event:click", "public.index#save"),
    )
    assert all(item.resolution == "syntax" for item in calls)
    assert all(item.callee != "fakeCall" for item in calls)
    assert result.changes.removal_detection_complete is True

    coverage = result.telemetry.source_coverage.by_language["html"]
    assert coverage.files_read == 1
    assert coverage.implementation_files == 1
    assert coverage.structural_capability_files == 1


def test_html_source_projection_does_not_reparse_chunks_inside_inline_script(
    tmp_path: Path,
) -> None:
    page = tmp_path / "public" / "chunked.html"
    page.parent.mkdir(parents=True)
    source = '''<!DOCTYPE html>
<html>
<body>
<script>
const one = 1;
const two = 2;
const fake = '<form id="fakeForm" action="/fake" onclick="fakeCall()">';
const three = 3;
const four = 4;
</script>
<a href="/real">Real</a>
</body>
</html>
'''
    page.write_text(source, encoding="utf-8")

    indexer = HtmlRepositoryIndexer(
        RepositoryIndexConfig(
            repository="acme/html-chunks",
            branch="main",
            revision="html-chunk-state-regression",
            max_chunk_lines=4,
            chunk_overlap_lines=1,
        ),
        symbol_extractors={"html": HtmlStructuralExtractor()},
    )
    result = indexer.index(tmp_path)
    documents = [item for item in result.documents if item.path == "public/chunked.html"]

    assert len(documents) > 1
    assert all("fakeForm" not in document.symbols for document in documents)
    references = tuple(
        item
        for document in documents
        for item in document.evidence.relations.references
    )
    calls = tuple(
        item
        for document in documents
        for item in document.evidence.relations.calls
    )
    assert tuple(item.target for item in references) == ("/real",)
    assert all(item.callee != "fakeCall" for item in calls)


def test_html_source_policy_keeps_docs_as_documentation_and_excludes_build_output(
    tmp_path: Path,
) -> None:
    public = tmp_path / "public" / "legacy.htm"
    docs = tmp_path / "docs" / "guide.html"
    generated = tmp_path / "build" / "generated.html"
    public.parent.mkdir(parents=True)
    docs.parent.mkdir(parents=True)
    generated.parent.mkdir(parents=True)
    public.write_text("<main id='legacy'>Legacy</main>\n", encoding="utf-8")
    docs.write_text("<article id='guide'>Guide</article>\n", encoding="utf-8")
    generated.write_text("<main id='generated'>Generated</main>\n", encoding="utf-8")

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/html-policy",
        branch="main",
        revision="html-policy-regression",
    )
    result = runtime.indexer.index(tmp_path)
    by_path = {item.path: item for item in result.documents}

    assert by_path["public/legacy.htm"].language == "html"
    assert by_path["public/legacy.htm"].knowledge_type == "code"
    assert by_path["docs/guide.html"].language == "html"
    assert by_path["docs/guide.html"].knowledge_type == "documentation"
    assert "build/generated.html" not in by_path


def test_html_enrichment_respects_repository_extractor_policy(tmp_path: Path) -> None:
    page = tmp_path / "public" / "index.html"
    policy = tmp_path / ".agentsorch" / "indexing.yaml"
    page.parent.mkdir(parents=True)
    policy.parent.mkdir(parents=True)
    page.write_text(HTML_SOURCE, encoding="utf-8")
    policy.write_text(
        "version: 1\nextractors:\n  enabled:\n    - python\n",
        encoding="utf-8",
    )

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/html-policy-disable",
        branch="main",
        revision="html-policy-disable-regression",
    )
    result = runtime.indexer.index(tmp_path)
    documents = [item for item in result.documents if item.path == "public/index.html"]

    assert "html" not in runtime.indexer.symbol_extractors
    assert documents
    assert all(item.language == "html" for item in documents)
    assert all(item.evidence.symbol is None for item in documents)
    assert all(not item.evidence.structure.imports for item in documents)
    assert all(not item.evidence.relations.references for item in documents)
    assert all(not item.evidence.relations.calls for item in documents)


def test_plain_repository_indexer_now_includes_html_even_without_rich_extractor(
    tmp_path: Path,
) -> None:
    page = tmp_path / "index.html"
    page.write_text("<main id='app'>Hello</main>\n", encoding="utf-8")

    indexer = RepositoryIndexer(
        RepositoryIndexConfig(
            repository="acme/plain-html",
            branch="main",
            revision="plain-html-regression",
        )
    )
    result = indexer.index(tmp_path)

    assert len(result.documents) == 1
    assert result.documents[0].language == "html"
    assert result.documents[0].knowledge_type == "code"
