# Tasks: {{TITLE}}

> Формат строки: `- [ ] T-NN [приоритет] описание → REQ-NN (deps: T-NN | —) (resources: kind:name)`

- [ ] T-01 [P0] Собрать входные данные по Inputs → REQ-01 (deps: —)
- [ ] T-02 [P0] Проверить гипотезы по plan.md → REQ-01 (deps: T-01)
- [ ] T-03 [P0] Написать report.md: ответ, доказательства, рекомендации (deps: T-02)
- [ ] T-04 [P1] Оформить следствия: amend ядра / чартер / дочерние спеки / закрыть OQ (deps: T-03)
- [ ] T-05 [P1] Урок в memory/lessons.md (deps: T-04)
