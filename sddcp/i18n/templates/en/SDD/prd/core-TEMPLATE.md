---
id: prd-core
status: draft
owner: {{OWNER}}
created: {{DATE}}
---

# PRD core: {{PRODUCT_NAME}}

> Business context for the project. Changes are infrequent and require `prd/prompts/amend.md` and team review.
> Requirements belong in specifications (`specs/`), which reference this document by ID.
> **ID rule:** IDs are permanent. Never reuse or renumber them.
> Keep obsolete rows and set their status to `deprecated`. The Status column accepts active, open and deprecated.
> The validator rejects other values such as closed and resolved.

## 1. Problem

<!-- Base this on data, metrics and user quotes. Avoid opinions. -->
{{PROBLEM_STATEMENT}}

## 2. Solution (one paragraph)

<!-- Explain WHAT the product does and WHY. Put implementation details in specs/architecture.md. -->
{{SOLUTION_SUMMARY}}

## 3. KPI

<!-- SMART: baseline → target over a time window, with a measurement method. -->

| ID | KPI | Baseline | Target | Window | Measurement | Status |
|----|-----|----------|--------|------|-----------|--------|
| KPI-01 | {{KPI_NAME}} | {{BASELINE}} | {{TARGET}} | {{WINDOW}} | {{METHOD}} | active |

## 4. Personas

| ID | Persona | Who they are | Key need | Status |
|----|---------|---------|---------------------|--------|
| PS-01 | {{PERSONA}} | {{WHO}} | {{NEED}} | active |

**Users outside the target audience:** {{NON_TARGET_USERS}}

## 5. Non-Goals

<!-- What we deliberately leave out to prevent scope creep. -->

| ID | Excluded from scope | Why | Status |
|----|-----------|--------|--------|
| NG-01 | {{NON_GOAL}} | {{REASON}} | active |

## 6. Principles

<!-- Product and architecture principles. Keep technical details in constitution.md. -->

| ID | Principle | Rationale | Status |
|----|---------|-------------|--------|
| AP-01 | {{PRINCIPLE}} | {{RATIONALE}} | active |

## 7. Constraints

| ID | Constraint | Source | Status |
|----|-------------|----------|--------|
| CON-01 | {{CONSTRAINT}} | {{SOURCE}} | active |

## 8. Glossary

| Term | Definition |
|--------|-------------|
| {{TERM}} | {{DEFINITION}} |

## 9. Risks

| ID | Risk | Likelihood | Impact | Mitigation | Status |
|----|------|-------------|---------|-----------|--------|
| RISK-01 | {{RISK}} | H/M/L | H/M/L | {{MITIGATION}} | open |

## 10. Open questions

| ID | Question | Owner | Deadline | Status |
|----|--------|----------|---------|--------|
| OQ-01 | {{QUESTION}} | {{OWNER}} | {{DEADLINE}} | open |

<!-- Answer blocking questions (marked 🔴 in clarify) before approving the core. Keep answered questions,
     set their status to deprecated and append the answer after it, as in “deprecated — answer: …”. -->
