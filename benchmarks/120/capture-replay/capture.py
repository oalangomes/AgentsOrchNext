#!/usr/bin/env python3
"""Persist one already-acquired candidate pool for benchmark #120 replay."""

from __future__ import annotations

import argparse
from pathlib import Path

from harness import capture_snapshot, load_json, write_json


def _args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def main() -> int:
    args = _args()
    capture = capture_snapshot(load_json(args.snapshot), load_json(args.manifest))
    write_json(args.output, capture)
    print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
