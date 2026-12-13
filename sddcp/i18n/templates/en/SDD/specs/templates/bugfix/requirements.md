---
schema_version: 1
id: {{ID}}
uid: {{UID}}
seq: {{SEQ}}
type: fix
status: draft
origin: none          # or [KPI-NN, PS-NN] | prd/initiatives/<file> | incident:<id>
owner: {{OWNER}}
created: {{DATE}}
---

# Bugfix: {{TITLE}}

## Observed Behavior

<!-- What happens. Include logs, screenshots and incident numbers. -->
{{OBSERVED}}

## Expected Behavior

{{EXPECTED}}

## Reproduction Steps

1. {{STEP_1}}
2. {{STEP_2}}

**Reproducibility:** always / intermittent ({{FREQUENCY}})
**Affected versions/environments:** {{AFFECTED}}

## Root Cause

<!-- Fill in after diagnosis, BEFORE the fix. Approval requires a root cause. -->
{{ROOT_CAUSE}}

## Fix Requirements

| ID | Requirement | Priority |
|----|-----------|-----------|
| REQ-01 | {{FIX_REQUIREMENT}} | P0 |
| REQ-02 | Regression test: reproduces the bug, passes after the fix | P0 |

## Blast Radius

<!-- What else the fix may affect. -->
- {{AFFECTED_AREA}}

## Regression Prevention

<!-- Why the bug went undetected and what will change (test, lint rule, check). -->
{{PREVENTION}}

## DONE (pass/fail criteria)

<!-- Acceptance uses this specification’s criteria. `sdd approve gate4` refuses acceptance until each item is checked `[x]`.
     An item can include a machine-checkable condition of the form `check: evidence:e2e | file:<path> |
     grep:<path>:<regex> | absent:<path>:<regex>` in an HTML comment at the end of the item’s
     line. -->

- [ ] {{DONE_1}}
- [ ] {{DONE_2}}
- [ ] `sdd validate` passes and the class artifacts listed in `specs/definition-of-done.md` are present
