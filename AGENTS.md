# AGENTS.md · Agent guide / Инструкции для агента

English / Русский · `README.md` · [Первый запрос / First prompt](SDD/PROMPT.md)

Сначала прочитайте [правила этого проекта](SDD/AGENTS.md). Русское руководство доступно через README.
В новом проекте используйте его собственный README. В нём описаны первый коммит, выбор имени агента
и настройка удалённой ветки перед `claim`. Для личного выбора языка сообщений задайте `SDD_LANG=ru`
или `SDD_LANG=en`.

Read `SDD/AGENTS.md` and follow it — that file is the complete instruction set
for this repository's Spec-Driven Development process (spec identity, resources,
task classes, coordinated execution).

**Path note:** `SDD/AGENTS.md` writes paths relative to `SDD/` (`specs/`,
`prd/`, `adr/`, `profiles/`). From this repository root prefix them with `SDD/`:

```
sdd validate                              # or: python -m sddcp validate
sdd new <type> <slug> --owner <user>
sdd approve <ID> gate2 --by <name>        # run by a human (or MR + CODEOWNERS)
sdd coord ready                           # same as the MCP tool `ready`
```

**MCP tools** (auto-registered via `.mcp.json` when working from this directory):

| Server | Tools | Purpose |
|---|---|---|
| `sdd-graph` | `impact, why, history, trace, orphans, lessons, graph_status, graph_query, requirement_trace` | knowledge: what depends on what, why, what was decided |
| `sdd-coord` | `ready, claim, renew, release, list_leases, changes, allocate, emit, coord_status` | coordination: what to take now, who holds what, what changed |

A step written as a call of a tool above (`ready(spec_id=…)`, `impact()`) is an MCP call.
Without MCP, an `sdd-coord` tool runs as `sdd coord <tool>`; `list_leases` is `list`,
`coord_status` is `status`. Required arguments stay positional (`claim <target>`,
`renew <lease_id>`, `release <lease_id>`, `emit <kind>`); the rest are flags, see `--help`
(`spec_id` is `--spec`; `--force` needs `--by <name>`). The outcome is `--outcome`:
`release(lease_id, done)` is `sdd coord release <lease_id> --outcome done`.
`released(done)` is an event, not a call. A `claim` target is `task:<spec-id>#T-NN`, for a quick spec
`spec:<spec-id>`.

**Agent name:** a lease holder carries the agent name of its checkout, taken from
the file .sdd/agent first, then from the SDD_AGENT variable (the .mcp.json above
sets claude-code; the checkout remembers it for runs without the variable), then
from the repository's shared name if the repository knows exactly one, unless
sdd coord --holder or SDD_HOLDER sets the whole holder. With no name, `claim` refuses, so
`sdd new` reserves no slug and allocates no seq. The `.mcp.json` value is the same in every
checkout and a single known name is inherited, so give each checkout its own name
before its first coordination call; a running MCP server keeps the holder of its
first call, so restart it after writing the file. The file stays in that checkout,
and a fresh checkout has no `.sdd/` yet, since `.sdd/` is git-ignored:

```bash
mkdir -p .sdd && echo <name> > .sdd/agent
# The line above is bash. In Windows PowerShell 5.1 `echo >` writes UTF-16 or a BOM and the name breaks; use:
# New-Item -ItemType Directory -Force .sdd > $null; Set-Content .sdd/agent <name> -Encoding ascii
```

The .env file and .claude/settings.local.json are git-ignored too, so a new worktree has neither: the CLI
takes its variables from the shell, never from .env, and the MCP servers take theirs from the client. A shell
that already holds them passes them on after cd; in a new shell load the file of the main checkout (a project
created by `sdd init` has the PowerShell form under the same command in its README.md), and give the client
started in the worktree the same variables:

```bash
set -a; . <main-checkout>/.env; set +a
```

A lease belongs to that holder string: the commit-msg hook compares it with SDD_HOLDER or the
checkout's own holder and never sees a --holder flag, so commit under a lease only where the same
holder resolves. The MCP servers resolve their checkout from the directory the client starts them in,
so start the client in the worktree you commit in.

First steps of a project created by `sdd init` (first commit, agent name, remote before `claim`) are in its `README.md`.
Set `SDD_LANG=en` or `SDD_LANG=ru` for personal messages. The project language in `sdd.toml` controls new documents.

Start any session with `graph_status` + `coord_status` + `changes(cursor)`, then
`ready()`; every task is `claim` → work → `release`. Layer docs: `docs/graph-schema.md`,
`docs/coordination-contract.md`.

**Commit convention:** code commits reference their spec — `spec: <type>-<slug>`
and `Lease: <lease_id>` (both enforced by the commit-msg hook, `[hooks] require_lease`;
docs-only commits exempt; a step outside a task — `spec: none`).
