# sightSDD

**English** · [Русский](README.ru.md)

**Spec-driven development for developers and AI agents**

[Download the latest release](https://github.com/Cunopsys/sightSDD/releases/latest) · [Try the interactive example](https://cunopsys.github.io/sightSDD/#demo) · [Compare editions](https://cunopsys.github.io/sightSDD/#choose)

## From a requirement to a verified result

**Know why it changed. See what it affects. Verify what was delivered.**

sightSDD connects requirements, architectural decisions, tasks, commits and test results in Git. Use it on your own, with a team or with several AI agents working in parallel.

- **Trace a change.** Link requirements to tasks. Check test records and review decisions to see which commit was tested and who accepted the work.
- **Assess the impact.** Before changing a component, use the dependency graph to find related specs, open tasks and design decisions.
- **Coordinate work.** List the modules each task needs. The coordination service checks whether someone else has already reserved them.
- **Set review rules.** For a pair of dependent tasks, you can require an independent reviewer to accept the exact commit and separately authorize the next task before an agent can claim it.
- **Hand off work.** A new teammate or agent can pick up from the recorded decisions, checks and open questions.

The `sdd` CLI creates and checks specs. Use cloud or local models with access to the tools. To start with Git and a text editor, try the [Markdown templates](https://github.com/Cunopsys/sightSDD-templates).

## Example request

> Let shoppers save products to a list of favorites. They should still see their favorites when they sign back in.

| Stage | What the team does |
|---|---|
| Agree on the behavior | Clicking the heart adds a product to favorites. Clicking it again removes it. |
| Split the work | Agree on the list format. One contributor builds the button on the product page. Another saves the list in the shopper’s profile. |
| Test the result | Save a product, sign out and sign back in. Check that the product is still there. Click the heart again and confirm that the product is gone from the list. |

A developer or an AI agent can work from this description. If two contributors need to edit the same module, list it as a resource in both tasks. The coordination service can then account for the overlap when assigning work.

**Did the team test that favorites survive sign-in?** If your project records that behavior as `REQ-01` in `feat-favorites`, run this in the Git repository.

```sh
sdd trace feat-favorites#REQ-01 --ref HEAD
```

The report shows the tasks, tested commits and recorded decisions for this revision. If a test run covers the whole feature but no test is explicitly linked to this requirement, the report flags the gap. [Trace a requirement across branches](docs/requirement-trace.en.md).

## Where to start

**Joining a project that already uses sightSDD?** Open its `README.md`. You’ll find the agent instructions in `AGENTS.md` and a sample first prompt in `SDD/PROMPT.md`. You can skip project creation.

**Trying sightSDD on a new project?** Download the bilingual ZIP from the [latest release](https://github.com/Cunopsys/sightSDD/releases/latest). Extract it and open a terminal in the folder containing `pyproject.toml`. Activate a virtual environment with Python 3.11 or later. You can create the project folder without Docker.

1. Install the core package with `python -m pip install .`
2. Run `sdd version` to check the installation.
3. Run `cd ..` to leave the platform folder. Create your project with `sdd init shop --owner demo`. Replace `demo` with your Git name. Use quotes if it contains spaces.
4. Run `cd shop` and open the new project’s `README.md`. It explains how to set up Git and make your first commit.

**Working on your own?** Open “First check without Docker” in the practice project's README. Create a draft task, spot a missing requirement and fix the link. To work on code with a team, continue to coordination and graph setup in the same README.

[The two-agent example](https://github.com/Cunopsys/sightSDD-example/blob/main/README.md) shows what happens when two agents try to take different tasks that share a resource.

New projects use English by default. Add `--lang ru` to create one in Russian. The core package lets you create projects and validate documents. For the graph, coordination and AI agent tools over MCP, run `python -m pip install ".[all]"` from the platform folder.

[Test the platform with Docker](#quick-start) · [Choose an installation method](#create-a-project) · [Update a project](#update-a-project) · [Choose a language](#project-and-display-languages)

[SDD workflow guide](sddcp/i18n/templates/en/SDD/README.md) · [AGENTS.md](AGENTS.md) · [SDD/PROMPT.md](SDD/PROMPT.md) · [Long paths on Windows](docs/windows-long-paths.en.md)

<details>
<summary>How specifications, the dependency graph and task coordination work</summary>

## How the platform works

- **[SDD/](SDD/)** holds requirements, plans and acceptance criteria. Profiles in `SDD/profiles/` define the rules for development, DevOps, architecture, analysis and operations.
- **Knowledge graph** (FalkorDB) — the `sdd-graph` MCP server provides `impact`, `why`, `history`, `trace`, `orphans`, `lessons`, `graph_status` and `graph_query`. The MCP tool `requirement_trace` reads Git history. The `sdd graph` commands include `ingest`, `enable`, `disable`, `status`, `gc`, `snapshot` and the local queries `impact` and `why`. See the [graph schema](docs/graph-schema.en.md).
- **Coordination** (PostgreSQL, `sdd coord`) lets an agent select available work, claim a task for a limited time, renew the lease and release it. The [coordination contract](docs/coordination-contract.en.md) describes `ready · claim · renew · release · review · changes`.

Files define the work. The coordination database tracks who is doing it. The graph is a searchable index you can rebuild from the files.

## Key features

| Feature | How it works |
|---|---|
| Specifications have stable identities across clones | `specs/<type>-<slug>/` and `uid` (UUIDv7) identify the spec. The service assigns `seq` as a short alias. |
| One way to assess impact and claim work on code, environments, systems or documents | `resources: [kind:name]` refers to entries in `specs/resources.md`. The registry has its own `registry` gate. |
| Agents can work on independent tasks | `ready()` calculates resource overlap using `dependents`, `direct` or `none` and explains exclusions in `excluded[]`. `claim` uses atomic compare-and-swap to grant a lease. |
| Tasks recover after an agent stops | A lease expires after its time to live (TTL). A task can then reappear in `ready()`. See the multi-agent test below for when `expired` is recorded. |
| The same process covers work beyond software development | Each `SDD/profiles/<class>.md` defines resources, risk policy, gates and the definition of done (DoD). |
| One CLI | `sdd init · validate · new · approve · trace · graph · coord · mcp · hook · test` in the `sddcp/` package |

</details>

## Quick start

Use this section to test the platform itself with Docker. If you have already created a project, continue with its README.

**Check ports 5432, 6379 and 3000 before you start.** If any port is busy, read the port instructions below first. Run step 2 as a single command chain to avoid changing another database.

<details>
<summary>Install the platform and start local services</summary>

Open the root of the unpacked platform in Bash (Git Bash on Windows). You need Python and pip in a dedicated virtual environment, Git, Docker with Compose and the ports in step 2. See `requires-python` in `pyproject.toml` for the Python requirement. Check that connection settings from other projects are unset.

**Choose one installation method.** If working from source, follow the block below. If you have a wheel, install it in a clean environment with `python -m pip install "<path-to-file.whl>[all]"` and skip the `pip install -e` line. With a wheel you can [go straight to init](#how-to-use-it) to create a project. To check the platform itself, you also need the files from the unpacked archive.

For English messages in this shell, run `export SDD_LANG=en`. This setting leaves the language of new documents unchanged.

```bash
# 0. Use Bash (Git Bash on Windows) in a fresh copy of the platform.
git init -b main && git config core.hooksPath githooks
git config merge.ours.driver true   # Keep our INDEX.md on merge and regenerate it with sdd validate --fix
# Only for a fresh ZIP on Windows. Review staged files before committing.
git add --chmod=+x -- githooks/
git ls-files --stage -- githooks/  # Expect mode 100755 for the hooks

# 1. See requires-python in pyproject.toml. Core commands use the standard library. The graph and coordination use extras.
pip install -e ".[all]"            # Other options include pipx or uv tool install. From source you can use python -m sddcp …
git --version                      # The supplied tests need git ≥ 2.41 (--attr-source). The product CLI and hooks need git ≥ 2.36 (git show --remerge-diff).
sdd version

# 2. docker-compose.yml runs FalkorDB and PostgreSQL 18 locally. Settings live in sdd.toml.
# The platform binds 127.0.0.1 ports 6379 (docker-compose.yml:18), 3000 (:19) and 5432 (:34).
# If any port is busy, follow (a) or (b) under “Port already in use” below before continuing.
# Running sdd coord init on its own can apply the schema to a different database listening on the port
# if the credentials match. It reports "schema": "applied" in either case. Keep the && chain intact.
printf '\n%s\n' 'COORD_PASSWORD=sdd' >> .env   # Local test password. Compose reads .env and sdd.toml references COORD_PASSWORD.
# Load .env and start the services. Only coord-db has a health check, so FalkorDB may still be starting
# after --wait. Only sdd coord init applies the database schema. Run it again after package upgrades.
# The conformance suite uses its own PostgreSQL schema.
set -a; . ./.env; set +a && docker compose up -d --wait && sdd coord init && sdd test conformance

# 3. Build the graph from SDD files and validate the workflow. Enable writes only in the intended checkout.
sdd graph ingest --dry-run         # Parse files and check links without a database
sdd graph enable                   # Set .sdd/graph-enabled for this directory. Undo with sdd graph disable.
sdd graph ingest
sdd validate
```

</details>

<details>
<summary>What to do if a port is busy</summary>

**Port already in use.** If the services fail to start, the chain in step 2 stops. Another container may cause `Bind for 127.0.0.1:5432 failed: port is already allocated`. A host process on Docker Desktop for Windows may cause `ports are not available: … bind: Only one usage of each socket address …`. The exact wording depends on your Docker installation.

- **(a) Stop what holds the port.** Identify the owner first. This may be another platform environment or an unrelated service.
- **(b) Change the platform’s host ports.** Add each new host port to `.env`. Container ports stay the same. For the graph and coordination ports, also set the CLI port in `sdd.toml` and the variable used by `sdd test conformance`. The graph UI needs only the host port.

The conformance suite deliberately ignores `sdd.toml` so a shared server configured there does not become the test target. **`SDD_COORD_DSN` takes precedence over `SDD_CONFORMANCE_DSN`** and can direct the suite to another database. Put the variables in `.env`. Neither the CLI nor `sdd test conformance` loads that file automatically. The chain in step 2 loads it. In a new shell, first run `set -a; . ./.env; set +a` or the suite will return to ports 5432 and 6379 after (b). The CLI also reads `FALKOR_PORT` before `sdd.toml`. Remove that line from `.env` when switching the configuration to a shared server.

| Host port | Location in `docker-compose.yml` | Variable in `.env` | CLI setting in `sdd.toml` | Setting for `sdd test conformance` |
|---|---|---|---|---|
| `6379` | `docker-compose.yml:18` | `GRAPH_PORT` | Same port in `[graph] port` | Set `FALKOR_PORT` to that port |
| `3000` | `docker-compose.yml:19` | `GRAPH_UI_PORT` | None | None |
| `5432` | `docker-compose.yml:34` | `COORD_PORT` | Same port in `[coord] dsn` | Use that port in `SDD_CONFORMANCE_DSN`, e.g. `postgresql://sdd:sdd@127.0.0.1:<port>/sdd_coord` |

Choose the action based on what holds the port.

| Situation | Action |
|---|---|
| Your own PostgreSQL, Redis or another process on one of the three ports | Use (b) with all the settings above to keep that service running. |
| A second checkout of the platform with its services already running | Only (a) works. Run `docker compose down` in that checkout. Its volumes retain the data unless you add `-v`. Changing ports will not help because `container_name` fixes the container names in `docker-compose.yml`. Even a stopped container keeps its name. |
| A project using the template defaults (15432, 16379, 13000) | These ports are different. If you have changed them and there is a conflict, use (a) or (b). |

While the platform uses the template defaults, `sdd coord init` prints `[contour] coordination: 127.0.0.1:5432` for any database answering there. The line alone cannot tell you which database it reached. After (b) it shows the new port.

After (a) or (b), repeat step 2. Appending the same test password line to `.env` a second time is harmless.

</details>

**Connect an AI agent**

Open the project folder in a client that supports the Model Context Protocol (MCP). If the client does not load `.mcp.json` automatically, copy both server commands and their settings into the client configuration. Run them from the project root. You can also use `sdd` in a terminal without MCP.

<details>
<summary>MCP settings and agent identities</summary>

The MCP servers `sdd-graph` and `sdd-coord` are registered in [.mcp.json](.mcp.json) with `python -m sddcp mcp …` by default or `sdd mcp …` when you use `init --no-vendor`.
When creating a project with a local package copy and no `python` on PATH, `init` records its interpreter’s full path and tells you. In the environment your IDE uses for MCP, check that the interpreter can import the project dependencies or that `sdd` is available for a project without a package copy. IDE and terminal paths can differ.

Project settings are in [sdd.toml](sdd.toml). Supply secrets only through the environment. The lease `holder` has the form `local/<host>/<user>/<agent name>/<session>`. The session is stored in `.sdd/session` in this checkout. MCP, CLI and hooks share it across restarts. Two sessions in the same directory under the same name share a holder. Separate worktrees have distinct sessions. An agent name in `.sdd/agent` takes precedence over `SDD_AGENT`. Several sessions on one machine can use the same coordination database.

</details>

## How to use it

<details>
<summary>How the platform differs from your project</summary>

There are two kinds of repository.

| | Platform repository (this one) | Project created by `sdd init` |
|---|---|---|
| Contents | `sddcp/` contains the CLI. `SDD/` holds the platform constitution, architecture, resource registry, spec directories and ADRs. `sddcp/template/` is the project template. | `SDD/` defines your project workflow. You can use a local copy of `sddcp/` or an installed `sdd`. |
| `spec:` in commits | Required for changes to `sddcp/` | Required for project code. `sddcp/` is exempt via `[hooks].exempt_prefixes`. |
| Template | Run `sdd template sync` after editing `SDD/specs/templates`, `profiles/`, `AGENTS.TEMPLATE.md` or configuration files. CI checks the result with `sdd template check`. | Not applicable |

</details>

### Create a project

Choose **one** `sdd init` command and continue with `README.md` in the new project. Both `sdd template` commands are for platform maintenance only.
Replace the whole placeholder, including the angle brackets, with the name from `git config user.name` or the part of your email address before `@`. Quote names containing spaces. Replace `my-project` with a name made up of lowercase letters, digits and hyphens. The default option copies `sddcp/` into the project. The `--no-vendor` option requires an installed CLI on each machine.

```bash
sdd init my-project --owner <name you commit under>   # Project with a local copy of the package
sdd init my-project --owner <name> --no-vendor        # Project with an external CLI
sdd template sync                # Platform only. Rebuild the template from the workflow files.
sdd template check               # Platform and CI. Check whether the template is current.
```

**After one init command**, run `cd my-project` with your directory name and open its `README.md`. Follow the project instructions to set up Git, hooks, local services and the first commit. Set the agent name in `.sdd/agent` in each worktree before creating your first spec. Before making a claim without explicit resources, push the approved spec to the shared repository’s default branch.

### Project and display languages

- Use `--lang ru` for a Russian project. For English, use `--lang en` or omit the flag. New projects default to English regardless of the parent directory’s settings.
- The `lang` key under `[project]` in `sdd.toml` controls the language of new shared documents and records. Edit this setting to change the language. Existing projects without `lang` keep Russian. Running `init` again respects the project language and rejects a conflicting `--lang`.
- `SDD_LANG=ru` or `SDD_LANG=en` sets your personal language for help, prompts and messages. To try it for one Bash command, run `SDD_LANG=en sdd validate`. Run `unset SDD_LANG` to return to the project language. Outside a project the default is English.

When using `--no-vendor` with the GitLab CI template, set the project variable `SDD_INSTALL` to a command that installs a pinned CLI version from a source accessible to the runner. By default the template installs the package from the current directory. Your application’s own `pyproject.toml` does not install `sdd` automatically.

By default, `sdd sync` fetches the remote default branch, updates your branch by fast-forward if possible and reads coordination events from your cursor. Use `--no-merge` to leave your branch in place.

At the start of work, an agent reads `AGENTS.md`, runs `sdd sync` and `sdd coord ready`, claims a task with `claim` and works in its own branch and worktree. Commits include `spec:` and, if required, `Lease:`. After checking the result the author releases the task with `release`. The integrator checks the merge result and task checkboxes. A reviewer approves the gates.

### Update a project

1. Save local changes and run `sdd version` from the project directory. For an external installation, upgrade the package in the same environment. For a vendored project, update the entire `sddcp/` directory, including its license, templates and language files. If the project uses the platform’s `pyproject.toml`, compare it with `sddcp/template/pyproject.toml` and update the package version before running `pip install .`. Keep your application's own metadata intact. Check the CLI versions in your shell, hooks and CI.
2. Compare the updated templates with your `SDD/specs/templates/` and `SDD/profiles/` files. Apply relevant changes manually. Changing `lang` preserves existing documents and custom templates. You can read documents in both languages in the same tree.
3. Check the database address, load the project environment and run `sdd coord init` to update the schema. Then run `sdd validate` and `sdd test conformance` against dedicated test services.

A routine package upgrade does not require another `init`. The `--force` option adds only missing files. **`--overwrite` replaces template files and can destroy your edits.** It preserves the existing `.env` and applies the project ports set there. Save edits and check project settings before overwriting files.

<details>
<summary>For contributors to the platform</summary>

## Developing the platform itself

If you are working on your own project, go to the next section. In the platform repository, run `sdd template sync` and then `sdd template check` after changing workflow files. Keep the platform module descriptions and edit the documents manually. Avoid running `sdd init` in the platform root to update these documents.

1. Fill in the `owner` field in each document listed by the command below. In `SDD/specs/resources.md`, also replace the sample account names in the owner column. When code changes, compare imports with the dependencies column. Coordination reads these relationships from the registry and can miss an overlap if a dependency is absent.
2. Enter the project name and description in `SDD/AGENTS.md`. In `SDD/specs/architecture.md` describe integrations, protocols, data flow, logging, metrics and tracing. Say explicitly when something is absent. Check the rules and coverage threshold in the constitution.
3. Check for remaining placeholders from the platform root. The following command looks for sample values and prompts, including Russian text in the source files. With no matches `git grep` prints nothing and exits with code 1.

```bash
git grep -nE '^(owner: *[{]|your-|[-|].*your-|[^>#<].*(замените|In/Out/Both|выбор развёртывания))' -- SDD/AGENTS.md SDD/specs/constitution.md SDD/specs/architecture.md SDD/specs/resources.md
```

Run `sdd validate` to check document structure. Plain text such as `your-…` can pass validation. The registry reserves `SDD/prd/core.md` for the product requirements document (PRD). In the first step below, create it from `SDD/prd/core-TEMPLATE.md`.

</details>

## Project setup

Start by writing down what you’re building and how the team will review changes. For each feature, agree on the requirements, split the work into tasks and check the result against the original request.

<details>
<summary>Project documents, review steps and approval commands</summary>

All paths below start at the new project root. In `approvals` mode, set `--by` to the approver’s name. Add `--self` only when working alone and approving a document you own. In `mr` mode, approval takes effect when a merge request (MR) containing a separate reviewer commit is merged. Follow `SDD/skills/gate-in-mr.md`. The `sdd approve` commands do not apply in that mode.

1. **Core PRD.** Follow `SDD/prd/prompts/generate.md` to prepare `SDD/prd/core.md`. Approve with `sdd approve prd --by <name>`.
2. **GATE 1.** Start the agent with `SDD/PROMPT.md`. It fills in `SDD/specs/constitution.md` and `SDD/specs/architecture.md`. Approve these with `sdd approve gate1 --by <name>`. Approve `SDD/AGENTS.md` separately with `sdd approve agents --by <name>`. The `kind:name` resource registry in `SDD/specs/resources.md` also has its own gate. Use `sdd approve registry --by <name>`.
3. **Daily workflow.** `sdd new <type> <slug>` → requirements → GATE 2 → plan with `resources:`, architecture decision record (ADR) where needed and `emit decision` → tasks → GATE 3 → `ready` → `claim` → work → `release` → GATE 4.
   In `approvals` mode, review requirements, the plan and the final result with `sdd approve <ID> gate2 --by <name>`, `sdd approve <ID> gate3 --by <name>` and `sdd approve <ID> gate4 --by <name>`. A `quick` spec only needs GATE 2 and GATE 4.
4. **Task classes.** `arch` (ADR and registry), `analysis` (`report.md`), `ops` (runbook, evidence and production approvals) and `infra` follow the same workflow with their own profiles.

Steps 1 and 2 establish your project rules. Follow the sequence yourself. The program does not require records of those gates to create your first specification. See the [agent instructions for a new project](sddcp/i18n/templates/en/SDD/AGENTS.md).

</details>

## How to split work across modules

Give each independent module its own entry in `SDD/specs/resources.md`. For example, list the product page and the favorites store separately. If you list the whole project as one resource, starting a single task can block all the others. If `coord_status().starved` persists, split the resources into smaller units or switch to `[coord] footprint = direct`.

<details>
<summary>How to test collaboration between agents</summary>

## Test with multiple agents on one project

The automatic scenario, `sdd test e2e`, copies the repository into a temporary directory, runs the gates as `e2e` and uses two holders to exercise `ready/claim/release`, transitive resource exclusions, lease expiration during work, slug reservations across clones, Git hooks and graph tools.

To try this with your own agents, follow these steps.

1. Start the local services, coordination and the graph in one chain. The platform uses the same three ports on 127.0.0.1 as the quick start. If any port is busy, first follow (a) or (b) under “Port already in use”. The `&&` chain stops on startup failure, keeping `sdd coord init` from contacting another service.
   `set -a; . ./.env; set +a && docker compose up -d --wait && sdd coord init && sdd graph enable && sdd graph ingest`
2. Approve a spec with at least three tasks (gate2, gate3). Give the tasks different resources.
3. Give each of two or three agents its own name and working directory. A holder is tied to a checkout and agent name, as described in the quick start. Two terminals in one directory under the same name share a holder. Claiming the same task again renews it (“already held by you — renewed”). Create a worktree for each session with `git worktree add ../wt-<n>`, replacing `<n>` with a number. If your client supports `--worktree`, you can use that client option instead. Separate `.sdd/session` files give them distinct holders. Set the name in `.sdd/agent` for each worktree. This takes precedence over the shared `SDD_AGENT` value set by `.mcp.json`. Different `SDD_AGENT` values on MCP servers sharing one directory are insufficient. The CLI and hooks in that directory use `.sdd/agent.session`, which each MCP server overwrites on its first coordination call. The last writer wins. Coordination rejects the placeholder `agent` as an identity.
4. Tell each agent “Follow AGENTS.md and take the next ready task.” Expect distinct tasks, all holders in `list_leases` and `ok:false` when a different holder tries to claim an occupied task.
5. Stop one session. After the TTL (`lease_ttl_s` in the profile), its task returns to `ready()`. Expiration alone does not write an `expired` event. Either `sdd coord gc`, which removes expired leases in the project, or a new claim on the same task records it. `ready()` and `changes()` only read state. Run `sdd coord gc` and check `changes()` for `expired`.

### How to hand a task over for review

Check your working directory with `git rev-parse --show-toplevel` and the `holder` field in `sdd coord status`. If another holder owns the lease, stop. Check your agent name and directory. Never copy another session. Before claiming work, compare resource names with `SDD/specs/resources.md`. A typo in `--resources` can look like a new name.

For a manual review, exchange two messages in the shared task journal or change discussion.

> Author → reviewer · `feat-favorites#T-01` · `a31c209` · Check whether favorites survive signing back in. The local test passed.
>
> Reviewer → author · `feat-favorites#T-01` · `a31c209` · The list is empty after signing back in. Please fix it.

Check the SHA with `git rev-parse HEAD`. After a fix, send the new SHA. Keep the old response in the history and avoid duplicate requests on the same revision. A review alone does not transfer ownership or grant gate approval. If a person needs to decide, say who and what you need. Without an explicit signal the state is unknown. A missing lease alone does not mean work has stopped.

Before requiring review between two tasks in one spec, upgrade all clients that write to the shared database, including the cleanup job. The example shortens the SHA for readability. Use the full SHA for a decision. Record it with the task ID, test result and reviewer response in the journal or change discussion.

When a reviewer enables the [rule for starting the next task](docs/coordination-contract.en.md), `chain_ready` only indicates that dependencies are ready. To block the next start, the reviewer records a request for changes (`return`). A message alone has no effect on access. After the fix, request review of the new revision. The reviewer accepts the tested SHA (`accept`) and separately authorizes one start (`grant`). The executor can then claim the task. Check integration separately. Without this rule, the workflow stays the same.

### Check the graph against your working branch

Use `sdd graph impact cmp:store --ref HEAD` to review a commit or `sdd graph why cmp:store --worktree` to include uncommitted changes. Replace `cmp:store` with your resource ID. Both commands work offline.

Run `sdd graph snapshot` from the project root and open the HTML file at the path shown. This reads the working files without writing to the shared database. For `impact`, `why` and `trace`, check `coverage.complete`. When it is `false`, an empty list cannot rule out dependencies. Compare the changes with Git or [build a separate graph](docs/graph-schema.en.md).

</details>

<details>
<summary>How to estimate coordination service capacity</summary>

## Coordination capacity

The service holds a database connection for one call. Let each agent session make `c` calls per second, each lasting `d` seconds. A fraction `h` of sessions renew leases in rounds every `τ` seconds, with a connection held for `d` seconds per round. Each session makes `b` commits per second and the hook checks the lease for `d_h` seconds per commit.

The average number of concurrent connections is `λ(N) = N · (c · d + h · d / τ + b · d_h)`. For `n` samples, estimate the peak as the smallest `k` such that `n · P(Poisson(λ) > k) ≤ 0.01`. A local benchmark measured `d = 32.2 ms` and `d_h = 59.4 ms`. A sample workload had `c = 0.0025` calls per second, `b = 0.0014` commits per second, `h = 1` and `τ = 200 s`. More frequent calls reduce the number of sessions the system can support.

Opening a connection for each call also limits the connection rate. The benchmark and PostgreSQL (`postgres:18-alpine` in Docker) shared one host. The model held up to `R* = 92` connections per second. Two client processes reached the same limit as one, pointing to the server or the shared host. Above that rate calls took longer, the model stopped fitting and `saturated` responses appeared. At 130 connections per second, `d` was about 1.1 seconds.

With the PostgreSQL default of 100 connections, reserve up to 25 for one `sdd test conformance` run. The peak bound is the largest `N` for which the estimated peak plus 25 stays below 100. In the example the peak bound is 133,630. The rate bound `⌊R* / (c + h/τ + b)⌋` gives **10,337 sessions as a theoretical upper bound**. Use the smaller of the two bounds. The model was tested at 3, 50 and 200 simulated sessions below the rate limit. Load steps at 200 sessions established `R*`. At thousands of sessions the lease and event tables grow, and costs such as `ready` may increase. Performance at that size remains unmeasured.

To raise the limit, set `command: postgres -c max_connections=<n>` on `coord-db` in your `docker-compose.yml`. The client recognizes exhaustion by the server’s message. A non-Latin `lc_messages` setting may produce a general “Coordination unavailable” message instead. **The commit hook retries the lease check for up to two seconds. If it still cannot get a connection it permits the commit with a warning. Mutual exclusion is then not guaranteed.**

</details>

## Repository layout

```
.
├── README.md · README.ru.md · AGENTS.md · sdd.toml · pyproject.toml · .mcp.json · docker-compose.yml · .gitlab-ci.yml · CODEOWNERS
├── SDD/          Workflow, AGENTS.md, prd/, specs/ (architecture.md and resources.md), profiles/, adr/, memory/, approvals/
├── sddcp/        CLI `sdd`: core/ (validate, new, approve, hooks) · graph/ (ingest, mcp, snapshot) · coord/ (store, service, mcp, conformance)
├── docs/         coordination-contract.md · graph-schema.md · windows-long-paths.md and their English translations
├── tests/        e2e.sh · e2e-guard.sh · ci-local.sh
└── githooks/     pre-commit · commit-msg · post-commit → `sdd hook …` · pre-push (Git only, blocks branches with no new commits)
```

## Deployment options

| Scenario | Coordination | Graph |
|---|---|---|
| Solo, local | PostgreSQL in Docker or no coordination. Without a DSN, `sdd new` works and leaves `seq` empty. Even solo, an implicit claim needs a remote with a default branch containing the spec. The service derives the resource footprint from shared history. Push with `git push -u origin main`. Without a remote, use `sdd coord claim <target> --resources kind:name`. | Local FalkorDB |
| Team, shared server | An administrator runs one PostgreSQL and one FalkorDB instance with a custom configuration. The supplied `docker-compose.yml` provides local services and an example. Set the DSN and host in the environment. Require passwords and a VPN. | Same server |
| CI (GitLab) | The basic `.gitlab-ci.yml` runs `sdd validate` and `sdd graph ingest --dry-run` on MRs and the default branch. Run the coordination contract checks separately. | Checks links without writing. Updating the graph takes a separate run. |
| Multiple projects | `[project].name` in `sdd.toml` is the namespace for leases, `seq` and the graph. | — |

## Licenses

The platform uses **Apache-2.0**. The license text is in `LICENSE` at the root and in `sddcp/LICENSE` inside the package. By default `sdd init` copies `sddcp/` into each new project, including the license. The wheel contains `dist-info/licenses/LICENSE` and `sddcp/LICENSE`. Its metadata includes `License-Expression: Apache-2.0`.

The basic `pip install .` installation uses only the standard library. Optional extras add third-party packages. When distributing the software, check the terms of the packages you include.

<details>
<summary>Licenses for optional packages and services</summary>

**Packages installed with the code**

| Package | License | Source | Extras |
|---|---|---|---|
| `psycopg`, `psycopg-binary` | LGPL-3.0-only | Package metadata field `License-Expression` | `coord`, `all` |
| `falkordb` client | MIT | Metadata classifier | `graph`, `all` |
| `mcp` | MIT | Metadata classifier | `graph`, `coord`, `all` |
| `redis` | MIT | Metadata classifier | Transitive dependency of the FalkorDB client |

**Server images downloaded separately at startup**

| Service | License | Source |
|---|---|---|
| FalkorDB server, `falkordb/falkordb:v4.20.4` in `docker-compose.yml` | SSPL | Public FalkorDB project terms. The image has no license label (`docker image inspect … .Config.Labels` returns `null`). |
| PostgreSQL 18, `postgres:18-alpine` | PostgreSQL License | Public PostgreSQL project terms |

The images are downloaded by the operator. Their terms concern the party running the service, which is especially relevant for SSPL. Check those terms separately from the licenses of installed client packages.

</details>

## Troubleshooting

<details>
<summary>Merges, command errors, environment checks and frequently asked questions</summary>

One integrator handles queued merges. Start with a clean, up-to-date `main`. If GitLab merged the branch, first update your local `main` to the merge commit. Choose one of the two `sdd integrate` forms below. Check the command result, task checkboxes and journal. If you have a remote, send the new commits separately with `git push <remote> main`.

With coordination and a remote, the command creates a separate merge commit. If you see `coord: awaiting_push` (exit 3), the shared branch has not confirmed the result. After a successful push, run the command in `retry` — `sdd integrate --post-merge <SHA>`. Use the merge SHA from the response. The integrator publishes `merged` only after verification. If exit 3 reports an event delivery failure, follow the `retry` for that failure instead.

Before assigning the next task, compare `git rev-parse main` with the first field of `git ls-remote <remote> refs/heads/main`. Use your remote (priority goes to `origin`, then `gitlab`, then by name) and default branch. Queue status alone does not confirm a push.

If pushing fails, the response is empty or the hashes differ, pause task assignment. Compare branch history, task checkboxes and the journal with the coordination event stream and graph. Reconcile differences and repeat the check. Without a remote, the local check is sufficient.

| Symptom or question | Action |
|---|---|
| Which platform runs the project CLI and hooks? | `sdd version` shows the package location (external checkout, project repository or outside Git), revision, edits, distance behind upstream based on local refs without fetching, and pin status. `sdd version --pin` records the external checkout’s revision as `[platform] rev` in `sdd.toml`. With `[platform] enforce = true`, `pre-commit` and `commit-msg` reject mismatches. This helps prevent accidental use of stale tools. `SDD_PLATFORM_CHECK=0`, `git commit --no-verify` and worktree changes can bypass it. |
| Leftover data after e2e, conformance or ci-local | In a checkout with graph writes enabled, preview cleanup with `sdd graph gc --prefix e2e-,conformance-,ci-local- --dry-run` and `sdd coord purge --prefix e2e-,conformance-,ci-local- --dry-run`. Graph `gc` requires write permission even for the preview. Omitting `--dry-run` deletes the selected data. |
| An agent’s branch is ready, `release(done)` | For a local merge, the integrator runs `sdd integrate spec/<id>/T-NN` on clean `main`. It merges the branch, runs `sdd validate --fix` and calls `sdd task done` for branch targets found through `Lease:` and `targets_for_leases`. Targets without a release are `skipped`. It appends a final line to `journal.md`, makes one documentation commit `integrate: <branch> → main (…)` and sends `merged{branch, merge_commit, commits, targets}` to `changes()` for agents to sync. A conflict triggers `merge --abort` and `{"error":"conflict","files":[…]}`. If GitLab already merged the MR, run `sdd integrate --post-merge <merge-commit-sha>` on `main` to complete the remaining steps. A single-parent commit is rejected. `--dry-run` shows commits, leases and targets without merging. `--no-coord` merges, validates and commits without checking off tasks. For failures after the merge, check `stage`. A `validate` failure may call for `git reset --hard ORIG_HEAD` only after saving local changes and checking the intended recovery point. For `commit`, fix the problem and run `git commit`. If event delivery fails, run the command in `retry`. |
| Two agents on one machine | In each worktree with a local package copy, run `python -m sddcp …` from its root. The `sdd` on PATH, or `python -m sddcp` from outside the repository, may use another checkout’s editable install. You can also set `PYTHONPATH=<checkout-path>`. In `approvals` mode, someone other than the spec owner approves the gate, for example with `sdd approve <ID> gate2 --by <reviewer>`. The integrator checks off `[x]` after `release(done)`. |
| `coord_status` reports “Coordination unavailable” | Run `docker compose up -d coord-db` and check the DSN. Use `127.0.0.1` instead of `localhost`. The agent operates in advisory mode. |
| `coord_status` or `sdd coord …` returns `mode: saturated` | The service is running but has no free connections. Retry after a few seconds. If it persists, increase `max_connections` or reduce the agent count. See “Coordination capacity”. Other `sdd` commands, apart from `sdd coord` and the commit hook, report “Coordination unavailable” on exhaustion. |
| `claim` returns `ok:false` | If another holder has the target, use `ready()` to select other work. `list_leases` shows the holder. |
| `sdd integrate` reports `gate_stale` or `validate` flags a change since approval | The branch edits an approved document. Return it to `in-review` when editing. After merging, repeat the gate. In approvals mode use `sdd approve <id> <gate> --by <reviewer>`. |
| `commit-msg` requires a `Lease: <uuid>` trailer | Under `[hooks] require_lease = true`, code needs a task lease. Code includes paths outside `[hooks] doc_prefixes` (default `SDD/`) and `exempt_prefixes`, including `tests/` and `githooks/`. Claim the target and add `Lease: <lease_id>` to the message. Use `spec: none` for work outside a task, such as an integrator step or an edit between gates. CI checks the rule with `sdd hook commit-range <base>`. |
| What fields does `sdd sync` return? | Standard output contains one JSON object. `ok`, `branch` and `merged` describe the result. `merged` is `{from,to}` or `null` if HEAD stayed put because it was current, the histories diverged, the base was unavailable or you passed `--no-merge`. Without that flag, `base_source` gives the default branch tip source (`remote`, `remote-stale`, `local`, `local-ahead` or `unrecoverable` if lookup failed). `base_tip` holds a 12-character SHA when a tip and common ancestor exist. `base_warnings` mirrors `[warn] base:` messages on stderr, separately from `warnings[]`. The response includes `events[]`, `next_cursor` (saved in `.sdd/cursor`), `oldest_cursor` (retention boundary), `first_run` (no cursor, so only the tail was read), `warnings[] {target, kind, detail}`, `hint` and, if unavailable, `coord`/`coord_error`. For `diverged` and `base_unavailable` the target is `branch:<branch>`. A refusal has `error`, `stage` (`precondition` or `merge`), `branch` and `hint`. If Git is unavailable, only `error` and `stage` appear. A `merge` refusal adds `detail` (Git output), `base_source` and `base_warnings`. A coordination outage yields `coord: skipped`. Human-readable messages go to stderr even if coordination fails mid-command. |
| How does `sdd sync` determine my targets? | It uses this holder’s live leases, its own `completed` records and task branches `spec/<spec-id>/T-NN` for your specs in this clone. Spec ownership matches front matter `owner` against `git config user.name`. The current branch always counts as yours. Branches keep the work visible after a task is checked off or the lease expires. Another holder’s completed task on the same spec does not give you ownership. The coordination snapshot uses `read_state`. It does not call `ready`, `claim`, `renew` or `release`. |
| `sdd sync` reports `remark_open` | A reviewer can send a comment with `sdd remark add <spec> --doc requirements\|plan\|tasks\|spec [--req REQ-NN] --text "…" [--to <agent>]`. The recipient defaults to `owner`. An unknown `--req` is rejected. Use `sdd remark list [--spec <ID>] [--mine] [--open]` and `sdd remark resolve <id> --accepted\|--rejected --why '…'`. Only `open` can change to `accepted` or `rejected`. Rejection requires `--why`. The result goes into the spec’s `journal.md`. `remark_open` is informational (exit 0) and reaches only the named recipient. `dev-one`, `Dev-One` and `dev-one <dev-one@local>` identify the same person. Every sync repeats the signal until resolution, regardless of cursor movement. `add` checks the event stream for an existing idempotency key (SHA-256 of spec, author, document, requirement, recipient and full text). If a different entry already occupies it, the command returns 1 with the existing `id` and creates no comment. If `resolve` publishes the decision but cannot update the journal, it returns 1 with `journal: null`, `journal_error` and a hint to run `sdd task journal <spec>`. GATE 4 lists open comments without blocking acceptance, since the reviewer may be the recipient. |
| What does an empty response mean? | `sdd remark list` returns `since_cursor` (where reconstruction started) and `orphan_resolves` (a resolution remains after `gc` removed the original comment). The client cannot infer complete history, so there is no completeness flag. `sdd dod` returns `applicable: false` when the main document has no DONE heading. This does not certify acceptance. For `sdd sync`, `oldest_cursor` and `next_cursor` cover all project events. Warnings for your own targets are filtered separately in `warnings[]`. |
| `sdd sync` exits with `3` | Sync completed and action is required. For `lease_lost`, stop using the old `Lease:` and claim again. Sync reads live leases without renewing them. For `resync`, the cursor predates the retained event history. Reread `ready()`, `list_leases` and `specs/INDEX.md`. The server reports this loss. For `behind`, the page limit was reached with more events available. Repeat `sdd sync`. Exit **0** also covers unavailable coordination (`coord: skipped`), `merged_mine` (your branch or spec was merged, use `git rebase <ref>` from `detail` for the next task), `diverged` (fast-forward impossible, rebase on the tip in `detail` and run `sdd sync`), `base_unavailable` (no tip, no common ancestor or lookup failed), `decision_overlap` (read the ADR affecting your resource) and `spec_status_mine` (accepted or returned to `in-review`). On divergence or missing base, events are still read if coordination is available. Exit **1** means refusal. At `precondition` the directory is outside a repository or dirty, before fetch or edits. At `merge` a worktree obstacle blocked `merge --ff-only` without divergence. Check `git status`. The branch and worktree are untouched, though fetch has already updated remote refs. |
| `sdd approve … gate4` reports “DoD failed” or `sdd dod` returns `applicable: false` | The automated DoD applies to any spec whose main document has a `## DONE` section. `sdd new` includes one in `spec.md` for quick specs and `requirements.md` for other types. A missing heading gives `applicable: false` on hand-written or older documents. Use the class checklist `SDD/specs/definition-of-done.md`. A heading without parseable entries (`empty_section`) blocks approval. Write criteria as `- [ ] …`, mark completed items `[x]` and retry. A checkbox alone cannot satisfy a machine-checked condition such as `<!-- check: … -->`. An explicit `--no-dod` override marks the record in `approvals/` and adds a line to `journal.md`. |
| `renew` returns `lost` | The lease has expired. Stop, read `changes()` and claim the task again. |
| `graph_status` reports `stale: true` | Run `sdd graph ingest` from a checkout enabled for graph writes. |
| Graph writes are disabled, the graph was not rebuilt on `approve` or `ingest`, `gc` left graphs untouched, or the write marker belongs to another checkout or machine | Any checkout can read the graph. Clones, worktrees, archives and copied directories need separate write permission. The marker records the checkout root and hostname. `sdd graph enable` creates `.sdd/graph-enabled` outside Git. `sdd graph disable` removes it. `sdd graph ingest --host <host>` authorizes one operation without checking the marker. Only enable writes in the intended checkout. Its build replaces the project graph with the graph from its own tree. |
| `sdd validate` cannot find a resource in the registry | Add the `kind:name` entry to `specs/resources.md`. |
| `sdd validate` reports “missing uid” | A spec created outside `sdd new` needs a `uid:`. Generate one with `python -c "from sddcp.core.common import uuid7;print(uuid7())"`. |

</details>
