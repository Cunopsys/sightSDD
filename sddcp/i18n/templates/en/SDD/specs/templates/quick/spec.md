---
schema_version: 1
id: {{ID}}
uid: {{UID}}
seq: {{SEQ}}
type: quick
status: draft
origin: none          # or [KPI-NN, PS-NN] | prd/initiatives/<file> | incident:<id>
resources: []        # kind:name from the resource registry (specs/resources.md), or []
owner: {{OWNER}}
created: {{DATE}}
---

# Quick Spec: {{TITLE}}

## GOAL

<!-- One sentence describing what to add/change. -->
{{GOAL}}

## CONTEXT

<!-- Where the work belongs: repository/service, environment, existing code. -->
{{CONTEXT}}

## REQUIREMENTS

- {{REQUIREMENT_1}}
- {{REQUIREMENT_2}}

## CONSTRAINTS

- DO NOT: {{DO_NOT_1}}
- DO NOT: {{DO_NOT_2}}

## ERROR HANDLING

<!-- Invalid input, unavailable dependencies, empty data. -->
- {{ERROR_CASE}}: {{BEHAVIOR}}

## DONE (pass/fail criteria)

- [ ] {{DONE_1}}
- [ ] {{DONE_2}}
- [ ] Tests and lint checks pass. `sdd validate` reports no errors
<!-- Does the specification change rules or state? Add an item with the condition `check: evidence:mutations`
     (for example, “Mutation counts at rule boundaries recorded in the journal”). Then gate4 will reject surviving mutations
     without `accepted-by <who>: <reason>` in the evidence entry. -->
