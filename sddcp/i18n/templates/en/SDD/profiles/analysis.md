---
schema_version: 1
class: analysis
title: Analysis / research (analysis)
resource_kinds: [doc, data, system, contract]
risk_read: auto
risk_draft: auto
risk_branch_code: auto
risk_side_effect: policy
risk_side_effect_prod: approval
risk_merge: approval
compensation: optional
gates: [gate2, gate3, gate4]
dod: [analysis]
skills: [gate-in-mr, rebase-mr, remark-channel, probe-with-mutation, lease-lost]   # step instructions in SDD/skills/<name>.md
evidence: [report]
lease_ttl_s: 3600
---

# Task class profile: Analysis / research (analysis)

> Loaded by specification type in Phase 0 (intake).
> `sdd validate` and coordination check `resource_kinds`, `lease_ttl_s` and `dod` (↔ DoD sections).
> `sdd approve` and `sdd gates check` enforce the order in `gates`. A gate can be granted only after
> all earlier gates in the list pass. The code skips `approval:*`. The risk policy, `evidence` and text below
> are instructions for the agent.
> Budget: ≤ 1,500 tokens.

## When to use
A decision requires an answer first, such as market or technology research, data analysis, PRD clarification or an initiative charter.

## Action risk classes
- Read documents and data automatically, subject to the plan’s access and PII restrictions.
- Apply the policy for production data queries (read-only access, masking).
- Change the PRD core only through `prd/prompts/amend.md` with product owner review.

## Deliverable
`specs/<id>/report.md` (answer, evidence, recommendations) and follow-up actions such as a core amendment, charter, child specifications and resolved OQs.

## Common mistakes
- A report without a stopping criterion leaves the analysis open-ended.
- Conclusions without sources fail gate4.
