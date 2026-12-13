---
schema_version: 1
id: {{ID}}
uid: {{UID}}
seq: {{SEQ}}
type: ai
status: draft
origin: none          # or [KPI-NN, PS-NN] | prd/initiatives/<file> | incident:<id>
owner: {{OWNER}}
created: {{DATE}}
---

# Requirements: {{TITLE}} (AI feature)

## Problem

{{PROBLEM}}

## User Stories

### US-1: {{US_TITLE}} [P0]

**As a** {{ROLE}}, **I want** {{CAPABILITY}}, **so that** {{BENEFIT}}

**Acceptance Criteria:**
- Given {{PRECONDITION}}, when {{ACTION}}, then {{RESULT}}
- Given the model is unavailable, when {{ACTION}}, then {{FALLBACK_RESULT}}

## Functional Requirements

| ID | Requirement | Priority | US |
|----|-----------|-----------|-----|
| REQ-01 | {{REQUIREMENT}} | P0 | US-1 |

## AI Quality Requirements

<!-- Define an acceptable model response in numbers. -->

| ID | Quality metric | Measurement method | Threshold |
|----|------------------|--------------|-------|
| AIQ-01 | {{QUALITY_METRIC}} | {{EVAL_METHOD}} | {{THRESHOLD}} |
| AIQ-02 | Hallucination rate | {{EVAL_METHOD}} | ≤ {{THRESHOLD}} |

## Non-Functional Requirements

| ID | Category | Metric | Target |
|----|-----------|---------|------------------|
| NFR-01 | Latency | {{METRIC}} | {{TARGET}} |
| NFR-02 | Cost | cost / 1,000 requests | ≤ {{COST_TARGET}} |

## Edge Cases

| Scenario | Expected behavior | Priority |
|----------|--------------------|-----------|
| Model returns an invalid/empty response | {{BEHAVIOR}} | P0 |
| Input exceeds the context window | {{BEHAVIOR}} | P1 |
| Prompt injection in input data | {{BEHAVIOR}} | P0 |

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
