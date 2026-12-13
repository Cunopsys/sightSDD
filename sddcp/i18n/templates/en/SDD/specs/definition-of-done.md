# Definition of Done

> Profile system. The base profile is mandatory for everyone. Additional checks depend on the specification type.
> The specification type determines applicability through its class profile (`profiles/<class>.md`). The agent has no discretion here.

## Base profile (all types)

- [ ] The implementation matches the approved specification and stays within scope
- [ ] Tests are in place and pass. New paths have coverage
- [ ] Linter and formatter checks pass (`AGENTS.md` → Toolchain)
- [ ] `sdd validate` reports no errors
- [ ] No hardcoded secrets. Inputs are validated
- [ ] All tasks in `tasks.md` are checked off (or explicitly moved to a new specification)
- [ ] If the specification changes code in a Git hook or a post-merge path, DONE includes an item with the `evidence:e2e` condition

> This rule applies to specifications that list such a resource in `resources:`. To waive it, add “e2e not required: <reason>” to the main document. Never drop the resource from `resources:` to bypass the rule. It determines lease coverage and overlaps with other tasks.

> This checklist is for manual review. Automated DoD enforcement (`sdd dod` and `gate4` refusal) applies only
> when the main document contains a `## DONE (pass/fail criteria)` section. It appears in requirements templates
> and the quick template. For a class without this section, `sdd dod` returns `applicable: false`.

## + feat / ai

- [ ] Every REQ has test coverage (happy path + key negative ACs)
- [ ] NFRs from the specification are verified by measurements (numbers, not “works fast”)
- [ ] The public API is documented
- [ ] ADRs record the decisions in plan.md

## + ai (in addition to feat)

- [ ] The evaluation suite in plan.md has run and the metrics are recorded in the specification
- [ ] Fallback behavior is verified (model unavailable / poor response)
- [ ] Estimated call costs stay within the budget in plan.md

## + fix

- [ ] A regression test reproduces the bug and passes after the fix
- [ ] The specification records the root cause and `memory/lessons.md` records the lesson

## + refactor

- [ ] Behavior is unchanged. Existing tests pass with their original expectations
- [ ] Before/after benchmarks show no performance regression

## + infra

- [ ] The rollback plan has been verified (executed or rehearsed)
- [ ] The runbook is up to date and alerts are configured as specified in plan.md

## + arch

- [ ] Every decision has an ADR (append-only) linked from plan.md. `history()` shows the chain
- [ ] The resource registry is updated in the same MR
- [ ] `emit decision` has run and owners of in-flight specifications have been notified
- [ ] Child specifications have been created according to the Migration Path (or explicitly marked “not required”)

## + analysis

- [ ] `report.md` answers the question, cites evidence with sources and gives recommendations
- [ ] Follow-up work is documented: core amendment / charter / child specifications / resolved OQs
- [ ] The report confirms compliance with the plan’s access and PII restrictions

## + ops

- [ ] For each step with side effects, journal.md records approval and evidence (command, output, time)
- [ ] Recovery or the outcome is confirmed by the Runbook check
- [ ] The postmortem is complete, the root cause has a `fix` specification and `memory/lessons.md` records the lesson
- [ ] The claim on `resource:system:*` has been released

## + quick

- [ ] Only the base profile + DONE criteria in spec.md apply

> DONE criteria in `spec.md` are structured data. `sdd approve gate4` refuses acceptance until each item
> is checked `[x]`. Override with `--no-dod`, which adds a flag in `approvals/` and a journal entry. An item can include
> a machine-checkable condition `<!-- check: evidence:e2e | file:<path> | grep:<path>:<regex> | absent:<path>:<regex> -->`.
> Regexes for `grep`/`absent` use multiline mode (`re.M`). `^` and `$` match the start and end of a line within the file.
> Matching is case-sensitive. To require a line containing exactly `.env`, use `grep:.gitignore:^\.env$`

## If the text changes after acceptance

A full `sdd validate` warns when a checked `file`, `grep` or `absent` condition in an accepted document no longer holds.
The warning leaves the Gate 4 result and exit code unchanged. Check the indicated condition. If it regressed, restore the required file or text.

In a new project the `[gates]` section of `sdd.toml` sets `done_text_since = "start"` to check from the first acceptance.
Existing projects without this key have the check disabled. To start from the current state, set it to the full quoted
commit SHA from `git rev-parse HEAD`. Versions already accepted in that commit are excluded. If the snapshot is unavailable, check the clone’s history
and the selected revision. To disable the check, set `done_text_since = "off"`. Leave `legacy_until` unchanged.

For an intentional replacement, copy the reference from the warning into the header of the successor’s main document before approval.
For example, for the third DONE item following two manual checks, use this format:
`replaces_done: [quick-policy@0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef/3]`.
Replace the example with your complete reference. It contains the ID, the SHA-256 of the accepted document in UTF-8 with LF line endings
and the item’s one-based position among all DONE items. Separate multiple references with commas.
Once a single successor is accepted, a link to it replaces the warning. An incorrect or duplicate reference
does not clear the warning. Leave the original checkmarks, document and journal untouched.
