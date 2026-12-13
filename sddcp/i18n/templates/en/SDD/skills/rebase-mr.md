---
schema_version: 1
name: rebase-mr
title: When the MR diverges from main, rebase the branch instead of merging main into it
applies_to: [all]
status: active
---

# Skill: rebasing an MR

Finish a task in this order: `git rebase <remote>/main` → test runs → commit with trailers → `release(done)` →
open an MR using the tools for your hosting service (web interface, CLI or project script) → report the MR status line
(even if it shows a failure).

If the MR has conflicts or the base has moved:

1. `git fetch <remote> main`. Check how far the branch is behind with `git rev-list --count <remote>/main..HEAD` and the reverse range.
2. `git rebase <remote>/main`. For a conflict in a generated index, use the `main` version. Do not rebuild it on the branch.
   `git checkout <remote>/main -- SDD/specs/INDEX.md` (and `SDD/adr/INDEX.md`), `git add`, `git rebase --continue`.
   The post-merge step will add the row for your specification. Journal entries merge by union (`merge=union`).
3. `sdd validate` must report zero errors. For review branches, run `sdd gates check --base <remote>/main --head HEAD`.
4. `git push --force-with-lease` (never `--force`). If someone else committed to the branch, stop.
5. Reopen the MR the same way → report the new MR status line.

Git enforces a restriction on branch names. You cannot nest a new branch under an existing one. While branch
`spec/<id>` exists, Git cannot create `spec/<id>/rev1`. Conversely, **after the first task branch** `spec/<id>/T-01` exists,
you cannot create `spec/<id>`. A name cannot be both a ref and a directory of refs (`rc 128` in both
directions). Create a branch with no suffix, `spec/<id>`, **only for a quick** specification, which has no tasks.

Flat names (`spec/<id>-rev2`, `spec/<id>-T-01`) are `not recognized` by the branch name parser.
It requires exactly three slash-separated parts. With flat names, `sync` silently stops
warning about lost leases. Instead of a visible `rc 128`, a task can quietly go unmarked.

## Task branches

- One task, one branch, one holder: `spec/<spec-id>/<T-NN>` (quick: `spec/<spec-id>`). Use a separate working copy
  per session: `git worktree add ../wt-<session> -b spec/<id>/<T-NN>`. Never work on `main` or someone else’s branch.
- Chaining your own tasks (`ready().chain_ready[]` lists a dependency you `released(done)` that lacks `[x]`):
  base branch `T-N+1` on your own `spec/<id>/T-N`. Each commit carries its task’s `Lease:`. Rebase after the merge or
  return of `T-N`. To drop the chain, use `claim(T-N)` → `release(abandoned)`. Only for your own specification and holder.
- Write `INDEX.md` and `journal.md` entries on `main`. Keep them out of task branch commits. A stale index produces
  a warning, while rebuilding it causes conflicts between review MRs on the server.
- Your own test run entry is an exception. After the last code commit, run `sdd task evidence <id> "e2e N/N"`, then
  make a separate docs commit with only the specification’s journal (entries merge by union, `merge=union`). Without it, the entry
  remains an uncommitted change in the task’s working copy, invisible to gate4 on `main` (in `mr`, at the gate commit
  revision):
  ```bash
  git add SDD/specs/<spec-id>/journal.md && git commit -m "docs(<spec-id>): test run entry"
  ```

## Generated files: one-time setup

Keeping the index and journal entries on `main` is sufficient for task branches. Merging also requires two
one-time setup steps:

- `INDEX.md` uses the `ours` merge strategy. Enable the driver once per CLONE. All working copies share it.
  `git config merge.ours.driver true` writes to the common `.git/config` visible to every worktree.
- Arrange to run `sdd validate --fix` after every merge. It rebuilds the indexes from the tree automatically.

## External platform: pinning the revision

Projects without a bundled `sddcp/` use an external `sdd`. Pin the platform revision for these projects:

- `sdd version --pin` writes `[platform] rev` to `sdd.toml`.
- `sdd version` shows the revision, how far it is behind and the pin. A mismatch produces `[warn] platform: …`.
- `enforce = true` turns the warning into a failure. The pre-commit and commit-msg hooks block the commit.

## Cleaning up your branches

- Delete **only your own** branches. Determine ownership by `%(authorname)` of the tip commit, regardless of the branch name.
- Merged into `refs/remotes/<remote>/<default>` → `git branch -d`. Work in progress → keep the branch.
- Never rely on local `main` for this check. It may be hundreds of commits behind and give a misleading merge status.
- If `-d` refuses, pay attention. It reports an unmerged branch.
- Branch **closed without** merging → first record the head SHA on one line in the journal. Deletion is irreversible.
