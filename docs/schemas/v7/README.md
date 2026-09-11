# Slice 04B CanonicalDemandState v7

CanonicalDemandState v7 is the explicit native successor required to persist
configured-validation outcomes and relevant-input compatibility decisions
without collapsing either into artifact structural validation.

It preserves every v6 field and adds immutable
`configured_validation_refs` and `result_compatibility_refs`. Executed
validation records correlate a governed execution, accepted-result checksum
and content-addressed evidence refs; arbitrary strings are not validation
evidence. Versions 1–6 remain frozen and readable. Replay applies the new
records only through the pure reducer and never executes a validator, provider,
executor, or source adapter.
