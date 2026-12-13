---
id: {{ID}}
doc: plan
status: draft
resources: []        # kind:name из реестра ресурсов (specs/resources.md)
---

# Fix Plan: {{TITLE}}

## Fix Strategy

<!-- Как чиним root cause (не симптом). Если правится симптом — почему, и спека refactor на настоящую причину. -->
{{STRATEGY}}

## Changes

| Файл/модуль | Изменение |
|-------------|-----------|
| {{FILE}} | {{CHANGE}} |

## Testing

- Регрессионный тест: {{REGRESSION_TEST}}
- Существующие тесты вокруг изменения: {{EXISTING_TESTS}}

## Rollback

<!-- Для hotfix в production. Иначе: "Not required: <почему>". -->
{{ROLLBACK}}
