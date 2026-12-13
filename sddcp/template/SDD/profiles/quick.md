---
schema_version: 1
class: quick
title: Быстрая задача (quick)
resource_kinds: [cmp, db, doc, pipeline, env, service]
risk_read: auto
risk_draft: auto
risk_branch_code: auto
risk_side_effect: policy
risk_side_effect_prod: approval
risk_merge: approval
compensation: optional
gates: [gate2, gate4]     # gate2 — спека, gate4 — приёмка результата; gate3 нет
dod: [quick]
skills: [gate-in-mr, rebase-mr, remark-channel, probe-with-mutation, independent-review, lease-lost]   # рецепты шагов — SDD/skills/<name>.md
evidence: [journal]
lease_ttl_s: 600
---

# Профиль класса задач: Быстрая задача (quick)

> Загружается на Phase 0 (intake) по типу спеки.
> Машинно проверяется (`sdd validate`, координация): `resource_kinds`, `lease_ttl_s`, `dod` (↔ секции DoD).
> Порядок гейтов из `gates` судит код (`sdd approve`, `sdd gates check`): гейт ставится, только когда пройдены
> гейты, стоящие в списке раньше него; `approval:*` код не судит. Риск-политика, `evidence` и текст ниже —
> инструкция агенту.
> Бюджет: ≤ 1 500 токенов.

## Когда применять
Помещается на одну страницу, без архитектурных решений и новых зависимостей: скрипт, конфиг, мелкая правка.

## Риск-классы действий
Наследует класс, к которому относится задача по содержанию (код → dev, окружение → devops). Если нужен prod side-effect — это не quick.

## Типичные ошибки
- Quick, разросшийся до трёх файлов и ADR — переводите в standard-спеку.
- Спека правил/состояния: пункт DONE `evidence:review`, ревьюер ≠ владелец и ≠ гейтующий — чек-лист `SDD/skills/independent-review.md`.
