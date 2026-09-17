"""Expose captured child-process diagnostics for disposable Benchmark 006-family runs."""

from __future__ import annotations

import subprocess
import sys
from typing import Any

_ORIGINAL_RUN = subprocess.run


def _diagnostic_run(*popenargs: Any, **kwargs: Any) -> subprocess.CompletedProcess[Any]:
    try:
        return _ORIGINAL_RUN(*popenargs, **kwargs)
    except subprocess.CalledProcessError as exc:
        command = exc.cmd if isinstance(exc.cmd, str) else " ".join(map(str, exc.cmd))
        sys.stderr.write(f"\n[benchmark-child-failure] command: {command}\n")
        if exc.stdout:
            sys.stderr.write("[benchmark-child-stdout]\n")
            sys.stderr.write(str(exc.stdout))
            if not str(exc.stdout).endswith("\n"):
                sys.stderr.write("\n")
        if exc.stderr:
            sys.stderr.write("[benchmark-child-stderr]\n")
            sys.stderr.write(str(exc.stderr))
            if not str(exc.stderr).endswith("\n"):
                sys.stderr.write("\n")
        raise


subprocess.run = _diagnostic_run
