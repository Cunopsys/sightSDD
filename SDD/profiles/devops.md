---
schema_version: 1
class: devops
title: DevOps / инфраструктура (infra)
resource_kinds: [env, pipeline, secret, system, service, db, cmp]
risk_read: auto
risk_draft: auto
risk_branch_code: auto
risk_side_effect: policy
risk_side_effect_prod: approval
risk_merge: approval
compensation: required
gates: [gate2, gate3, approval:change, gate4]
dod: [infra]
skills: [gate-in-mr, rebase-mr, remark-channel, probe-with-mutation, lease-lost]   # рецепты шагов — SDD/skills/<name>.md
evidence: [journal, plan-output, runbook]
lease_ttl_s: 1800
---

# Профиль класса задач: DevOps / инфраструктура (infra)

> Загружается на Phase 0 (intake) по типу спеки.
> Машинно проверяется (`sdd validate`, координация): `resource_kinds`, `lease_ttl_s`, `dod` (↔ секции DoD).
> Порядок гейтов из `gates` судит код (`sdd approve`, `sdd gates check`): гейт ставится, только когда пройдены
> гейты, стоящие в списке раньше него; `approval:*` код не судит. Риск-политика, `evidence` и текст ниже —
> инструкция агенту.
> Бюджет: ≤ 1 500 токенов.

## Когда применять
IaC, пайплайны, окружения, секреты, наблюдаемость. Результат — воспроизводимая инфраструктура и runbook.

## Риск-классы действий
- `plan`/dry-run, чтение состояния — автоматически.
- Применение к non-prod — по политике; к prod — явное одобрение (change approval) и обязательный план отката.
- Секреты: только через менеджер секретов; в спеку — имена, не значения.

## Признаки для intake
Слова «окружение», «деплой», «пайплайн», «алерт», «квота». Если меняется продукт — `dev`; если тушим пожар — `ops`.

## Типичные ошибки
- Отсутствует репетиция отката (DoD infra требует).
- `resources:` без `env:` — политика prod не сработает.
