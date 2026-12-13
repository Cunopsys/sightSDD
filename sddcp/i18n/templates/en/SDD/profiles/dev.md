---
schema_version: 1
class: dev
title: Development (feat · ai · fix · refactor)
resource_kinds: [cmp, db, contract, service, doc, pipeline]
risk_read: auto
risk_draft: auto
risk_branch_code: auto
risk_side_effect: policy
risk_side_effect_prod: approval
risk_merge: approval
compensation: optional
gates: [gate2, gate3, gate4]
dod: [feat, ai, fix, refactor]
skills: [gate-in-mr, rebase-mr, remark-channel, probe-with-mutation, independent-review, lease-lost]   # step instructions in SDD/skills/<name>.md
evidence: [journal, tests]
lease_ttl_s: 900
---

# Task class profile: Development (feat · ai · fix · refactor)

> Loaded by specification type in Phase 0 (intake).
> `sdd validate` and coordination check `resource_kinds`, `lease_ttl_s` and `dod` (↔ DoD sections).
> `sdd approve` and `sdd gates check` enforce the order in `gates`. A gate can be granted only after
> all earlier gates in the list pass. The code skips `approval:*`. The risk policy, `evidence` and text below
> are instructions for the agent.
> Budget: ≤ 1,500 tokens.

## When to use
Changes to product behavior or code, including features, bug fixes, refactoring and AI functionality.

## Action risk classes
- Read, draft specifications and write code in your own branch/worktree without asking.
- Ask before side effects outside the branch (a database migration in a shared environment, an external call), as required by policy.
- Only a person may merge into main (MR / gate4).

## Intake indicators
Behavioral requirements and tests as acceptance criteria. For environments or pipelines, use `devops`. For production incidents, use `ops`.

## Common mistakes
- Empty `resources:` in plan.md makes the specification invisible to coordination and impact analysis.
- Avoid silent fixes outside a specification. Open a `fix` specification (self-expanding).
- For rules or state, add a DONE item with `evidence:review`. The reviewer must be independent of both the owner and the gate reviewer. Follow `SDD/skills/independent-review.md`.
- If `resources:` lists code that runs in a Git hook or after a merge, include a DONE item with `evidence:e2e`. Unit tests alone cannot verify the entire path. To waive this check, add “e2e not required: <reason>” to the main document. Keep the resource in `resources:` because it determines the lease footprint.
