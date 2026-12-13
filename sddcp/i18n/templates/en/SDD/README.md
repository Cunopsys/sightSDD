# SDD — Spec-Driven Development

[Project README](../README.md)

> Gates use approval records in `approvals/` or a gate commit in `mr` mode. Checks run through `sdd validate`
> and `githooks/` (validation and graph integrity). Use `sdd graph` for project knowledge and `sdd coord` for coordination.
> All commands use the `sdd` CLI (package `sddcp/`, see the root README).

One adaptive workflow for development with AI agents. **Specifications define requirements and code implements them.** Choose the level of rigor for each task at intake.

---

## Key principles

1. **Each requirement has one home.** Record it once in the specification’s `requirements.md`. The PRD core holds only business context (problem, KPIs, personas, Non-Goals), which specifications reference by ID.
2. **PRD-lite.** Create the PRD core (`prd/core.md`) once after a team discussion and update it infrequently. Use specifications for everyday work. Larger initiatives get a charter in `prd/initiatives/`.
3. **Automate verification.** `sdd validate` checks placeholders (except in `draft`/`in-review` and only in the files and text listed in the Tools table), traceability, registries and approval integrity. Running the validator is part of the Definition of Done.
4. **Record gate decisions in Git.** In `approvals` mode, `sdd approve` records the approver’s name, timestamp and hash of the approved content. The validator reports changes after approval, subject to the exceptions in Gates and teamwork. In `mr` mode, the reviewer changes only status lines in a separate commit and the integrator merges the MR. All `sdd approve` examples below assume `approvals` mode.
5. **Stable IDs.** Never reuse or renumber IDs. Keep retired items and mark them `dropped`.
6. **Agent independence.** The core uses plain Markdown files and `AGENTS.md`. It works with Claude Code, Cursor, Qwen Code, Aider, OpenCode and any agent that reads project files.

---

## Task levels

| Level | When to use | Artifacts | Gates |
|---|---|---|---|
| **Quick** | Script, configuration, small edit (hours) | One-page specification `specs/quick-<slug>/spec.md` | gate2 (specification) + gate4 (acceptance), no plan |
| **Standard** | Feature, bug fix, refactoring, infrastructure, architecture, analysis, operations (days) | `requirements.md` → `plan.md` → `tasks.md`, task class in `profiles/<class>.md` | GATE 2 (requirements), GATE 3 (plan) + profile gates |
| **Initiative** | Epic spanning several specifications or a change to scope/KPIs (weeks or more) | Charter in `prd/initiatives/` + N specifications | Charter approval + gates for each specification |

GATE 1 covers the constitution and architecture. Agent instructions and the resource registry have separate `agents` and `registry` gates. Repeat the relevant gate after changing an approved document. GATE 4 is the final human review of the result.

---

## Structure

```
.
├── README.md                  # This file
├── AGENTS.md                  # AI agent instructions (agent entry point)
├── PROMPT.md                  # Starting prompt for the agent
├── prd/
│   ├── core-TEMPLATE.md       # PRD core template (copy to prd/core.md)
│   ├── prompts/
│   │   ├── generate.md        # Generate the core from raw notes or meeting minutes
│   │   ├── clarify.md         # Agenda questions before a meeting or clarifications on a draft
│   │   ├── validate.md        # Independent review (use a separate agent/session)
│   │   └── amend.md           # Incremental core changes for initiatives
│   └── initiatives/
│       └── TEMPLATE.md        # Initiative charter template
├── specs/
│   ├── constitution.md        # Stack, principles, standards (fill in at initialization)
│   ├── architecture.md        # System architecture
│   ├── definition-of-done.md  # DoD: base profile + profiles by type
│   ├── resources.md           # Resource registry
│   ├── INDEX.md               # Specification registry — GENERATED (sdd validate --fix)
│   └── templates/             # Specification templates (do not edit)
│       ├── architecture/      #   arch: driver, quality attributes, registry changes
│       ├── analysis/          #   analysis: question, hypotheses, report
│       ├── ops/               #   ops: runbook, approvals, evidence
│       ├── quick/             #   one-page specification
│       ├── feature/           #   requirements + plan + tasks
│       ├── ai-feature/        #   + model, prompts, evaluation, fallback, cost
│       ├── bugfix/            #   reproduction, root cause, regression
│       ├── refactor/          #   current/target state, invariants
│       └── infrastructure/    #   SLO, migration, rollback, runbook
├── profiles/                  # Task class profiles: dev devops architecture analysis ops quick
├── adr/
│   ├── TEMPLATE.md            # ADR template (Y-Statement, append-only)
│   └── INDEX.md               # ADR registry — GENERATED
├── memory/
│   ├── lessons.md             # Shared project memory: bugs and patterns (review additions)
│   └── personal/              # Each participant’s personal memory (no review)
├── skills/                    # Review, MR gates, mutation testing, rebasing, review comments
├── approvals/                 # Gate approval records (written only by sdd approve)
└── (tools — `sdd` CLI, package ../sddcp: validate · new · approve · graph · coord · mcp · hook · test)
```

---

## How to work

### Scenario A: new project

1. **Collect your raw notes** — a free-form product description and meeting notes.
2. **Prepare a discussion agenda (optional).** Run the notes through `prd/prompts/clarify.md` to get questions for a team meeting *before* generating the core.
3. **Generate the PRD core.** Give the agent `prd/prompts/generate.md`, the raw notes and the discussion results. The agent saves the result to `prd/core.md`.
4. **Run an independent check.** Use a separate session or another agent to apply `prd/prompts/validate.md` to `prd/core.md`. Fix the issues found.
5. **Review the core as a team.** In `mr` mode, follow the reviewer instructions under Gates and teamwork for this and subsequent gates. In `approvals` mode, approve the core with the following command.
   ```
   sdd approve prd --by <reviewer-name>      # solo: --by <your-name> --self
   ```
6. **Start the agent** with `PROMPT.md`. The agent uses the core and the stack discussion to fill in `specs/constitution.md` and `specs/architecture.md`, then stops at GATE 1.
7. **GATE 1 and two separate decisions.** Review the constitution and architecture, then the completed `AGENTS.md` instructions and the `specs/resources.md` registry. In `approvals` mode, run one command for each decision.
   ```
   sdd approve gate1 --by <reviewer-name>    # solo: --by <your-name> --self
   sdd approve agents --by <reviewer-name>
   sdd approve registry --by <reviewer-name>
   ```

### Scenario B: new feature (daily workflow)

1. **Create a specification.**
   ```
   sdd new feat login-flow --owner ivan
   ```
   The specification gets the ID `feat-login-flow`. Its identity combines this ID with `uid` (uuidv7). When coordination is configured, the service reserves the ID and allocates `seq`. The PRD remains unchanged.
2. **The agent fills in `requirements.md`** (Phase 2 in AGENTS.md) with an `origin:` reference to a KPI or persona in the core. For a technical task, use `origin: none`.
3. **GATE 2.** Review the requirements. In `approvals` mode, run `sdd approve <spec-id> gate2 --by <name>`. In `mr` mode, use an MR with a reviewer commit.
4. **The agent fills in `plan.md`** with `resources: [kind:name]` (plus an ADR for significant decisions and `emit decision`), then derives `tasks.md` from the plan.
5. **GATE 3.** Review the plan and tasks. In `approvals` mode, run `sdd approve <spec-id> gate3 --by <name>`. In `mr` mode, approve the plan through an MR.
6. **The agent implements the work** — `ready()` → `claim` → task → `release`. Run tests and the linter after each task and `sdd validate` before declaring completion. Parallel agents receive tasks that do not overlap.
7. **GATE 4.** Accept the result. In `approvals` mode, run `sdd approve <spec-id> gate4 --by <name>`. In `mr` mode, once the integrator marks the tasks complete, the reviewer opens a separate MR from the default branch to set the specification status to `done`.

### Scenario C: quick task

```
sdd new quick nginx-log-parser --owner ivan
```
The agent fills in `spec.md` (goal, requirements, constraints, DONE criteria). Approve the specification at GATE 2 and accept the implementation at GATE 4. Skip the plan, task list and GATE 3. In `approvals` mode, use the commands from scenario B. If you work alone and own the document, add `--self` to mark the record `self-approved`. In `mr` mode, both gates can take place on the author’s branch.

### Scenario D: bug fixes, refactoring, infrastructure

Follow scenario B with types `fix`, `refactor` or `infra`. Their templates include specialized sections (root cause, behavioral invariants, rollback plan).

### Scenario E: large initiative

1. Copy `prd/initiatives/TEMPLATE.md` into the same directory under the initiative’s name. Complete the charter and commit it. For changes to the PRD core, follow `prd/prompts/amend.md` and approve the core separately.
2. Charters have no built-in gate. Conduct a team review and record the decision, decision maker, date and full Git SHA of the reviewed charter revision. Use the MR description or a separate Git record such as the project decision log.
3. Break the approved initiative into specifications. In each, reference the existing charter relative to `SDD/` using `origin: prd/initiatives/<file>`. Replace `<file>` with the file name including its extension. Apply each specification’s own gates.

---

## Gates and teamwork

Five mechanisms keep the workflow consistent.

1. **Approval records.** In `approvals` mode, `sdd approve` saves the reviewer’s name, timestamp and SHA-256 of the approved content in `approvals/`. Comparisons tolerate changes to `[x]` marks on DONE items. For specification documents only, the comparison may normalize the `status:` line in the header to the status set by the recorded gate. For example, a gate3 record remains current when the status of `plan.md` changes from `approved` to `done` and the rest of the content matches. This exception excludes status lines in the body and in project documents. If `sdd validate` reports “changed after approval”, repeat the gate. Never edit records in `approvals/` manually. In `mr` mode, the reviewer records approval in a commit that changes only the status lines of gated documents. `sdd gates check` verifies this commit.
2. **Git hooks and CI.** `commit-msg` requires `spec:` (and `Lease:` when `require_lease` is enabled). `pre-commit` runs `sdd validate`. On the default branch, if coordination is configured, `post-commit` and `post-merge` try to release slug reservations for specifications that have reached the branch. The integrator appends commit entries to `journal.md` using `sdd task done`, `sdd task journal` or, in `approvals` mode, `sdd approve <ID> gate4 --by <name>`. On the server, `sdd hook commit-range` and `sdd gates check` verify MR commits.
3. **Regular validation.** Each participant runs `sdd validate` before and after work. The agent must run it before reporting completion every time (see AGENTS.md and the DoD).
4. **`mr` mode** (`sdd.toml [gates] mode = "mr"`). A merged MR grants the gate. **The gate record is the gate commit** in Git history (the latest commit to set `status: approved|done`). `sdd validate` reads it under the same rules as an approvals record. `SDD/approvals/` is read-only history and `sdd approve` refuses to run. An `approved/done` document with a missing or outdated gate commit fails `validate`. Git history is required (`GIT_DEPTH: 0` in CI).
5. **Reviewer instructions** (mr mode). Make a status commit on the **author’s branch** without a second MR. Use a separate branch only for gate4 of a specification with `tasks.md` because the integrator checks off tasks on `main` after merge (see `gate-in-mr`). Set `status: approved` in the document (for gate4, set `done` after checking `sdd dod` and evidence). Run `sdd validate`. An “INDEX.md is stale” warning is acceptable. The index is derived data. After merge the integrator rebuilds it on `main` with `sdd integrate --post-merge <merge-commit-sha>`. Reviewers must omit `--fix` to avoid conflicts between review MRs over `INDEX.md`. The `merge=ours` driver in `.gitattributes` works only locally. Commit **only** the `status:` line under your own name (≠ owner, no `Lease:`/`Session:`). Open an MR using the hosting service’s web interface, CLI or project script. The `sdd-gates` job checks reviewer independence, a separate commit and the absence of agent trailers, then the MR can merge. Check locally with `sdd gates check --base main --head HEAD`. In approvals mode, run `sdd approve <id> gate2|gate3|gate4 --by <name>` and make one docs-only commit. With hosting, use a `review/<n>` branch. Without hosting, skip `review/<n>` and commit specification documents (output from `sdd new` and changes to gated documents before approval) and `approvals/` records directly to `main`, then push to the remote. Push the approved plan (`spec.md` for quick) before claiming work because claim reads it from remote `main`. The restriction on working on `main` (`SDD/AGENTS.md`, Branching & Merge, and `SDD/skills/rebase-mr.md`, Task branches) applies to task branches. Without hosting, specification documents go to `main`.

**Git in this template.** The root repository provides history and pre-commit checks
(enable with `git config core.hooksPath githooks` at the root). The source of truth
for gates depends on the mode. In `approvals`, use the records in `approvals/`. In `mr`, use
the gate commit from Git history (item 4 above).

---

## Tools

Rows with `sdd approve` apply only to `approvals` mode. In `mr` mode, use an MR with a separate reviewer commit for the same documents, as described above.

| Command | Purpose |
|---|---|
| `sdd validate` | Runs all checks. Looks for placeholders (`{{…}}` containing Latin letters, digits and underscores, `[NEEDS CLARIFICATION`, `REQ-NN`/`NFR-NN`/`AIQ-NN`) in `*.md` under `SDD/`, excluding `specs/templates/`, `prd/prompts/`, `memory/personal/`, `approvals/`, the frozen legacy directory, files with `TEMPLATE` in their names, `INDEX.md` and `journal.md`. Skips inline code and triple-backtick blocks (to the end of the file if unclosed), except that `AGENTS.md` template slots are checked there too. Placeholders are errors when status is absent or has any value except `draft` and `in-review`. Specification files use the main document’s status, `plan.md` uses its own and `tasks.md` uses the status of `plan.md`. Also checks front matter (uid, type, status), origin → PRD core, duplicate seq/uid, resources → registry and class profile, tasks (deps/resources/REQ), indexes and approvals |
| `sdd validate --fix` | Also regenerates `specs/INDEX.md` and `adr/INDEX.md` from the actual files |
| `sdd new <type> <slug> [--owner name]` | Creates `<type>-<slug>` with uid, reserves the ID and obtains seq through coordination (if configured), copies the template and updates the index |
| `sdd coord ready / claim / renew / release / list / changes` | Coordinates agent tasks (contract in `../docs/coordination-contract.md`) |
| `sdd graph ingest / status / snapshot` | Builds and inspects a knowledge graph from SDD files (`../docs/graph-schema.md`) |
| `sdd approve prd --by <name>` | Approves the PRD core |
| `sdd approve gate1 --by <name>` | GATE 1: constitution + architecture |
| `sdd approve agents --by <name>` | Agent instructions in `AGENTS.md` |
| `sdd approve registry --by <name>` | Registry in `specs/resources.md` |
| `sdd approve <ID> gate2 --by <name>` | GATE 2: specification requirements (quick uses gate2 for the specification and gate4 for acceptance, with no gate3) |
| `sdd approve <ID> gate3 --by <name>` | GATE 3: specification plan |
| `sdd approve <ID> gate4 --by <name>` | GATE 4: acceptance sets status `done` and records a hash (requires a gate2 record). Never set `done` manually |
| `sdd adr amend <stem> --spec <ID> --title <title> [--text …]` | Adds a dated ADR clarification (Clarifications section + `decision` event). The Decision section is immutable. Supersede the ADR to change the decision |
| `sdd task journal <spec-id>` | Appends specification commits to `journal.md` for integration or audit (`task done` does this automatically) |
| `sdd integrate <branch> [--dry-run\|--no-coord]` | For the integrator (you if working alone): merge → `validate --fix` → `task done` after verifying `Lease:` → docs commit → `merged` event in `changes()` |
| `sdd integrate --post-merge <merge-commit-sha> [--dry-run\|--no-coord]` | For the integrator after an MR has merged: the same steps on `main`, skipping merge. Rejects a SHA with only one parent |

For the minimum Python version, see `requires-python` in `pyproject.toml`. The CLI core uses the standard library only. Graph and coordination support are extras.

---

## AI agent compatibility

| Tool | Setup |
|---|---|
| **Claude Code** | Reads `AGENTS.md` automatically. Start with `PROMPT.md` |
| **Cursor** | Reads `AGENTS.md`. Optionally add a link in `.cursor/rules/` |
| **Qwen Code** (self-hosted Qwen3-Coder) | Create `QWEN.md` with one line, “Read AGENTS.md and follow it” |
| **Aider** | In `.aider.conf.yml`, set `read: [AGENTS.md]` |
| **OpenCode / Cline / Kilo** | Include `AGENTS.md` in context or rules |

Limit the agent’s initial context to the reading list in `AGENTS.md`. Avoid loading the entire repository, especially with smaller or local models.

---

## Glossary

| Term | Meaning |
|---|---|
| **PRD core** | `prd/core.md` — business context covering the problem, KPIs, personas, Non-Goals, principles and glossary. Changes infrequently through amendment and review |
| **Specification** | Directory `specs/<type>-<slug>/` defining a unit of work and its requirements. `uid` is the global key, `seq` an alias |
| **Resource** | Row in `specs/resources.md` with ID `kind:name`, used for impact analysis and claims |
| **Task class** | Profile `profiles/<class>.md` defining resources, risk policy, gates, DoD and lease TTL |
| **Lease** | Temporary ownership of a target (task/resource/specification) in the coordination service, expiring at the end of its TTL |
| **Charter** | Initiative document in `prd/initiatives/` explaining the rationale and scope of an epic |
| **GATE** | A human decision recorded in `approvals` or by a reviewer commit in a merged MR |
| **Origin** | Reference from a specification to a core item (KPI-NN, PS-NN, NG-NN), a charter or `none` |
| **ADR** | Architecture Decision Record, an append-only record of an architectural decision. Avoid duplicating it in memory |
| **Lessons** | `memory/lessons.md` — bug fixes and patterns retained across agent sessions |
