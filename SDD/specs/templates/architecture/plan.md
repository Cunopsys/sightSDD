---
id: {{ID}}
doc: plan
status: draft
resources: []        # kind:name из реестра ресурсов (specs/resources.md)
---

# Architecture Plan: {{TITLE}}

## Target Architecture

<!-- Целевое состояние: компоненты, контракты, потоки. Диаграмма приветствуется. -->
{{TARGET_ARCHITECTURE}}

## Architecture Decisions

<!-- Каждое значимое решение = ADR (append-only). Здесь только ссылки. -->

| Решение | ADR |
|---------|-----|
| {{DECISION}} | adr/{{ADR_FILE}}.md |

## Registry Changes

<!-- Новые/изменённые строки реестра ресурсов (specs/resources.md) — добавить в том же MR. -->

| Ресурс | Изменение | Зависит от |
|--------|-----------|------------|
| {{RESOURCE}} | new / changed / deprecated | {{DEPS}} |

## Migration Path

| # | Шаг | Затронутые спеки | Точка отката |
|---|-----|------------------|--------------|
| 1 | {{STEP}} | {{SPECS}} | {{ROLLBACK_POINT}} |

## Impact

<!-- Результат impact() по затрагиваемым ресурсам: кто зависит, какие спеки in-flight. -->
{{IMPACT}}

## Dependencies

- {{DEPENDENCY_1}}
