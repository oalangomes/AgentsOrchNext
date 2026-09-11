# `new-project-v1` reference organization pack

This pack proves that the canonical v1 meta-contracts can express a complete lifecycle without hardcoding one organization's artifact classes in the core.

It contains lifecycle/stage configuration, six role profiles, ten organization-owned artifact contracts and payload schemas, gates, execution policies, capability bindings and one complete structural fixture. It is executable configuration for validation purposes, not a lifecycle runtime implementation.

`required_when_available` is resolved in two phases: first compute capability availability over all bindings eligible under the policy, current scope, permissions and environment; only then select a concrete binding. `UNAVAILABLE` is valid only when no eligible binding can currently satisfy the capability. The chosen binding and availability evidence belong in the receipt.

The fixture is intentionally deterministic and uses fake bindings. Passing it proves contract coherence, reference resolution and payload validity; it does not prove stage scheduling or execution.
