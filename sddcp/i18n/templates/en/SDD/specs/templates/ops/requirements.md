---
schema_version: 1
id: {{ID}}
uid: {{UID}}
seq: {{SEQ}}
type: ops
status: draft
origin: incident:{{INCIDENT}}   # incident/ticket ID, or none for a planned operation
owner: {{OWNER}}
created: {{DATE}}
---

# Operations: {{TITLE}}

## Trigger

<!-- Incident (origin: incident:<id>), planned operation, on-call request. Severity. -->
{{TRIGGER}}

## Requirements

| ID | Requirement | Priority |
|----|-----------|-----------|
| REQ-01 | {{REQUIREMENT}} | P0 |

## Affected Systems

<!-- system:/env: go in resources: in the plan. prod = risk class side_effect_prod. -->

| System | Environment | Impact |
|---------|-----------|---------------|
| {{SYSTEM}} | {{ENV}} | {{IMPACT}} |

## Blast Radius & Safety

- Maximum acceptable impact: {{BLAST_RADIUS}}
- Stop conditions (when to halt): {{STOP_CONDITIONS}}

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
