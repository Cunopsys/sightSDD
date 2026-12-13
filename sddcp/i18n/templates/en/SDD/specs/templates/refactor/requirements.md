---
schema_version: 1
id: {{ID}}
uid: {{UID}}
seq: {{SEQ}}
type: refactor
status: draft
origin: none          # or [KPI-NN, PS-NN] | prd/initiatives/<file> | incident:<id>
owner: {{OWNER}}
created: {{DATE}}
---

# Refactor: {{TITLE}}

## Current State

<!-- What is wrong: code smells, technical debt, metrics (complexity, build time, duplication). -->
{{CURRENT_STATE}}

## Target State

{{TARGET_STATE}}

## Invariants (what does NOT change)

<!-- Refactoring preserves behavior. Breaking any invariant turns the change into a feature. -->
- The public API stays the same
- External behavior stays the same (existing tests pass with their original expectations)
- {{INVARIANT_3}}

## Requirements

| ID | Requirement | Priority |
|----|-----------|-----------|
| REQ-01 | {{REQUIREMENT}} | P0 |

## Safety Net

<!-- Safeguards before starting: test coverage of current behavior. -->
- Initial coverage of the affected code: {{COVERAGE_BEFORE}}% (add tests first if coverage is low)
- Benchmark before: {{BENCHMARK_BASELINE}}

## Out of Scope

- {{OUT_OF_SCOPE_1}}

## DONE (pass/fail criteria)

<!-- Acceptance uses this specification’s criteria. `sdd approve gate4` refuses acceptance until each item is checked `[x]`.
     An item can include a machine-checkable condition of the form `check: evidence:e2e | file:<path> |
     grep:<path>:<regex> | absent:<path>:<regex>` in an HTML comment at the end of the item’s
     line. -->

- [ ] {{DONE_1}}
- [ ] {{DONE_2}}
- [ ] `sdd validate` passes and the class artifacts listed in `specs/definition-of-done.md` are present
