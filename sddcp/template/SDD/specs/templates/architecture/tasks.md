# Tasks: {{TITLE}}

> Формат строки: `- [ ] T-NN [приоритет] описание → REQ-NN (deps: T-NN | —) (resources: kind:name)`

- [ ] T-01 [P0] ADR по ключевым решениям из plan.md → REQ-01 (deps: —)
- [ ] T-02 [P0] Обновить реестр ресурсов `specs/resources.md` и `specs/architecture.md` → REQ-01 (deps: T-01)
- [ ] T-03 [P0] Прогнать impact() по затронутым ресурсам, уведомить владельцев in-flight спек (emit decision) (deps: T-02)
- [ ] T-04 [P1] Породить дочерние спеки (dev/devops) по Migration Path (deps: T-03)
- [ ] T-05 [P1] Урок в memory/lessons.md; ingest графа (deps: T-04)
