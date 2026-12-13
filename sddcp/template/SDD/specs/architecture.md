---
id: architecture
status: draft
owner: {{OWNER}}
---

# System Architecture

> Высокоуровневая архитектура. Заполняется агентом на Phase 1, одобряется на GATE 1
> вместе с constitution. Значимые решения — через ADR (`adr/`).

## System Overview

{{SYSTEM_DESCRIPTION}}

## Resources

Реестр ресурсов — отдельный документ [`specs/resources.md`](resources.md) со своим гейтом `registry`:
правка строки не требует пере-approve GATE 1. Как ставится этот гейт в вашем режиме — навык
[`SDD/skills/gate-in-mr.md`](../skills/gate-in-mr.md). Команда зависит от режима гейтов.

## Data

<!-- Основные сущности и хранилища. Детальные модели данных — в plan.md спеков. -->

{{DATA_OVERVIEW}}

## External Integrations

| Система | Протокол | Направление | Назначение |
|---------|----------|-------------|------------|
| {{SYSTEM}} | {{PROTOCOL}} | In/Out/Both | {{PURPOSE}} |

## Observability

<!-- Общий стек наблюдаемости. Метрики конкретных фич — в plan.md их спеков. -->
- Logging: {{LOGGING_STACK}}
- Metrics: {{METRICS_STACK}}
- Tracing: {{TRACING_STACK}}

## File Tree

```
{{FILE_TREE}}
```
