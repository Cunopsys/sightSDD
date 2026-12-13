---
schema_version: 1
id: {{ID}}
uid: {{UID}}
seq: {{SEQ}}
type: feat
status: draft
origin: none          # or [KPI-NN, PS-NN] | prd/initiatives/<file> | incident:<id>
owner: {{OWNER}}
created: {{DATE}}
---

# Requirements: {{TITLE}}

## Problem

<!-- Explain the motivation in 2–4 sentences. Link to origin for the business context instead of copying it. -->
{{PROBLEM}}

## User Stories

### US-1: {{US_TITLE}} [P0]

**As a** {{ROLE}}, **I want** {{CAPABILITY}}, **so that** {{BENEFIT}}

**Acceptance Criteria:**
- Given {{PRECONDITION}}, when {{ACTION}}, then {{RESULT}}
- Given {{ERROR_PRECONDITION}}, when {{ACTION}}, then {{ERROR_RESULT}}

## Functional Requirements

<!-- REQ IDs are local to the specification. Use {{ID}}#REQ-01 for external references. Never renumber them. -->

| ID | Requirement | Priority | US |
|----|-----------|-----------|-----|
| REQ-01 | {{REQUIREMENT}} | P0 | US-1 |

## Non-Functional Requirements

<!-- Use numbers such as “< 200ms p95”. Avoid vague terms like “fast”. -->

| ID | Category | Metric | Target |
|----|-----------|---------|------------------|
| NFR-01 | Performance | {{METRIC}} | {{TARGET}} |

## Edge Cases

| Scenario | Expected behavior | Priority |
|----------|--------------------|-----------|
| {{EDGE_CASE}} | {{BEHAVIOR}} | P0/P1/P2 |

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
