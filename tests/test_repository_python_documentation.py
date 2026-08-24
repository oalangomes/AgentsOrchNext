from __future__ import annotations

from pathlib import Path

from agentsorch.knowledge.repository.documentation import (
    DocumentationParameterEvidence,
    DocumentationThrowsEvidence,
)
from agentsorch.knowledge.repository.evidence import extract_source_structure
from agentsorch.knowledge.repository.indexing import RepositoryIndexConfig, RepositoryIndexer
from agentsorch.knowledge.repository.python_documentation import (
    extract_python_docstring_evidence,
)
from agentsorch.knowledge.repository.structure import (
    PythonStructuralExtractor,
    default_structural_symbol_extractors,
)


SOURCE = '''\
"""User service module.

Owns user lookup behavior.
"""

class UserService:
    """Load user-facing data."""

    def load(self, user_id: int) -> str:
        """Load one user.

        Args:
            user_id (int): Stable user identifier

        Returns:
            str: User display name

        Raises:
            ValueError: Invalid user identifier
        """
        return str(user_id)


def normalize(value: str) -> str:
    """Normalize one value.

    :param str value: raw input value
    :returns: normalized value
    :rtype: str
    :raises ValueError: invalid value
    """
    return value.strip()
'''


def test_python_docstrings_preserve_module_class_method_and_function_ownership() -> None:
    structure = extract_source_structure(
        PythonStructuralExtractor(),
        SOURCE,
        path="src/app/services/users.py",
    )

    assert structure is not None
    by_owner = {item.source_symbol: item for item in structure.documentation}
    assert set(by_owner) == {
        "app.services.users",
        "app.services.users.UserService",
        "app.services.users.UserService.load",
        "app.services.users.normalize",
    }
    assert by_owner["app.services.users"].summary == "User service module."
    assert by_owner["app.services.users.UserService"].summary == "Load user-facing data."

    method = by_owner["app.services.users.UserService.load"]
    assert method.kind == "python-docstring"
    assert method.summary == "Load one user."
    assert method.parameters == (
        DocumentationParameterEvidence(
            name="user_id",
            description="Stable user identifier",
        ),
    )
    assert method.returns == "str: User display name"
    assert method.throws == (
        DocumentationThrowsEvidence(
            name="ValueError",
            description="Invalid user identifier",
        ),
    )

    function = by_owner["app.services.users.normalize"]
    assert function.parameters == (
        DocumentationParameterEvidence(name="value", description="raw input value"),
    )
    assert function.returns == "str: normalized value"
    assert function.throws == (
        DocumentationThrowsEvidence(name="ValueError", description="invalid value"),
    )


def test_python_docstring_requires_first_statement_string_literal() -> None:
    source = '''\
def documented():
    """Real docstring."""
    return 1


def not_documented():
    value = 1
    """A string later in the body is not __doc__."""
    return value
'''
    structure = PythonStructuralExtractor().extract_structure(
        source,
        path="src/example.py",
    )

    evidence = extract_python_docstring_evidence(
        source,
        structure.symbols,
        module=structure.module,
    )

    assert tuple(item.source_symbol for item in evidence) == ("example.documented",)
    assert evidence[0].summary == "Real docstring."


def test_python_docstring_extraction_fails_closed_for_invalid_python() -> None:
    assert extract_python_docstring_evidence(
        'def broken(:\n    """not trustworthy"""\n',
        (),
        module="broken",
    ) == ()


def test_repository_indexer_attaches_module_doc_only_to_its_source_lines_chunk(
    tmp_path: Path,
) -> None:
    source = tmp_path / "src" / "app" / "services" / "users.py"
    source.parent.mkdir(parents=True)
    source.write_text(SOURCE, encoding="utf-8")

    indexer = RepositoryIndexer(
        RepositoryIndexConfig(
            repository="acme/users",
            branch="main",
            revision="python-docstrings-regression",
        ),
        symbol_extractors=default_structural_symbol_extractors(),
    )
    result = indexer.index(tmp_path)

    documents = [item for item in result.documents if item.path == "src/app/services/users.py"]
    assert documents
    module_documents = [
        item
        for item in documents
        if any(
            doc.source_symbol == "app.services.users"
            for doc in item.evidence.documentation
        )
    ]
    assert module_documents
    assert all(item.metadata["chunk_strategy"] == "source-lines" for item in module_documents)

    class_document = next(item for item in documents if "UserService" in item.symbols)
    class_owners = {item.source_symbol for item in class_document.evidence.documentation}
    assert "app.services.users" not in class_owners
    assert class_owners == {
        "app.services.users.UserService",
        "app.services.users.UserService.load",
    }

    function_document = next(item for item in documents if "normalize" in item.symbols)
    assert tuple(
        item.source_symbol for item in function_document.evidence.documentation
    ) == ("app.services.users.normalize",)
    assert result.changes.removal_detection_complete is True
