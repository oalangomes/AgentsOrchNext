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
