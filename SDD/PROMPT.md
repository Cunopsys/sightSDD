# First Prompt

Copy the block below into your AI agent to start a session.

```
Read AGENTS.md first — it contains your complete instruction set.
Then follow its Session Startup Sequence.

If specs/constitution.md still has status draft and prd/core.md exists
(or a project description is given below) — run Phase 1 (Project Init)
and STOP at GATE 1.

If there is an active spec (status approved, unfinished tasks) —
call ready(spec_id=...) and claim the first candidate; never take a task
another holder has claimed.

If I give you a new task — start from Phase 0 (Intake): classify it
as quick / standard / initiative and proceed per AGENTS.md.

---

PROJECT DESCRIPTION (optional, for new projects):

<что делает продукт, для кого, ключевые фичи, ограничения, стек>
```
