---
schema_version: 1
id: {{ID}}
uid: {{UID}}
seq: {{SEQ}}
type: ops
status: draft
origin: incident:{{INCIDENT}}   # id инцидента/тикета; для плановой операции — none
owner: {{OWNER}}
created: {{DATE}}
---

# Operations: {{TITLE}}

## Trigger

<!-- Инцидент (origin: incident:<id>), плановая операция, запрос on-call. Severity. -->
{{TRIGGER}}

## Requirements

| ID | Требование | Приоритет |
|----|-----------|-----------|
| REQ-01 | {{REQUIREMENT}} | P0 |

## Affected Systems

<!-- system:/env: — попадут в resources: плана; prod = риск-класс side_effect_prod. -->

| Система | Окружение | Как затронута |
|---------|-----------|---------------|
| {{SYSTEM}} | {{ENV}} | {{IMPACT}} |

## Blast Radius & Safety

- Максимально допустимое воздействие: {{BLAST_RADIUS}}
- Стоп-условия (когда прекращаем): {{STOP_CONDITIONS}}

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
