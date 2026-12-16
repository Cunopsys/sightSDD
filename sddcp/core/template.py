"""`sdd template sync|check` — шаблон нового проекта (`sddcp/template/`) из файлов репозитория платформы.

Запускается в репозитории платформы (там есть `SDD/AGENTS.TEMPLATE.md`). `sync` пересобирает
`sddcp/template/`: процесс без проектного содержимого + корневые конфиги с `{{PROJECT}}`;
`check` сравнивает и возвращает 1, если шаблон отстал (для CI). Все файлы — LF.
"""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

from ..i18n import tr
from . import common as sdd

PKG = Path(__file__).resolve().parent.parent
TEMPLATE = PKG / "template"
TRANSLATIONS = PKG / "i18n" / "templates"


def localized_file(rel: Path, language: str) -> Path:
    """Общие файлы остаются в зеркале, переводы заменяют только отличающиеся файлы."""
    translated = TRANSLATIONS / language / rel
    return translated if sdd.is_file(translated) else TEMPLATE / rel


# Единственный список того, из чего собирается шаблон: пары
# (источник относительно корня репозитория, место в шаблоне). Каталог — по префиксу. build() итерирует именно
# его; pre-commit по нему же решает, что staged файл — файл процесса и шаблон обязан быть пересобран.
TEMPLATE_COPIES: tuple[tuple[str, str], ...] = (
    ("SDD/AGENTS.TEMPLATE.md", "SDD/AGENTS.md"),
    ("SDD/PROMPT.md", "SDD/PROMPT.md"),
    ("SDD/README.md", "SDD/README.md"),
    ("SDD/prd/core-TEMPLATE.md", "SDD/prd/core-TEMPLATE.md"),
    ("SDD/prd/prompts", "SDD/prd/prompts"),
    ("SDD/prd/initiatives/TEMPLATE.md", "SDD/prd/initiatives/TEMPLATE.md"),
    ("SDD/specs/templates", "SDD/specs/templates"),
    ("SDD/specs/definition-of-done.md", "SDD/specs/definition-of-done.md"),
    ("SDD/profiles", "SDD/profiles"),
    ("SDD/skills", "SDD/skills"),
    ("SDD/adr/TEMPLATE.md", "SDD/adr/TEMPLATE.md"),
    ("SDD/memory/personal/README.md", "SDD/memory/personal/README.md"),
    ("SDD/approvals/README.md", "SDD/approvals/README.md"),
    ("AGENTS.md", "AGENTS.md"),
    ("CODEOWNERS", "CODEOWNERS"),
    (".gitignore", "dot.gitignore"),
    (".gitattributes", "dot.gitattributes"),
    (".gitlab-ci.yml", "dot.gitlab-ci.yml"),
    ("githooks", "githooks"),
    ("docs/coordination-contract.md", "docs/coordination-contract.md"),
    ("docs/graph-schema.md", "docs/graph-schema.md"),
    ("pyproject.toml", "pyproject.toml"),
    ("constraints.txt", "constraints.txt"),
    # Скрипта открытия MR и runbook бота среди пар нет намеренно: своего GitLab-контура и своего
    # бота у созданного проекта нет, а шаблон несёт только то, что проект исполняет сам.
)
# источники, которые build() не копирует, а преобразует: шапка уроков и compose с плейсхолдером имени
TEMPLATE_SOURCES: tuple[str, ...] = tuple(src for src, _ in TEMPLATE_COPIES) + (
    "SDD/memory/lessons.md",
    "docker-compose.yml",
)


def is_template_source(path: str) -> bool:
    """staged путь (относительно корня репозитория, posix) — источник шаблона? Каталоги — по префиксу."""
    p = path.strip().replace("\\", "/")
    return any(p == s or p.startswith(s.rstrip("/") + "/") for s in TEMPLATE_SOURCES)


RESOURCES = """---
id: resources
status: draft
owner: {{OWNER}}
---

# Реестр ресурсов

> Источник ID для `resources:` в спеках, графа (`impact`/`why`) и координации (`claim`, `ready`).
> Свой гейт `registry` — правка строки не трогает GATE 1; как его ставить в вашем режиме,
> говорит навык [`SDD/skills/gate-in-mr.md`](../skills/gate-in-mr.md).
> Файл слит построчно (`merge=union`); дубли `kind:name` и дублирующиеся ключи front matter — ошибка `sdd validate`.
>
> ID = `kind:name`, kind ∈ cmp|db|env|pipeline|secret|system|doc|data|contract|service.
> ID стабильны навсегда, не переиспользуются; удалённый ресурс — статус `deprecated`, строка остаётся.
> «Зависит от» — ID через запятую или «—». Строку ресурса правит её владелец, а **создать строку** для
> ресурса с чужим владельцем может любой: автор спеки обязан завести строку до первого использования
> ресурса, а названный владелец подтверждает согласие гейтом реестра. «Правит» сказано только о
> правке существующей строки.

| ID | Ресурс | Ответственность | Зависит от | Владелец | Статус |
|----|--------|-----------------|------------|----------|--------|
| cmp:{{COMPONENT_SLUG}} | {{COMPONENT}} | {{RESPONSIBILITY}} | — | {{OWNER}} | active |
"""


CONSTITUTION = """---
id: constitution
status: draft
owner: {{OWNER}}
---

# Project Constitution

> Неизменяемые принципы проекта. Заполняется агентом на Phase 1, одобряется на GATE 1.
> Изменение после одобрения: обоснование + ревью владельца + пере-approve (валидатор
> потребует его сам — хеш изменится). Значимые изменения фиксируются ADR.
> Команды build/test/lint живут ТОЛЬКО в AGENTS.md (здесь не дублируются).

## Article I: Technology Stack

- Language: {{LANGUAGE_AND_VERSION}}
- Framework: {{FRAMEWORK_AND_VERSION}}
- Database: {{DATABASE_AND_VERSION}}
- Package Manager: {{PACKAGE_MANAGER}}

## Article II: Architecture Principles

<!-- Технические принципы. Продуктовые принципы (AP-NN) — в prd/core.md, не дублировать. -->
- {{ARCH_PRINCIPLE_1}}
- {{ARCH_PRINCIPLE_2}}

## Article III: Testing

- Подход: {{TESTING_APPROACH}}
- Минимальное покрытие: {{COVERAGE_PERCENT}}%
- Стратегия: {{TESTING_STRATEGY}}

## Article IV: Code Standards

- Formatter: {{FORMATTER}}
- Linter: {{LINTER}}
- {{CODE_STANDARD_1}}
- {{CODE_STANDARD_2}}

## Article V: Security

- {{SECURITY_RULE_1}}
- Secrets никогда не хардкодятся
- OWASP Top 10 как baseline

## Article VI: Performance Budgets

<!-- Глобальные бюджеты. Метрики конкретных фич — в plan.md их спеков. -->
- {{PERF_BUDGET_1}}
"""

ARCHITECTURE = """---
id: architecture
status: draft
owner: {{OWNER}}
---

# System Architecture

> Высокоуровневая архитектура. Заполняется агентом на Phase 1, одобряется на GATE 1
> вместе с constitution. Значимые решения — через ADR (`adr/`).

## System Overview

{{SYSTEM_DESCRIPTION}}

## Resources

Реестр ресурсов — отдельный документ [`specs/resources.md`](resources.md) со своим гейтом `registry`:
правка строки не требует пере-approve GATE 1. Как ставится этот гейт в вашем режиме — навык
[`SDD/skills/gate-in-mr.md`](../skills/gate-in-mr.md). Команда зависит от режима гейтов.

## Data

<!-- Основные сущности и хранилища. Детальные модели данных — в plan.md спеков. -->

{{DATA_OVERVIEW}}

## External Integrations

| Система | Протокол | Направление | Назначение |
|---------|----------|-------------|------------|
| {{SYSTEM}} | {{PROTOCOL}} | In/Out/Both | {{PURPOSE}} |

## Observability

<!-- Общий стек наблюдаемости. Метрики конкретных фич — в plan.md их спеков. -->
- Logging: {{LOGGING_STACK}}
- Metrics: {{METRICS_STACK}}
- Tracing: {{TRACING_STACK}}

## File Tree

```
{{FILE_TREE}}
```
"""

# Порты стенда СОЗДАННОГО проекта — сторона хоста его docker-compose.yml. Префикс «1» к умолчанию вышестоящего:
# читается с одного взгляда и не совпадает с собственными PostgreSQL и Redis перенимающего на стандартных
# портах (5432, 6379). Числа — данные; ответчик и запись — в `core/init.py`, и он пишет их в ЧЕТЫРЕ места: `.env`, `[coord] dsn` и `[graph] port` в `sdd.toml`, умолчания рендера
# `docker-compose.yml` и ключ `[stand]`. Умолчания самого ШАБЛОНА остаются 5432 / 6379 / 3000.
PROJECT_STAND_PORTS = {"COORD_PORT": 15432, "GRAPH_PORT": 16379, "GRAPH_UI_PORT": 13000}
STAND_SECTION = "stand"
STAND_KEYS = {"COORD_PORT": "coord_port", "GRAPH_PORT": "graph_port", "GRAPH_UI_PORT": "graph_ui_port"}

SDD_TOML = """# Конфигурация проекта для CLI `sdd`. Секреты — только из окружения (SDD_COORD_DSN и т.п.).
[project]
name = "{{PROJECT}}"       # namespace: имя графа и проект координации
lang = "ru"

[gates]
done_text_since = "start"
mode = "approvals"         # approvals — записи `sdd approve` в SDD/approvals/; mr — гейт = смерженный MR (CODEOWNERS), approvals/ не ведётся
# Проект, перешедший с approvals на mr, объявляет границу: гейты до неё держали записи approvals/, и их приёмку
# задним числом не перепроверяют. Значение — полный sha последнего коммита до перехода (`sdd validate` подскажет).
# legacy_until = "<полный sha последнего коммита до перехода на mr>"

[graph]
host = "127.0.0.1"         # не localhost: IPv6 ::1 медленнее
port = 6379                # ЛОКАЛЬНЫЙ стенд из docker-compose.yml этого же проекта
# Граф пишет только копия, где запись включена: sdd graph enable (метка .sdd/graph-enabled, вне git).
# Строки `password` здесь НЕТ намеренно: стенд из docker-compose.yml пароля не спрашивает, и ссылка на
# переменную оставила бы граф «не настроен» до того, как её зададут.
# Общий сервер команды — альтернатива: три строки ниже вместо host и port выше (хост условный, порт
# стандартный), пароль — переменной FALKOR_PASSWORD в окружении.
# host = "team-server.example"
# port = 6379
# password = "${FALKOR_PASSWORD}"

[coord]
dsn = "postgresql://sdd:${COORD_PASSWORD}@127.0.0.1:5432/sdd_coord"   # стенд из docker-compose.yml; пароль — ссылкой
# COORD_PASSWORD приходит из `.env`, который `sdd init` кладёт рядом (значение то же, что умолчание compose).
# Нет переменной — координация «не настроена», а не «другой контур»: молчаливая подмена хуже отказа.
# Общий сервер команды — альтернатива: раскомментируйте строку ниже вместо активной (хост условный, порт стандартный).
# dsn = "postgresql://sdd:${COORD_PASSWORD}@team-server.example:5432/sdd_coord"
lease_ttl = 900

[stand]                    # порты хоста ЛОКАЛЬНОГО стенда этого проекта (docker-compose.yml); числа пишет sdd init
coord_port = 5432          # = COORD_PORT в .env и порт [coord] dsn
graph_port = 6379          # = GRAPH_PORT в .env и [graph] port
graph_ui_port = 3000       # = GRAPH_UI_PORT в .env (FalkorDB Browser)

[hooks]
exempt_prefixes = ["sddcp/"]   # вендоренный инструмент — не код проекта; commit-msg не требует spec:
require_lease = true           # коммит кода обязан нести трейлер `Lease: <uuid>` (commit-msg и commit-range в CI);
                               # «код» = путь вне SDD/, корневых конфигов и exempt_prefixes (tests/, githooks/ и docs/ проекта — код); шаг вне задачи — `spec: none`; ослабить: false
# свои каталоги документов процесса (не код, без spec:/Lease:) — ключом doc_prefixes = ["SDD/", "docs/"] в [hooks]; без ключа — только SDD/

# [platform]                   # пин ревизии платформы — нужен, когда проект исполняет ВНЕШНИЙ sdd
# rev = "<sha>"                # (editable-установка чекаута платформы, а не вендоренный sddcp/): sdd и хуки предупреждают
# enforce = false              # о расхождении ревизии с пином и об отставании чекаута; true — pre-commit и commit-msg отказывают.
#                              # Записать текущую ревизию: sdd version --pin; показать всё: sdd version
"""

# Единственная переменная первого дня — пароль ЛОКАЛЬНОГО стенда, и он не секрет: то же значение стоит
# умолчанием в `docker-compose.yml` этого же проекта (`${COORD_PASSWORD:-sdd}`). Без файла две стороны
# первого дня расходятся молча: `docker compose up -d` поднимает базу с паролем `sdd`, а `sdd coord init`
# переменной не находит и отвечает отказом — причём не «задайте COORD_PASSWORD», а «неподдерживаемый DSN
# (схема '?')», потому что нераскрытая переменная даёт пустую строку.
#
# Файл едет КОНСТАНТОЙ, а не парой в `TEMPLATE_COPIES`, и это не стиль: пара означала бы `shutil.copy2`
# корневого `.env` репозитория платформы — со всеми его живыми секретами (настоящий пароль контура) — в
# отслеживаемый файл шаблона, а в CI, где `.env` не лежит, `FileNotFoundError` на сборке. В созданном
# проекте файл закрыт шаблонным `.gitignore` и не попадает в git ни одним `git add -A`.
DOT_ENV = """# Локальное окружение проекта: НЕ коммитится (закрыт .gitignore), правится руками.
# Значение совпадает с умолчанием docker-compose.yml (${COORD_PASSWORD:-sdd}): это пароль ЛОКАЛЬНОГО
# стенда, а не секрет. Общий сервер команды — поставьте сюда настоящий пароль контура и раскомментируйте
# серверный dsn в sdd.toml.
#
#   set -a; . ./.env; set +a      # CLI читает переменные ИЗ ОКРУЖЕНИЯ; сам файл он не читает
COORD_PASSWORD=sdd
"""

# Команда серверов — ПЕРЕНОСИМЫЙ литерал, и `init` подставляет вместо него нужную: вендоренному проекту
# интерпретатор (`python`, а если его нет в PATH — точный путь), невендоренному `sdd`
# (`_write_mcp_command` в core/init.py). Литералом `python3` этот файл быть НЕ может: на Windows это
# заглушка Microsoft Store, и MCP-серверы нового проекта не стартуют вовсе. Корневой `.mcp.json` платформы этой константой не управляется и не меняется.
MCP_JSON = """{
  "mcpServers": {
    "sdd-graph": {
      "command": "python",
      "args": ["-m", "sddcp", "mcp", "graph"],
      "env": { "SDD_AGENT": "claude-code" }
    },
    "sdd-coord": {
      "command": "python",
      "args": ["-m", "sddcp", "mcp", "coord"],
      "env": { "SDD_AGENT": "claude-code" }
    }
  }
}
"""

README = """# {{PROJECT}}

Проект ведётся по SDD Control Plane: spec-driven процесс (`SDD/`), граф знаний (`sdd graph`)
и координация параллельных агентов (`sdd coord`) — под одним CLI `sdd`.

Язык новых документов задаёт `lang` в разделе `[project]` файла `sdd.toml`. Для нового проекта используйте
`sdd init demo --owner alice --lang ru` или `--lang en`. По умолчанию новый проект получает английский язык,
а существующий проект без ключа сохраняет русский. Для смены языка отредактируйте `lang`. Существующие
документы и ваши собственные шаблоны сохранятся. Переменная `SDD_LANG=ru` или `SDD_LANG=en` меняет только
подсказки и вывод для вас. Её можно задать в окружении терминала или личных настройках клиента MCP.

## Первая проверка без Docker

Попробуйте найти задачу, которая ссылается на отсутствующее требование. Для упражнения нужен **новый учебный проект** в отдельной папке. В действующем проекте пропустите упражнение и следуйте правилам команды. Оставьте активным окружение Python с установленным `sdd`. Команды рассчитаны на Bash или Git Bash. Проверьте, что Git знает ваше имя и адрес почты.

1. В корне только что созданного проекта выполните `git init -b main`, затем `git config core.hooksPath githooks` и `git config merge.ours.driver true`. Подготовьте файлы командами `git add -A` и `git add --chmod=+x githooks/*`. Проверьте список через `git status --short`. Если в нём только файлы нового проекта, выполните `git commit -m "Initial project" -m "spec: none"`.
2. Выполните `git switch -c demo/favorites` и `sdd new feat favorites --owner demo --no-coord`. Вместо `demo` подставьте своё имя из Git в кавычках. Здесь `--no-coord` пропускает резервирование имени учебной спецификации.
3. В `SDD/specs/` откройте созданную командой папку `feat-favorites`. В первой строке таблицы требований в `requirements.md` запишите «После повторного входа товар остаётся в избранном». В файле `tasks.md` в строке `T-01` замените текст задачи на «Проверить список после входа» и намеренно замените ссылку `→ REQ-01` на `→ REQ-09`. Сохраните разметку и остальные строки.
4. Запустите `sdd validate`. В черновике вы увидите предупреждение о ссылке, хотя код возврата равен 0. Затем выполните `sdd graph ingest --dry-run`. Команда проверяет связи без записи в базу и завершается с кодом 1.
5. Верните в строке `T-01` ссылку `→ REQ-01`. Повторите обе команды. Теперь код возврата каждой равен 0, сообщение о битой ссылке исчезло. Пока вы не описали продукт, возможна отдельная подсказка о PRD.

Вы проверили связь между задачей и требованием. Поведение магазина нужно проверять отдельно. Упражнение заканчивается в учебной ветке. Для реальной задачи начните с чистого проекта и пройдите согласования по инструкции ниже.

**Командная работа и разработка кода.** Для общей очереди задач настройте координацию. По умолчанию для коммита кода по задаче нужны её спецификация и действующая аренда с трейлером `Lease:`. Ключ упражнения этого правила не меняет. Чтобы работать с сохранённым графом, подключите его базу. Ниже описаны оба сервиса и подключение агентов.

## Старт

**Какой sdd исполняется.** Команда sdd из PATH исполняет пакет той установки, откуда она взята: каталог sddcp
этого проекта — только после pip install -e из блока ниже, а sdd, стоявший у вас до проекта (обычно им и
запущен sdd init), — свой прежний пакет. Хуки проекта с каталогом sddcp зовут python -m sddcp из его корня, то
есть копию проекта. Дистрибутив у проекта и платформы один (sdd-control-plane), поэтому pip install -e в
окружении, где уже стоит платформа, снимает её установку и ставит на её место копию проекта. Ставьте проект в
отдельное окружение (venv вне каталога проекта, чтобы git add -A его не забрал) и уже в нём выполняйте
pip install -e из блока ниже — либо зовите `python -m sddcp …` из корня проекта без установки; какой пакет
исполняется, `sdd version` печатает в скобках первой строки.

**Если проект создан с `--no-vendor`**, пропустите установку через `pip install -e` в блоке ниже.
Вместо неё выполните `sdd version`, чтобы проверить установленный CLI.

```bash
git init -b main && git config core.hooksPath githooks && git config merge.ours.driver true
git add --chmod=+x githooks/*      # exec-бит хуков в индексе (Windows его не хранит)
pip install -e ".[all]"            # CLI `sdd`; без установки — python -m sddcp …
# Для каждого проекта откройте отдельную оболочку. Смена каталога не сбрасывает переменные окружения.
# координация и граф — один из двух путей; CLI `.env` сам не читает, переменные — из окружения оболочки:
# (а) командный контур: в .env — COORD_PASSWORD и FALKOR_PASSWORD контура, затем
set -a; . ./.env; set +a && sdd coord init
# (б) соло-стенд из docker-compose.yml: править ничего не нужно — поставляемый sdd.toml уже на нём
#     ([coord] dsn порт @COORD_PORT@, [graph] port = @GRAPH_PORT@, строки password нет), и .env приехал рядом
# Порты стенда этого проекта свои и меняются тремя переменными .env: COORD_PORT=@COORD_PORT@, GRAPH_PORT=@GRAPH_PORT@, GRAPH_UI_PORT=@GRAPH_UI_PORT@; после их правки повторный init с --target . --overwrite из каталога проекта переносит числа в sdd.toml, docker-compose.yml и README.md (команда целиком — README.md, абзац «Порт на хосте занят?»)
set -a; . ./.env; set +a && docker compose up -d && sdd coord init --wait 60 && sdd test conformance
# PowerShell вместо `set -a; . ./.env; set +a` — тот же файл и тот же набор переменных:
#   Get-Content .env | ForEach-Object { if ($_ -match '^ *([^#=]+)=(.*)$') { Set-Item "Env:$($Matches[1].Trim())" $Matches[2].Trim() } }
# метка записи графа для этого каталога (.sdd/graph-enabled, вне git); снять — sdd graph disable
sdd graph enable
# MCP-серверам (sdd-graph, sdd-coord) нужен COORD_PASSWORD В ОКРУЖЕНИИ: панель IDE не наследует экспорты
# вашей оболочки — задайте переменные там, где их увидит панель (.claude/settings.local.json, он в .gitignore).
# CODEOWNERS: замените @root на реальные логины GitLab — владельца продукта и техлида. Это аккаунты
# GitLab: пространство имён другое, чем у владельца документов, и подставлять одно вместо другого нельзя.
sdd validate
# В новом проекте сделайте первый коммит с трейлером spec: none по инструкции в README.md.
```

**Порт на хосте занят?** Порты стенда этого проекта свои, и занятый на хосте номер меняют в одном файле,
.env: он переопределяет порты стенда, а sdd.toml, docker-compose.yml и этот README с ним согласует повторный
init с флагом --overwrite. В `.env` это `COORD_PORT`, `GRAPH_PORT` и `GRAPH_UI_PORT` — сторона ХОСТА; порты
внутри контейнеров не меняются. Повторный `init` запускают из каталога проекта — с тем же именем
(`[project] name` в `sdd.toml`), тем же владельцем (`owner:` в `SDD/specs/constitution.md`) и, если проект
создан с `--no-vendor`, с этим флагом:

```bash
sdd init <имя-проекта> --target . --overwrite --owner <имя>   # без установки — python -m sddcp init …
```

Числа в `sdd.toml` и `docker-compose.yml` руками не переносят: их пишет `init` из `.env`, и ручная правка
этих файлов уйдёт при следующем таком запуске. `--force` существующих файлов не трогает и о расхождении портов
только предупреждает. `--overwrite` заново пишет все файлы шаблона, кроме `.env`, и правки в них теряются:
поэтому порты удобнее менять сразу после создания проекта, а позже — на закоммиченном дереве, чтобы по
`git diff` вернуть свои правки. Затем строку с цепочкой из блока «Старт» повторяют целиком.

**Первый коммит.** Первый коммит проекта — скелет, созданный sdd init, — хук commit-msg отклоняет без трейлера
spec: none на отдельной строке: в скелете уже есть код (каталоги githooks и docs), а спеки, на которую коммит мог
бы сослаться, ещё нет. Дальше коммит кода несёт трейлеры задачи — `spec: <type>-<slug>` и `Lease: <lease_id>`, —
а `spec: none` остаётся для шага вне задачи.

```bash
git add -A && git commit -m "скелет проекта из sdd init" -m "spec: none"
```

**Имя агента.** Имя агента задают до первого sdd new: у каждого дерева своё, оно лежит в файле .sdd/agent,
который git не хранит, и без имени claim отказывает, а sdd new не выделяет ни номера спеки, ни slug. Порядок
источников имени (.sdd/agent, переменная SDD_AGENT, флаг --holder) описан в AGENTS.md; в каждом новом
worktree файл создают заново.

```bash
mkdir -p .sdd && echo <имя> > .sdd/agent
# Строка выше — bash; в Windows PS 5.1 echo > пишет UTF-16 или BOM, и имя ломается, поэтому там:
# New-Item -ItemType Directory -Force .sdd > $null; Set-Content .sdd/agent <имя> -Encoding ascii
```

**Remote до sdd new и claim.** До claim без явного списка ресурсов нужен remote с веткой по умолчанию, и спека
задачи должна уже лежать в этой ветке на remote: такой claim считает след заявки по общей истории, а не по
рабочему дереву, и без неё отказывает. Поэтому remote заводится один раз, а спека с одобренным планом (у quick —
одобренная spec.md) уходит в него до claim; в режиме `mr` её туда приносит влитый MR.

Адрес remote — пустой проект на хостинге команды, а без хостинга — локальный пустой bare-репозиторий рядом с
проектом: его путь и есть адрес.

```bash
git init --bare -b main ../<имя-проекта>.git   # только без хостинга; адрес remote — этот путь
git remote add origin <адрес-репозитория>      # один раз
git push -u origin main                        # первый push; дальше в approvals — спека с одобренным планом
                                               # (у quick — spec.md) до claim
```

Без remote координация не выделяет и номер новой спеки (`sdd new` пишет об этом заметку), а claim принимает
только явный след: `sdd coord claim <цель> --resources kind:name`. След заявки берётся из версии спеки на
remote, а не из дерева: после правки плана спеку пушат снова, иначе claim без отказа возьмёт прежний след.

1. PRD-ядро: brain dump → `SDD/prd/prompts/generate.md` → `SDD/prd/core.md`.
   В `approvals` одобрите ядро командой `sdd approve prd --by <имя>`.
   В режиме approvals своё ядро при одиночной работе одобряют с флагом --self.
   В `mr` этот и следующие гейты проходят через слияние MR, где
   ревьюер отдельным коммитом меняет только строки статуса (см. `SDD/skills/gate-in-mr.md`).
2. GATE 1: агент (старт — `SDD/PROMPT.md`) заполняет `SDD/specs/constitution.md`, `SDD/specs/architecture.md`
   и `SDD/AGENTS.md`. В `approvals` первые два документа одобряет `sdd approve gate1 --by <имя>`.
   Для инструкций SDD/AGENTS.md нужен свой гейт agents, их не покрывает gate1.
   У реестра ресурсов `SDD/specs/resources.md` отдельный гейт `registry`.
   В `approvals` это `sdd approve agents --by <имя>` и `sdd approve registry --by <имя>`.
3. Цикл: `sdd new <type> <slug>` → GATE 2 → plan + `tasks.md` + `resources:` + ADR → GATE 3 → `sdd coord ready/claim` → работа →
   влитие в main (одиночка вливает сам, «Одиночная работа») → GATE 4.
   В `approvals` команды для этих трёх шагов — `sdd approve <ID> gate2 --by <имя>`,
   `sdd approve <ID> gate3 --by <имя>` и `sdd approve <ID> gate4 --by <имя>`.
   Для quick достаточно GATE 2 и GATE 4, без плана, задач и GATE 3.

**Шаги 1–2 программа не проверяет.** Ни sdd new, ни гейты спеки gate2, gate3 и gate4, ни sdd integrate, ни claim
не спрашивают записей prd, gate1, agents и registry, а sdd validate о пропуске не предупреждает. Поэтому
quick-спека с `origin: none` и `resources: []`, как их ставит шаблон, проходит весь цикл и при конституции в
draft, и без `SDD/prd/core.md`. Порядок 1 → 2 → 3 всё же рекомендован: шаги 1–2 называет и последняя строка
вывода init, но как совет, а не как условие, которое программа проверит. Вот что теряется без шагов 1–2. Без
ядра `origin:` спеки не может назвать ID ядра (KPI, PS и другие): такой ID `sdd validate` считает ошибкой, пока
нет `SDD/prd/core.md`, и на этой ошибке останавливается sdd integrate. Без строк реестра в
`SDD/specs/resources.md` (в новом проекте там одна строка-заготовка, и реестр читается пустым) `sdd validate`
считает ошибкой каждый ресурс, названный в `resources:` спеки. По `SDD/AGENTS.md` агент читает конституцию в
начале каждой сессии и до шага 2 находит в ней заготовку вместо принципов и стека проекта.

**Тесты проекта.** Собственные тесты проекта на Python кладут в каталог tests/unit вместе с пустым файлом
пакета: только там их находят прогон ревьюера на gate4 и CI-джоб sdd-unit. Файл пакета — `__init__.py`, имена
тестов — `test_*.py`. Он нужен только в tests/unit и в его подкаталогах: тесты и код проекта импортируются от
корня проекта, поэтому каталогу tests и каталогам кода файл пакета не обязателен. Тесты собирает стандартный
unittest: тест — метод с именем на test в классе-наследнике unittest.TestCase, а функции test_… вне класса,
как их пишут для pytest, он не находит; прогон, не собравший ни одного теста, печатает «собрано тестов: 0» и
не зелёный. Тесты гоняют и строку прогона пишут после последнего кодового коммита задачи, а коммитят её
отдельным коммитом из одного журнала спеки: строка называет коммит, на котором её записали, и на кодовый
коммит спеки позже неё validate ответит «прогон @… старше кода». Прогон и запись о нём:

```bash
sdd test unit
sdd task evidence <id> "unit N/N"   # строка прогона для пункта DONE evidence:unit;
                                    # suite: e2e | ci-local | unit | conformance | mutations | review
git add SDD/specs/<id>/journal.md && git commit -m "docs(<id>): строка прогона"   # в ветке задачи (SDD/AGENTS.md)
```

Строку записали раньше кодового коммита — второй строки о том же прогоне не пишут, а переносят @sha:
`sdd task evidence <id> --amend-sha` ставит текущий HEAD в последнюю строку прогона журнала, какого бы suite
она ни была. Перед переносом команда сверяет отпечаток кода, записанный в строке, с кодом спеки в HEAD; не
совпали — она откажет, и тогда прогон повторяют.

Повторный прогон можно записать сразу. Для одного набора проверок сначала сравнивают даты прогонов,
затем дату и время записи в журнале. При совпадении до минуты учитывается последняя строка этого набора.
Если дату прогона не указали, берётся день записи. Дата в пояснении в скобках сама по себе дату прогона не задаёт.

Тесты на другом языке гоняют своей командой — той, что вписана в строку Test файла SDD/AGENTS.md, — и
записывают прогон той же строкой с suite unit.

Чтобы Gate 4 требовал свежий прогон, при подготовке спеки включите в DONE пункт с условием, например
`- [ ] Тесты пройдены <!-- check: evidence:unit -->`. Без `evidence:<suite>` сама проверка свежести
не требует строки прогона для этого набора. Условие `passed:<путь>:<тест>` проверяется отдельно.
Даже без `evidence:unit` оно требует успешно пройденный тест в отчёте `sdd test unit --report <id>`
и последнюю строку прогона `unit` в журнале с соответствующим SHA.

## Гейты: локальные записи или MR

`sdd.toml [gates].mode`: `approvals` — гейт фиксирует `sdd approve` (хеш в `SDD/approvals/`);
`mr` — гейт = смерженный MR, `approvals/` не ведётся, `sdd validate` проверяет всё остальное.
Протокол `mr`: агент ставит `status: in-review` и открывает MR; ревьюер ставит `approved`/`done`
отдельным коммитом только со строками `status:` (без трейлеров `Lease:`/`Session:`, автор ≠ `owner`).
Для проверки гейтов в MR задайте в GitLab переменную CI `SDD_GATES_MODE=mr`. Она включает джоб
`sdd-gates` (`sdd gates check`). Code owner approval по `CODEOWNERS` доступен в GitLab Premium/Ultimate.
Чтобы после слияния передать в координацию события `spec_status`, на обновлённой основной ветке
запустите `sdd gates emit --base <SHA-до-слияния> --head <SHA-слияния>` вручную или настройте отдельный джоб.

Базовый CI в `.gitlab-ci.yml` проверяет процесс и трейлер `spec:` в коммитах MR с кодом.
Контракт координации проверяйте отдельно командой `sdd test conformance` на локальном стенде.

## Одиночная работа

В одиночной работе интегратор — это вы, и готовую задачу агента в main вливаете сами.
Для самоодобрения в режиме `approvals` используйте флаг --self. В режиме `mr` нужен другой ревьюер.
Агент в main не вливает никогда, а без хостинга нет и кнопки Merge.
Без хостинга нет и MR для документов спеки: созданное sdd new, правки гейтуемых документов до гейта и записи
sdd approve вы коммитите прямо в main и пушите в remote, спеку с одобренным планом — до claim (так же и в
команде без хостинга). Запрет работать на main (SDD/AGENTS.md, Branching & Merge; SDD/skills/rebase-mr.md,
«Ветки задачи») — о ветках задач; документы спеки без хостинга идут в main.

```bash
sdd approve <ID> gate2 --by <имя> --self   # --by — ваше имя, оно же owner спеки; запись помечается self-approved;
                                           # так же prd, gate1, gate3, gate4, agents и registry
sdd integrate spec/<id>/T-NN --dry-run     # что влилось бы: коммиты, лизы, цели; без merge
sdd integrate spec/<id>/T-NN               # на чистом main: merge → validate --fix → task done → docs-коммит
```

Если команда работает с общим репозиторием, назначьте одного интегратора.
Событие `merged`, статус слияния в очереди и обновление графа могут появиться до отправки коммитов
на сервер. После `--post-merge` слияние уже может быть на сервере, а отметки задач ещё только
в локальном коммите. Проверьте результат команды, отметки задач и журнал.
Перед выдачей следующей задачи отправьте изменения командой
`git push <remote> main` и сравните результат
`git rev-parse main` с первым полем ответа `git ls-remote <remote> refs/heads/main`.
Вместо `<remote>` укажите имя удалённого репозитория, вместо `main` — имя основной ветки.

Если отправка не удалась, ответ пуст или хеши различаются, приостановите выдачу задач.
Сверьте историю веток, отметки задач и журнал с лентой координации и графом. Согласуйте
расхождения и повторите проверку. При работе без удалённого репозитория достаточно местной проверки.

Ветка quick-спеки — spec/<id> без номера задачи. Запускают из чекаута с чистым main, а не из worktree задачи.
Пункты DONE спеки отмечаете [x] вы, на main после влития и до gate4: у quick-спеки integrate отметок не ставит,
а gate4 оставляет вам. Хеш одобрения отметки не считает, поэтому одобренную спеку они не сбрасывают.

## Ссылки

Инструкции агенту — `AGENTS.md` → `SDD/AGENTS.md`. Контракт координации — `docs/coordination-contract.md`,
схема графа — `docs/graph-schema.md`, отложенное — `docs/future.md`. Несколько копий агента на одной
машине координируются через одну БД, если у каждой свой `holder`: копии из одного каталога под
одним именем агента — один holder (имя агента и порядок его источников — `AGENTS.md`).
"""
# Числа портов в блоке «Старт» — из той же константы, что пишет `init`: блок сверяется с подсказкой `init.run`
# построчно, и литерал здесь разошёлся бы с ней на первой же смене чисел. f-строка не годится: в строке
# PowerShell стоят фигурные скобки.
for _var, _port in PROJECT_STAND_PORTS.items():
    README = README.replace(f"@{_var}@", str(_port))
del _var, _port

FUTURE = """# Отложенные направления развития

> Здесь — **отложенное этого проекта**, и только его: из шаблона файл приезжает пустым намеренно.
> Принцип: **ничего не добавляется впрок** — только под реальный запрос или сигнал масштаба.
> Записывайте сюда, *что* и *при каком триггере* добавить; заводите спеку нужного класса, когда триггер сработал.

| Направление | Триггер |
|---|---|
"""


def _put(root: Path, rel: str, text: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")


# Имена, которых копия источника не несёт: кеши инструментов и байткод.
_COPY_IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", ".ruff_cache", ".*_cache")


def _copy(src: Path, root: Path, rel: str) -> None:
    """Копия несёт содержимое источника, но не его режим: файл шаблона получает режим нового файла, равный
    записанному в git. `copy2` (и `copytree` по умолчанию) переносит режим источника — исполняемость `githooks/*`,
    атрибут «только чтение», — и копия расходилась бы с записанной, хотя байты те же и `template check` этого не видит.
    Под суждением коммита источник копируется из дерева прогона: шаблон обязан сходиться с тем, что уходит в коммит,
    а не с диском."""
    dst = root / rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    if sdd.judged_tree() is not None:
        _copy_from_tree(src, dst)
    elif src.is_dir():
        shutil.copytree(src, dst, ignore=_COPY_IGNORE, copy_function=shutil.copyfile)
    else:
        shutil.copyfile(src, dst)


def _copy_from_tree(src: Path, dst: Path) -> None:
    """Копия источника функциями дерева прогона: те же пропуски имён, что у `copytree` в `_copy`, и только байты —
    у копии режим нового файла, как у `copyfile`. Каталог назначения не должен существовать, как у `copytree`."""
    if not sdd.is_dir(src):
        dst.write_bytes(sdd.read_bytes(src))
        return
    dst.mkdir()
    names = [p.name for p in sdd.iterdir(src)]
    skipped = _COPY_IGNORE(str(src), names)
    for name in names:
        if name not in skipped:
            _copy_from_tree(src / name, dst / name)


def build(root: Path) -> int:
    """Собрать шаблон в каталог root из репозитория платформы (sdd.REPO/SDD)."""
    S, R = sdd.ROOT, sdd.REPO
    if not sdd.exists(S / "AGENTS.TEMPLATE.md"):
        raise RuntimeError(
            tr("core.template.build.1", "sync запускается в репозитории платформы (нужен SDD/AGENTS.TEMPLATE.md)")
        )
    for src, rel in TEMPLATE_COPIES:  # один список — и для сборки, и для pre-commit
        if src.startswith("SDD/"):
            _copy(S / src[4:], root, rel)
    # уроки платформы — не уроки нового проекта: в шаблон уходит только шапка (до первого ---)
    lessons = sdd.read_text(S / "memory/lessons.md", encoding="utf-8")
    head = lessons.split("\n---\n", 1)[0].rstrip("\n") + "\n---\n"
    _put(root, "SDD/memory/lessons.md", head)
    _put(root, "SDD/specs/INDEX.md", sdd.SPECS_INDEX_HEADER + sdd.SPECS_INDEX_EMPTY_HINT)
    _put(root, "SDD/adr/INDEX.md", sdd.ADR_INDEX_HEADER + sdd.ADR_INDEX_EMPTY_HINT)
    _put(root, "SDD/specs/constitution.md", CONSTITUTION)
    _put(root, "SDD/specs/architecture.md", ARCHITECTURE)
    _put(root, "SDD/specs/resources.md", RESOURCES)
    for src, rel in TEMPLATE_COPIES:
        if not src.startswith("SDD/"):
            _copy(R / src, root, rel)
    compose = sdd.read_text(R / "docker-compose.yml", encoding="utf-8")
    name = (
        sdd.config().get("project", {}).get("name") or sdd.project_name()
    )  # имя из sdd.toml, не из SDD_PROJECT (CI/e2e переопределяют env)
    _put(
        root,
        "docker-compose.yml",
        compose.replace(f"{name}-graph-db", "{{PROJECT}}-graph-db").replace(f"{name}-coord-db", "{{PROJECT}}-coord-db"),
    )
    _put(root, "sdd.toml", SDD_TOML)
    _put(root, "dot.mcp.json", MCP_JSON)
    _put(root, "dot.env", DOT_ENV)
    _put(root, "README.md", README)
    _put(root, "docs/future.md", FUTURE)
    n = 0
    for p in root.rglob("*"):
        if p.is_file():
            n += 1
            b = p.read_bytes()
            if b"\r\n" in b:
                p.write_bytes(b.replace(b"\r\n", b"\n"))
    return n


def sync() -> int:
    sdd.setup_stdout()
    tmp = Path(tempfile.mkdtemp(prefix="sdd-template-"))
    try:
        n = build(tmp)
        if TEMPLATE.exists():
            shutil.rmtree(TEMPLATE)
        shutil.copytree(tmp, TEMPLATE)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(tr("core.template.sync.1", "Шаблон пересобран: {TEMPLATE} ({n} файлов)", TEMPLATE=TEMPLATE, n=n))
    return 0


# Кеши инструментов: сверка не видит их ни с одной стороны.
_DIFF_IGNORE = ("__pycache__", ".ruff_cache", ".pytest_cache", ".mypy_cache")


def _names(path: Path, judged: bool = False) -> dict[str, str]:
    """Имена каталога сверки по порядку: форма сравнения имени (`normcase`) → имя, как их сопоставляет
    `filecmp.dircmp`. `judged` — каталог читается функциями дерева прогона, иначе с диска."""
    found = sdd.iterdir(path) if judged else path.iterdir()
    names = sorted(p.name for p in found if p.name not in _DIFF_IGNORE)
    return {os.path.normcase(x): x for x in names}


def _kind(path: Path, judged: bool = False) -> str | None:
    """«dir», «file» или None — ни то ни другое (как у `os.stat`, за ссылкой): такое имя не сверяется."""
    if judged:
        return "dir" if sdd.is_dir(path) else "file" if sdd.is_file(path) else None
    return "dir" if path.is_dir() else "file" if path.is_file() else None


def _content(path: Path, judged: bool = False) -> bytes:
    return sdd.read_bytes(path) if judged else path.read_bytes()


def _diff(a: Path, b: Path, rel: str = "", judged: bool = False) -> list[str]:
    """Расхождения сборки `a` с шаблоном `b` — строки отчёта `check` по правилам `filecmp.dircmp`: лишнее в шаблоне,
    недостающее, отличающиеся файлы, затем вглубь общих каталогов; скрытые имена (с точки) лишними и недостающими не
    называются; имя, которое с одной стороны файл, а с другой каталог, не сверяется. Сборка — всегда диск: это выход
    `build`, а не коммит. `judged` — шаблон `b` читается функциями дерева прогона, иначе с диска."""
    left, right = _names(a), _names(b, judged)
    out = [
        tr(
            "core.template._diff.1",
            "только в шаблоне: {rel}{x}",
            rel=rel,
            x=x,
        )
        for k, x in right.items()
        if k not in left and not x.startswith(".")
    ]
    out += [
        tr(
            "core.template._diff.2",
            "нет в шаблоне: {rel}{x}",
            rel=rel,
            x=x,
        )
        for k, x in left.items()
        if k not in right and not x.startswith(".")
    ]
    dirs = []
    for k, x in left.items():
        if k not in right:
            continue
        kind = _kind(a / x)
        if kind is None or kind != _kind(b / x, judged):
            continue
        if kind == "dir":
            dirs.append(x)
        elif _content(a / x) != _content(b / x, judged):
            out.append(tr("core.template._diff.3", "отличается: {rel}{x}", rel=rel, x=x))
    for d in dirs:
        out += _diff(a / d, b / d, f"{rel}{d}/", judged)
    return out


def check(committed: Path | None = None) -> int:
    """Свежая сборка шаблона против шаблона: 1 — шаблон отстал. Без `committed` — шаблон пакета, который исполняется
    (`sdd template check`). `committed` — каталог шаблона, который уходит в коммит: он читается функциями дерева
    прогона, как и источники сборки, поэтому под суждением коммита обе стороны сверки — из индекса, а не одна с
    диска или из пакета."""
    sdd.setup_stdout()
    tmp = Path(tempfile.mkdtemp(prefix="sdd-template-"))
    judged = committed is not None
    side = committed if judged else TEMPLATE
    try:
        build(tmp)
        if not (sdd.exists(side) if judged else side.exists()):
            print(tr("core.template.check.1", "шаблон отсутствует — sdd template sync"))
            return 1
        diffs = _diff(tmp, side, judged=judged)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if diffs:
        print(tr("core.template.check.2", "Шаблон отстал от файлов процесса — sdd template sync:"))
        for d in diffs:
            print(f"  {d}")
        return 1
    print(tr("core.template.check.3", "Шаблон актуален."))
    return 0


def run(args) -> int:
    try:
        return sync() if args.template_cmd == "sync" else check()
    except RuntimeError as exc:
        print(f"[ERROR] {exc}")
        return 1


def register(sub) -> None:
    p = sub.add_parser(
        "template",
        help=tr("core.template.register.1", "шаблон нового проекта: sync (пересобрать) | check (актуален ли; для CI)"),
    )
    s = p.add_subparsers(dest="template_cmd", required=True)
    s.add_parser("sync")
    s.add_parser("check")
    p.set_defaults(func=run)
