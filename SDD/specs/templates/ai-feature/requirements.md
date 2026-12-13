---
schema_version: 1
id: {{ID}}
uid: {{UID}}
seq: {{SEQ}}
type: ai
status: draft
origin: none          # или [KPI-NN, PS-NN] | prd/initiatives/<file> | incident:<id>
owner: {{OWNER}}
created: {{DATE}}
---

# Requirements: {{TITLE}} (AI feature)

## Problem

{{PROBLEM}}

## User Stories

### US-1: {{US_TITLE}} [P0]

**As a** {{ROLE}}, **I want** {{CAPABILITY}}, **so that** {{BENEFIT}}

**Acceptance Criteria:**
- Given {{PRECONDITION}}, when {{ACTION}}, then {{RESULT}}
- Given модель недоступна, when {{ACTION}}, then {{FALLBACK_RESULT}}

## Functional Requirements

| ID | Требование | Приоритет | US |
|----|-----------|-----------|-----|
| REQ-01 | {{REQUIREMENT}} | P0 | US-1 |

## AI Quality Requirements

<!-- Что считается «достаточно хорошим» ответом модели — числами. -->

| ID | Метрика качества | Как измеряем | Порог |
|----|------------------|--------------|-------|
| AIQ-01 | {{QUALITY_METRIC}} | {{EVAL_METHOD}} | {{THRESHOLD}} |
| AIQ-02 | Hallucination rate | {{EVAL_METHOD}} | ≤ {{THRESHOLD}} |

## Non-Functional Requirements

| ID | Категория | Метрика | Целевое значение |
|----|-----------|---------|------------------|
| NFR-01 | Latency | {{METRIC}} | {{TARGET}} |
| NFR-02 | Cost | стоимость / 1000 запросов | ≤ {{COST_TARGET}} |

## Edge Cases

| Сценарий | Ожидаемое поведение | Приоритет |
|----------|--------------------|-----------|
| Модель вернула невалидный/пустой ответ | {{BEHAVIOR}} | P0 |
| Вход превышает контекст | {{BEHAVIOR}} | P1 |
| Prompt injection во входных данных | {{BEHAVIOR}} | P0 |

## Out of Scope

- {{OUT_OF_SCOPE_1}}

## Open Questions

| # | Вопрос | Владелец | Статус |
|---|--------|----------|--------|
| 1 | {{QUESTION}} | {{OWNER}} | open |

## DONE (pass/fail критерии)

<!-- Приёмка по критериям самой спеки: `sdd approve gate4` отказывает, пока пункт не отмечен `[x]`.
     Пункт может нести машинное условие вида `check: evidence:e2e | file:<путь> |
     grep:<путь>:<regex> | absent:<путь>:<regex>`, записанное в HTML-комментарии в конце строки
     пункта. -->

- [ ] {{DONE_1}}
- [ ] {{DONE_2}}
- [ ] `sdd validate` чист; артефакты класса по `specs/definition-of-done.md` на месте
