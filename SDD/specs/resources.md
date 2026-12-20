---
id: resources
status: in-review
owner: {{OWNER}}
---

# Реестр ресурсов

> НЕЙТРАЛЬНОЕ ЗАПОЛНЕНИЕ. Строки описывают ПРОДУКТ — раскладку `sddcp/` и назначение
> модулей, — а колонка «Владелец» заполнена образцом `your-login`: кто владеет строкой, знает
> только ваша команда. Замените образцы своими именами.
>
> ДВА РАЗНЫХ ПОЛЯ, не путайте. Владелец ДОКУМЕНТА — это `owner:` в шапке выше, и там стоит не
> образец, а ШАБЛОН. Заполните его СВОИМ логином РУКАМИ: `sdd init --owner` подставляет значение
> только в те файлы, которые создаёт сам из пакетного шаблона в НОВОМ каталоге, — существующий
> документ он пропускает, а `--overwrite` заменил бы его шаблонной версией целиком, вместе с этим
> заполнением. Так сделано не из вкуса: о шаблоне домашний ответчик `is_unfilled`
> говорит «поле не заполнено», поэтому до вашей правки владельца у документа НЕТ — правило «владелец
> не гейтит сам себя» работает против автора первого коммита, а `sdd validate` отдельно предупреждает.
> Про образец вида `your-…` тот же ответчик говорит «заполнено»: он выдал бы владельцем
> несуществующего человека, с которым не совпадёт никто, и защита молчала бы у каждого перенявшего
> этот реестр. Колонка ниже — «кто владеет РЕСУРСОМ»: её читают графовый слой и предупреждение
> `registry_owner_warnings` («строку правит не её владелец» — у вас оно сработает на каждой правке,
> пока в колонке стоят образцы); координация реестр грузит, но берёт из него только зависимости.
>
> Источник ID для `resources:` в спеках, графа (`impact`/`why`) и координации (`claim`, `ready`).
> Свой гейт `registry` — правка строки не трогает GATE 1; как его ставить в вашем режиме, говорит
> навык [`SDD/skills/gate-in-mr.md`](../skills/gate-in-mr.md).
> Файл слит построчно (`merge=union`); дубли `kind:name` и дублирующиеся ключи front matter — ошибка
> `sdd validate`.
>
> ID = `kind:name`, kind ∈ cmp|db|env|pipeline|secret|system|doc|data|contract|service.
> ID стабильны навсегда, не переиспользуются; удалённый ресурс — статус `deprecated`, строка остаётся.
> «Зависит от» — ID через запятую или «—».
>
> ПОЧЕМУ ЭТОТ ФАЙЛ НЕ ПУСТОЙ. `impact` и `footprint` видят модуль `sddcp/` только через строку реестра:
> модуль без строки для них невидим, и координация не защитит его от параллельной правки. Поэтому
> КАЖДЫЙ модуль `sddcp/` назван строкой; пустой нейтральный реестр оставил бы без защиты их все.

| ID | Ресурс | Ответственность | Зависит от | Владелец | Статус |
|----|--------|-----------------|------------|----------|--------|
| cmp:i18n | sddcp/i18n/__init__.py + en.py + mcp.py | выбор текста, именованные подстановки и английские сообщения, включая описания MCP, без зависимости от конфигурации | — | your-login | active |
| cmp:core-common | sddcp/core/common.py | модель процесса: пути, конфиг, парсеры frontmatter/таблиц/задач, реестр ресурсов, индексы | cmp:i18n | your-login | active |
| cmp:core-trace | sddcp/core/trace.py + trace_events.py | Отчёт о связях требований, задач и проверок в выбранной ревизии, чтение событий по запросу | cmp:core-common, cmp:coord-service, cmp:i18n | your-login | active |
| cmp:core-validate | sddcp/core/validate.py | проверки процесса (`sdd validate`) | cmp:core-common, cmp:core-prereq, cmp:i18n | your-login | active |
| cmp:core-newspec | sddcp/core/newspec.py | создание спеки (`sdd new`), резерв slug/seq через координацию | cmp:core-common, cmp:core-template, cmp:i18n | your-login | active |
| cmp:core-hooks | sddcp/core/hooks.py + githooks/ | git-хуки и CI-проверка коммитов | cmp:core-common, cmp:core-validate, cmp:core-prereq, cmp:i18n | your-login | active |
| cmp:core-prereq | sddcp/core/prereq.py | предпосылки запуска: проверка `core.hooksPath` — один ответчик для хуков, `validate` и `init` | cmp:core-common, cmp:i18n | your-login | active |
| cmp:core-gates | sddcp/core/gates.py | гейты в режиме mr по истории git (`sdd gates check/emit`) | cmp:core-common, cmp:core-hooks, cmp:i18n | your-login | active |
| cmp:core-init | sddcp/core/init.py | `sdd init` — проект из шаблона | cmp:core-common, cmp:core-template, cmp:core-prereq, cmp:i18n | your-login | active |
| cmp:core-template | sddcp/core/template.py + sddcp/template/ + sddcp/i18n/templates/ | шаблон нового проекта, `sdd template sync/check` | cmp:core-common, cmp:i18n | your-login | active |
| cmp:cli | sddcp/cli.py + __main__.py + tests.py + testrun.py | точка входа `sdd`, регистрация подкоманд, `sdd test …` | cmp:core-common, cmp:core-trace, cmp:i18n | your-login | active |
| cmp:core-adr | sddcp/core/adr.py | ADR-операции: `sdd adr amend` (датированные «Уточнения» + событие decision), проверка неизменяемости Decision (`adr_change_violations`) | cmp:core-common, cmp:i18n | your-login | active |
| cmp:core-taskcmd | sddcp/core/taskcmd.py | команды интегратора: `sdd task done` (отметка [x] по сверке `Lease:`), `sdd integrate <branch>` | cmp:core-common, cmp:i18n | your-login | active |
| cmp:mcp-config | .mcp.json (root + шаблон) + sddcp/mcp.py | регистрация и запуск MCP-серверов (sdd-graph/sdd-coord): .mcp.json и диспетчер sddcp/mcp.py | cmp:graph-mcp, cmp:coord-mcp, cmp:i18n | your-login | active |
| cmp:core-approve | sddcp/core/approve.py | фиксация гейтов (`sdd approve`), событие spec_status | cmp:core-common, cmp:graph-ingest, cmp:i18n | your-login | active |
| cmp:sdd-templates | SDD/specs/templates + profiles | шаблоны спек и профили классов задач | cmp:core-common | your-login | active |
| cmp:graph-ingest | sddcp/graph/ingest.py + snapshot.py + cli.py | детерминированный парсинг SDD → граф; snapshot | cmp:core-common, cmp:i18n | your-login | active |
| cmp:graph-mcp | sddcp/graph/mcp.py | read-only MCP-тулы знаний (`sdd mcp graph`) | cmp:graph-ingest, db:falkordb, cmp:core-trace, cmp:i18n | your-login | active |
| cmp:coord-store | sddcp/coord/store.py + schema.sql | Postgres-бэкенд контракта COORDINATION | db:coord-postgres, cmp:i18n | your-login | active |
| cmp:coord-service | sddcp/coord/service.py + review.py | операции allocate, claim, renew, release, changes, ready и review, расчёт кандидатов и excluded, ревью SHA и допуск к старту задачи | cmp:coord-store, cmp:core-common, cmp:core-hooks, cmp:i18n | your-login | active |
| cmp:coord-mcp | sddcp/coord/mcp.py + cli.py | MCP-тулы (`sdd mcp coord`) и CLI (`sdd coord`) | cmp:coord-service, cmp:i18n | your-login | active |
| cmp:conformance | sddcp/coord/conformance.py + tests/e2e.sh | тесты контракта COORDINATION (актуальный набор — docstring conformance.py), e2e двух агентов и двух worktree | cmp:coord-service, cmp:i18n | your-login | active |
| cmp:coord-queue | sddcp/coord/worker.py + queue_cli.py | воркер очереди влития: rebase → гейты → fast-forward, CLI `sdd queue` | cmp:coord-service, cmp:core-gates, cmp:core-taskcmd, cmp:i18n | your-login | active |
| cmp:core-remark | sddcp/core/remark.py | замечания как данные: `sdd remark add/list/resolve`, журнальная строка закрытия | cmp:core-common, cmp:coord-service, cmp:core-approve, cmp:i18n | your-login | active |
| cmp:core-metrics | sddcp/core/metrics.py | `sdd metrics` — счётчики процесса по истории git | cmp:core-common, cmp:core-gates, cmp:core-hooks, cmp:i18n | your-login | active |
| cmp:core-tracelog | sddcp/core/tracelog.py | локальный след отказов, исключений и вызовов graph-инструментов: строка JSON Lines в `.sdd/`, запись одним `write`, ошибка гасится и не меняет код возврата вызывающего | cmp:core-common, cmp:i18n | your-login | active |
| cmp:ci-local | sddcp/ci_local.py | `sdd test ci-local` — джобы `.gitlab-ci.yml` в Linux-контейнере | cmp:core-common, pipeline:gitlab-ci, cmp:i18n | your-login | active |
| db:coord-postgres | PostgreSQL 18 | leases, completed, coord_seq, events, idempotency | — | your-login | active |
| db:falkordb | FalkorDB 4.20.x | граф знаний (производный) | — | your-login | active |
| contract:coordination-v0 | docs/coordination-contract.md (версия — в шапке документа, C-набор — в реестре cmp:conformance) | операции и гарантии контракта; conformance | — | your-login | active |
| env:local-compose | docker-compose.yml | локальный стенд: coord-db + falkordb | db:coord-postgres, db:falkordb | your-login | active |
| pipeline:gitlab-ci | .gitlab-ci.yml | validate (с ingest --dry-run), lint, commit-range, gates check, template check на MR | cmp:core-validate, cmp:core-hooks, cmp:core-template, cmp:graph-ingest | your-login | active |
| doc:agents-md | AGENTS.md (root + SDD) | инструкции агенту; бюджет ≤ 3 000 токенов | — | your-login | active |
| doc:prd-core | SDD/prd/core.md | PRD-ядро с KPI, персонами и ограничениями. Команда создаёт файл из SDD/prd/core-TEMPLATE.md при разворачивании проекта. В поставке есть только шаблон. | — | your-login | active |
| doc:readme | README.md + SDD/README.md | как работать с бандлом и процессом | — | your-login | active |
| doc:sdd-process | sddcp/template/, SDD/specs/templates/, sddcp/core/{common,validate,adr,template}.py | шаблон нового проекта, шаблоны спек и код процесса, который их читает, синхронизирует и проверяет | — | your-login | active |
