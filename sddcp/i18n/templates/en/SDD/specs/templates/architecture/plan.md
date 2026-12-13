---
id: {{ID}}
doc: plan
status: draft
resources: []        # kind:name from the resource registry (specs/resources.md)
---

# Architecture Plan: {{TITLE}}

## Target Architecture

<!-- Target state: components, contracts, flows. A diagram is welcome. -->
{{TARGET_ARCHITECTURE}}

## Architecture Decisions

<!-- Each significant decision gets an ADR (append-only). Include only links here. -->

| Decision | ADR |
|---------|-----|
| {{DECISION}} | adr/{{ADR_FILE}}.md |

## Registry Changes

<!-- Include new/changed resource registry rows (specs/resources.md) in the same MR. -->

| Resource | Change | Depends on |
|--------|-----------|------------|
| {{RESOURCE}} | new / changed / deprecated | {{DEPS}} |

## Migration Path

| # | Step | Affected specifications | Rollback point |
|---|-----|------------------|--------------|
| 1 | {{STEP}} | {{SPECS}} | {{ROLLBACK_POINT}} |

## Impact

<!-- Output of impact() for the affected resources: dependents and in-flight specifications. -->
{{IMPACT}}

## Dependencies

- {{DEPENDENCY_1}}
