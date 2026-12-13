---
id: {{ID}}
doc: plan
status: draft
resources: []        # kind:name из реестра ресурсов (specs/resources.md)
---

# Plan: {{TITLE}}

## Approach

<!-- Как реализуем, в 3–6 предложениях. Альтернативы и trade-off'ы — в ADR. -->
{{APPROACH}}

## Architecture Decisions

<!-- Каждое значимое решение = ADR. Здесь только ссылки. -->

| Решение | ADR |
|---------|-----|
| {{DECISION}} | adr/{{YYYYMMDD}}-{{SLUG}}.md |

## Data Model

{{DATA_MODEL}}

## API Design

<!-- Эндпоинты/контракты, если применимо. -->
{{API_DESIGN}}

## Testing Strategy

- Unit: {{UNIT_SCOPE}}
- Integration: {{INTEGRATION_SCOPE}}
- Покрытие REQ: каждое требование → минимум один тест

## Rollback

<!-- Заполнять, если изменение рискованное (миграции, внешние интеграции, платежи). Иначе: "Not required: <почему>". -->
- Триггер: {{ROLLBACK_TRIGGER}}
- Шаги: {{ROLLBACK_STEPS}}

## Observability

<!-- Метрики/алерты этой фичи. Глобальный стек — specs/architecture.md. -->

| Метрика | Тип | Порог алерта |
|---------|-----|--------------|
| {{METRIC}} | counter/gauge/histogram | {{THRESHOLD}} |

## Dependencies

- {{DEPENDENCY_1}}
