"""`sdd test unit|conformance|e2e|ci-local` — проверки платформы.

unit — stdlib unittest по `tests/unit` (без БД/docker); conformance — контракт на живой Postgres;
e2e — сценарий двух агентов (bash); ci-local — джобы `.gitlab-ci.yml` в контейнере Linux (docker).
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

from . import testrun
from .core import common as sdd
from .i18n import languages, tr

# Переменные живого контура: unit и `sdd test unit` их не видят — иначе тест, открывающий координацию по DSN
# машины, ходил бы в живой контур, а набор при этом оставался зелёным.
LIVE_ENV_NAMES = ("SDD_COORD_DSN", "SDD_CONFORMANCE_DSN", "COORD_PASSWORD")
LIVE_ENV_PREFIXES = ("FALKOR_",)


def strip_live_env(env):
    """Снять переменные контура из `env` на месте; вернуть тот же объект (os.environ, dict или mock)."""
    for name in [k for k in env if k in LIVE_ENV_NAMES or k.startswith(LIVE_ENV_PREFIXES)]:
        env.pop(name, None)
    return env


# --- отчёт прогона по тестам ------------------------------------------------------------------------
REPORT_NAME = "test-report.json"

# Ключ отчёта — `<путь-к-файлу>::<имя-теста>`: условие DoD называет файл и имя и КЛАССА не знает.
# Поэтому одно имя из разных классов (в основном унаследованные методы) сливается по ХУДШЕМУ исходу —
# «тест проходит везде, где исполняется». «Последний записанный» отдавал бы ответ на откуп порядку.
_STATUS_RANK = {"passed": 0, "skipped": 1, "failed": 2, "error": 3}


def _dotted_to_path(dotted: str) -> str | None:
    """`tests.unit.test_x.Probe.test_ok` → `tests/unit/test_x.py`: самый длинный префикс, который есть файлом.
    Гадать, где кончается модуль и начинается класс, нельзя — вложенные классы ломают счёт сегментов."""
    parts = dotted.split(".")
    # Диапазон включает ПОЛНУЮ длину: у обычного теста (`модуль.Класс.имя`) файл — это префикс, но у
    # модульного сбоя id и ЕСТЬ модуль, то есть файл. Без полной длины `_FailedTest` не опознаётся, и
    # причина «модуль не импортировался» до читателя не доходит.
    for n in range(len(parts), 0, -1):
        rel = "/".join(parts[:n]) + ".py"
        if (sdd.REPO / rel).exists():
            return rel
    return None


def dirty_outside_spec_dirs() -> list:
    """Изменённые пути рабочего дерева ВНЕ `SDD/` и `.sdd/` — то, что прогон сам себе менять не может.

    Отчёт привязан к голове, снятой ДО прогона. Если дерево грязное, код на диске не равен этой голове,
    и отчёт свидетельствовал бы о ревизии, которой никто не исполнял. Каталоги спек и `.sdd/` исключены:
    сам отчёт и отметки лежат там, и требовать их чистоты значило бы запретить повторный штамп."""
    from .core import hooks

    try:
        out = hooks.git("status", "--porcelain", check=False, cwd=str(sdd.REPO))
    except Exception:
        return []
    bad = []
    for line in (out or "").splitlines():
        rel = line[3:].strip().strip('"')
        if not rel or rel.startswith("SDD/") or rel.startswith(".sdd/"):
            continue
        bad.append(rel)
    return bad


def _refuse_before_run(spec_id: str) -> str:
    """Причина отказать ДО прогона — или пустая строка. Всё, что известно сразу, спрашивается сразу."""
    d = sdd.SPECS_DIR / spec_id
    if not d.is_dir():
        return tr("tests._refuse_before_run.1", "спеки {spec_id} нет: {d}", spec_id=spec_id, d=d)
    if not wanted_by_spec(d):
        return tr(
            "tests._refuse_before_run.2",
            "у спеки {spec_id} нет условий passed: — отчёт не из чего составить",
            spec_id=spec_id,
        )
    dirty = dirty_outside_spec_dirs()
    if dirty:
        return tr(
            "tests._refuse_before_run.3",
            "рабочее дерево не чистое вне SDD/ — отчёт привязан к голове, снятой ДО прогона, а код на диске ей не "
            "равен: {value1}",
            value1=", ".join(dirty[:5]),
        ) + (tr("tests._refuse_before_run.4", " и ещё {value1}", value1=len(dirty) - 5) if len(dirty) > 5 else "")
    return ""


_FAILED_TEST_PREFIX = "unittest.loader._FailedTest."


def module_errors(statuses: dict) -> list:
    """Модули, которые НЕ импортировались. `unittest` отдаёт такой сбой `_FailedTest`ом с id САМОГО
    модуля — без класса и имени теста, — поэтому названные в спеке тесты этого модуля в составе не
    появляются вовсе. Без отдельной причины отказ звучал бы «в прогоне нет N названных тестов», и
    читатель пошёл бы искать их в спеке вместо того, чтобы чинить импорт."""
    out = []
    for tid, status in (statuses or {}).items():
        if status != "error":
            continue
        # НАСТОЯЩИЙ id сбоя импорта — `unittest.loader._FailedTest.<модуль>`, а не голый `<модуль>`:
        # проверка, ждущая голое имя, на живом прогоне не срабатывает ни разу, и тест, подающий
        # синтетический id без префикса, подтверждал бы несуществующее.
        name = tid.split(_FAILED_TEST_PREFIX, 1)[1] if _FAILED_TEST_PREFIX in tid else tid
        rel = _dotted_to_path(name)
        if rel and rel[:-3].replace("/", ".") == name:
            out.append(rel)
    return sorted(out)


def _read_statuses(path: str):
    """({id: исход}, причина-отказа | ""). Fail-closed: сомнение — это отказ, а не пустой отчёт.

    Проверяется ПОЛНОТА: раннер пишет состав ДО прогона и переписывает файл с `complete` в конце.
    Убитый посреди прогона ребёнок оставляет `complete: false` — и это обязано читаться как «прогон не
    завершён», а не как «названных тестов в прогоне не было»: вторая причина отправила бы чинить тесты
    вместо того, чтобы перезапустить прогон."""
    import json

    if not os.path.exists(path):
        return {}, (
            tr(
                "tests._read_statuses.1",
                "дочерний раннер не оставил файла исходов — прогон не дошёл до конца (снят по сигналу?); отчёт по такому "
                "прогону недостоверен",
            )
        )
    try:
        body = json.loads(Path(path).read_text(encoding="utf-8") or "")
    except Exception as exc:
        return {}, tr(
            "tests._read_statuses.2",
            "файл исходов не читается ({value1}) — прогон недостоверен",
            value1=type(exc).__name__,
        )
    if not isinstance(body, dict) or not body.get("complete"):
        return {}, tr(
            "tests._read_statuses.3", "прогон не завершён: раннер не дописал исходы (процесс снят посреди прогона)"
        )
    statuses = body.get("statuses") or {}
    lost = [i for i in (body.get("ids") or []) if i not in statuses]
    if lost:
        return {}, (
            tr(
                "tests._read_statuses.4",
                "у {len} собранных тестов нет исхода (первый — {value2}) — прогон недостоверен",
                len=len(lost),
                value2=lost[0],
            )
        )
    return statuses, ""


def _tree_writes(path: str) -> list[tuple[str, str]]:
    """Записи в дерево проекта, отказанные стражем ребёнка (тест → путь); нет файла или поля — пусто."""
    try:
        body = json.loads(Path(path).read_text(encoding="utf-8") or "{}")
    except (OSError, ValueError):
        return []
    writes = body.get("tree_writes") if isinstance(body, dict) else None
    return [(w[0], w[1]) for w in writes or [] if isinstance(w, list) and len(w) == 2]


def tree_state(repo: Path) -> tuple[dict | None, str]:
    """Состояние рабочего дерева для сравнения до и после прогона: `git status --porcelain -uall` и sha256
    содержимого каждого грязного пути — файл, грязный ещё до прогона, переписанный набором, статуса не меняет.
    (None, причина) — дерево не под git или git не ответил."""
    import hashlib

    try:
        top = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=str(repo),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=60,
        )
        if top.returncode != 0:
            return None, ((top.stderr or "").strip().splitlines() or [f"git rev-parse rc {top.returncode}"])[0][:200]
        st = subprocess.run(
            ["git", "status", "--porcelain", "-uall", "-z"], cwd=str(repo), capture_output=True, timeout=120
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return None, tr("tests.tree_state.1", "git не запустился ({value1}: {exc})", value1=type(exc).__name__, exc=exc)
    if st.returncode != 0:
        return None, f"git status rc {st.returncode}: {st.stderr.decode('utf-8', 'replace').strip()[:200]}"
    base = Path(top.stdout.strip())
    entries: dict[str, str] = {}
    parts = st.stdout.decode("utf-8", "replace").split("\0")
    i = 0
    while i < len(parts):
        record = parts[i]
        i += 1
        if len(record) < 4:
            continue
        entries[record[3:]] = record[:2]
        if record[0] in "RC":  # переименование и копия: следом идёт исходный путь
            i += 1
    digests = {rel: hashlib.sha256((base / rel).read_bytes()).hexdigest() for rel in entries if (base / rel).is_file()}
    return {"status": entries, "sha256": digests}, ""


def tree_changes(before: dict, after: dict) -> list[str]:
    """Пути, которые прогон изменил: новый или пропавший статус, другой статус или другое содержимое. Кэш байткода
    (`__pycache__`) — разрешённая часть, как у стража ребёнка: интерпретатор пишет его сам, и это не запись теста."""
    out = []
    for rel in sorted(set(before["status"]) | set(after["status"])):
        if any(part in testrun.GUARD_ALLOWED_PARTS for part in rel.split("/")):
            continue
        was, now = before["status"].get(rel), after["status"].get(rel)
        if was != now:
            status = (now or "").strip() or tr("tests.tree_changes.clean", "чист")
            out.append(
                f"{status}  {rel}"
                + (
                    tr(
                        "tests.tree_changes.2",
                        "  (до прогона: {value1})",
                        value1=was.strip(),
                    )
                    if was
                    else ""
                )
            )
        elif before["sha256"].get(rel) != after["sha256"].get(rel):
            out.append(
                tr(
                    "tests.tree_changes.3",
                    "{value1}  {rel}  (изменён ещё до прогона, и прогон переписал содержимое)",
                    value1=now.strip(),
                    rel=rel,
                )
            )
    return out


def tree_verdict(repo: Path, before: dict | None, skipped: str, refused: list[tuple[str, str]]) -> bool:
    """Печатает вердикт «прогон не меняет дерево»; True — дерево изменено. Записи, отказанные стражем ребёнка,
    не случились; изменения по `status` сделал процесс ВНЕ набора (дочерний процесс теста)."""
    if before is None:
        print(
            tr(
                "tests.tree_verdict.1",
                "дерево проекта не под git ({skipped}) — сравнение дерева до и после прогона пропущено; запрет записи в "
                "дерево в процессе набора действует",
                skipped=skipped,
            ),
            flush=True,
        )
        return False
    after, why = tree_state(repo)
    if after is None:
        print(
            tr(
                "tests.tree_verdict.2",
                "состояние дерева после прогона не прочитано ({why}) — сравнение пропущено",
                why=why,
            ),
            flush=True,
        )
        return False
    changes = tree_changes(before, after)
    if not changes:
        return False
    print(
        tr(
            "tests.tree_verdict.3",
            "[ERROR] прогон набора изменил рабочее дерево проекта ({len}), а `sdd test unit` его не меняет:",
            len=len(changes),
        ),
        flush=True,
    )
    for line in changes:
        print("  " + line, flush=True)
    where = (
        tr(
            "tests.tree_verdict.4",
            "в процессе набора записи отказаны (",
        )
        + ", ".join(t for t, _ in refused[:3])
        + tr(
            "tests.tree_verdict.5",
            "), значит эти — ",
        )
        if refused
        else ""
    )
    print(
        tr(
            "tests.tree_verdict.6",
            "  {where}писатель вне процесса набора: дочерний процесс теста — или правки самого дерева за время прогона "
            "(редактор, коммит), и тогда прогон надо повторить, не трогая дерево. Запись теста: вернуть файл — `git "
            "checkout -- <путь>` (новый — удалить), найти тест — прогон модулей по одному с `--pattern`",
            where=where,
        ),
        flush=True,
    )
    return True


def zero_tests_message(pattern: str) -> str:
    """Отказ при нуле собранных тестов — одной строкой, с маской и каталогом.
    Маска — маска ФАЙЛОВ: `--pattern test_x` без `.py` не выбирает ничего; без `--pattern` действует умолчание,
    и оно названо умолчанием, чтобы читатель не искал флаг, которого не давал."""
    mask = pattern or "test_*.py"
    note = "" if pattern else tr("tests.zero_tests_message.1", " (умолчание — без --pattern)")
    return tr(
        "tests.zero_tests_message.2",
        "маска `{mask}` не выбрала ни одного файла в `tests/unit`{note} — тестов 0: прогон не зелёный, отчёт не "
        "пишется",
        mask=mask,
        note=note,
    )


def keys_from_ids(statuses: dict) -> dict:
    """{`test.id()`: исход} от дочернего раннера → {`<путь>::<имя>`: исход}, худший при совпадении ключа.

    Исходы приходят ОТ UNITTEST (`sddcp/testrun.py`), а не из текста его вывода: по тексту тест,
    НАПЕЧАТАВШИЙ `ok` и затем упавший, попал бы в отчёт как `passed`. Печать теста статус изобразить не
    может — `print("ok")` не вызывает `addSuccess`."""
    out: dict[str, str] = {}
    for tid, status in (statuses or {}).items():
        rel = _dotted_to_path(tid)
        if not rel:
            continue
        key = rel + "::" + tid.rsplit(".", 1)[1]
        old = out.get(key)
        if old is None or _STATUS_RANK.get(status, 0) > _STATUS_RANK.get(old, 0):
            out[key] = status
    return out


def wanted_by_spec(spec_dir) -> set:
    """Тесты, названные условиями `passed:` ЭТОЙ спеки — размер отчёта есть свойство спеки, а не набора."""
    keys = set()
    for item in sdd.parse_dod(spec_dir):
        c = item.get("condition") or {}
        if c.get("type") == "passed":
            parsed = sdd.parse_passed_arg(c.get("arg") or "")
            if parsed:
                keys.add(parsed[0] + "::" + parsed[1])
    return keys


def write_report(spec_id: str, results: dict, sha: str):
    """Отчёт ОДНОЙ названной спеки. Возвращает (путь | None, список отсутствующих ключей).

    Отчёт пишется ТОЛЬКО по явному `--report <spec-id>` и ТОЛЬКО если ВСЕ названные спекой тесты были в
    ЭТОМ прогоне. Без флага прогон не трогает отслеживаемых файлов вовсе, и это строже, чем «не затирать
    чужое»: запись отчёта как побочное действие любого прогона перештамповала бы его на текущий HEAD и
    оставила дерево грязным, а `sdd integrate`/`post-merge`/`sync` на грязном дереве отказывают. Отчёт —
    акт автора спеки, а не побочное действие прогона."""
    d = sdd.SPECS_DIR / spec_id
    if not d.is_dir():
        return None, [tr("tests.write_report.1", "спеки {spec_id} нет: {d}", spec_id=spec_id, d=d)]
    keys = wanted_by_spec(d)
    if not keys:
        return None, [
            tr(
                "tests.write_report.2",
                "у спеки {spec_id} нет условий passed: — отчёт не из чего составить",
                spec_id=spec_id,
            )
        ]
    missing = sorted(k for k in keys if k not in results)
    if missing:
        return None, missing
    body = {"sha": sha, "tests": {k: results[k] for k in sorted(keys)}}
    path = d / REPORT_NAME
    # Через общий write_text: всегда LF и UTF-8. Прямой `path.write_text` писал бы на Windows CRLF в
    # обход соглашения — `.gitattributes eol=lf` это скрывает, но в проекте его может и не быть.
    sdd.write_text(path, json.dumps(body, ensure_ascii=False, indent=2) + chr(10))
    return path, []


INNER_MARKER = "SDD_TEST_UNIT_INNER"

# Корень прогона: ОДНА точка для всех временных каталогов ребёнка — каждый `mkdtemp` фикстур и помощники тестов
# садятся сюда, а не в `%TEMP%` машины по каталогу на тест. Три имени нужны поимённо: `tempfile` смотрит
# TMPDIR, TEMP, TMP по порядку, на Windows решает обычно TEMP. Каталог обязан СУЩЕСТВОВАТЬ до запуска:
# несуществующего кандидата `tempfile` молча пропускает и уходит в temp машины.
RUN_ROOT_PREFIX = "sdd-run-"
CHILD_TMP_NAME = "tmp"
TEMP_ENV_NAMES = ("TMPDIR", "TEMP", "TMP")


def make_run_root():
    """(корень прогона, temp ребёнка внутри него, "") — или (None, None, «путь — причина»), если не создался.

    Отказ, а не прогон с чужим temp: с чужим temp фикстуры легли бы в `%TEMP%` машины — ровно та утечка,
    которую эта точка закрывает."""
    import tempfile

    try:
        root = tempfile.mkdtemp(prefix=RUN_ROOT_PREFIX)
    except OSError as exc:
        return None, None, f"{exc.filename or tempfile.gettempdir()} — {exc.strerror or exc}"
    child = os.path.join(root, CHILD_TMP_NAME)
    try:
        os.mkdir(child)
    except OSError as exc:
        remove_tree(root)  # полкорня без temp ребёнка — та же утечка, только своя
        return None, None, f"{child} — {exc.strerror or exc}"
    return root, child, ""


def remove_tree(path: str) -> str:
    """Снять каталог целиком, сбросив бит только-чтения; вернуть "" или «путь: причина».

    `shutil.rmtree(path, ignore_errors=True)` каталог с объектами git НЕ снимает: у них стоит бит только-чтения,
    `ignore_errors` его не сбрасывает, а ошибку глотает — каталог с `git init` и коммитом остаётся с частью
    записей внутри.
    Обработчик снимает бит с записи и с её родителя — Windows держит запрет на ФАЙЛЕ, POSIX на КАТАЛОГЕ — и
    повторяет ту же операцию; повторный отказ уходит наружу причиной: молчание неотличимо от «уборка не нужна».
    За свой корень обработчик не выходит: родителя САМОГО корня он не трогает.

    Причина называет ВИНОВНИКА — первую запись, которую не удалось снять и повтором, — а не последний отказ.
    На Linux с fd-вариантом `rmtree` (3.12+) исключение, переброшенное из обработчика после отказа `unlink`,
    ловится уровнем выше как отказ `scandir` каталога, повтор `scandir` удаётся, и наружу выходит лишь
    финальный `rmdir: Directory not empty` — путь каталога вместо занятого файла. Поэтому первый отказ
    запоминается здесь, а не читается из исключения `rmtree`."""
    inside = os.path.join(os.path.abspath(path), "")
    first: list[tuple[str, str]] = []  # (путь, причина) первой записи, не снятой и повтором

    def retry_writable(func, failed, _exc):
        parent = os.path.dirname(failed)
        for p in ([parent] if os.path.abspath(parent).startswith(inside) else []) + [failed]:
            try:
                st = os.stat(p)
                os.chmod(p, st.st_mode | (stat.S_IRWXU if stat.S_ISDIR(st.st_mode) else stat.S_IWUSR))
            except OSError:
                pass
        try:
            got = func(failed)
        except OSError as again:
            if not first:
                first.append((failed, again.strerror or str(again)))
            raise
        if hasattr(got, "close"):  # повтор `scandir` отдаёт итератор — не оставлять его открытым
            got.close()

    # `onexc` появился в 3.12, там же `onerror` объявлен устаревшим; минимум платформы — Python 3.11+, отсюда выбор по версии.
    handler = {"onexc": retry_writable} if sys.version_info >= (3, 12) else {"onerror": retry_writable}
    try:
        shutil.rmtree(path, **handler)
    except OSError as exc:
        where, why = first[0] if first else (exc.filename or path, exc.strerror or str(exc))
        return f"{where}: {why}"
    return ""


def run_suite(cmd, *, env, cwd):
    """Выполнить прогон: вывод идёт и наружу построчно, и в список для разбора. Вернуть (rc, строки).

    ЕДИНСТВЕННЫЙ шов исполнения прогона: и сбор отчёта, и тесты, подменяющие прогон, ходят только сюда.
    Двойники патчат ИМЕННО его: подмена уровнем ниже (`subprocess.call`, `Popen`) ловит не всякий вызов, и
    прогон, запущенный из теста мимо подмены, гонял бы весь набор рекурсивно."""
    if os.environ.get(INNER_MARKER):
        # Прогон изнутри прогона гонял бы весь набор рекурсивно, пока его не снимут по таймауту. Страж
        # стоит ЗДЕСЬ, у порождения процесса, а не в `_run`: тест с подменённым швом сюда не заходит.
        print(
            tr(
                "tests.run_suite.1",
                "вложенный `sdd test unit`: прогон уже идёт в процессе-предке. В тесте подменяйте sddcp.tests.run_suite, "
                "а не запускайте набор заново",
            ),
            flush=True,
        )
        return 2, []
    lines = []
    proc = subprocess.Popen(
        cmd,
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
    )
    try:
        for line in proc.stdout:
            line = line.rstrip(chr(10))
            lines.append(line)
            print(line, flush=True)  # flush построчно: без него «идёт» и «повисло» в логе одинаковы
    except BaseException:
        # Ctrl-C, BrokenPipe, сбой кодировки: без этого ребёнок остаётся жить и продолжает
        # гонять набор, а родитель уже ушёл, — прогон-сирота, которого видно только в списке процессов.
        proc.kill()
        proc.wait()
        raise
    return proc.wait(), lines


def run(args) -> int:
    """Прогон под heartbeat: живые лизы task:/spec: holder'а продлеваются, пока идёт прогон.
    Heartbeat — в этом (родительском) процессе со своим соединением; дочерний `unit` окружения контура не получает.
    Без пакета координации — прогон как есть."""
    try:
        from .coord.cli import run_under_heartbeat
    except ImportError:
        return _run(args)
    return run_under_heartbeat(lambda: _run(args), mode="test")


def _run(args) -> int:
    if args.suite == "conformance":
        # Свой псевдоним: `import tempfile` где-либо в этой функции сделал бы имя `tempfile` локальным для
        # ВСЕЙ функции, и обращение к нему до импорта дало бы UnboundLocalError.
        import tempfile as tempmod

        from .coord.conformance import run as conformance
        from .core.tracelog import TRACE_DIR_ENV

        # Тот же запрет, что и у unit: конформанс идёт В ЭТОМ процессе и доходит до исключений `ready`,
        # то есть без переменной писал бы в настоящий след чекаута.
        with tempmod.TemporaryDirectory(prefix="sdd-conf-trace-") as tmp:
            prev = os.environ.get(TRACE_DIR_ENV)
            os.environ[TRACE_DIR_ENV] = tmp
            try:
                return conformance()
            finally:
                if prev is None:
                    os.environ.pop(TRACE_DIR_ENV, None)
                else:
                    os.environ[TRACE_DIR_ENV] = prev
    if args.suite == "unit":
        tests = sdd.REPO / "tests" / "unit"
        # Раннер встречают два дерева: клон опубликованной платформы (набор в поставку не входит) и созданный
        # проект (тесты — его собственные, их ещё нет). Ответ верен для обоих: чего нет и как сделать, чтобы было.
        if not tests.is_dir():
            print(
                tr(
                    "tests._run.1",
                    "юнит-тесты не найдены: каталога {tests} нет — свои тесты кладутся в tests/unit/ (файлы test_*.py и "
                    "пустой __init__.py)",
                    tests=tests,
                )
            )
            return 2
        # Тот же признак, по которому `unittest` отказывает стартовому каталогу не в корне: без `__init__.py` он
        # не пакет, и сбор падает трассировкой. Проверка — до прогона, файл создаёт человек: прогон дерево не пишет.
        if not (tests / "__init__.py").is_file():
            print(
                tr(
                    "tests._run.2",
                    "юнит-тесты не собраны: {tests} не пакет Python — создайте в нём пустой __init__.py",
                    tests=tests,
                )
            )
            return 2
        # Прогон идёт через СВОЙ раннер (`sddcp/testrun.py`): исходы сообщает unittest, а не текст его
        # вывода. Стриминг сохраняется — раннер печатает с verbosity=2.
        cmd = [
            sys.executable,
            "-m",
            "sddcp.testrun",
            str(tests),
            str(sdd.REPO),
            args.pattern or "test_*.py",
            languages().display,
        ]
        env = strip_live_env(dict(os.environ))
        # Язык отчёта передан аргументом. Окружение тестов не должно зависеть от личности запускающего.
        env.pop("SDD_LANG", None)
        env[INNER_MARKER] = "1"
        # Дочерний процесс пишет в ПАЙП, а не в консоль: на Windows он берёт кодировку страницы (cp1251),
        # и шов, читающий utf-8, получал бы U+FFFD вместо букв. Тот же приём — у эмулятора CI и сценария e2e.
        env.setdefault("PYTHONIOENCODING", "utf-8")
        spec_id = (getattr(args, "report", "") or "").strip()
        sha_at_start = ""
        if spec_id:
            # ВСЁ, что известно сразу, спрашивается ДО прогона: отказ в конце прогона по причине, видной
            # на первой секунде, выбрасывает весь прогон.
            why = _refuse_before_run(spec_id)
            if why:
                print("--report: " + why)
                return 2
            # Голова — тоже ДО: коммит за время прогона приписал бы отчёту sha ревизии, на которой не
            # исполнилась ни одна строка.
            from .core.taskcmd import head_sha

            sha_at_start = head_sha() or ""
            if not sha_at_start:
                print(
                    tr(
                        "tests._run.3",
                        "--report: HEAD не прочитан — отчёту не к чему привязаться; отчёт без sha не засчитывается ни "
                        "одним условием",
                    )
                )
                return 2
        # Файл исходов — во ВРЕМЕННОМ каталоге, вне рабочего дерева, и снимается в finally: прогон не
        # имеет права пачкать дерево (иначе integrate/post-merge/sync откажут). Канал именно файл, а не
        # stdout: stdout — ровно то, что тест загрязняет, и через него статус изобразил бы кто угодно.
        # Тот же корень — temp ребёнка: каждый `mkdtemp` фикстур садится внутрь и снимается вместе с
        # корнем. Корень не создался — отказ путём и причиной одной строкой, прогон с чужим temp не начинается.
        tmpdir, child_tmp, not_made = make_run_root()
        if not_made:
            print(
                tr("tests._run.4", "корень прогона не создан: ")
                + not_made
                + tr("tests._run.5", " — прогон с чужим temp не начат"),
                flush=True,
            )
            return 2
        for name in TEMP_ENV_NAMES:
            env[name] = child_tmp
        status_path = os.path.join(tmpdir, "statuses.json")
        env[testrun.STATUS_ENV] = status_path
        # След — во ВРЕМЕННЫЙ каталог: прогон не имеет права дописывать в настоящий `.sdd/trace.jsonl`,
        # иначе отказы, которые набор вызывает нарочно, попали бы в след с настоящей головой, и слив
        # опубликовал бы их в живую координацию как настоящие отказы.
        from .core.tracelog import TRACE_DIR_ENV

        env[TRACE_DIR_ENV] = os.path.join(tmpdir, "trace")
        # Прогон набора не меняет рабочее дерево: ребёнок отказывает тестам в записи в дерево (страж в
        # `testrun`), а здесь дерево сверяется до и после — так видна и запись дочернего процесса теста.
        env[testrun.TREE_GUARD_ENV] = "1"
        tree_before, tree_skipped = tree_state(sdd.REPO)
        refused: list[tuple[str, str]] = []
        try:
            rc, lines = run_suite(cmd, env=env, cwd=str(sdd.REPO))
            statuses, why = _read_statuses(status_path)
            refused = _tree_writes(status_path)
        finally:
            # И на красном прогоне, и при исключении (`terminate` и гибель процесса finally не покрывает).
            # Неудача снятия НАЗВАНА путём и причиной: `ignore_errors=True` глотал бы её по построению, и
            # корень, полный каталогов ребёнка, уцелел бы молча. Код прогона остаётся кодом тестов:
            # уцелевший корень — не красный тест, а названная строка.
            not_removed = remove_tree(tmpdir)
            if not_removed:
                print(tr("tests._run.6", "корень прогона не снят: ") + not_removed, flush=True)
        tree_changed = tree_verdict(sdd.REPO, tree_before, tree_skipped, refused)
        if tree_changed and rc == 0:
            rc = 1
        if rc == testrun.NO_TESTS_RC:
            # Ноль собранных — отказ ДО блока отчёта: иначе `Ran 0 tests`, rc 0 закрывал бы условие
            # `passed:` прогоном, в котором не исполнилось ничего.
            print(zero_tests_message(args.pattern), flush=True)
            return rc
        # Нулевой код ребёнка не доказывает завершение. Тест мог также поймать PermissionError
        # и оставить passed при отказе записи в дерево. Оба прогона недостоверны и без --report.
        if why or refused:
            reason = why or tr("tests._run.7", "запись в дерево проекта отказана")
            if spec_id:
                print(tr("tests._run.8", "отчёт НЕ записан: ") + reason)
                if (sdd.SPECS_DIR / spec_id / REPORT_NAME).is_file():
                    print(tr("tests._run.9", "предыдущий отчёт не обновлён"))
            elif why:
                print(why)
            return rc or (2 if why else 1)
        if spec_id:  # отчёт пишется ТОЛЬКО по явной просьбе: прогон без флага дерева не трогает
            if tree_changed:  # прогон, пачкающий дерево, не закрывает ни одного условия `passed:`
                print(tr("tests._run.10", "отчёт НЕ записан: прогон изменил рабочее дерево проекта"))
                return rc
            # HEAD сверяется ПОСЛЕ прогона: коммит за эти минуты означает, что отчёт назовёт голову, на
            # которой исполнялась лишь часть прогона. Проверка именно здесь, а не в write_report: та не
            # знает, когда прогон начался.
            if (head_sha() or "") != sha_at_start:
                print(
                    tr(
                        "tests._run.11",
                        "отчёт НЕ записан: за время прогона HEAD сменился ({sha_at_start} → {value2}) — отчёт называл бы "
                        "голову, на которой прогон шёл не весь",
                        sha_at_start=sha_at_start,
                        value2=head_sha() or "?",
                    )
                )
                return rc or 2
            results = keys_from_ids(statuses)
            try:
                path, missing = write_report(spec_id, results, sha_at_start)
            except Exception as exc:
                print(
                    tr("tests._run.12", "[warn] отчёт прогона не записан (")
                    + type(exc).__name__
                    + ": "
                    + str(exc)
                    + ")"
                )
                return rc or 2
            if path is None:
                broken = module_errors(statuses)
                if broken:
                    print(
                        tr("tests._run.13", "отчёт НЕ записан: модуль не импортировался — ")
                        + ", ".join(broken)
                        + tr("tests._run.14", "; названные в нём тесты в прогон не попали вовсе")
                    )
                    return rc or 2
                print(
                    tr(
                        "tests._run.15",
                        "отчёт НЕ записан: в этом прогоне нет {len} названных тестов:",
                        len=len(missing),
                    )
                )
                for k in missing[:10]:
                    print("  " + k)
                if len(missing) > 10:
                    print(tr("tests._run.16", "  … и ещё {value1}", value1=len(missing) - 10))
                return rc or 2
            print(tr("tests._run.17", "отчёт прогона: ") + str(path))
        return rc
    script = sdd.REPO / "tests" / ("ci-local.sh" if args.suite == "ci-local" else "e2e.sh")
    if not script.exists():
        print(
            tr("tests._run.18", "сценарий не найден: {script} — он есть только в репозитории платформы", script=script)
        )
        return 2
    bash = sdd.gnu_bash()  # тот же ответчик, что у shell-тестов: на один вопрос
    if not bash:  # два места не отвечают по-разному
        print(sdd.gnu_bash_reason())
        return 2
    return subprocess.call([bash, str(script), *(args.jobs or [])])


def register(sub) -> None:
    p = sub.add_parser(
        "test",
        help=tr(
            "tests.register.1",
            "unit (stdlib, без сервисов) | conformance (контракт на живой БД) | e2e (два агента) | ci-local (джобы CI в "
            "docker)",
        ),
    )
    p.add_argument("suite", choices=["unit", "conformance", "e2e", "ci-local"])
    p.add_argument("jobs", nargs="*", help=tr("tests.register.2", "ci-local: имена джобов (по умолчанию все)"))
    p.add_argument("--pattern", default="", help=tr("tests.register.3", "unit: маска файлов (test_*.py)"))
    p.add_argument(
        "--report",
        default="",
        metavar="SPEC-ID",
        help=tr(
            "tests.register.4",
            "unit: записать отчёт по тестам ЭТОЙ спеки (SDD/specs/<id>/test-report.json). Без флага "
            "прогон не трогает отслеживаемых файлов",
        ),
    )
    # Флага `-v` нет: прогон ВСЕГДА verbose, иначе отчёт по тестам не из чего собирать.
    p.set_defaults(func=run)
