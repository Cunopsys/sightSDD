# Tasks: {{TITLE}}

> Формат строки: `- [ ] T-NN [приоритет] описание → REQ-NN (deps: T-NN | —) (resources: kind:name)`
> Шаги с side_effect_prod выполняются только после явного одобрения (профиль ops).

- [ ] T-01 [P0] Диагностика: read-only проверки по Runbook → REQ-01 (deps: —)
- [ ] T-02 [P0] Получить одобрение на side-effect шаги; зафиксировать в journal.md (deps: T-01)
- [ ] T-03 [P0] Выполнить Runbook с проверкой каждого шага; evidence в journal.md → REQ-01 (deps: T-02)
- [ ] T-04 [P0] Подтвердить восстановление / результат операции (deps: T-03)
- [ ] T-05 [P1] Постмортем и fix-спека при инциденте; урок в memory/lessons.md (deps: T-04)
