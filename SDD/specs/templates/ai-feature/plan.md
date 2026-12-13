---
id: {{ID}}
doc: plan
status: draft
resources: []        # kind:name из реестра ресурсов (specs/resources.md)
---

# Plan: {{TITLE}} (AI feature)

## Approach

{{APPROACH}}

## Model Selection

<!-- Выбор модели = архитектурное решение → ADR со сравнением вариантов. -->

| Параметр | Значение |
|----------|----------|
| Модель (основная) | {{MODEL}} ({{HOSTING}}: API / self-hosted) |
| Модель (fallback) | {{FALLBACK_MODEL}} или деградация до {{DEGRADED_MODE}} |
| Контекст / лимиты | {{CONTEXT_BUDGET}} |
| ADR | adr/{{YYYYMMDD}}-model-selection.md |

## Prompt Strategy

- Структура промпта: {{PROMPT_STRUCTURE}}
- Промпты хранятся: {{PROMPT_LOCATION}} (версионируются вместе с кодом)
- Парсинг ответа: {{OUTPUT_FORMAT}} (structured output / JSON schema / текст)

## Evaluation

<!-- Без eval AI-фича не считается done (DoD профиль ai). -->

- Eval-набор: {{DATASET}} ({{SIZE}} примеров; где лежит: {{DATASET_LOCATION}})
- Метрики: соответствуют критериям качества (AIQ) из requirements
- Запуск: {{EVAL_COMMAND}}
- Baseline для сравнения: {{BASELINE}}

## Data & Privacy

- Что уходит в модель: {{DATA_SENT}}
- PII: {{PII_HANDLING}}

## Testing Strategy

- Unit: парсинг ответов, fallback-логика (с записанными ответами модели, без сети)
- Integration: {{INTEGRATION_SCOPE}}
- Eval: прогон набора на каждое изменение промпта/модели

## Rollback

- Триггер: {{ROLLBACK_TRIGGER}} (например, AIQ-01 ниже порога / стоимость выше бюджета)
- Шаги: {{ROLLBACK_STEPS}} (feature flag → деградированный режим)

## Observability

| Метрика | Тип | Порог алерта |
|---------|-----|--------------|
| latency p95 вызова модели | histogram | {{THRESHOLD}} |
| доля fallback-ответов | gauge | {{THRESHOLD}} |
| стоимость / час | counter | {{THRESHOLD}} |

## Dependencies

- {{DEPENDENCY_1}}
