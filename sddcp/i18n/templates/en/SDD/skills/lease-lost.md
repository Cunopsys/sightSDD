---
schema_version: 1
name: lease-lost
title: Handling a lost lease, runs longer than the TTL and third failures
applies_to: [all]
status: active
---

# Skill: lost leases and target handoff

Never work under a lease you no longer hold. The following steps explain how
to return to a valid state without losing any work.

## `renew` returned `lost`

1. Stop. Do not commit or push under the old lease.
2. Use `changes()` to see what happened to the target while you did not hold it.
3. Reclaim the target (`claim`). Include a **new** `Lease:` line in the next commit.
4. If the new `claim` returns `ok:false`, the work is no longer yours. PUSH the branch as `wip/<holder>/<T-NN>`.
   A local rename leaves it invisible to the new holder. Add ONE line to the specification’s `journal.md`, keep it out of personal memory
   and take the next candidate from `ready()`.

## A run exceeds the lease TTL

- `sdd test` automatically renews your `task:`/`spec:` leases.
- Run any other long command through `sdd coord run -- <command>`. It renews each lease separately
  for up to four hours.
- For manual renewal, use `sdd coord keepalive <lease_id>`.
- `claim` returns `ttl_s` and warns when the TTL is shorter than `[coord] long_run_s`.

## `release` returned `lost` after the work was completed and committed

1. Reclaim the target.
2. Immediately use `release(done)` with a note such as “Work completed under lost lease `<id>`. Commits …”.
3. If work is INCOMPLETE, reclaim the target and use the new `Lease:` in subsequent commits.
4. To recover the target of a forgotten lease, find its commits with `git log --all --grep 'Lease: <id>'`.
   The `spec:` trailer in those commits identifies the target.

## Failures, giving up a target and handoff

- After three consecutive failures, use `release(failed, <note>)` and ask for help before any fourth attempt.
- When instructed to switch tasks, use `release(abandoned)`.
- Only a person can transfer a lease to someone else (`release --force`). Agents must never do this.
