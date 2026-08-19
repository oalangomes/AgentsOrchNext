from __future__ import annotations

from pathlib import Path

import pr62_remediation as remediation


_GENERIC_GAP_SIGNATURE = '''        state: CanonicalDemandState,
        stage: StageInstance,
        result: ExecutionResult,
        run_id: str,
'''


def exact_replace(path: str, old: str, new: str) -> None:
    target = Path(path)
    text = target.read_text(encoding="utf-8")
    count = text.count(old)
    if count == 1:
        target.write_text(text.replace(old, new), encoding="utf-8")
        return
    if path == "src/agentsorch/lifecycle_slice01.py" and old == _GENERIC_GAP_SIGNATURE:
        prefix = '''    def _record_gap_candidates(
        self,
        repository: DemandRepository,
'''
        needle = prefix + old
        replacement = prefix + new
        qualified_count = text.count(needle)
        if qualified_count != 1:
            raise RuntimeError(
                f"{path}: expected one qualified _record_gap_candidates signature, "
                f"found {qualified_count}"
            )
        target.write_text(text.replace(needle, replacement), encoding="utf-8")
        return
    raise RuntimeError(f"{path}: expected one replacement, found {count}")


remediation.replace_once = exact_replace
remediation.patch_runtime()
remediation.patch_schema()
remediation.patch_tests()
remediation.patch_exec_plan()
