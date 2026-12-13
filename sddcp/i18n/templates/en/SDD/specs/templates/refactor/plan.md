---
id: {{ID}}
doc: plan
status: draft
resources: []        # kind:name from the resource registry (specs/resources.md)
---

# Refactor Plan: {{TITLE}}

## Strategy

<!-- Strangler Fig (gradual, alongside the old implementation) vs Big Bang (all at once). Choice + rationale. Significant choice → ADR. -->
{{STRATEGY}}

## Steps

<!-- Each step leaves the system operational (tests pass). -->
1. {{STEP_1}}
2. {{STEP_2}}

## Testing

- Existing tests: pass after each step with their original expectations
- Benchmark after: compare with the baseline from requirements (regression = blocker)

## Rollback

Each step is atomic and reversible. To roll back, return to the previous step.
