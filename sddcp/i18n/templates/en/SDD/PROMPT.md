# First Prompt

`../README.md` · [Instructions](AGENTS.md)

Copy the block below into your AI agent to start a session.

```
From the project root, read AGENTS.md and then SDD/AGENTS.md.
Then follow its Session Startup Sequence.

If SDD/specs/constitution.md still has status draft and SDD/prd/core.md exists
(or a project description is given below) — run Phase 1 (Project Init)
and STOP at GATE 1.

If there is an active spec (status approved, unfinished tasks) —
call ready(spec_id=...) and claim the first candidate; never take a task
another holder has claimed.

If I give you a new task — start from Phase 0 (Intake): classify it
as quick / standard / initiative and follow SDD/AGENTS.md.

---

PROJECT DESCRIPTION (optional, for new projects):

<purpose, intended users, key features, constraints and technology stack>
```
