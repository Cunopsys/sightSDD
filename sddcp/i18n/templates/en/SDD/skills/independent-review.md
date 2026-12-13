---
schema_version: 1
name: independent-review
title: Independent review — scenarios the author may overlook
applies_to: [quick, dev, devops, analysis]
status: active
---

# Skill: independent review

Only a third party can provide an independent review. **The reviewer must be independent of both the specification owner and the gate reviewer.**
Authors tend to test the behavior they wrote and miss the inputs
they did not anticipate during implementation. Record the review with
`sdd task evidence <spec> "review ok (<checklist>, report <path>)" --who <reviewer>`. The same freshness rules apply
as for other runs. A review predating the specification’s latest code commit cannot satisfy gate4.
Repeat the review after changes made in response to its findings.

## Scenarios for any behavior

1. **First run** — start with no file, record, lease or history. What does the code do
   when there is nothing to read? Does it write, refuse or stay silent?
2. **Long inactivity** — state exists but is stale. Test an expired lease, a cursor outside the retention window
   and a month-old branch. Distinguish stale state from missing state.
3. **Startup order** — start the dependency both before and after the consumer. Try coordination that is unavailable
   on first access and becomes available later.
4. **Flag combinations** — choose two flags that each make sense alone. Enable both, disable both
   and enable each in turn. An invalid pair must produce a clear refusal naming the key without crashing.
5. **Clock rollback** — test a future timestamp, repeated timestamps within the same second, midnight and a change of date.
   Determining which value is newer must work even when the local clock moves backwards.
6. **Partial batch failure** — half of the items succeed and half fail. Check what persisted, whether a retry
   creates duplicates and whether the full failure remains visible after an initial success.

## Additional checks for specifications that change rules

7. **Entry points** — the same rule must give the same answer across the CLI, hooks (pre-commit / commit-msg),
   pipeline and another checkout. A rule confined to one command can be bypassed by switching commands.
   Pre-commit applies the same rule only to the affected set, covering staged files and their dependents.
   `sdd validate` and the pipeline check the entire corpus.
8. **MR base and head** — calculate the range from the MR base. A stale local `main` can give an incorrect range.
   Confirm the check sees merge commits and their own files as it does ordinary commits.
9. **Empty values and placeholders** — `{{SLUG}}`, `none`, `[]`, an empty string, whitespace alone
   or punctuation alone. A condition satisfied by a placeholder verifies nothing.
10. **Bypasses** — try disabling the rule through a flag, an approvals marker, a file rename or a commit
    that skips the hook. Every bypass must leave an explicit record. An undeclared bypass is a defect in the rule.

## Report

Write one journal entry (`review ok` or `review N/N` for the number of checklist scenarios passed) and include the report path.
For each finding, give a reproduction with input, expected result and actual result. “Read it, looks right” is insufficient.
