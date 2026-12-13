---
id: {{ID}}
doc: plan
status: draft
resources: []        # kind:name from the resource registry (specs/resources.md)
---

# Fix Plan: {{TITLE}}

## Fix Strategy

<!-- How the fix addresses the root cause. If it addresses only a symptom, explain why and identify a refactor specification for the root cause. -->
{{STRATEGY}}

## Changes

| File/module | Change |
|-------------|-----------|
| {{FILE}} | {{CHANGE}} |

## Testing

- Regression test: {{REGRESSION_TEST}}
- Existing tests covering the affected area: {{EXISTING_TESTS}}

## Rollback

<!-- For a production hotfix. Otherwise: "Not required: <reason>". -->
{{ROLLBACK}}
