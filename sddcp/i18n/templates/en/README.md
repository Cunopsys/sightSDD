# {{PROJECT}}

This project uses SDD Control Plane. The `sdd` CLI brings together the spec-driven workflow in `SDD/`,
the knowledge graph (`sdd graph`) and coordination between agents working in parallel (`sdd coord`).

## First check without Docker

Find a task that points to a missing requirement. Use a **new practice project** in its own folder. In an existing project, skip this exercise and follow your team's instructions. Keep the Python environment with `sdd` active. Use Bash or Git Bash and make sure Git knows your name and email.

1. From the newly created project root, run `git init -b main`, then `git config core.hooksPath githooks` and `git config merge.ours.driver true`. Stage the files with `git add -A` and `git add --chmod=+x githooks/*`. Check the list with `git status --short`. If it contains only the new project files, run `git commit -m "Initial project" -m "spec: none"`.
2. Run `git switch -c demo/favorites` and `sdd new feat favorites --owner demo --no-coord`. Replace `demo` with your Git name in quotes. Here `--no-coord` skips reserving the practice specification's name.
3. In `SDD/specs/`, open the `feat-favorites` folder created by the command. In `requirements.md`, set the text of the first functional requirement to “The product stays in Favorites after the shopper signs back in.” In `tasks.md`, change the task text in row `T-01` to “Check the list after sign-in” and deliberately change its reference from `→ REQ-01` to `→ REQ-09`. Keep the markup and the other rows intact.
4. Run `sdd validate`. For this draft, the command warns about the missing reference and exits with code 0. Then run `sdd graph ingest --dry-run`. It checks links without writing to a database and exits with code 1.
5. Restore the `→ REQ-01` reference in `T-01`. Run both commands again. Both exit with code 0 and the broken link message is gone. You may still see a separate notice about the PRD until you describe your product.

You have checked the link between a task and a requirement. Test the store's behavior separately. The exercise ends on the practice branch. For real work, start from a clean project and follow the approval steps below.

**Working with a team or committing code.** Set up coordination to use the shared task queue. By default, committing code for a task requires a specification and an active lease with a `Lease:` trailer. The exercise flag leaves this rule in place. To use a persistent graph, connect its database. The instructions below cover both services and agent setup.

## Getting started

**Language.** New projects default to English. Run `sdd init demo --owner alice --lang en` or use
`--lang ru` for Russian. Set `lang` under `[project]` in `sdd.toml` to change the language of new
shared documents. Existing documents and custom templates are preserved. Projects without that
entry use Russian. Set `SDD_LANG=en` or `SDD_LANG=ru` in your shell or your personal MCP client
settings to change only the messages you see.

**Which copy of sdd runs?** The `sdd` command on your PATH runs the package it was installed with.
Until you run `pip install -e` below, the `sdd` you used to create this project usually still runs
the original installation. If the project contains `sddcp`, its hooks run `python -m sddcp` from
the project root and use the project's copy. The project and the platform share a distribution name
(`sdd-control-plane`). Running `pip install -e` in the platform's environment replaces the platform
installation with the project copy. Create a separate virtual environment outside the project directory
so `git add -A` won't pick it up. Activate that environment before running `pip install -e` below.
You can also run `python -m sddcp …` from the project root without installing anything. The first line
of `sdd version` shows the package in use in parentheses.

**If you created the project with `--no-vendor`**, skip `pip install -e` below.
Run `sdd version` instead to check the installed CLI.

```bash
git init -b main && git config core.hooksPath githooks && git config merge.ours.driver true
git add --chmod=+x githooks/*      # Set the executable bit in the index, including on Windows
pip install -e ".[all]"            # Install the sdd CLI. Without installation, use python -m sddcp …
# Use a separate shell for each project. Changing directories does not reset environment variables.
# Choose one way to start coordination and the graph. The CLI gets its variables from the shell.
# (a) For a team server, set COORD_PASSWORD and FALKOR_PASSWORD in .env, then run
set -a; . ./.env; set +a && sdd coord init
# (b) For a local stack, the supplied .env and sdd.toml already match docker-compose.yml
#     ([coord] dsn port 15432, [graph] port = 16379, no password entry).
# Set host ports in .env with COORD_PORT=15432, GRAPH_PORT=16379, GRAPH_UI_PORT=13000. After changing them, rerun init with --target . --overwrite from this project directory to update sdd.toml, docker-compose.yml and README.md. See README.md for the full command.
set -a; . ./.env; set +a && docker compose up -d && sdd coord init --wait 60 && sdd test conformance
# In PowerShell, load the same file with this command in place of the set -a sequence
#   Get-Content .env | ForEach-Object { if ($_ -match '^ *([^#=]+)=(.*)$') { Set-Item "Env:$($Matches[1].Trim())" $Matches[2].Trim() } }
# Enable graph writes in this checkout (.sdd/graph-enabled, ignored by Git). To revoke, run sdd graph disable
sdd graph enable
# MCP servers (sdd-graph, sdd-coord) need COORD_PASSWORD in their environment. An IDE may not inherit shell exports.
# Configure the client environment, for example in .claude/settings.local.json (ignored by Git).
# In CODEOWNERS, replace the default account with the product owner's and technical lead's GitLab usernames.
# These usernames are separate from document ownership. Check both.
sdd validate
# Follow README.md to make the first commit with the spec: none trailer.
```

**Is a host port in use?** Each project has its own set of host ports. If a port is busy, change it
in `.env` and rerun `init` with `--overwrite` to update `sdd.toml`, `docker-compose.yml` and this README.
The `COORD_PORT`, `GRAPH_PORT` and `GRAPH_UI_PORT` variables in `.env` affect only the host.
Container ports stay the same. Run `init` from the project directory using the same project name
(`[project] name` in `sdd.toml`) and owner (`owner:` in `SDD/specs/constitution.md`).
Include `--no-vendor` if you used it when creating the project.

```bash
sdd init <project-name> --target . --overwrite --owner <name>   # Without installation, use python -m sddcp init …
```

Let `init` copy the numbers from `.env` into `sdd.toml` and `docker-compose.yml`.
The next run will replace manual changes to these files. With `--force`, `init` leaves existing files
alone and only warns about port mismatches. **`--overwrite` rewrites all template files except `.env`
and discards your edits.** Choose ports when you create the project or commit your work first,
so you can use `git diff` to restore your changes. Then rerun the entire command chain for the local
stack under “Getting started”.

**First commit.** The `commit-msg` hook requires a `spec: none` trailer on its own line in the first
commit. The skeleton created by `sdd init` already contains code (`githooks` and `docs`), and there
is no spec to reference yet. Subsequent task commits that change code carry `spec: <type>-<slug>`
and `Lease: <lease_id>` trailers. Use `spec: none` for work outside a task.

```bash
git add -A && git commit -m "Create project skeleton with sdd init" -m "spec: none"
```

**Agent name.** Set an agent name before the first `sdd new`. Each worktree has its own name
in `.sdd/agent`, which Git ignores. Without a name, `claim` refuses to proceed and `sdd new` cannot
reserve a spec number or slug. See `AGENTS.md` for the precedence of `.sdd/agent`, `SDD_AGENT`
and `--holder`. Create the file in each new worktree.

```bash
mkdir -p .sdd && echo <name> > .sdd/agent
# The command above is for Bash. In Windows PowerShell 5.1, echo > can produce UTF-16 or a BOM
# that breaks the name. Use this command there instead
# New-Item -ItemType Directory -Force .sdd > $null; Set-Content .sdd/agent <name> -Encoding ascii
```

**Set up a remote before sdd new and claim.** To claim a task without listing resources explicitly,
you need a remote with a default branch that already contains the task's spec. The service calculates
the claim footprint from that shared history. It refuses the claim if the history is unavailable.
Set up the remote once. Before claiming, push the spec with its approved plan (the approved `spec.md`
for a quick spec). In `mr` mode, merging the MR puts the spec on the remote.

Use an empty project on your team's Git host. Without hosting, create an empty bare repository
alongside the project and use its path as the remote URL.

```bash
git init --bare -b main ../<project-name>.git   # Only without hosting. Use this path as the remote URL.
git remote add origin <repository-url>         # Once per project
git push -u origin main                        # First push. In approvals mode, also push the approved plan
                                               # (spec.md for a quick spec) before claiming.
```

Without a remote, coordination cannot allocate a new spec number (`sdd new` prints a note)
and claims require an explicit footprint, e.g. `sdd coord claim <target> --resources kind:name`.
The service reads the remote version of the spec. Push it again after editing the plan,
or the claim will silently use the previous footprint.

1. Core PRD. Start with your raw notes → `SDD/prd/prompts/generate.md` → `SDD/prd/core.md`.
   In `approvals` mode, run `sdd approve prd --by <name>`. When working solo, add `--self`
   to approve your own core PRD. In `mr` mode, pass this and subsequent gates by merging an MR.
   A reviewer changes only the status lines in a separate commit (see `SDD/skills/gate-in-mr.md`).
2. GATE 1. Start the agent with `SDD/PROMPT.md`. It fills in `SDD/specs/constitution.md`,
   `SDD/specs/architecture.md` and `SDD/AGENTS.md`. In `approvals` mode, run
   `sdd approve gate1 --by <name>` for the first two documents. The instructions in `SDD/AGENTS.md`
   have a separate `agents` gate. The resource registry in `SDD/specs/resources.md` has its own
   `registry` gate. In `approvals` mode, use `sdd approve agents --by <name>` and
   `sdd approve registry --by <name>`.
3. Development cycle. `sdd new <type> <slug>` → GATE 2 → plan + `tasks.md` + `resources:` + ADR →
   GATE 3 → `sdd coord ready/claim` → work → merge into main (see “Working solo”) → GATE 4.
   In `approvals` mode, use `sdd approve <ID> gate2 --by <name>`, `sdd approve <ID> gate3 --by <name>`
   and `sdd approve <ID> gate4 --by <name>`. Quick specs need only GATE 2 and GATE 4.
   They skip the plan, tasks and GATE 3.

**The tools do not enforce steps 1 and 2.** `sdd new`, spec gates `gate2`, `gate3` and `gate4`,
`sdd integrate` and `claim` run without `prd`, `gate1`, `agents` or `registry` records.
`sdd validate` does not warn about skipping those steps. A quick spec with the template defaults
`origin: none` and `resources: []` can go through the entire cycle with a draft constitution
and no `SDD/prd/core.md`. We still recommend following steps 1 → 2 → 3, as suggested by the last
line of `init` output. Until `SDD/prd/core.md` exists, `sdd validate` reports any core ID
(KPI, PS and others) in a spec's `origin:` as an error, and `sdd integrate` stops on that error.
Until you add rows to `SDD/specs/resources.md`, `sdd validate` reports every resource in a spec's
`resources:` as an error. A new registry contains one placeholder row, which the reader ignores.
`SDD/AGENTS.md` tells the agent to read the constitution at the start of every session.
Until step 2, the agent will find a blank template instead of the project's principles and stack.

**Project tests.** Create the tests/unit directory for your Python tests. The Gate 4 reviewer
and the `sdd-unit` CI job look for `test_*.py` files only there. Add an empty `__init__.py`
package file to that directory and its subdirectories. Tests and project code are imported
from the project root, so `tests` and the code directories can omit the package file.
The standard `unittest` runner discovers methods with names starting with `test` on subclasses
of `unittest.TestCase`. It skips standalone pytest-style `test_…` functions. A run with no tests
prints “Collected zero tests” and fails. Run the tests and record the result after the task's
last code commit. Commit the spec journal separately, with no other files. The entry records
the current commit. If you commit code for this spec later, `validate` reports
“run @… predates the code”.

```bash
sdd test unit
sdd task evidence <id> "unit N/N"   # Record the run for the evidence:unit DONE item
                                    # suite: e2e | ci-local | unit | conformance | mutations | review
git add SDD/specs/<id>/journal.md && git commit -m "docs(<id>): record test run"   # On the task branch (SDD/AGENTS.md)
```

If you recorded the run before the code commit, update the @sha on the existing entry.
`sdd task evidence <id> --amend-sha` puts the current HEAD on the last run entry in the journal,
regardless of suite. The command first compares the code fingerprint in the entry with the spec's
code at HEAD. If they differ, the command refuses the update. Rerun the tests in that case.

You can record a new run immediately. For a given suite, the tool compares run dates first,
then journal entry dates and times. If entries match to the minute, the last entry for that
suite wins. An omitted run date defaults to the day of the entry. A date in a parenthetical
note alone does not set the run date.

For tests in another language, use the command on the Test line in `SDD/AGENTS.md` and record
the result in the same way, using suite `unit`.

To make Gate 4 require a current test run, add a condition to DONE when writing the spec,
for example `- [ ] Tests pass <!-- check: evidence:unit -->`. Without `evidence:<suite>`,
the freshness check alone does not require an entry for that suite. The separate
`passed:<path>:<test>` condition requires a passing test in the `sdd test unit --report <id>`
report and a matching SHA in the latest `unit` journal entry, even without `evidence:unit`.

## Gates via local records or merge requests

Set `[gates].mode` in `sdd.toml`. In `approvals` mode, `sdd approve` records a hash in
`SDD/approvals/`. In `mr` mode, merging the MR passes the gate. There are no `approvals/`
records and `sdd validate` runs the other checks. In `mr` mode the agent sets `status: in-review`
and opens an MR. A reviewer other than the `owner` sets `approved` or `done` in a separate
commit changing only `status:` lines, without `Lease:` or `Session:` trailers.
Set the GitLab CI variable `SDD_GATES_MODE=mr` to enable the `sdd-gates` job (`sdd gates check`).
GitLab Premium and Ultimate support code owner approval via `CODEOWNERS`.
To send `spec_status` events to the coordination service after a merge, update your main branch
and run `sdd gates emit --base <pre-merge-SHA> --head <merge-SHA>` manually or in a separate job.

The base pipeline in `.gitlab-ci.yml` checks the workflow and the `spec:` trailer on MR commits
that change code. Test the coordination contract separately with `sdd test conformance`
on your local stack.

## Working solo

When working solo, you are the integrator. You merge completed agent tasks into main yourself.
Use `--self` for self-approval in `approvals` mode. In `mr` mode you need a separate reviewer.
Agents never merge into main. Without hosting there is no Merge button and no MR for spec documents.
Commit the files created by `sdd new`, pre-approval edits to gated documents and `sdd approve`
records directly on main and push them to the remote. Push the spec with its approved plan
before claiming, even if you work on a team without hosting. The rule against working on main
in `SDD/AGENTS.md` (“Branching & Merge”) and `SDD/skills/rebase-mr.md` (“Task branches”)
applies to task branches. Without hosting, spec documents go directly on main.

```bash
sdd approve <ID> gate2 --by <name> --self   # --by is your name as the spec owner. Records self-approved.
                                            # The same applies to prd, gate1, gate3, gate4, agents and registry.
sdd integrate spec/<id>/T-NN --dry-run      # Preview commits, leases and targets without merging
sdd integrate spec/<id>/T-NN                # On clean main: merge → validate --fix → task done → docs commit
```

If a team uses a shared repository, designate one integrator. The `merged` event, the queue's merge
status and the graph update may appear before the commits reach the server. With `--post-merge`,
the merge may already be on the server while task checkmarks exist only in a local commit.
Check the command result, task checkmarks and journal. Before assigning the next task,
run `git push <remote> main` and compare `git rev-parse main` with the first field of
`git ls-remote <remote> refs/heads/main`. Substitute your remote name for `<remote>`
and your default branch name for `main`.

If the push fails, the response is empty or the hashes differ, pause task assignments.
Compare branch history, task checkmarks and the journal with the coordination feed and the graph.
Resolve discrepancies and repeat the check. Without a remote, a local check is enough.

A quick spec uses `spec/<id>` as its branch name, with no task number. Run the command from a clean
checkout of main, outside the task worktree. For a quick spec, `integrate` leaves DONE checkmarks
and `gate4` to you. Mark the spec's DONE items `[x]` on main after the merge and before `gate4`.
The approval hash ignores checkmarks, so they preserve the spec's approval.

## References

Agent instructions start in `AGENTS.md` and continue in `SDD/AGENTS.md`. See
`docs/coordination-contract.md` for the coordination contract, `docs/graph-schema.md` for the graph
schema and `docs/future.md` for deferred work. Multiple agents on one machine can coordinate
through one database if each has a distinct `holder`. Copies running from the same directory under
the same agent name share a holder. See `AGENTS.md` for name selection and precedence.
