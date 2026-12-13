---
schema_version: 1
id: {{ID}}
uid: {{UID}}
seq: {{SEQ}}
type: fix
status: draft
origin: none          # или [KPI-NN, PS-NN] | prd/initiatives/<file> | incident:<id>
owner: {{OWNER}}
created: {{DATE}}
---

# Bugfix: {{TITLE}}

## Observed Behavior

<!-- Что происходит. Логи, скриншоты, номера инцидентов. -->
{{OBSERVED}}

## Expected Behavior

{{EXPECTED}}

## Reproduction Steps

1. {{STEP_1}}
2. {{STEP_2}}

**Воспроизводимость:** always / intermittent ({{FREQUENCY}})
**Затронутые версии/окружения:** {{AFFECTED}}

## Root Cause

<!-- Заполняется после диагностики, ДО фикса. Фикс без root cause не одобряется. -->
{{ROOT_CAUSE}}

## Fix Requirements

| ID | Требование | Приоритет |
|----|-----------|-----------|
| REQ-01 | {{FIX_REQUIREMENT}} | P0 |
| REQ-02 | Регрессионный тест: воспроизводит баг, проходит после фикса | P0 |

## Blast Radius

<!-- Что ещё может задеть фикс. -->
- {{AFFECTED_AREA}}

## Regression Prevention

<!-- Почему баг не был пойман раньше и что меняем (тест, линт-правило, проверка). -->
{{PREVENTION}}

## DONE (pass/fail критерии)

<!-- Приёмка по критериям самой спеки: `sdd approve gate4` отказывает, пока пункт не отмечен `[x]`.
     Пункт может нести машинное условие вида `check: evidence:e2e | file:<путь> |
     grep:<путь>:<regex> | absent:<путь>:<regex>`, записанное в HTML-комментарии в конце строки
     пункта. -->

- [ ] {{DONE_1}}
- [ ] {{DONE_2}}
- [ ] `sdd validate` чист; артефакты класса по `specs/definition-of-done.md` на месте
