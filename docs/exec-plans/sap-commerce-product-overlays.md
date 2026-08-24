# Exec plan — SAP Commerce product overlays

status: complete
issue: none
pr: none
owner: implementation

## Goal

Represent `hybris/config/customize/**` sources as path-grounded SAP Commerce overlay evidence while preserving each source's existing canonical semantics and avoiding unsupported inference about the concrete SAP product/baseline origin of the target.

## Authority and required reading

- `docs/document-authority.md`
- `AGENTS.md`
- `skills/agentsorch-architecture-guardian/SKILL.md`
- `skills/agentsorch-architecture-guardian/references/architecture-invariants.md`
- `docs/exec-plans/sap-commerce-knowledge-pack.md`
- `docs/exec-plans/sap-commerce-impex-semantics.md`

## Boundary

### Starts with

SAP Commerce indexing contract v24, where manifest/runtime topology, type-system, Spring, and ImpEx semantics exist but `hybris/config/customize/**` is indistinguishable from an ordinary repository path.

### Ends with

Every indexed textual source under authoritative `hybris/config/customize/**` can carry typed overlay metadata identifying:

- the mirrored target path under `HYBRIS_BIN_DIR`;
- top-level target tree (`modules`, `custom`, or another bin tree);
- path-derived target kind;
- target path segments;
- module group and extension only where the `modules/<group>/<extension>/...` path proves them;
- operation `copy-to-bin`.

Overlay metadata augments, rather than replaces, source semantics. An overlaid `*-items.xml` remains an items type-system semantic unit, an overlaid Spring XML remains Spring wiring, and generic textual config remains generic canonical knowledge with overlay provenance attached.

## Frozen decisions

- Only the exact path marker `hybris/config/customize/**` is authoritative for this slice. Other folders named `_CUSTOMIZE_`, `CUSTOMIZE`, or similar are not promoted by naming coincidence.
- `target_bin_path` is derived losslessly from the suffix after `hybris/config/customize/`.
- `modules/<group>/<extension>/...` may expose `module_group` and `module_extension` because those facts are path-observed.
- `custom/**` preserves target segments but does not guess which nested segment is the canonical extension identity.
- A module/custom target is not labeled `sap_product`, `extension_pack`, or custom-origin merely from its name. Concrete baseline/origin resolution belongs to Product Baseline / cross-source linking.
- Overlay evidence does not create a second document for the same source chunk; it enriches the canonical source unit.
- Solr projection v2 carries overlay evidence losslessly through canonical metadata; no projection schema bump is needed.

## Safety and corpus policy

The real customize directory contains both useful textual configuration and binary/sensitive artifacts. The SAP indexer permanently excludes unsupported binary archives/classes in addition to existing sensitive-key exclusions:

- `*.jar`;
- `*.war`;
- `*.ear`;
- `*.class`;
- `*.zip`;
- existing key/keystore exclusions remain in force.

SAP defaults now also include `*.zul` and classify it as configuration when no explicit `.agentsorch/indexing.yaml` exists. Repository-local policy remains authoritative and is not silently expanded.

## Real-corpus calibration

The supplied local corpus was used only for structural calibration. No corporate source content is committed.

Observed authoritative `hybris/config/customize/**` files:

| File kind | Count | Canonical treatment |
|---|---:|---|
| XML | 4 | textual source + overlay evidence; Spring/items semantics where applicable |
| properties | 3 | textual configuration + overlay evidence |
| ZUL | 1 | textual configuration + overlay evidence |
| JAR | 3 | excluded before text acquisition |
| JKS | 2 | excluded before acquisition |
| **total** | **13** | |

Observed target trees include custom sources and module groups such as platform, base-commerce, accelerator/search-related modules, and extension-pack-like modules. The implementation intentionally does not collapse those path observations into a product-origin classification.

## Acceptance evidence

| AC | Behavior to prove | Test(s) | Status |
|---|---|---|---|
| AC-01 | module customize path maps losslessly to bin target | `test_customize_module_path_maps_losslessly_to_hybris_bin_target` | implemented |
| AC-02 | custom-tree path is preserved without guessing extension origin | `test_customize_custom_tree_preserves_path_without_guessing_extension_origin` | implemented |
| AC-03 | customize-like folders outside authoritative path are ignored | `test_non_authoritative_customize_like_path_is_not_promoted` | implemented |
| AC-04 | overlay typed mapping round trip is lossless | `test_overlay_mapping_round_trip_is_lossless` | implemented |
| AC-05 | default SAP runtime discovers/classifies ZUL configuration | `test_default_sap_runtime_indexes_zul_overlay_as_configuration` | implemented |
| AC-06 | items and Spring semantic units retain overlay metadata simultaneously | `test_items_and_spring_semantics_keep_overlay_evidence_together` | implemented |
| AC-07 | JAR/JKS customize artifacts are excluded even with broad include | `test_binary_and_sensitive_customize_sources_are_excluded_even_with_broad_include` | implemented |
| AC-08 | Solr v2 round trip preserves typed overlay metadata | `test_sap_customize_overlay_round_trips_through_existing_solr_projection` | implemented |
| AC-09 | canonical semantics bump v24 -> v25 while Solr remains v2 | `test_contract_v25_changes_v24_fingerprint_without_changing_projection_version` | implemented |

## Negative assertions

- no supplied corporate source or fixture is committed;
- no binary archive/class content is text-indexed;
- no key/keystore is acquired;
- no target origin is inferred from extension/module naming;
- no Graph-specific edge contract is introduced;
- no duplicate overlay document is created;
- no Solr projection-v3 field or version bump is introduced.

## Validation

Required repository validation remains:

```bash
git diff --check
ruff check src tests
mypy src/agentsorch
pytest -q
pytest --cov=agentsorch --cov-branch --cov-report=term-missing -q
python -m build
python scripts/verify_repository_guidance.py
```

This runtime does not have an executable checkout of the GitHub branch, so the full command suite is not claimed as executed here. Review is performed against committed GitHub deltas and the supplied local ZIP is used only for bounded structural calibration.

## Completion record

- final status: implementation complete; full repository command suite not executed in this runtime
- canonical indexing contract: v25
- Solr projection: v2
- merged PR: none
- residual risks: concrete overlay target origin remains intentionally unresolved until product-baseline/linking support exists; full pytest/ruff/mypy/build validation must run from an executable checkout before merge/release
