# Slice 04B CanonicalDemandState v7

CanonicalDemandState v7 is the explicit native successor required to persist
configured-validation outcomes and relevant-input compatibility decisions
without collapsing either into artifact structural validation.

It preserves every v6 field and adds immutable
`configured_validation_refs` and `result_compatibility_refs`. Versions 1–6
remain frozen and readable. Replay applies the new records only through the
pure reducer and never executes a validator, provider, executor, or source
adapter.
