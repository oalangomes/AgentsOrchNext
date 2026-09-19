# Exec plan — SAP Commerce S6 Java roles + OCC

status: implementation in progress
issue: none
pr: pending
owner: architecture / implementation

## Goal

Add SAP-specific Java/OCC role evidence without creating a second generic Java-role
taxonomy, a second route model, or SAP-specific backend fields.

S6 reuses the canonical repository surfaces that already exist:

```text
Java source
  -> generic Java structural evidence
  -> generic technical_role
  -> generic Spring MVC BehaviorEvidence.routes
  -> SAP Commerce JavaRole enricher
  -> sap.commerce/java-role@1
  -> unchanged Projection v3
```

## Architectural boundary

### Reuse unchanged

- `KnowledgeDocument.technical_role` remains the canonical generic role surface for
  controller, service, facade and related architectural roles.
- `BehaviorEvidence.routes` remains the canonical endpoint/HTTP route surface.
- Spring MVC route extraction remains owned by the generic framework extractor.
- Projection v3 and all search backends remain SAP-neutral.

### S6 adds

- a typed `sap.commerce/java-role@1` semantic envelope;
- an `occ-controller` specialization when exact SAP/OCC annotations and structural
  Spring controller evidence coexist;
- exact declaration-line provenance;
- literal API version only when the already-canonical Java annotation text proves it.

### Explicit non-goals

- no `SapOccRoute` or parallel endpoint model;
- no SAP-specific Projection v3 fields;
- no backend schema changes;
- no package/path-name inference for OCC;
- no promotion from `technical_role=controller` alone;
- no converter/populator/interceptor/listener semantics (S8);
- no Solr indexing semantics (S7);
- no process/cronjob semantics (S9);
- no Product Baseline / Runtime View work;
- no source-level annotation parser duplicated from the generic Java extractor.

## V1 OCC evidence

Schema:

```text
sap.commerce/java-role@1
  units[]
    symbol
    role = occ-controller
    signals[]
      api-version
      request-mapping-override
      site-channel-restriction
    api_version = literal-or-null
    line_start
    line_end
```

Promotion is fail-closed.

An OCC role requires:

1. a canonical Java class symbol;
2. an exact SAP OCC signal:
   - imported/fully-qualified `ApiVersion`, or
   - imported/fully-qualified `RequestMappingOverride` on an owned method, or
   - imported/fully-qualified `SiteChannelRestriction` on an owned method;
3. structural controller evidence:
   - a canonical Spring MVC route, or
   - an imported/fully-qualified Spring `@Controller` / `@RestController`.

A generic filename/path role such as `*Controller.java` is not sufficient authority.

## Authority rules

- imported simple annotations are accepted only when the exact owning import or exact
  wildcard package import is canonical;
- fully-qualified annotations may be accepted directly;
- same-named annotations from another package must not promote OCC;
- dynamic/non-literal `ApiVersion` values keep `api_version=null` rather than
  guessing;
- generic role and generic route evidence are reused, not copied into the SAP payload.

## Expected files

- `src/agentsorch/knowledge/repository/sap_commerce_java.py`
- `src/agentsorch/knowledge/repository/sap_commerce_java_pack.py`
- `src/agentsorch/knowledge/repository/sap_commerce_pack.py`
- `tests/test_repository_sap_commerce_java_occ.py`

## Acceptance criteria

- codec round-trip is strict and fail-closed;
- service/facade/controller generic roles remain unchanged;
- a structurally proven SAP OCC controller receives `occ-controller` evidence;
- exact `ApiVersion("v2")` can preserve `v2`;
- `SiteChannelRestriction` can contribute an OCC signal without creating a route;
- same-named non-SAP `ApiVersion` does not promote OCC;
- `*Controller` naming alone does not promote OCC;
- generic Spring controller without SAP OCC evidence remains generic;
- Projection v3 retains only generic role/route fields and canonical payload;
- the new `sap.commerce.java-role@1` enricher participates in the existing indexing
  fingerprint; the pack version advances separately as capability versioning;
- existing S0-S5 tests remain green.

## Deferred follow-up

If later product requirements need structured annotation arguments beyond the small
literal already preserved in canonical `SymbolEvidence.annotations`, introduce or
extend a generic Java annotation-evidence contract first. Do not add a SAP-only raw
source parser as a shortcut.

Projection v3 currently exposes this pack through the existing generic
`semantic_kind:sap.commerce:java-role` structural token, while the concrete
`occ-controller` value remains inside canonical evidence. S6 must not add a
SAP-specific projected field or misuse relation evidence merely to make that value
searchable. Measure an OCC-specific retrieval scenario first; if direct role-value
retrieval is materially missing, evolve a backend-neutral generic semantic facet/token
contract in a separate slice.

## Validation

```bash
git diff --check
ruff check src tests
mypy src/agentsorch
pytest -q tests/test_repository_sap_commerce_java_occ.py
pytest -q tests/test_repository_sap_commerce*
python -m build
python scripts/verify_repository_guidance.py
```

## Calibration evidence

Frozen corpus revision:
`e16c79ad3179a7286b014d8dde8fe53a134caffa`.

The initial corpus run produced zero conformance mismatches but exposed an
upstream generic Java structural-extraction defect: methods with nested
parameter annotations were not materialized, hiding method-level OCC markers.
That defect is isolated in the generic Java-signature fix rather than worked
around inside the SAP pack.

After that generic fix:

- custom-only: 1,709 Java class declarations, 157 structural controllers,
  3 exact OCC roles, 154 unknown structural controllers, 0 mismatches;
- full-checkout: 19,232 Java class declarations, 808 structural controllers,
  76 exact OCC roles, 732 unknown structural controllers, 0 mismatches;
- observed full-checkout signals: 52 `ApiVersion`,
  22 `RequestMappingOverride`, 20 `SiteChannelRestriction`;
- false positives, false negatives, signal mismatches, API-version mismatches,
  duplicate units and total mismatches: all zero;
- both scans completed without truncation.

The unknown-controller population remains diagnostic only. It is not OCC ground
truth and must not be converted into recall or false-negative claims.

## Completion record

- contract implementation: complete
- frozen-corpus conformance: PASS after generic Java extraction fix
- retrieval residual: direct `occ-controller` value faceting remains deferred
- merge: forbidden until #256/#253/#254 CI and independent review are green
