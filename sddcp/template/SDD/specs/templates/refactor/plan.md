---
id: {{ID}}
doc: plan
status: draft
resources: []        # kind:name из реестра ресурсов (specs/resources.md)
---

# Refactor Plan: {{TITLE}}

## Strategy

<!-- Strangler Fig (поэтапно, рядом со старым) vs Big Bang (разом). Выбор + обоснование; значимое → ADR. -->
{{STRATEGY}}

## Steps

<!-- Каждый шаг оставляет систему в рабочем состоянии (тесты зелёные). -->
1. {{STEP_1}}
2. {{STEP_2}}

## Testing

- Существующие тесты: проходят без изменений ожиданий после каждого шага
- Benchmark после: сравнить с baseline из requirements (деградация = блокер)

## Rollback

Каждый шаг — атомарный и обратимый; откат = возврат к предыдущему шагу.
