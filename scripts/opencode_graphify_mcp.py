"""Launch the locally installed Graphify MCP server for OpenCode development.

This helper intentionally discovers the Python interpreter from the installed
`graphify` console script instead of trusting a repository-controlled interpreter
path. It is development tooling only.
"""

from __future__ import annotations

import os
from pathlib import Path
import shlex
import shutil
import sys
from typing import NoReturn


def _die(message: str) -> NoReturn:
    print(f"OpenCode Graphify MCP launcher: {message}", file=sys.stderr)
    raise SystemExit(2)


def _graphify_python() -> str:
    executable = shutil.which("graphify")
    if executable is None:
        _die("graphify is not on PATH; install graphifyy with MCP support")

    path = Path(executable)
    try:
        first_line = path.read_text(encoding="utf-8", errors="ignore").splitlines()[0]
    except (OSError, IndexError):
        _die(f"cannot inspect graphify launcher: {path}")

    if not first_line.startswith("#!"):
        _die(
            "graphify launcher has no Python shebang; install graphifyy through "
            "uv/pipx/pip or configure Graphify MCP manually"
        )

    argv = shlex.split(first_line[2:].strip())
    if not argv:
        _die(f"invalid graphify launcher shebang: {first_line!r}")

    interpreter = argv[0]
    if not Path(interpreter).is_file():
        _die(f"graphify Python interpreter does not exist: {interpreter}")

    return interpreter


def main() -> int:
    graph_path = Path("graphify-out/graph.json")
    if not graph_path.is_file():
        _die("graphify-out/graph.json is missing; build/update the graph first")

    interpreter = _graphify_python()
    argv = [
        interpreter,
        "-m",
        "graphify.serve",
        str(graph_path),
    ]
    os.execv(interpreter, argv)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
