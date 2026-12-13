# Схема графа знаний SDD

> Граф — **производный индекс** над SDD-артефактами. Источник истины — файлы
> (`prd/core.md`, `specs/`, `adr/`, реестр ресурсов `specs/resources.md`). Граф
> пересобирается с нуля командой `sdd graph ingest` (полный rebuild — инкрементальных
> апдейтов и миграций нет по построению); после влития в default-ветку его пересобирают той же
> командой.
>
> Пишет граф только копия, где запись включена: `sdd graph enable` (метка `.sdd/graph-enabled` — корень копии
> и имя машины, вне git). Клон, worktree и копия каталога разрешения не несут; читать граф (MCP,
> `sdd graph status`) можно из любой копии. Исключение одно — `sdd graph ingest --host <хост>`: разрешение
> одной команды, метку оно не спрашивает.
>
> Экстракция **полностью детерминированная** (frontmatter, таблицы, шапки ADR,
> синтаксис ссылок SDD). Никакой LLM-экстракции — ноль шума. Ссылки собираются по
> прозе документа: пример в блоке кода и текст в HTML-комментарии ссылкой не считаются
> (`common.prose_of`).
>
> Координационное состояние (claim'ы, lease'ы) в графе **не живёт** — это координация
> (Postgres, `sdd coord`). И `ready()` графом **не пользуется**: кандидаты считаются по
> реестру ресурсов и store (`compute_ready` → `resource_dependents` + `footprint`).
> Граф отвечает на `impact`/`why`/`history`/`trace`/`orphans`/`lessons`, и только.
>
> Перечень меток и типов рёбер ниже обязан совпадать с тем, что строит `Model.build`. Числа узлов
> и рёбер здесь не приводятся — они меняются с каждым ingest.

## Принцип эволюции схемы

**Класс узлов или рёбер добавляется тогда, когда появился реальный запрос,
проходящий через него, — и никогда впрок.** В схему включён `Task`, потому что
сработал триггер: координации нужен межспековый запрос «какие задачи трогают
ресурс X прямо сейчас».

Сознательно НЕ в графе (и почему):
- **approvals/** — процессуальные записи, не знания.
- **Тела документов** — граф хранит связи и однострочные выжимки; полный текст
  читается из файла по свойству `source`.
- **Структура кода** — добывается grep'ом в момент запроса.
- **Сессии, lease'ы, claim'ы** — эфемерное состояние координации.

## Запросы, ради которых граф существует

| Запрос | Путь по графу |
|---|---|
| **Impact**: меняем ресурс X — что затронуто? | `(Resource)<-[:DEPENDS_ON*0..]-(Resource)<-[:USES]-(Spec\|Task)` |
| **Why**: почему система устроена так? | `(ADR)-[:RELATES_TO]->(Spec)-[:ORIGINATES_FROM]->(KPI\|Persona\|Incident\|…)`; для ресурса к цепочкам добавляются **прямые ADR о ресурсе** `(ADR)-[:CONCERNS]->(Resource)` — рядом с цепочками, а не вместо них |
| **History**: что решали про X, что отменено? | цепочка `(ADR)-[:SUPERSEDES]->(ADR)`, `(ADR)-[:CONCERNS]->(Resource)` |
| **Reverse trace**: KPI депрекейтнут — что повисло? | `(KPI {status:'deprecated'})<-[:ORIGINATES_FROM]-(Spec {status:'approved'})` |
| **Orphans** | отсутствие `ORIGINATES_FROM` к активным узлам; approved без `USES` |
| **Ready (обзор глазами)** | `(Spec {status:'approved'})-[:HAS_TASK]->(Task {state_hint:'open'})` без открытых `DEPENDS_ON`. Этот вопрос граф отвечать умеет, но `ready()` его графу не задаёт — кандидатов считает координация по реестру ресурсов; строка здесь про обзор, не про путь планировщика |

## Узлы

Ключ узла — стабильный SDD-ID. Каждый узел несёт `source` — путь к файлу-первоисточнику.

| Label | Ключ `id` | Первоисточник | Свойства |
|---|---|---|---|
| `Spec` | `feat-login-flow` (`<type>-<slug>`) | frontmatter главного дока | `type, class, status, plan_status, owner, uid, seq, created, title, source` |
| `Requirement` | `feat-login-flow#REQ-01` | таблицы требований главного дока; виды строк — `REQ`, `NFR`, `AIQ` (единый список `REQ_KINDS` в ядре) | `local_id, kind, text, priority, source` |
| `Task` | `feat-login-flow#T-03` | `tasks.md` | `local_id, priority, text, state_hint (open/done), parallel, source` |
| `Resource` | `cmp:auth-service` (`kind:name`) | реестр в `specs/resources.md` | `kind, name, responsibility, owner, status, source` |
| `ADR` | `ADR-<file-stem>`: `adr/20260829-slug.md` → `ADR-20260829-slug` | шапка `adr/*.md` | `title, status, date, decision, source` |
| `KPI · Persona · NonGoal · Principle · Constraint · Risk · OpenQuestion` | `KPI-01` … | таблицы `prd/core.md` | `text, status, source` |
| `Initiative` | `prd/initiatives/<файл>` | frontmatter чартера | `title, status, source` |
| `Incident` | `incident:<id>` | `origin:` ops/fix-спек | `source` |
| `Lesson` | `L-<дата>-<hash6(title)>` | `memory/lessons.md` | `date, title, kind, keywords, text, source` |
| `Meta` | `_meta` | ingest.py | `schema_version, ingested_at, root, fingerprint, building` |

## Рёбра

| Ребро | Откуда парсится |
|---|---|
| `(Spec)-[:ORIGINATES_FROM]->(KPI\|Persona\|NonGoal\|Initiative\|Incident\|…)` | `origin:` во frontmatter |
| `(Spec)-[:CONTAINS]->(Requirement)` | таблицы требований главного дока |
| `(Spec)-[:USES]->(Resource)` | `resources:` во frontmatter plan.md (spec.md для quick) |
| `(Spec)-[:HAS_TASK]->(Task)` | строки `tasks.md` |
| `(Task)-[:DEPENDS_ON]->(Task)` | `(deps: T-NN)` |
| `(Task)-[:USES]->(Resource)` | `(resources: kind:name)` задачи, иначе ресурсы спеки |
| `(Task)-[:SATISFIES]->(Requirement)` | `→ REQ-NN` |
| `(Requirement\|Spec)-[:REFERENCES]->(Requirement)` | `<spec-id>#REQ-NN` (а также `#NFR-NN`, `#AIQ-NN`) в прозе (только существующие ID) |
| `(Resource)-[:DEPENDS_ON]->(Resource)` | колонка «Зависит от» реестра |
| `(ADR)-[:SUPERSEDES]->(ADR)` | `Supersedes:` в шапке ADR |
| `(ADR)-[:RELATES_TO]->(Spec)` | упоминание ID спеки в ADR + таблица Architecture Decisions в plan.md |
| `(ADR)-[:CONCERNS]->(Resource)` | упоминание `kind:name` в прозе ADR, **и** колонка ADR строки реестра — если файл `adr/<stem>.md` существует |
| `(Lesson)-[:RELATES_TO]->(Spec\|Resource)` | упоминание ID в тексте записи |

Ссылки на спеки распознаются **только по точному списку существующих ID**
(не по шаблону) — иначе slug-имена вроде `quick-start` давали бы ложные рёбра.
Битые ссылки не создаются молча и не остаются предупреждением: при любой из них ингест печатает первую и
**завершается кодом 1, ничего не записав** (ни в dry-run, ни в полном прогоне). Отдельный, более мягкий случай —
ссылка вида `<spec-id>#REQ-NN` на спеку, у которой требований нет вовсе: такая остаётся предупреждением
(«ссылка на несуществующее требование»), потому что чаще означает спеку без таблицы требований, а не опечатку.

Источник ссылок — **проза**: `prose_of()` снимает и блоки кода, и HTML-комментарии, поэтому ID внутри
` ``` ` и внутри `<!-- … -->` рёбер не создают.

## Темпоральность

Отдельного темпорального движка нет — история закодирована самим SDD:
статусы никогда не удаляемых строк, append-only ADR с `SUPERSEDES`,
`created`/`date`, `uid` (uuidv7 — сортируется по времени создания).

## Соглашения

- Имя графа в FalkorDB = `[project].name` из `sdd.toml` (переопределяется `SDD_PROJECT` / `--graph`).
- Ингест идемпотентен: `DROP` графа → полная пересборка → индексы по `id`.
- `Meta.schema_version` = 1 (`graph_status`).
- `Meta.building` = true, пока идёт заливка графа, и false по её концу. Узел существует ВСЁ это время: на медленном пути (FalkorDB без `GRAPH.COPY`) граф очищается и наполняется секундами, и без флага `graph_status` отвечал бы «граф пуст» — ответ про несуществующий граф вместо строящегося, а отметка свежести у прочих тулов исчезала бы совсем. На время заливки узел несёт отметку ПРЕЖНЕЙ сборки, чтобы читатель видел последнюю известную, а не пустоту.
- Любое изменение схемы = правка `sdd graph ingest` + этот файл + `rebuild`. Миграций нет.
- Графовая БД — за тонким openCypher-слоем (функция `q()` графового слоя): FalkorDB
  сейчас; Apache AGE / LadybugDB — по bake-off.
