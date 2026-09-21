# Deferred SAP Commerce product-baseline provider

The experimental product-baseline source provider was removed from the active runtime during S5 validation.

It attempted to extend `MaterializedRepository` with SAP-specific source identity fields (`revision_scheme` and `source_checksum`) that are not part of the current generic source contract. Product Baseline remains a separate authority/source-provider concern and should not force SAP-specific fields into the repository acquisition core.

Historical implementation remains recoverable from Git history. The last active blob before quarantine was:

- `src/agentsorch/knowledge/repository/sap_commerce_product_source.py`
- blob: `a02ba7889aada3e43de4da8120dd138c4286ac13`

Reusable research:

- explicit SAP Commerce version as baseline identity;
- read-only local distribution materialization;
- exclusion of `hybris/bin/custom` from product-baseline authority;
- source checksum over admitted product sources;
- symlink/scope guards.

Future productization should introduce or reuse a backend/domain-neutral source-authority contract rather than adding SAP-specific fields to `MaterializedRepository`.
