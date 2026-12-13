# Long paths on Windows: what `core.longpaths` changes

[Русский](windows-long-paths.md) · [English README](../README.md)

**Enable this option if your working tree may contain deeply nested files.**
To read a document at a particular revision, `sdd gates check` uses `git cat-file blob`.
This operation is independent of the length of the corresponding working tree path.

## Why the working tree path length does not affect revision reads

`git show <sha>:<path>` may call `stat` on its argument. When the working directory
and the `<sha40>:<path>` argument together exceed the usual Windows path limit (260 characters),
the command may fail with `fatal: ... Filename too long`. If a reader treats that failure as
an empty string, `status_of` returns `None`. A check could then miss a status change or
incorrectly report that a document changed after its gate. A valid status-only commit could
pass in CI while failing the local check.

`git cat-file blob` reads the object directly from Git's database without calling `stat` on the
document path. If the document or revision is missing, the reader returns an empty string.
It passes other Git errors and their diagnostics to the caller.

## When to enable `core.longpaths`

This Git for Windows setting affects operations on working tree files, including `checkout`,
`clone`, `worktree add` and `status`. A common case is a deeply nested clone or worktree
combined with long specification directory names. Choose one of the two scopes.

```bash
git config --global core.longpaths true     # all repositories for this user
git config core.longpaths true              # this repository only
```

The Git setting has no effect on other applications. They may require the “Enable Win32 long paths”
system policy as well as long path support in the application itself.

## What can go wrong without it

- `git worktree add` and `checkout` may report `Filename too long` when creating deeply nested files.
- An editor or archive utility may fail to open a file that Git can see, even with the setting enabled.
- **Scope of the check.** Reading revision objects in `sdd gates check` does not require opening the
  corresponding files on disk. Operations on working tree files, such as `sdd validate`, still need
  access to those paths.

## Check your setup

Run these commands in Git Bash.

```bash
git config --get core.longpaths           # no output if the setting is unset
git rev-parse --show-toplevel | wc -c     # output length in bytes, including the newline
```

The second command gives a rough estimate. Consider the full path to each file, including
nested directories. If your tools cannot handle long paths, clone closer to the drive root.
