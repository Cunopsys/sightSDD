---
schema_version: 1
class: analysis
title: Анализ / исследование (analysis)
resource_kinds: [doc, data, system, contract]
risk_read: auto
risk_draft: auto
risk_branch_code: auto
risk_side_effect: policy
risk_side_effect_prod: approval
risk_merge: approval
compensation: optional
gates: [gate2, gate3, gate4]
dod: [analysis]
skills: [gate-in-mr, rebase-mr, remark-channel, probe-with-mutation, lease-lost]   # рецепты шагов — SDD/skills/<name>.md
evidence: [report]
lease_ttl_s: 3600
---

# Профиль класса задач: Анализ / исследование (analysis)

> Загружается на Phase 0 (intake) по типу спеки.
> Машинно проверяется (`sdd validate`, координация): `resource_kinds`, `lease_ttl_s`, `dod` (↔ секции DoD).
> Порядок гейтов из `gates` судит код (`sdd approve`, `sdd gates check`): гейт ставится, только когда пройдены
> гейты, стоящие в списке раньше него; `approval:*` код не судит. Риск-политика, `evidence` и текст ниже —
> инструкция агенту.
> Бюджет: ≤ 1 500 токенов.

## Когда применять
Нужен ответ на вопрос до решения: исследование рынка/технологии, разбор данных, уточнение PRD, чартер инициативы.

## Риск-классы действий
- Чтение документов и данных — автоматически, с учётом ограничений доступа/PII из плана.
- Запросы к продовым данным — по политике (read-only, маскирование).
- Изменения ядра PRD — только через `prd/prompts/amend.md` + ревью владельца продукта.

## Результат
`specs/<id>/report.md` (ответ, доказательства, рекомендации) + следствия: amend ядра, чартер, дочерние спеки, закрытые OQ.

## Типичные ошибки
- Отчёт без критерия достаточности — анализ не заканчивается.
- Выводы без источников — не проходят gate4.
