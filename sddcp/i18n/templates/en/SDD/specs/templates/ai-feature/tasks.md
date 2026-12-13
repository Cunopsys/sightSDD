# Tasks: {{TITLE}} (AI feature)

> Fill in tasks.md from plan.md before gate3 (Phase 3 in SDD/AGENTS.md). Format:
> `- [ ] T-NN [priority] description → REQ-NN/AIQ-NN (deps: ...)`

## Phase A: Foundation

- [ ] T-01 [P0] Model client + configuration (timeouts, retries) → REQ-01 (deps: —)
- [ ] T-02 [P0] Prompt templates (location per plan.md) → REQ-01 (deps: —) [P]
- [ ] T-03 [P0] Parse/validate model responses → REQ-01 (deps: T-01)

## Phase B: Core

- [ ] T-04 [P0] Main feature pipeline → {{REQ}} (deps: T-03)
- [ ] T-05 [P0] Fallback behavior → {{REQ}} (deps: T-04)

## Phase C: Quality

- [ ] T-06 [P0] Evaluation dataset + run, quality metrics → {{REQ}} (deps: T-04)
- [ ] T-07 [P1] Monitoring: latency, fallback rate, cost (deps: —)
- [ ] T-08 [P1] Run the ai DoD profile (deps: T-07)
