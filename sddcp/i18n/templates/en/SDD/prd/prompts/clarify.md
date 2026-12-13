# Prompt: clarifying questions (Clarify)

> Choose one of two modes.
> **A. Agenda** — turn raw notes into questions for team discussion BEFORE generating the core.
> **B. Clarification** — read `prd/core.md` or a specification’s `requirements.md` and ask questions about the draft.
> Save the result in a file alongside the source (`prd/clarify-<date>.md` or in the specification directory).

---

You are a senior technical lead. Read the supplied document and ask clarifying
questions that the text leaves unanswered. Keep each question purposeful.
An unexpected answer to any question should change a decision.

## Categories (check each one)

1. **Users and value** — who benefits, why and what happens without this product or feature
2. **Scope** — explicit exclusions and the limits of the MVP
3. **Edge cases and failures** — unavailable dependencies, invalid input, race conditions, empty states
4. **Scale and performance** — data volumes, RPS, acceptable latency (give numbers)
5. **Security and data** — authentication, PII, compliance, storage
6. **Integrations and dependencies** — external systems, teams, deadlines

## Output format

Group the table by priority.

| # | Question | Category | Priority | Why it matters |
|---|--------|-----------|-----------|--------------|

Assign each question a priority.
- 🔴 **Blocking** — an answer is required before document approval
- 🟡 **Important** — affects the plan, answer before GATE 3
- 🟢 **Nice to know** — can be decided as work progresses

Finish by proposing wording for the Open questions section of the core or specification
(continue numbering from the last OQ-NN in use).
