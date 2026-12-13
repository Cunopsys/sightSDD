---
id: {{ID}}
doc: plan
status: draft
resources: []        # kind:name из реестра ресурсов (specs/resources.md)
---

# Infra Plan: {{TITLE}}

## Approach

<!-- IaC-инструмент, стратегия (canary / blue-green / in-place). Значимый выбор → ADR. -->
{{APPROACH}}

## Migration Steps

<!-- Каждый шаг: действие + проверка + точка отката. -->

| # | Действие | Проверка | Откат |
|---|----------|----------|-------|
| 1 | {{ACTION}} | {{CHECK}} | {{ROLLBACK_POINT}} |

## Rollback Plan

- Триггер: {{ROLLBACK_TRIGGER}}
- Полный откат: {{ROLLBACK_FULL}}
- Проверка после отката: {{ROLLBACK_VERIFY}}

## Observability

| Метрика | Порог алерта | Дашборд |
|---------|--------------|---------|
| {{METRIC}} | {{THRESHOLD}} | {{DASHBOARD}} |

## Runbook

<!-- Операционные действия для дежурных: как перезапустить, где логи, кого будить. -->
{{RUNBOOK}}
