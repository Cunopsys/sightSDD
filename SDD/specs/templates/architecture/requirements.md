---
schema_version: 1
id: {{ID}}
uid: {{UID}}
seq: {{SEQ}}
type: arch
status: draft
origin: none          # или [KPI-NN, PS-NN] | prd/initiatives/<file> | incident:<id>
owner: {{OWNER}}
created: {{DATE}}
---

# Architecture: {{TITLE}}

## Driver

<!-- Что заставляет менять архитектуру: новый KPI/инициатива, инцидент, долг, масштаб. Ссылка на origin/incident. -->
{{DRIVER}}

## Requirements

<!-- Требования к архитектурному решению (качество, ограничения), не к фиче. -->

| ID | Требование | Приоритет |
|----|-----------|-----------|
| REQ-01 | {{REQUIREMENT}} | P0 |

## Quality Attributes

| ID | Атрибут | Метрика | Целевое значение |
|----|---------|---------|------------------|
| NFR-01 | {{ATTRIBUTE}} | {{METRIC}} | {{TARGET}} |

## Scope of Change

<!-- Какие ресурсы (cmp:/contract:/db:) затрагиваются — итог попадёт в resources: плана. -->
- {{RESOURCE_SCOPE}}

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
