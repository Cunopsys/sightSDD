# SDD knowledge graph schema

[Русский](graph-schema.md) · [English README](../README.md)

> The graph is a **derived index** of SDD artifacts. The files are authoritative
> (`prd/core.md`, `specs/`, `adr/` and the resource registry in `specs/resources.md`).
> `sdd graph ingest` rebuilds the graph from scratch. Run the same command after merging
> into the default branch. There are no incremental updates or migrations.
>
> Only a checkout with writes enabled can write the graph. `sdd graph enable` stores
> the checkout root and machine name in `.sdd/graph-enabled` outside Git. Clones,
> worktrees and directory copies do not inherit permission. Any checkout can read
> the graph via MCP or `sdd graph status`. The one exception is `sdd graph ingest --host <host>`,
> which grants write access for that invocation without checking the marker. The default-branch
> check still applies to the shared graph. On another branch, specify a separate graph with `--graph <name>`.
>
> Extraction is **fully deterministic**. It uses frontmatter, tables, ADR headers and
> SDD reference syntax. No LLM is involved. References come from document prose.
> `common.prose_of` excludes examples in code blocks and text in HTML comments.
>
> Coordination state (claims and leases) lives in PostgreSQL, accessed through `sdd coord`.
> **`ready()` does not query the graph.** Coordination computes candidates from the resource
> registry and the store (`compute_ready` → `resource_dependents` + `footprint`).
> The graph MCP server provides `impact`, `why`, `history`, `trace`, `orphans`, `lessons`, `graph_status` and `graph_query`.
>
> The same server also offers `requirement_trace`. It reads committed Git history independently of the graph index. Use `events=true` to include live coordination records. The graph tool `trace` still queries the index.
>
> The labels and edge types below must match what `Model.build` produces.
> Node and edge counts vary with each ingest.

## How the schema evolves

**Add a node or edge type only when a real query needs to traverse it.**
For example, `Task` shows which tasks across specifications use resource X according to the
most recent graph build.

These items stay outside the graph.

- **approvals/** contains workflow records.
- **Full documents** remain in the files. Follow `source` to read them. The graph holds
  relationships and selected fields, including requirement and lesson text.
- **Code structure** can be found with grep at query time.
- **Sessions, leases and claims** are transient coordination state.

## Queries the graph supports

| Query | Graph path |
|---|---|
| **Impact** — what does changing resource X affect? | `(Resource)<-[:DEPENDS_ON*0..]-(Resource)<-[:USES]-(Spec\|Task)`. Results include specifications (including those using the resource through a task), open tasks and related ADRs. |
| **Why** — why is the system designed this way? | `(ADR)-[:RELATES_TO]->(Spec)-[:ORIGINATES_FROM]->(KPI\|Persona\|Incident\|…)`. A resource query follows `USES` directly or through a task and includes ADRs directly concerning the resource via `(ADR)-[:CONCERNS]->(Resource)`. An ADR query shows related specifications, resources and the specifications using those resources. |
| **History** — what decisions addressed this topic and which were superseded? | Search ADR titles and decisions by substring, follow `(ADR)-[:SUPERSEDES]->(ADR)` one step in both directions and list resources via `(ADR)-[:CONCERNS]->(Resource)`. |
| **Reverse trace** — which specs depend on a deprecated KPI? | `(KPI {status:'deprecated'})<-[:ORIGINATES_FROM]-(Spec {status:'approved'})` |
| **Orphans** | Specifications in `draft`, `in-review` or `approved` whose origins are all `deprecated` or which use deprecated resources. Active KPIs and personas with no incoming references from specifications. Specifications in `approved` with no `USES` edges, except quick. |
| **Ready (for inspection)** | `(Spec {status:'approved'})-[:HAS_TASK]->(Task {state_hint:'open'})` with no open `DEPENDS_ON` dependencies. Use this query for a visual overview. The scheduler's `ready()` computes candidates independently from the resource registry and coordination data. |

## Nodes

A stable SDD ID identifies each node. For nodes derived from documents, `source` points to the source file.

| Label | Key `id` | Source | Properties |
|---|---|---|---|
| `Spec` | `feat-login-flow` (`<type>-<slug>`) | Main document frontmatter | `type, class, status, plan_status, owner, uid, seq, created, title, source` |
| `Requirement` | `feat-login-flow#REQ-01` | Requirement tables in the main document. Row kinds are `REQ`, `NFR` and `AIQ` (the core's shared `REQ_KINDS` list). | `local_id, kind, text, priority, source` |
| `Task` | `feat-login-flow#T-03` | `tasks.md` | `local_id, priority, text, state_hint (open/done), parallel, source` |
| `Resource` | `cmp:auth-service` (`kind:name`) | Registry in `specs/resources.md` | `kind, name, responsibility, owner, status, source` |
| `ADR` | `ADR-<file-stem>`, e.g. `adr/20260829-slug.md` → `ADR-20260829-slug` | Header in `adr/*.md` | `title, status, date, decision, source` |
| `KPI · Persona · NonGoal · Principle · Constraint · Risk · OpenQuestion` | `KPI-01` … | Tables in `prd/core.md` | `text, status, source` |
| `Initiative` | `prd/initiatives/<file>` | Charter frontmatter | `title, status, source` |
| `Incident` | `incident:<id>` | A specification’s `origin:` field, for example in ops or fix | `source` |
| `Lesson` | `L-<date>-<hash6(title)>` | `memory/lessons.md` | `date, title, kind, keywords, text, source` |
| `Meta` | `_meta` | ingest.py | `schema_version, ingested_at, root, fingerprint, building, build_id` |

## Checking links on a working branch

### Local queries without FalkorDB

```bash
sdd graph impact cmp:store --ref HEAD
sdd graph why cmp:store --worktree
```

Replace `cmp:store` with a resource from your project. The `why` command also accepts spec and ADR IDs. For reviews, pass a commit SHA, local branch, tag or `HEAD` to `--ref`. For planning before a commit, use `--worktree`. This reads files on disk, including untracked files. When the index and disk differ, the disk version wins.

Both commands return JSON and leave the shared graph intact. In MCP, call `impact(resource_id="cmp:store", ref="HEAD")` or `why(node_id="cmp:store", worktree=true)`. Pick one source. The CLI requires a choice. MCP keeps reading the shared graph when both options are omitted.

Check `coverage.complete` and `error`. Local `coverage.source` is `git` or `worktree`. The resolved SHA appears in `coverage.commit`, which is `null` for the working tree. Two commits can share a `read_fingerprint` because it covers only graph input documents. Local `stale=false` refers to the selected snapshot. An unknown node returns `unknown_node`. For an unavailable revision, conflict or read failure, check `coverage.reason`. No shared result is substituted.

In a new project without `prd/core.md`, the result lists available links with `complete=false` and `reason=missing_prd`. Complete the PRD for full coverage. In a partial clone, fetch the required Git objects first. Local queries never download them.

### Shared builds and additional queries

For `impact`, `why` and `trace`, check `coverage.complete` first. Only `true` lets you interpret an empty result as evidence that the checked sources contain no matching explicit links. When it is `false`, the result for this checkout is unknown. Treat any lists from the graph as hints, even when `stale` is `false`.

- `source` names the FalkorDB graph. `build_id` identifies the build. If the build changes during a query, no single build can be identified.
- `requested_fingerprint` represents working files at query time. `read_fingerprint` represents the snapshot. Unknown values are `null`.
- `reason` explains incomplete coverage, for example `fingerprint_mismatch`, `build_changed`, `git_conflict` or `unverified_build`. Complete answers have a `null` reason. Older builds without an identifier retain limited coverage until the next regular rebuild.

The SHA-256 fingerprint covers the paths and contents of Markdown files on disk in `prd`, `specs`, `adr`, `memory` and `profiles`, including new files and uncommitted changes. CRLF is normalized to LF. It excludes `journal.md` and paths containing a `templates`, `prompts` or `personal` component. If an ancestor directory has one of those names and the fingerprint is empty, coverage is unknown. This check does not attest to an entire commit or a separate staged version of a file. Checks at the boundaries of a read do not lock out concurrent edits.

1. In the intended checkout, inspect `git rev-parse HEAD`, `git status --short --untracked-files=all -- SDD` and `git ls-files -u -- SDD`. Resolve conflicts. Compare the links with the working files and `git diff HEAD -- SDD`. Inspect untracked files separately.
2. Run `sdd graph ingest --dry-run`. If it passes, run `sdd graph snapshot`. Open the HTML file at the path shown in the output. Use `--out` to choose another path. Click a node in the local snapshot to see incoming and outgoing links. Neither command writes to a database.
3. For other MCP queries against the branch use a **separate disposable FalkorDB instance**. Replace `PORT` with its local port. The test graph here is `branch-review`. Set `FALKOR_HOST=127.0.0.1`, `FALKOR_PORT=PORT` and `SDD_PROJECT=branch-review` for the build and a new graph server process in this checkout. Clear any inherited shared server password. Leave the coordination environment unchanged.
4. On that instance only, run `sdd graph ingest --host 127.0.0.1 --port PORT --graph branch-review`. After a successful build, start `sdd mcp graph` through your client. Check `coverage.source`, both fingerprints and completeness. Repeat the check if files change. Stop the disposable instance when finished.

## Edges

| Edge | Parsed from |
|---|---|
| `(Spec)-[:ORIGINATES_FROM]->(KPI\|Persona\|NonGoal\|Initiative\|Incident\|…)` | `origin:` in frontmatter |
| `(Spec)-[:CONTAINS]->(Requirement)` | Requirement tables in the main document |
| `(Spec)-[:USES]->(Resource)` | `resources:` in plan.md frontmatter (spec.md for a quick spec) |
| `(Spec)-[:HAS_TASK]->(Task)` | Rows in `tasks.md` |
| `(Task)-[:DEPENDS_ON]->(Task)` | `(deps: T-NN)` |
| `(Task)-[:USES]->(Resource)` | The task's `(resources: kind:name)`, falling back to the spec's resources |
| `(Task)-[:SATISFIES]->(Requirement)` | `→ REQ-NN`, including references to `NFR-NN` and `AIQ-NN` |
| `(Requirement\|Spec)-[:REFERENCES]->(Requirement)` | `<spec-id>#REQ-NN` (also `#NFR-NN` and `#AIQ-NN`) in the prose of another specification |
| `(Resource)-[:DEPENDS_ON]->(Resource)` | The “Depends on” column in the registry |
| `(ADR)-[:SUPERSEDES]->(ADR)` | `Supersedes:` in the ADR header |
| `(ADR)-[:RELATES_TO]->(Spec)` | A specification ID mentioned in an ADR or an `adr/<stem>.md` link in plan.md |
| `(ADR)-[:CONCERNS]->(Resource)` | A `kind:name` mention in ADR prose, or a reference to an existing ADR as `ADR-<stem>` or `adr/<stem>.md` in a resource registry row |
| `(Lesson)-[:RELATES_TO]->(Spec\|Resource)` | ID mentions in the entry text |

Spec references must **match an existing ID exactly**. Pattern matching alone would create
false edges for slug-like names such as `quick-start`. If ingest finds broken references, it
prints the first and **exits with code 1 without writing anything**, in both dry runs and full
runs. One exception is a `<spec-id>#REQ-NN` reference to a spec with no requirements at all.
This produces a warning about a missing requirement because it often indicates that the
spec has no requirements table.

References come from **prose**. `prose_of()` strips code blocks and HTML comments, so IDs
inside ` ``` ` and `<!-- … -->` do not create edges.

## History

SDD itself encodes history through the status of rows that are never removed, append-only
ADRs with `SUPERSEDES`, `created`/`date` and `uid` (UUIDv7, sortable by creation time).
No separate temporal engine is needed.

## Conventions

- The graph name in FalkorDB comes from `[project].name` in `sdd.toml`. Override it with `SDD_PROJECT` or `--graph`.
- Ingest is idempotent. With `GRAPH.COPY`, the complete build is copied from a temporary graph to the target. Otherwise the graph is rebuilt in place. Indexes are created on `id`.
- `Meta.schema_version` = 1 (`graph_status`).
- During an in-place load, `Meta.building` is `true` until loading finishes, then `false`. While loading, the node retains the previous build timestamp if known. Check `graph_status` and the freshness fields in the response. A value of `stale: true` indicates that the current checkout differs from the graph snapshot. A value of `stale: "unknown"` means freshness could not be established.
- For each schema change, update the implementation of `sdd graph ingest` and this document, then rebuild the graph. There are no migrations.
- The graph layer's `q()` function provides a thin openCypher interface to FalkorDB.
  Choosing Apache AGE or LadybugDB would require a comparative evaluation.
