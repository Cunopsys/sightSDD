---
schema_version: 1
name: remark-channel
title: A channel for comments between agents
applies_to: [all]
status: active
---

# Skill: sending a comment to another agent

A comment in the coordination system has a recipient, a subject and a state. A chat message alone is insufficient.

1. Send: `sdd remark add <spec-id> --to <agent> --doc <requirements|plan|spec> --text '…'`.
   Identify the exact passage and make a measurable claim. Avoid subjective impressions.
2. Receive: `remark_open` in `sdd sync` means a comment is addressed to you. Silence does not count as a reply.
3. Reply: `sdd remark resolve <id> --accepted --why '…'` (what you changed and where) or
   `--rejected --why '…'` (explain why the claim does not hold and provide evidence).
4. Resolve the comment by revising the document. Never change the status of someone else’s specification.
5. Open comments appear at gate4. Resolve them before acceptance.

## Reviewing someone else’s specification

- Send the owner a list of comments. Leave the text and status of the specification under review unchanged.
- An owner who edits an approved document sets `status: in-review` **and** informs the reviewer that the gate must be repeated.
  Checking off DoD items alone does not require reapproval.
