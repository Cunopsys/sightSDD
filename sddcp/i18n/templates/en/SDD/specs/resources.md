---
id: resources
status: draft
owner: {{OWNER}}
---

# Resource registry

> Source of IDs for `resources:` in specifications, the graph (`impact`/`why`) and coordination (`claim`, `ready`).
> The registry has its own `registry` gate. Editing a row leaves GATE 1 unchanged. For instructions in your gate mode,
> see the [`SDD/skills/gate-in-mr.md`](../skills/gate-in-mr.md) skill.
> The file merges line by line (`merge=union`). `sdd validate` reports duplicate `kind:name` IDs and duplicate front matter keys as errors.
>
> ID = `kind:name`, kind ∈ cmp|db|env|pipeline|secret|system|doc|data|contract|service.
> IDs are permanent. Never reuse them. When removing a resource, keep its row and set its status to `deprecated`.
> “Depends on” lists comma-separated IDs or “—”. The resource owner edits its row, but anyone can **create a row** for
> a resource owned by someone else. The specification author must add the row before using the resource for the first time.
> The named owner confirms consent through the registry gate. The restriction on edits applies only to
> existing rows.

| ID | Resource name | Responsibility | Depends on | Owner | Status |
|----|--------|-----------------|------------|----------|--------|
| cmp:{{COMPONENT_SLUG}} | {{COMPONENT}} | {{RESPONSIBILITY}} | — | {{OWNER}} | active |
