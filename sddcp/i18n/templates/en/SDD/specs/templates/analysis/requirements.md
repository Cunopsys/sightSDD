---
schema_version: 1
id: {{ID}}
uid: {{UID}}
seq: {{SEQ}}
type: analysis
status: draft
origin: none          # or [KPI-NN, PS-NN] | prd/initiatives/<file> | incident:<id>
owner: {{OWNER}}
created: {{DATE}}
---

# Analysis: {{TITLE}}

## Question

<!-- State the single question the analysis answers, who needs the answer and what decision it supports. -->
{{QUESTION}}

## Requirements

| ID | Output requirement | Priority |
|----|------------------------|-----------|
| REQ-01 | {{REQUIREMENT}} | P0 |

## Inputs

<!-- Data, documents and systems (doc:/data:/system:) used as sources for the analysis. -->

| Source | Resource | Access |
|----------|--------|--------|
| {{SOURCE}} | {{RESOURCE}} | {{ACCESS}} |

## Deliverable

<!-- Deliverable: report in specs/<id>/report.md, amendment to the PRD core, resolution of OQ-NN, initiative charter. -->
{{DELIVERABLE}}

## Acceptance

- Given {{PRECONDITION}}, when {{ACTION}}, then {{RESULT}}

## Out of Scope

- {{OUT_OF_SCOPE_1}}

## Open Questions

| # | Question | Owner | Status |
|---|--------|----------|--------|
| 1 | {{QUESTION_1}} | {{OWNER}} | open |

## DONE (pass/fail criteria)

<!-- Acceptance uses this specification’s criteria. `sdd approve gate4` refuses acceptance until each item is checked `[x]`.
     An item can include a machine-checkable condition of the form `check: evidence:e2e | file:<path> |
     grep:<path>:<regex> | absent:<path>:<regex>` in an HTML comment at the end of the item’s
     line. -->

- [ ] {{DONE_1}}
- [ ] {{DONE_2}}
- [ ] `sdd validate` passes and the class artifacts listed in `specs/definition-of-done.md` are present
