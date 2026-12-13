---
schema_version: 1
class: devops
title: DevOps / infrastructure (infra)
resource_kinds: [env, pipeline, secret, system, service, db, cmp]
risk_read: auto
risk_draft: auto
risk_branch_code: auto
risk_side_effect: policy
risk_side_effect_prod: approval
risk_merge: approval
compensation: required
gates: [gate2, gate3, approval:change, gate4]
dod: [infra]
skills: [gate-in-mr, rebase-mr, remark-channel, probe-with-mutation, lease-lost]   # step instructions in SDD/skills/<name>.md
evidence: [journal, plan-output, runbook]
lease_ttl_s: 1800
---

# Task class profile: DevOps / infrastructure (infra)

> Loaded by specification type in Phase 0 (intake).
> `sdd validate` and coordination check `resource_kinds`, `lease_ttl_s` and `dod` (↔ DoD sections).
> `sdd approve` and `sdd gates check` enforce the order in `gates`. A gate can be granted only after
> all earlier gates in the list pass. The code skips `approval:*`. The risk policy, `evidence` and text below
> are instructions for the agent.
> Budget: ≤ 1,500 tokens.

## When to use
IaC, pipelines, environments, secrets and observability. Deliver reproducible infrastructure and a runbook.

## Action risk classes
- Run `plan`/dry runs and read state automatically.
- Follow policy for non-production changes. Production changes require explicit change approval and a rollback plan.
- Use a secrets manager exclusively. Record only secret names in the specification.

## Intake indicators
Look for “environment”, “deployment”, “pipeline”, “alert” or “quota”. Use `dev` for product changes and `ops` for incident response.

## Common mistakes
- Skipping the rollback rehearsal required by the infra DoD.
- Omitting `env:` from `resources:` prevents the production policy from taking effect.
