---
schema_version: 1
class: dev
title: Разработка (feat · ai · fix · refactor)
resource_kinds: [cmp, db, contract, service, doc, pipeline]
risk_read: auto
risk_draft: auto
risk_branch_code: auto
risk_side_effect: policy
risk_side_effect_prod: approval
risk_merge: approval
compensation: optional
gates: [gate2, gate3, gate4]
dod: [feat, ai, fix, refactor]
skills: [gate-in-mr, rebase-mr, remark-channel, probe-with-mutation, independent-review, lease-lost]   # рецепты шагов — SDD/skills/<name>.md
evidence: [journal, tests]
lease_ttl_s: 900
---

# Профиль класса задач: Разработка (feat · ai · fix · refactor)

> Загружается на Phase 0 (intake) по типу спеки.
> Машинно проверяется (`sdd validate`, координация): `resource_kinds`, `lease_ttl_s`, `dod` (↔ секции DoD).
> Порядок гейтов из `gates` судит код (`sdd approve`, `sdd gates check`): гейт ставится, только когда пройдены
> гейты, стоящие в списке раньше него; `approval:*` код не судит. Риск-политика, `evidence` и текст ниже —
> инструкция агенту.
> Бюджет: ≤ 1 500 токенов.

## Когда применять
Изменение поведения продукта или кода: фича, багфикс, рефакторинг, AI-функциональность.

## Риск-классы действий
- Чтение, черновики спек, код в своей ветке/worktree — без вопросов.
- Side-effect вне ветки (миграция БД на общем окружении, внешний вызов) — по политике: спросить.
- Merge в main — только человек (MR / gate4).

## Признаки для intake
Есть требования к поведению, тесты как критерий. Если задача про окружения/пайплайны — это `devops`; если про инцидент в проде — `ops`.

## Типичные ошибки
- Незаполненный `resources:` в plan.md — координация и impact не увидят спеку.
- Тихий фикс вне спеки — заводите `fix`-спеку (self-expanding).
- Спека правил/состояния: пункт DONE `evidence:review`, ревьюер ≠ владелец и ≠ гейтующий — чек-лист `SDD/skills/independent-review.md`.
- Спека, чей `resources:` называет ресурс с кодом внутри git-хука или пост-merge пути, несёт пункт DONE с условием `evidence:e2e`: модульный набор сквозной путь не держит. Снимается строкой «e2e не требуется: <причина>» в главном документе — убирать ресурс из `resources:` нельзя, по нему считается след лизы.
