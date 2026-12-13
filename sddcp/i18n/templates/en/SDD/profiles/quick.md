---
schema_version: 1
class: quick
title: Quick task (quick)
resource_kinds: [cmp, db, doc, pipeline, env, service]
risk_read: auto
risk_draft: auto
risk_branch_code: auto
risk_side_effect: policy
risk_side_effect_prod: approval
risk_merge: approval
compensation: optional
gates: [gate2, gate4]     # gate2 approves the specification, gate4 accepts the result. No gate3
dod: [quick]
skills: [gate-in-mr, rebase-mr, remark-channel, probe-with-mutation, independent-review, lease-lost]   # step instructions in SDD/skills/<name>.md
evidence: [journal]
lease_ttl_s: 600
---

# Task class profile: Quick task (quick)

> Loaded by specification type in Phase 0 (intake).
> `sdd validate` and coordination check `resource_kinds`, `lease_ttl_s` and `dod` (↔ DoD sections).
> `sdd approve` and `sdd gates check` enforce the order in `gates`. A gate can be granted only after
> all earlier gates in the list pass. The code skips `approval:*`. The risk policy, `evidence` and text below
> are instructions for the agent.
> Budget: ≤ 1,500 tokens.

## When to use
One page with no architectural decisions or new dependencies, such as a script, configuration change or minor edit.

## Action risk classes
Inherit the relevant class policy (code → dev, environment → devops). A production side effect rules out quick.

## Common mistakes
- If a quick task grows to three files and an ADR, convert it to a standard specification.
- For rules or state, add a DONE item with `evidence:review`. The reviewer must be independent of both the owner and the gate reviewer. Follow `SDD/skills/independent-review.md`.
