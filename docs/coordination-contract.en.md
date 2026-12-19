# COORDINATION v0.12 — agent coordination contract

[Русский](coordination-contract.md) · [English README](../README.md)

> Status: draft · v0.12.
> Reference backend: PostgreSQL (implemented in the coordination package). All other backends must pass `sdd test conformance`.

## 1. Purpose

Coordination gives the platform one place to answer two questions atomically. Who is doing what
right now? What work is complete and awaiting merge? SDD files are authoritative for *intent*
and *committed* work. This contract is authoritative for *work in progress*. The knowledge graph
is a derived index. `ready()` computes candidates from SDD files and coordination data without querying the graph.

The contract excludes knowledge (ADRs, specs, lessons), artifact contents and writes to Git.

## 2. Operations

```
allocate(namespace, kind, idempotency_key?, floor?)
                                                 -> { id: uuid, seq: int }   seq > floor (a new project using a repository with existing seq values)
claim(target, holder, ttl_s?, intent?, resources?, idempotency_key?,
      footprint?: { expanded[], source: derived | declared, unjudged? })
                                                 -> { ok: true, lease_id, expires_at, prev_lease_id?, warning?, blocked_by?,
                                                      footprint_source?, footprint_unjudged?, resources_warning? }
                                                  | { ok: false, held_by, intent, expires_at }
                                                  | { ok: false, blocked_by: [ { target, holder, overlap[] } ], hint }
                                                  | { ok: false, target, reason: review_* }
review(target, action?, cursor?, after?, executor?, branch?, ttl_s?, sha?, note?, idempotency_key?)
                                                 -> { ok: true, target, state, cursor, ... }
                                                  | { ok: false, target, reason: review_* }
renew(lease_id, holder, ttl_s?, idempotency_key?)
                                                 -> { ok: true, expires_at } | { ok: false, reason: lost | unknown }
release(lease_id, holder, outcome, note?, force?, by?, idempotency_key?)
                                                 -> { ok } | { ok: false, reason: lost | unknown }   outcome ∈ done | abandoned | failed | handed_off
list(project, holder?, prefix?)                  -> [ lease ]   each lease includes `renewed_at`, `renew_age_s`, `renew_stalled`
changes(project, cursor, limit?)                 -> { events[], next_cursor, oldest_cursor, resync? }
ready(project, holder?, class?, spec?, limit?, footprint?, explain?, explain_limit?)
                                                 -> { candidates[], chain_ready[], excluded[], excluded_total,
                                                      held_by_me[], completed_pending[], footprint_mode,
                                                      tree: { sha, ref, lag_commits, lag }, why? }
emit(project, kind, target?, payload?, idempotency_key?)
                                                 -> { ok, cursor }   kind ∈ decision | spec_status | resource_changed | merged (target = branch:<name>) | refusal (target = rule:<slug>) | remark (target = spec:<id>, payload holds the review remark)
settle_completed(project, targets[], idempotency_key?) -> { ok, cleared[] }   clear `completed` for targets marked `[x]` on `main` (post-merge phase of integration, key `settle:merged:<sha>`)
gc(project?, days?, stale_minutes?, daily?, settle_targets?)
                                                 -> { leases_expired, completed_deleted, mrs_reclaimed, events_deleted, idempotency_deleted, projects[] }
                                                  | daily: { ran: true, settled[], completed_deleted, events_deleted, …, completed_pending, completed_oldest_s }
                                                  | daily: { ran: false, last_run, completed_pending, completed_oldest_s }
                                                    Cleanup and retention. `days` sets the event retention window (otherwise
                                                    `[coord] events_retention_days`, default 30). `daily` runs as part of `sdd integrate`
                                                    at most once per day per project. It clears `completed` records for `settle_targets`
                                                    checked off on main and records the run. Manual calls leave this marker unread and unchanged.
abandon_completed(project, target, by, note?, idempotency_key?)
                                                 -> { ok, target, cleared: true, from_holder, by } | { ok, target, cleared: false }   clear a target's `completed` record
                                                    on a person's behalf (`sdd coord abandon-completed <target> --by <name>`). The client rejects
                                                    an empty `by`. If there is no record, return `cleared: false` without an event.
has_release(project, target)                     -> bool                  completion recorded via completed ∪ released{done} (existence check)
done_lease_ids(project, target)                  -> [ lease_id ]          lease_id for every released{done} on this target, events only (see “Reconciling task done”)
lease_by_id(project, lease_id)                   -> { target, holder, expires_at } | null   live lease by ID (database clock)
lease_predecessors(project, target)              -> { lease_id: prev_lease_id }  reclaim chain from `claimed` events
release_fact(project, lease_id)                  -> { outcome, from_holder, released_by } | null  was this specific lease `released`?
                                                    Both release and expiry remove the lease row. Only the event distinguishes them.
                                                    The owner is `from_holder` when `force` is used (e.g. the integrator closes an
                                                    agent's lease after merge). Otherwise use the event issuer `released_by`,
                                                    who is the owner when releasing their own lease.
targets_for_leases(project, lease_ids)           -> { lease_id: target }  reverse lookup of branch targets from commit `Lease:` trailers (`sdd integrate`), events only
```

### Targets (`target`)

| Prefix | Meaning | Footprint | Who claims it |
|---|---|---|---|
| `task:<spec-id>#T-NN` | Task in tasks.md | Task's `(resources:)` or spec resources | Agent before starting work |
| `spec:<spec-id>` | Entire spec (the sole unit of work for quick specs, exclusive access to write documents for standard specs) | Spec resources | Agent (quick) / spec author |
| `resource:<kind>:<name>` | Entire resource (operations, migrations) | The resource itself | Ops/DevOps sessions |
| `slug:<spec-id>` | Spec name reservation until merge (7-day TTL) | — | `sdd new` |

For a task or specification `claim`, the service derives the footprint from shared history at `<remote>/<default>`. Explicit `resources` override the list.
The default `claim` TTL comes from `lease_ttl_s` in the target specification’s class profile. The fallback order is `SDD_LEASE_TTL`, `[coord].lease_ttl`, then 900 seconds. Without an explicit TTL, `renew` preserves the lease’s own renewal window.

### Holder

The `org/team/user/agent/session` format identifies a session and is compatible with a SPIFFE path.
The default holder is `local/<host>/<user>/<agent>/<session>`. The session ID in `.sdd/session`
persists across processes and restarts in a checkout. Override the full holder with `--holder` or
`SDD_HOLDER`. Ordinary `claim`, `renew` and `release` calls require an identifiable agent or an
explicit holder. In v0.x the service does not verify the holder’s identity. Caller authentication
is outside this contract.

## 3. Guarantees

| Property | Backend requirement |
|---|---|
| **Atomic `claim`** | Linearizable create-if-absent on `(project, target)`. Exactly one of N concurrent claims succeeds (C1, C7). |
| **Lease** | Use the server clock (`clock_timestamp()`, independent of transaction start time). After `expires_at` the target is free without `release` and disappears from responses. Only `gc` or a `claim` on that target deletes the expired lease row, emitting one `expired` event per lease in the same transaction. Any `renew` of an expired lease returns `lost` and leaves the row intact, regardless of holder (C2, C3, C39). |
| **Lease discipline** | While the holder keeps renewing, the target cannot be reassigned. Once renewals stop and the lease expires, it can be reassigned and the previous holder's `renew` returns `lost` (C10). |
| **Renewal visibility** | `renewed_at` records the most recent renewal. A new `claim` initializes it alongside `acquired_at`. The values may differ slightly (column `NOT NULL DEFAULT clock_timestamp()`). `list` returns `renew_age_s` (seconds since the last renewal) and `renew_stalled` (gap greater than `ttl/3`) per row. `status` returns a `renew_stalled` count next to `active_leases`. Keep renewal and expiry separate. Read the remaining lease time from `expires_at`. `renew_stalled` is **advisory**. It cannot revoke a lease or affect `ready`, `claim` or refusals. Use the lease's own TTL (`expires_at - renewed_at`, the TTL of the last renewal). Using the client default could flag a healthy renewer on a long lease. The calculation uses the reader's clock and reflects any skew from the database clock. `renewed_at` gives the exact renewal time. |
| **Repeat claim by the same holder** | Equivalent to `renew`. Return ok with the same lease_id, without a conflict. |
| **Footprint overlap on `claim`** | The contract distinguishes two cases. **Direct overlap** means the target's declared resources intersect `resources` on a live lease held by another holder. Refuse with `{ ok: false, blocked_by: [{target, holder, overlap}], hint }` using the same data as `ready` in `blocked_by`. **Overlap only through dependencies** (`dependents` mode, `expanded` input) grants the lease and returns a `warning` with the same details. Refusing on dependency overlap could block all parallel work, so a false positive costs more than a missed conflict. Compare and insert in the same transaction. The guarantee requires **serialized project mutations** (`pg_advisory_xact_lock` on the project name). Row locks cannot protect this `SELECT` because the conflicting rows do not yet exist. With `SDD_COORD_NO_LOCK`, simultaneous claims on different targets with overlapping footprints can both succeed. The switch is intended for tests. The contract permits it elsewhere but offers no guarantee without serialization. **Parallel work within a spec.** Two tasks inherit the same resources from the spec's plan, causing a direct overlap and refusal for the second claim. `ready` gives the same advice. Narrow the footprint with `(resources: …)` in `tasks.md` (effective after the spec merges) or explicit `--resources`. **Both operations expand both footprints.** In the mode specified by `footprint_mode()`, `ready` and `claim` expand both the candidate's footprint and the other holder's live lease footprint. In `none` mode there is no expansion, but `claim` still checks for direct overlap. **`ready` is deliberately stricter for dependency-only overlap.** It omits the target, whereas `claim` grants a lease with a warning. For example, with a live lease on `cmp:root`, a target using `cmp:leaf` that depends on root gets `blocked_by` from `ready` and a lease plus `warning` from `claim`. The adviser may err on the side of caution. The contract allows the two verdicts to differ to preserve parallel work. |
| **Footprint source** | The `claimed` event payload and the response to a successful new `claim` carry `footprint_source` (`derived` from shared history or `declared` by the caller). If shared history is entirely unavailable (no Git or no `<remote>/<default>` ref), `footprint_unjudged` contains the reason. Distinguish an unavailable comparison from a mismatch. Refuse an implicit claim in this case because an empty footprint blocks nobody. This alone does not disqualify an explicit claim because its declared list is independent of shared history and `claim --resources` is meant to work without a full Git setup. Persist the flag in the data so other readers can see it after the process and its stderr have gone away. |
| **Reclaim chain** | If the same holder claims the same target while its expired lease row still exists, include `prev_lease_id` in the `claimed` event payload and response. After cleanup, a `task:` or `spec:` lease keeps this link only if the latest claim, release or expiry for the target in that project is an `expired` event for the same holder. An expired lease from another holder cannot be a predecessor. When reconciling checkmarks (`sdd task done`, `integrate`), accept a commit with a `prev_lease_id:` trailer only if a `claimed` event for the lease closed with `release(done)` names that ID as its predecessor. The free-form payload needs no extra database column. |
| **`renew`/`release` on another holder's lease** | Return `reason: unknown` with `held_by`. For an expired or reclaimed lease return `lost` (reread the row under lock). Transfer requires `release(force, by)` on a person's behalf. |
| **Completion before merge** | `release(done)` records a `task:` or `spec:` target in `completed`. `ready()` excludes it until confirmation. Without a remote, a **different** holder must see `[x]` or `done` (C11, C20). With a remote, a local mark alone cannot clear the record. Neither `ready()` nor garbage collection ever removes a record based on age (C53). `release(abandoned\|failed)` by the **same holder** clears that holder's `completed` record for the target in the same transaction (`completed_cleared: true` in the `released` event). Other holders' records and `handed_off` leave it intact (C31). **Abandon ≠ undo.** Earlier `released{done}` events still satisfy `task done` reconciliation, so a target abandoned after `done` can be checked off using the earlier lease. The integrator receives `warnings[]: stale_release` in `integrate`, `--dry-run` and `--check`. **Gate-based clearance (v0.7, C36/C37).** Publishing `spec_status done` clears the `spec:` record under the project lock in the same transaction if `payload.source == "ci"` (`sdd gates emit` after merging a gate commit) or the event holder differs from the record holder (`sdd approve` in approvals mode). A holder identifies a checkout session (`.sdd/session`, uuid7). An event from the same session leaves the record intact (C20). The post-merge phase of integration calls `settle_completed` to clear a `task:` record after `[x]` appears on `main`. With a remote, the integrator verifies the default branch against the server. After a successful push, run `sdd integrate --post-merge <SHA>` with the merge SHA if confirmation is still pending. Daily cleanup during integration can also clear confirmed records (C54). A human can clear a remaining record with `abandon_completed` (C55). `status` reports the age in `completed_oldest_s`. |
| **Holder chain** | A dependency in `completed` from the **same** holder (whose branch has yet to merge) unlocks the dependent target for that holder alone in `ready().chain_ready[]` (`chain_on`, same claimed / completed_pending / blocked_by filters). Other holders see `deps_open` until `[x]` appears in the file. `candidates[]` stays unchanged (C31). |
| **Reconciling `task done`** | The integrator (`sdd task done`) compares the `Lease:` trailer of a specification commit on `main` with `done_lease_ids(target)` from `released` events with outcome `done`. A match for `task:<spec-id>#T-NN` is sufficient. For `spec:<spec-id>`, the same commit must also name the relevant task in that specification. If there is no direct match, a verified `prev_lease_id:` chain may qualify. `has_release` only indicates completion. Garbage collection retains events for a target with a `completed` record or a lease regardless of age (C52). Once the record is cleared and old events are deleted, the list may be empty. Without confirmation, the integrator refuses to mark `[x]`. An explicit `--force` override leaves a trace in `journal.md` (C29). |
| **`merged`** | The integrator emits this event after the docs commit (`sdd integrate <branch>`). `target: branch:<name>`, `payload: {branch, merge_commit, commits[], targets[], leases[], skipped[]}`. The `targets` have been checked off `[x]` after reconciling `Lease:`. A client whose spec or target appears in `targets` syncs `main` into its checkout without a manual signal. CLI and MCP `emit` accept `merged` only with a `branch:` target (C32). |
| **`remark`** | Reviewer remark (`sdd remark add`/`resolve`). `target: spec:<id>`, `payload: {id: <spec>#<n>, spec, doc ∈ requirements\|plan\|tasks\|spec, req, text, by, to, state ∈ open\|accepted\|rejected, at, why?}`. `check_emit` rejects empty `text` or `to`, `rejected` without `why`, and an `id` belonging to another spec. Fold events to obtain the current state. `add` creates an `open` remark, the first `resolve` closes it and subsequent resolutions are ignored. `allocate(kind="remark:<spec>")` generates `n` because counting visible events could collapse concurrent `add` calls. The result includes `since_cursor` (the feed horizon, like `oldest_cursor` in `changes`, with earlier open remark events retained and included) and `orphan_resolves` (a `resolve` without `add` proves data loss). Backends should omit a history-completeness boolean. Clients cannot infer it because `oldest_cursor` uses global `events.cursor` numbering across projects (C35). |
| **`allocate`** | `id` is globally unique (uuid). `seq` increases strictly within (namespace, kind) and exceeds `floor`. Gaps are allowed (C4). |
| **`changes`** | Concurrent writers cannot lose events. Cursors follow commit order because project mutations are serialized. Replaying from a saved cursor preserves events and may produce duplicates (C5, C12). **Retention.** The collector removes events older than `[coord] events_retention_days` (default 30, overridden by `sdd coord gc --days 30`). Keep events for targets with a `completed` record or lease, open remarks and orphaned `resolve` events. `orphan_resolves` needs every `resolve` without an `add`, regardless of age. Remove a closed remark as a unit once all its events expire (C52). `oldest_cursor` is the feed horizon, one greater than the largest cursor deleted for this project. Before any deletion or migration that initializes the horizon, use the project's lowest event cursor (`0` for no events). Return retained events below the horizon. For a saved nonzero cursor below the largest deleted cursor (`cursor < oldest_cursor - 1`), return `resync` so the client can rebuild state from files and `list()`. A cursor at `oldest_cursor - 1` has already read the last deleted event, so it gets no `resync` (C27, C52). Migration to schema 7 initializes the horizon with its previous value (C56). |
| **Completeness of `sync`** | `sdd sync` reads to the end of the feed, up to `SYNC_MAX_PAGES` pages per call. A page shorter than the effective size (`store.effective_page`) marks the end, even when the requested `limit` exceeds the server cap. If more events remain at the page cap, the command returns a `behind` warning and exit code 3. A cursor beyond the retention window triggers `resync`. Check this flag only on the first page because pagination alone can produce subsequent cursors below the horizon. On the first run, read the tail and report any skipped portion as `tail_only`. The numbers represent cursor differences. Gaps in global numbering can make them differ from the actual number of project events. Use `stats.last_cursor` to estimate how much remains. With a saved cursor and a short page without `resync`, this estimate needs no extra `stats` query. |
| **Janitor** | `gc` is the only project-wide reaper. It removes expired leases (emitting `expired`), expired idempotency keys and old events subject to the `changes` exceptions, for one or all projects. It never removes `completed` records by age (C53). Daily mode also clears records for targets checked off on `main` (C54). Reads perform no lazy cleanup (C27, C38). |
| **Read-only operations** | `list`, `changes`, `ready`, `status`, `read_state` and event lookups (`has_release`, `done_lease_ids`, `lease_by_id`, `lease_predecessors`, `release_fact`, `targets_for_leases`) leave lease and event rows unchanged. The reference backend uses a `READ ONLY` transaction that rejects writes from a read path. Without a remote, `ready` and `status` clear marked `completed` records in a separate mutation (see “Completion before merge”, C38). |
| **Lease scope** | `renew` or `release` with a lease_id from another project namespace yields a client error. Lock only the lease's project (C28). |
| **`ready`** | Deterministic for a given snapshot (files + leases + completed). Returns candidates without reserving them. Considers footprints for all target types (C6, C13, C14). |
| **`emit` trust boundary** | Only the backend generates lifecycle events (`claimed`/`released`/`expired`/`allocated`) through claim, release, reaping or allocation. In addition to client allowlists, enforce rejection with `client_error` **on the server** in `emit`. This prevents a forged `released{done}` from entering `task done` reconciliation (C33). |
| **Idempotency** | `claim`, `renew`, `release`, `emit`, `allocate`, `settle_completed`, `abandon_completed`, `mr_enqueue` and `mr_transition` accept an `idempotency_key` scoped to the project for 24 hours. Reusing the key returns the original response, including `ok:false`. Use a new key for a new attempt. Reusing the key for another operation yields a client error (C8, C23). |
| **Carrying a run stamp over** | Rebasing a queued head can leave the journal's `@sha` pointing to a tree that no longer exists. Preserve the tree where the tests ran by recording `… (carried over from @<original>) @<new>`. On repeated updates keep the **first** SHA. The note goes **before** `@sha` because the freshness check requires a final SHA (`EVIDENCE_SHA_RE`). A trailing note would make the stamp unreadable for `evidence:` conditions. The queue worker and `sdd task evidence --amend-sha` both use `taskcmd.amend_evidence_sha` so their rules stay in sync. |
| **Queue request transitions** | `mr_transition` checks the **state**. `expected_state` is the state the caller observed when deciding on the transition. If the row has moved on, return `state_moved`. This differs from `bad_edge` because an edge can remain legal after someone else's transition (`tested → merged` is valid even if the decision used `enqueued`). The idempotency key identifies an **attempt** via `mr:<id>:<state>:<attempts>:<holder>` (`worker.attempt_key`). The row's `attempts` supplies the attempt number and the holder distinguishes workers. A constant key per request would let a losing worker receive another worker's cached `tested ok` and merge on that verdict, or skip a transition when retrying after reclaim. Each new attempt needs a new key (C41, C51). **Three request SHAs** (schema 6). `head_sha` is the submitted head, `tested_sha` the head the gates actually ran on (after rebase and stamp transfer), and `merged_sha` the head actually merged (fast-forward response). Transitions omitting those values preserve them. Requests closed before migration can legitimately return `null`. Never substitute `head_sha` for missing values, as that would hide differences between heads. `mr_report` shows all three. |
| **`ready` snapshot** | Read leases and `completed` in one transaction under the project lock to compute candidates from consistent state (C25 — `held_by_me`, `explain_limit`). |
| **Schema** | Only an explicit `sdd coord init` runs DDL. Stamp the version only after checking table structure (PK). On opening the store, the client checks version and structure. Refuse mismatches with instructions (`mode: schema_mismatch`, C22, C26). If the database version **exceeds** the code version, raise `SchemaError(newer)` on open and in `init` before any DDL. `init` never downgrades the schema. Advise upgrading the package (C30). |
| **Connection resilience** | After a dropped connection, operations wrapped by `_retrying` reconnect and retry once. Client errors (invalid IDs or arguments) do not trigger degraded mode (C15). |
| **Connections** | Each MCP tool call, renewal cycle and hook lease check opens a connection for that call and closes it after a response or error. For capacity planning, each session makes calls at rate c holding a connection for d. A fraction h of sessions renew leases every τ, holding a connection for d per cycle. Each session commits at rate b and a lease check holds a connection for d_h. Mean concurrent connections λ(N) = N · (c · d + h · d / τ + b · d_h). For n samples the peak bound is the smallest k with n · P(Poisson(λ) > k) ≤ 0.01. This model holds up to the stack's connection rate limit. Beyond that point, call duration increases with load. See the distribution README for measurements and the stack limit. |
| **Degraded operation** | Distinguish two outcomes. A store still unavailable after a retry produces an explicit error and advisory mode (C9). When the store is online but out of connection slots, the server rejects the connection with `too many clients already`, `remaining connection slots are reserved`, `too many connections for role` or `too many connections for database`. All four correspond to SQLSTATE 53300. The code is unavailable during connection, so detection uses the message text. MCP tools and `sdd coord` return `mode: saturated` (CLI rc 2) without reconnecting or entering advisory mode. Advise retrying in a few seconds. For non-Latin `lc_messages`, exhaustion still appears as unavailability (advisory). |

## 4. Events (`changes`)

| kind | When | payload |
|---|---|---|
| `claimed` / `released` / `expired` | Lease lifecycle (`renew` emits no events) | `lease_id, intent, resources, outcome, note`. Add `by, from_holder` for `force`. `abandon_completed` emits `released` with `outcome: abandoned, by, from_holder, note, completed_cleared: true` and no `lease_id`. |
| `allocated` | Sequence number allocated (`target = seq:<kind>:<n>`) | `kind, seq` |
| `decision` | ADR accepted or updated (agent → `emit`, `target = ADR-<stem>`) | `summary, resources[]` |
| `spec_status` | Spec status change at a gate. In approvals mode `sdd approve` publishes the event (holder `human/<by>`). In mr mode `sdd gates emit` publishes it after merging the gate commit (holder `ci/<CI_PIPELINE_ID>`, using `local` in place of the number if `CI_PIPELINE_ID` is absent). Exactly one source per project. | `status, by, source: human \| ci, commit?, doc?`, `completed_cleared?` (v0.7, a trusted `done` cleared the `completed` record). Idempotency key `spec_status:<commit12>:<spec>` uses the gate commit in `mr` or the SHA-256 of the entry header line in approvals mode. |
| `resource_changed` | Resource registry or contract changed (`target = kind:name`) | `summary, resources[]` |
| `merged` | Integrator after the docs commit (`sdd integrate <branch>`, or `sdd integrate --post-merge <sha>` for an MR merged with the Merge button). `target = branch:<name>`, key `merged:<merge-commit-sha>`. Also call `settle_completed` with key `settle:merged:<sha>`. | `branch, merge_commit, commits[], targets[], leases[], skipped[]` |
| `remark` | Reviewer remark (`sdd remark add`/`resolve`), `target = spec:<id>`. `remarks()` folds events into state. | `id, spec, doc, req, text, by, to, state, why?, at` |
| `refusal` | A failed check or a `ready` exclusion made visible to the team (`target = rule:<slug>`). `command` distinguishes the two. Publication is best-effort and requires a configured DSN. The key `refusal:<holder>:<rule>:<sha>` deduplicates repeats. `ts` is the timestamp of the **first** aggregated trace entry (format `2026-10-09T15:53:10Z`, validated at the boundary). It preserves the event's origin in time. `count` ≥ 1 gives the number of aggregated trace entries. Counting events alone would understate the number of refusals. | `command, sha, ts, count` |
| `mr_enqueued` / `mr_tested` / `mr_merged` / `mr_rejected` | Merge queue request lifecycle, `target = mr:<id>`. Only the backend writes these on request state changes. `emit` rejects them so a forged `mr_merged` cannot report a merge the worker never performed. | `spec, base_sha, head_sha, tested_sha, merged_sha, state, gate_result`. Schema 6 tracks submitted, tested and merged heads separately. Earlier closed requests may have `null` values. |

Agent rule. When a `decision` or `resource_changed` event lists `resources` that overlap
the footprint of your leases, **STOP** and reread the ADR or plan.

## 5. `ready()` semantics

1. Candidates include unchecked `[ ]` tasks whose specification has `status: approved` and whose `plan.md` has status `approved` or `done`
   and whose `deps` are all closed. Approved quick specs appear as `spec:<id>`.
2. `[coord] footprint` (`SDD_FOOTPRINT`) selects the footprint mode. `dependents` (default) includes
   the resources and everything transitively *dependent* on them in the `resources.md` registry.
   `direct` includes only the resources themselves. `none` disables overlap checks in `ready`. `claim` still checks for direct overlap with another holder’s lease.
3. Exclude leased targets (`claimed`), targets in `completed` until the file shows completion
   (`completed_pending`), targets with open dependencies (`deps_open`), targets whose footprint
   overlaps a live lease held by another holder (`blocked_by: [{target, holder, overlap}]`),
   and targets awaiting approval of their **requirements** (`not_approved`) or **plan**
   (`plan_not_approved`). The last two reasons distinguish which gate comes next. The list is
   **open-ended**. New reasons may be added alongside existing ones. Unknown values do not
   indicate a tool error. Only statuses awaiting a gate (`draft`, `in-review`) need explanations.
   Entries for accepted specs would crowd useful explanations out of the `explain_limit` window.
4. Sort by priority → spec → task. `excluded[]` explains exclusions up to `explain_limit` rows.
   `excluded_total` counts all exclusions found. If it exceeds the length of `excluded[]`,
   the list is truncated. `coord_status().starved` means neither ordinary candidates nor `chain_ready` entries
   are available and other holders own or block targets. Consider refining resource boundaries or involving the integrator.
5. `tree.sha` is the short SHA of `HEAD`. `ready` builds its model from the working copy and may include
   uncommitted changes. `tree.ref` is the `<remote>/<default>` ref, and `tree.lag_commits`
   is the number of commits behind. Lag is advisory. A large lag may yield no false candidates,
   while a smaller lag could still suggest completed tasks. `lag_commits: null` means unknown
   (no Git, missing ref or unreachable object). `0` means up to date. Reads can proceed with
   unknown lag. With `explain=true`, when both `candidates` and `chain_ready` are empty,
   `why` explains the result with counts.

Candidates are unreserved. Always call `claim()` after `ready()`. If refused, try the next candidate.

## 6. Agent protocol (turn cycle)

```
start:   coord_status → changes(cursor) → ready()
work:    claim(task) → [renew every ttl/3] → work on your branch/worktree → commit (spec:, Lease: trailers)
finish:  push/MR → release(done). The integrator marks [x] in tasks.md on main (sdd task done).
adr:     emit(decision, target=ADR-<stem>, resources) immediately after writing the ADR
stop:    renew → lost | decision overlaps my resources | store unavailable (advisory mode)
retry:   mode: saturated (store online, no slots) → retry in a few seconds. Advisory mode does not apply.
```

See `SDD/AGENTS.md` for branching, merging and how to handle `lost`, `failed` or unavailable coordination.

## 7. Backends

| Backend | Status | claim | lease/TTL | Event serialization | allocate | changes |
|---|---|---|---|---|---|---|
| **PostgreSQL** | Reference implementation. Passes `sdd test conformance` in an isolated `conformance_<id>` schema without affecting the shared stack. | `INSERT … ON CONFLICT DO NOTHING` | `clock_timestamp()` with cleanup by `gc` and `claim` on that target | `pg_advisory_xact_lock(hashtext(project))` | UPSERT increment | `bigserial` |
| Redis 8 / Valkey | Contract only, unimplemented | `SET NX PX` + Lua release | Native TTL | Single-threaded | `INCR` | Streams |
| NATS KV | Contract only, unimplemented | `Create` / `Update(rev)` | Per-key TTL (2.11+) | Stream ordering | KV revision | JetStream seq |
| git-refs | Contract only, unimplemented (solo/offline) | `push --force-with-lease=<ref>:` | Commit timestamp + client cleanup | Single writer | Tag CAS | `git log` |
| SQLite | Contract only, unimplemented (solo, one machine) | `BEGIN IMMEDIATE` + `INSERT OR IGNORE` | Column + cleanup | Writer lock | `UPDATE … RETURNING` | `rowid` |
| k8s Lease | Liveness only (no server-side expiry) | `resourceVersion` CAS | Client convention | — | — | — |

To add a backend, put a class in its own module under `sddcp/coord/` and implement
`allocate/review/claim/renew/release/completed/clear_completed/settle_completed/abandon_completed/list/snapshot/changes/emit/gc/stats/has_release/done_lease_ids/targets_for_leases/purge_projects/init_schema/schema_version/check_schema`,
plus `lease_by_id`, `lease_predecessors`, `release_fact`, `stale_projects` and the `mr_*` queue operations.
Check the interface against `PostgresStore`. The `_retrying` decorator covers only a subset of the methods.
Register the backend by DSN scheme in `open_store()` and verify that `sdd test conformance` passes.

## 8. Versioning

`schema.sql` is idempotent (version 7). Only `sdd coord init` applies it. Run this command after
upgrading the package. The version is stored in `coord_meta.schema_version`. The client refuses
to proceed on a version mismatch. For a contract change, bump the minor version here and in the
coordination service code. Clients check `coord_status().contract`. The daily collector run
from `sdd integrate` enforces event retention (`[coord] events_retention_days`, default 30).
Run `sdd coord gc` manually in projects without merges.

## 9. Permission to start a dependent task

Contract 0.12 supports independent review of A followed by permission to issue **one new lease for B**. Without a rule the usual chain applies. Before enabling review, upgrade all writing clients and the collector to contract 0.12. The database schema remains at 7. Older clients with direct database access can bypass this check. Holder IDs are trusted. The reviewer and executor must have distinct IDs and separate checkouts. Do not use the test setting `SDD_COORD_NO_LOCK`.

Use two clones with the A → B dependency in `tasks.md` and check each holder using `sdd coord status`. The reviewer runs the Bash examples unless a step names the executor. Substitute the actual values. Use the returned `cursor` for the next change, starting at 0. Read the current version with `show`.

```bash
A='task:feat-demo#T-01'
B='task:feat-demo#T-02'
sdd coord review "$B" show
sdd coord review "$B" require --cursor 0 --after "$A" --executor "$EXECUTOR" --branch next --ttl 3600
```

- The executor finishes A with `release --outcome done`. Check the lease and outcome in `changes`. On a clean branch named `next` from A, `ready` may list B in the executor's `chain_ready`. A direct claim on B remains blocked, even with `--resources`. The rule also blocks a whole-spec lease on `spec:feat-demo`. You cannot enable it with a live lease on B or the whole spec.
- The reviewer fetches the Git object and checks its contents and full SHA. Acceptance requires a commit containing the dependency and exactly one `Lease:` trailer matching the executor's latest completed lease for A. The `completed` entry must still be present. A line in the message body, a trailer on an ancestor or a later commit without the trailer is insufficient.
- For rework, run `sdd coord review "$B" return --cursor "$CUR" --sha "$SHA" --note 'rework'`. This closes the transition. A text remark alone leaves the rule unchanged. The executor fixes A under a new lease, finishes it and moves the starting branch to the new commit. Check the new object and record **two** decisions.

```bash
sdd coord review "$B" accept --cursor "$CUR" --sha "$SHA"
# CUR_ACCEPT is the cursor returned by accept
sdd coord review "$B" grant --cursor "$CUR_ACCEPT" --sha "$SHA"
```

The executor runs `sdd coord claim "$B"`. Under the project lock, a new claim verifies the holder, completion of A, current branch, HEAD, clean worktree and deadline according to the database clock. The Git status check has a three-second timeout and describes the checkout at read time. Avoid concurrent edits in that checkout. The check covers untracked files and changed submodules. Ignored files are excluded.

Success consumes the grant (`used`). A resource conflict leaves it available. An existing lease stays valid. Claiming your own live lease renews it. Starting again after release or loss requires a new accept and grant. Replaying a key within 24 hours returns the saved response without issuing or renewing a lease. Check the live lease separately. To establish integration, verify the integrator's event, the task mark on the shared branch and commit ancestry, for example `git merge-base --is-ancestor "$SHA" origin/main` after fetching a history that preserves commits.

Only the original reviewer may change an active rule, using its current cursor. `revoke` blocks a start. Expiry, return and revocation keep the rule in force. A separate `disable` on completion or cancellation restores autonomous operation. To change the terms, pause the executor during disable and reinstallation with the new cursor. In `changes`, the `chain_review` event cursor gives the new version and `payload.previous_cursor` gives the previous one. The latest state in `coord_project_state` survives event collection, including its cursor after disable. After a disconnect, read `show`. The `state` field reports the last decision and `expired` indicates expiry. Only `claim` checks all conditions.

Refusal reasons start with `review_`. For `review_stale`, reread the decision. For `review_checkout`, check the branch, revision and worktree. For `review_completion`, proof of A's completion has changed or is missing. Check integration and leases. After confirming integration, the reviewer can explicitly end the rule. For new work on A, finish under a new lease and repeat review. A `review_corrupt` refusal blocks issuance until data is restored. MCP `review` uses the same actions and fields. Use `ttl_s` for `--ttl` and `idempotency_key` for `--key`.
