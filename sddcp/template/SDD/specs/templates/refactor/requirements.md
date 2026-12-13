---
schema_version: 1
id: {{ID}}
uid: {{UID}}
seq: {{SEQ}}
type: refactor
status: draft
origin: none          # или [KPI-NN, PS-NN] | prd/initiatives/<file> | incident:<id>
owner: {{OWNER}}
created: {{DATE}}
---

# Refactor: {{TITLE}}

## Current State

<!-- Что не так: code smells, техдолг, метрики (сложность, время сборки, дублирование). -->
{{CURRENT_STATE}}

## Target State

{{TARGET_STATE}}

## Invariants (что НЕ меняется)

<!-- Рефакторинг = поведение неизменно. Нарушение любого пункта = это не рефакторинг, а feature. -->
- Публичный API не меняется
- Внешнее поведение не меняется (существующие тесты проходят без правки ожиданий)
- {{INVARIANT_3}}

## Requirements

| ID | Требование | Приоритет |
|----|-----------|-----------|
| REQ-01 | {{REQUIREMENT}} | P0 |

## Safety Net

<!-- Чем защищаемся до начала: покрытие текущего поведения тестами. -->
- Покрытие затронутого кода до старта: {{COVERAGE_BEFORE}}% (если мало — сначала дописать тесты)
- Benchmark до: {{BENCHMARK_BASELINE}}

## Out of Scope

- {{OUT_OF_SCOPE_1}}

## DONE (pass/fail критерии)

<!-- Приёмка по критериям самой спеки: `sdd approve gate4` отказывает, пока пункт не отмечен `[x]`.
     Пункт может нести машинное условие вида `check: evidence:e2e | file:<путь> |
     grep:<путь>:<regex> | absent:<путь>:<regex>`, записанное в HTML-комментарии в конце строки
     пункта. -->

- [ ] {{DONE_1}}
- [ ] {{DONE_2}}
- [ ] `sdd validate` чист; артефакты класса по `specs/definition-of-done.md` на месте
