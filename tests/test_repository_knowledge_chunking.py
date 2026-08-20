from __future__ import annotations

from pathlib import Path

from agentsorch.knowledge.repository.indexing import RepositoryIndexConfig, RepositoryIndexer
from agentsorch.knowledge.repository.knowledge_chunking import chunks_for_knowledge


def test_markdown_chunks_by_heading_boundaries_without_overlap() -> None:
    content = (
        "intro\n"
        "# Overview\n"
        "overview body\n"
        "## Details\n"
        "details body\n"
        "# Next\n"
        "next body\n"
    )

    chunks = chunks_for_knowledge(
        content,
        language="markdown",
        knowledge_type="documentation",
        max_lines=160,
        overlap=20,
    )

    assert [(item.line_start, item.line_end) for item in chunks] == [
        (1, 1),
        (2, 3),
        (4, 5),
        (6, 7),
    ]
    assert [item.strategy for item in chunks] == [
        "markdown-preamble",
        "markdown-heading",
        "markdown-heading",
        "markdown-heading",
    ]
    assert chunks[1].discriminator.startswith("markdown:heading:1:Overview:")
    assert chunks[2].discriminator.startswith("markdown:heading:2:Details:")


def test_json_chunks_top_level_object_members_and_preserves_envelope() -> None:
    content = (
        "{\n"
        '  "name": "demo",\n'
        '  "scripts": {\n'
        '    "test": "pytest"\n'
        "  },\n"
        '  "dependencies": {\n'
        '    "lib": "1.0"\n'
        "  }\n"
        "}\n"
    )

    chunks = chunks_for_knowledge(
        content,
        language="json",
        knowledge_type="configuration",
        max_lines=160,
        overlap=20,
    )

    assert [(item.line_start, item.line_end) for item in chunks] == [
        (1, 1),
        (2, 2),
        (3, 5),
        (6, 8),
        (9, 9),
    ]
    assert [item.strategy for item in chunks] == [
        "json-object",
        "json-key",
        "json-key",
        "json-key",
        "json-object",
    ]
    assert "json:key:name:" in chunks[1].discriminator
    assert "json:key:scripts:" in chunks[2].discriminator
    assert "json:key:dependencies:" in chunks[3].discriminator


def test_yaml_chunks_top_level_keys_and_keeps_document_marker() -> None:
    content = (
        "---\n"
        "service:\n"
        "  port: 8080\n"
        "database:\n"
        "  host: localhost\n"
    )

    chunks = chunks_for_knowledge(
        content,
        language="yaml",
        knowledge_type="configuration",
        max_lines=160,
        overlap=20,
    )

    assert [(item.line_start, item.line_end) for item in chunks] == [
        (1, 1),
        (2, 3),
        (4, 5),
    ]
    assert [item.strategy for item in chunks] == [
        "yaml-document",
        "yaml-key",
        "yaml-key",
    ]
    assert "yaml:key:service:" in chunks[1].discriminator
    assert "yaml:key:database:" in chunks[2].discriminator


def test_xml_chunks_direct_root_children_and_preserves_envelope() -> None:
    content = (
        "<beans>\n"
        '  <bean id="first">\n'
        '    <property name="enabled" value="true"/>\n'
        "  </bean>\n"
        '  <bean id="second"/>\n'
        "</beans>\n"
    )

    chunks = chunks_for_knowledge(
        content,
        language="xml",
        knowledge_type="configuration",
        max_lines=160,
        overlap=20,
    )

    assert [(item.line_start, item.line_end) for item in chunks] == [
        (1, 1),
        (2, 4),
        (5, 5),
        (6, 6),
    ]
    assert [item.strategy for item in chunks] == [
        "xml-envelope",
        "xml-element",
        "xml-element",
        "xml-envelope",
    ]
    assert "xml:element:bean:occurrence:0" in chunks[1].discriminator
    assert "xml:element:bean:occurrence:1" in chunks[2].discriminator


def test_malformed_structured_configuration_falls_back_to_line_windows() -> None:
    content = "{\n  invalid json\n}\n"

    chunks = chunks_for_knowledge(
        content,
        language="json",
        knowledge_type="configuration",
        max_lines=2,
        overlap=0,
    )

    assert [(item.line_start, item.line_end) for item in chunks] == [(1, 2), (3, 3)]
    assert all(item.strategy == "lines" for item in chunks)


def test_repository_indexer_routes_each_knowledge_type_to_its_chunk_strategy(
    tmp_path: Path,
) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "config").mkdir()
    (tmp_path / "src" / "service.py").write_text(
        "def serve():\n    return True\n",
        encoding="utf-8",
    )
    (tmp_path / "tests" / "test_service.py").write_text(
        "def test_serve():\n    assert True\n",
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text(
        "# Overview\ntext\n## Usage\nmore\n",
        encoding="utf-8",
    )
    (tmp_path / "config" / "application.yml").write_text(
        "service:\n  port: 8080\ndatabase:\n  host: localhost\n",
        encoding="utf-8",
    )

    result = RepositoryIndexer(
        RepositoryIndexConfig(
            repository="acme/demo",
            branch="main",
            revision="rev-a",
        ),
        clock=lambda: "2026-08-19T19:30:00+00:00",
        timer=lambda: 1.0,
    ).index(tmp_path)

    strategies_by_path = {
        path: {str(item.metadata["chunk_strategy"]) for item in result.documents if item.path == path}
        for path in {item.path for item in result.documents}
    }

    assert strategies_by_path["src/service.py"] == {"source-symbol"}
    assert strategies_by_path["tests/test_service.py"] == {"source-symbol"}
    assert strategies_by_path["README.md"] == {"markdown-heading"}
    assert strategies_by_path["config/application.yml"] == {"yaml-key"}
