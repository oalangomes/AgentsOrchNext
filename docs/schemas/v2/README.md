# CanonicalDemandState v2

Version 2 is frozen as the first published successor of the v1 projection. Its
status enums and compact shape are historical interoperability data, not the
current canonical status contract: it cannot retain the full Slice 0 state
without loss and it admits meanings that the canonical state does not use.

Readers validate v2 and preserve its original projection verbatim. Native
lossless Slice 0 state is [v3](../v3/README.md); no v2 meaning is silently
rewritten during reading or upcasting.
