---
id: {{ID}}
doc: plan
status: draft
resources: []        # kind:name from the resource registry (specs/resources.md)
---

# Plan: {{TITLE}}

## Approach

<!-- Explain the implementation in 3–6 sentences. Put alternatives and trade-offs in ADRs. -->
{{APPROACH}}

## Architecture Decisions

<!-- Each significant decision gets an ADR. Include only links here. -->

| Decision | ADR |
|---------|-----|
| {{DECISION}} | adr/{{YYYYMMDD}}-{{SLUG}}.md |

## Data Model

{{DATA_MODEL}}

## API Design

<!-- Endpoints/contracts, if applicable. -->
{{API_DESIGN}}

## Testing Strategy

- Unit: {{UNIT_SCOPE}}
- Integration: {{INTEGRATION_SCOPE}}
- REQ coverage: each requirement → at least one test

## Rollback

<!-- Fill in for risky changes (migrations, external integrations, payments). Otherwise: "Not required: <reason>". -->
- Trigger: {{ROLLBACK_TRIGGER}}
- Steps: {{ROLLBACK_STEPS}}

## Observability

<!-- Metrics/alerts for this feature. The shared stack is in specs/architecture.md. -->

| Metric | Type | Alert threshold |
|---------|-----|--------------|
| {{METRIC}} | counter/gauge/histogram | {{THRESHOLD}} |

## Dependencies

- {{DEPENDENCY_1}}
