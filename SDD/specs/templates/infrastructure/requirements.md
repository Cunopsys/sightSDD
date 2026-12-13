---
schema_version: 1
id: {{ID}}
uid: {{UID}}
seq: {{SEQ}}
type: infra
status: draft
origin: none          # или [KPI-NN, PS-NN] | prd/initiatives/<file> | incident:<id>
owner: {{OWNER}}
created: {{DATE}}
---

# Infrastructure: {{TITLE}}

## Goal

<!-- Что меняем в инфраструктуре и зачем. -->
{{GOAL}}

## Requirements

| ID | Требование | Приоритет |
|----|-----------|-----------|
| REQ-01 | {{REQUIREMENT}} | P0 |

## SLO / SLA

| Показатель | Текущее | Целевое |
|-----------|---------|---------|
| {{SLO_METRIC}} | {{CURRENT}} | {{TARGET}} |

## Affected Systems

| Система | Как затронута | Downtime? |
|---------|---------------|-----------|
| {{SYSTEM}} | {{IMPACT}} | yes/no ({{WINDOW}}) |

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
