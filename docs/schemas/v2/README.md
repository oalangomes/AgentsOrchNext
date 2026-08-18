# CanonicalDemandState v2

Version 2 preserves the v1 projection shape while adding the runtime statuses
that v1 could not represent losslessly: Demand `failed` and Stage `running`
(with `failed` retained for the canonical Stage vocabulary). Version 1 remains
frozen and is read through `upcast_canonical_demand_state_v1()` before a v2
consumer uses it.

No Slice 01+ lifecycle capability is introduced by this version: it only keeps
the existing Slice 0 state semantics explicit during serialization.
