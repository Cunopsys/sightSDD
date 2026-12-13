---
schema_version: 1
class: ops
title: Operations / инциденты (ops)
resource_kinds: [system, env, secret, service]
risk_read: auto
risk_draft: auto
risk_branch_code: n/a
risk_side_effect: approval
risk_side_effect_prod: approval
risk_merge: n/a
compensation: required
gates: [gate2, gate3, approval:oncall, gate4]
dod: [ops]
skills: [gate-in-mr, rebase-mr, remark-channel, lease-lost]   # рецепты шагов — SDD/skills/<name>.md
evidence: [journal, command-log]
lease_ttl_s: 600
---

# Профиль класса задач: Operations / инциденты (ops)

> Загружается на Phase 0 (intake) по типу спеки.
> Машинно проверяется (`sdd validate`, координация): `resource_kinds`, `lease_ttl_s`, `dod` (↔ секции DoD).
> Порядок гейтов из `gates` судит код (`sdd approve`, `sdd gates check`): гейт ставится, только когда пройдены
> гейты, стоящие в списке раньше него; `approval:*` код не судит. Риск-политика, `evidence` и текст ниже —
> инструкция агенту.
> Бюджет: ≤ 1 500 токенов.

## Когда применять
Инцидент, плановая операция на живых системах, восстановление. Источник — `origin: incident:<id>` или запрос on-call.

## Риск-классы действий
- Диагностика read-only — автоматически.
- Любой side-effect на prod — только после явного одобрения on-call/владельца системы; каждая команда с выводом — в journal.md.
- Компенсация/откат обязательны для каждого шага runbook.

## Обязательные шаги
1. gate3 — ревью Runbook: `plan.md` ops-спеки утверждается до `approval:oncall`; без gate3 `ready()` её
   задач не предлагает.
2. `claim resource:system:<name>` на время операции — другие сессии видят занятость.
3. Стоп-условия из requirements соблюдаются буквально; при срабатывании — остановка и эскалация.
4. После: постмортем, `fix`-спека для root cause, урок в lessons.

## Типичные ошибки
- Чинить код прямо в ходе инцидента — заводите `fix`-спеку, ops-спека закрывается восстановлением.
