"""Бэкенд контракта COORDINATION на PostgreSQL (reference implementation).

Гарантии (docs/coordination-contract.md) обеспечиваются самой БД:
- мутации одного проекта сериализуются `pg_advisory_xact_lock(hashtext(project))`:
  события получают курсор в порядке коммита → `changes()` не теряет событий
  при параллельных писателях; реап и claim не гоняются друг с другом;
- claim = INSERT … ON CONFLICT DO NOTHING — линеаризуемый create-if-absent на (project, target);
- lease по серверным часам (`clock_timestamp()`); строку истёкшей lease удаляет `gc` или `claim` той же
  цели с событием `expired`; чтения идут транзакцией `READ ONLY` и не пишут;
- `release(done)` фиксирует завершение в `completed` — цель не возвращается в ready()
  до появления `[x]` в файле (см. service);
- allocate = UPSERT-инкремент строки coord_seq — атомарен, монотонен, с пропусками;
- соединение переподключается при обрыве (`_ensure`), keepalives включены;
- идемпотентность всех мутаций — таблица idempotency (ключ project-scoped, TTL 24 ч):
  повтор с тем же ключом возвращает исходный ответ, тот же ключ другой операцией → ClientError;
- DDL только в `init_schema()` (`sdd coord init`); `open_store` лишь сверяет версию схемы.

Другие бэкенды (Redis, NATS KV, git-refs, SQLite) реализуют тот же интерфейс
и обязаны проходить `sdd test conformance`.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import json
import os
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..i18n import Languages, doc_text, languages, tr, using

SCHEMA_SQL = (Path(__file__).resolve().parent / "schema.sql").read_text(encoding="utf-8")
SCHEMA_VERSION = 7
PROJECT_STATE_SINCE = 7  # версия схемы, с которой есть coord_project_state и горизонт ленты
IDEMPOTENCY_TTL_H = 24

# Потолок страницы ленты: сколько событий `changes` отдаёт за один запрос, сколько бы ни попросили.
CHANGES_MAX_PAGE = 1000


def effective_page(limit: int) -> int:
    """Сколько событий `changes` отдаст на самом деле при запрошенном `limit`.

    Ответчик ОДИН и публичный, потому что зажим нужен обеим сторонам: сервер им режет страницу, а
    читатель по нему судит, кончилась ли лента. Если число известно только внутри `changes`, клиент
    считает концом ленты любую неполную страницу — и при `--limit` больше потолка получает ровно потолок,
    видит «неполную» и останавливается МОЛЧА: одно обращение, rc 0, ни одного предупреждения, остаток ленты потерян.

    Свой пересчёт на стороне клиента был бы той же ошибкой в профиль: две копии числа разойдутся, и
    разойдутся молча — ровно поэтому ответчик один, а не константа, продублированная в `taskcmd`."""
    return max(1, min(int(limit), CHANGES_MAX_PAGE))


def _iso(ts: dt.datetime | None) -> str | None:
    return ts.isoformat(timespec="seconds") if ts else None


def _now(conn) -> dt.datetime:
    return conn.execute("SELECT clock_timestamp() AS t").fetchone()["t"]


class ClientError(ValueError):
    """Ошибка вызывающей стороны (невалидный id/аргумент) — не деградация store."""


class SchemaError(RuntimeError):
    """Схема БД отсутствует / не той версии или формы — нужен `sdd coord init`. `newer=True` — БД новее кода
    (версия в coord_meta больше SCHEMA_VERSION): нужен апгрейд пакета; `init` со старого кода понизил бы версию."""

    def __init__(self, msg: str, newer: bool = False, found: int | None = None):
        super().__init__(msg)
        self.newer = newer
        self.found = found


def coordination_errors() -> tuple[type[BaseException], ...]:
    """Ошибки координации — то, что вызывающий вправе принять за сбой координации: отказ
    store (`ClientError`, `SchemaError`), сетевые `ConnectionError` и `TimeoutError` и `psycopg.Error`, если пакет установлен
    (импорт здесь, как в store: ядро без psycopg работает). Ошибки программы (AttributeError, TypeError, KeyError, NameError)
    и `OSError` целиком в список не входят."""
    errors: tuple[type[BaseException], ...] = (ClientError, SchemaError, ConnectionError, TimeoutError)
    try:
        import psycopg
    except ImportError:
        return errors
    return errors + (psycopg.Error,)


# Тексты сервера при исчерпании мест — все четыре идут с ERRCODE_TOO_MANY_CONNECTIONS (SQLSTATE 53300): предел
# сервера, резерв суперпользователя, предел роли и предел базы. Признак — текст, потому что при соединении SQLSTATE
# не отдаётся. У сервера с нелатинскими `lc_messages` текст другой, и там исчерпание остаётся «недоступна».
SATURATION_TEXTS = (
    "too many clients already",
    "remaining connection slots are reserved",
    "too many connections for role",
    "too many connections for database",
)


def saturation_hint() -> str:
    return tr("coord.store.module.1", "координация жива, мест нет — повторите вызов через несколько секунд")


def is_saturation(exc: BaseException) -> bool:
    """Отказ соединения потому, что у сервера кончились места, — не обрыв и не недоступность: повтор через пару
    секунд проходит, а переподключение сразу только добавляет ещё одну попытку к занятым местам. Истина — для
    `psycopg.OperationalError` с одним из `SATURATION_TEXTS` (без учёта регистра). Функция не бросает: её зовут из
    веток `except`, и без psycopg она отвечает False."""
    try:
        import psycopg

        if not isinstance(exc, psycopg.OperationalError):
            return False
        text = str(exc).lower()
    except Exception:
        return False
    return any(t in text for t in SATURATION_TEXTS)


def newer_error(found: int) -> SchemaError:
    """БД новее кода: без совета `выполните sdd coord init` (он понизил бы версию)."""
    return SchemaError(
        tr(
            "coord.store.newer_error.1",
            "схема координации v{found} новее кода (v{SCHEMA_VERSION}): обновите пакет sddcp; `sdd coord init` не "
            "запускать — со старого кода он понизит версию",
            found=found,
            SCHEMA_VERSION=SCHEMA_VERSION,
        ),
        newer=True,
        found=found,
    )


def schema_hint(exc: SchemaError, default: str = "sdd coord init") -> str:
    """Подсказка CLI/MCP по направлению несовпадения: БД новее кода → обновить пакет; иначе — `default`."""
    if getattr(exc, "newer", False):
        found = f" >= v{exc.found}" if getattr(exc, "found", None) else ""
        return tr(
            "coord.store.schema_hint.1",
            "БД новее кода: обновите пакет sddcp до версии со схемой{found} (pip install -U / git pull) и "
            "перезапустите процесс (MCP — сервер); DDL со старого кода не запускать",
            found=found,
        )
    return default


def overlap_problem(
    declared: set[str],
    expanded: set[str],
    live: list[dict],
    holder: str,
    expand: Callable[[set[str]], set[str]] | None = None,
) -> dict | None:
    """Вердикт по пересечению следа заявки с живыми ЧУЖИМИ лизами.

    Чистая функция: решение принимается здесь, а транзакция только подаёт ей строки и исполняет ответ.
    Так проверка стоит в точке действия, и при этом её можно проверить без Postgres — атомарность держит
    conformance на настоящем хранилище, решение держат модульные тесты.

    Две половины различаются ЦЕНОЙ ОШИБКИ, а не строгостью ради строгости:
    * ПРЯМОЕ пересечение (заявленные ресурсы цели ∩ ресурсы живой чужой лизы) — отказ `ok: false`: два
      агента правили бы одни файлы, и узнали бы об этом на merge;
    * пересечение ТОЛЬКО через зависимости (режим `dependents`) — лиза ВЫДАЁТСЯ с предупреждением: отказ
      по зависимостям блокировал бы параллельную работу, то есть цена ошибки здесь выше цены
      пропуска.

    Данные обеих половин — те же, что `ready` печатает в `blocked_by`: цель, держатель, пересечение.
    Лизы САМОГО holder'а не рассматриваются: своя же работа конфликтом не является."""
    direct: list[dict] = []
    dependents: list[dict] = []
    for row in live:
        row_holder = row.get("holder") or ""
        if row_holder == holder:
            continue
        res = set(row.get("resources") or [])
        # ПРЯМАЯ половина сравнивает ЗАЯВЛЕННОЕ с ЗАЯВЛЕННЫМ и расширения не знает: её цена ошибки — два
        # агента правят одни файлы, и она про сами ресурсы, а не про граф.
        hit = sorted(declared & res)
        where = direct
        if not hit:
            # Половина ПО ЗАВИСИМОСТЯМ симметрична: чужая сторона расширяется ТЕМ ЖЕ правилом, что своя.
            # Иначе пересечение по обратному направлению зависимости видел бы только советчик `ready`,
            # а `claim` выдавал бы лизу молча — и сосед, читающий лизу, не узнавал бы о занятом ресурсе.
            # `expand` приходит значением от сервиса (у него модель); None — расширения нет, и это
            # несущее умолчание: по нему работают вызывающие без модели и двойники принятых тестов.
            other = set(expand(res)) if expand is not None else res
            hit, where = sorted(expanded & other), dependents
        if hit:
            where.append({"target": row.get("target"), "holder": row_holder, "overlap": hit})
    if direct:
        names = ", ".join(sorted({r for b in direct for r in b["overlap"]}))
        return {
            "ok": False,
            "blocked_by": direct,
            "hint": tr(
                "coord.store.overlap_problem.1",
                "след заявки пересекается по ЗАЯВЛЕННЫМ ресурсам ({names}) с живой лизой {target} держателя "
                "{holder}: дождитесь освобождения (`sdd coord list`) или возьмите другую цель. Сужайте список "
                "через --resources только если объявлено больше ресурсов, чем вы меняете. Исключив изменяемый "
                "ресурс, вы лишите его защиты от параллельной правки.",
                names=names,
                target=direct[0]["target"],
                holder=direct[0]["holder"],
            ),
        }
    if dependents:
        names = ", ".join(sorted({r for b in dependents for r in b["overlap"]}))
        return {
            "warning": tr(
                "coord.store.overlap_problem.2",
                "след заявки пересекается ПО ЗАВИСИМОСТЯМ ({names}) с живой лизой {target} держателя {holder}: лиза "
                "выдана, но правки в общих зависимых ресурсах стоит согласовать",
                names=names,
                target=dependents[0]["target"],
                holder=dependents[0]["holder"],
            ),
            "blocked_by": dependents,
        }
    return None


def prev_lease_from(expired: list[dict], holder: str) -> str | None:
    """Предшественник новой лизы: истёкшая лиза ТОЙ ЖЕ цели ТОГО ЖЕ holder'а.

    Чужая истёкшая лиза предшественником не является: иначе цепочка связала бы чужую работу со своим
    `release(done)`, и сверка отметок начала бы подтверждать не то. Без цепочки работа, сделанная пока
    лиза жила, не сходится с `release(done)` новой лизы, и задача не отмечается НИКОГДА."""
    for row in expired or []:
        if (row.get("holder") or "") == holder and row.get("lease_id"):
            return str(row["lease_id"])
    return None


class PostgresStore:
    def __init__(self, dsn: str):
        self.dsn = dsn
        self.conn = None
        self.reconnects = 0
        self._connect()

    # ------------------------------------------------------------ соединение
    def _connect(self) -> None:
        import psycopg
        from psycopg.rows import dict_row

        # connect_timeout: недоступный хост не «висит» минутами. В DSN — 127.0.0.1/имя
        # сервиса, не localhost (на Windows ::1 добавляет ~5 с к каждому соединению).
        self.conn = psycopg.connect(
            self.dsn,
            row_factory=dict_row,
            autocommit=False,
            connect_timeout=int(os.environ.get("SDD_COORD_CONNECT_TIMEOUT", "5")),
            keepalives=1,
            keepalives_idle=30,
            keepalives_interval=10,
            keepalives_count=3,
        )

    def _ensure(self) -> None:
        """Переподключение после обрыва (рестарт Postgres, idle-timeout за NAT, kill)."""
        if self.conn is None or self.conn.closed or self.conn.broken:
            self.reconnects += 1
            self._connect()

    def _jsonb(self, obj):
        from psycopg.types.json import Jsonb

        return Jsonb(obj)

    EXPECTED_PKS = {
        "leases": ["project", "target"],
        "idempotency": ["project", "key"],
        "completed": ["project", "target"],
        "coord_meta": ["key"],
        "coord_seq": ["namespace", "kind"],
        "events": ["cursor"],
        "merge_requests": ["project", "id"],
        "coord_project_state": ["project", "key"],
    }

    def init_schema(self) -> dict:
        """Единственное место с DDL: версия читается в той же транзакции → идемпотентные миграции → проверка формы
        таблиц → запись версии (sdd coord init). БД новее кода → SchemaError(newer) до любого DDL, версия не понижается;
        несоответствие формы (БД старой версии, которую миграции не покрывают) → SchemaError, версия не штампуется."""
        self._ensure()
        with self.conn.transaction():
            found = self.schema_version()  # та же транзакция, что DDL: БД новее кода → откат без DDL и штампа
            if found is not None and found > SCHEMA_VERSION:
                raise newer_error(found)
            self.conn.execute(SCHEMA_SQL)
            if found is None or found < PROJECT_STATE_SINCE:
                self._seed_events_horizon()
            healed = self._heal_missing_pks()
            self.check_shape()
            self.conn.execute(
                "INSERT INTO coord_meta (key, value) VALUES ('schema_version', %s) "
                "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
                (str(SCHEMA_VERSION),),
            )
        return {"ok": True, "schema_version": self.schema_version(), "healed": healed}

    def _seed_events_horizon(self) -> None:
        """Начальный ключ `events_horizon` при переходе на схему с `coord_project_state`: `min(cursor) − 1` по каждому
        проекту с событиями, то есть горизонт ленты `min(cursor)` — тот же, что до перехода, и `changes` даёт те же
        `resync`. Строки таблицы на такой базе — только остаток отката, и засеянный тогда ключ мог оказаться ниже
        настоящего, поэтому таблица сначала очищается. Проект без событий строки не получает: `changes` берёт
        `min(cursor)`."""
        self.conn.execute("DELETE FROM coord_project_state")
        self.conn.execute(
            "INSERT INTO coord_project_state (project, key, value) "
            "SELECT project, 'events_horizon', (min(cursor) - 1)::text FROM events GROUP BY project"
        )

    def _events_horizon(self, project: str) -> int | None:
        """Ключ `events_horizon` проекта — наибольший курсор, снятый сборщиком (или засеянный переходом схемы); None,
        если ключа нет. Горизонт ленты — следующий за ним курсор. События ниже горизонта, сохранённые сборщиком
        (цели с записью или лизой, открытые замечания), лента по-прежнему отдаёт: горизонт говорит лишь, что ниже
        него события могли быть сняты."""
        row = self.conn.execute(
            "SELECT value::bigint AS h FROM coord_project_state WHERE project = %s AND key = 'events_horizon'",
            (project,),
        ).fetchone()
        return None if row is None else int(row["h"])

    def _heal_missing_pks(self) -> list[str]:
        """Отсутствующий PK ожидаемой таблицы восстанавливается (упавшая миграция/тест); чужой PK — не трогаем (check_shape откажет)."""
        pks = self.primary_keys()
        healed = []
        for table, cols in self.EXPECTED_PKS.items():
            if table not in pks:
                self.conn.execute(f"ALTER TABLE {table} ADD PRIMARY KEY ({', '.join(cols)})")
                healed.append(table)
        return healed

    def primary_keys(self) -> dict[str, list[str]]:
        rows = self.conn.execute(
            "SELECT c.conrelid::regclass::text AS tbl, array_agg(a.attname ORDER BY k.ord) AS cols "
            "FROM pg_constraint c JOIN unnest(c.conkey) WITH ORDINALITY AS k(attnum, ord) ON true "
            "JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = k.attnum "
            "WHERE c.contype = 'p' AND c.connamespace = current_schema()::regnamespace "
            "GROUP BY c.conrelid"
        ).fetchall()
        return {r["tbl"]: list(r["cols"]) for r in rows}

    def check_shape(self) -> None:
        """Форма таблиц соответствует текущей схеме (PK), иначе SchemaError с инструкцией по ручной миграции.
        Версию не пишем числом: литерал в тексте разошёлся бы с SCHEMA_VERSION при следующем бампе."""
        pks = self.primary_keys()
        missing = tr("coord.store.check_shape.missing", "отсутствует")
        bad = [
            f"{t}: PK {pks.get(t) or missing} ≠ {cols}" for t, cols in self.EXPECTED_PKS.items() if pks.get(t) != cols
        ]
        if bad:
            raise SchemaError(
                tr(
                    "coord.store.check_shape.2",
                    "форма схемы координации не соответствует v{SCHEMA_VERSION}: {value2} — БД более старой версии; "
                    "мигрируйте вручную (пересоздайте PK) или разверните новую БД, затем `sdd coord init`",
                    SCHEMA_VERSION=SCHEMA_VERSION,
                    value2="; ".join(bad),
                )
            )

    def schema_version(self) -> int | None:
        """Версия схемы из coord_meta; None — схемы нет."""
        import psycopg

        self._ensure()
        try:
            with self.conn.transaction():
                row = self.conn.execute("SELECT value FROM coord_meta WHERE key = 'schema_version'").fetchone()
        except psycopg.errors.UndefinedTable:
            return None
        return int(row["value"]) if row else None

    def check_schema(self) -> None:
        found = self.schema_version()
        if found is not None and found > SCHEMA_VERSION:
            raise newer_error(found)
        if found != SCHEMA_VERSION:
            have = f"v{found}" if found else tr("coord.store.check_schema.1", "отсутствует")
            raise SchemaError(
                tr(
                    "coord.store.check_schema.2",
                    "схема координации {have}, ожидается v{SCHEMA_VERSION}: выполните `sdd coord init` (DDL применяется "
                    "только этой командой)",
                    have=have,
                    SCHEMA_VERSION=SCHEMA_VERSION,
                )
            )
        with self.conn.transaction():
            self.check_shape()

    def close(self) -> None:
        if self.conn is not None:
            self.conn.close()

    # --------------------------------------------------------------- служебное
    def _lock(self, project: str) -> None:
        """Сериализация мутаций проекта в пределах транзакции."""
        if not os.environ.get("SDD_COORD_NO_LOCK"):
            self.conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (project,))

    @contextlib.contextmanager
    def _read(self):
        """Транзакция чтения: `READ ONLY` — механизм, а не соглашение. Реап или любая
        другая запись, вернувшаяся в читающий метод, падает отказом Postgres `ReadOnlySqlTransaction`, а не пишет молча;
        `pg_advisory_xact_lock` в такой транзакции разрешён."""
        with self.conn.transaction():
            self.conn.execute("SET TRANSACTION READ ONLY")
            yield

    def _idem(self, project: str, key: str | None, op: str, fn: Callable[[], dict]) -> dict:
        """Идемпотентность мутации под lock'ом проекта: повтор с тем же ключом → исходный ответ;
        тот же ключ другой операцией → ClientError. Без ключа — просто fn()."""
        if not key:
            return fn()
        row = self.conn.execute(
            "SELECT op, response FROM idempotency WHERE project = %s AND key = %s AND expires_at > clock_timestamp()",
            (project, key),
        ).fetchone()
        if row is not None:
            if row["op"] != op:
                raise ClientError(
                    tr(
                        "coord.store._idem.1",
                        "idempotency_key '{key}' уже использован операцией {op}, а не {op_2}",
                        key=key,
                        op=row["op"],
                        op_2=op,
                    )
                )
            return row["response"]
        response = fn()
        self.conn.execute(
            "INSERT INTO idempotency (project, key, op, response, expires_at) "
            "VALUES (%s, %s, %s, %s, clock_timestamp() + make_interval(hours => %s)) "
            # истёкший ключ перезаписывается: реапа в мутациях нет, строку чистит только gc
            "ON CONFLICT (project, key) DO UPDATE SET op = EXCLUDED.op, response = EXCLUDED.response, "
            "expires_at = EXCLUDED.expires_at WHERE idempotency.expires_at <= clock_timestamp()",
            (project, key, op, self._jsonb(response), IDEMPOTENCY_TTL_H),
        )
        return response

    def _event(
        self, project: str, kind: str, target: str | None, holder: str | None, payload: dict | None = None
    ) -> int:
        return self.conn.execute(
            "INSERT INTO events (project, kind, target, holder, payload) VALUES (%s, %s, %s, %s, %s) RETURNING cursor",
            (project, kind, target, holder, self._jsonb(payload or {})),
        ).fetchone()["cursor"]

    def _reap(self, project: str) -> int:
        rows = self.conn.execute(
            "DELETE FROM leases WHERE project = %s AND expires_at <= clock_timestamp() "
            "RETURNING target, holder, lease_id",
            (project,),
        ).fetchall()
        for r in rows:
            self._event(project, "expired", r["target"], r["holder"], {"lease_id": str(r["lease_id"])})
        self.conn.execute("DELETE FROM idempotency WHERE project = %s AND expires_at <= clock_timestamp()", (project,))
        return len(rows)

    def _reclaim_mrs(self, project: str, stale_minutes: int) -> int:
        """Заявки, брошенные умершим воркером, возвращаются на повторный прогон.

        Без этого заявка, чей воркер умер между `tested` и `merged`, осталась бы в нетерминальном
        состоянии навсегда: `mr_enqueue` по тому же id отвечает `exists`, и спека не смогла бы даже
        перепоставить заявку. Это не задержка, а заклинивание.

        Возвращается ТОЛЬКО `tested`: `enqueued` — это ожидание, и «реклейм» ожидающей заявки был бы
        no-op с ростом `attempts` на ровном месте. Отличить брошенную от идущей даёт `updated_at`:
        живой воркер переводит заявку сразу после прогона гейтов. Ребро `tested → enqueued` уже есть в
        `MR_EDGES` и уже считается в `attempts` — второго смысла у счётчика не появляется.

        Проигравший гонку воркер отсюда не может влить старое дерево: его `merged` пойдёт из `enqueued`,
        а такого ребра нет — переход откажет под тем же lock'ом (bad_edge)."""
        rows = self.conn.execute(
            "UPDATE merge_requests SET state = 'enqueued', attempts = attempts + 1, "
            "updated_at = clock_timestamp() WHERE project = %s AND state = 'tested' "
            "AND updated_at < clock_timestamp() - make_interval(mins => %s) "
            f"RETURNING {self.MR_COLS}",
            (project, stale_minutes),
        ).fetchall()
        for r in rows:
            # та же форма payload, что у mr_transition: отчёт (mr_report) читает ленту одним ответчиком,
            # и «возврат janitor'ом» не должен выглядеть событием другого вида
            self._event(
                project,
                "mr_enqueued",
                f"mr:{r['id']}",
                "gc",
                {
                    "state": "enqueued",
                    "from": "tested",
                    "spec": r["spec"],
                    "base_sha": r["base_sha"],
                    "head_sha": r["head_sha"],
                    "attempts": r["attempts"],
                    "reason": doc_text(
                        "coord.store._reclaim_mrs.1",
                        "reclaim: воркер не довёл заявку за {stale_minutes} мин",
                        stale_minutes=stale_minutes,
                    ),
                    "gate_result": r["gate_result"],
                },
            )
        return len(rows)

    @staticmethod
    def _require_project(probe, project: str | None) -> None:
        """Lease принадлежит проекту вызывающего (кросс-проектные renew/release — ошибка клиента, не deadlock)."""
        if probe is not None and project and probe["project"] != project:
            raise ClientError(
                tr(
                    "coord.store._require_project.1",
                    "lease принадлежит проекту '{project}', а не '{project_2}'",
                    project=probe["project"],
                    project_2=project,
                )
            )

    @staticmethod
    def _uuid(value: str, what: str) -> uuid.UUID:
        try:
            return uuid.UUID(str(value))
        except (ValueError, AttributeError, TypeError):
            raise ClientError(
                tr("coord.store._uuid.1", "{what}: не UUID — '{value}'", what=what, value=value)
            ) from None

    # ------------------------------------------------------------- контракт
    def allocate(self, namespace: str, kind: str, idempotency_key: str | None = None, floor: int = 0) -> dict:
        """seq строго больше floor (репозиторий с историей seq, подключённый к свежему проекту) и монотонен."""
        try:
            floor = int(floor or 0)
        except (TypeError, ValueError):
            raise ClientError(tr("coord.store.allocate.1", "floor: не число — '{floor}'", floor=floor)) from None
        if floor < 0:
            raise ClientError(tr("coord.store.allocate.2", "floor должен быть >= 0 (получено {floor})", floor=floor))
        self._ensure()
        with self.conn.transaction():
            self._lock(namespace)

            def do():
                seq = int(
                    self.conn.execute(
                        "INSERT INTO coord_seq (namespace, kind, value) VALUES (%s, %s, %s + 1) "
                        "ON CONFLICT (namespace, kind) DO UPDATE SET value = GREATEST(coord_seq.value, %s) + 1 RETURNING value",
                        (namespace, kind, floor, floor),
                    ).fetchone()["value"]
                )
                self._event(namespace, "allocated", f"seq:{kind}:{seq}", None, {"kind": kind, "seq": seq})
                return {"id": str(uuid.uuid4()), "seq": seq}

            return self._idem(namespace, idempotency_key, "allocate", do)

    def review(self, project, target, holder, action, cursor, after, executor, branch, ttl_s, sha, note, key=None):
        from .review import transition

        self._ensure()

        def do():
            return transition(self, project, target, holder, action, cursor, after, executor, branch, ttl_s, sha, note)

        if action == "show":
            with self._read():
                return do()
        with self.conn.transaction():
            self._lock(project)
            return self._idem(project, key, "review", do)

    def claim(
        self,
        project: str,
        target: str,
        holder: str,
        ttl_s: int,
        intent: str | None = None,
        resources: list[str] | None = None,
        idempotency_key: str | None = None,
        footprint: dict | None = None,
    ) -> dict:
        """Заявка на цель. `footprint` — ФАКТЫ о следе от вызывающего, одним структурированным входом:
        `{"expanded": [...], "source": "derived" | "declared", "unjudged": "<причина>"}`.

        Один параметр, а не три: `store.claim` утиный — его реализуют двойники тестов, — и каждый новый
        именованный аргумент ломает их TypeError'ом, поэтому факты
        следа едут словарём: добавить к ним поле можно, не меняя подпись.

        `expanded` — расширение по зависимостям (его считает сервис, у которого модель); `source` —
        выведен след из общей истории или заявлен вызывающим; `unjudged` — причина, по которой общую
        историю прочитать не удалось вовсе (на явном пути это предупреждение, а не отказ)."""
        if ttl_s <= 0:
            raise ClientError(tr("coord.store.claim.1", "ttl_s должен быть > 0 (получено {ttl_s})", ttl_s=ttl_s))
        self._ensure()
        with self.conn.transaction():
            self._lock(project)

            def do():
                # перехват истёкшей цели: удаляется строка только этой цели, её expired — в той же транзакции; остальные
                # истёкшие lease'ы проекта ждут gc
                expired_rows: list[dict] = []
                for r in self.conn.execute(
                    "DELETE FROM leases WHERE project = %s AND target = %s AND expires_at <= clock_timestamp() "
                    "RETURNING target, holder, lease_id",
                    (project, target),
                ).fetchall():
                    expired_rows.append({"lease_id": str(r["lease_id"]), "holder": r["holder"]})
                    self._event(project, "expired", r["target"], r["holder"], {"lease_id": str(r["lease_id"])})
                # Пересечение следа с живыми ЧУЖИМИ лизами считается ЗДЕСЬ, в той же транзакции, что
                # вставка: проверка стоит рядом с решением, а не в
                # советчике `ready`. Уникальность пары (project, target) защищает от двух лиз на одну цель
                # и ничего не знает о двух целях на один ресурс.
                live = [
                    dict(r)
                    for r in self.conn.execute(
                        "SELECT target, holder, resources FROM leases WHERE project = %s AND target <> %s "
                        "AND expires_at > clock_timestamp()",
                        (project, target),
                    ).fetchall()
                ]
                facts = footprint or {}
                # Повтор по ключу получает ровно сохранённый ответ. Его пояснение общее для проекта.
                lang = languages()
                with using(Languages(lang.project, lang.project) if idempotency_key else lang):
                    conflict = overlap_problem(
                        set(resources or []),
                        set(facts.get("expanded") or resources or []),
                        live,
                        holder,
                        facts.get("expand"),
                    )
                if conflict is not None and conflict.get("ok") is False:
                    return {**conflict, "target": target}
                from .review import admission, refusal, save

                denied, grant = admission(self.conn, project, target, holder, facts.get("review_checkout"))
                if denied:
                    return denied
                # GC can reap the row before a task is reclaimed. Look at the last
                # transition across *all* holders, never past another claim or release.
                if not expired_rows and target.startswith(("task:", "spec:")):
                    last = self.conn.execute(
                        "SELECT kind, holder, payload->>'lease_id' AS lease_id FROM events "
                        "WHERE project = %s AND target = %s AND kind IN ('claimed', 'released', 'expired') "
                        "ORDER BY cursor DESC LIMIT 1",
                        (project, target),
                    ).fetchone()
                    if last and last["kind"] == "expired":
                        expired_rows.append(last)
                prev_lease_id = prev_lease_from(expired_rows, holder)
                until = grant["until"] if grant else None
                row = self.conn.execute(
                    "INSERT INTO leases (project, target, lease_id, holder, intent, resources, expires_at) "
                    "SELECT %s, %s, %s, %s, %s, %s, clock_timestamp() + make_interval(secs => %s) "
                    "WHERE clock_timestamp() < COALESCE(%s::timestamptz, 'infinity') "
                    "ON CONFLICT (project, target) DO NOTHING RETURNING lease_id, expires_at",
                    (project, target, uuid.uuid4(), holder, intent, resources or [], ttl_s, until),
                ).fetchone()
                if row:
                    response = {
                        "ok": True,
                        "lease_id": str(row["lease_id"]),
                        "expires_at": _iso(row["expires_at"]),
                        "target": target,
                    }
                    if prev_lease_id:
                        response["prev_lease_id"] = prev_lease_id
                    if facts.get("source"):
                        response["footprint_source"] = facts["source"]
                    if facts.get("unjudged"):
                        response["footprint_unjudged"] = facts["unjudged"]
                    if conflict:
                        response.update(conflict)  # совещательная половина: лиза есть, предупреждение в ответе
                    payload = {"lease_id": response["lease_id"], "intent": intent, "resources": resources or []}
                    # Откуда взялся след — ФАКТ В ДАННЫХ, а не строка в stderr. Сосед читает события курсором, и ему
                    # важно отличать след, ВЫВЕДЕННЫЙ из общей истории, от следа, ЗАЯВЛЕННОГО вызывающим:
                    # в первом случае пересечение посчитано по общей модели, во втором — по чьему-то списку.
                    # Поле живёт в payload, а не колонкой `leases`,
                    # по той же причине, что `prev_lease_id`: свободного поля у
                    # таблицы нет, колонка означала бы DDL и бамп SCHEMA_VERSION, то есть принудительный
                    # переезд всех участников.
                    if facts.get("source"):
                        payload["footprint_source"] = facts["source"]
                    if facts.get("unjudged"):
                        payload["footprint_unjudged"] = facts["unjudged"]
                    if prev_lease_id:
                        # Цепочка живёт в payload события, а НЕ колонкой таблицы: у `leases`
                        # свободного поля нет, колонка означала бы DDL и бамп SCHEMA_VERSION, то есть
                        # принудительный переезд всех участников. Payload по контракту свободной формы.
                        payload["prev_lease_id"] = prev_lease_id
                    self._event(project, "claimed", target, holder, payload)
                    if grant:
                        save(self, {**grant, "state": "used", "started_lease": response["lease_id"]}, holder)
                    return response
                if grant:
                    return refusal(target, "expired")
                cur = self.conn.execute(
                    "SELECT lease_id, holder, intent, expires_at FROM leases WHERE project = %s AND target = %s",
                    (project, target),
                ).fetchone()
                if cur and cur["holder"] == holder:
                    upd = self.conn.execute(
                        "UPDATE leases SET expires_at = clock_timestamp() + make_interval(secs => %s), "
                        "renewed_at = clock_timestamp() WHERE project = %s AND target = %s "
                        "AND (%s OR expires_at>clock_timestamp()) "
                        "RETURNING lease_id, expires_at",
                        (ttl_s, project, target, grant is None),
                    ).fetchone()
                    if not upd:
                        return refusal(target, "lease_expired")
                    return {
                        "ok": True,
                        "lease_id": str(upd["lease_id"]),
                        "expires_at": _iso(upd["expires_at"]),
                        "target": target,
                        "note": "already held by you — renewed",
                    }
                return {
                    "ok": False,
                    "target": target,
                    "held_by": cur["holder"] if cur else None,
                    "intent": cur["intent"] if cur else None,
                    "expires_at": _iso(cur["expires_at"]) if cur else None,
                }

            return self._idem(project, idempotency_key, "claim", do)

    def renew(
        self, lease_id: str, holder: str, ttl_s: int, idempotency_key: str | None = None, project: str | None = None
    ) -> dict:
        lid = self._uuid(lease_id, "lease_id")
        if ttl_s <= 0:
            raise ClientError(tr("coord.store.renew.1", "ttl_s должен быть > 0 (получено {ttl_s})", ttl_s=ttl_s))
        self._ensure()
        with self.conn.transaction():
            probe = self.conn.execute("SELECT project FROM leases WHERE lease_id = %s", (lid,)).fetchone()
            self._require_project(probe, project)
            lock_project = probe["project"] if probe else project
            if lock_project:
                self._lock(lock_project)  # единственный lock: проект lease'а (= проект вызывающего)

            def do():
                row = self.conn.execute(
                    "SELECT project, holder, expires_at FROM leases WHERE lease_id = %s", (lid,)
                ).fetchone()
                # срок — раньше holder'а, как у release: строка истёкшей lease живёт до gc, и чужой renew на ней — lost,
                # а не unknown с held_by
                if row is None or row["expires_at"] <= _now(self.conn):
                    return {"ok": False, "reason": "lost"}
                if row["holder"] != holder:
                    return {"ok": False, "reason": "unknown", "held_by": row["holder"]}
                upd = self.conn.execute(
                    "UPDATE leases SET expires_at = clock_timestamp() + make_interval(secs => %s), "
                    "renewed_at = clock_timestamp() WHERE lease_id = %s AND holder = %s "
                    "AND expires_at > clock_timestamp() RETURNING expires_at",
                    (ttl_s, lid, holder),
                ).fetchone()
                if upd:
                    return {"ok": True, "expires_at": _iso(upd["expires_at"])}
                return {"ok": False, "reason": "lost"}  # строка истёкшей lease ждёт gc или захвата цели

            return self._idem(lock_project or "", idempotency_key if lock_project else None, "renew", do)

    def release(
        self,
        lease_id: str,
        holder: str,
        outcome: str,
        note: str | None = None,
        force: bool = False,
        by: str | None = None,
        idempotency_key: str | None = None,
        project: str | None = None,
    ) -> dict:
        """force=True (от имени человека `by`): снять чужой lease — outcome фиксируется как
        handed_off с from_holder; иначе lease снимает только его holder. Строка перечитывается
        под lock'ом (DELETE … RETURNING): истёкший/перезахваченный lease → lost, чужой → unknown."""
        lid = self._uuid(lease_id, "lease_id")
        if outcome not in ("done", "abandoned", "failed", "handed_off"):
            raise ClientError(
                tr(
                    "coord.store.release.1",
                    "outcome '{outcome}' не из done|abandoned|failed|handed_off",
                    outcome=outcome,
                )
            )
        if force and not by:
            raise ClientError(tr("coord.store.release.2", "force требует by (имя человека)"))
        self._ensure()
        with self.conn.transaction():
            probe0 = self.conn.execute("SELECT project FROM leases WHERE lease_id = %s", (lid,)).fetchone()
            self._require_project(probe0, project)
            lock_project = probe0["project"] if probe0 else project
            if lock_project:
                self._lock(lock_project)  # единственный lock: проект lease'а (= проект вызывающего)

            def do():
                probe = self.conn.execute("SELECT project FROM leases WHERE lease_id = %s", (lid,)).fetchone()
                if probe is None:
                    return {"ok": False, "reason": "lost"}
                row = self.conn.execute(
                    "DELETE FROM leases WHERE lease_id = %s AND (holder = %s OR %s) "
                    "AND expires_at > clock_timestamp() RETURNING project, target, holder",
                    (lid, holder, force),
                ).fetchone()
                if row is None:
                    other = self.conn.execute(
                        "SELECT holder, expires_at FROM leases WHERE lease_id = %s", (lid,)
                    ).fetchone()
                    if other is None or other["expires_at"] <= _now(self.conn):
                        return {"ok": False, "reason": "lost"}
                    return {"ok": False, "reason": "unknown", "held_by": other["holder"]}
                out = outcome
                if force and row["holder"] != holder:
                    out = "handed_off"
                cleared = False
                if out == "done" and row["target"].startswith(("task:", "spec:")):
                    self.conn.execute(
                        "INSERT INTO completed (project, target, holder) VALUES (%s, %s, %s) "
                        "ON CONFLICT (project, target) DO UPDATE SET holder = EXCLUDED.holder, at = clock_timestamp()",
                        (row["project"], row["target"], row["holder"]),
                    )
                elif out in ("abandoned", "failed"):
                    # Цепочка holder'а закрывается им самим: своя запись completed по цели снимается в той же
                    # транзакции; чужая строка и handed_off — не трогаются.
                    cleared = (
                        self.conn.execute(
                            "DELETE FROM completed WHERE project = %s AND target = %s AND holder = %s",
                            (row["project"], row["target"], row["holder"]),
                        ).rowcount
                        > 0
                    )
                payload = {"lease_id": str(lid), "outcome": out, "note": note, "completed_cleared": cleared}
                if force:
                    payload.update({"by": by, "from_holder": row["holder"]})
                self._event(row["project"], "released", row["target"], holder, payload)
                return {
                    "ok": True,
                    "target": row["target"],
                    "outcome": out,
                    "completed_cleared": cleared,
                    **({"from_holder": row["holder"], "by": by} if force else {}),
                }

            return self._idem(lock_project or "", idempotency_key if lock_project else None, "release", do)

    def completed(self, project: str) -> list[dict]:
        self._ensure()
        with self._read():
            rows = self.conn.execute(
                "SELECT target, holder, at FROM completed WHERE project = %s ORDER BY at", (project,)
            ).fetchall()
            now = _now(self.conn)
        return self._completed_rows(rows, now)

    @staticmethod
    def _completed_rows(rows, now) -> list[dict]:
        return [
            {
                "target": r["target"],
                "holder": r["holder"],
                "at": _iso(r["at"]),
                "age_s": int((now - r["at"]).total_seconds()),
            }
            for r in rows
        ]

    def clear_completed(self, project: str, targets: list[str]) -> int:
        if not targets:
            return 0
        self._ensure()
        with self.conn.transaction():
            self._lock(project)
            return self.conn.execute(
                "DELETE FROM completed WHERE project = %s AND target = ANY(%s)", (project, targets)
            ).rowcount

    def _leases(
        self, project: str, holder: str | None = None, prefix: str | None = None, live_only: bool = False
    ) -> list[dict]:
        """`live_only` — отбросить истёкшие в самом запросе. Нужен всем читателям: они не реапят, поэтому
        «живость» не может держаться на том, что `_reap` успел отработать
        раньше в другом вызове."""
        sql = (
            "SELECT target, lease_id, holder, intent, resources, acquired_at, renewed_at, expires_at "
            "FROM leases WHERE project = %s"
        )
        params: list[Any] = [project]
        if live_only:
            sql += " AND expires_at > clock_timestamp()"
        if holder:
            sql += " AND holder = %s"
            params.append(holder)
        if prefix:
            sql += " AND target LIKE %s"
            params.append(prefix + "%")
        rows = self.conn.execute(sql + " ORDER BY acquired_at", params).fetchall()
        return [
            {
                "target": r["target"],
                "lease_id": str(r["lease_id"]),
                "holder": r["holder"],
                "intent": r["intent"],
                "resources": list(r["resources"] or []),
                "acquired_at": _iso(r["acquired_at"]),
                "renewed_at": _iso(r["renewed_at"]),
                "expires_at": _iso(r["expires_at"]),
            }
            for r in rows
        ]

    def list(self, project: str, holder: str | None = None, prefix: str | None = None) -> list[dict]:
        self._ensure()
        with self._read():
            self._lock(project)
            return self._leases(project, holder, prefix, live_only=True)

    def snapshot(self, project: str) -> tuple[list[dict], list[dict]]:
        """Согласованный снимок (leases, completed) одной транзакцией `READ ONLY` под lock'ом — основа ready() и
        read_state(). Истёкшие lease'ы не удаляются (и событий `expired` не появляется) и в снимок не попадают — их
        отсекает сам запрос; удаление — только gc или захват цели."""
        self._ensure()
        with self._read():
            self._lock(project)
            leases = self._leases(project, live_only=True)
            rows = self.conn.execute(
                "SELECT target, holder, at FROM completed WHERE project = %s ORDER BY at", (project,)
            ).fetchall()
            now = _now(self.conn)
        return leases, self._completed_rows(rows, now)

    def changes(self, project: str, cursor: int = 0, limit: int = 200) -> dict:
        limit = effective_page(limit)
        self._ensure()
        with self._read():
            self._lock(project)
            rows = self.conn.execute(
                "SELECT cursor, ts, kind, target, holder, payload FROM events WHERE project = %s AND cursor > %s "
                "ORDER BY cursor LIMIT %s",
                (project, cursor, limit),
            ).fetchall()
            horizon = self._events_horizon(project)
            oldest = (
                horizon + 1
                if horizon is not None
                else self.conn.execute(
                    "SELECT coalesce(min(cursor), 0) AS c FROM events WHERE project = %s", (project,)
                ).fetchone()["c"]
            )
        events = [
            {
                "cursor": r["cursor"],
                "ts": _iso(r["ts"]),
                "kind": r["kind"],
                "target": r["target"],
                "holder": r["holder"],
                "payload": r["payload"],
            }
            for r in rows
        ]
        out = {"events": events, "next_cursor": events[-1]["cursor"] if events else cursor, "oldest_cursor": oldest}
        if cursor and oldest and cursor < oldest - 1:
            out["resync"] = tr(
                "coord.store.changes.1",
                "курсор старше retention — события потеряны; пересинхронизируйтесь по файлам и list()",
            )
        return out

    # ------------------------------------------------- очередь влития
    MR_STATES = ("enqueued", "tested", "merged", "rejected")
    # Рёбра, а не произвольная смена строки: `merged` — терминальное (влитое не «разливается» обратно),
    # возврат на повторный прогон идёт только через `enqueued` и считается в `attempts`.
    MR_EDGES = {
        "enqueued": ("tested", "rejected"),
        "tested": ("merged", "rejected", "enqueued"),
        "rejected": ("enqueued",),
        "merged": (),
    }
    MR_KIND = {"enqueued": "mr_enqueued", "tested": "mr_tested", "merged": "mr_merged", "rejected": "mr_rejected"}
    MR_COLS = (
        "id, spec, lease_id, base_sha, head_sha, tested_sha, merged_sha, state, gate_result, "
        "attempts, created_at, updated_at"
    )

    @staticmethod
    def _mr_row(r) -> dict:
        return {
            "id": r["id"],
            "spec": r["spec"],
            "lease_id": str(r["lease_id"]) if r["lease_id"] else None,
            "base_sha": r["base_sha"],
            "head_sha": r["head_sha"],
            # три головы различаются: предъявленная при постановке, проверенная и влитая.
            # `None` — законный ответ: у заявки, закрытой до схемы 6, этих сведений не существует, и
            # подставлять `head_sha` нельзя — это и есть то расхождение, ради которого поля заведены
            "tested_sha": r["tested_sha"],
            "merged_sha": r["merged_sha"],
            "state": r["state"],
            "gate_result": r["gate_result"],
            "attempts": r["attempts"],
            "created_at": _iso(r["created_at"]),
            "updated_at": _iso(r["updated_at"]),
        }

    def mr_enqueue(
        self,
        project: str,
        mr_id: str,
        spec: str,
        holder: str,
        base_sha: str,
        head_sha: str,
        lease_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> dict:
        """«Готов к влитию» становится строкой с id и SHA, а не фразой в переписке.

        Повтор по тому же id не заводит вторую заявку и не переписывает голову: возвращается существующая
        строка с `ok: false` — расхождение `head_sha` обязано быть видно вызывающему, а не затёрто молча
        (голова может сдвинуться между «готов» и merge).
        Событие `mr_enqueued` пишется здесь же, в одной транзакции со строкой: состояние и его публикация
        не могут разойтись."""
        for name, value in (("id", mr_id), ("spec", spec), ("base_sha", base_sha), ("head_sha", head_sha)):
            if not str(value or "").strip():
                raise ClientError(tr("coord.store.mr_enqueue.1", "mr_enqueue: {name} обязателен", name=name))
        lid = self._uuid(lease_id, "lease_id") if lease_id else None
        self._ensure()
        with self.conn.transaction():
            self._lock(project)

            def do():
                row = self.conn.execute(
                    "INSERT INTO merge_requests (project, id, spec, lease_id, base_sha, head_sha, state) "
                    "VALUES (%s, %s, %s, %s, %s, %s, 'enqueued') ON CONFLICT (project, id) DO NOTHING "
                    f"RETURNING {self.MR_COLS}",
                    (project, mr_id, spec, lid, base_sha, head_sha),
                ).fetchone()
                if row is None:
                    cur = self.conn.execute(
                        f"SELECT {self.MR_COLS} FROM merge_requests WHERE project = %s AND id = %s", (project, mr_id)
                    ).fetchone()
                    return {"ok": False, "reason": "exists", **self._mr_row(cur)}
                self._event(
                    project,
                    "mr_enqueued",
                    f"mr:{mr_id}",
                    holder,
                    {
                        "spec": spec,
                        "base_sha": base_sha,
                        "head_sha": head_sha,
                        "state": "enqueued",
                        "lease_id": str(lid) if lid else None,
                    },
                )
                return {"ok": True, **self._mr_row(row)}

            return self._idem(project, idempotency_key, "mr_enqueue", do)

    def mr_transition(
        self,
        project: str,
        mr_id: str,
        state: str,
        holder: str,
        gate_result: dict | None = None,
        expected_head: str | None = None,
        reason: str | None = None,
        base_sha: str | None = None,
        idempotency_key: str | None = None,
        expected_state: str | None = None,
        tested_sha: str | None = None,
        merged_sha: str | None = None,
    ) -> dict:
        """Переход проверяется состоянием, а не текстом: запрещённое ребро и ушедшая голова —
        отказ с причиной, без события и без записи. Отказ возвращается, а не бросается: гонка двух воркеров
        на одной заявке — штатный исход очереди, а не ошибка вызывающего; ошибкой остаётся только
        несуществующее имя состояния.

        `expected_head` — голова, против которой шли проверки: если строка уже несёт другую, влить нечего.

        `expected_state` — состояние, которое вызывающий ВИДЕЛ, когда решал делать переход.
        Отказ `state_moved` отдельный от `bad_edge`, потому что
        ребро бывает законным и ПОСЛЕ чужого перехода: `rejected → enqueued` разрешено, и возврат на
        повторный прогон, решённый по строке в `enqueued`, применился бы к чужому отказу молча. Ключ
        идемпотентности внутри не строится: имя попытки знает только вызывающий (`worker.attempt_key`)."""
        if state not in self.MR_STATES:
            raise ClientError(
                tr(
                    "coord.store.mr_transition.1",
                    "state '{state}' не из {value2}",
                    state=state,
                    value2="|".join(self.MR_STATES),
                )
            )
        if expected_state is not None and expected_state not in self.MR_STATES:
            raise ClientError(
                tr(
                    "coord.store.mr_transition.2",
                    "expected_state '{expected_state}' не из {value2}",
                    expected_state=expected_state,
                    value2="|".join(self.MR_STATES),
                )
            )
        self._ensure()
        with self.conn.transaction():
            self._lock(project)

            def do():
                cur = self.conn.execute(
                    f"SELECT {self.MR_COLS} FROM merge_requests WHERE project = %s AND id = %s", (project, mr_id)
                ).fetchone()
                if cur is None:
                    return {"ok": False, "reason": "unknown", "id": mr_id}
                # предусловие вызывающего судится ПЕРЕД ребром: ребро отвечает на другой вопрос («такой
                # переход бывает?»), а здесь спрашивается «строка всё ещё та, по которой я решал?»
                if expected_state and cur["state"] != expected_state:
                    return {
                        "ok": False,
                        "reason": "state_moved",
                        "expected_state": expected_state,
                        "to": state,
                        **self._mr_row(cur),
                    }
                if state not in self.MR_EDGES[cur["state"]]:
                    return {"ok": False, "reason": "bad_edge", "from": cur["state"], "to": state, **self._mr_row(cur)}
                if expected_head and expected_head != cur["head_sha"]:
                    return {"ok": False, "reason": "head_moved", "expected_head": expected_head, **self._mr_row(cur)}
                # возврат на повторный прогон — единственное ребро, входящее в `enqueued`: счётчик не может
                # вырасти от обычного tested/merged («сколько раз заявка возвращалась»)
                bump = 1 if state == "enqueued" else 0
                # `base_sha` обновляется, когда воркер перебазировал заявку на свежую базу: строка обязана
                # называть базу, ПРОТИВ КОТОРОЙ шли проверки, иначе поле врёт после первого rebase.
                # COALESCE: не передали — не меняем, а не затираем пустотой.
                # `tested_sha`/`merged_sha` — тем же COALESCE, что `base_sha`: переход, который их не
                # называет, прежние значения не затирает. Иначе возврат заявки на повторный прогон стирал
                # бы сведения о том, что проверялось в прошлый заход
                row = self.conn.execute(
                    "UPDATE merge_requests SET state = %s, gate_result = %s, attempts = attempts + %s, "
                    "base_sha = COALESCE(%s, base_sha), tested_sha = COALESCE(%s, tested_sha), "
                    "merged_sha = COALESCE(%s, merged_sha), updated_at = clock_timestamp() "
                    "WHERE project = %s AND id = %s "
                    f"RETURNING {self.MR_COLS}",
                    (
                        state,
                        self._jsonb(cur["gate_result"] if gate_result is None else gate_result),
                        bump,
                        base_sha or None,
                        tested_sha or None,
                        merged_sha or None,
                        project,
                        mr_id,
                    ),
                ).fetchone()
                self._event(
                    project,
                    self.MR_KIND[state],
                    f"mr:{mr_id}",
                    holder,
                    {
                        "state": state,
                        "from": cur["state"],
                        "spec": row["spec"],
                        "base_sha": row["base_sha"],
                        "head_sha": row["head_sha"],
                        "tested_sha": row["tested_sha"],
                        "merged_sha": row["merged_sha"],
                        "attempts": row["attempts"],
                        "reason": reason,
                        "gate_result": row["gate_result"],
                    },
                )
                return {"ok": True, **self._mr_row(row)}

            return self._idem(project, idempotency_key, "mr_transition", do)

    def mr_events(self, project: str, mr_id: str, limit: int = 100) -> list[dict]:
        """Лента событий одной заявки (`mr:<id>`) — основа отчёта.

        Запрос идёт по индексу `(project, target, kind)` — одному на всех читателей событий цели
        (`has_release`, `done_lease_ids`, `targets_for_leases`), а не персонально для очереди."""
        limit = max(1, min(int(limit), 500))
        self._ensure()
        with self._read():
            rows = self.conn.execute(
                "SELECT cursor, ts, kind, holder, payload FROM events "
                "WHERE project = %s AND target = %s ORDER BY cursor LIMIT %s",
                (project, f"mr:{mr_id}", limit),
            ).fetchall()
        return [
            {
                "cursor": r["cursor"],
                "ts": _iso(r["ts"]),
                "kind": r["kind"],
                "holder": r["holder"],
                "payload": r["payload"],
            }
            for r in rows
        ]

    def mr_get(self, project: str, mr_id: str) -> dict | None:
        """Чтение заявки транзакцией `READ ONLY`: запрос статуса не может ничего записать."""
        self._ensure()
        with self._read():
            row = self.conn.execute(
                f"SELECT {self.MR_COLS} FROM merge_requests WHERE project = %s AND id = %s", (project, mr_id)
            ).fetchone()
        return self._mr_row(row) if row else None

    def mr_list(self, project: str, state: str | None = None, limit: int = 50) -> list[dict]:
        if state and state not in self.MR_STATES:
            raise ClientError(
                tr(
                    "coord.store.mr_list.1",
                    "state '{state}' не из {value2}",
                    state=state,
                    value2="|".join(self.MR_STATES),
                )
            )
        limit = max(1, min(int(limit), 500))
        sql = f"SELECT {self.MR_COLS} FROM merge_requests WHERE project = %s"
        params: list[Any] = [project]
        if state:
            sql += " AND state = %s"
            params.append(state)
        self._ensure()
        with self._read():
            rows = self.conn.execute(sql + " ORDER BY created_at LIMIT %s", params + [limit]).fetchall()
        return [self._mr_row(r) for r in rows]

    # `mr_*` здесь по той же причине, что `released`: событие о состоянии
    # заявки порождает только смена состояния в БД, иначе поддельный `mr_merged` утверждал бы влитие,
    # которого не было, и переход проверялся бы текстом, а не состоянием.
    LIFECYCLE_KINDS = (
        "chain_review",
        "claimed",
        "released",
        "expired",
        "allocated",
        "mr_enqueued",
        "mr_tested",
        "mr_merged",
        "mr_rejected",
    )

    def emit(
        self,
        project: str,
        kind: str,
        target: str | None,
        holder: str | None,
        payload: dict | None = None,
        idempotency_key: str | None = None,
    ) -> dict:
        """Граница доверия: события жизненного цикла порождают только внутренние операции store
        (claim/release/реап/allocate) — поддельный `released{done}` не должен попадать в сверку `task done`."""
        if kind in self.LIFECYCLE_KINDS:
            raise ClientError(
                tr(
                    "coord.store.emit.1",
                    "событие жизненного цикла '{kind}' пишет только бэкенд (claim/release/reap/allocate) — emit его не "
                    "принимает",
                    kind=kind,
                )
            )
        self._ensure()
        with self.conn.transaction():
            self._lock(project)

            def do():
                # следствие факта гейта — в той же транзакции и под тем же lock'ом, что публикация
                cleared = self.settle_on_status(project, kind, target, holder, payload)
                body = dict(payload or {})
                if cleared is not None:
                    body["completed_cleared"] = cleared
                out = {"ok": True, "cursor": self._event(project, kind, target, holder, body)}
                if cleared is not None:
                    out["completed_cleared"] = cleared
                return out

            return self._idem(project, idempotency_key, "emit", do)

    @staticmethod
    def settle_allowed(holder: str | None, payload: dict | None, record_holder: str | None) -> bool:
        """Правило источника: публикация `spec_status done` снимает запись
        `completed`, если `payload.source == "ci"` (джоб spec-status после merge гейт-коммита) ИЛИ holder события
        ≠ holder записи (`sdd approve` в approvals: `human/<by>` против сессии чекаута автора). Holder — сессия
        (`.sdd/session`, uuid7), не человек: событие из той же сессии, что и запись, ничего не снимает — `emit`
        доступен любому клиенту, `source` — строка payload, и без этого правила автор снимал бы свою запись сам,
        обходя C20."""
        p = payload or {}
        return p.get("source") == "ci" or (record_holder is not None and holder != record_holder)

    def settle_on_status(
        self, project: str, kind: str, target: str | None, holder: str | None, payload: dict | None
    ) -> bool | None:
        """Следствие события: `spec_status` с `status: done` по цели `spec:<id>` снимает её запись `completed`
        — тем же событием, которое делает завершение фактом гейта. Другие факты — пост-merge половина
        (`settle_completed`) и чужой `ready()` с отметкой в его дереве (`_snapshot`); по возрасту запись не снимается
        вовсе. None — событие не о статусе спеки; False — статус не
        `done`, записи нет или правило источника не пропустило; True — снята. Зовётся внутри транзакции `emit`."""
        if kind != "spec_status" or not (target or "").startswith("spec:"):
            return None
        if (payload or {}).get("status") != "done":
            return False
        row = self.conn.execute(
            "SELECT holder FROM completed WHERE project = %s AND target = %s", (project, target)
        ).fetchone()
        if row is None or not self.settle_allowed(holder, payload, row["holder"]):
            return False
        return (
            self.conn.execute("DELETE FROM completed WHERE project = %s AND target = %s", (project, target)).rowcount
            > 0
        )

    def settle_completed(self, project: str, targets: list[str], idempotency_key: str | None = None) -> dict:
        """Снятие записей `completed` целей, отмеченных `[x]` в `main` пост-merge половиной интеграции:
        факт — отметка в `main`, ключ — `settle:merged:<sha>` (тот же SHA, что у
        события `merged`; префикс свой, потому что один ключ двумя операциями контракт запрещает — C8/C23).
        Повтор пост-merge по тому же merge возвращает сохранённый ответ и не снимает ничего лишнего."""
        self._ensure()
        with self.conn.transaction():
            self._lock(project)

            def do():
                if not targets:
                    return {"ok": True, "cleared": []}
                rows = self.conn.execute(
                    "DELETE FROM completed WHERE project = %s AND target = ANY(%s) RETURNING target",
                    (project, list(targets)),
                ).fetchall()
                return {"ok": True, "cleared": sorted(r["target"] for r in rows)}

            return self._idem(project, idempotency_key, "settle_completed", do)

    def abandon_completed(
        self,
        project: str,
        target: str,
        holder: str,
        by: str | None,
        note: str | None = None,
        idempotency_key: str | None = None,
    ) -> dict:
        """Снятие записи `completed` цели человеком — независимо от holder'а записи. По возрасту запись не снимается
        нигде, поэтому забытую запись невлитой работы снимает только её отказ или человек. `by` обязателен, как у
        `release(force)`. Запись была — событие `released` с `outcome: abandoned`, `by`, `from_holder` (holder записи),
        `note` и `completed_cleared: true`, без `lease_id`: лизы у записи нет; держатель события — сессия
        вызывающего. Исход — `abandoned`, а не `handed_off`: запись снимается, а не передаётся. Записи нет —
        `cleared: false`, события нет."""
        if not (by or "").strip():
            raise ClientError(tr("coord.store.abandon_completed.1", "abandon_completed требует by (имя человека)"))
        self._ensure()
        with self.conn.transaction():
            self._lock(project)

            def do():
                row = self.conn.execute(
                    "DELETE FROM completed WHERE project = %s AND target = %s RETURNING holder", (project, target)
                ).fetchone()
                if row is None:
                    return {"ok": True, "target": target, "cleared": False}
                self._event(
                    project,
                    "released",
                    target,
                    holder,
                    {
                        "outcome": "abandoned",
                        "by": by,
                        "from_holder": row["holder"],
                        "note": note,
                        "completed_cleared": True,
                    },
                )
                return {"ok": True, "target": target, "cleared": True, "from_holder": row["holder"], "by": by}

            return self._idem(project, idempotency_key, "abandon_completed", do)

    def gc(
        self,
        project: str | None,
        days: int = 30,
        stale_minutes: int = 60,
        daily: bool = False,
        settle_targets: list[str] | tuple[str, ...] = (),
    ) -> dict:
        """Сборщик: реап просроченных лиз (событие `expired`), возврат заявок очереди, брошенных умершим воркером
        (`_reclaim_mrs`), и удаление событий старше горизонта `days` — для проекта или всех проектов. Каждый
        проект списка проходит одно тело (`_gc_project`) под своим замком; замки берутся в отсортированном
        порядке, проход — одна транзакция. Записи `completed` по возрасту не снимаются: их снимает только факт
        (`settle_on_status`, `settle_completed`, чужой `ready()` с отметкой в дереве, суточный проход по отметкам
        в main), поэтому `completed_deleted` ручного прохода — 0. Просроченные ключи идемпотентности снимаются
        одним оператором вне тела проекта: список проектов их не сужает.

        `daily=True` — суточный проход одного проекта (`_gc_daily`): его зовёт `sdd integrate`, и только он
        читает и ставит метку прохода. Ручной проход метку не читает и не трогает: он идёт всегда."""
        days = max(1, int(days))
        stale_minutes = max(1, int(stale_minutes))
        if daily:
            if not project:
                raise ClientError(tr("coord.store.gc.1", "gc: суточный проход — для одного проекта, а не для всех"))
            return self._gc_daily(project, days, stale_minutes, [str(t) for t in settle_targets])
        if settle_targets:
            raise ClientError(tr("coord.store.gc.2", "gc: settle_targets — только в суточном проходе (daily)"))
        self._ensure()
        with self.conn.transaction():
            cond, params = ("WHERE project = %s", [project]) if project else ("", [])
            w = cond + (" AND" if cond else "WHERE")
            # второй UNION — не «заодно»: без него проект, у которого заклинила ТОЛЬКО заявка, в список прохода
            # по всем проектам не попал бы — lock'а на него не взяли бы, `_reclaim_mrs` по нему не позвали бы,
            # и правило не сработало бы ни разу (явный --project кладёт свой проект в список и без этого UNION).
            # Третий — проекты с событиями старше горизонта: удаление событий идёт телом проекта под его
            # замком, и проект без лиз и заявок иначе в список не попал бы.
            projects = sorted(
                {
                    r["p"]
                    for r in self.conn.execute(
                        f"SELECT DISTINCT project AS p FROM leases {w} expires_at <= clock_timestamp() "
                        f"UNION SELECT DISTINCT project FROM merge_requests {w} state = 'tested' "
                        "AND updated_at < clock_timestamp() - make_interval(mins => %s) "
                        f"UNION SELECT DISTINCT project FROM events {w} ts < clock_timestamp() - make_interval(days => %s)",
                        params + params + [stale_minutes] + params + [days],
                    ).fetchall()
                }
                | ({project} if project else set())
            )
            for p in projects:
                self._lock(p)
            expired = reclaimed = ev = 0
            for p in projects:
                e, r, d = self._gc_project(p, days, stale_minutes)
                expired, reclaimed, ev = expired + e, reclaimed + r, ev + d
            idem = self.conn.execute(f"DELETE FROM idempotency {w} expires_at <= clock_timestamp()", params).rowcount
        return {
            "ok": True,
            "project": project or "*",
            "days": days,
            "stale_minutes": stale_minutes,
            "leases_expired": expired,
            "completed_deleted": 0,
            "mrs_reclaimed": reclaimed,
            "events_deleted": ev,
            "idempotency_deleted": idem,
            "projects": projects,
        }

    def _gc_daily(self, project: str, days: int, stale_minutes: int, settle_targets: list[str]) -> dict:
        """Суточный проход проекта — одна транзакция под замком проекта.

        Замок берётся ДО чтения метки `gc_last_run`: второй одновременный вызов ждёт его и в READ COMMITTED читает
        метку первого уже зафиксированной, поэтому два параллельных вызова дают один проход. Метка моложе суток —
        ответ `ran: false` без изменений. Иначе в той же транзакции снимаются записи `completed` целей
        `settle_targets` (их отметку в main сверил вызывающий: `[x]` задачи или `status: done` спеки), идёт то же
        тело `_gc_project`, снимаются просроченные ключи идемпотентности проекта и ставится метка. Снятие записей
        идёт раньше тела: события снятой цели теряют защиту в том же проходе, как у реапа. Упал любой шаг —
        откатывается всё, метки нет, и следующий вызов пробует снова. Возраст метки судит `is_stale` по часам БД,
        как правило `stale_projects`. Оба ответа называют число записей и возраст старшей."""
        self._ensure()
        with self.conn.transaction():
            self._lock(project)
            mark = self.conn.execute(
                "SELECT updated_at, clock_timestamp() AS now FROM coord_project_state "
                "WHERE project = %s AND key = 'gc_last_run'",
                (project,),
            ).fetchone()
            if mark and not self.is_stale(mark["updated_at"], mark["now"], 24):
                return {
                    "ok": True,
                    "project": project,
                    "ran": False,
                    "last_run": _iso(mark["updated_at"]),
                    **self._completed_pending(project),
                }
            settled = (
                [
                    r["target"]
                    for r in self.conn.execute(
                        "DELETE FROM completed WHERE project = %s AND target = ANY(%s) RETURNING target",
                        (project, settle_targets),
                    ).fetchall()
                ]
                if settle_targets
                else []
            )
            expired, reclaimed, ev = self._gc_project(project, days, stale_minutes)
            idem = self.conn.execute(
                "DELETE FROM idempotency WHERE project = %s AND expires_at <= clock_timestamp()", (project,)
            ).rowcount
            self.conn.execute(
                "INSERT INTO coord_project_state (project, key, value) "
                "VALUES (%s, 'gc_last_run', clock_timestamp()::text) "
                "ON CONFLICT (project, key) DO UPDATE SET value = EXCLUDED.value, updated_at = clock_timestamp()",
                (project,),
            )
            pending = self._completed_pending(project)
        return {
            "ok": True,
            "project": project,
            "ran": True,
            "days": days,
            "stale_minutes": stale_minutes,
            "leases_expired": expired,
            "completed_deleted": len(settled),
            "settled": sorted(settled),
            "mrs_reclaimed": reclaimed,
            "events_deleted": ev,
            "idempotency_deleted": idem,
            **pending,
        }

    def _completed_pending(self, project: str) -> dict:
        """Число записей `completed` проекта и возраст старшей в секундах (int) или None без записей.

        Возраст считается здесь, а не в SQL: `extract(epoch …)` дал бы numeric → Decimal, который `json.dumps`
        ответа не сериализует; min(at) и часы БД — одним запросом. Транзакцию держит вызывающий."""
        done = self.conn.execute(
            "SELECT count(*) AS n, min(at) AS oldest, clock_timestamp() AS now FROM completed WHERE project = %s",
            (project,),
        ).fetchone()
        oldest_s = None if done["oldest"] is None else int((done["now"] - done["oldest"]).total_seconds())
        return {"completed_pending": done["n"], "completed_oldest_s": oldest_s}

    def _gc_project(self, project: str, days: int, stale_minutes: int) -> tuple[int, int, int]:
        """Тело сборщика для одного проекта; замок проекта держит вызывающий. `(лиз снято, заявок возвращено,
        событий удалено)`.

        Порядок несущий: реап раньше удаления — строка истёкшей лизы снимается, и её события теряют защиту в
        том же проходе. События хранятся при любом возрасте у целей с записью `completed` или строкой `leases`
        (живой или истёкшей, ещё не снятой) и у открытых замечаний: их читают сверка трейлеров, цепочка лиз и
        свёртка замечаний. Закрытое замечание уходит ЦЕЛИКОМ — `add` и все `resolve` одним оператором: снятый
        один `add` прочитался бы потерей (`orphan_resolves`). Правило «закрыто» — то же, что у `fold_remarks`:
        `resolve` идёт после первого `add`. Ключ `events_horizon` растёт до наибольшего удалённого курсора и не
        уменьшается: перезапись меньшим значением сняла бы `resync` с курсоров между старым и новым горизонтом."""
        expired = self._reap(project)
        reclaimed = self._reclaim_mrs(project, stale_minutes)
        cutoff = "clock_timestamp() - make_interval(days => %s)"
        common = self.conn.execute(
            "WITH d AS (DELETE FROM events e WHERE e.project = %s AND e.kind <> 'remark' "
            f"AND e.ts < {cutoff} "
            "AND NOT EXISTS (SELECT 1 FROM leases l WHERE l.project = e.project AND l.target = e.target) "
            "AND NOT EXISTS (SELECT 1 FROM completed c "
            "WHERE c.project = e.project AND c.target = e.target) "
            "RETURNING e.cursor) SELECT count(*) AS n, max(cursor) AS m FROM d",
            (project, days),
        ).fetchone()
        remarks = self.conn.execute(
            "WITH r AS (SELECT payload->>'id' AS rid, "
            "min(cursor) FILTER (WHERE payload->>'state' = 'open') AS first_add, "
            "max(cursor) FILTER (WHERE payload->>'state' IN ('accepted', 'rejected')) AS last_resolve, "
            "max(ts) AS newest FROM events WHERE project = %s AND kind = 'remark' GROUP BY payload->>'id'), "
            "d AS (DELETE FROM events e USING r WHERE e.project = %s AND e.kind = 'remark' "
            "AND e.payload->>'id' = r.rid AND r.first_add IS NOT NULL AND r.last_resolve > r.first_add "
            f"AND r.newest < {cutoff} "
            "AND NOT EXISTS (SELECT 1 FROM leases l WHERE l.project = e.project AND l.target = e.target) "
            "AND NOT EXISTS (SELECT 1 FROM completed c "
            "WHERE c.project = e.project AND c.target = e.target) "
            "RETURNING e.cursor) SELECT count(*) AS n, max(cursor) AS m FROM d",
            (project, project, days),
        ).fetchone()
        tops = [x["m"] for x in (common, remarks) if x["n"]]
        if tops:
            self.conn.execute(
                "INSERT INTO coord_project_state (project, key, value) VALUES (%s, 'events_horizon', %s) "
                "ON CONFLICT (project, key) DO UPDATE SET "
                "value = GREATEST(coord_project_state.value::bigint, EXCLUDED.value::bigint)::text, "
                "updated_at = clock_timestamp()",
                (project, str(max(tops))),
            )
        return expired, reclaimed, common["n"] + remarks["n"]

    def lease_by_id(self, project: str, lease_id: str) -> dict | None:
        """ЖИВАЯ лиза по id: цель, держатель, срок — или None.

        Срок считает БД (`expires_at > clock_timestamp()`), а не вызывающий: иначе ответ зависел бы от
        часов чекаута, а они расходятся. Освобождённая, истёкшая и никогда не выданная лиза дают один и
        тот же ответ `None` — для решения «работать под этой лизой нельзя» различие не нужно, а в отказе
        называются все три причины."""
        lid = self._uuid(lease_id, "lease_id")
        self._ensure()
        with self._read():
            row = self.conn.execute(
                "SELECT target, holder, expires_at FROM leases WHERE project = %s AND lease_id = %s "
                "AND expires_at > clock_timestamp()",
                (project, lid),
            ).fetchone()
        return (
            {"target": row["target"], "holder": row["holder"], "expires_at": _iso(row["expires_at"])} if row else None
        )

    def lease_predecessors(self, project: str, target: str) -> dict[str, str]:
        """`{lease_id: prev_lease_id}` по событиям `claimed` цели — цепочка пере-claim.

        Источник только события, как у `done_lease_ids`: сборщик хранит события цели, пока у неё есть запись
        `completed` или лиза; у цели без них за горизонтом цепочка не находится, и это честнее, чем молча
        принять трейлер на слово. Подделать запись нельзя: `claimed` не входит в
        клиентские виды событий, её пишет только настоящий `claim` в транзакции вставки."""
        self._ensure()
        with self._read():
            rows = self.conn.execute(
                "SELECT payload->>'lease_id' AS lease_id, payload->>'prev_lease_id' AS prev FROM events "
                "WHERE project = %s AND target = %s AND kind = 'claimed' "
                "AND payload->>'prev_lease_id' IS NOT NULL",
                (project, target),
            ).fetchall()
        return {str(r["lease_id"]).lower(): str(r["prev"]).lower() for r in rows if r["lease_id"]}

    def has_release(self, project: str, target: str) -> bool:
        """Завершение цели зафиксировано: событие released{done} или запись completed."""
        self._ensure()
        with self._read():
            row = self.conn.execute(
                "SELECT 1 FROM completed WHERE project = %s AND target = %s "
                "UNION ALL SELECT 1 FROM events WHERE project = %s AND target = %s AND kind = 'released' "
                "AND payload->>'outcome' = 'done' LIMIT 1",
                (project, target, project, target),
            ).fetchone()
        return row is not None

    def done_lease_ids(self, project: str, target: str) -> list[str]:
        """lease_id всех событий released{outcome: done} по цели (порядок = курсор) — для сверки с трейлерами
        `Lease:` коммитов (`sdd task done`). Источник только события: пока у цели есть запись `completed` или
        лиза, сборщик их хранит при любом возрасте; у цели без них за горизонтом (`gc --days`) список пуст."""
        self._ensure()
        with self._read():
            rows = self.conn.execute(
                "SELECT DISTINCT ON (payload->>'lease_id') payload->>'lease_id' AS lease_id, cursor FROM events "
                "WHERE project = %s AND target = %s AND kind = 'released' AND payload->>'outcome' = 'done' "
                "AND payload->>'lease_id' IS NOT NULL ORDER BY payload->>'lease_id', cursor",
                (project, target),
            ).fetchall()
        return [r["lease_id"] for r in sorted(rows, key=lambda r: r["cursor"])]

    def release_fact(self, project: str, lease_id: str) -> dict | None:
        """Факт `released` по `lease_id` — `outcome`, владелец и эмитент.

        Ключ — `lease_id`, а не цель: у `keepalive` на руках только id, и спрашивать больше не о чем —
        строки лизы в таблице нет НИ при освобождении, НИ при истечении (`release` её удаляет), поэтому
        «штатно отпущена» и «потеряна» в таблице выглядят одинаково. Единственный источник различия —
        событие, и второго ответчика на этот вопрос не появляется.

        Отдаются ОБА имени, а решение о «своём holder'е» остаётся вызывающему:
        * `from_holder` — владелец лизы, когда её снял НЕ он сам (`force`): так интегратор закрывает лизу
          агента пост-merge, эмитентом стоит `ci/…`, а владельцем остаётся агент;
        * `released_by` — эмитент события, и при обычном самоосвобождении `from_holder` в payload нет
          вовсе, то есть владелец — именно эмитент.
        Владельцем считается `from_holder` при наличии этого поля, иначе `released_by`.
        """
        self._ensure()
        # Отбор по лизе — материализованным подзапросом, а не `… ORDER BY cursor DESC LIMIT 1` прямо по таблице: у
        # выражения частичного индекса `payload->>'lease_id'` нет статистики, планировщик ждёт сотни совпадений и
        # берёт обратный проход по ключу курсора — на старой лизе это вся таблица.
        # Материализация сначала отбирает строки лизы по частичному индексу, и порядок
        # сортируется уже на них; от того, собрана ли статистика, выбор плана больше не зависит.
        with self._read():
            row = self.conn.execute(
                "WITH fact AS MATERIALIZED (SELECT payload->>'outcome' AS outcome, payload->>'from_holder' AS from_holder, "
                "holder, cursor FROM events WHERE project = %s AND kind = 'released' AND payload->>'lease_id' = %s) "
                "SELECT outcome, from_holder, holder, cursor FROM fact ORDER BY cursor DESC LIMIT 1",
                (project, lease_id),
            ).fetchone()
        if row is None:
            return None
        return {"outcome": row["outcome"], "from_holder": row["from_holder"], "released_by": row["holder"]}

    def targets_for_leases(self, project: str, lease_ids: list[str]) -> dict[str, str]:
        """Обратное к done_lease_ids: {lease_id: target} по событиям released{outcome: done} проекта —
        цели ветки для `sdd integrate` из трейлеров `Lease:` её коммитов.
        Только события: у цели без записи `completed` и без лизы за горизонтом (`gc --days`) lease не находится.
        Невалидные id пропускаются."""
        ids = sorted({str(x).lower() for x in lease_ids if x})
        if not ids:
            return {}
        self._ensure()
        with self._read():
            rows = self.conn.execute(
                "SELECT DISTINCT payload->>'lease_id' AS lease_id, target FROM events "
                "WHERE project = %s AND kind = 'released' AND payload->>'outcome' = 'done' "
                "AND payload->>'lease_id' = ANY(%s)",
                (project, ids),
            ).fetchall()
        return {r["lease_id"]: r["target"] for r in rows}

    def purge_projects(self, prefixes: list[str], dry_run: bool = False) -> dict:
        """Удалить данные проектов по префиксам имени (стенд: e2e-*, conformance-*, ci-local-*).
        Сравнение строковое (не LIKE): `%`/`_` — ошибка клиента; префикс обязан оканчиваться на `-` (иначе `--yes`).

        `merge_requests` входит в набор, потому что иначе её не чистил бы никто: ни ловушка e2e (те же пять
        таблиц), ни `gc` (он читает таблицу как источник списка проектов, а удаляет из `completed`/`events`/
        `idempotency`), и строки заявок стендовых проектов копились бы.

        Удаление строки снимает сторож «такая заявка уже была» (`mr_enqueue` по тому же id отвечает
        `exists`), поэтому для ЖИВОГО проекта это опасно, а для стендового префикса именно нужно — и
        разводит эти два случая правило префикса выше, а не осторожность вызывающего."""
        for p in prefixes:
            if not p or any(ch in p for ch in "%_"):
                raise ClientError(
                    tr("coord.store.purge_projects.1", "purge: префикс '{p}' пуст или содержит маску %/_", p=p)
                )
        self._ensure()
        out: dict[str, int] = {}
        with self.conn.transaction():
            for table, col in (
                ("leases", "project"),
                ("completed", "project"),
                ("events", "project"),
                ("idempotency", "project"),
                ("coord_seq", "namespace"),
                ("merge_requests", "project"),
                ("coord_project_state", "project"),
            ):
                n = 0
                for p in prefixes:
                    q = (
                        f"SELECT count(*) AS n FROM {table} WHERE left({col}, %s) = %s"
                        if dry_run
                        else f"DELETE FROM {table} WHERE left({col}, %s) = %s"
                    )
                    cur = self.conn.execute(q, (len(p), p))
                    n += cur.fetchone()["n"] if dry_run else cur.rowcount
                out[table] = n
        return {"ok": True, "dry_run": dry_run, "prefixes": prefixes, **out}

    STALE_CLOCKS = (
        ("events", "project", "ts"),
        ("leases", "project", "renewed_at"),
        ("completed", "project", "at"),
        ("idempotency", "project", "created_at"),
        ("merge_requests", "project", "updated_at"),
        ("coord_project_state", "project", "updated_at"),
    )
    """Столбцы ПОСЛЕДНЕЙ АКТИВНОСТИ по таблицам. Выбраны замером
    схемы, а не по имени: у `leases` три столбца времени, и активность — `renewed_at`, а не `expires_at`
    (тот срок, а не действие). У `coord_seq` столбца времени НЕТ ВОВСЕ — значит проект, чей единственный
    след это `coord_seq`, возраста не имеет и не сметается; граница названа здесь, а не обнаружится
    пустым результатом."""

    def stale_projects(self, prefix: str, hours: int) -> list[str]:
        """Проекты с префиксом `prefix`, чья ПОСЛЕДНЯЯ активность старше `hours` — по часам БАЗЫ.

        Часы здесь несущие: возраст считается `clock_timestamp()` той же базы, где лежат строки, а не
        часами хоста. Смешивать шкалы нельзя — на их расхождении порог однажды снесёт живое, и для
        каталога прогона возраст берётся отдельно, по `mtime`.

        Префикс обязан оканчиваться на `-` и не несёт масок `%`/`_`: у уборки по возрасту нет
        человеческого `--yes`, поэтому правило префикса — её единственная граница. `e2e` без дефиса
        захватил бы `e2eprod`, и отказ говорит это словами."""
        if not prefix or any(ch in prefix for ch in "%_"):
            raise ClientError(
                tr(
                    "coord.store.stale_projects.1",
                    "stale_projects: префикс '{prefix}' пуст или содержит маску %/_",
                    prefix=prefix,
                )
            )
        if not prefix.endswith("-"):
            raise ClientError(
                tr(
                    "coord.store.stale_projects.2",
                    "stale_projects: префикс '{prefix}' обязан оканчиваться на '-' — иначе он захватит соседние имена "
                    "('e2e' взял бы и 'e2eprod')",
                    prefix=prefix,
                )
            )
        if hours <= 0:
            raise ClientError(
                tr(
                    "coord.store.stale_projects.3",
                    "stale_projects: порог {hours} ч не положителен — уборка без порога снесла бы данные идущего прогона",
                    hours=hours,
                )
            )
        self._ensure()
        union = " UNION ALL ".join(
            f"SELECT {col} AS p, {ts} AS t FROM {tbl} WHERE left({col}, %s) = %s" for tbl, col, ts in self.STALE_CLOCKS
        )
        args: list = []
        for _ in self.STALE_CLOCKS:
            args += [len(prefix), prefix]
        # Чтение идёт через домашний `_read()`, а не голым `conn.execute`, и это НЕ стиль. Соединение
        # `autocommit=False`, поэтому голое чтение оставляет транзакцию ОТКРЫТОЙ, и следующий
        # `purge_projects` становится САВЕПОЙНТОМ внутри неё: его `transaction()` на выходе савепойнт
        # отпускает, но внешнюю транзакцию не коммитит, а при выходе процесса она откатывается.
        # Без этого уборка доложила бы «снято строк N», а строки остались бы все — отчёт об
        # успехе без удаления. Ловится только сверкой состояния БД, не кодом возврата.
        with self._read():
            rows = self.conn.execute(
                f"SELECT p, max(t) AS last, clock_timestamp() AS now FROM ({union}) u GROUP BY p ORDER BY p", args
            ).fetchall()
        # Правило возраста живёт в ОДНОМ месте — здесь, а не копией в SQL: база отдаёт свои часы
        # ЗНАЧЕНИЕМ (`now`), и сравнение делает `is_stale`. Так у правила один исполнитель и один тест,
        # а не «утверждение про SQL» рядом с «утверждением про поведение».
        return [r["p"] for r in rows if self.is_stale(r["last"], r["now"], hours)]

    @staticmethod
    def is_stale(last, now, hours: int) -> bool:
        """Старее ли последняя активность, чем `hours` до `now`. Оба времени — с ОДНИХ часов.

        Отдельная функция, а не выражение внутри запроса: порог проверяется парой по обе стороны
        границы (23 часа щадятся, 25 сметаются), и мутация числа роняет первую половину. Внутри SQL та же
        проверка была бы утверждением о тексте запроса, а не о правиле."""
        if last is None or now is None:
            return False
        return (now - last).total_seconds() > hours * 3600

    def stats(self, project: str) -> dict:
        self._ensure()
        with self._read():
            self._lock(project)
            leases = self.conn.execute(
                "SELECT count(*) AS n FROM leases WHERE project = %s AND expires_at > clock_timestamp()", (project,)
            ).fetchone()["n"]
            last = self.conn.execute(
                "SELECT coalesce(max(cursor), 0) AS c FROM events WHERE project = %s", (project,)
            ).fetchone()["c"]
            pending = self._completed_pending(project)
        return {
            "project": project,
            "active_leases": leases,
            "last_cursor": last,
            **pending,
            "reconnects": self.reconnects,
            "schema_version": self.schema_version(),
            "client_schema_version": SCHEMA_VERSION,
            "no_lock": bool(os.environ.get("SDD_COORD_NO_LOCK")),
        }


def _retrying(fn):
    """Обрыв соединения обнаруживается только на неудачной операции: повторяем один раз
    после переподключения, чтобы первый вызов после kill/idle-timeout не падал наружу.
    Исчерпание мест (`is_saturation`) — не обрыв: исключение идёт наружу без переподключения."""
    import functools

    @functools.wraps(fn)
    def wrapper(self, *a, **kw):
        import psycopg

        try:
            return fn(self, *a, **kw)
        except (psycopg.OperationalError, psycopg.InterfaceError) as exc:
            if is_saturation(exc):
                raise
            try:
                self.conn.close()
            except Exception:
                pass
            self.conn = None
            self._ensure()
            return fn(self, *a, **kw)

    return wrapper


for _name in (
    "review",
    "allocate",
    "claim",
    "renew",
    "release",
    "completed",
    "clear_completed",
    "settle_completed",
    "abandon_completed",
    "list",
    "snapshot",
    "changes",
    "emit",
    "gc",
    "stats",
    "init_schema",
    "schema_version",
    "check_schema",
    "has_release",
    "done_lease_ids",
    "targets_for_leases",
    "purge_projects",
):
    setattr(PostgresStore, _name, _retrying(getattr(PostgresStore, _name)))


def with_search_path(dsn: str, schema: str) -> str:
    """DSN с search_path на изолированную схему (conformance): `options=-csearch_path=<schema>`."""
    sep = "&" if "?" in dsn else "?"
    return f"{dsn}{sep}options=-csearch_path%3D{schema}"


def open_store(dsn: str, check: bool = True) -> PostgresStore:
    """Открыть store без DDL; check=True сверяет версию схемы (SchemaError → `sdd coord init`)."""
    # ТРИ РАЗНЫХ ВХОДА — у каждого свой текст. ОТСУТСТВИЕ строки подключения нельзя выдавать за ЧУЖОЙ
    # протокол: принимающий пошёл бы искать поддержку своей СУБД вместо своей настройки.
    if not dsn:
        # Причины здесь НЕРАЗЛИЧИМЫ: обе приходят пустой строкой (`coord_dsn()` отдаёт None и когда
        # ключа нет, и когда переменная не раскрыта, а вызывающий подставляет ""). Поэтому названы
        # ОБА повода как возможные — выдумать один значило бы повторить тот же дефект в другую
        # сторону. Имя КОНКРЕТНОЙ переменной тут назвать НЕЛЬЗЯ и не нужно: этого знания у сменного
        # бэкенда нет, а литерал имени переменной поставил бы имя ПЛАТФОРМЫ каждому проекту
        # (у принимающего в `[coord] dsn` своя).
        raise ValueError(
            tr(
                "coord.store.open_store.1",
                "строка подключения не задана: нет `[coord] dsn` в sdd.toml или переменная в нём не раскрыта — задайте "
                "ключ либо подайте переменную в окружение оболочки и повторите",
            )
        )
    if "://" not in dsn:
        # Строка ЕСТЬ, но схемы в ней нет — это НЕ чужая схема и НЕ отсутствие настройки: третий
        # вход, и у него свой текст. Сам DSN в сообщение не вклеиваем: в нём бывает пароль, а наш
        # redact стоит у вызывающего, не здесь.
        raise ValueError(
            tr(
                "coord.store.open_store.2",
                "в строке подключения нет схемы (ожидается `postgresql://…`): проверьте `[coord] dsn` в sdd.toml",
            )
        )
    if not dsn.startswith(("postgres://", "postgresql://")):
        # Здесь схема ЕСТЬ и она действительно чужая — «неподдерживаемый DSN» верен.
        scheme = dsn.split("://", 1)[0]
        raise ValueError(
            tr(
                "coord.store.open_store.3",
                "неподдерживаемый DSN (схема '{scheme}'): реализован бэкенд PostgreSQL (другие — по "
                "docs/coordination-contract.md через conformance)",
                scheme=scheme,
            )
        )
    store = PostgresStore(dsn)
    if check:
        try:
            store.check_schema()
        except SchemaError:
            store.close()
            raise
    return store


def dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2, default=str)
