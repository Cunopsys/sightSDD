# COORDINATION v0.11 — контракт координации агентов

[README проекта](../README.md) · In the source distribution, open this link for the English guides.

> Статус: draft · v0.11.
> Reference-бэкенд: PostgreSQL (reference-реализация в пакете координации). Любой другой бэкенд обязан проходить `sdd test conformance`.

## 1. Назначение

Единственная точка атомарности в платформе: «кто что делает прямо сейчас» и «что сделано, но ещё
не смержено». Файлы SDD — истина о *намерении* и о *закоммиченном* исполнении; этот контракт —
истина о *текущем* исполнении. Граф знаний — производный индекс. Кандидатов `ready()` вычисляет
по файлам SDD и данным координации без обращения к графу.

Не входит в контракт: знание (ADR, спеки, уроки), содержание артефактов,
запись в git.

## 2. Операции

```
allocate(namespace, kind, idempotency_key?, floor?)
                                                 -> { id: uuid, seq: int }   seq > floor (репозиторий с историей seq в новом проекте)
claim(target, holder, ttl_s?, intent?, resources?, idempotency_key?,
      footprint?: { expanded[], source: derived | declared, unjudged? })
                                                 -> { ok: true, lease_id, expires_at, prev_lease_id?, warning?, blocked_by?,
                                                      footprint_source?, footprint_unjudged?, resources_warning? }
                                                  | { ok: false, held_by, intent, expires_at }
                                                  | { ok: false, blocked_by: [ { target, holder, overlap[] } ], hint }
renew(lease_id, holder, ttl_s?, idempotency_key?)
                                                 -> { ok: true, expires_at } | { ok: false, reason: lost | unknown }
release(lease_id, holder, outcome, note?, force?, by?, idempotency_key?)
                                                 -> { ok } | { ok: false, reason: lost | unknown }   outcome ∈ done | abandoned | failed | handed_off
list(project, holder?, prefix?)                  -> [ lease ]   каждая lease несёт `renewed_at`, `renew_age_s`, `renew_stalled`
changes(project, cursor, limit?)                 -> { events[], next_cursor, oldest_cursor, resync? }
ready(project, holder?, class?, spec?, limit?, footprint?, explain?, explain_limit?)
                                                 -> { candidates[], chain_ready[], excluded[], excluded_total,
                                                      held_by_me[], completed_pending[], footprint_mode,
                                                      tree: { sha, ref, lag_commits, lag }, why? }
emit(project, kind, target?, payload?, idempotency_key?)
                                                 -> { ok, cursor }   kind ∈ decision | spec_status | resource_changed | merged (target = branch:<name>) | refusal (target = rule:<слаг>) | remark (target = spec:<id>, payload — запись замечания)
settle_completed(project, targets[], idempotency_key?) -> { ok, cleared[] }   снять `completed` целей, отмеченных `[x]` в `main` (пост-merge половина интеграции, ключ `settle:merged:<sha>`)
gc(project?, days?, stale_minutes?, daily?, settle_targets?)
                                                 -> { leases_expired, completed_deleted, mrs_reclaimed, events_deleted, idempotency_deleted, projects[] }
                                                  | daily: { ran: true, settled[], completed_deleted, events_deleted, …, completed_pending, completed_oldest_s }
                                                  | daily: { ran: false, last_run, completed_pending, completed_oldest_s }
                                                    janitor + retention; `days` — горизонт событий (иначе `[coord] events_retention_days`,
                                                    по умолчанию 30); суточный режим (`daily`) — шаг `sdd integrate`, не чаще раза в сутки
                                                    на проект: снимает записи `completed` целей `settle_targets` (отмеченных в main) и
                                                    ставит метку прохода; ручной вызов метку не читает и не трогает
abandon_completed(project, target, by, note?, idempotency_key?)
                                                 -> { ok, target, cleared: true, from_holder, by } | { ok, target, cleared: false }   снять запись `completed` цели от имени
                                                    человека (`sdd coord abandon-completed <target> --by <name>`); пустой `by` — отказ клиента;
                                                    записи нет — `cleared: false`, события нет
has_release(project, target)                     -> bool                  завершение зафиксировано: completed ∪ released{done} (проверка существования)
done_lease_ids(project, target)                  -> [ lease_id ]          lease_id всех released{done} по цели — только события (см. «Сверка task done»)
lease_by_id(project, lease_id)                   -> { target, holder, expires_at } | null   ЖИВАЯ лиза по id (срок считает БД)
lease_predecessors(project, target)              -> { lease_id: prev_lease_id }  цепочка пере-claim из событий `claimed`
release_fact(project, lease_id)                  -> { outcome, from_holder, released_by } | null  был ли `released` ИМЕННО
                                                    этой лизы: строки лизы нет ни при освобождении, ни при истечении, и
                                                    различает их только событие. Владелец = `from_holder` (его кладёт
                                                    `force`: так интегратор закрывает лизу агента пост-merge), иначе
                                                    эмитент `released_by` — при самоосвобождении это он и есть
targets_for_leases(project, lease_ids)           -> { lease_id: target }  обратное: цели ветки по трейлерам `Lease:` её коммитов (`sdd integrate`); только события
```

### Цели (`target`)

| Префикс | Значение | Footprint | Кто клеймит |
|---|---|---|---|
| `task:<spec-id>#T-NN` | задача из tasks.md | `(resources:)` задачи или ресурсы спеки | агент перед выполнением |
| `spec:<spec-id>` | вся спека (quick — единственная единица работы; standard — единственный писатель документов) | ресурсы спеки | агент (quick) / автор спеки |
| `resource:<kind>:<name>` | ресурс целиком (ops-операции, миграции) | сам ресурс | ops/devops-сессии |
| `slug:<spec-id>` | резерв имени спеки до merge (TTL 7 дней) | — | `sdd new` |

Для `claim` сервис выводит footprint задачи или спеки по общей истории `<remote>/<default>`. Явный `resources` переопределяет список.
TTL по умолчанию для `claim` — `lease_ttl_s` профиля класса спеки цели, иначе `SDD_LEASE_TTL`, `[coord].lease_ttl` или 900 секунд в порядке приоритета. `renew` без явного TTL сохраняет окно самой лизы.

### Holder

`org/team/user/agent/session` — форма идентификатора сессии, совместимая с путём SPIFFE.
По умолчанию он имеет вид `local/<host>/<user>/<agent>/<session>`. Идентификатор сессии
в `.sdd/session` сохраняется между процессами и рестартами одного чекаута. Задать holder целиком
можно через `--holder` или `SDD_HOLDER`. Для обычных `claim`, `renew` и `release` требуется
определённое имя агента или явно заданный holder. Сервис v0.x не проверяет подлинность holder.
Аутентификация вызывающего вне этого контракта.

## 3. Гарантии

| Свойство | Требование к бэкенду |
|---|---|
| **Атомарность `claim`** | линеаризуемый create-if-absent на ключ `(project, target)`: из N параллельных claim'ов успешен ровно один (C1, C7) |
| **Lease** | серверные часы (`clock_timestamp()`, не время начала транзакции); после `expires_at` цель свободна без `release` и в ответах не видна; строку истёкшей lease удаляет только `gc` или `claim` этой же цели — событие `expired` публикуется в той же транзакции, одно на lease; `renew` истёкшего — holder'ом или чужим — → `lost` без удаления (C2, C3, C39) |
| **Lease-дисциплина** | пока holder продлевает — цель не отдаётся; после истечения срока — отдаётся, а его `renew` → `lost` (C10) |
| **Видимость продлений** | `renewed_at` — время ПОСЛЕДНЕГО продления (при выдаче лизы заполняется вместе с `acquired_at`, но значения могут немного различаться. Колонка `NOT NULL DEFAULT clock_timestamp()`). Читатели отдают производные в ДВУХ формах: `list` — построчно (`renew_age_s` — секунд с последнего продления, `renew_stalled` — разрыв больше `ttl/3`), `status` — числом `renew_stalled` рядом с `active_leases`. Поля про ПРОДЛЕНИЕ, а не про истечение: запас до конца лизы читается из `expires_at`, и поэтому они НЕ сворачиваются в одно «здоровье лизы». `renew_stalled` **совещателен** — лизу не отменяет, на `ready`, `claim` и отказы не влияет. Порог берётся из ttl САМОЙ лизы (`expires_at - renewed_at`, то есть ttl последнего продления), а не из умолчания клиента: иначе на лизе с длинным ttl признак поднимался бы на штатно работающем продлевателе. Величина считается по часам ЧИТАТЕЛЯ и при расхождении его часов с БД смещается на эту разницу; точное время продления даёт `renewed_at` |
| **Повторный claim своим holder'ом** | = `renew` (ok, тот же lease_id), не конфликт |
| **Пересечение следа при `claim`** | модель двухчастная, и обе половины — часть контракта, а не свойство реализации. Отказ вызывает **прямое пересечение** — заявленные ресурсы цели ∩ `resources` живой лизы ДРУГОГО holder'а; ответ `{ ok: false, blocked_by: [{target, holder, overlap}], hint }` несёт те же данные, что `ready` печатает в `blocked_by`. **Пересечение только через зависимости** (режим `dependents`, вход `expanded`) лизу НЕ отменяет: она выдаётся, а ответ несёт `warning` с теми же данными — отказ по зависимостям блокирует всю параллельную работу, то есть цена ошибки выше цены пропуска. Сравнение идёт в ТОЙ ЖЕ транзакции, что вставка лизы: проверка стоит в точке решения, а не в советчике, и гарантия верна ПРИ ВКЛЮЧЁННОЙ сериализации мутаций проекта (`pg_advisory_xact_lock` на имя проекта). Конфликтующих строк в момент чтения не существует, поэтому построчной блокировкой этот `SELECT` защитить нельзя: с выключателем `SDD_COORD_NO_LOCK` две одновременные заявки на РАЗНЫЕ цели с пересекающимся следом проходят обе. Выключатель предназначен тестам; вне тестовых проектов контракт его не запрещает, но гарантии без сериализации не даёт. **Следствие для параллельной работы:** две задачи ОДНОЙ спеки заявляют один и тот же след (ресурсы объявляет план спеки), поэтому второй `claim` — прямое пересечение и отказ; `ready` советует то же. Параллельно внутри спеки работают только с СУЖЕННЫМ следом: строки `(resources: …)` в `tasks.md` (действуют после влития спеки) или явный `--resources`. **Двустороннее расширение следа — правило контракта, общее обоим входам,** а не свойство советчика: и `ready`, и `claim` считают след расширенным по ОБЕ стороны — свою и живой чужой лизы, — в режиме, который называет `footprint_mode()`. При `none` расширение выключено, но прямое пересечение при `claim` проверяется и в этом режиме. **`ready` намеренно СТРОЖЕ решения в половине «только по зависимостям»:** цель он не предлагает вовсе, тогда как `claim` её выдаёт с предупреждением. Пример: при живой лизе на `cmp:root` цель на `cmp:leaf` (зависит от root) у `ready` — `blocked_by`, у `claim` — лиза плюс `warning`. Асимметрия ВЕРДИКТОВ сознательная: советчик вправе быть осторожным, а отказ по зависимостям в точке решения блокировал бы всю параллельную работу. Сведение вердиктов к одному контракт не требует. |
| **Источник следа** | payload события `claimed` и ответ о выдаче новой лизы `claim` несут `footprint_source` (`derived` — след выведен из общей истории, `declared` — заявлен вызывающим) и, когда общую историю прочитать НЕ УДАЛОСЬ вовсе (нет git, нет ссылки `<remote>/<default>`), `footprint_unjudged` с причиной. Неспособность судить — не расхождение: на неявном пути она остаётся отказом (пустой footprint никого не блокирует), на явном пути невозможность сверки сама по себе выдаче не мешает, потому что заявленный список от общей истории не зависит, а `claim --resources` зовут именно там, где полноценного git нет. Признак лежит в данных, а не только в stderr: предупреждение умирает с процессом, а лиза переживает его и читается соседями |
| **Цепочка пере-claim** | `claim` той же цели тем же holder'ом при перехвате ещё не удалённой истёкшей лизы кладёт `prev_lease_id` в payload события `claimed` и в ответ. Чужая истёкшая лиза предшественником НЕ становится. Сверка отметок (`sdd task done`, `integrate`) принимает коммит с трейлером `prev_lease_id:` только если цепочка это подтверждает: среди событий `claimed` есть запись, где закрытая `release(done)` лиза называет этот id своим предшественником. Схема БД полем не растёт — payload по контракту свободной формы |
| **`renew`/`release` чужого lease** | `reason: unknown` + `held_by`; истёкшего/перезахваченного — `lost` (строка перечитывается под lock'ом); передача — только `release(force, by)` от имени человека |
| **Завершение до merge** | `release(done)` фиксирует цель (`task:`/`spec:`) в `completed`; `ready()` исключает её, пока `[x]`/`done` не увидит **другой** holder (свой файл автора не считается) (C11, C20); по возрасту запись не снимается нигде — ни в `ready()`, ни сборщиком (C53). `release(abandoned\|failed)` **тем же holder'ом** снимает его запись `completed` по цели в той же транзакции (`completed_cleared: true` в событии `released`); чужая запись и `handed_off` её не трогают (C31). **abandon ≠ undo**: прежние события `released{done}` остаются и по-прежнему удовлетворяют сверку `task done` — брошенная после `done` цель отметится по старому lease; интегратора предупреждает `warnings[]: stale_release` в `integrate`/`--dry-run`/`--check` **Снятие фактом гейта (v0.7, C36/C37):** запись цели `spec:` снимает публикация `spec_status done` в той же транзакции под lock'ом проекта, если `payload.source == "ci"` (`sdd gates emit` после merge гейт-коммита) или holder события ≠ holder записи (`sdd approve` в approvals); holder — сессия чекаута (`.sdd/session`, uuid7), не человек: событие из той же сессии, что и запись, ничего не снимает (C20 сохраняется). Запись цели `task:` снимает `settle_completed` пост-merge половиной интеграции после `[x]` в `main`. Чужой `ready`/`status` с отметкой в своём дереве и суточный проход сборщика по отметкам в `main` (C54) — тоже факты; запись, которую не снял ни один факт, снимает человек (`abandon_completed`, C55), а её возраст виден в `status` (`completed_oldest_s`) |
| **Цепочка holder'а** | dep, лежащая в `completed` от **того же** holder'а (его ветка ещё не смержена), открывает зависимую цель только ему — `ready().chain_ready[]` (`chain_on`, те же фильтры claimed / completed_pending / blocked_by); другим holder'ам цель остаётся `deps_open` до `[x]` в файле; `candidates[]` не меняется (C31) |
| **Сверка `task done`** | Интегратор (`sdd task done`) сверяет `Lease:` коммита спеки в `main` с `done_lease_ids(target)` по событиям `released` с исходом `done`. Совпадения по цели `task:<spec-id>#T-NN` достаточно. Для цели `spec:<spec-id>` тот же коммит должен называть и нужную задачу этой спеки. Если прямого совпадения нет, возможна подтверждённая цепочка `prev_lease_id:`. `has_release` показывает лишь факт завершения. События цели с записью `completed` или с лизой сборщик хранит при любом возрасте (C52). После снятия записи и удаления старых событий список может опустеть. Если подтверждения нет, отметка `[x]` отклоняется. Явный обход `--force` оставляет след в `journal.md` (C29) |
| **`merged`** | событие интегратора после docs-коммита (`sdd integrate <branch>`): `target: branch:<name>`, `payload: {branch, merge_commit, commits[], targets[], leases[], skipped[]}` — `targets` отмечены `[x]` по сверке `Lease:`; клиент, чья спека/цель в `targets`, синхронизирует `main` в своём чекауте без ручного сигнала. CLI/MCP `emit` принимают `merged` только с `branch:`-target (C32) |
| **`remark`** | замечание ревьюера (`sdd remark add`/`resolve`): `target: spec:<id>`, `payload: {id: <spec>#<n>, spec, doc ∈ requirements\|plan\|tasks\|spec, req, text, by, to, state ∈ open\|accepted\|rejected, at, why?}`. Форму проверяет `check_emit` (пустой `text`/`to`, `rejected` без `why`, `id` чужой спеки — отказ). Текущее состояние = свёртка событий: `add` создаёт `open`, первый `resolve` закрывает, повторный игнорируется. `n` выдаёт `allocate(kind="remark:<spec>")` — счёт по увиденным событиям склеил бы одновременные `add`. Ответ свёртки несёт `since_cursor` (горизонт ленты, как `oldest_cursor` у `changes`: события открытых замечаний ниже него хранятся и в свёртку входят) и `orphan_resolves` (`resolve` без `add` — доказанная потеря). Булев признак полноты истории не входит в контракт: он не выводится из данных, доступных клиенту (`oldest_cursor` считается в глобальной нумерации `events.cursor`, а не по проекту), поэтому реализация бэкенда его не обязана и не должна отдавать (C35) |
| **`allocate`** | `id` глобально уникален (uuid), `seq` строго монотонен в (namespace, kind) и строго больше `floor`, пропуски допустимы (C4) |
| **`changes`** | без потерь при параллельных писателях: курсор = порядок коммитов (мутации проекта сериализуются); повтор с сохранённого курсора не теряет события; дубли допустимы (C5, C12). **Retention:** сборщик снимает события старше горизонта `[coord] events_retention_days` (по умолчанию 30; явный `sdd coord gc --days 30` сильнее), кроме событий целей с записью `completed` или с лизой, событий открытых замечаний и осиротевших `resolve` (`resolve` без `add` сборщик не трогает при любом возрасте: их читает `orphan_resolves`); закрытое замечание снимается целиком, когда все его события старше горизонта (C52). `oldest_cursor` — горизонт ленты: наибольший удалённый сборщиком курсор проекта плюс один, а не наименьший сохранённый; пока сборщик в проекте ничего не удалял и переход схемы горизонта не засеял, горизонт — наименьший курсор событий проекта (`0` — событий нет); хранимые события ниже горизонта отдаются. Сохранённый ненулевой курсор ниже наибольшего удалённого (`cursor < oldest_cursor - 1`) → `resync`: пересинхронизация по файлам и `list()`; курсор `oldest_cursor - 1` уже прочитал последнее удалённое событие и `resync` не получает (C27, C52); переход на схему 7 засевает горизонт прежним значением (C56) |
| **Полнота ответа `sync`** | `sdd sync` читает ленту до конца, но не больше `SYNC_MAX_PAGES` страниц за вызов. Страница короче эффективного размера `store.effective_page` означает конец ленты, даже если запрошенный `limit` превышает серверный предел. Если при достижении лимита страниц остались события, ответ содержит `behind` и код возврата 3. При выходе за горизонт хранения выдаётся `resync`. Этот признак проверяют по первой странице, поскольку курсор следующей страницы ниже горизонта возможен и при обычной разбивке на страницы. При первом запуске читается хвост ленты. Пропущенная часть обозначается `tail_only`. Числа отражают разницу курсоров, а не точное число событий проекта при разрывах глобальной нумерации. Для оценки остатка используется `stats.last_cursor`. При сохранённом курсоре и короткой странице без `resync` дополнительный запрос `stats` для этой оценки не нужен |
| **Janitor** | `gc` — единственный реап проекта: удаляет просроченные lease'ы (событие `expired`), истёкшие ключи идемпотентности и события старше горизонта (с исключениями строки «`changes`»), для проекта или всех проектов; записи `completed` по возрасту не снимает (C53), суточный режим вдобавок снимает записи целей, отмеченных в `main` (C54); ленивого реапа в чтениях нет (C27, C38) |
| **Чтения не пишут** | `list`, `changes`, `ready`, `status`, `read_state` и чтения событий (`has_release`, `done_lease_ids`, `lease_by_id`, `lease_predecessors`, `release_fact`, `targets_for_leases`) не меняют ни строк lease'ов, ни событий: reference-бэкенд выполняет их транзакцией `READ ONLY`, и запись из читающего пути — отказ, а не тихая мутация; `ready`/`status` при этом снимают осевшие `completed` (правило «Завершение до merge») отдельной мутацией (C38) |
| **Проектность lease** | `renew`/`release` чужого проекта (lease_id из другого namespace) → ошибка клиента; блокировка берётся только на проект lease'а (C28) |
| **`ready`** | детерминирован на одном снимке (файлы + lease'ы + completed); только кандидаты, не резерв; footprint учитывается для всех видов целей (C6, C13, C14) |
| **Граница доверия `emit`** | события жизненного цикла (`claimed`/`released`/`expired`/`allocated`) порождает только сам бэкенд (claim/release/реап/allocate): `emit` отвергает их `client_error` **на сервере**, не только в whitelist клиентов — поддельный `released{done}` не может попасть в сверку `task done` (C33) |
| **Идемпотентность** | `claim`, `renew`, `release`, `emit`, `allocate`, `settle_completed`, `abandon_completed`, `mr_enqueue` и `mr_transition` принимают `idempotency_key`; ключ project-scoped, живёт 24 ч; повтор с тем же ключом возвращает исходный ответ — в том числе отказ `ok:false` (для новой попытки — новый ключ); тот же ключ другой операцией → ошибка клиента (C8, C23) |
| **Перенос штампа прогона** | Воркер очереди перебазирует голову заявки, и `@sha` строки прогона после этого называет дерево, которого нет. Переписывание — ПЕРЕНОС, а не подмена: строка получает вид `… (перенос с @<исходный>) @<новый>`, и по журналу остаётся читаемым дерево, на котором прогон ШЁЛ. При повторных переносах сохраняется ПЕРВЫЙ sha: исходное дерево одно, переездов бывает много. Пометка стоит ПЕРЕД `@sha` потому, что проверка свежести требует sha в конце строки (`EVIDENCE_SHA_RE`), и заметка после него сделала бы штамп непрочитанным для условий `evidence:`. Ответчик ОДИН на оба вызывающих — воркер и `sdd task evidence --amend-sha` (`taskcmd.amend_evidence_sha`); второй экземпляр правила разошёлся бы с первым |
| **Переход заявки очереди** | `mr_transition` судится СОСТОЯНИЕМ: `expected_state` — состояние, которое вызывающий видел, когда решал делать переход; строка ушла под ним → отказ `state_moved`. Отказ ОТДЕЛЬНЫЙ от `bad_edge`, потому что ребро бывает законным и после чужого перехода (`tested → merged` разрешено, но вердикт решался по `enqueued`). Ключ идемпотентности называет ПОПЫТКУ, а не заявку: `mr:<id>:<state>:<attempts>:<holder>` (`worker.attempt_key`) — заход берётся из `attempts` строки, личность различает воркеров. Константа на заявку означала бы «один ответ на всех»: проигравший гонку получал бы из кэша чужой `tested ok` и вливал бы по чужому вердикту, а повтор после reclaim не делал бы перехода вовсе. Следствие правила «для новой попытки — новый ключ» выше, названное для очереди поимённо (C41, C51). **Три SHA заявки** (схема 6): `head_sha` — предъявленная при постановке, `tested_sha` — голова, на которой гейты ФАКТИЧЕСКИ шли (после rebase и переноса штампа), `merged_sha` — голова, которая ФАКТИЧЕСКИ влита (ответ fast-forward). Переход, который их не называет, прежних значений не затирает; `null` — законный ответ для заявок, закрытых до миграции, и подставлять вместо него `head_sha` нельзя: именно это расхождение поля и устраняют. `mr_report` показывает все три |
| **Снимок `ready`** | lease'ы и `completed` читаются одной транзакцией под lock'ом проекта — кандидаты считаются на согласованном состоянии (C25 — `held_by_me`, `explain_limit`) |
| **Схема** | DDL только явной командой (`sdd coord init`); версия штампуется только после проверки формы таблиц (PK); клиент при открытии сверяет версию и форму и отказывает с инструкцией (`mode: schema_mismatch`) при несовпадении (C22, C26); версия в БД **больше** версии кода → `SchemaError(newer)` при открытии и в `init` до любого DDL — `init` никогда не понижает версию, подсказка «обновите пакет», не `init` (C30) |
| **Устойчивость соединения** | При обрыве соединения операции с `_retrying` повторяются один раз после переподключения. Ошибки клиента (невалидный id/аргумент) не переводят сервис в режим деградации (C15) |
| **Соединения** | соединение принадлежит вызову: инструмент MCP, круг продления и проверка лизы хуком открывают его на время одного вызова и закрывают после ответа или ошибки. Ёмкость: сессия делает вызовы с частотой c, каждый держит соединение d; доля h сессий продлевает лизы кругом раз в τ, круг держит соединение d; коммиты идут с частотой b на сессию, проверка лизы держит соединение d_h. Среднее одновременных соединений λ(N) = N · (c · d + h · d / τ + b · d_h); предел пика при n опросах — наименьшее k, при котором n · P(Пуассон(λ) > k) ≤ 0,01. Закон верен до предела стенда по частоте подключений: выше него время вызова растёт с нагрузкой. Числа и предел стенда поставки — в README |
| **Деградация** | два исхода, и клиент их различает. Недоступный store после повторной попытки → явная ошибка и advisory-режим (C9). Исчерпание мест: store жив, а сервер отказывает соединению текстом `too many clients already`, `remaining connection slots are reserved`, `too many connections for role` или `too many connections for database` (все четыре — SQLSTATE 53300; при соединении код не отдаётся, поэтому признак — текст) → инструменты MCP и `sdd coord` отвечают `mode: saturated` (CLI — rc 2) без повтора соединения и без advisory-режима; совет — «координация жива, мест нет — повторите вызов через несколько секунд». Признак читает текст сервера: при нелатинских `lc_messages` исчерпание остаётся недоступностью (advisory) |

## 4. События (`changes`)

| kind | Когда | payload |
|---|---|---|
| `claimed` / `released` / `expired` | жизненный цикл lease (`renew` событий не порождает) | `lease_id, intent, resources, outcome, note`; при `force` — `by, from_holder`; от `abandon_completed` — `released` с `outcome: abandoned, by, from_holder, note, completed_cleared: true`, без `lease_id` |
| `allocated` | выделен seq (`target = seq:<kind>:<n>`) | `kind, seq` |
| `decision` | принят/изменён ADR (agent → `emit`, `target = ADR-<stem>`) | `summary, resources[]` |
| `spec_status` | смена статуса спеки (gate): в режиме approvals публикует `sdd approve` (holder `human/<by>`), в режиме mr — `sdd gates emit` после merge гейт-коммита (holder `ci/<CI_PIPELINE_ID>`; без `CI_PIPELINE_ID` на месте номера — `local`); ровно один источник на проект | `status, by, source: human \| ci, commit?, doc?`, `completed_cleared?` (v0.7: `done` от доверенного источника снял запись `completed`); ключ идемпотентности `spec_status:<commit12>:<spec>` — гейт-коммит в `mr`, sha256 строки заголовка записи в approvals |
| `resource_changed` | изменён реестр ресурсов/контракт (`target = kind:name`) | `summary, resources[]` |
| `merged` | интегратор после docs-коммита (`sdd integrate <branch>`; MR, уже смерженный кнопкой Merge, — `sdd integrate --post-merge <sha>`), `target = branch:<name>`; ключ `merged:<sha merge-коммита>`; рядом — `settle_completed` с ключом `settle:merged:<sha>` | `branch, merge_commit, commits[], targets[], leases[], skipped[]` |
| `remark` | замечание ревьюера (`sdd remark add`/`resolve`), `target = spec:<id>`; свёртка в состояние — `remarks()` | `id, spec, doc, req, text, by, to, state, why?, at` |
| `refusal` | отказ проверки или исключение `ready`, ставшие видимыми команде (`target = rule:<слаг>`); отказ от исключения отличает `command`; публикуется BEST-EFFORT и только при заданной DSN, повторы гасит ключ `refusal:<holder>:<rule>:<sha>`. `ts` — время ПЕРВОЙ схлопнутой строки следа (форма `2026-10-09T15:53:10Z`, проверяется на границе): без него происхождение события по времени не восстановить. `count` ≥ 1 — сколько строк следа схлопнуто в событие: число событий МЕНЬШЕ числа отказов, и без `count` оно занижено молча | `command, sha, ts, count` |
| `mr_enqueued` / `mr_tested` / `mr_merged` / `mr_rejected` | жизненный цикл заявки очереди влития, `target = mr:<id>`; пишет только бэкенд при смене состояния заявки — `emit` их не принимает, иначе поддельный `mr_merged` утверждал бы влитие, которого воркер не делал | `spec, base_sha, head_sha, tested_sha, merged_sha, state, gate_result` — три головы по отдельности (схема 6): предъявленная при постановке, проверенная гейтами, влитая; `null` у заявок, закрытых до схемы 6 |

Правило для агента: событие `decision`/`resource_changed`, чьи `resources`
пересекаются с footprint моих lease'ов, = **STOP** и перечитать ADR/план.

## 5. `ready()` — семантика

1. Кандидаты: задачи спек со `status: approved` (статус `plan.md` — `approved` или `done`), `[ ]`, все `deps` закрыты,
   approved quick-спеки — как `spec:<id>`.
2. Footprint цели по режиму `[coord] footprint` (`SDD_FOOTPRINT`): `dependents` (по умолчанию) — ресурсы ∪
   транзитивно *зависящие* от них по реестру ресурсов `resources.md`; `direct` — только ресурсы; `none` — не учитывать пересечение ресурсов в `ready`. При `claim` прямое пересечение с чужой лизой всё равно проверяется.
3. Исключаются: цели под lease (`claimed`); цели из `completed`, пока файл не показывает завершение
   (`completed_pending`); цели с открытыми deps (`deps_open`); цели, чей footprint пересекается с footprint
   активного lease другого holder'а (`blocked_by: [{target, holder, overlap}]`); цели спеки, чьи ТРЕБОВАНИЯ
   ещё не гейтнуты (`not_approved`) или чей ПЛАН не гейтнут (`plan_not_approved`) — две разные причины,
   потому что дальше нужен разный гейт. Перечень ОТКРЫТЫЙ: новая причина добавляется к нему, а не вместо,
   и незнакомое значение — не ошибка инструмента. Объясняются только негейтнутые статусы (`draft`,
   `in-review`): принятую спеку объяснять нечем — причина там «уже принято», и такие строки вытеснили бы
   полезные из окна `explain_limit`.
4. Сортировка: приоритет → спека → задача. `excluded[]` объясняет каждое исключение, но показывает не больше
   `explain_limit` строк: сколько их НАЙДЕНО, говорит `excluded_total`, и если оно больше длины `excluded[]` —
   список урезан. `coord_status().starved` означает, что нет ни обычных кандидатов, ни `chain_ready`,
   но есть цели, занятые или заблокированные другими держателями. Стоит уточнить границы ресурсов или обратиться к интегратору.
5. `tree.sha` — короткий SHA `HEAD`. Модель `ready` собрана из файлов рабочей копии и может учитывать незакоммиченные правки.
   `tree.ref` — ссылка `<remote>/<default>`, `tree.lag_commits` — отставание ЧИСЛОМ. Число совещательно:
   вред не монотонен отставанию: большое отставание может не дать ложных целей, а меньшее — дать уже сделанные.
   `lag_commits: null` значит «не знаю» (нет git, нет ссылки, недостижимый объект) и отличимо от «не
   отстал» (`0`). Неизвестное отставание не мешает чтению. При `explain=true` и пустых `candidates` и
   `chain_ready` ответ несёт `why` — чем именно пусто, числами.

Кандидат ≠ резерв: после `ready()` обязателен `claim()`; отказ → следующий кандидат.

## 6. Протокол агента (turn-цикл)

```
start:   coord_status → changes(cursor) → ready()
work:    claim(task) → [renew каждые ttl/3] → работа в своей ветке/worktree → commit (spec:, Lease: trailers)
finish:  push/MR → release(done); [x] в tasks.md ставит интегратор на main (sdd task done)
adr:     emit(decision, target=ADR-<stem>, resources) сразу после записи ADR
stop:    renew → lost | decision пересекает мои ресурсы | store недоступен (advisory-режим)
retry:   mode: saturated (store жив, мест нет) → повторить вызов через несколько секунд; это не advisory-режим
```

Ветки, merge, поведение при `lost`/`failed` и при недоступной координации — `SDD/AGENTS.md`

## 7. Бэкенды

| Бэкенд | Статус | claim | lease/TTL | сериализация событий | allocate | changes |
|---|---|---|---|---|---|---|
| **PostgreSQL** | reference, проходит набор `sdd test conformance` (в изолированной схеме `conformance_<id>` — общий стенд не затрагивается) | `INSERT … ON CONFLICT DO NOTHING` | `clock_timestamp()`; реап — `gc` и `claim` цели | `pg_advisory_xact_lock(hashtext(project))` | UPSERT-инкремент | `bigserial` |
| Redis 8 / Valkey | по контракту, не реализован | `SET NX PX` + Lua-release | нативный TTL | single-threaded | `INCR` | Streams |
| NATS KV | по контракту, не реализован | `Create` / `Update(rev)` | per-key TTL (2.11+) | stream ordering | KV-ревизия | JetStream seq |
| git-refs | по контракту, не реализован (соло/офлайн) | `push --force-with-lease=<ref>:` | ts в коммите + реап клиентом | один writer | tag-CAS | `git log` |
| SQLite | по контракту, не реализован (соло, одна машина) | `BEGIN IMMEDIATE` + `INSERT OR IGNORE` | колонка + реап | writer lock | `UPDATE … RETURNING` | `rowid` |
| k8s Lease | только liveness (нет серверного expiry) | `resourceVersion` CAS | конвенция клиента | — | — | — |

Добавление бэкенда: реализуйте `allocate/claim/renew/release/completed/clear_completed/settle_completed/abandon_completed/list/snapshot/changes/emit/gc/stats/has_release/done_lease_ids/targets_for_leases/purge_projects/init_schema/schema_version/check_schema`,
а также `lease_by_id`, `lease_predecessors`, `release_fact`, `stale_projects` и операции очереди `mr_*`.
Сверьте интерфейс с `PostgresStore`. Декоратор `_retrying` охватывает только часть методов. Разместите реализацию
в отдельном модуле `sddcp/coord/`, зарегистрируйте схему DSN в `open_store()` и добейтесь, чтобы
`sdd test conformance` проходил полностью.

## 8. Версионирование

`schema.sql` идемпотентна (версия 7) и применяется только `sdd coord init` — обязательный шаг после
обновления пакета; версия хранится в `coord_meta.schema_version`, клиент отказывает при несовпадении.
Изменения контракта — новая минорная версия здесь и в коде сервиса координации.
Клиенты сверяют `coord_status().contract`; retention событий — суточный проход сборщика из `sdd integrate` (горизонт `[coord] events_retention_days`, по умолчанию 30); проекту без влитий — ручной `sdd coord gc`.
