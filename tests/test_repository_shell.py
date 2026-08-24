from __future__ import annotations

from pathlib import Path

from agentsorch.knowledge.repository.index_operations import prepare_repository_index_runtime
from agentsorch.knowledge.repository.indexing import RepositoryIndexConfig
from agentsorch.knowledge.repository.shell import (
    ShellRepositoryIndexer,
    ShellStructuralExtractor,
)
from agentsorch.knowledge.repository.shell_lexical import (
    extract_shell_commands,
    extract_shell_static_sources,
)


SHELL_SOURCE = r'''#!/usr/bin/env bash
export APP_ENV=prod
MODE=${1:-api}
source scripts/common.sh
. 'scripts/colors.sh'
source "$DYNAMIC_ROOT/common.sh"

deploy() {
  local target="$1"
  docker compose pull
  git status --short
  echo "fake() { rm -rf /; }"
  cat <<'EOF'
hidden() {
  curl bad.example
}
EOF
}

function cleanup {
  rm -rf build
}

deploy
'''


def test_shell_structure_extracts_functions_assignments_exports_and_static_sources() -> None:
    structure = ShellStructuralExtractor().extract_structure(
        SHELL_SOURCE,
        path="scripts/deploy.sh",
    )

    assert structure.language == "shell"
    assert structure.module == "scripts.deploy"
    assert tuple((item.name, item.symbol_type) for item in structure.symbols) == (
        ("APP_ENV", "variable"),
        ("MODE", "variable"),
        ("deploy", "function"),
        ("cleanup", "function"),
    )
    assert structure.imports == ("scripts/common.sh", "scripts/colors.sh")
    assert structure.exports == ("APP_ENV",)

    app_env = next(item for item in structure.symbols if item.name == "APP_ENV")
    assert app_env.visibility == "exported"
    assert app_env.modifiers == ("export",)
    assert app_env.signature == "export APP_ENV=..."

    deploy = next(item for item in structure.symbols if item.name == "deploy")
    assert deploy.qualified_name == "scripts.deploy.deploy"
    assert deploy.signature == "deploy()"

    assert all(item.name not in {"fake", "hidden"} for item in structure.symbols)


def test_shell_lexical_evidence_rejects_dynamic_source_and_heredoc_commands() -> None:
    assert extract_shell_static_sources(SHELL_SOURCE) == (
        ("scripts/common.sh", 4),
        ("scripts/colors.sh", 5),
    )

    commands = extract_shell_commands(SHELL_SOURCE, line_start=1)
    assert commands == (
        ("docker", 10),
        ("git", 11),
        ("echo", 12),
        ("cat", 13),
        ("rm", 21),
        ("deploy", 24),
    )
    assert all(command not in {"curl", "fake", "hidden"} for command, _ in commands)


def test_shell_repository_indexer_persists_typed_imports_and_command_calls(
    tmp_path: Path,
) -> None:
    script = tmp_path / "scripts" / "deploy.sh"
    script.parent.mkdir(parents=True)
    script.write_text(SHELL_SOURCE, encoding="utf-8")

    indexer = ShellRepositoryIndexer(
        RepositoryIndexConfig(
            repository="acme/shell",
            branch="main",
            revision="shell-structural-regression",
        ),
        symbol_extractors={"shell": ShellStructuralExtractor()},
    )
    result = indexer.index(tmp_path)

    documents = [item for item in result.documents if item.path == "scripts/deploy.sh"]
    assert documents
    assert all(item.language == "shell" for item in documents)
    assert all(
        tuple(
            (item.source, item.kind, item.line)
            for item in document.evidence.structure.imports
        )
        == (
            ("scripts/common.sh", "source", 4),
            ("scripts/colors.sh", "source", 5),
        )
        for document in documents
    )
    assert all(
        document.evidence.relations.dependencies
        == ("scripts/common.sh", "scripts/colors.sh")
        for document in documents
    )

    symbols = {
        document.evidence.symbol.name: document.evidence.symbol.kind
        for document in documents
        if document.evidence.symbol is not None
    }
    assert symbols == {
        "APP_ENV": "variable",
        "MODE": "variable",
        "deploy": "function",
        "cleanup": "function",
    }

    calls = tuple(
        call
        for document in documents
        for call in document.evidence.relations.calls
    )
    observed = tuple((item.callee, item.line, item.kind) for item in calls)
    assert observed == (
        ("docker", 10, "shell_command"),
        ("git", 11, "shell_command"),
        ("echo", 12, "shell_command"),
        ("cat", 13, "shell_command"),
        ("rm", 21, "shell_command"),
        ("deploy", 24, "shell_command"),
    )
    assert all(item.resolution == "syntax" for item in calls)
    assert all(item.callee not in {"curl", "fake", "hidden"} for item in calls)

    deploy_callers = {
        item.source_symbol for item in calls if item.callee in {"docker", "git", "echo", "cat"}
    }
    assert deploy_callers == {"scripts.deploy.deploy"}
    top_level = next(item for item in calls if item.callee == "deploy")
    assert top_level.source_symbol == "scripts.deploy"
    assert result.changes.removal_detection_complete is True


def test_repository_runtime_enables_shell_structural_semantics(tmp_path: Path) -> None:
    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/runtime",
        branch="main",
        revision="shell-runtime-regression",
    )

    assert isinstance(runtime.indexer, ShellRepositoryIndexer)
    assert isinstance(runtime.indexer.symbol_extractors["shell"], ShellStructuralExtractor)


def test_repository_policy_can_disable_shell_semantic_enrichment(tmp_path: Path) -> None:
    policy = tmp_path / ".agentsorch" / "indexing.yaml"
    policy.parent.mkdir(parents=True)
    policy.write_text(
        "version: 1\nextractors:\n  enabled:\n    - python\n",
        encoding="utf-8",
    )
    script = tmp_path / "disabled.sh"
    script.write_text("source scripts/common.sh\necho hello\n", encoding="utf-8")

    runtime = prepare_repository_index_runtime(
        tmp_path,
        repository="acme/policy",
        branch="main",
        revision="shell-disabled-regression",
    )
    result = runtime.indexer.index(tmp_path)
    document = next(item for item in result.documents if item.path == "disabled.sh")

    assert "shell" not in runtime.indexer.symbol_extractors
    assert document.evidence.symbol is None
    assert document.evidence.structure.imports == ()
    assert document.evidence.relations.calls == ()
