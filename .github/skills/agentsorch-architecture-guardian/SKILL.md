---
name: agentsorch-architecture-guardian
description: Apply the canonical AgentsOrchNext architecture PRECHECK or REVIEW contract without duplicating its invariant catalogue.
argument-hint: "[PRECHECK|REVIEW] [task-or-diff]"
allowed-tools: ["read", "search"]
user-invocable: true
disable-model-invocation: true
---

This is a thin GitHub Copilot discovery bridge.

The canonical skill is:

`skills/agentsorch-architecture-guardian/SKILL.md`

Read that file and its referenced material directly, then apply its requested
PRECHECK or REVIEW/AUDIT contract. Do not copy, reinterpret or fork the invariant
catalogue into this bridge.

This skill is repository development tooling only. It is not an AgentsOrch
runtime AgentDefinition, RoleProfile, ContextProfile, executor, provider,
CapabilityBinding or product skill registry entry.
