---
schema_version: 1
id: {{ID}}
uid: {{UID}}
seq: {{SEQ}}
type: analysis
status: draft
origin: none          # или [KPI-NN, PS-NN] | prd/initiatives/<file> | incident:<id>
owner: {{OWNER}}
created: {{DATE}}
---

# Analysis: {{TITLE}}

## Question

<!-- Один вопрос, на который отвечает анализ. Кому нужен ответ и для какого решения. -->
{{QUESTION}}

## Requirements

| ID | Требование к результату | Приоритет |
|----|------------------------|-----------|
| REQ-01 | {{REQUIREMENT}} | P0 |

## Inputs

<!-- Данные, документы, системы (doc:/data:/system:) — источники анализа. -->

| Источник | Ресурс | Доступ |
|----------|--------|--------|
| {{SOURCE}} | {{RESOURCE}} | {{ACCESS}} |

## Deliverable

<!-- Форма результата: отчёт в specs/<id>/report.md, amend PRD-ядра, закрытие OQ-NN, чартер инициативы. -->
{{DELIVERABLE}}

## Acceptance

- Given {{PRECONDITION}}, when {{ACTION}}, then {{RESULT}}

## Out of Scope

- {{OUT_OF_SCOPE_1}}

## Open Questions

| # | Вопрос | Владелец | Статус |
|---|--------|----------|--------|
| 1 | {{QUESTION_1}} | {{OWNER}} | open |

## DONE (pass/fail критерии)

<!-- Приёмка по критериям самой спеки: `sdd approve gate4` отказывает, пока пункт не отмечен `[x]`.
     Пункт может нести машинное условие вида `check: evidence:e2e | file:<путь> |
     grep:<путь>:<regex> | absent:<путь>:<regex>`, записанное в HTML-комментарии в конце строки
     пункта. -->

- [ ] {{DONE_1}}
- [ ] {{DONE_2}}
- [ ] `sdd validate` чист; артефакты класса по `specs/definition-of-done.md` на месте
