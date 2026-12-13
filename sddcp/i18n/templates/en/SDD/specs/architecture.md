---
id: architecture
status: draft
owner: {{OWNER}}
---

# System Architecture

> High-level architecture. The agent fills this in during Phase 1. GATE 1 covers this document
> together with the constitution. Record significant decisions in ADRs (`adr/`).

## System Overview

{{SYSTEM_DESCRIPTION}}

## Resources

The resource registry is a separate document, [`specs/resources.md`](resources.md), with its own `registry` gate.
Editing a row does not require GATE 1 reapproval. See the skill for instructions on setting this gate in your mode:
[`SDD/skills/gate-in-mr.md`](../skills/gate-in-mr.md). The command depends on the gate mode.

## Data

<!-- Core entities and data stores. Put detailed data models in the specification’s plan.md. -->

{{DATA_OVERVIEW}}

## External Integrations

| System | Protocol | Direction | Purpose |
|---------|----------|-------------|------------|
| {{SYSTEM}} | {{PROTOCOL}} | In/Out/Both | {{PURPOSE}} |

## Observability

<!-- Shared observability stack. Put feature-specific metrics in the corresponding specification’s plan.md. -->
- Logging: {{LOGGING_STACK}}
- Metrics: {{METRICS_STACK}}
- Tracing: {{TRACING_STACK}}

## File Tree

```
{{FILE_TREE}}
```
