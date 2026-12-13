---
id: {{ID}}
doc: plan
status: draft
resources: []        # kind:name из реестра ресурсов (specs/resources.md)
---

# Ops Plan: {{TITLE}}

## Runbook

<!-- Каждый шаг: действие + проверка + риск-класс (read/side_effect/side_effect_prod) + компенсация. -->

| # | Действие | Проверка | Риск-класс | Компенсация / откат |
|---|----------|----------|------------|---------------------|
| 1 | {{ACTION}} | {{CHECK}} | read | — |
| 2 | {{ACTION_2}} | {{CHECK_2}} | side_effect_prod | {{COMPENSATION}} |

## Approvals

<!-- Кто одобряет шаги с side_effect_prod (профиль ops: approval:oncall). -->
- {{APPROVER}}

## Evidence

<!-- Что обязано попасть в journal.md: команды, вывод, время, кто одобрил. -->
- {{EVIDENCE_1}}

## Communication

- Кого уведомить до/после: {{STAKEHOLDERS}}

## Post-Actions

<!-- Постмортем, fix-спека, lesson. -->
- {{POST_ACTION}}
