---
schema_version: 1
id: {{ID}}
uid: {{UID}}
seq: {{SEQ}}
type: arch
status: draft
origin: none          # or [KPI-NN, PS-NN] | prd/initiatives/<file> | incident:<id>
owner: {{OWNER}}
created: {{DATE}}
---

# Architecture: {{TITLE}}

## Driver

<!-- What drives the architectural change: new KPI/initiative, incident, debt, scale. Link to the origin/incident. -->
{{DRIVER}}

## Requirements

<!-- Requirements for the architectural decision (quality, constraints), separate from feature requirements. -->

| ID | Requirement | Priority |
|----|-----------|-----------|
| REQ-01 | {{REQUIREMENT}} | P0 |

## Quality Attributes

| ID | Attribute | Metric | Target |
|----|---------|---------|------------------|
| NFR-01 | {{ATTRIBUTE}} | {{METRIC}} | {{TARGET}} |

## Scope of Change

<!-- Which resources (cmp:/contract:/db:) are affected? The list goes in resources: in the plan. -->
- {{RESOURCE_SCOPE}}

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
