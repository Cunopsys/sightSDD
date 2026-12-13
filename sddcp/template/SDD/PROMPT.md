# First Prompt / Первый запрос

English / Русский · `../README.md` · [Инструкции / Instructions](AGENTS.md)

Запустите агента из корня проекта и передайте ему запрос на одном из двух языков.

## Русский

> Сначала прочитай AGENTS.md и SDD/AGENTS.md. Выполни шаги начала сеанса.
>
> Если у SDD/specs/constitution.md статус draft и есть SDD/prd/core.md
> или описание проекта ниже, выполни этап 1 и остановись на GATE 1.
>
> Если есть спецификация со статусом approved и незавершёнными задачами,
> вызови ready(spec_id=...) и займи первую доступную задачу через claim.
> Не бери задачи, которые уже заняты.
>
> Для нового запроса начни с этапа 0. Определи масштаб работы
> (quick, стандартная спецификация или инициатива) и следуй AGENTS.md.
>
> Описание нового проекта (необязательно)
> <назначение, пользователи, основные возможности, ограничения и технологии>

## English

Start your agent in the project root and send it the following prompt.

```
Read AGENTS.md and SDD/AGENTS.md first.
Then follow its Session Startup Sequence.

If SDD/specs/constitution.md still has status draft and SDD/prd/core.md exists
(or a project description is given below) — run Phase 1 (Project Init)
and STOP at GATE 1.

If there is an active spec (status approved, unfinished tasks) —
call ready(spec_id=...) and claim the first candidate; never take a task
another holder has claimed.

If I give you a new task — start from Phase 0 (Intake): classify it
as quick / standard / initiative and proceed per AGENTS.md.

---

PROJECT DESCRIPTION (optional, for new projects):

<product purpose, users, key features, constraints and technology stack>
```
