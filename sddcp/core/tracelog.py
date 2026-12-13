"""Локальный след отказов, исключений и вызовов графа.

Один писатель, много вызывающих. Вызывающий — это точка отказа проверки, поэтому модуль НИКОГДА не
поднимает исключение наружу и не меняет код возврата: если запись следа сломает хук, лекарство окажется
хуже болезни. Вся работа обёрнута, и неудача записи молчалива по построению — она не печатается как
причина отказа, иначе агент читал бы её вместо настоящей причины.

Координацию модуль не спрашивает ВОВСЕ: событие на каждый вызов он не публикует,
знаменатель метрики берёт локальный след. Запись, зависящая от сети в момент
отказа хука, была бы худшей из возможных зависимостей, и парная половина теста охраняет именно это.

Формат — JSON Lines, одна запись на строку, дописывается ОДНИМ `os.write` в режиме O_APPEND: две записи
из разных процессов не должны перемешаться. Буферизованный `f.write` такой гарантии не даёт,
поэтому здесь низкоуровневый дескриптор, а не текстовый файл.

Четыре поля — `command`, `rule`, `sha`, `holder` — обязательны; `ts` и `kind`
добавлены, потому что без них записи нечем ни упорядочить, ни разделить по видам. Когда обязательное
поле не определяется (git недоступен, имя агента не задано), пишется машинно-различимая заглушка
`unknown`, а не пустое значение и не пропуск поля: строка без поля — дефект, а потеря всей
записи хуже неполной.
"""

from __future__ import annotations

import json
import os
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from ..i18n import tr
from . import common as sdd

#: Список описывает виды записей. Неизвестный вид сохраняется наравне с перечисленными.
#: Читатель `sdd tracelog` группирует записи по фактически указанным видам.
KINDS = ("refusal", "exclusion", "graph_call")
TRACE_REL = Path(".sdd") / "trace.jsonl"
TRACE_DIR_ENV = "SDD_TRACE_DIR"
UNKNOWN = "unknown"


def trace_dir() -> Path:
    """ЕДИНСТВЕННЫЙ ответчик на вопрос «где лежит локальное состояние следа» — и для журнала записей,
    и для указателя слива (`trace-published` в `coord.service`).

    По умолчанию это `.sdd/` рабочего дерева. Переменная `SDD_TRACE_DIR` переопределяет
    каталог и существует ровно для одного случая: ПРОГОН не имеет права писать в настоящий след.
    Без переменной полный прогон unit дописывал бы в журнал чекаута строки отказов, рождённые
    самими тестами (например, `task evidence/evidence-flags-conflict`, `graph why`,
    `pre-commit/template-drift`, `pre-commit/validate-failed`), и слив опубликовал бы их в живую
    координацию как настоящие отказы. Такие строки несут настоящую голову, то есть ни проверкой
    формы sha, ни запросом «разрешается ли sha в коммит» их не отличить: единственный признак —
    время прогона, которого в ленте нет.

    Почему переменная, а не запрет «не писать под маркером прогона» (`SDD_TEST_UNIT_INNER`): запрет
    сломал бы тесты, которые след ПРОВЕРЯЮТ, то есть доказательство самой фичи. Переменную ставит
    раннер (`sddcp/tests.py`) на временный каталог, и мера успеха этим не про код, а про наблюдаемое:
    полный прогон оставляет журнал и указатель байт-в-байт, а рабочее дерево — без новых путей.
    """
    override = (os.environ.get(TRACE_DIR_ENV) or "").strip()
    # `resolve()` не косметика: ОТНОСИТЕЛЬНОЕ значение переменной разрешалось бы от CWD процесса, а у
    # раннера он разный — unit идёт своим процессом, подпроцессный набор запускается с `cwd=sdd.REPO`, —
    # и две половины одного прогона писали бы в разные файлы. Увидеть это было бы нечем: `write()`
    # глотает любую ошибку по построению. Ожидание названо: переменная — АБСОЛЮТНЫЙ путь, а
    # относительный приводится здесь, а не оставляется на удачу.
    return Path(override).resolve() if override else sdd.REPO / TRACE_REL.parent


def path() -> Path:
    """Файл следа. `.sdd/` уже игнорируется git и уже хранит локальное состояние."""
    return trace_dir() / TRACE_REL.name


def _head() -> str:
    """Коммит, на котором произошёл отказ. Своя обёртка, а не `hooks.git`: `hooks` зовёт этот модуль,
    и импорт в обратную сторону завёл бы цикл."""
    import subprocess

    out = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=str(sdd.REPO),
        timeout=10,
        check=False,
    )
    return out.stdout.strip() or UNKNOWN


def _holder() -> str:
    """Имя агента — у единственного ответчика (`coord.service.agent_name`, он читает `.sdd/agent`).
    Второй разбор того же файла здесь завёл бы вторую истину об идентичности.

    С параметром `migrate=False` писатель следа читает имя агента без его закрепления.
    Миграция `_migrate_if_unambiguous` запрашивает у git общий каталог и создаёт в нём файл.
    При записи отказа полагаться на корректный ответ git нельзя. Ошибочный путь может
    привести к созданию каталога на месте файла в рабочем дереве.
    Закрепление имени выполняют операции, которым разрешена запись настроек.
    """
    from ..coord.service import agent_name

    return agent_name(migrate=False) or UNKNOWN


@contextmanager
def _append_lock(target: Path):
    """Межпроцессная блокировка на время добавления одной строки в журнал.

    Каждая строка передаётся одним вызовом `os.write`. На Windows `_O_APPEND` может
    выполнять переход в конец файла и запись раздельно. Два процесса могут выбрать
    одинаковую позицию и затереть строки друг друга.

    Блокируем отдельный файл рядом с журналом. Это позволяет захватывать один и тот же
    диапазон независимо от текущей позиции в журнале, открытом с `O_APPEND`.
    На Windows используется `msvcrt.locking`, на POSIX — `fcntl.flock`.

    Если файл блокировки недоступен или `LK_LOCK` исчерпал время ожидания, запись
    всё равно выполняется. Без блокировки строки при конкуренции могут потеряться.
    Писатель не сообщает об этом отдельно, чтобы сбор следа не прерывал обработку отказа.
    """
    lock_path = target.with_name(target.name + ".lock")
    fd = held = None
    try:
        fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o644)
        try:
            import msvcrt

            msvcrt.locking(fd, msvcrt.LK_LOCK, 1)  # ждёт до 10 с, затем бросает — тогда пишем без замка
            held = "msvcrt"
        except ImportError:
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_EX)
            held = "fcntl"
    except Exception:
        held = None
    try:
        yield
    finally:
        try:
            if held == "msvcrt":
                import msvcrt

                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
            elif held == "fcntl":
                import fcntl

                fcntl.flock(fd, fcntl.LOCK_UN)
        except Exception:
            pass
        if fd is not None:
            try:
                os.close(fd)
            except Exception:
                pass


def write(kind: str, command: str, rule: str, sha: str | None = None, holder: str | None = None) -> None:
    """Дописать строку следа. Возвращает `None` ВСЕГДА и не поднимает исключений.

    `sha` и `holder` вызывающий может передать, если они у него уже есть (у хука — есть): лишний
    `git rev-parse` на каждый отказ стоит времени, которое входит в бюджет записи.
    """
    try:
        record = {
            "ts": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "kind": str(kind or UNKNOWN),
            "command": str(command or UNKNOWN),
            "rule": str(rule or UNKNOWN),
            "sha": str(sha or _head()),
            "holder": str(holder or _holder()),
        }
        line = (json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8")
        target = path()
        target.parent.mkdir(parents=True, exist_ok=True)
        flags = os.O_APPEND | os.O_CREAT | os.O_WRONLY | getattr(os, "O_BINARY", 0)
        with _append_lock(target):  # одного `O_APPEND` на Windows НЕ ХВАТАЕТ, см. `_append_lock`
            fd = os.open(target, flags, 0o644)
            try:
                os.write(fd, line)  # одна запись — один вызов: иначе строки двух процессов перемешаются
            finally:
                os.close(fd)
    except Exception:
        return  # молча по построению: см. докстринг модуля


def read(since: str | None = None, kind: str | None = None) -> tuple[list[dict], str]:
    """Записи следа с фильтрами, и ПРИЧИНА, если их нет.

    Пустой ответ без причины неотличим от «файла нет», «фильтр ничего не выбрал» и «инструмент не
    умеет читать» — поэтому причина возвращается рядом, а не выводится молчанием.

    Битая строка пропускается молча: журнал дописывается под отказом, то есть обрезанная последняя
    строка — нормальный исход падения, а не повод отказать в чтении всего файла.
    """
    p = path()
    if not p.exists():
        # Путь — ТОТ, который читался: под `SDD_TRACE_DIR` сообщение с путём по умолчанию
        # указывало бы на файл, которого никто не смотрел, а второй возврат этой же функции
        # печатает `{p}` правильно — расхождение внутри одной функции.
        return [], tr(
            "core.tracelog.read.1",
            "следа нет: {value1} не создан (ни одного отказа, исключения или вызова графа)",
            value1=p.as_posix(),
        )
    out: list[dict] = []
    for ln in p.read_text(encoding="utf-8", errors="replace").splitlines():
        if not ln.strip():
            continue
        try:
            rec = json.loads(ln)
        except Exception:
            continue
        if since and str(rec.get("ts") or "") < since:
            continue
        if kind and rec.get("kind") != kind:
            continue
        out.append(rec)
    if not out:
        what = (
            tr(
                "core.tracelog.read.2",
                " с фильтрами (since={value1}, kind={value2})",
                value1=since or "—",
                value2=kind or "—",
            )
            if (since or kind)
            else ""
        )
        return [], tr("core.tracelog.read.3", "записей{what} нет, а файл есть: {p}", what=what, p=p)
    return out, ""


def summary(records: list[dict]) -> dict:
    """Сводка по видам и правилам: ВСЕГО и РАЗЛИЧНЫХ пар (правило, sha).

    Две величины рядом, а не одна, потому что писатель — сырой журнал: повторные вызовы `ready`
    пишут то же исключение снова (так задумано, чтобы не терять данные в писателе). «Сколько раз
    я был заблокирован» отвечает РАЗЛИЧНЫХ, а «сколько наблюдений» — ВСЕГО, и разница между ними сама
    показывает, насколько часто повторялся опрос.
    """
    by_kind: dict[str, dict] = {}
    for rec in records:
        k = str(rec.get("kind") or UNKNOWN)
        rule = str(rec.get("rule") or UNKNOWN)
        slot = by_kind.setdefault(k, {"всего": 0, "правила": {}})
        slot["всего"] += 1
        r = slot["правила"].setdefault(rule, {"всего": 0, "различных": set()})
        r["всего"] += 1
        r["различных"].add((rule, str(rec.get("sha") or "")))
    for slot in by_kind.values():
        for r in slot["правила"].values():
            r["различных"] = len(r["различных"])
    return {"записей": len(records), "виды": by_kind}


def run(args) -> int:
    sdd.setup_stdout()
    records, why = read(getattr(args, "since", None) or None, getattr(args, "kind", None) or None)
    data = summary(records)
    if getattr(args, "json", False):
        print(json.dumps({**data, "reason": why}, ensure_ascii=False, indent=2))
        return 0
    if why:
        print(why)  # причина, а не пустая таблица: см. докстринг read()
        return 0
    print(tr("core.tracelog.run.1", "след: {path}  записей {value2}", path=path(), value2=data["записей"]))
    for k in sorted(data["виды"]):
        slot = data["виды"][k]
        print(f"  {k}: {slot['всего']}")
        for rule in sorted(slot["правила"], key=lambda r: -slot["правила"][r]["всего"]):
            r = slot["правила"][rule]
            tail = (
                tr("core.tracelog.run.9", " (различных {value1})", value1=r["различных"])
                if r["различных"] != r["всего"]
                else ""
            )
            print(f"      {rule}: {r['всего']}{tail}")
    return 0


def register(sub) -> None:
    p = sub.add_parser(
        "tracelog",
        help=tr(
            "core.tracelog.register.1",
            "локальный след отказов, исключений и вызовов графа: сводка по видам и правилам",
        ),
    )
    p.add_argument(
        "--since",
        default="",
        help=tr("core.tracelog.register.2", "записи не раньше даты/времени ISO (например 2026-10-09)"),
    )
    p.add_argument(
        "--kind", default="", choices=["", *KINDS], help=tr("core.tracelog.register.3", "только один вид записей")
    )
    p.add_argument("--json", action="store_true", help=tr("core.tracelog.register.4", "то же объектом"))
    p.set_defaults(func=run)
