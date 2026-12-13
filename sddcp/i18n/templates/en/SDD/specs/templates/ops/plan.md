---
id: {{ID}}
doc: plan
status: draft
resources: []        # kind:name from the resource registry (specs/resources.md)
---

# Ops Plan: {{TITLE}}

## Runbook

<!-- Each step: action + verification + risk class (read/side_effect/side_effect_prod) + compensation. -->

| # | Action | Verification | Risk class | Compensation / rollback |
|---|----------|----------|------------|---------------------|
| 1 | {{ACTION}} | {{CHECK}} | read | — |
| 2 | {{ACTION_2}} | {{CHECK_2}} | side_effect_prod | {{COMPENSATION}} |

## Approvals

<!-- Who approves steps with side_effect_prod (ops profile: approval:oncall). -->
- {{APPROVER}}

## Evidence

<!-- What journal.md must include: commands, output, time, approver. -->
- {{EVIDENCE_1}}

## Communication

- Whom to notify before/after: {{STAKEHOLDERS}}

## Post-Actions

<!-- Postmortem, fix specification, lesson. -->
- {{POST_ACTION}}
