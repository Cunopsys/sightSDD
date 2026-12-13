# Tasks: {{TITLE}}

> Line format: `- [ ] T-NN [priority] description → REQ-NN (deps: T-NN | —) (resources: kind:name)`
> Steps with side_effect_prod require explicit approval before execution (ops profile).

- [ ] T-01 [P0] Diagnose using read-only checks from the Runbook → REQ-01 (deps: —)
- [ ] T-02 [P0] Obtain approval for steps with side effects and record it in journal.md (deps: T-01)
- [ ] T-03 [P0] Execute the Runbook, verify each step and record evidence in journal.md → REQ-01 (deps: T-02)
- [ ] T-04 [P0] Confirm recovery / the outcome of the operation (deps: T-03)
- [ ] T-05 [P1] For an incident, write a postmortem and a fix specification. Record the lesson in memory/lessons.md (deps: T-04)
