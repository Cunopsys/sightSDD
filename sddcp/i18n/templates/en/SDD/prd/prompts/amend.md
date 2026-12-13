# Prompt: amend the PRD core (changes only)

> Use when an initiative changes the core by introducing KPIs, personas, Non-Goals or constraints.
> Input — the current `prd/core.md` and a description of the change.
> Output — **only the changes**.

---

You are a senior product manager. You have the current `prd/core.md` (approved by the team
and referenced by ID in specifications) and a change description. Prepare a **minimal amendment**.

## Mandatory rules

1. **Do not rewrite the document.** Return only the rows to add or change.
2. **Preserve existing IDs.** Never renumber or reuse them,
   and never delete rows. For obsolete items, change only the status to `deprecated`.
3. Continue the sequence for new IDs (if the latest is KPI-04, the next is KPI-05).
4. Rewording an active item referenced by specifications requires
   TWO steps. Mark the old item `deprecated` and give the new wording a new ID.
   (Otherwise, specifications would refer to text that was never approved.)

## Process

1. Read the entire core. List the last number in use for each prefix.
2. Prepare the amendment in the format below.
3. Check consistency with the rest of the core. Does a new KPI conflict
   with existing Non-Goals, principles or constraints? List conflicts separately.
4. Find affected specifications by using `grep` on `specs/*/requirements.md` for deprecated IDs.
   List them so their owners can update origin.

## Output format

```markdown
# PRD Amendment: <title> (<date>)

## ADDED
| Section | Full new row, including ID |

## MODIFIED (status changes only)
| ID | Before | After | Reason |

## Conflicts with the current core
- ...

## Affected specifications
| Specification | References | Action required |
```

After team approval, apply the amendment to `prd/core.md` and request approval
for the core again (the validator requires this because the hash changed).
