"""Координационный сервис: контракт поверх store + расчёт ready().

«Граф даёт кандидатов, CAS даёт истину»: кандидаты считаются из файлов SDD
(tasks.md, реестр ресурсов) той же моделью, что и граф; активные lease'ы и
завершения до merge (`completed`) — из store. Агент обязан сделать claim() на
кандидата; проигравший берёт следующего.

Конфликт целей: footprint(target) по режиму `[coord] footprint`:
- dependents (по умолчанию) — ресурсы цели ∪ ресурсы, транзитивно зависящие от них;
- direct — только ресурсы цели;
- none — пересечения не проверяются (только claim'ы самих целей).
Две цели конфликтуют, если footprint'ы пересекаются. ready() объясняет и включение,
и исключение (`excluded[]`).
"""

from __future__ import annotations

import datetime as dt
import getpass
import json
import os
import re
import socket
import sys
from pathlib import Path

from ..core import common as sdd
from ..i18n import Languages, doc_text, languages, tr, using

FOOTPRINT_MODES = ("dependents", "direct", "none")
# Статусы, отсев по которым ОБЪЯСНЯЕТСЯ. `done` сюда не входит нарочно: причина там
# не «не одобрено», а «уже принято», и объяснять принятые спеки значило бы утопить полезное — цена
# в том, что принятых спек намного больше, чем негейтнутых.
UNGATED_STATUSES = ("draft", "in-review")
# События очереди влития пишет БЭКЕНД в одной транзакции со сменой состояния заявки — как `claimed`
# у claim. Клиенту они недоступны (store.LIFECYCLE_KINDS): поддельный `mr_merged` утверждал бы влитие,
# которого воркер не делал, и переход «готово к влитию» снова проверялся бы текстом, а не состоянием.
# Правило формы target живёт здесь же — его соблюдает и бэкенд.
MR_KINDS = ("mr_enqueued", "mr_tested", "mr_merged", "mr_rejected")
EMIT_KINDS = ("decision", "spec_status", "resource_changed", "merged", "remark", "refusal")
# `refusal`: отказ проверки или исключение `ready`, ставшие видимыми
# команде. Цель — `rule:<слаг>`, отказ от исключения отличает `payload.command`, повторы гасит ключ
# идемпотентности. Один вид на оба случая: payload у них одинаков, второй вид удвоил бы контракт.
REFUSAL_TARGET_PREFIX = "rule:"
#: форма `ts` строки следа (`tracelog.write`): UTC, секундная точность — машинное поле, не текст
TRACE_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
TRACE_POINTER_NAME = "trace-published"  # вне git: лежит рядом с журналом следа, в `tracelog.trace_dir()`


def with_marks(payload: dict, tool: str | None, influenced: bool = False) -> dict:
    """Пометка вызова graph-инструмента в payload — ТОЛЬКО когда она задана.

    Правило «пустое поле не добавляется» живёт здесь, а не в каждой границе: CLI и MCP вызывают одно и
    то же, иначе метрика «польза графа» зависела бы от способа вызова. Пустое `tool` сделало
    бы «не помечено» неотличимым от «помечено как не повлиявшее», и знаменатель метрики вырос бы на
    вызовах, которых не было.

    `influenced` без `tool` не добавляется молча: это отвергает `check_emit`, потому что событие уходит
    другим агентам и признак без вызова для них неотличим от шума."""
    if not tool and not influenced:
        return payload
    marked = dict(payload)
    if tool:
        marked["tool"] = tool
    if influenced:
        marked["influenced"] = True
    return marked


def check_emit(kind: str, target: str | None, payload: dict | None = None) -> None:
    """Виды событий, публикуемых клиентом (CLI/MCP emit): decision | spec_status | resource_changed |
    merged | remark. Виды очереди влития (`mr_*`) сюда не входят — их пишет бэкенд.
    `merged` — интеграция ветки в main: target обязателен и имеет вид `branch:<name>`.

    Пометка вызова graph-инструмента (`tool`, `influenced`) проверяется здесь же, где форма `merged` и
    `remark`: событие уходит другим агентам, и пометка не из набора для
    них неотличима от шума. Проверка одна на оба интерфейса — CLI и MCP зовут её, а не повторяют."""
    from ..core.metrics import GATE_TOOLS  # набор читается у метрики; своего здесь не заводим
    from .store import ClientError

    if kind not in EMIT_KINDS:
        raise ClientError(
            tr("coord.service.check_emit.1", "kind '{kind}' не из {value2}", kind=kind, value2="|".join(EMIT_KINDS))
        )
    if kind == "merged" and not (target or "").startswith("branch:"):
        raise ClientError(tr("coord.service.check_emit.2", "kind 'merged' требует target вида branch:<name>"))
    if kind in MR_KINDS and not (target or "").startswith("mr:"):
        raise ClientError(tr("coord.service.check_emit.3", "kind '{kind}' требует target вида mr:<id>", kind=kind))
    p = payload or {}
    tool = p.get("tool")
    if tool and kind != "decision":
        raise ClientError(
            tr(
                "coord.service.check_emit.4",
                "пометка tool допустима только у kind 'decision', а не у '{kind}': знаменатель метрики «польза графа» "
                "считается по decision, и на другом виде её никто не прочтёт",
                kind=kind,
            )
        )
    if tool and tool not in GATE_TOOLS:
        raise ClientError(
            tr("coord.service.check_emit.5", "tool '{tool}' не из {value2}", tool=tool, value2="|".join(GATE_TOOLS))
        )
    if p.get("influenced") and not tool:
        raise ClientError(
            tr(
                "coord.service.check_emit.6",
                "influenced без tool: признак «повлияло» без названного вызова не попадёт ни в числитель, ни в "
                "знаменатель — он бы только утверждал пользу без вызова",
            )
        )
    if kind == "refusal":
        if not (target or "").startswith(REFUSAL_TARGET_PREFIX):
            raise ClientError(
                tr(
                    "coord.service.check_emit.7",
                    "kind 'refusal' требует target вида rule:<слаг> — поток группируется по правилу, и событие без "
                    "правила для читателя неотличимо от шума",
                )
            )
        if not str(p.get("command") or "").strip():
            raise ClientError(
                tr(
                    "coord.service.check_emit.8",
                    "refusal: payload обязан нести непустой command (что именно отказало: commit-msg | pre-commit | "
                    "validate | task evidence | coord ready)",
                )
            )
        # `ts` и `count` обязательны, и у каждого своя причина.
        # `ts` сохраняет время исходной записи. Полей `command` и `sha` недостаточно,
        # чтобы отличить отказ при тестовом запуске от рабочего отказа на том же коммите.
        # При группировке по ключу одно событие может представлять несколько отказов.
        # Их число хранится в `count`.
        # Для `ts` проверяем формат, чтобы вместо даты и времени нельзя было передать
        # произвольную строку, например путь из аргумента команды.
        if not TRACE_TS_RE.match(str(p.get("ts") or "")):
            raise ClientError(
                tr(
                    "coord.service.check_emit.9",
                    "refusal: payload обязан нести ts вида 2026-10-09T15:53:10Z — время ПЕРВОЙ схлопнутой строки следа; "
                    "без него происхождение события не восстановить",
                )
            )
        count = p.get("count")
        if not isinstance(count, int) or isinstance(count, bool) or count < 1:
            raise ClientError(
                tr(
                    "coord.service.check_emit.10",
                    "refusal: payload обязан нести count ≥ 1 — сколько строк следа схлопнуто в это событие; без него "
                    "число событий молча меньше числа отказов",
                )
            )
    if kind == "remark":
        check_remark(target, payload)


REMARK_DOCS = ("requirements", "plan", "tasks", "spec")
REMARK_STATES = ("open", "accepted", "rejected")
REMARK_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*#\d+$")


def check_remark(target: str | None, payload: dict | None) -> None:
    """Форма события `remark`: target `spec:<id>`, payload —
    запись замечания. Проверяется на границе доверия, как и `merged`: событие уходит другим агентам,
    и запись без адресата, документа или состояния для них неотличима от шума.

    `id` обязан быть вида `<spec>#<n>`, где `n` выдан `allocate` (см. `next_remark_id`): считать номер
    по числу увиденных событий нельзя — два одновременных `add` получили бы один `id`, и свёртка молча
    склеила бы два замечания в одно."""
    from .store import ClientError

    if not (target or "").startswith("spec:"):
        raise ClientError(tr("coord.service.check_remark.1", "kind 'remark' требует target вида spec:<id>"))
    p = payload or {}
    spec = target[len("spec:") :]
    if not REMARK_ID_RE.match(str(p.get("id") or "")):
        raise ClientError(
            tr("coord.service.check_remark.2", "remark: id обязан быть вида <spec>#<n> (номер выдаёт allocate)")
        )
    if str(p["id"]).split("#", 1)[0] != spec:
        raise ClientError(
            tr("coord.service.check_remark.3", "remark: id '{id}' не принадлежит спеке '{spec}'", id=p["id"], spec=spec)
        )
    if p.get("doc") not in REMARK_DOCS:
        raise ClientError(
            tr(
                "coord.service.check_remark.4",
                "remark: doc '{value1}' не из {value2}",
                value1=p.get("doc"),
                value2="|".join(REMARK_DOCS),
            )
        )
    if p.get("state") not in REMARK_STATES:
        raise ClientError(
            tr(
                "coord.service.check_remark.5",
                "remark: state '{value1}' не из {value2}",
                value1=p.get("state"),
                value2="|".join(REMARK_STATES),
            )
        )
    if not str(p.get("text") or "").strip():
        raise ClientError(
            tr("coord.service.check_remark.6", "remark: пустой text — замечание без текста нечего решать")
        )
    if not str(p.get("to") or "").strip():
        raise ClientError(
            tr("coord.service.check_remark.7", "remark: пустой to — у замечания обязан быть адресат, иначе это лента")
        )
    if p["state"] == "rejected" and not str(p.get("why") or "").strip():
        raise ClientError(
            tr("coord.service.check_remark.8", "remark: rejected требует why — молчаливый отказ хуже открытого спора")
        )


def fold_remarks(events: list[dict]) -> dict[str, dict]:
    """Свёртка событий `remark` в текущее состояние `{id: запись}` за один проход.

    `add` (state=open) создаёт запись; `resolve` (accepted|rejected) закрывает **первую** и только
    открытую: два агента, решающих одно замечание, дают конфликт, и побеждает первое событие по
    курсору. Событие `add`, чей `id` уже известен, игнорируется — повтор публикации не плодит копий."""
    out: dict[str, dict] = {}
    for e in events:
        if e.get("kind") != "remark":
            continue
        p = e.get("payload") or {}
        rid, state = str(p.get("id") or ""), p.get("state")
        if not rid or state not in REMARK_STATES:
            continue
        if state == "open":
            out.setdefault(rid, {**p, "cursor": e.get("cursor")})
        elif rid in out and out[rid].get("state") == "open":
            out[rid] = {**out[rid], **p, "cursor": e.get("cursor")}
    return out


def orphan_resolves(events: list[dict]) -> list[str]:
    """id замечаний, у которых виден `resolve`, но не виден `add`, — **доказанная** потеря событий.
    Единственное, что клиент может утверждать о полноте истории, не меняя
    контракта: булев признак «часть истории вычищена» из данных не выводится (см. `remarks`), а этот
    ловит только те замечания, от которых хоть что-то осталось, и молчит, когда вычищены оба события."""
    seen_open, closed = set(), {}
    for e in events:
        if e.get("kind") != "remark":
            continue
        p = e.get("payload") or {}
        rid, state = str(p.get("id") or ""), p.get("state")
        if not rid:
            continue
        if state == "open":
            seen_open.add(rid)
        elif state in ("accepted", "rejected"):
            closed[rid] = True
    return sorted(rid for rid in closed if rid not in seen_open)


def default_ttl() -> int:
    return int(os.environ.get("SDD_LEASE_TTL") or sdd.config().get("coord", {}).get("lease_ttl") or 900)


EVENTS_RETENTION_DAYS_DEFAULT = 30


def events_retention_days() -> int:
    """Горизонт событий сборщика в сутках: `[coord] events_retention_days`, иначе 30. Ключ не целое число или меньше
    1 — отказ клиента с именем ключа, а не молчаливое умолчание: опечатка в настройке иначе тихо меняла бы, что
    сборщик удаляет. Явный `--days` у `sdd coord gc` сильнее настройки (его разбирает вызывающий)."""
    from .store import ClientError

    raw = sdd.config().get("coord", {}).get("events_retention_days")
    if raw is None:
        return EVENTS_RETENTION_DAYS_DEFAULT
    if isinstance(raw, bool) or not isinstance(raw, int) or raw < 1:
        raise ClientError(
            tr(
                "coord.service.events_retention_days.1",
                "[coord] events_retention_days = {raw!r}: нужно целое число суток не меньше 1",
                raw=raw,
            )
        )
    return raw


def renew_gap(row: dict, now: dt.datetime | None = None) -> dict:
    """Производные о ПРОДЛЕНИИ лизы: `renew_age_s` и совещательный `renew_stalled`.
    Один ответчик на правило — его зовут оба читателя
    (`list` построчно, `status` числом), чтобы порог не разошёлся между ними.

    Порог — интервал продления по умолчанию, то есть `ttl/3`, где ttl берётся из САМОЙ лизы как
    `expires_at - renewed_at`. Так он и записан в хранилище: `renew` ОДНИМ оператором ставит
    `expires_at = clock_timestamp() + ttl` и `renewed_at = clock_timestamp()`, поэтому разность равна ttl
    последнего продления; при вставке лизы — то же. Брать `default_ttl()` нельзя: на лизе с `--ttl 3600`
    порог вышел бы 300 с вместо 1200, и признак поднимался бы на ШТАТНО работающем keepalive с интервалом
    300 с — ровно то обучение «не читать предупреждения», которого признак обязан избегать.

    Смысл признака: «продлевающий процесс обязан был сходить дважды за это время и не сходил». Он
    СОВЕЩАТЕЛЕН: лизу не отменяет, на `ready` и отказы не влияет.

    Величина считается по часам ЧИТАТЕЛЯ (`now`), а не хранилища: при расхождении часов клиента и БД она
    смещается на эту разницу. Для совещательного признака это принято — точное время продления читатель
    отдаёт рядом, полем `renewed_at`. Строка без `renewed_at` (ответ старого участника) производных не
    получает вовсе: выдумывать возраст по отсутствующей метке значило бы отвечать на вопрос, которого
    хранилище не поняло.
    """
    renewed, expires = _ts(row.get("renewed_at")), _ts(row.get("expires_at"))
    if renewed is None:
        return {}
    now = now or dt.datetime.now(dt.UTC)
    age = (now - renewed).total_seconds()
    ttl_s = (expires - renewed).total_seconds() if expires else None
    threshold = ttl_s / 3 if ttl_s and ttl_s > 0 else None
    return {"renew_age_s": round(age, 1), "renew_stalled": bool(threshold is not None and age > threshold)}


def _ts(value) -> dt.datetime | None:
    """ISO-строка хранилища → datetime с зоной; `None`/мусор → None, без исключения наружу."""
    if isinstance(value, dt.datetime):
        return value if value.tzinfo else value.replace(tzinfo=dt.UTC)
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = dt.datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=dt.UTC)


def footprint_mode() -> str:
    mode = os.environ.get("SDD_FOOTPRINT") or sdd.config().get("coord", {}).get("footprint") or "dependents"
    return mode if mode in FOOTPRINT_MODES else "dependents"


SESSION_FILE = sdd.REPO / ".sdd" / "session"


UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def session_id() -> str:
    """Идентичность сессии чекаута: файл `.sdd/session` (uuid7). Все процессы одного чекаута
    (MCP-сервер, CLI, хуки) и его рестарты получают один id; worktree на сессию → свой id.
    Не PID: PID меняется при рестарте MCP-сервера. Пустой/невалидный файл пересоздаётся;
    запись атомарна (временный файл + os.replace). Не задавайте глобальный SDD_ROOT при работе
    в worktree — иначе все worktree получат один holder."""
    try:
        sid = SESSION_FILE.read_text(encoding="utf-8").strip()
        if UUID_RE.match(sid):
            return sid
    except FileNotFoundError:
        pass
    return _create_session()


def _create_session() -> str:
    SESSION_FILE.parent.mkdir(parents=True, exist_ok=True)
    sid = sdd.uuid7()
    tmp = SESSION_FILE.with_name(f"session.{os.getpid()}.tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(sid + "\n")
    try:
        os.replace(tmp, SESSION_FILE)  # атомарно; при гонке побеждает последний — все читают один файл
    except OSError:
        tmp.unlink(missing_ok=True)
    cur = SESSION_FILE.read_text(encoding="utf-8").strip()
    return cur if UUID_RE.match(cur) else sid


def holder_source() -> str:
    return "env" if os.environ.get("SDD_HOLDER") else "session-file"


def default_holder() -> str:
    """org/team/user/agent/session — стабилен между процессами и рестартами одного чекаута."""
    env = os.environ.get("SDD_HOLDER")
    if env:
        return env
    sid = session_id()
    return f"local/{socket.gethostname()}/{getpass.getuser()}/{agent_name()}/{sid}"


AGENT_FILE = SESSION_FILE.parent / "agent"
_DEFAULT_AGENT_FILE = (
    AGENT_FILE  # снимок для `shared_agent_file`: подменённый тестом AGENT_FILE главнее общего каталога
)

SESSION_AGENT_FILE = SESSION_FILE.parent / "agent.session"
"""Имя агента, пришедшее из `SDD_AGENT`, закреплённое для ЭТОГО дерева.

Зачем отдельный файл, а не `.sdd/agent`. На свежем проекте имя определено ровно у одного входа — у
MCP-сервера, которому `.mcp.json` ставит `SDD_AGENT`; у хука и CLI переменной нет, известных имён в
репозитории нет тоже, поэтому `_inherited_name()` пуст и holder расходится сегментом агента (`claude-code`
против заглушки `agent` при ОДНОЙ сессии). Чтобы три входа назвали одного, имя
надо закрепить — но закреплять его в `.sdd/agent` нельзя: `agent_name()` при чтении этого файла зовёт
`_migrate_if_unambiguous`, а тот на свежем проекте переносит имя в ОБЩИЙ файл, потому что других
известных имён нет. Это недопустимо: сессионная переменная не может стать состоянием
репозитория и подписывать чужие деревья.

Отдельный файл снимает это УСТРОЙСТВОМ, а не проверкой: миграция читает только `.sdd/agent`, значит
сессионное имя в общий файл не попадает по построению — забыть такое условие нельзя, потому что его нет.
И различимость имён сохраняется сама: имя в `.sdd/agent` — своё имя дерева, в `.sdd/agent.session` —
сессионное, то есть «явное» и «унаследованное» по-прежнему различимы, а не склеены первой же записью.

Файл принадлежит ДЕРЕВУ (`.sdd/` у linked worktree свой и в `.gitignore`), поэтому соседнее дерево чужого
сессионного имени не наследует."""


def shared_agent_file() -> Path:
    """Файл идентичности в ОБЩЕМ каталоге git — один на репозиторий, а не на дерево.

    `AGENT_FILE` считается от `sdd.REPO`, то есть от текущего каталога, и в linked worktree это отдельный путь:
    свой `.sdd/`, в `.gitignore`, скопироваться неоткуда. Поэтому при работе и прогонах из worktree
    holder оказывался бы чужим.

    `git rev-parse --git-common-dir` отдаёт общий каталог и для основного чекаута, и для linked worktree,
    поэтому имя становится свойством репозитория. Обращение делается в функции, а не на импорте: модульная
    константа заставляла бы каждый импорт `sddcp` звать git.

    Подмена `AGENT_FILE` (так делают тестовые фикстуры) остаётся главнее: если
    константу подменили, общий каталог не спрашивается вовсе — иначе тест перестал бы управлять путём.
    """
    if AGENT_FILE != _DEFAULT_AGENT_FILE:  # константу подменили — уважаем подмену
        return AGENT_FILE
    try:
        from ..core.hooks import git

        common = git("rev-parse", "--git-common-dir", check=False, cwd=str(sdd.REPO)).strip()
    except Exception:
        common = ""
    if not common:
        return AGENT_FILE  # нет git или не репозиторий — прежний путь, это законный случай
    root = Path(common)
    if not root.is_absolute():
        root = (sdd.REPO / root).resolve()
    return root / "sdd-agent"


def _write_agent_file(target: Path, name: str) -> None:
    """Атомарная запись имени. Неуспех записи — не ошибка вызывающего: имя уже известно, а расхождение
    видно через `identity_warnings`. Каталог может быть недоступен на запись (CI, чужой клон)."""
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".tmp")
        tmp.write_text(name, encoding="utf-8")
        os.replace(tmp, target)
    except OSError:
        pass


def _name_text(path: Path, *, strict: bool = False) -> str:
    """PowerShell пишет и UTF-16 с BOM. При выборе своего имени ошибку кодировки нельзя принять за пустое имя."""
    try:
        raw = path.read_bytes()
    except OSError:
        return ""
    encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    try:
        name = raw.decode(encoding)
        if "\0" not in name:
            return name.strip()
    except UnicodeError:
        pass
    if strict:
        from .store import ClientError

        raise ClientError(
            tr(
                "coord.service._name_text.1",
                "Не удалось прочитать имя агента из {path}. Сохраните имя в UTF-8 и повторите команду.",
                path=path,
            )
        )
    return ""


def _read_name(path: Path, *, strict: bool = False) -> str:
    """Заглушка именем не считается ни на одном шаге."""
    name = _name_text(path, strict=strict)
    return name if name and name != AGENT_PLACEHOLDER else ""


def _worktree_paths() -> list[Path]:
    """Пути ЗАРЕГИСТРИРОВАННЫХ worktree репозитория (основной чекаут входит).

    Источник — `git worktree list --porcelain`, а не обход каталогов: он даёт ровно те деревья, о которых
    знает git, и снимает запись вместе с `git worktree remove`: `prune` после этого записей не трогает.
    Ключ записи — регистрационное ИМЯ, а не путь: `git worktree move` его не меняет,
    поэтому дерево, созданное позже с тем же именем, займёт место прежнего.
    """
    try:
        from ..core.hooks import git

        out = git("worktree", "list", "--porcelain", check=False, cwd=str(sdd.REPO))
    except Exception:
        return []
    return [Path(ln[len("worktree ") :].strip()) for ln in out.splitlines() if ln.startswith("worktree ")]


def known_agent_names() -> set[str]:
    """Имена, ИЗВЕСТНЫЕ в репозитории: общий файл ПЛЮС `.sdd/agent` каждого зарегистрированного worktree.

    Множество РАЗЛИЧНЫХ имён, а не деревьев: три дерева с одним именем — одно известное имя, а не три.

    Что сюда НЕ входит и почему: `SDD_AGENT`/`SDD_HOLDER` текущего процесса — это явное имя СЕССИИ,
    оно старше и неоднозначности не создаёт; `git config user.name` — он есть в ЛЮБОМ чекауте, и считать
    его известным именем значило бы не обнаружить неоднозначность никогда.

    Недоступное дерево или нечитаемый файл не вносят ничего и ответа не отменяют: чужая незачищенная
    запись в списке не должна ломать координацию всем.
    """
    names = {_read_name(shared_agent_file())}
    names |= {_read_name(wt / ".sdd" / "agent") for wt in _worktree_paths()}
    return {n for n in names if n}


def _inherited_name() -> str:
    """Унаследованное имя — только когда в репозитории известно РОВНО ОДНО. Иначе пусто: молчаливый выбор
    «последнего записавшего» подписал бы чужие деревья."""
    known = known_agent_names()
    return next(iter(known)) if len(known) == 1 else ""


def _migrate_if_unambiguous(name: str) -> None:
    """Перенос имени дерева в общий каталог — УСЛОВНЫЙ.

    Безусловный перенос при первом же чтении при нескольких агентах — это «переписывание общего файла
    под себя»: так одно имя попало бы в общий файл и подписывало бы всех. Перенос остаётся законным, когда
    другого известного имени нет (случай одинокого агента), и молчит, когда имена расходятся.
    """
    shared = shared_agent_file()
    if shared == AGENT_FILE:  # подменённая фикстурой константа: общий файл и есть файл дерева
        return
    if _read_name(shared) == name:  # уже записано это же имя — переносить нечего
        return
    if known_agent_names() - {name}:  # известно другое имя — чужую личность не переназначаем
        return
    _write_agent_file(shared, name)


def agent_name(migrate: bool = True) -> str:
    """Имя агента в holder'е принадлежит РАБОЧЕМУ ДЕРЕВУ; репозиторий даёт только умолчание.

    `migrate=False` отделяет ЧТЕНИЕ имени от его ЗАКРЕПЛЕНИЯ в общем файле репозитория. Закрепление
    остаётся поведением по умолчанию и у операций, которые и так
    пишут; читателям — писателю следа в первую очередь — оно не нужно и опасно: оно спрашивает у git
    общий каталог, а на пути отказа `hooks.git` бывает подменён так, что ответом становится путь, и
    запись создаёт его каталогами в рабочем дереве.

    Порядок: свой файл дерева (`.sdd/agent`) → `SDD_AGENT` сессии → унаследованное имя, и только если в
    репозитории известно РОВНО ОДНО имя → иначе заглушка.

    Общий файл не читается первым: посылка «идентичность — свойство репозитория» молча означала бы
    «один агент на репозиторий»; при нескольких агентах тот, кто последним записал общий файл,
    подписывал бы остальных.

    Две записи в общий файл ограничены:
    — имя из файла дерева переносится только при отсутствии ДРУГИХ известных имён (`_migrate_if_unambiguous`);
    — `SDD_AGENT` НЕ записывается вовсе: это имя сессии (её ставят на один запуск, на MCP-сервер, на джоб),
      и запись превращала бы его в состояние репозитория, подписывающее чужие деревья. Заодно без этой записи
      «явное» и «унаследованное» не склеиваются — иначе их нечем было бы различать.

    Заглушка `agent` по-прежнему не записывается: отсутствие личности остаётся отсутствием и видно через
    `identity_warnings`, а координационные операции при ней отказывают (`_refuse_indeterminate_identity`).
    """
    own = _read_name(AGENT_FILE, strict=True)
    if own:
        if migrate:
            _migrate_if_unambiguous(own)
        return own
    env_name = (os.environ.get("SDD_AGENT") or "").strip()
    if env_name and env_name != AGENT_PLACEHOLDER:
        # Закрепляем имя сессии для ЭТОГО дерева, чтобы хук и CLI назвали того же агента, что MCP.
        # Запись идёт в `SESSION_AGENT_FILE`, а не в `.sdd/agent`: см. его докстринг —
        # миграция читает только `.sdd/agent`, и сессионное имя в общий файл не попадает по построению.
        # Закрепление, как и миграция, подчинено `migrate`: у читателей (писатель следа отказа) запись
        # не нужна и опасна — путь отказа ходит с подменённым `hooks.git`.
        if migrate:
            _write_agent_file(SESSION_AGENT_FILE, env_name)
        return env_name
    # Имя, закреплённое ЭТИМ деревом в прошлом процессе с `SDD_AGENT`: хук и CLI своей переменной не
    # имеют, и без этого шага holder расходился бы с MCP сегментом агента.
    session_name = _read_name(SESSION_AGENT_FILE, strict=True)
    if session_name:
        return session_name
    return _inherited_name() or AGENT_PLACEHOLDER


AGENT_PLACEHOLDER = "agent"  # заглушка вместо имени агента: не личность; agent_name() её не записывает


def _git_user_name() -> str:
    try:
        from ..core import hooks

        return hooks.git("config", "user.name", check=False, cwd=str(sdd.REPO)).strip()
    except Exception:
        return ""


def agent_identity() -> tuple[str, str]:
    """«Кто я» для действий агента, которые пишутся в координацию, — порядок ТОТ ЖЕ, что у holder лизы:
    `SDD_HOLDER` (сегмент agent из `org/team/user/agent/session`, иной вид — вся
    строка) → `.sdd/agent` ЭТОГО дерева → `SDD_AGENT` сессии → унаследованное имя, и только если в
    репозитории известно РОВНО ОДНО (источник `git-common-dir`) → `git config user.name` (источник `git`)
    → `unknown`. Заглушка `agent` личностью не считается ни на одном шаге: иначе оба агента чекаутов с
    заглушкой стали бы одним `agent`. Функция только читает — файл не создаёт, запись остаётся за
    `agent_name()` при claim.

    Совпадение порядка с `agent_name()` — требование «на „кто я“ отвечает ОДИН ответчик», а не
    случайность: holder лизы и подпись записи обязаны называть одного человека, иначе лиза подписана одним,
    а замечание — другим (например, holder `agent`, а подпись из `git config`).

    Возвращает (имя, источник)."""
    holder = (os.environ.get("SDD_HOLDER") or "").strip()
    if holder:
        parts = holder.split("/")
        name = parts[3].strip() if len(parts) == 5 else holder
        if name and name != AGENT_PLACEHOLDER:
            return name, "SDD_HOLDER"
    # Порядок ТОТ ЖЕ, что у `agent_name()`, и это не совпадение: на „кто я“ отвечает ОДИН ответчик —
    # holder лизы и подпись записи обязаны называть одного человека. Оба идут
    # дерево → сессия → унаследованное-если-оно-одно.
    own = _read_name(AGENT_FILE, strict=True)
    if own:
        return own, ".sdd/agent"
    env_name = (os.environ.get("SDD_AGENT") or "").strip()
    if env_name and env_name != AGENT_PLACEHOLDER:
        return env_name, "SDD_AGENT"
    # ТОТ ЖЕ шаг, что у `agent_name()`, и на том же месте: «на „кто я“ отвечает ОДИН ответчик».
    # Без него на свежем проекте holder брался бы из закреплённого имени, а подпись — из `git config`,
    # то есть лиза и замечание назвали бы разных людей (подпись из `git`, а в holder'е иной сегмент агента).
    session_name = _read_name(SESSION_AGENT_FILE, strict=True)
    if session_name:
        return session_name, ".sdd/agent.session"
    inherited = _inherited_name()
    if inherited:
        # Источник называется по ПУТИ, а не по месту в списке: при подменённом `AGENT_FILE` (фикстуры) общий файл и
        # файл дерева — один и тот же путь, и назвать его «git-common-dir» значило бы соврать о происхождении имени.
        return inherited, ("git-common-dir" if shared_agent_file() != AGENT_FILE else ".sdd/agent")
    git = _git_user_name()
    if git:
        return git, "git"
    return "unknown", "unknown"


def identity_warnings(name: str, source: str) -> list[str]:
    """Предупреждения к личности агента — видимые, но не отказ: личность взята из git config;
    подписи в git и координации расходятся или имя взято из SDD_AGENT при заглушке в файле дерева."""
    from ..core.approve import normalize_person

    if source == "git":
        return [
            tr(
                "coord.service.identity_warnings.1",
                "личность взята из git config (user.name={name}): задайте SDD_AGENT",
                name=name,
            )
        ]
    if source == "unknown":
        return [
            tr(
                "coord.service.identity_warnings.2",
                "личность не определена: нет SDD_HOLDER, файла имени агента, SDD_AGENT и git config user.name",
            )
        ]
    out: list[str] = []
    git = _git_user_name()
    if git and normalize_person(git) != normalize_person(name):
        out.append(
            tr(
                "coord.service.identity_warnings.3",
                "личность {name}, git config user.name {git} — коммиты и записи координации подписаны по-разному",
                name=name,
                git=git,
            )
        )
    # Явный holder имеет приоритет и может отличаться от имени автора замечания.
    if source == "SDD_AGENT" and not os.environ.get("SDD_HOLDER") and _name_text(AGENT_FILE) == AGENT_PLACEHOLDER:
        out.append(
            tr(
                "coord.service.identity_warnings.4",
                "В .sdd/agent стоит заглушка {AGENT_PLACEHOLDER}. Для новых аренд по умолчанию используется имя {name} "
                "из SDD_AGENT.",
                AGENT_PLACEHOLDER=AGENT_PLACEHOLDER,
                name=name,
            )
        )
    return out


def _identity_is_determined(holder: str) -> bool:
    """Личность определена, если имя в holder'е — не заглушка. Форма holder'а — `org/team/user/agent/session`;
    иной вид (явный `--holder`/`SDD_HOLDER`) считается целиком именем, и он по определению явный."""
    parts = holder.split("/")
    name = parts[3].strip() if len(parts) == 5 else holder.strip()
    return bool(name) and name != AGENT_PLACEHOLDER


TARGET_RE = re.compile(r"\A(?:task:[^\s:#]+#[^\s:#]+|spec:[^\s:#]+|slug:[^\s:#]+|resource:[^\s:]+:[^\s:]+)\Z")
"""ФОРМА цели заявки — ровно четыре вида, которые называет контракт.

Проверяется форма, а НЕ разбор id спеки по типу, и это не ослабление, а разделение двух разных вопросов.
Форма — свойство строки и судится везде. «Есть ли такая спека» — свойство МОДЕЛИ, и судить его вправе
только модель того же проекта (`CoordService._foreign_project`). Слияние их в одну проверку ломает
контрактный набор и даёт ложно-зелёное условие: вход
«форма верна, спеки нет» не доходит до модельного отказа, потому что отвергается раньше по типу.

Набор закрытый: цель вне четырёх видов — отказ. Это сознательная цена — новый вид цели в контракте
обязан быть дописан и здесь, — и она дешевле пропуска: цель с опечаткой в приставке (`tasks:`) иначе
получила бы лизу с ПУСТЫМ следом."""


def _refuse_unresolvable_target(target: str) -> None:
    """Цель, которую claim НЕ РАЗРЕШИЛ ПО ФОРМЕ, — отказ, а не лиза с пустым следом.

    Правило не новое для claim: на пути без общей истории он уже отказывает и формулирует его прямо —
    «пустой никого не блокирует и расходится с чужими ready()». Это применение того же правила до конца.
    Без этого `task:<спека>:T-11` (двоеточие вместо `#`) и несуществующая спека выдавали бы лизу с
    ПУСТЫМ следом, то есть сосед получал бы ту же цель, а его `ready()` считал бы её свободной.

    Триггер привязан к СЛЕДУ дефекта, а не к удобному признаку: «цель не разрешилась», а не «ресурсов
    ноль». Разница измерима — у `slug:<спека>` след пуст ЗАКОННО, и отказ «пустой след» сломал бы
    `sdd new` и шаг e2e. Поэтому `slug:` и `resource:` здесь не проверяются вовсе: спеки они не называют,
    и `spec_id_of_target` отдаёт для них None.

    Отказ называет ПОЛУЧЕННУЮ строку и ОЖИДАЕМУЮ форму: без первой читатель не узнает, что он написал,
    без второй — узнает о беде, но не о выходе."""
    from .store import ClientError

    if TARGET_RE.match(target or ""):
        return
    raise ClientError(
        tr(
            "coord.service._refuse_unresolvable_target.1",
            "цель не разрешилась по ФОРМЕ: '{target}'. Ожидаемые формы: `task:<спека>#T-NN`, `spec:<спека>`, "
            "`slug:<спека>`, `resource:<вид>:<имя>`; частая опечатка — двоеточие вместо `#` перед номером задачи. "
            "Лиза не выдаётся: её след вышел бы ПУСТЫМ, а пустой никого не блокирует и расходится с чужими ready() — "
            "то же правило, что на пути без общей истории. Существует ли названная спека — отдельный вопрос, и его "
            "решает модель того же проекта",
            target=target,
        )
    )


def _refuse_bad_resource_tokens(resources: list[str] | None) -> None:
    """Негодный токен в явном `--resources` — отказ, называющий САМ токен и ПРИЧИНУ.

    Без проверки JSON-строка, поданная в `--resources`, принималась бы как имена ресурсов ДОСЛОВНО, и
    единственной реакцией было бы предупреждение «явный --resources шире ресурсов спеки» — то есть продукт
    обсуждал бы ШИРИНУ следа, не заметив, что следа нет вовсе.

    Причина в тексте обязательна: «негодный токен» без неё одинаково описывает опечатку в имени и
    неподдерживаемый вид, а это разные правки."""
    from .store import ClientError

    for token in resources or []:
        if not sdd.RESOURCE_RE.match((token or "").strip()):
            raise ClientError(
                tr(
                    "coord.service._refuse_bad_resource_tokens.1",
                    "негодный токен ресурса: {token!r} — ожидается `kind:name`, где kind (вид) из {value2}, а name — "
                    "строчные буквы, цифры и дефис. Лиза не выдаётся: след из неразобранных строк никого не "
                    "блокирует, потому что ни один сосед такого ресурса не заявит",
                    token=token,
                    value2=", ".join(sdd.RESOURCE_KINDS),
                )
            )


def _refuse_indeterminate_identity(holder: str, op: str) -> None:
    """Операции, СОЗДАЮЩИЕ или продлевающие принадлежность, при неопределённой личности отказывают.

    Тихая лиза под заглушкой хуже отказа: её потом не снять своим же именем.
    Подсказка называет ДЕЙСТВИТЕЛЬНО существующие
    способы: команды `sdd agent` в CLI нет, поэтому имя закрепляется файлом `.sdd/agent`, а подписаться
    явно можно `--holder`/`SDD_HOLDER`.
    """
    if _identity_is_determined(holder):
        return
    from .store import ClientError

    known = sorted(known_agent_names())
    why = (
        tr(
            "coord.service._refuse_indeterminate_identity.1",
            "в репозитории известно несколько имён ({value1}), а у этого дерева своего нет",
            value1=", ".join(known),
        )
        if len(known) > 1
        else tr(
            "coord.service._refuse_indeterminate_identity.2",
            "имя агента не определено: нет ни файла дерева, ни SDD_AGENT",
        )
    )
    raise ClientError(
        tr(
            "coord.service._refuse_indeterminate_identity.3",
            "{op}: личность не определена — {why}. Молчаливый выбор «последнего записавшего» запрещён: закрепите имя "
            "за ЭТИМ деревом (запишите его в .sdd/agent чекаута) либо подпишитесь явно — --holder <holder> или "
            "переменная SDD_HOLDER. Лиза под заглушкой '{AGENT_PLACEHOLDER}' не создаётся: её потом не снять своим "
            "же именем",
            op=op,
            why=why,
            AGENT_PLACEHOLDER=AGENT_PLACEHOLDER,
        )
    )


def _unknown_hint() -> str:
    return tr(
        "coord.service.module.1",
        "lease принадлежит другому holder'у: проверьте SDD_HOLDER / .sdd/session (один чекаут = один holder); "
        "передать чужой lease может человек: sdd coord release <lease_id> --force --by <имя>",
    )


# ------------------------------------------------------------------ модель


def resource_dependents(registry: dict) -> dict[str, set[str]]:
    direct: dict[str, set[str]] = {r: set() for r in registry}
    for rid, info in registry.items():
        for dep in info.get("depends_on", []):
            direct.setdefault(dep, set()).add(rid)
    closure: dict[str, set[str]] = {}
    for r in direct:
        seen, stack = set(), list(direct[r])
        while stack:
            x = stack.pop()
            if x not in seen:
                seen.add(x)
                stack.extend(direct.get(x, ()))
        closure[r] = seen
    return closure


def footprint(resources: list[str], dependents: dict[str, set[str]], mode: str = "dependents") -> set[str]:
    if mode == "none":
        return set()
    fp: set[str] = set(resources)
    if mode == "dependents":
        for r in resources:
            fp |= dependents.get(r, set())
    return fp


def load_model() -> dict:
    """Модель SDD из ФАЙЛОВ рабочего чекаута: спеки с задачами + реестр ресурсов.

    Так её берут `ttl_for` и `_snapshot`, которым нужен именно файл чекаута (отметка `[x]` автора до
    merge — его локальный факт).

    Источником модель НЕ параметризуется: параметр источника был бы веткой, которую не исполняет никто
    и не проверяет ни один тест. Footprint по общей истории читает `_shared_model(target)` — адресно.
    `spec_dirs()` при этом зовут многие места (validate, graph, metrics, remark), и смена ИХ
    источника не предмет этой модели."""
    specs = []
    for d in sdd.spec_dirs():
        info = sdd.parse_spec_id(d.name)
        if not info:
            continue
        fm = sdd.file_front_matter(sdd.main_doc(d)) or {}
        plan_fm = sdd.file_front_matter(sdd.plan_doc(d)) or {}
        specs.append(
            {
                "id": d.name,
                "type": info["type"],
                "class": info["class"],
                "status": fm.get("status", ""),
                "plan_status": plan_fm.get("status", ""),
                "owner": fm.get("owner", ""),
                "resources": sdd.spec_resources(d),
                "tasks": sdd.parse_tasks(d) if info["type"] != "quick" else [],
            }
        )
    return {"registry": sdd.resource_registry(), "specs": specs}


def spec_id_of_target(target: str) -> str | None:
    """`task:<spec>#T-NN` / `spec:<spec>` → id спеки; `resource:` спеки не имеет."""
    if target.startswith("task:"):
        return target[len("task:") :].partition("#")[0] or None
    if target.startswith("spec:"):
        return target[len("spec:") :] or None
    return None


def spec_entry_from_source(src: sdd.DocSource, spec_id: str) -> dict | None:
    """Одна спека из источника — без листинга и без чтения чужих документов.

    `claim` не нужна модель ВСЕХ спек: `target_resources`, проверка расхождения и `_ttl_for` смотрят ровно
    на целевую. При чтении полной модели число обращений к git растёт с числом спек.
    Кеш процесса не помогает при одиночном вызове `sdd coord claim`.
    Здесь читаются только документы одной спеки: 1-3 `git show`.

    None — спеки в этом источнике нет. Отличать «нет» от «источник недостижим» обязан ВЫЗЫВАЮЩИЙ, до
    чтения: пустой ответ здесь неотличим от отсутствия, и именно эта неотличимость опасна."""
    info = sdd.parse_spec_id(spec_id)
    if not info:
        return None
    base = f"{sdd.rel_to_repo(sdd.SPECS_DIR)}/{spec_id}"
    quick = info["type"] == "quick"
    main_rel = f"{base}/{'spec.md' if quick else 'requirements.md'}"
    text = src.read(main_rel)
    if text is None:
        return None
    fm = sdd.parse_front_matter(text) or {}
    # у quick главный документ и план — один файл: второго `git show` не делаем
    plan_fm = fm if quick else (sdd.parse_front_matter(src.read(f"{base}/plan.md") or "") or {})
    tasks = [] if quick else sdd.parse_tasks_text(src.read(f"{base}/tasks.md") or "")
    return {
        "id": spec_id,
        "type": info["type"],
        "class": info["class"],
        "status": fm.get("status", ""),
        "plan_status": plan_fm.get("status", ""),
        "owner": fm.get("owner", ""),
        "resources": sdd.list_tokens(plan_fm.get("resources")),
        "tasks": tasks,
    }


def model_dependents(model: dict) -> dict[str, set[str]]:
    """ЕДИНСТВЕННЫЙ ответчик на «что зависит от ресурса» для планировщика.

    Оба планировщика, `compute_ready` и `chain_ready`, получают зависимости из реестра здесь.
    Если вычислять их по разным правилам, одна и та же задача может получить разные наборы
    конфликтующих ресурсов в зависимости от способа выбора."""
    registry = model["registry"]
    return resource_dependents(registry)


def _task_claim_warning(target: str, shared: dict, resources: list[str] | None) -> str | None:
    """Сверить наличие задачи до наследования ресурсов плана. Статус и зависимости оценивает ready."""
    from .store import ClientError

    spec_id, _, number = target.removeprefix("task:").partition("#")
    info = sdd.parse_spec_id(spec_id)
    try:
        tasks = sdd.parse_tasks(sdd.SPECS_DIR / spec_id) if info and info["type"] != "quick" else []
    except OSError:
        raise ClientError(
            tr(
                "coord.service._task_claim_warning.1",
                "цель '{target}': не удалось прочитать локальный SDD/specs/{spec_id}/tasks.md",
                target=target,
                spec_id=spec_id,
            )
        ) from None
    local_ids = {t["id"] for t in tasks}
    shared_ids = {t["id"] for spec in shared["specs"] if spec["id"] == spec_id for t in spec["tasks"]}
    if number in shared_ids:
        if number not in local_ids:
            raise ClientError(
                tr(
                    "coord.service._task_claim_warning.2",
                    "цель '{target}' есть в <remote>/<default>, но отсутствует в этом чекауте. Обновите чекаут и "
                    "повторите claim",
                    target=target,
                )
            )
        return None
    if number not in local_ids:
        known = sorted(shared_ids | local_ids)
        detail = (
            tr(
                "coord.service._task_claim_warning.3",
                "известные номера: {value1}",
                value1=", ".join(known),
            )
            if known
            else tr(
                "coord.service._task_claim_warning.4",
                "задач нет",
            )
        )
        raise ClientError(
            tr(
                "coord.service._task_claim_warning.5",
                "цель '{target}' не разрешилась: задача не найдена в спеке '{spec_id}', {detail}",
                target=target,
                spec_id=spec_id,
                detail=detail,
            )
        )
    problem = tr(
        "coord.service._task_claim_warning.6",
        "цель '{target}' есть в этом чекауте, но её нет в <remote>/<default>",
        target=target,
    )
    if not resources:
        raise ClientError(
            tr(
                "coord.service._task_claim_warning.7",
                "{problem}. Включите задачу в основную ветку или задайте её ресурсы через --resources",
                problem=problem,
            )
        )
    return tr("coord.service._task_claim_warning.8", "{problem}. Использован явный список --resources", problem=problem)


def target_resources(model: dict, target: str) -> list[str]:
    """Ресурсы цели по её виду: task → ресурсы задачи (или спеки); spec → спеки; resource → сам ресурс."""
    if target.startswith("resource:"):
        return [target[len("resource:") :]]
    spec_id, task_id = None, None
    if target.startswith("task:"):
        spec_id, _, task_id = target[len("task:") :].partition("#")
    elif target.startswith("spec:"):
        spec_id = target[len("spec:") :]
    for spec in model["specs"]:
        if spec["id"] == spec_id:
            if task_id:
                for t in spec["tasks"]:
                    if t["id"] == task_id:
                        return t["resources"] or spec["resources"]
            return spec["resources"]
    return []


def target_spec_type(model: dict, target: str) -> str | None:
    spec_id = None
    if target.startswith("task:"):
        spec_id = target[len("task:") :].partition("#")[0]
    elif target.startswith("spec:"):
        spec_id = target[len("spec:") :]
    for spec in model["specs"]:
        if spec["id"] == spec_id:
            return spec["type"]
    return None


def file_done(model: dict, target: str) -> bool:
    """Файл уже отражает завершение цели ([x] задачи / status done спеки)?"""
    if target.startswith("task:"):
        spec_id, _, task_id = target[len("task:") :].partition("#")
        for spec in model["specs"]:
            if spec["id"] == spec_id:
                return any(t["id"] == task_id and t["done"] for t in spec["tasks"])
    if target.startswith("spec:"):
        spec_id = target[len("spec:") :]
        return any(s["id"] == spec_id and s["status"] == "done" for s in model["specs"])
    return False


_FETCH_TTL_S = 60.0
_last_fetch: float = 0.0


def _fetch_shared_once(ttl_s: float = _FETCH_TTL_S) -> None:
    """`git fetch` для общей истории — не чаще раза в `ttl_s` на процесс.

    При параллельных заявках отдельный `fetch` на каждый `claim` может занять всё время
    короткой аренды. Частота обновления ссылок ограничена на уровне процесса.
    Проверка свежести и точечные чтения ревизии выполняются для каждой заявки.

    У долгоживущего MCP-сервера ссылки, полученные при запуске, могут устареть,
    поэтому после истечения TTL следующая заявка обновляет их снова."""
    global _last_fetch
    import time as _time

    from ..core import hooks

    now = _time.monotonic()
    if now - _last_fetch < ttl_s:
        return
    _last_fetch = now
    hooks.fetch_default()


def _history_problem(ref: str | None) -> str:
    if not ref:
        return tr(
            "coord.service.shared_history_state.1",
            "footprint заявки считается по общей истории, но ссылки <remote>/<default> нет в этом чекауте (свежий "
            "клон без remote? не сделан fetch?): claim отказывает, а не кладёт пустой footprint — пустой никого не "
            "блокирует и расходится с чужими ready(). Выход, который на этом пути РАБОТАЕТ: задайте след явно — `sdd "
            "coord claim <цель> --resources kind:name[,…]`; лиза получит `footprint_source: declared` и признак "
            "`footprint_unjudged` с причиной, то есть сосед увидит, что общая история не читалась. Либо добавьте "
            "remote и сделайте fetch",
        )
    return tr(
        "coord.service.shared_history_state.2",
        "общая история недоступна: ссылка '{ref}' есть, но её объекта нет в репозитории (shallow-клон? ветка не "
        "скачана?) — claim отказывает, а не кладёт пустой footprint. Выход тот же, что и при отсутствии ссылки: "
        "`--resources kind:name[,…]` — заявленный след от общей истории не зависит, и лиза уйдёт с признаком "
        "`footprint_unjudged`",
        ref=ref,
    )


def _history_record(problem: str, ref: str) -> str:
    # Причина в событии переживает команду. Повторно читать git для второго языка не нужно.
    lang = languages()
    if lang.project == lang.display or ref is None:
        return problem
    with using(Languages(lang.project, lang.project)):
        return _history_problem(ref)


def shared_history_state() -> tuple[str | None, str, str]:
    """`(причина недоступности | None, ref, sha)` — ОДИН ответчик на вопрос «читается ли общая история».

    Вынесено из `_shared_model`, потому что ответ нужен ДВУМ местам: тому, кто строит модель, и
    тому, кто обязан поставить признак `footprint_unjudged` на цели `resource:`/`slug:` с явным следом.
    Там модель не нужна — след заявлен, спеки у цели нет, — а признак нужен: без него лиза без ссылки
    `<remote>/<default>` неотличима от лизы с читаемой историей (на `resource:` признак был бы
    None и stderr пуст, на `spec:`/`task:` в ТОЙ ЖЕ обстановке признак есть).

    Вторая копия этой проверки была бы худшим из решений: правило «что значит читаемая общая история»
    разошлось бы между двумя местами, и расхождение стало бы видно только в бою. Поэтому здесь ответчик,
    а не предикат, скопированный по месту нужды.

    Причина — ТЕКСТ отказа целиком, вместе с выходом: `claim` его бросает как есть, а второй вызывающий
    кладёт в признак лизы, и сосед, читающий события, видит ровно то же, что увидел бы заявитель."""
    from ..core import hooks

    _fetch_shared_once()  # best-effort и НЕ на каждую заявку: см. комментарий выше
    ref = hooks.remote_default_ref()
    if not ref:
        return _history_problem(ref), "", ""
    # Достижимость ревизии проверяется ЗДЕСЬ и до чтения: точечное чтение листинга не делает, и без
    # этой проверки недостижимый ref дал бы
    # `read() → None` → «спеки в общей истории нет» → тихий пустой footprint.
    sha = hooks.git("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", check=False).strip()
    if not sha:
        return _history_problem(ref), ref, ""
    return (None, ref, sha)


def compute_ready(
    model: dict,
    leases: list[dict],
    holder: str | None = None,
    spec_class: str | None = None,
    spec_id: str | None = None,
    limit: int = 10,
    completed: set[str] | None = None,
    mode: str = "dependents",
    explain: bool = True,
    explain_limit: int | None = 50,
) -> tuple[list[dict], list[dict], list[dict]]:
    """Чистая функция (conformance C6, C11, C13, C14, C18, C19, C25).

    Возвращает (candidates, excluded, held_by_me); цели, удерживаемые самим holder'ом, — в held_by_me.
    Причина в `excluded` — ОТКРЫТЫЙ перечень, и перечислять его здесь закрытым списком нельзя.
    Сегодня это `claimed`, `completed_pending`, `deps_open`, `blocked_by`, `not_approved` и
    `plan_not_approved`, и каждая новая причина добавляется сюда же, а не вместо. Закрытый перечень
    в нескольких местах (здесь, §5.3 контракта, докстринг MCP-тула `ready`) расходился бы, и агент,
    которому обещали четыре причины, пятую считал бы ошибкой инструмента.

    `explain_limit=None` — НЕ обрезать: обрезку и доклад о ней делает граница `ready()`, потому что
    молча срезанный список выглядит полным. Число (включая 0) режет список здесь;
    на это опирается C25."""
    dependents = model_dependents(model)
    completed = completed or set()
    claimed = {x["target"]: x["holder"] for x in leases}
    busy = [
        (x["holder"], footprint(x.get("resources", []), dependents, mode), x["target"])
        for x in leases
        if not (holder and x["holder"] == holder)
    ]
    rank = {"P0": 0, "P1": 1, "P2": 2, "P3": 3, "": 4}
    cands: list[dict] = []
    excluded: list[dict] = []
    held_by_me: list[dict] = []

    def row(target: str, spec: dict, task: dict | None, resources: list[str]) -> dict:
        """Форма строки ответа — ОДНА для кандидатов и для исключений: вторая сборка того же словаря
        разошлась бы с первой при добавлении поля, а читают их одни и те же глаза."""
        return {
            "target": target,
            "spec": spec["id"],
            "task": task["id"] if task else None,
            "priority": task["priority"] if task else "P1",
            "text": task["text"] if task else "quick spec",
            "resources": sorted(resources),
        }

    def explain_ungated(spec: dict, reason: str) -> None:
        """Цель, отсеянную ГЕЙТОМ, ответ тоже обязан назвать.

        Строка идёт на КАЖДУЮ открытую цель, а не одна на спеку: спрашивают «что мне брать», и ответ
        «эта спека не гейтнута» без цели не говорит, сколько работы за ним стоит. У quick-спеки цель
        одна и собирается ДО цикла задач — поэтому путь здесь свой, иначе такая спека потерялась бы
        молча. Две причины РАЗНЫЕ, потому что дальше нужен разный гейт: gate2 против gate3."""
        if not explain:
            return
        if spec["type"] == "quick":
            excluded.append({**row(f"spec:{spec['id']}", spec, None, spec["resources"]), "reason": reason})
            return
        for t in spec["tasks"]:
            if t["done"]:
                continue
            excluded.append(
                {**row(f"task:{spec['id']}#{t['id']}", spec, t, t["resources"] or spec["resources"]), "reason": reason}
            )

    def consider(target: str, spec: dict, task: dict | None, resources: list[str], deps_open: list[str]):
        base = row(target, spec, task, resources)
        if deps_open:
            excluded.append({**base, "reason": "deps_open", "deps_open": deps_open})
            return
        if target in claimed:
            if holder and claimed[target] == holder:
                held_by_me.append({**base, "holder": holder})
                return
            excluded.append(
                {**base, "reason": "claimed", "blocked_by": [{"target": target, "holder": claimed[target]}]}
            )
            return
        if target in completed and not file_done(model, target):
            excluded.append({**base, "reason": "completed_pending"})
            return
        fp = footprint(resources, dependents, mode)
        blockers = [{"target": bt, "holder": h, "overlap": sorted(fp & bfp)} for h, bfp, bt in busy if fp & bfp]
        if blockers:
            excluded.append({**base, "reason": "blocked_by", "blocked_by": blockers, "footprint": sorted(fp)})
            return
        cands.append(
            {
                **base,
                "footprint": sorted(fp),
                "reason": tr(
                    "coord.service.consider.1",
                    "deps done; footprint({mode}) из {len} ресурсов не пересекается с {len_2} lease",
                    mode=mode,
                    len=len(fp),
                    len_2=len(busy),
                ),
            }
        )

    for spec in model["specs"]:
        # Фильтр вызывающего идёт ПЕРВЫМ: он явная просьба («покажи эту спеку»), а не пропуск, и
        # объяснять им отсеянное нельзя — просьба про одну спеку принесла бы объяснения про все.
        if (spec_class and spec["class"] != spec_class) or (spec_id and spec["id"] != spec_id):
            continue
        if spec["status"] != "approved":
            if spec["status"] in UNGATED_STATUSES:
                explain_ungated(spec, "not_approved")
            continue
        if spec["type"] == "quick":
            consider(f"spec:{spec['id']}", spec, None, spec["resources"], [])
            continue
        if spec["plan_status"] not in ("approved", "done"):
            if spec["plan_status"] in UNGATED_STATUSES:
                explain_ungated(spec, "plan_not_approved")
            continue
        done_ids = {t["id"] for t in spec["tasks"] if t["done"]}
        for t in spec["tasks"]:
            if t["done"]:
                continue
            consider(
                f"task:{spec['id']}#{t['id']}",
                spec,
                t,
                t["resources"] or spec["resources"],
                [d for d in t["deps"] if d not in done_ids],
            )
    key = lambda c: (rank.get(c["priority"], 4), c["spec"], c["task"] or "")  # noqa: E731
    cands.sort(key=key)
    excluded.sort(key=key)
    held_by_me.sort(key=key)
    if not explain:
        shown: list[dict] = []
    elif explain_limit is None:
        shown = excluded  # обрезает и докладывает о срезе граница
    else:
        shown = excluded[: max(0, int(explain_limit))]
    return cands[:limit], shown, held_by_me


def compute_chain(
    model: dict,
    leases: list[dict],
    holder: str | None,
    completed_by: dict[str, str] | None,
    mode: str = "dependents",
    limit: int = 10,
    spec_class: str | None = None,
    spec_id: str | None = None,
) -> list[dict]:
    """Цепочка одного holder'а (C31) — чистая функция рядом с compute_ready, которую не меняет.
    Цель, у которой ВСЕ открытые deps лежат в `completed` от ЭТОГО holder'а (его ветка, ещё не смержена), попадает в
    `chain_ready`; другим holder'ам она остаётся `deps_open`. Фильтры те же, что у кандидатов: под lease'ом (своим или
    чужим) → нет; сама в completed → completed_pending → нет; footprint пересекается с чужим lease'ом → blocked_by → нет."""
    if not holder or not completed_by:
        return []
    dependents = model_dependents(model)
    claimed = {x["target"] for x in leases}
    busy = [footprint(x.get("resources", []), dependents, mode) for x in leases if x["holder"] != holder]
    rank = {"P0": 0, "P1": 1, "P2": 2, "P3": 3, "": 4}
    out: list[dict] = []
    for spec in model["specs"]:
        if spec["status"] != "approved" or spec["type"] == "quick" or spec["plan_status"] not in ("approved", "done"):
            continue
        if (spec_class and spec["class"] != spec_class) or (spec_id and spec["id"] != spec_id):
            continue
        done_ids = {t["id"] for t in spec["tasks"] if t["done"]}
        for t in spec["tasks"]:
            if t["done"]:
                continue
            chain_on = [f"task:{spec['id']}#{d}" for d in t["deps"] if d not in done_ids]
            if not chain_on:
                continue  # deps закрыты в файле — обычный кандидат compute_ready
            if any(completed_by.get(c) != holder for c in chain_on):
                continue  # dep не завершена мной (или никем) → deps_open
            target = f"task:{spec['id']}#{t['id']}"
            if target in claimed or target in completed_by:
                continue  # claimed / completed_pending — как у compute_ready
            resources = t["resources"] or spec["resources"]
            fp = footprint(resources, dependents, mode)
            if any(fp & bfp for bfp in busy):
                continue  # blocked_by
            out.append(
                {
                    "target": target,
                    "spec": spec["id"],
                    "task": t["id"],
                    "priority": t["priority"],
                    "text": t["text"],
                    "resources": sorted(resources),
                    "footprint": sorted(fp),
                    "chain": True,
                    "chain_on": chain_on,
                    "reason": "chain: deps completed by me",
                }
            )
    out.sort(key=lambda c: (rank.get(c["priority"], 4), c["spec"], c["task"]))
    return out[:limit]


# ----------------------------------------------------------------- сервис


class CoordService:
    def __init__(self, store, project: str, holder: str):
        self.store, self.project, self.holder = store, project, holder

    @classmethod
    def from_env(cls, dsn: str | None = None, holder: str | None = None, project: str | None = None):
        from .store import open_store

        dsn = dsn or sdd.coord_dsn()
        if not dsn:
            raise RuntimeError(
                tr("coord.service.from_env.1", "координация не настроена: SDD_COORD_DSN или sdd.toml [coord].dsn")
            )
        resolved_holder = holder or default_holder()
        return cls(open_store(dsn), project or sdd.project_name(), resolved_holder)

    def _has_root(self) -> bool:
        return (sdd.ROOT / "AGENTS.md").exists()

    def _ttl_for(self, target: str, model: dict | None) -> int:
        if model:
            spec_type = target_spec_type(model, target)
            if spec_type:
                ttl = sdd.profile_for_type(spec_type).get("lease_ttl_s")
                if ttl and str(ttl).isdigit():
                    return int(ttl)
        return default_ttl()

    def ttl_for(self, target: str) -> int:
        """Эффективный TTL claim без аргумента — тот же выбор, что у `claim` (профиль класса спеки, иначе `default_ttl()`).
        Только чтение модели файлов, в store не ходит; ответы `claim`/`release` не меняет."""
        return self._ttl_for(target, load_model() if self._has_root() else None)

    def allocate(self, kind: str = "spec", idempotency_key: str | None = None, floor: int = 0) -> dict:
        return self.store.allocate(self.project, kind, idempotency_key, floor)

    def _shared_model(self, target: str) -> dict:
        """Модель из `<remote>/<default>` ПОСЛЕ fetch — общая история, а не рабочее дерево.

        Переиспользуются `hooks.fetch_default` и `hooks.remote_default_ref`: второй реализации выбора
        remote-ref не заводится (её уже имеет очередь влития). Недоступность общей истории — ОТКАЗ с
        причиной, а не тихий возврат к дереву: такой возврат воспроизвёл бы ровно тот дефект, который
        закрывает спека, только под другим именем."""
        from .store import ClientError

        problem, ref, _sha = shared_history_state()
        if problem:
            exc = ClientError(problem)
            exc.history_record = _history_record(problem, ref)
            raise exc

        # Точечное чтение: только целевая спека и реестр. `target_resources`, проверка расхождения и
        # `_ttl_for` смотрят ровно на неё, поэтому полная модель здесь — лишние O(спек) обращений к git
        # на каждый вызов: кеш не помогает одиночному claim, у него нет второго
        # вызова. Ответы этих трёх функций от сужения не меняются: они ищут спеку по id.
        #
        # `target` обязателен НАМЕРЕННО. Допускай он None, вторая ветка строила бы полную модель с кешем
        # по SHA — но заходить в неё некому: вызывающий один и всегда с целью. Ветка, которую
        # не исполняет никто, не проверяется ни
        # одним тестом, зато молча досталась бы следующему вызывающему, забывшему прокинуть цель: он
        # получил бы куда более дорогую модель и ни одного падающего теста. Поэтому её здесь нет.
        src = sdd.RevisionSource(ref)
        spec_id = spec_id_of_target(target)
        entry = spec_entry_from_source(src, spec_id) if spec_id else None
        specs_rel = sdd.rel_to_repo(sdd.SPECS_DIR)
        registry_text = src.read(f"{specs_rel}/resources.md") or src.read(f"{specs_rel}/architecture.md") or ""
        return {"registry": sdd.registry_from_text(registry_text), "specs": [entry] if entry else []}

    def _foreign_project(self) -> str:
        """Пустая строка — прочитанная модель описывает проект ЭТОГО сервиса; иначе причина, почему нет.

        `CoordService` принимает имя проекта ПАРАМЕТРОМ: `from_env` подставляет проект чекаута, но
        конструктор берёт любой, — а модель читается из чекаута. Без сверки этих двух величин отказы по
        модели применяли бы инвентарь спек ОДНОГО проекта к лизам ДРУГОГО. У
        суждения «спеки нет в модели» нет смысла, если модель вообще не про этот проект.

        Это задело бы ЛЮБОГО потребителя в чужом namespace — например, контрактный набор, который
        берёт лизы в своём проекте `conformance-<uuid>`, а модель читает из чекаута: его цели судились бы
        по инвентарю спек чужого проекта.

        Отказы по ФОРМЕ цели этой границей не затронуты: форма — свойство строки, а не модели.

        Сравнивается `configured_project_name()`, а НЕ `project_name()`, и разница несущая: второй всегда
        разрешается в имя (умолчание `sdd`), поэтому чекаут без `[project] name` выглядел бы чужим всякому
        namespace, кроме `sdd`. «Имя не задано» — это не «чужой проект», а «сравнивать не с чем», и у
        продукта для ровно этого различения есть отдельный ответчик с той же мотивировкой
        (сборка из клона без `sdd.toml` даёт мусорный граф с именем `sdd`).

        Названная граница: в чекауте без объявленного имени модель применяется к ЛЮБОМУ namespace. Это
        поведение без сверки, и достижимо оно только явным `--project`/конструктором: `from_env` берёт
        `project or sdd.project_name()`, то есть сам себе равен."""
        mine = sdd.configured_project_name()
        if mine is None or self.project == mine:
            return ""
        return doc_text(
            "coord.service._foreign_project.1",
            "модель читается из чекаута проекта '{mine}', а лиза берётся в проекте '{project}': инвентарь спек "
            "чужого проекта судить нечем, след объявлен невыведенным",
            mine=mine,
            project=self.project,
        )

    def _refuse_if_spec_is_unknown(self, target: str, shared: dict) -> None:
        """Форма цели верна, а спеки нет НИ В ОДНОЙ стороне — отказ, называющий id.

        Это ДРУГОЙ вид негодности, чем опечатка в форме, и отличать их обязан сам отказ: иначе читатель
        с верной формой и опечаткой в id будет искать ошибку в форме. Без этого отказа `task:<нет такой>#T-01`
        выдавал бы лизу с пустым следом.

        Расхождение «знает одна сторона» сюда НЕ относится — им занят `_refuse_if_tree_diverges`, и
        порядок важен: сначала «не знает никто» (цель не разрешилась), потом «знает одна» (чекаут или
        remote отстал). Поменяй порядок — и у незапушенной спеки читатель получил бы отказ про
        несуществующую цель вместо подсказки про `git push`."""
        from .store import ClientError

        spec_id = spec_id_of_target(target)
        if not spec_id:
            return
        if any(s["id"] == spec_id for s in shared["specs"]):
            return
        if (sdd.SPECS_DIR / spec_id).is_dir():
            return
        raise ClientError(
            tr(
                "coord.service._refuse_if_spec_is_unknown.1",
                "цель не разрешилась: спеки '{spec_id}' нет ни в <remote>/<default>, ни в этом чекауте (цель "
                "'{target}'). Лиза не выдаётся: её след вышел бы ПУСТЫМ, а пустой никого не блокирует и расходится с "
                "чужими ready(). Проверьте id спеки или создайте её (`sdd new`)",
                spec_id=spec_id,
                target=target,
            )
        )

    def _refuse_if_tree_diverges(self, target: str, shared: dict, explicit: bool = False) -> None:
        """Дерево и общая история расходятся ПО СУЩЕСТВОВАНИЮ спеки цели — отказ с указанием направления.

        Проверяются ОБА направления, и это не симметрия ради симметрии: расхождение не превращается в
        пустой footprint ни в одном из двух случаев, и важно назвать, кто из двух отстал.
        - remote знает спеку, дерева нет: чекаут отстал, файлов работы у него нет, лиза бралась бы вслепую;
        - дерево знает, remote нет: спека закоммичена локально и ещё не запушена — обычный ход работы
          (`git commit` спеки, затем `claim` на первую задачу). Её ресурсов в общей истории не существует,
          поэтому `target_resources(shared, …)` отдаёт `[]`, и лиза молча получает пустой footprint: тихо
          отдать `[]` здесь — выдать пустой след за факт, хотя ресурсы есть в дереве.

        Расхождение по СОДЕРЖИМОМУ документа отказом не является: там ответ определяет общая история, и это
        закреплено отдельным тестом."""
        from .store import ClientError

        spec_id = spec_id_of_target(target)
        if not spec_id:
            return  # resource:-цель ресурсы несёт сама, спеки у неё нет
        in_shared = any(s["id"] == spec_id for s in shared["specs"])
        in_tree = (sdd.SPECS_DIR / spec_id).is_dir()
        if in_shared == in_tree:
            return  # обе стороны знают или обе не знают — расхождения нет
        if in_shared:
            raise ClientError(
                tr(
                    "coord.service._refuse_if_tree_diverges.1",
                    "рабочее дерево разошлось с общей историей: спека '{spec_id}' есть в <remote>/<default>, но её "
                    "каталога нет в этом чекауте — footprint посчитать не по чему, а пустой выдал бы себя за факт; "
                    "обновите чекаут (git fetch && git merge) и повторите claim",
                    spec_id=spec_id,
                )
            )
        # ЯВНЫЙ след на этом направлении — предупреждение, а не отказ: иначе страж советовал бы `--resources`
        # и сам же его отвергал. Разделение идёт по НАПРАВЛЕНИЮ расхождения, а не по пути:
        # у «remote знает, дерева нет» (выше) заявленный след не помогает, потому что файлов работы в
        # чекауте нет. Здесь же, когда дерево знает цель, а remote нет, недоступен только
        # расчёт общего следа. Агент может явно передать его через `--resources`.
        if explicit:
            print(
                tr(
                    "coord.service._refuse_if_tree_diverges.2",
                    "[warn] спека '{spec_id}' есть в этом чекауте, но её нет в <remote>/<default>: вывод следа из общей "
                    "истории невозможен, принят ЗАЯВЛЕННЫЙ список — запушьте спеку (git push), чтобы соседи видели её "
                    "ресурсы",
                    spec_id=spec_id,
                ),
                file=sys.stderr,
            )
            return
        raise ClientError(
            tr(
                "coord.service._refuse_if_tree_diverges.3",
                "рабочее дерево разошлось с общей историей: спека '{spec_id}' есть в этом чекауте, но её нет в "
                "<remote>/<default> — её ресурсы общей истории неизвестны, и footprint вышел бы пустым, а пустой "
                "никого не блокирует; запушьте спеку (git push) и повторите claim, либо задайте footprint явно через "
                "--resources",
                spec_id=spec_id,
            )
        )

    def review(
        self,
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
        from .review import TASK, dependency, refusal

        if not TASK.fullmatch(target):
            return refusal(target, "target")
        if action != "show":
            _refuse_indeterminate_identity(self.holder, "review")
            if self._foreign_project():
                return refusal(target, "project")
        if action == "require":
            _refuse_indeterminate_identity(executor, "review")
            if not dependency(target, after, "HEAD"):
                return refusal(target, "dependency")
        return self.store.review(
            self.project,
            target,
            self.holder,
            action,
            cursor,
            after,
            executor,
            branch,
            ttl_s,
            sha,
            note,
            idempotency_key,
        )

    def claim(
        self,
        target: str,
        ttl_s: int | None = None,
        intent: str | None = None,
        resources: list[str] | None = None,
        idempotency_key: str | None = None,
    ) -> dict:
        _refuse_indeterminate_identity(self.holder, "claim")
        # Форма цели и токены следа проверяются ПЕРВЫМИ и ничего не читают: отказ обязан стоять ДО выбора
        # TTL. Иначе при неразрешимой цели TTL молча брался бы из умолчания, а не из профиля класса, то есть
        # лиза уже создавалась бы. Утверждение теста — о ПОРЯДКЕ: хранилище не спрошено.
        _refuse_unresolvable_target(target)
        _refuse_bad_resource_tokens(resources)
        model = shared = None
        explicit = resources is not None
        declared: list[str] = []
        notes: list[str] = []
        unjudged: str | None = None  # причина, по которой общую историю прочитать не удалось вовсе
        foreign = self._foreign_project()
        if foreign:
            # Модель не про ЭТОТ проект — она не читается вовсе. Не только потому, что судить ею нечего:
            # чтение стоит обращения к git на КАЖДУЮ заявку, а комментарий ниже прямо называет конформанс,
            # где 50 параллельных заявок делали бы 50 таких чтений. Для этого есть признак `unjudged`:
            # служит для этого: «не могу судить» — честный ответ, в отличие от «спеки нет».
            unjudged = foreign
        elif self._has_root() and (not explicit or spec_id_of_target(target)):
            # Страж свежести чекаута стоит на ОБОИХ путях, включая явный `--resources`: свежесть дерева
            # к СПОСОБУ получения списка ресурсов отношения не имеет, и явный список не должен выключать
            # стража (проверки не зависят от того, задан ли `resources`).
            #
            # Граница названа здесь явно, потому что выбрана осознанно, а не следует из общего правила:
            # НЕВОЗМОЖНОСТЬ прочитать общую историю (нет git, нет ссылки `<remote>/<default>`, обрыв) — это
            # не расхождение, а неспособность судить. На неявном пути она остаётся ОТКАЗОМ: footprint
            # вышел бы пустым, а пустой никого не блокирует. На явном пути заявленный список от общей
            # истории не зависит. При явном следе достаточно предупреждения, иначе заявку нельзя
            # было бы подать в среде без git, например в CI.
            try:
                shared = self._shared_model(target)
            except Exception as exc:
                if not explicit:
                    raise
                shown = sdd.redact_dsn(str(exc))[:200]
                unjudged = sdd.redact_dsn(getattr(exc, "history_record", str(exc)))[:200]
                print(
                    tr(
                        "coord.service.claim.1",
                        "[warn] свежесть чекаута не проверена ({unjudged}) — явный --resources принят как есть, вывод "
                        "следа по зависимостям не делается",
                        unjudged=shown,
                    ),
                    file=sys.stderr,
                )
        elif self._has_root() and explicit:
            # Цель `resource:`/`slug:` с явным следом: модель здесь не нужна (след заявлен, спеки у цели
            # нет), но ПРИЗНАК нужен — иначе лиза без ссылки `<remote>/<default>` неотличима от лизы с
            # читаемой историей, и обещание `docs/coordination-contract.md:79` на этом пути не
            # выполняется. Без этого на `resource:cmp:api` с `--resources` признак был бы None и
            # stderr пуст, тогда как на `spec:`/`task:` в ТОЙ ЖЕ обстановке признак есть — сосед не мог
            # отличить одну лизу от другой. Спрашивается ТОТ ЖЕ ответчик, что у модели, и модель не
            # строится: читается только достижимость ссылки.
            shown, ref, _sha = shared_history_state()
            if shown:
                unjudged = _history_record(shown, ref)
                print(
                    tr(
                        "coord.service.claim.2",
                        "[warn] общая история не читается ({value1}…) — явный --resources принят как есть, признак "
                        "footprint_unjudged уходит в данные лизы",
                        value1=shown[:120],
                    ),
                    file=sys.stderr,
                )
        if shared is not None:
            self._refuse_if_spec_is_unknown(target, shared)
            self._refuse_if_tree_diverges(target, shared, explicit)
            if target.startswith("task:"):
                warning = _task_claim_warning(target, shared, resources)
                if warning:
                    notes.append(warning)
            model = shared
            # footprint — по ОБЩЕЙ истории, а не по рабочему дереву:
            # устаревший чекаут иначе кладёт пустой footprint, и лиза не блокирует никого
            declared = target_resources(shared, target)
            if not explicit:
                resources = declared
        elif not explicit:
            resources = [target[len("resource:") :]] if target.startswith("resource:") else []
        resources = list(resources or [])
        if explicit and shared is not None:
            # Явный список сверяется на вложенность в объявленные ресурсы спеки. Расширение —
            # ПРЕДУПРЕЖДЕНИЕ, а не отказ: сузить след законно, расширить подозрительно, но бывает
            # осознанно (чужой ресурс, который задача действительно трогает).
            extra = sorted(set(resources) - set(declared))
            if extra:
                notes.append(
                    tr(
                        "coord.service.claim.3",
                        "явный --resources шире ресурсов, объявленных спекой: лишние {value1} (объявлено: {value2}) — "
                        "сужение законно и молчит, расширение названо, чтобы его увидел сосед",
                        value1=", ".join(extra),
                        value2=", ".join(declared) or "—",
                    )
                )
            registry = shared.get("registry")
            if registry and (unknown := sorted(set(resources).difference(registry))):
                notes.append(
                    tr(
                        "coord.service.claim.unregistered",
                        "В общем реестре нет: {names}. Сверьте написание с SDD/specs/resources.md. "
                        "Возможно, эти ресурсы добавляет текущая ветка.",
                        names=", ".join(unknown),
                    )
                )
        # Расширение по зависимостям считает СЕРВИС (у него модель), сверяет store (у него транзакция
        # вставки). Полная модель в `claim` не возвращается: точечная модель общей истории уже
        # несёт реестр одним блобом, поэтому расширение считается без единого дополнительного чтения git.
        # Режим СПРАШИВАЕТСЯ у ответчика, а не вшит литералом. `ready` его читает
        # (`footprint_mode()`), а зашитый здесь «dependents» делал бы входы расходящимися не вердиктом, а
        # СОСТАВОМ следа: при `direct` советчик игнорировал бы пересечения по зависимостям, а claim
        # предупреждал; при `none` советчик не проверял бы ничего, а claim отказывал.
        mode = footprint_mode()
        deps = model_dependents(shared) if shared is not None else {}
        expanded = sorted(footprint(resources, deps, mode)) if shared is not None else list(resources)
        if ttl_s is None:
            # TTL считается по ТОЙ ЖЕ модели, что и footprint, если она уже построена: в основном пути это
            # модель общей истории, поэтому TTL берётся не «из чекаута», а из переиспользованного `shared`.
            model = model if model is not None else (load_model() if self._has_root() else None)
            ttl_s = self._ttl_for(target, model)
        # Откуда взялся след — в ДАННЫЕ, а не только в stderr: лиза переживает процесс, и сосед,
        # читающий события, вправе отличать выведенный след от заявленного.
        from .review import checkout

        out = self.store.claim(
            self.project,
            target,
            self.holder,
            ttl_s,
            intent,
            resources,
            idempotency_key,
            footprint={
                "expanded": expanded,
                "review_checkout": checkout if not foreign and self._has_root() else None,
                "source": "declared" if explicit else "derived",
                "unjudged": unjudged,
                # Расширение передаётся КАК ЗНАЧЕНИЕ, чтобы чужая сторона
                # считалась ТЕМ ЖЕ правилом. Копия алгоритма в
                # хранилище разошлась бы с этой при первой же правке, а
                # импортировать `service` из `store` нельзя — цикл. Поэтому
                # правило остаётся здесь, а вниз уходит его применение;
                # `store` принимает `Callable` внутри `footprint`. Так правило
                # расширения передаётся без изменения сигнатуры `claim`.
                "expand": ((lambda res: footprint(list(res), deps, mode)) if shared is not None else None),
            },
        )
        if notes:
            out = {**out, "resources_warning": " ; ".join(notes)}
        self.drain_trace_outbox()  # слив на ПИШУЩЕЙ команде: `ready` для этого не годится (C38)
        return out

    def live_lease(self, lease_id: str) -> dict | None:
        """Факты ЖИВОЙ лизы по id — тонкий проход к читателю хранилища.

        Зовёт его локальный `commit-msg` через `hooks.lease_liveness_problem`: решение о коммите
        принимается там, значит и вопрос задаётся оттуда, а не по форме трейлера."""
        return self.store.lease_by_id(self.project, lease_id)

    def lease_chain(self, target: str) -> dict:
        """`{освобождённая done-лиза: её предшественник}` по цели.

        Отбор по `done_lease_ids` НАМЕРЕННО: трейлер `prev_lease_id:` принимается только если цепочка это
        ПОДТВЕРЖДАЕТ — то есть среди событий `claimed` есть запись, где лиза, закрытая `release(done)`,
        называет этот id своим предшественником. Иначе трейлер был бы просто текстом, и принимать его на
        слово значило бы завести второй обход вместо первого."""
        done = {x.lower() for x in self.done_lease_ids(target)}
        chain = self.store.lease_predecessors(self.project, target)
        return {lease: prev for lease, prev in chain.items() if lease in done}

    def lease_window(self, lease_id: str | None = None, lease: dict | None = None) -> int:
        """Окно ЭТОЙ лизы в секундах — `expires_at - renewed_at`. **Единственный** ответчик на вопрос «с каким
        TTL продлевать»: его зовут `renew` без явного TTL, `keepalive` (и для интервала тоже) и отбор лиз
        heartbeat. Несколько независимых ответов на этот вопрос расходились бы, а любой, берущий
        `default_ttl()` или профиль КЛАССА вместо окна самой лизы, укорачивал бы её: лиза `claim --ttl 3600`
        после продления без аргумента получила бы 900 с, то есть истечение сдвинулось бы ВПЕРЁД.

        Определение выбрано арифметикой, а не тем, что сосед так уже делает: `expires_at - renewed_at`
        стабильно между продлениями и равно тому, с чем лизу брали (`store.renew` одним оператором ставит
        `expires_at = clock_timestamp() + ttl` и `renewed_at = clock_timestamp()`), и считается из ДВУХ
        отметок сервера БД — часы читателя в него не входят. Основание heartbeat по профилю класса убывало бы
        вместе с остатком и на лизе 3600 при профиле 900 давало бы продление-пустышку. Тот же ответ, что у
        `renew_gap`, который этим окном считает свой порог.

        Строка берётся готовой (`lease=`) там, где она уже прочитана, — отбор heartbeat лишнего SELECT не
        делает. По `lease_id` строка ищется в живых; окна нет (нет строки, нет метки, разность не
        положительна) — `default_ttl()`: такой лизы либо нет, либо хранилище не поняло вопроса, и первый
        `renew` ответит `lost`."""
        row = lease
        if row is None and lease_id:
            row = next((r for r in self.store.list(self.project) if r.get("lease_id") == lease_id), None)
        if row:
            renewed, expires = _ts(row.get("renewed_at")), _ts(row.get("expires_at"))
            if renewed and expires:
                window = int(round((expires - renewed).total_seconds()))
                if window > 0:
                    return window
        return default_ttl()

    def renew(self, lease_id: str, ttl_s: int | None = None, idempotency_key: str | None = None) -> dict:
        _refuse_indeterminate_identity(self.holder, "renew")
        # Без явного TTL — окно САМОЙ лизы у общего ответчика, иначе продление её укорачивает.
        # С явным TTL строка не читается вовсе: лишний SELECT на каждом продлении keepalive — заметная цена.
        out = self.store.renew(
            lease_id, self.holder, ttl_s or self.lease_window(lease_id), idempotency_key, self.project
        )
        if out.get("reason") == "unknown":
            out["hint"] = _unknown_hint()
        return out

    def release(
        self,
        lease_id: str,
        outcome: str = "done",
        note: str | None = None,
        force: bool = False,
        by: str | None = None,
        idempotency_key: str | None = None,
    ) -> dict:
        if force and not by:
            from .store import ClientError

            raise ClientError(tr("coord.service.release.1", "release --force требует --by <имя человека>"))
        if not force:
            # `--force --by <человек>` под правило не подпадает намеренно: снятие ЧУЖОЙ лизы от имени
            # человека законно по построению, и отказ там остановил бы пост-merge уборку slug-лиз ботом.
            _refuse_indeterminate_identity(self.holder, "release")
        out = self.store.release(
            lease_id,
            self.holder,
            outcome,
            note,
            force=force,
            by=by,
            idempotency_key=idempotency_key,
            project=self.project,
        )
        if out.get("reason") == "unknown":
            out["hint"] = _unknown_hint()
        self.drain_trace_outbox()  # release ПИШЕТ и соединение уже открыто — одно из мест слива следа
        return out

    def list(self, holder: str | None = None, prefix: str | None = None) -> list[dict]:
        """Лизы с производными о продлении: агенту нужно знать, КАКАЯ лиза встала."""
        return [{**row, **renew_gap(row)} for row in self.store.list(self.project, holder, prefix)]

    def has_release(self, target: str) -> bool:
        """Факт завершения цели (completed ∪ released{done}) — проверка существования, без привязки к lease."""
        return self.store.has_release(self.project, target)

    def release_fact(self, lease_id: str) -> dict | None:
        """Факт `released` по `lease_id`: `outcome`, `from_holder`, `released_by` — или None.

        Тонкая обёртка рядом с `has_release`/`done_lease_ids`: вопрос «эту лизу отпустили или она
        потерялась» задаётся по id, потому что у `keepalive` цели на руках нет. Владелец считается как
        `from_holder or released_by` — см. докстринг читателя в хранилище."""
        return self.store.release_fact(self.project, lease_id)

    def done_lease_ids(self, target: str) -> list[str]:
        """lease_id всех released{done} по цели — только из событий (горизонт retention `gc --days`);
        `sdd task done` сверяет их с трейлерами `Lease:` коммитов спеки."""
        return self.store.done_lease_ids(self.project, target)

    def targets_for_leases(self, lease_ids: list[str]) -> dict[str, str]:
        """{lease_id: target} по released{done} — цели ветки из трейлеров `Lease:` её коммитов (`sdd integrate`)."""
        return self.store.targets_for_leases(self.project, lease_ids)

    def changes(self, cursor: int = 0, limit: int = 200) -> dict:
        return self.store.changes(self.project, cursor, limit)

    def emit(
        self, kind: str, target: str | None = None, payload: dict | None = None, idempotency_key: str | None = None
    ) -> dict:
        return self.store.emit(self.project, kind, target, self.holder, payload, idempotency_key)

    def settle_completed(self, targets: list[str], idempotency_key: str | None = None) -> dict:
        """Снять записи `completed` целей, отмеченных `[x]` в `main` — тонкая
        обёртка над бэкендом; идемпотентность — там же, под lock'ом проекта."""
        return self.store.settle_completed(self.project, list(targets), idempotency_key)

    def abandon_completed(
        self, target: str, by: str | None, note: str | None = None, idempotency_key: str | None = None
    ) -> dict:
        """Снять запись `completed` цели от имени человека `by` — тонкая обёртка над бэкендом; пустой `by` —
        отказ клиента до обращения к хранилищу, как у `release(force)`."""
        if not (by or "").strip():
            from .store import ClientError

            raise ClientError(tr("coord.service.abandon_completed.1", "abandon-completed требует --by <имя человека>"))
        return self.store.abandon_completed(self.project, target, self.holder, by, note, idempotency_key)

    # ------------------------------------------------- очередь влития
    def lease_alive(self, lease_id: str) -> bool:
        """Жива ли лиза в этом проекте — по живым строкам (`list` отбрасывает истёкшие запросом).

        Публичный ответчик: его спрашивает не только постановка заявки, но и проверка перехода
        «готово к влитию» — лиза может истечь ПОСРЕДИ прогона, и узнать об этом надо до
        влития, а не после."""
        return bool(lease_id) and any(row["lease_id"] == lease_id for row in self.list())

    def _lease_alive(self, lease_id: str) -> bool:
        """Внутренний псевдоним `lease_alive` для вызовов внутри сервиса."""
        return self.lease_alive(lease_id)

    def mr_enqueue(
        self,
        spec: str,
        base_sha: str,
        head_sha: str,
        lease_id: str | None = None,
        mr_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> dict:
        """Заявка на влитие: id выдаёт координация (`allocate`), а не счёт заявок на глазок —
        две одновременные постановки иначе получили бы один номер.

        Живость лизы проверяется здесь, а не в store: «готов к влитию» без живой лизы — это текст, а
        не состояние. Ключ идемпотентности для `allocate` свой: один ключ двумя операциями
        контракт запрещает (C8/C23), поэтому он с префиксом."""
        if lease_id and not self._lease_alive(lease_id):
            from .store import ClientError

            raise ClientError(
                tr(
                    "coord.service.mr_enqueue.1",
                    "lease {lease_id} не жив в проекте '{project}' — заявку ставить не на что (claim заново из этого "
                    "чекаута)",
                    lease_id=lease_id,
                    project=self.project,
                )
            )
        if not mr_id:
            alloc_key = f"mr-alloc:{idempotency_key}" if idempotency_key else None
            mr_id = f"q-{self.allocate(kind='mr', idempotency_key=alloc_key)['seq']}"
        return self.store.mr_enqueue(
            self.project, mr_id, spec, self.holder, base_sha, head_sha, lease_id, idempotency_key
        )

    def mr_transition(
        self,
        mr_id: str,
        state: str,
        gate_result: dict | None = None,
        expected_head: str | None = None,
        reason: str | None = None,
        base_sha: str | None = None,
        idempotency_key: str | None = None,
        expected_state: str | None = None,
        tested_sha: str | None = None,
        merged_sha: str | None = None,
    ) -> dict:
        """Переход состояния заявки — тонкая обёртка: рёбра, отказы и событие держит бэкенд.

        Аргументы передаются по именам, чтобы при добавлении параметров, таких как `base_sha`,
        значение `idempotency_key` не сместилось на соседнюю позицию."""
        return self.store.mr_transition(
            self.project,
            mr_id,
            state,
            self.holder,
            gate_result=gate_result,
            expected_head=expected_head,
            reason=reason,
            base_sha=base_sha,
            idempotency_key=idempotency_key,
            expected_state=expected_state,
            tested_sha=tested_sha,
            merged_sha=merged_sha,
        )

    def mr_get(self, mr_id: str) -> dict | None:
        return self.store.mr_get(self.project, mr_id)

    def mr_events(self, mr_id: str, limit: int = 100) -> list[dict]:
        return self.store.mr_events(self.project, mr_id, limit)

    def mr_report(self, mr_id: str) -> dict:
        """Отчёт по заявке: кто поставил, на каком SHA гонялись проверки, какой гейт и с каким
        результатом, сколько раз заявка возвращалась.

        «Кто поставил» берётся из события `mr_enqueued`, а не из строки заявки: holder'а в строке нет и
        быть не должно — заявку ставит сессия, это факт ленты, а не поле состояния. Число возвратов —
        `attempts` строки (растёт только на ребре обратно в `enqueued`), а причины отказов — из событий
        `mr_rejected`: отчёт обеим сторонам нужен словами «почему», а не одним состоянием."""
        mr = self.mr_get(mr_id)
        if mr is None:
            return {"ok": False, "reason": "unknown", "id": mr_id}
        events = self.mr_events(mr_id)
        enq = next((e for e in events if e["kind"] == "mr_enqueued"), None)
        rejects = [e for e in events if e["kind"] == "mr_rejected"]
        return {
            "ok": True,
            "id": mr_id,
            "spec": mr["spec"],
            "state": mr["state"],
            "by": (enq or {}).get("holder"),
            "enqueued_at": (enq or {}).get("ts"),
            # три головы по отдельности: предъявленная при постановке, проверенная гейтами
            # и влитая. Отчёт — единственное место, где обе стороны читают историю заявки, поэтому
            # поля, положенные в строку и не показанные здесь, не отвечали бы ни на один вопрос
            "base_sha": mr["base_sha"],
            "head_sha": mr["head_sha"],
            "tested_sha": mr.get("tested_sha"),
            "merged_sha": mr.get("merged_sha"),
            "gate": mr["gate_result"],
            "returns": mr["attempts"],
            "rejections": len(rejects),
            "reasons": [
                (e.get("payload") or {}).get("reason") for e in rejects if (e.get("payload") or {}).get("reason")
            ][:5],
            "timeline": [{"ts": e["ts"], "kind": e["kind"], "holder": e["holder"]} for e in events],
        }

    def mr_list(self, state: str | None = None, limit: int = 50) -> list[dict]:
        return self.store.mr_list(self.project, state, limit)

    def next_remark_id(self, spec: str, idempotency_key: str | None = None) -> str:
        """`<spec>#<n>`, где `n` выдаёт координация (`allocate(kind="remark:<spec>")`) — монотонный
        счётчик под project-lock с идемпотентностью. Считать `n` по числу
        увиденных замечаний нельзя: одновременный `add` двух ревьюеров дал бы один `id`."""
        seq = self.allocate(kind=f"remark:{spec}", idempotency_key=idempotency_key)["seq"]
        return f"{spec}#{seq}"

    REMARK_PAGE = 500

    def remarks(self, spec: str | None = None, page_limit: int | None = None) -> dict:
        """Замечания проекта как состояние:
        `{remarks: [...], since_cursor, orphan_resolves}` — свёртка событий `remark` за один проход по
        страницам `changes()`.

        `since_cursor` — **факт**: горизонт ленты, поле `oldest_cursor` первой страницы `changes()` (`0` — событий
        нет). Ниже горизонта сборщик снимал события, но события открытых замечаний хранит при любом возрасте —
        они в свёртку входят. `orphan_resolves` — **доказанная** потеря: замечания, чей `resolve` виден, а `add` нет.

        Булева признака полноты истории здесь нет намеренно: `truncated`, посчитанный как
        `oldest_cursor > 1`, лгал бы, потому что `oldest_cursor` живёт в глобальной нумерации `coord_seq`,
        общей на namespace, а не в нумерации проекта — флаг говорил бы «возможно, вы видите не всё» на проекте,
        где не вычищалось ничего, и «история полная» на пустом. Пустой ответ обязан объяснять себя фактом или
        доказанным следствием, а не выводом из величины, смысл которой не проверен."""
        limit = int(page_limit or self.REMARK_PAGE)
        cursor, events, oldest = 0, [], None
        while True:
            page = self.changes(cursor, limit)
            if oldest is None:
                oldest = page.get("oldest_cursor")
            batch = page.get("events", [])
            events.extend(e for e in batch if e.get("kind") == "remark")
            nxt = page.get("next_cursor", cursor)
            if len(batch) < limit or nxt == cursor:
                break
            cursor = nxt
        rows = [r for r in fold_remarks(events).values() if spec is None or r.get("spec") == spec]
        rows.sort(key=lambda r: (r.get("spec", ""), r.get("req", ""), r.get("id", "")))
        orphans = [rid for rid in orphan_resolves(events) if spec is None or rid.split("#", 1)[0] == spec]
        return {"remarks": rows, "since_cursor": int(oldest or 0), "orphan_resolves": orphans}

    def gc(
        self,
        days: int | None = None,
        all_projects: bool = False,
        stale_minutes: int = 60,
        daily: bool = False,
        settle_targets: list[str] | tuple[str, ...] = (),
    ) -> dict:
        """Сборщик. Горизонт событий — явный `days`, иначе `[coord] events_retention_days` (`events_retention_days`).
        `daily=True` — суточный проход этого проекта из `sdd integrate` с целями `settle_targets`, чью отметку в main
        сверил вызывающий; ручной вызов (`sdd coord gc`) идёт без метки."""
        days = events_retention_days() if days is None else days
        if daily:
            return self.store.gc(self.project, days, stale_minutes, daily=True, settle_targets=list(settle_targets))
        return self.store.gc(None if all_projects else self.project, days, stale_minutes)

    def read_state(self) -> dict:
        """Читающий снимок состояния для `sdd sync`: `{leases, completed, completed_by, holder}`.

        Отличается от `_snapshot()` ровно двумя вещами, и обе — про побочные эффекты:
        не вызывается `clear_completed` (иначе `sync` стороннего агента снимал бы записи
        `completed` чужого holder'а) и не вызывается `_reap` — его в чтениях store нет вовсе, реап только в gc.
        Истёкшие lease'ы в снимок не попадают — их отсекает запрос (`live_only`),
        поэтому корректность `lease_lost` не зависит от того, успел ли кто-то запустить gc."""
        leases, done = self.store.snapshot(self.project)
        return {
            "holder": self.holder,
            "leases": leases,
            "completed": done,
            "completed_by": {c["target"]: c["holder"] for c in done},
        }

    def _snapshot(self) -> tuple[dict, list[dict], set[str], dict[str, str]]:
        """С remote общую отметку подтверждает интегратор после отправки.
        В локальном проекте достаточно отметки в дереве другого держателя."""
        from ..core import hooks

        model = load_model()
        leases, done = self.store.snapshot(self.project)
        settled = [c["target"] for c in done if not c["target"].startswith(("task:", "spec:"))]
        marked = [
            c["target"]
            for c in done
            if c["target"].startswith(("task:", "spec:"))
            and c["holder"] != self.holder
            and file_done(model, c["target"])
        ]
        if marked:
            try:
                if not hooks.git("remote", cwd=str(sdd.REPO)).strip():
                    settled.extend(marked)
            except (hooks.GitError, hooks.GitMissing, OSError):
                pass  # Cannot check Git remotes. Keep the completion pending.
        if settled:
            self.store.clear_completed(self.project, settled)
        completed_by = {c["target"]: c["holder"] for c in done if c["target"] not in settled}
        return model, leases, set(completed_by), completed_by

    def tree_ground(self) -> dict:
        """Ревизия дерева, из которого собрана модель, и отставание от `<remote>/<default>` ЧИСЛОМ.

        `load_model()` читает файлы ЭТОГО рабочего дерева, и это осознанное решение; молчание о решении —
        нет: ответ выглядит утверждением о состоянии проекта, хотя является утверждением о состоянии
        одного дерева. Число — ПРЕДУПРЕЖДЕНИЕ, а не вердикт: большое отставание может не дать ни одной
        ложной цели, а меньшее — дать уже сделанные цели и ложные `deps_open`.
        Вред зависит от того, каких отметок не хватает, а не от размера отставания.

        Чтение не вправе ОТКАЗЫВАТЬ (C38 конформанса): нет
        git, нет ссылки, ошибка или недостижимый объект — поле говорит «неизвестно», и это отличимо от «не
        отстал» (`lag_commits: None` против `0`). Этим ответ РАСХОДИТСЯ с `claim`: тот пишет, и пустой
        footprint у него никого не заблокирует, поэтому там отказ верен (`_shared_model`). Ссылку берёт
        единственный ответчик `hooks.remote_default_ref()` — второй реализации выбора remote-ref в слое
        не заводится; git зовётся отложенным импортом и best-effort, как уже принято в этом модуле.
        """
        from ..core import hooks

        out: dict = {
            "sha": None,
            "ref": None,
            "lag_commits": None,
            "lag": tr("coord.service.tree_ground.1", "неизвестно"),
        }
        try:
            out["sha"] = hooks.git("rev-parse", "--short", "HEAD", check=False).strip() or None
            ref = hooks.remote_default_ref()
            out["ref"] = ref
            if not ref:
                out["lag"] = tr(
                    "coord.service.tree_ground.2",
                    "неизвестно: ссылки <remote>/<default> нет в этом чекауте (нужен fetch)",
                )
                return out
            raw = hooks.git("rev-list", "--count", f"HEAD..{ref}", check=False).strip()
        except (hooks.GitError, hooks.GitMissing):
            # Чтение состояния доступно и в средах без git, в том числе в CI.
            # В этом случае определить отставание невозможно.
            out["lag"] = tr("coord.service.tree_ground.3", "неизвестно: git недоступен в этом окружении")
            return out
        if not raw.isdigit():
            out["lag"] = tr(
                "coord.service.tree_ground.4",
                "неизвестно: объекта {ref} нет в репозитории (shallow-клон? ветка не скачана?)",
                ref=ref,
            )
            return out
        out["lag_commits"] = int(raw)
        out["lag"] = (
            tr(
                "coord.service.tree_ground.5",
                "{raw} коммитов позади {ref} — ПРЕДУПРЕЖДЕНИЕ: модель собрана из файлов этого дерева, и отметки, "
                "смерженные после него, ответу не видны",
                raw=raw,
                ref=ref,
            )
            if int(raw)
            else tr("coord.service.tree_ground.6", "дерево не отстало от {ref}", ref=ref)
        )
        return out

    def ready(
        self,
        spec_class: str | None = None,
        spec_id: str | None = None,
        limit: int = 10,
        mode: str | None = None,
        explain: bool = True,
        explain_limit: int = 50,
    ) -> dict:
        if not self._has_root():
            return {
                "error": tr(
                    "coord.service.ready.1",
                    "SDD-корень не найден (SDD_ROOT) — ready() считает кандидатов из файлов SDD",
                )
            }
        if mode and mode not in FOOTPRINT_MODES:
            from .store import ClientError

            raise ClientError(
                tr(
                    "coord.service.ready.2",
                    "footprint '{mode}' не из {value2}",
                    mode=mode,
                    value2="|".join(FOOTPRINT_MODES),
                )
            )
        mode = mode or footprint_mode()
        model, leases, pending, completed_by = self._snapshot()
        cands, found, mine = compute_ready(
            model, leases, self.holder, spec_class, spec_id, limit, pending, mode, explain, None
        )
        # Обрезка живёт ЗДЕСЬ, рядом с докладом о ней: список, срезанный молча, выглядит полным —
        # исключений может оказаться больше окна `explain_limit` (по умолчанию 50), поэтому рядом с
        # обрезанным списком отдаётся `excluded_total`.
        excluded = found[: max(0, int(explain_limit))]
        ground = self.tree_ground()
        self._trace_exclusions(excluded)  # ТОЛЬКО локальная запись: `ready` — чтение, а чтения не пишут
        chain = compute_chain(model, leases, self.holder, completed_by, mode, limit, spec_class, spec_id)
        out = {
            "holder": self.holder,
            "project": self.project,
            "footprint_mode": mode,
            "active_leases": len(leases),
            "completed_pending": sorted(pending),
            "candidates": cands,
            "chain_ready": chain,
            "excluded": excluded,
            "excluded_total": len(found),
            "held_by_me": mine,
            "tree": ground,
        }
        if explain and not cands and not chain:
            # Оговорка про пустоту появляется ТОЛЬКО когда брать нечего: поле, которое
            # приходит всегда, отучает его читать.
            out["why"] = self._why_empty(found, mine, pending, ground)
        if len(mine) > 1:
            out["warning"] = tr(
                "coord.service.ready.3",
                "вы держите {len} целей: протокол — одна активная задача на holder (claim → работа → release), "
                "остальные освободите (abandoned)",
                len=len(mine),
            )
        return out

    @staticmethod
    def _why_empty(found: list[dict], mine: list[dict], pending: set[str], ground: dict) -> str:
        """ЧТО именно пусто — числами: «кандидатов нет» без них неотличимо от «нечего
        сказать». Оговорка описывает состояние, а не доказанный случай: на отставшем дереве пустота
        может быть свойством этого чекаута, а не проекта (см. отставание дерева ниже)."""
        from collections import Counter

        why = tr("coord.service._why_empty.1", "кандидатов нет; исключено {len}", len=len(found))
        if found:
            why += " (" + ", ".join(f"{r} {n}" for r, n in sorted(Counter(e["reason"] for e in found).items())) + ")"
        else:
            why += tr("coord.service._why_empty.2", " — открытых целей в модели нет вовсе")
        if mine:
            why += tr("coord.service._why_empty.3", "; своих целей под лизой {len}", len=len(mine))
        if pending:
            why += tr("coord.service._why_empty.4", "; ждут отметки [x] на default-ветке {len}", len=len(pending))
        if ground.get("lag_commits"):
            why += tr(
                "coord.service._why_empty.5",
                "; дерево отстало на {lag_commits} коммитов от {ref} — сделайте fetch и переспросите",
                lag_commits=ground["lag_commits"],
                ref=ground["ref"],
            )
        elif ground.get("lag_commits") is None:
            why += tr(
                "coord.service._why_empty.6",
                "; отставание дерева НЕИЗВЕСТНО, поэтому пустота может быть свойством этого чекаута",
            )
        return why

    def _trace_exclusions(self, excluded: list[dict]) -> None:
        """След исключений `ready`: причина исключения становится правилом.

        Запись идёт ЗДЕСЬ, на границе, а не внутри `compute_ready`: та функция чистая и закреплена
        конформансом, и запись в файл сделала бы её нечистой — тогда конформанс проверял бы расчёт
        вместе с побочным действием, а расчёт нужен и без следа.

        Одна строка на одно исключение в ОДНОМ вызове. Это сознательный выбор в пользу сырого
        журнала: повторные вызовы `ready` запишут то же исключение снова, и «сколько раз я был
        заблокирован» обязан считать ЧИТАТЕЛЬ по различным парам (цель, правило), а не писатель
        заранее. Писатель, схлопывающий повторы, терял бы данные, которых потом не вернуть; читатель,
        не схлопывающий их, печатает завышенное число, которое видно и правится.

        `sha` берётся ОДИН раз на вызов: при двух десятках исключений отдельный `git rev-parse` на
        каждое — двадцать процессов на один `ready`, и это бюджет времени команды, а не мелочь.
        """
        if not excluded:
            return
        from ..core import hooks, tracelog

        try:
            sha = hooks.git("rev-parse", "HEAD", check=False).strip() or None
        except Exception:
            sha = None  # git может не быть ВОВСЕ (CI-образ python:*-slim): `check=False` гасит код
            # возврата, но не отсутствие бинаря, а след не вправе ломать команду
        for ex in excluded:
            tracelog.write("exclusion", "coord ready", str(ex.get("reason") or ""), sha=sha)

    def drain_trace_outbox(self) -> int:
        """Слив локального следа в координацию.

        События публикуются ОТСЮДА, а не из пути отказа: синхронная публикация из отказа платила бы
        сетевым обращением (а при недоступной координации — ожиданием таймаута) на горячем пути команды,
        сверх бюджета времени команды. Здесь соединение УЖЕ открыто, поэтому путь отказа не платит
        сетью вовсе, а первичной записью остаётся локальная строка — событие координации её копия.

        Указатель «докуда слито» — свой файл в `.sdd/` (вне git). Его потеря или порча ведёт к
        ПОВТОРНОМУ сливу, а не к потере: `done` читается как 0, и всё публикуется заново. Дубликатов
        от этого не появляется — ключ идемпотентности `refusal:<holder>:<rule>:<sha>` тот же, что при
        первом сливе, и он работает на обоих.

        `graph_call` в координацию НЕ уходит: автопубликации на каждый
        вызов графа нет, знаменатель метрики берёт локальный след. Битая строка слив не останавливает —
        иначе один обрезанный JSON запер бы всю очередь.
        """
        if not sdd.coord_dsn():
            return 0
        try:
            from ..core import tracelog

            path = tracelog.path()
            if not path.exists():
                return 0
            lines = [ln for ln in path.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
            ptr = tracelog.trace_dir() / TRACE_POINTER_NAME  # каталог — у одного ответчика: под прогоном он временный
            try:
                done = int(ptr.read_text(encoding="utf-8").strip() or "0")
            except Exception:
                done = 0
            # схлопывание ПЕРЕД emit: хранилище и так гасит повтор по
            # ключу, но каждый повтор стоит обращения — исключений одного `ready` много, а различных
            # ключей мало, то есть лишние no-op вызовы. Схлопывание здесь ничего не теряет:
            # публикуется то же множество, что и без него.
            batch: dict[str, dict] = {}
            for ln in lines[done:]:
                try:
                    rec = json.loads(ln)
                except Exception:
                    continue
                if rec.get("kind") not in ("refusal", "exclusion"):
                    continue
                rule = str(rec.get("rule") or "")
                if not rule:
                    continue
                sha = str(rec.get("sha") or "")
                ts = str(rec.get("ts") or "")
                if not TRACE_TS_RE.match(ts):
                    continue  # строка без читаемого времени — битая; слив её пропускает, как и битый JSON
                key = f"refusal:{self.holder}:{rule}:{sha}"
                entry = batch.get(key)
                if entry is None:
                    # `ts` берётся у ПЕРВОЙ строки пары: она говорит, когда отказ случился впервые, и по
                    # ней восстанавливается происхождение. Последняя сказала бы лишь, когда повтор затих.
                    batch[key] = {
                        "rule": rule,
                        "sha": sha,
                        "ts": ts,
                        "count": 1,
                        "command": str(rec.get("command") or ""),
                    }
                else:
                    entry["count"] += 1  # иначе схлопывание занижало бы число отказов молча
            sent = 0
            for key, rec in batch.items():
                self.emit(
                    "refusal",
                    f"{REFUSAL_TARGET_PREFIX}{rec['rule']}",
                    {"command": rec["command"], "sha": rec["sha"], "ts": rec["ts"], "count": rec["count"]},
                    idempotency_key=key,
                )
                sent += 1
            ptr.parent.mkdir(parents=True, exist_ok=True)
            ptr.write_text(str(len(lines)), encoding="utf-8")
            return sent
        except Exception:
            return 0  # best-effort: локальная запись уже сделана, и сеть её не отменяет

    def status(self) -> dict:
        snap = self._snapshot() if self._has_root() else None
        s = self.store.stats(self.project)
        s.update(
            {
                "holder": self.holder,
                "holder_source": holder_source(),
                "session_file": str(SESSION_FILE),
                "root": str(sdd.ROOT),
                "contract": "0.12",
                "footprint_mode": footprint_mode(),
            }
        )
        if snap:
            model, leases, pending, completed_by = snap
            cands, excluded, mine = compute_ready(
                model, leases, self.holder, None, None, 1000, pending, footprint_mode(), True, 1000
            )
            chain = compute_chain(model, leases, self.holder, completed_by, footprint_mode(), 1000)
            chain_targets = {c["target"] for c in chain}  # в excluded они же лежат как deps_open — не дублировать
            blocked = [
                e
                for e in excluded
                if e["reason"] == "blocked_by"
                or (e["reason"] == "claimed" and e["blocked_by"][0]["holder"] != self.holder)
            ]
            # `status` — агрегат: разрыв он показывает ЧИСЛОМ, а не строками лиз.
            # Счётчик renew_stalled суммирует тот же признак, который list показывает по каждой аренде.
            s["renew_stalled"] = sum(1 for lease in leases if renew_gap(lease).get("renew_stalled"))
            s.update(
                {
                    "open_tasks": len(cands)
                    + len(chain)
                    + len([e for e in excluded if e["target"] not in chain_targets])
                    + len(mine),
                    "held_by_me": len(mine),
                    "chain_ready": len(chain),
                    "ready_now": len(cands) > 0 or len(chain) > 0,
                    "blocked_by_others": len(blocked),
                    "starved": not cands and not chain and len(blocked) > 0,
                    "completed_pending": len(pending),
                }
            )
        return s
