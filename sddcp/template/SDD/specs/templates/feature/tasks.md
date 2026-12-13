# Tasks: {{TITLE}}

> tasks.md заполняется из plan.md до gate3 (Phase 3 в SDD/AGENTS.md). Формат строки:
> `- [ ] T-NN [приоритет] описание → REQ-NN (deps: T-NN | —) (resources: kind:name)`
> `(resources: …)` — необязательное сужение ресурсов спеки для этой задачи (координация и impact).
> Один список — никаких дублирующих сводных таблиц. `[P]` = можно параллельно.

## Phase A: Foundation

- [ ] T-01 [P0] {{TASK}} → REQ-01 (deps: —)
- [ ] T-02 [P0] {{TASK}} → REQ-01 (deps: —) [P]

## Phase B: Core

- [ ] T-03 [P0] {{TASK}} → REQ-02 (deps: —)

## Phase C: Hardening

- [ ] T-04 [P1] Негативные сценарии и edge cases из requirements → {{REQ}} (deps: —)
- [ ] T-05 [P1] Прогон DoD-профиля типа спеки (deps: —)
