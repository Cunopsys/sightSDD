---
schema_version: 1
id: {{ID}}
uid: {{UID}}
seq: {{SEQ}}
type: feat
status: draft
origin: none          # или [KPI-NN, PS-NN] | prd/initiatives/<file> | incident:<id>
owner: {{OWNER}}
created: {{DATE}}
---

# Requirements: {{TITLE}}

## Problem

<!-- Почему делаем. 2–4 предложения; бизнес-контекст — ссылкой на origin, не копией. -->
{{PROBLEM}}

## User Stories

### US-1: {{US_TITLE}} [P0]

**As a** {{ROLE}}, **I want** {{CAPABILITY}}, **so that** {{BENEFIT}}

**Acceptance Criteria:**
- Given {{PRECONDITION}}, when {{ACTION}}, then {{RESULT}}
- Given {{ERROR_PRECONDITION}}, when {{ACTION}}, then {{ERROR_RESULT}}

## Functional Requirements

<!-- REQ-ID локальны для спеки; извне ссылаться как {{ID}}#REQ-01. Не перенумеровывать. -->

| ID | Требование | Приоритет | US |
|----|-----------|-----------|-----|
| REQ-01 | {{REQUIREMENT}} | P0 | US-1 |

## Non-Functional Requirements

<!-- Только числа: «< 200ms p95», не «быстро». -->

| ID | Категория | Метрика | Целевое значение |
|----|-----------|---------|------------------|
| NFR-01 | Performance | {{METRIC}} | {{TARGET}} |

## Edge Cases

| Сценарий | Ожидаемое поведение | Приоритет |
|----------|--------------------|-----------|
| {{EDGE_CASE}} | {{BEHAVIOR}} | P0/P1/P2 |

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
