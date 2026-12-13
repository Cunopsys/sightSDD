# Tasks: {{TITLE}}

> Fill in tasks.md from plan.md before gate3 (Phase 3 in SDD/AGENTS.md). Line format:
> `- [ ] T-NN [priority] description → REQ-NN (deps: T-NN | —) (resources: kind:name)`
> `(resources: …)` optionally narrows the specification’s resource set for this task (coordination and impact).
> Use a single list. Avoid duplicate summary tables. `[P]` = can run in parallel.

## Phase A: Foundation

- [ ] T-01 [P0] {{TASK}} → REQ-01 (deps: —)
- [ ] T-02 [P0] {{TASK}} → REQ-01 (deps: —) [P]

## Phase B: Core

- [ ] T-03 [P0] {{TASK}} → REQ-02 (deps: —)

## Phase C: Hardening

- [ ] T-04 [P1] Negative scenarios and edge cases from requirements → {{REQ}} (deps: —)
- [ ] T-05 [P1] Run the DoD profile for the specification type (deps: —)
