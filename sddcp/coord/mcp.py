"""MCP-сервер координации `sdd-coord` (запуск: `sdd mcp coord`, stdio).

Тулы: ready, claim, renew, release, list_leases, changes, allocate, emit, coord_status.
Holder — на чекаут (SDD_HOLDER или local/<host>/<user>/<agent>/<session-id из .sdd/session>):
стабилен между рестартами; worktree на сессию → свой holder.

Соединение принадлежит вызову инструмента: вызов открывает своё и закрывает его в конце, одновременные вызовы
соединение не делят. Между вызовами сервер держит только профиль — DSN, проект и holder; схема проверяется при
построении профиля, а не на каждом соединении.

Ошибки — данные: `mode: saturated` — у сервера кончились места, координация жива (повтор через несколько секунд,
сам вызов не повторяет); `mode: advisory` только когда store действительно недоступен (после одной повторной
попытки с переподключением); ошибки вызывающей стороны — `mode: client_error`; всё остальное —
`mode: internal_error` с трейсом в stderr (лог сервера).
"""

from __future__ import annotations

import functools
import sys
import threading
import traceback

from ..core.common import redact_dsn
from ..i18n import tr
from ..i18n.mcp import Tools
from .cli import claim_hints, lost_hint
from .service import CoordService, default_ttl
from .store import ClientError, PostgresStore, SchemaError, is_saturation, saturation_hint, schema_hint

try:  # mcp >= 2.0
    from mcp.server import MCPServer as _Server
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP as _Server

mcp = Tools(_Server, "sdd-coord")


def _first_service() -> CoordService:
    """Сервис первого вызова процесса: DSN, проект и holder из окружения, `open_store` с проверкой схемы. Зовётся при
    первом обращении к координации, а не при запуске сервера."""
    from ..core import common as sdd

    return CoordService.from_env(sdd.coord_dsn())


class Profile:
    """То, что живёт между вызовами: DSN, проект и holder — без соединения. Строится первым вызовом процесса
    через `CoordService.from_env` (там `open_store` проверяет схему), и хранилище этой проверки отдаётся тому же
    вызову: попытка соединения у него тоже одна. Остальные вызовы соединяются без проверки схемы."""

    def __init__(self):
        self.dsn: str | None = None
        self.project: str | None = None
        self.holder: str | None = None
        self._lock = threading.Lock()

    def service(self) -> CoordService:
        with self._lock:
            dsn, project, holder = self.dsn, self.project, self.holder
        if dsn is not None:
            return CoordService(PostgresStore(dsn), project, holder)
        # Соединение и проверка схемы — вне замка: иначе при недоступном сервере одновременные вызовы ждали бы
        # попыток соединения друг друга по очереди. Два одновременных первых вызова проверят схему дважды — это
        # цена старта; публикуется профиль первого достроившего, хранилище каждого закроет его же вызов.
        first = _first_service()
        with self._lock:
            if self.dsn is None:
                self.dsn, self.project, self.holder = first.store.dsn, first.project, first.holder
        return first

    def reset(self) -> None:
        """Забыть профиль: следующий вызов построит его заново и снова проверит схему."""
        with self._lock:
            self.dsn = self.project = self.holder = None


_profile = Profile()
_local = threading.local()


class _Slot:
    """Место одного вызова: профиль и сервис вызова, созданный при первом `svc()`."""

    def __init__(self, profile: Profile):
        self.profile = profile
        self.svc: CoordService | None = None


def call(profile: Profile, fn, *a, **kw):
    """Исполнить инструмент со своим местом в `threading.local`: синхронный инструмент идёт в рабочем потоке, и у
    одновременных вызовов места разные. В конце хранилище вызова закрывается, место очищается — даже при ошибке."""
    prev = getattr(_local, "slot", None)
    slot = _Slot(profile)
    _local.slot = slot
    try:
        return fn(*a, **kw)
    finally:
        _local.slot = prev
        if slot.svc is not None:
            try:
                slot.svc.store.close()
            except Exception:
                pass


class OutsideCall(Exception):
    """`svc()` позван вне вызова инструмента — дефект кода, а не сбой координации (не `RuntimeError`, который
    `guarded` читает как «координация не настроена»)."""


def svc() -> CoordService:
    """Сервис текущего вызова; создаётся лениво при первом обращении, повторный `svc()` в том же вызове второго
    соединения не открывает."""
    slot = getattr(_local, "slot", None)
    if slot is None:
        raise OutsideCall(tr("coord.mcp.svc.1", "svc() зовут только внутри вызова инструмента"))
    if slot.svc is None:
        slot.svc = slot.profile.service()
    return slot.svc


def _reset(profile: Profile | None = None) -> None:
    """Забыть профиль (по умолчанию — профиль сервера): следующий вызов проверит схему заново."""
    (profile or _profile).reset()


def _is_transient(exc: Exception) -> bool:
    try:
        import psycopg

        return isinstance(exc, (psycopg.OperationalError, psycopg.InterfaceError))
    except ImportError:
        return False


def _is_client(exc: Exception) -> bool:
    """Ошибка вызывающей стороны: невалидные аргументы (ClientError) или данные (DataError).
    ProgrammingError (SQL-дефект сервера) — internal_error, не client."""
    if isinstance(exc, ClientError):
        return True
    try:
        import psycopg

        return isinstance(exc, psycopg.DataError)
    except ImportError:
        return False


def guarded(fn):
    @functools.wraps(fn)
    def wrapper(*a, **kw):
        for attempt in (1, 2):
            try:
                return call(_profile, fn, *a, **kw)
            except Exception as exc:
                if isinstance(exc, SchemaError):
                    _reset(_profile)
                    return {
                        "error": redact_dsn(exc),
                        "mode": "schema_mismatch",
                        "hint": schema_hint(
                            exc,
                            tr(
                                "coord.mcp.wrapper.1",
                                "схема БД не той версии/формы: выполните `sdd coord init` под ролью с DDL и "
                                "перезапустите MCP",
                            ),
                        ),
                    }
                if _is_client(exc):
                    return {
                        "error": redact_dsn(exc),
                        "mode": "client_error",
                        "hint": tr(
                            "coord.mcp.wrapper.2", "проверьте аргументы (lease_id — UUID, ttl_s > 0, outcome из списка)"
                        ),
                    }
                if is_saturation(exc):
                    # места кончились, координация жива: ни сброса профиля, ни второй попытки — повтор за агентом
                    return {
                        "error": tr(
                            "coord.mcp.wrapper.3",
                            "мест в координации нет: {redact_dsn}",
                            redact_dsn=redact_dsn(exc),
                        ),
                        "mode": "saturated",
                        "hint": saturation_hint(),
                    }
                if _is_transient(exc) and attempt == 1:
                    _reset(_profile)  # переподключение и одна повторная попытка
                    continue
                if not _is_transient(exc) and not isinstance(
                    exc, RuntimeError
                ):  # RuntimeError = «координация не настроена»
                    traceback.print_exc(file=sys.stderr)
                    return {
                        "error": tr(
                            "coord.mcp.wrapper.4",
                            "внутренняя ошибка: {value1}: {redact_dsn}",
                            value1=type(exc).__name__,
                            redact_dsn=redact_dsn(exc),
                        ),
                        "mode": "internal_error",
                        "hint": tr(
                            "coord.mcp.wrapper.5",
                            "дефект сервера, не деградация store: трейс в stderr sdd-coord; сообщите в journal",
                        ),
                    }
                _reset(_profile)
                return {
                    "error": tr(
                        "coord.mcp.wrapper.6", "координация недоступна: {redact_dsn}", redact_dsn=redact_dsn(exc)
                    ),
                    "mode": "advisory",
                    "hint": tr(
                        "coord.mcp.wrapper.7",
                        "store недоступен после повторной попытки: работайте только над уже удержанными целями, "
                        "новые не берите; пометьте ADVISORY в journal; проверьте SDD_COORD_DSN / docker compose "
                        "up -d",
                    ),
                }

    return wrapper


@mcp.tool()
@guarded
@mcp.describe(
    lambda: tr(
        "coord.mcp.ready.description",
        """Кандидаты на выполнение прямо сейчас: задачи approved-спек с закрытыми deps
    (и approved quick-спеки как `spec:<id>`), чьи footprint'ы не пересекаются с lease'ами других
    holder'ов. `excluded[]` объясняет, почему цель не кандидат, и перечень причин ОТКРЫТЫЙ: сегодня это
    claimed, blocked_by, deps_open, completed_pending, а также not_approved (требования спеки ещё не
    гейтнуты) и plan_not_approved (гейтнуты требования, но не план — дальше нужен gate3, а не gate2);
    новая причина добавляется к перечню, а не вместо него, поэтому незнакомое значение — не ошибка
    инструмента. Показанных исключений бывает меньше найденных: `excluded_total` говорит, сколько их
    НАЙДЕНО до обрезки по `explain_limit`, и если число больше длины `excluded[]` — список урезан.
    `tree` называет почву ответа: ревизию рабочего дерева, ссылку `<remote>/<default>` и отставание
    числом; `lag_commits: null` значит «не знаю» (нет git или ссылки), а не «не отстал» — число
    СОВЕЩАТЕЛЬНО, вред не монотонен отставанию. При пустых кандидатах `why` говорит, что именно пусто.
    footprint: dependents (по умолчанию) | direct | none. Нет кандидатов, но
    есть excluded — не берите чужое: дождитесь release или согласуйте с holder'ом из blocked_by.
    `chain_ready[]` — цели, чьи deps вы сами завершили до merge (release(done), ещё не [x]): ветка следующей
    задачи от СВОЕЙ ветки предыдущей, Lease: своей задачи в каждом коммите; другим holder'ам они deps_open.
    Кандидаты — не резерв: затем обязательно claim(target).""",
    )
)
def ready(
    spec_class: str = "",
    spec_id: str = "",
    limit: int = 10,
    footprint: str = "",
    explain: bool = True,
    explain_limit: int = 50,
) -> dict:
    return svc().ready(spec_class or None, spec_id or None, limit, footprint or None, explain, explain_limit)


@mcp.tool()
@guarded
@mcp.describe(
    lambda: tr(
        "coord.mcp.review.description",
        "Ревью для старта задачи B. show читает решение. Изменения требуют cursor (сначала 0). require задаёт after=A, executor, branch, ttl_s. accept, return, grant требуют полного sha. revoke закрывает старт, disable выключает контроль.",
    )
)
def review(
    target: str,
    action: str = "show",
    cursor: int = -1,
    after: str = "",
    executor: str = "",
    branch: str = "",
    ttl_s: int = 0,
    sha: str = "",
    note: str = "",
    idempotency_key: str = "",
) -> dict:
    return svc().review(target, action, cursor, after, executor, branch, ttl_s, sha, note, idempotency_key)


@mcp.tool()
@guarded
@mcp.describe(
    lambda: tr(
        "coord.mcp.claim.description",
        """Атомарный claim: task:<spec>#T-NN | spec:<id> (quick) | resource:kind:name.
    Footprint выводится из файлов (или `resources` через запятую); TTL — из профиля класса
    спеки (ttl_s переопределяет). ok:false → held_by — берите следующего кандидата.
    Повторный claim своей цели = продление. Продлевайте renew() каждые ttl/3. Для task:/spec: ответ несёт
    ttl_s и hint (sdd coord keepalive на длинных прогонах), warning — если TTL короче [coord] long_run_s.""",
    )
)
def claim(target: str, ttl_s: int = 0, intent: str = "", resources: str = "", idempotency_key: str = "") -> dict:
    res = [r.strip() for r in resources.split(",") if r.strip()] or None
    return claim_hints(
        svc(), target, ttl_s or None, svc().claim(target, ttl_s or None, intent or None, res, idempotency_key or None)
    )


@mcp.tool()
@guarded
@mcp.describe(
    lambda: tr(
        "coord.mcp.renew.description",
        """Продлить lease. reason:lost — истёк и мог быть перехвачен: остановитесь,
    прочитайте changes(), claim заново. reason:unknown — lease принадлежит другому holder'у.""",
    )
)
def renew(lease_id: str, ttl_s: int = 0, idempotency_key: str = "") -> dict:
    return svc().renew(lease_id, ttl_s or None, idempotency_key or None)


@mcp.tool()
@guarded
@mcp.describe(
    lambda: tr(
        "coord.mcp.release.description",
        """Освободить lease: done | abandoned | failed | handed_off. done фиксирует завершение
    до merge (цель не вернётся в ready() других, пока файл не покажет [x]);
    отметку [x] в tasks.md ставит интегратор на `main` после merge (`sdd task done <spec-id>#T-NN`) —
    агенты tasks.md в ветках задач не правят вовсе:
    правка в ветке даёт конфликт на merge и снимает completed по собственному файлу.
    force=true + by=<имя> — снять чужой lease
    ТОЛЬКО по явному указанию человека (событие handed_off с from_holder). reason:lost — hint называет путь:
    работа сделана под истёкшей лизой → новая лиза и release done с note; цель — трейлер spec: её коммитов.""",
    )
)
def release(
    lease_id: str, outcome: str = "done", note: str = "", force: bool = False, by: str = "", idempotency_key: str = ""
) -> dict:
    return lost_hint(
        lease_id,
        svc().release(
            lease_id, outcome, note or None, force=force, by=by or None, idempotency_key=idempotency_key or None
        ),
    )


@mcp.tool()
@guarded
@mcp.describe(
    lambda: tr(
        "coord.mcp.list_leases.description", """Активные lease'ы проекта. prefix: task: | resource: | spec: | slug:"""
    )
)
def list_leases(holder: str = "", prefix: str = "") -> dict:
    return {"leases": svc().list(holder or None, prefix or None)}


@mcp.tool()
@guarded
@mcp.describe(
    lambda: tr(
        "coord.mcp.changes.description",
        """События с курсора (без потерь, монотонно; порядок = порядок коммитов). Сохраняйте
    next_cursor между ходами; decision/resource_changed с пересечением ваших ресурсов = STOP
    и перечитать ADR. Виды: claimed, released, expired, decision, spec_status, resource_changed, merged, allocated.
    merged (target branch:<name>, payload.targets/commits/merge_commit) — интегратор влил ветку в main: ваша
    спека/цель в payload.targets → `git merge --ff-only main` в своём чекауте (или rebase ветки следующей задачи).
    oldest_cursor — горизонт ленты: ниже него события могли быть сняты сборщиком, и курсор под горизонтом
    получает resync (пересинхронизируйтесь по файлам и list_leases).""",
    )
)
def changes(cursor: int = 0, limit: int = 200) -> dict:
    return svc().changes(cursor, limit)


@mcp.tool()
@guarded
@mcp.describe(
    lambda: tr(
        "coord.mcp.allocate.description",
        """Монотонный порядковый номер (seq) в namespace проекта, строго больше floor.
    Идентичность — slug+uid; seq — алиас.""",
    )
)
def allocate(kind: str = "spec", idempotency_key: str = "", floor: int = 0) -> dict:
    return svc().allocate(kind, idempotency_key or None, floor)


@mcp.tool()
@guarded
@mcp.describe(
    lambda: tr(
        "coord.mcp.emit.description",
        """Опубликовать событие: decision (после ADR, target=ADR-<stem>), spec_status,
    resource_changed (target=kind:name), merged (интегратор: target=branch:<name>, обычно через
    `sdd integrate`). resources — через запятую.

    `tool` и `influenced` — пометка вызова graph-инструмента (impact | why | trace) у события
    `decision`: она даёт метрике «польза графа» знаменатель. Сборка та же, что у CLI
    (`service.with_marks`), чтобы метрика не зависела от способа вызова.""",
    )
)
def emit(
    kind: str,
    target: str = "",
    summary: str = "",
    resources: str = "",
    idempotency_key: str = "",
    tool: str = "",
    influenced: bool = False,
) -> dict:
    from .service import check_emit, with_marks

    payload = with_marks(
        {"summary": summary, "resources": [r.strip() for r in resources.split(",") if r.strip()]}, tool, influenced
    )
    check_emit(kind, target or None, payload)  # remark — только через `sdd remark add|resolve`
    return svc().emit(kind, target or None, payload, idempotency_key or None)


@mcp.tool()
@guarded
@mcp.describe(
    lambda: tr(
        "coord.mcp.coord_status.description",
        """Состояние координации: проект, holder сессии, активные lease'ы, сделанное до merge,
    последний курсор, переподключения, TTL по умолчанию.""",
    )
)
def coord_status() -> dict:
    s = svc().status()
    s["default_ttl"] = default_ttl()
    return s


def serve() -> int:
    mcp.server().run()
    return 0
