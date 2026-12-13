---
id: {{ID}}
doc: plan
status: draft
resources: []        # kind:name from the resource registry (specs/resources.md)
---

# Infra Plan: {{TITLE}}

## Approach

<!-- IaC tool, strategy (canary / blue-green / in-place). Significant choice → ADR. -->
{{APPROACH}}

## Migration Steps

<!-- Each step: action + verification + rollback point. -->

| # | Action | Verification | Rollback |
|---|----------|----------|-------|
| 1 | {{ACTION}} | {{CHECK}} | {{ROLLBACK_POINT}} |

## Rollback Plan

- Trigger: {{ROLLBACK_TRIGGER}}
- Full rollback: {{ROLLBACK_FULL}}
- Post-rollback check: {{ROLLBACK_VERIFY}}

## Observability

| Metric | Alert threshold | Dashboard |
|---------|--------------|---------|
| {{METRIC}} | {{THRESHOLD}} | {{DASHBOARD}} |

## Runbook

<!-- On-call procedures: how to restart, where to find logs, whom to page. -->
{{RUNBOOK}}
