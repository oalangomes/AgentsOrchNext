# Issue #93 — GT recovery vs ContextNeed lifecycle state

Date: 2026-09-01

## Verdict

The controlled Benchmark 006 Native final state is **correct fail-closed
behavior**, not a resolver/projection/lifecycle inconsistency.

The offline validator recovered all three ground-truth sources and reported
zero false coverage. The runtime independently evaluated 150 candidate x Need
pairs and found zero satisfying pairs. Both required Needs therefore remained
unresolved, projection did not run, no ContextView or
ExecutionContextEnvelope was created, and the stage correctly blocked with
`unresolved_context`.

No runtime behavior, benchmark corpus, ground truth, threshold, cap or harness
was changed by this investigation.

## Controlled evidence

- AgentsOrch commit:
  `a91cc0c227f868429a4e2156dffd414b49fcc128`;
- run: `benchmark006-native-d8eef45b3bd1`;
- corpus: `oalangomes/NeuroTrack_MS` at
  `74ce3244956a65baed61f1dae6f498cb2be4f3b7`;
- execution artifact SHA-256:
  `f5c2f7d6f71467db0f9f4e891df65ac008e025666a183b395eb10c49daaf4c74`;
- validation artifact SHA-256:
  `6529a78a1d31b997e74137ebbbdbb1b73d885611e48324fe7915aa7569f37c42`;
- archived run SHA-256:
  `740bf83ef97d82c235adc3a7c5317469468f01badcf05e8384e84a6b2cbc67da`.

The raw artifacts remain in the intentionally ignored local store under
`benchmarks/006/native/artifacts/benchmark006-native-d8eef45b3bd1/`.

## Measured result

| Offline metric | Result |
|---|---:|
| Initial GT recovery | 1/3 |
| Final GT recovery after bounded follow-up | 3/3 |
| False coverage | 0 |
| Benchmark product goal | PASS |

This metric only asks whether the known labeled sources appeared in the
retrieved/selected runtime artifacts. The runtime does not receive those labels
as authority and cannot use them to satisfy a Need.

## Candidate x Need trace

The final report contained 80 admitted candidates, 75 normalized candidates,
30 globally selected evidence items and 150 candidate x Need evaluations. No
evaluation was satisfying.

The ground-truth sources demonstrate why recovery and satisfaction diverged:

| Candidate | Need | Runtime result | Material reason |
|---|---|---|---|
| `medicationUsageHistoryService.js` | implementation | rejected: `ineligible` | no Need-specific support; the active protected structural anchors were absent |
| `medicationUsageController.js` | implementation | rejected: `insufficient_alignment` | grounded exact structural observation existed, but Need alignment was `0.0 < 0.45` |
| `medicationUsageHistoryService.test.js` | tests | rejected: `insufficient_grounding` | exact structural overlap could not self-ground the observed repository candidate |

The test source also evaluated as the wrong knowledge type for the
implementation Need. Conversely, code candidates could not satisfy the tests
Need. Authority and trust checks passed for the principal candidates; those
checks did not override failed relevance, grounding or alignment.

Across all candidates, the persisted coverage rows recorded:

| Need | Selected satisfiers | Found | Missing | Rejection totals |
|---|---:|---:|---:|---|
| implementation | 0 | 0 | 1 | 25 ineligible, 10 insufficient alignment, 40 insufficient grounding |
| tests | 0 | 0 | 1 | 49 ineligible, 2 insufficient alignment, 24 insufficient grounding |

## Selected evidence vs satisfying evidence

The service and controller were present in `report.selected` and in the
selected-evidence receipt because bounded global composition may retain useful
repository evidence. They were absent from every Need's satisfying set. The
tests source was recovered by provider calls but did not survive the global
`max_evidence=30` composition window.

These are separate facts:

```text
provider returned candidate
  -> Resolver admitted candidate
  -> global composition may select candidate
  -> candidate x Need evaluation may still reject it
  -> rejected pair contributes no Need coverage
```

Treating `report.selected` as `coverage.satisfied_by` would be a lossy and
unsafe semantic collapse.

## Resolution and projection trace

Both Needs entered bounded follow-up. Relationship navigation and one targeted
round recovered the three labeled sources, but re-evaluation still left one
missing item for each required Need. The durable report therefore recorded:

- `coverage.satisfied=false`;
- gaps for both required Need ids;
- both ids in `need_resolution.unresolved_required`;
- no satisfying candidate refs.

Projection satisfaction is intentionally **not applicable** to this attempt.
The configured lifecycle checks required resolution satisfaction before
calling `ContextProjector`. Because both required Needs were unresolved, the
runtime stopped at that boundary rather than constructing a misleading empty
or invalid projection.

## Canonical state and lifecycle trace

The verified resolution facts projected into canonical Demand state as:

- both ContextNeeds: `status=unresolved`, `evidence_refs=[]`;
- Demand: `active`;
- StageInstance: `blocked`;
- block reason: `unresolved_context`;
- ContextView: absent;
- ExecutionContextEnvelope: absent;
- ExecutionResult: absent;
- executor calls: zero;
- StageOutcome and Transition: absent.

This is the required fail-closed state from `docs/context-need.md` and
`docs/execution-context-envelope.md`: an unresolved required Need must not be
delegated to an executor for rediscovery.

## Generic regression

`test_retrieved_and_selected_evidence_without_need_grounding_blocks_before_projection`
uses a neutral shipment-status fixture. It proves that a high-scoring, trusted,
capability-compatible provider candidate can be retrieved, admitted and
persisted as globally selected evidence while its candidate x Need row remains
`insufficient_grounding`. The regression then proves the complete negative
boundary: unresolved canonical Need, `unresolved_context`, zero projector
calls, no ContextView, no execution audit/envelope, zero executor calls, no
StageOutcome and no Transition.

## Conclusion

The smallest responsible contract boundary is the existing candidate x Need
satisfaction boundary, and it behaved correctly. Weakening grounding or
alignment to make the lifecycle green would violate the governing contracts.
The durable correction for issue #93 is documentation and regression proof,
not a runtime behavior change.
