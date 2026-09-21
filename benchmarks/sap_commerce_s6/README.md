# SAP Commerce S6 Java/OCC calibration

This harness validates **conformance**, not universal OCC ground truth.

It freezes the SAP Commerce corpus revision and compares the emitted
`sap.commerce/java-role@1` evidence against an independently implemented
classification over the existing generic canonical facts:

- Java class declaration;
- exact imports/annotations for SAP OCC markers;
- structural Spring controller evidence;
- declaration-scoped chunk provenance.

## What counts as expected OCC evidence

A class is expected to emit `occ-controller` when it has structural controller
basis plus at least one exact SAP marker:

- `ApiVersion`;
- `RequestMappingOverride`;
- `SiteChannelRestriction`.

The harness intentionally does **not** treat package/path names, class suffixes,
or inheritance names as ground truth.

## Unknown controllers

A structurally observed Spring controller with no exact marker is reported as
`unknown_structural_controllers`.

That count is a coverage diagnostic, **not a false negative**. Some real OCC
controllers can legitimately live there until a stronger exact canonical signal
(such as resolved inheritance) is implemented.

## Frozen corpus

- repository: `oalangomes/sapcomm`
- revision: `e16c79ad3179a7286b014d8dde8fe53a134caffa`
- source kind: Java only
- scopes:
  - `custom-only`: `hybris/bin/custom/**/*.java`
  - `full-checkout`: every admitted `*.java`

Sensitive SAP property/key sources remain excluded by the product pack safety
policy.

## Run

```bash
python -m benchmarks.sap_commerce_s6.calibrate \
  "$HOME/projetos/sap comm" \
  --scope both \
  --expected-revision e16c79ad3179a7286b014d8dde8fe53a134caffa \
  --output /tmp/sap-commerce-s6-calibration.json
```

A publishable conformance artifact requires:

- complete, non-truncated scans;
- zero false positives;
- zero false negatives;
- zero signal mismatches;
- zero API-version payload mismatches;
- zero duplicate role units;
- zero total mismatches.

A publishable result means S6 implements its **declared marker contract** on the
frozen corpus. It does not claim complete discovery of every OCC controller.


## Final calibration result

Frozen corpus revision:
`e16c79ad3179a7286b014d8dde8fe53a134caffa`.

The first calibration run was conformance-green but exposed an upstream Java
structural extraction gap: method signatures containing nested parameter
annotations were not materialized, so method-level OCC markers were absent from
canonical evidence. That diagnostic led to the generic balanced-Java-signature
fix tracked separately from S6.

After the generic Java fix, the calibration remained publishable with zero
conformance mismatches:

| Scope | Java classes | Structural controllers | OCC roles | Unknown controllers | ApiVersion | RequestMappingOverride | SiteChannelRestriction | Mismatches |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| custom-only | 1,709 | 157 | 3 | 154 | 0 | 0 | 3 | 0 |
| full-checkout | 19,232 | 808 | 76 | 732 | 52 | 22 | 20 | 0 |

Both scans completed without truncation. The full-checkout scan admitted 21,587
Java files and read 87,765,661 source bytes.

The unknown-controller count is deliberately **not** interpreted as false
negatives or OCC recall. It contains structural Spring controllers for which the
declared S6 v1 contract has no exact SAP OCC marker. Any expansion, such as
inheritance-based classification, requires its own exact canonical evidence and
calibration rather than package/path/name heuristics.

## Second calibration snapshot

A second real SAP Commerce corpus snapshot was executed after the generic Java
signature fix:

- repository: `oalangomes/sapcomm`
- revision: `aad956c65bb9d1a3c2b6766f0bc47f870be68a9a`
- source kind: Java only
- result: publishable
- total mismatches: 0

| Scope | Java classes | Structural controllers | OCC roles | Unknown controllers | ApiVersion | RequestMappingOverride | SiteChannelRestriction | Mismatches |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| custom-only | 2,017 | 65 | 29 | 36 | 21 | 13 | 2 | 0 |
| full-checkout | 2,017 | 65 | 29 | 36 | 21 | 13 | 2 | 0 |

Both scans were complete and non-truncated. Each scope discovered 5,560 files,
admitted/read 2,439 Java files, produced 5,311 canonical documents, and read
9,655,500 source bytes.

For this snapshot, `custom-only` and `full-checkout` resolve to the same
eligible Java source set. It therefore strengthens S6 structural/marker
conformance across a different corpus snapshot, but it is **not** an additional
authority-scope differential experiment.

As in the first calibration, `unknown_structural_controllers` is diagnostic
only and is not interpreted as OCC false negatives or recall.

