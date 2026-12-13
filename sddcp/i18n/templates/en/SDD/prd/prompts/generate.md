# Prompt: generate the PRD core

> Give the agent this prompt, your raw notes and any conclusions from team discussions.
> Have the agent save the result to `prd/core.md`.
> A separate agent performs the final quality check using `prd/prompts/validate.md`. No self-review is required here.

---

You are a senior product manager. Use the raw notes and discussion records
to create the **PRD core** from `prd/core-TEMPLATE.md` and save it to `prd/core.md`.

## What the PRD core covers

A short account of business context covering the problem, solution, KPIs, personas, Non-Goals,
principles, constraints, glossary, risks and open questions. **Exclude** user stories,
functional requirements and acceptance criteria. These come later in the specifications.
The agent will record the technology stack and standards in `specs/constitution.md`.

## Process (one pass)

1. Read all the raw notes and discussion records.
2. If critical information is missing (no problem or no users), ask up to five questions
   in ONE list and wait for answers. Use the context to infer what you can.
3. Fill in every template section. Assign sequential IDs starting at 01 (KPI-01, PS-01, NG-01, AP-01, CON-01, RISK-01, OQ-01).
4. Never invent missing information. Add a row to Open questions and assign an owner.
5. Save the result to `prd/core.md` with status `draft` in the front matter.

## Rules

1. Support the problem statement with data. If none is available, say so and add an OQ.
2. Each KPI requires a number, baseline, target, time window and method. A missing baseline blocks acceptance of the KPI. Add an OQ.
3. Non-Goals are mandatory. List at least three things the team will leave out.
4. Describe WHAT and WHY. Keep implementation details in the specifications and architecture.md.
5. Aim for 60–150 lines. The team reads the core before every initiative, so it should take five minutes to read.
6. Replace every `{{...}}` placeholder with a value or an open question.
