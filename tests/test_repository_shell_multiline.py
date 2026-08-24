from __future__ import annotations

from agentsorch.knowledge.repository.shell import ShellStructuralExtractor


def test_shell_multiline_function_headers_are_structural() -> None:
    source = """\
first()
{
  echo first
}

function second
{
  echo second
}
"""

    structure = ShellStructuralExtractor().extract_structure(
        source,
        path="scripts/functions.sh",
    )

    assert tuple(
        (item.name, item.line_start, item.line_end)
        for item in structure.chunk_symbols
    ) == (
        ("first", 1, 4),
        ("second", 6, 9),
    )
