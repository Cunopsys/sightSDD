---
schema_version: 1
id: {{ID}}
uid: {{UID}}
seq: {{SEQ}}
type: quick
status: draft
origin: none          # или [KPI-NN, PS-NN] | prd/initiatives/<file> | incident:<id>
resources: []        # kind:name из реестра ресурсов (specs/resources.md), или []
owner: {{OWNER}}
created: {{DATE}}
---

# Quick Spec: {{TITLE}}

## GOAL

<!-- Одно предложение: что должно появиться/измениться. -->
{{GOAL}}

## CONTEXT

<!-- Где это живёт: репозиторий/сервис, окружение, существующий код. -->
{{CONTEXT}}

## REQUIREMENTS

- {{REQUIREMENT_1}}
- {{REQUIREMENT_2}}

## CONSTRAINTS

- DO NOT: {{DO_NOT_1}}
- DO NOT: {{DO_NOT_2}}

## ERROR HANDLING

<!-- Невалидный ввод, недоступные зависимости, пустые данные. -->
- {{ERROR_CASE}}: {{BEHAVIOR}}

## DONE (pass/fail критерии)

- [ ] {{DONE_1}}
- [ ] {{DONE_2}}
- [ ] Тесты/линтер проходят; `sdd validate` чист
<!-- Спека правит правила или состояние? Допишите в этот список пункт с условием `check: evidence:mutations`
     (например «Мутации на границах правила — числа в journal»): тогда выжившие без
     `accepted-by <кто>: <причина>` в строке evidence gate4 не пропустит. -->
