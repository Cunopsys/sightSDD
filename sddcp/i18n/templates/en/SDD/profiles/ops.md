---
schema_version: 1
class: ops
title: Operations / incidents (ops)
resource_kinds: [system, env, secret, service]
risk_read: auto
risk_draft: auto
risk_branch_code: n/a
risk_side_effect: approval
risk_side_effect_prod: approval
risk_merge: n/a
compensation: required
gates: [gate2, gate3, approval:oncall, gate4]
dod: [ops]
skills: [gate-in-mr, rebase-mr, remark-channel, lease-lost]   # step instructions in SDD/skills/<name>.md
evidence: [journal, command-log]
lease_ttl_s: 600
---

# Task class profile: Operations / incidents (ops)

> Loaded by specification type in Phase 0 (intake).
> `sdd validate` and coordination check `resource_kinds`, `lease_ttl_s` and `dod` (↔ DoD sections).
> `sdd approve` and `sdd gates check` enforce the order in `gates`. A gate can be granted only after
> all earlier gates in the list pass. The code skips `approval:*`. The risk policy, `evidence` and text below
> are instructions for the agent.
> Budget: ≤ 1,500 tokens.

## When to use
Incident response, scheduled work on live systems or recovery. Start from `origin: incident:<id>` or an on-call request.

## Action risk classes
- Run read-only diagnostics automatically.
- Every production side effect requires explicit approval from the on-call engineer or system owner. Record each command and its output in journal.md.
- Every runbook step requires a compensating action or rollback.

## Required steps
1. gate3 covers Runbook review. Approve the ops specification’s `plan.md` before `approval:oncall`. Without gate3, `ready()`
   excludes its tasks.
2. Use `claim resource:system:<name>` for the duration of the operation so other sessions can see the resource is busy.
3. Follow the stop conditions in the requirements exactly. Stop and escalate when any condition is met.
4. After the operation, write a postmortem, open a `fix` specification for the root cause and record a lesson.

## Common mistakes
- Avoid fixing code during the incident. Open a `fix` specification and close the ops specification once service is restored.
