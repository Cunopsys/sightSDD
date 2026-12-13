# Tasks: {{TITLE}}

> Line format: `- [ ] T-NN [priority] description → REQ-NN (deps: T-NN | —) (resources: kind:name)`

- [ ] T-01 [P0] Write ADRs for key decisions in plan.md → REQ-01 (deps: —)
- [ ] T-02 [P0] Update the resource registry `specs/resources.md` and `specs/architecture.md` → REQ-01 (deps: T-01)
- [ ] T-03 [P0] Run impact() on the affected resources and notify the owners of in-flight specifications (emit decision) (deps: T-02)
- [ ] T-04 [P1] Create child specifications (dev/devops) according to the Migration Path (deps: T-03)
- [ ] T-05 [P1] Record the lesson in memory/lessons.md and run graph ingest (deps: T-04)
