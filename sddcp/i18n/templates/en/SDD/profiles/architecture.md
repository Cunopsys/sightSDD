---
schema_version: 1
class: architecture
title: Architecture (arch)
resource_kinds: [cmp, contract, db, service, system, doc]
risk_read: auto
risk_draft: auto
risk_branch_code: auto
risk_side_effect: policy
risk_side_effect_prod: approval
risk_merge: approval
compensation: optional
gates: [gate2, gate3, gate4]
dod: [arch]
skills: [gate-in-mr, rebase-mr, remark-channel, lease-lost]   # step instructions in SDD/skills/<name>.md
evidence: [journal, adr]
lease_ttl_s: 1800
---

# Task class profile: Architecture (arch)

> Loaded by specification type in Phase 0 (intake).
> `sdd validate` and coordination check `resource_kinds`, `lease_ttl_s` and `dod` (↔ DoD sections).
> `sdd approve` and `sdd gates check` enforce the order in `gates`. A gate can be granted only after
> all earlier gates in the list pass. The code skips `approval:*`. The risk policy, `evidence` and text below
> are instructions for the agent.
> Budget: ≤ 1,500 tokens.

## When to use
A decision changes component boundaries, contracts, data stores or principles. The main artifacts are the ADR and resource registry.

## Action risk classes
- Draft ADRs and diagrams automatically.
- Include resource registry changes (new/deprecated resources) in the same MR for tech lead review.
- No code changes. Create child `dev`/`devops` specifications according to the Migration Path.

## Required steps
1. Optionally run `impact()` for affected resources (the graph requires an explicit rebuild).
2. After ADR acceptance, use `emit decision` with `resources` to notify active sessions through `changes()`.
3. ADRs are append-only. A changed decision requires a new ADR with `Supersedes`.

## Common mistakes
- If the decision appears only in plan.md, `history()`/`why()` cannot find it. Record it in an ADR.
