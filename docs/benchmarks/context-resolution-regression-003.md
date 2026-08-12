# Context Resolution regression fixture (Benchmark 003)

## Purpose

`tests/test_context_resolution_v2.py` contains a frozen, synthetic GitHub Issue
graph modeled on the two real Benchmark 003 gates. An injected in-memory client
replaces GitHub transport, so CI never needs a token, network access, the
private NeuroTrack repository or an executor.

Run both gates with:

```bash
pytest -q tests/test_context_resolution_v2.py -k benchmark_003
```

## Gate A — explicit reference

The prompt includes `#1387`. The regression requires one direct fetch,
suppresses semantic discovery, follows six bounded dependency edges and
selects seven issue sources. The frozen ground truth is `#1385/#1386/#1387`:

- Context Recall: `1.0`;
- Context Precision: `3/7`;
- unresolved references: zero.

## Gate B — discovery without an ID

The original shape of the prompt contains no issue number. One in-memory
search discovers `#1387` plus two related implementation issues; dependency
traversal performs six direct fetches and selects nine issue sources:

- Context Recall: `1.0`;
- Context Precision: `1/3`;
- critical markers include `grant`, `medications:read`, cursor, periods
  `30/180` and pagination `20/50`.

These tests are pre-executor regressions. `executor_escaped` is asserted as zero
because no executor runs; they do not claim an end-to-end Context Escape Rate.
