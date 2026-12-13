# Approval records

> Only `sdd approve` writes these records. Do not edit them by hand.

Each record captures the gate, approver, timestamp and sha256 of the approved content.
The `note: <text>` line below the heading records the source of approval (owner in chat, call, ticket).
Use `sdd approve … --note "<text>"` to add one line of up to 300 characters.
For text starting with hyphens, use `--note=--- …` so argparse treats it as text.
In `approvals` mode, a full `sdd validate` checks approved documents against their records. A hash mismatch produces an error. In `pre-commit`, this check applies when either the document or its record is staged in Git. Before granting the next gate for a specification, `sdd approve` checks the latest records for all preceding gates and refuses if any record is stale.

If the content of an approved document changes, restore `in-review` and request approval again.
The workflow requires the assignee to pause work until the document is approved again.
`sdd coord ready` and `sdd coord claim` do not check approval record freshness.

| Command | Documents approved |
|---------|--------------|
| `sdd approve prd --by <name>` | `prd/core.md` |
| `sdd approve gate1 --by <name>` | `specs/constitution.md` + `specs/architecture.md` |
| `sdd approve agents --by <name>` | `AGENTS.md` (agent instructions) |
| `sdd approve registry --by <name>` | `specs/resources.md` |
| `sdd approve <spec-id> gate2 --by <name>` | `requirements.md` (`spec.md` for quick) |
| `sdd approve <spec-id> gate3 --by <name>` | `plan.md` |
