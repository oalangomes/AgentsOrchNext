---
name: configure-agentsorch
description: Inspect a repository and propose a minimal, governed AgentsOrch configuration. Use when a user asks to configure flows, agents, coder adapters, context profiles, gates, policies, or knowledge providers for a repository.
---

# Configure AgentsOrch

1. Run `agentsorch configure suggest "<need>" --mode rules` for a cheap deterministic baseline.
2. Use `--mode llm` only when the requirement is ambiguous or needs repository-specific interpretation.
3. Review the emitted `config_patch`; never treat the proposal as source of truth.
4. Check commands for safety, profiles for least-privilege write paths, and flows for typed agent/profile compatibility.
5. Persist the proposal to a file and apply it only after explicit user confirmation:

```bash
agentsorch configure suggest "<need>" --mode llm --output .agentsorch/config.proposed.yaml
agentsorch configure apply .agentsorch/config.proposed.yaml --confirmed
```

6. Validate the resolved result with `agentsorch list`, `agentsorch inspect`, and a dry-run plan.

Do not add broad scaffolding, shell operators inside script commands, hidden policy in prompts, or credentials in configuration files.
