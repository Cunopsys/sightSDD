---
status: in-review
owner: {{OWNER}}
---

# AGENTS.md — AI Agent Instructions

> Read first. English / Русский · `../README.md` · [Prompt](PROMPT.md)
> Gates: `sdd approve` (hash in `approvals/`) or merged MRs (CODEOWNERS); `sdd validate` and the pre-commit hook enforce them.

## Project Overview

your-project — замените строкой о проекте

- Business context: `prd/core.md` (KPI, personas, non-goals — reference by ID, do not duplicate content)

## Toolchain

Python 3.11+ | stdlib | pip

- Build: `pip install -e .`
- Test: `sdd test conformance` · `sdd test e2e`
- Lint: `ruff check .`
- Process checks: `sdd validate` (all commands also as `python -m sddcp …`)

## Naming & Statuses (single source)

- Spec directory: `specs/<type>-<slug>/`, type ∈ `quick | feat | ai | fix | refactor | infra | arch | analysis | ops`.
  Identity = `<type>-<slug>` + `uid`; `seq` is allocated by coordination — **never pick a number or rename a spec.** Create specs only via `sdd new <type> <slug> --owner <user>` (`owner` = your commit login).
- Task class = profile: `feat/ai/fix/refactor → dev`, `infra → devops`, `arch → architecture`, `analysis → analysis`, `ops → ops`, `quick → quick`. Read `profiles/<class>.md` at intake: resource kinds, risk policy, gates, DoD, skills, lease TTL.
- Statuses (front matter `status:`): `draft → in-review → approved → done`; abandoned = `dropped`.
- Priorities: `P0` critical · `P1` high · `P2` normal · `P3` low.
- Acceptance criteria: Given / When / Then.
- Requirement IDs `REQ-NN`, `NFR-NN` are local to their spec; cross-spec reference = `<spec-id>#REQ-NN`. Never renumber existing IDs.
- Resources: `resources: [kind:name]` in `plan.md` (`spec.md` for quick) — IDs from the registry (`specs/resources.md`, gate `registry`; `kind ∈ cmp|db|env|pipeline|secret|system|doc|data|contract|service`). New resource → add a registry row first; tasks may narrow: `(resources: kind:name)`.
- Task line: `- [ ] T-NN [P0] text → REQ-NN (deps: T-NN | —) (resources: kind:name)`.
- Code commits (any path outside the process-doc prefixes — by default only `SDD/`; the project's own `docs/` is code unless `[hooks] doc_prefixes` names it — and `exempt_prefixes`; `tests/` and `githooks/` are code) carry **both** `spec: <type>-<slug>` and `Lease: <lease_id>`; the commit-msg hook enforces them (`[hooks] require_lease`). Docs-only, merge/revert/fixup exempt; a step outside a task: `spec: none`.
- Missing information → `[NEEDS CLARIFICATION: what]` in the draft and ask; validate blocks `approved`/`done` with it outside code.

## Workflow Phases

### Phase 0: Intake

Classify before working:

1. Fits one page, no architectural decisions, no new dependencies → **quick**.
2. Normal unit of work → matching type: behaviour/code → `feat|ai|fix|refactor`; environments/pipelines → `infra`; boundaries, contracts, storage → `arch`; a question before deciding → `analysis`; live-system incident → `ops`.
3. Spans multiple specs, or changes KPI / scope / personas → **initiative** (charter in `prd/initiatives/`; core changes via `prd/prompts/amend.md`).
4. Unsure → ASK the user.

Then read `profiles/<class>.md` and the skills it lists.

### Phase 1: Project Init (once per project)

When `specs/constitution.md` has status `draft` and `prd/core.md` exists:

1. Fill `specs/constitution.md` and `specs/architecture.md`; the **Resources registry** lives in `specs/resources.md` (`kind:name`, dependencies, owners); ADR per significant decision.
2. Fill this file (gate `agents`).
3. **STOP → GATE 1** (`sdd approve gate1 --by <name>` or MR).

### Phase 2: Specify

1. `sdd new <type> <slug> --owner <user>` (reserves ID + `seq` via coordination).
2. Fill `requirements.md` (or `spec.md`). Set `origin:` — core IDs, an initiative path, `incident:<id>`, or `none`.
3. Status `in-review`. **STOP → GATE 2.** Quick: no plan/GATE 3 — GATE 2 approves the spec, GATE 4 accepts the result.

### Phase 3: Plan

1. Order: planning starts with the graph — `impact`, `why`, `history` first, conclusions cross-checked with grep; `changes()` for recent decisions.
2. Fill `plan.md`; set `resources:`; new ADR for each significant decision, then `emit(decision, resources=…)` so in-flight sessions see it.
3. Fill tasks.md before gate3. Deps and `(resources: …)` are what `ready()` schedules on — make them honest.
4. Status `in-review`. **STOP → GATE 3.**

### Phase 4: Implement (coordinated)

1. Check plan SHA and `tasks.md` deps across checkouts. If they differ, update both checkouts and rerun local `ready`. Loop per task: `ready(spec_id=…)` → `claim(target)` → task branch → tests + lint → commit both trailers → `release(lease_id, done)` → `sdd task done <spec-id>#T-NN --check` (refused → re-claim, commit with new `Lease:`, release) → push/MR. Never edit `tasks.md` in a task branch. The integrator alone marks `[x]` on `main` after merge, matching the merged `Lease:` to `released(done)` within retention. Until then: `completed_pending`. Max one task (`claim` won't check), one lease per task. Long runs: `sdd coord run -- <cmd>` (leases expire silently).
2. `claim` → `ok:false` (held target or direct footprint overlap): try next. Only `excluded[]` left: wait or coordinate with `blocked_by`. `reason: unknown` means another holder (see `coord_status().holder`).
3. A `decision`/`resource_changed` event overlapping your resources → STOP, read the ADR, adapt the plan (amend → re-approve if it changes). A `merged` event naming your spec/target → `sdd sync` (it reports it as `merged_mine`; rebase your next-task branch), then continue.
4. Risk classes (profile): read/draft/branch code → proceed; side-effect → profile policy (ask); prod side-effect or merge → human approval.
5. A task fails 3 times → STOP and ask. Discovered bug/debt/infra need → new `fix`/`refactor`/`infra` spec (never fix silently).

### Phase 5: Wrap-up

1. `sdd validate --fix`; `sdd graph ingest` only where graph writing is enabled (`sdd graph enable`); do not enable it to silence a refusal.
2. Non-obvious findings → `memory/lessons.md`; `analysis` → `report.md`; `ops` → evidence in `journal.md`, postmortem, `fix` spec.
3. Registry/contract changed → `emit resource_changed` (target `kind:name`); ADR written → `emit decision` (target `ADR-<stem>`; `sdd adr amend` emits it); both with `summary`, `resources`.
4. Ticking DONE is the owner's step before gate4. Release leases. **STOP → GATE 4** (`sdd approve <ID> gate4 --by <name>` / MR).
5. Gate 4 rejects unchecked DONE items (`sdd dod <id>`) and stale runs required by `evidence:`. Bypasses are marked. Log runs before final `release` (`sdd task evidence <id> "e2e N/N"`, `skills/gate-in-mr`).

## Branching & Merge

- One task = one branch = one holder: `spec/<spec-id>/<T-NN>` (quick: `spec/<spec-id>`), one worktree per session (`git worktree add ../wt-<session> -b <branch>`); never work on `main` or someone else's branch. A lease is bound to the checkout that claimed it: claim where you commit.
- A bare `spec/<spec-id>` is **only for a quick spec**: git cannot create it once a task branch exists, and the reverse order fails too (`rc 128`).
- A flat `spec/<id>-T-NN` is forbidden: git creates it silently, but it is **not recognised by** the branch-name parser, so `sync` stops warning that your lease is lost (`skills/rebase-mr`).
- `chain_ready[]` — a dep you `released(done)`, not yet `[x]`: branch `T-N+1` off your OWN `spec/<id>/T-N`, each commit with its task's `Lease:`, rebase after `T-N` lands, drop it with `claim(T-N)` → `release(abandoned)`. Same spec and holder only (`skills/rebase-mr`).
- Finish a task: `git rebase <remote>/main` before the tests. Merge into `main`: integrator/human per `risk_merge` — agents never merge.
- `INDEX.md` merges as `ours` (driver once per clone); after any merge run `sdd validate --fix` (`skills/rebase-mr`). Journal lines are written on main; a task branch commits only its own evidence line.
- An external `sdd` (no vendored `sddcp/`): pin it — `sdd version --pin`; `enforce = true` makes the hooks refuse a mismatch (`skills/rebase-mr`).
- `sdd.toml [gates] mode = "mr"`: a gate is a merged MR and `sdd approve` refuses (`SDD/README.md` §Гейты; `sdd gates check` in CI). `sdd new` in this mode writes the main doc `in-review` itself; commit before push — `pre-push` refuses a branch not ahead of the default. **Never set `approved`/`done` yourself.**

## Review Recipe

- Reviewer ≠ owner (`--self` only solo, marked); the gate is one docs-only commit, in `mr` status-only on the author's head, no second MR. The criterion is «the gated doc is not substantively changed AFTER the gate commit»; exception — gate4 of a spec with `tasks.md` goes off `main` after the integrator's `[x]` (`skills/gate-in-mr`).
- Remarks → a list to the owner; never change statuses or edit the spec under review. Editing an approved doc: `status: in-review` **and** tell the reviewer — the gate needs re-approve (`skills/remark-channel`).

## Lost / Failed / Handed off

- `renew` → `lost`: stop, `changes()`, re-claim — and your next commit carries the **new** `Lease:`. `ok:false` means the work is no longer yours: push `wip/<holder>/<T-NN>`, one line in `journal.md`, next candidate (`skills/lease-lost`).
- BEFORE a run longer than the TTL: `sdd test` renews your `task:`/`spec:` leases, any other long command goes through `sdd coord run -- <cmd>`, by hand `sdd coord keepalive <lease_id>`.
- `release` → `lost` with the work committed: re-claim and `release(done)` at once with a note naming the lost lease and its commits.
- 3 failures → `release(failed, note)` and ask; dropped on instruction → `release(abandoned)`; only a human hands a lease over (`release --force`). Stopping without releasing holds the target till the TTL.

## Coordination Unavailable (advisory mode)

- `mode: advisory` (offline after retry): read, draft, work only on held targets in your branch. At the last confirmed `expires_at` stop work and commits until `claim` succeeds and events are reconciled. Hook warnings never renew leases. No new claims, side effects or merges.
- Log `ADVISORY <target> <ISO-ts> <what>` in `memory/personal/<holder>.md`. Reconnect: re-`claim` held targets, reconcile `changes()` from your cursor, clear entries. `mode: saturated` (no free connection): retry in seconds.

## Judgment Boundaries

### ALWAYS (auto-approve)
- Read any file; run tests, linters, `sdd …`, graph MCP tools; `sdd new`; update `memory/lessons.md`; claim/renew/release your own leases.

### ASK FIRST
- Anything at GATE 1–4; adding dependencies; changing public API contracts or DB schema; deleting files; deviating from an approved `plan.md`; editing `prd/core.md`; side-effects per the class profile; overriding another holder's lease.

### NEVER
- Code without an approved spec/plan (except an approved quick spec).
- Work on a target another holder has claimed; edit spec documents of a spec you don't hold.
- Edit `approvals/`, `specs/INDEX.md`, `adr/INDEX.md` by hand; modify `specs/templates/`, `profiles/` frontmatter, `prd/prompts/`, an existing ADR's Decision (clarify: `sdd adr amend`; change: supersede).
- Renumber, rename or reuse IDs; delete requirements (mark `dropped`).
- Force-declare a gate passed, skip `sdd validate`, ignore failing tests, delete tests to pass, commit secrets, run prod side-effects without the profile's approval.

## Context Map

- `specs/constitution.md` (**read first**) · `prd/core.md` · `specs/architecture.md` · `specs/resources.md` (Resources registry) · `profiles/<class>.md` · `specs/definition-of-done.md` · `adr/` · `memory/lessons.md`; contract/graph docs — root `AGENTS.md`.
- Graph answers carry their own freshness (`ingested_at`, `stale`); `impact`/`why` stay advisory.

## Session Startup Sequence

1. Read this file and `specs/constitution.md`.
2. `coord_status` (`holder` = `.sdd/session`) · `sdd sync` — ff-merge + events since your cursor; **rc 3 = stop and act**.
3. `specs/INDEX.md` — your specs in `approved`/`in-review`; `ready()`.
4. `memory/lessons.md` — skim headers.
5. `sdd validate` — fix process issues first; then `ready(spec_id=…)`, or Phase 0 for a new task.
6. Branch cleanup, **yours only** — «yours» = the tip commit's `%(authorname)`, not the name prefix: merged into `refs/remotes/<remote>/<default>` → `git branch -d`; in progress → keep; closed without merge → journal the head sha first (`skills/rebase-mr`).

Do not preload the repository: read spec folders only when working on them.

## Code Style

ruff, line length 120

## File Structure

Код в `sddcp/`, процесс в `SDD/`, в `tests/` — сценарии e2e и обёртка ci-local.
