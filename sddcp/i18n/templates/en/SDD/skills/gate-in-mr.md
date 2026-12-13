---
schema_version: 1
name: gate-in-mr
title: Gates in mr mode — the reviewer sets status in a separate commit
applies_to: [all]
status: active
---

# Skill: gates in `mr` mode

`sdd.toml [gates] mode` sets the project mode. In `mr` mode the gate record is a commit in Git history. No file is written to `approvals/`.
`sdd approve` refuses to run in this mode. When switching from approvals, set `[gates] legacy_until` to the transition commit.
Earlier gates used `approvals/` records. Without a boundary their acceptance is reassessed retroactively. Follow these reviewer instructions.

1. Normally, commit the status to the **author’s branch** without a second MR. Run `git fetch <remote> <author-branch>`,
   commit on top of that branch’s head and push back to it. This brings the gate into main without a separate `review/*`
   branch for the gate.
   The automated check requires the gated document’s CONTENT
   to remain unchanged after the gate commit. CI can accept an MR
   with later commits. For easier manual inspection, we recommend making the gate
   the last commit and staging exactly one path. **The automated check requires less.**
   An additional commit after the gate does not, by itself, invalidate it.
   ONE case still requires a separate branch. See “Gate4 acceptance” below.
2. Make one commit changing **only** the `status:` line of gated documents (possibly two for `gate2+gate3`
   on requirements and plan). Exclude `INDEX.md`, the journal and content changes. The integrator rebuilds
   the index after merge. The local `commit-msg` hook checks for extra paths and names them only if the first line
   of the commit message starts with `gate` (with or without a number, as in `gate4: …`, `gate2+gate3: …`, `gate agents: …`),
   `registry`, `approve` or `review` and contains a colon. Subjects with other formats (`agents: …`,
   `docs(<id>): gate4 …`) skip this check.
   Start the gate commit subject with gate, followed by the gate number or name and a colon.
3. The commit author must differ from the document `owner`. Omit agent trailers `Lease:`/`Session:` from the gate commit.
   In the commit message, state how you verified acceptance, including probes and run counts. A simple “OK” is insufficient.
4. Status transitions go from `in-review` to `approved` and from `approved` to `done`. Rollbacks are unrestricted.
5. Before pushing, run `sdd gates check --base <remote>/main --head HEAD` and look for “violations 0”.
6. Open an MR using your hosting service’s web interface, CLI or project script. Report the MR
   and its outcome in one line.
   The integrator performs the merge.

## Gate4 acceptance

**Exception: for a specification with `tasks.md`, grant gate4 on a BRANCH FROM MAIN.** The integrator marks tasks `[x]`
on main after merge. Because `validate` requires these marks for status `done`,
pre-commit rejects gate4 on the author’s branch before push. Merge as `approved`, let the integrator mark tasks
on main, then grant gate4 on a branch from main. Specifications without `tasks.md` need no exception.

The command enforces this check. It rejects unchecked DoD items and DONE items with `evidence:<suite>`
that lack a fresh run record.
In approvals mode, `sdd approve <id> gate4` performs the check. In `mr` mode, `sdd gates check` and `validate` read the document
**at the gate commit revision**. The run record (`e2e`/`ci-local`) comes from a journal entry written by
`sdd task evidence <id> "e2e N/N"`, which adds the run commit as an `@<sha7>` token.
To bypass a check explicitly, add the `Gate-Bypass: no-dod|no-evidence` trailer to the gate commit itself. It remains in history
and appears in the check output.

## What remains in the working copy

- Keep generated files out of the gate commit. After merge the integrator rebuilds the index with
  `sdd integrate --post-merge <merge-commit-sha>` on `main` (runs `validate --fix` internally).
  A stale index produces only a warning.
- Full sequence in approvals mode (when `mode` differs from `mr`): `sdd approve <id> gate2|gate3|gate4 --by <you>`,
  `--by` ≠ owner. Use `--self` only for solo work with explicit marking. The record goes to `approvals/<id>.md`.
- This is the full version of the same reviewer instructions in `SDD/README.md`, Gates and teamwork, item 5.
- When quoting validator output in a document, use single-line inline code. The placeholder check treats literal placeholders in prose (`REQ-NN`, `{{…}}`) as unfilled and rejects the document at the gate commit.

## What the reviewer runs at gate4 and why a gate can fail

- The reviewer runs `sdd validate`, `sdd test unit` and `sdd test conformance` manually. For `e2e`/`ci-local` the reviewer
  uses the journal entry instead of rerunning the suites. The author records it with
  `sdd task evidence <id> "e2e N/N"` **before the last `release`** and commits it to the task branch in a separate
  documentation commit (see the rebase-mr skill).
- Project tests for sdd test unit belong in tests/unit with an empty package file. If it is missing, the command
  refuses to run and suggests a fix.
- A DONE item with an `evidence:<suite>` condition requires a run record regardless of specification class.
  In that case `sdd approve gate4` (`sdd gates check` in `mr` mode) rejects the gate when the latest entry for that suite
  fails to match the specification’s code by `@sha`. This includes a missing entry, a missing `@sha` or a SHA absent from history,
  a specification with no code commit, or a run that missed a code commit for the specification.
- Even without that item, gate4 checks the latest entry for every suite. A result of `K/N` with `K < N` requires
  `accepted-by <who>: <reason>` from a third party independent of the owner and gate reviewer. For a run that predates
  the latest code commit (suite of the latest entry with `@sha`), `sdd approve` (`sdd gates check` in `mr` mode)
  allows the gate, but `sdd validate` rejects it for a `done` specification in pre-commit on the gate commit.
- An unchecked DONE item also blocks acceptance for specifications with a DONE section.
- Bypasses leave a record. `--no-evidence` / `--no-dod` appear in `approvals/` and `journal.md`.

## Recording a gate in approvals mode

- Outside `mr` mode, record the gate with `sdd approve <id> gate2|gate3|gate4 --by <you>`. Use `--by` ≠ owner
  and reserve `--self` for explicitly marked solo work. Make ONE docs-only commit containing `approvals/`, the
  `status:` lines of gated documents and `INDEX.md`.
- Changes to an approved document require reapproval. The owner sets `status: in-review` **and** notifies
  the reviewer. `validate` and `integrate` report a warning.
