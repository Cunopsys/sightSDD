# AGENTS.md — начало работы агента

`README.md` · [Инструкции](SDD/AGENTS.md) · [Первый запрос](SDD/PROMPT.md)

Прочитайте `SDD/AGENTS.md` и следуйте ему. Там описаны правила разработки по спецификациям, идентификаторы,
ресурсы, классы задач и совместная работа.

В `SDD/AGENTS.md` пути `specs/`, `prd/`, `adr/`, `profiles/` указаны относительно `SDD/`.
При работе из корня репозитория добавляйте к ним `SDD/`.

```
sdd validate                              # или python -m sddcp validate
sdd new <type> <slug> --owner <user>
sdd approve <ID> gate2 --by <name>        # выполняет человек, альтернатива — MR с CODEOWNERS
sdd coord ready                           # соответствует инструменту MCP ready
```

## Инструменты MCP

При запуске из корня проекта клиент регистрирует инструменты через `.mcp.json`.

| Сервер | Инструменты | Для чего нужны |
|---|---|---|
| `sdd-graph` | `impact, why, history, trace, orphans, lessons, graph_status, graph_query, requirement_trace` | Зависимости, причины и история решений |
| `sdd-coord` | `ready, claim, renew, release, list_leases, changes, allocate, emit, coord_status` | Выбор задачи, занятость ресурсов и изменения |

Записи вида `ready(spec_id=…)` и `impact()` обозначают вызов MCP. Если MCP нет, у инструментов
`sdd-coord` есть команды `sdd coord <tool>`. Для `list_leases` используйте `list`, для `coord_status` — `status`.
Обязательные аргументы остаются позиционными (`claim <target>`, `renew <lease_id>`, `release <lease_id>`,
`emit <kind>`). Остальные задаются флагами, см. `--help`. Для `spec_id` используйте `--spec`, для `--force`
требуется `--by <name>`. Исход указывает `--outcome`. Вызову `release(lease_id, done)` соответствует
`sdd coord release <lease_id> --outcome done`. Запись `released(done)` обозначает событие.
Для `claim` передайте `task:<spec-id>#T-NN` или, у короткой спецификации, `spec:<spec-id>`.

## Имя агента

Имя агента входит в идентификатор держателя аренды (`holder`). Сначала проверяется файл `.sdd/agent`, затем
переменная `SDD_AGENT`. В `.mcp.json` задано `claude-code`, и рабочая копия запоминает это имя для запусков
без переменной. Если репозиторий знает ровно одно имя, оно служит запасным вариантом. Флаг `sdd coord --holder`
или переменная `SDD_HOLDER` задают идентификатор целиком. Без имени `claim` откажет, поэтому `sdd new`
не зарезервирует короткое имя спецификации и не выдаст `seq`.

Задайте каждой рабочей копии собственное имя до первого обращения к координации. Значение `.mcp.json` одинаково
во всех копиях, а единственное известное имя наследуется. Сервер MCP запоминает держателя при первом вызове.
После записи файла перезапустите сервер. Папка `.sdd/` исключена из Git, в новой копии её ещё нет.

```bash
# Замените demo-agent уникальным именем этой рабочей копии.
mkdir -p .sdd && echo demo-agent > .sdd/agent
# Предыдущая строка для bash. В Windows PowerShell 5.1 перенаправление echo > даёт UTF-16 или BOM.
# New-Item -ItemType Directory -Force .sdd > $null; Set-Content .sdd/agent demo-agent -Encoding ascii
```

Файлы `.env` и `.claude/settings.local.json` также исключены из Git. В новом рабочем дереве их нет. CLI получает
переменные из оболочки, серверы MCP — от клиента. Смена каталога через `cd` сохраняет переменные.
В новой оболочке загрузите их из основной копии. Для проекта, созданного через `sdd init`, вариант
PowerShell описан в `README.md`. Передайте те же переменные клиенту в рабочем дереве.

```bash
read -r -p "Путь к основной рабочей копии: " main_checkout
set -a; . "${main_checkout:?}/.env"; set +a
```

Хук `commit-msg` сравнивает держателя аренды с `SDD_HOLDER` или держателем рабочей копии. Флаг `--holder`
хуку недоступен. Делайте коммит там, где определяется тот же держатель. Запускайте клиент в рабочем дереве
коммита, поскольку серверы MCP определяют свою копию по каталогу запуска.

Первые шаги после `sdd init`, включая первый коммит, имя агента и настройку удалённого репозитория перед
`claim`, описаны в `README.md`.

Начните сеанс с `graph_status`, `coord_status` и `changes(cursor)`, затем вызовите `ready()`.
Для каждой задачи пройдите `claim` → работа → `release`. Подробности в `docs/graph-schema.md`
и `docs/coordination-contract.md`.

В конце сообщения коммита с кодом укажите отдельные строки `spec: <type>-<slug>` и `Lease: <lease_id>`.
Их проверяет хук `commit-msg` с настройкой `[hooks] require_lease`. Коммиты только с документацией исключены.
Для шага вне задачи используйте `spec: none`.
