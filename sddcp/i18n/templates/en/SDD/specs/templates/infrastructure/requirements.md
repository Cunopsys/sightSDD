---
schema_version: 1
id: {{ID}}
uid: {{UID}}
seq: {{SEQ}}
type: infra
status: draft
origin: none          # or [KPI-NN, PS-NN] | prd/initiatives/<file> | incident:<id>
owner: {{OWNER}}
created: {{DATE}}
---

# Infrastructure: {{TITLE}}

## Goal

<!-- What infrastructure changes and why. -->
{{GOAL}}

## Requirements

| ID | Requirement | Priority |
|----|-----------|-----------|
| REQ-01 | {{REQUIREMENT}} | P0 |

## SLO / SLA

| Metric | Current | Target |
|-----------|---------|---------|
| {{SLO_METRIC}} | {{CURRENT}} | {{TARGET}} |

## Affected Systems

| System | Impact | Downtime? |
|---------|---------------|-----------|
| {{SYSTEM}} | {{IMPACT}} | yes/no ({{WINDOW}}) |

## Out of Scope

- {{OUT_OF_SCOPE_1}}

## Open Questions

| # | Question | Owner | Status |
|---|--------|----------|--------|
| 1 | {{QUESTION}} | {{OWNER}} | open |

## DONE (pass/fail criteria)

<!-- Acceptance uses this specification’s criteria. `sdd approve gate4` refuses acceptance until each item is checked `[x]`.
     An item can include a machine-checkable condition of the form `check: evidence:e2e | file:<path> |
     grep:<path>:<regex> | absent:<path>:<regex>` in an HTML comment at the end of the item’s
     line. -->

- [ ] {{DONE_1}}
- [ ] {{DONE_2}}
- [ ] `sdd validate` passes and the class artifacts listed in `specs/definition-of-done.md` are present
