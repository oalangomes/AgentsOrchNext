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
suppresses semantic discovery and resolves the frozen ground truth
`#1385/#1386/#1387` through bounded traversal:

- Context Recall: `1.0`;
- Context Precision acceptance floor: `>= 3/7`;
- unresolved references: zero.

The historical snapshot followed six relationship expansions and selected
seven issue sources. Those counts remain useful diagnostics but are not gates:
the traversal may follow fewer relationships or select fewer sources when it
preserves the required sources, recall and precision floor. Expansion must
remain within the configured relationship bound.

## Gate B — discovery without an ID

The original shape of the prompt contains no issue number. An in-memory search
discovers `#1387` plus two related implementation issues, then bounded
dependency traversal resolves the required sources:

- Context Recall: `1.0`;
- Context Precision acceptance floor: `>= 1/3`;
- critical markers include `grant`, `medications:read`, cursor, periods
  `30/180` and pagination `20/50`.

The historical snapshot performed six relationship expansions and selected
nine issue sources. Improvements may use fewer relations or sources without
failing the gate when required coverage and the precision floor are preserved.

Context Escape Rate is not measured in these pre-executor fixtures. Offline
retrieval can measure precision and recall against labeled sources; end-to-end
CER requires a real executor and labeled sources used outside the
`ContextView`. No zero CER is inferred from an empty executor observation.
