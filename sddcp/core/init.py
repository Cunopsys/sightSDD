"""`sdd init <name> [--target DIR] [--no-vendor] [--force | --overwrite]` — новый проект из чистого шаблона.

`--force` — дополнить непустой каталог: копируются только отсутствующие файлы, существующие
перечисляются как пропущенные; `--overwrite` — явная перезапись существующих файлов со списком.

Разворачивает `sddcp/template/`: процесс SDD без проектного содержимого (шаблоны,
профили, промпты, пустые индексы), корневые конфиги (`sdd.toml`, compose, `.mcp.json`,
CI, хуки) и документацию контракта/схемы графа. `{{PROJECT}}` заменяется именем.
По умолчанию вендорит пакет `sddcp/` — `python -m sddcp …` работает без установки;
`--no-vendor` — полагаться на установленный `sdd`.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import sys
import tempfile
from pathlib import Path

from ..i18n import doc_text, languages, tr
from . import common, prereq, template

PKG = Path(__file__).resolve().parent.parent
TEMPLATE = PKG / "template"
NAME_RE = re.compile(r"^[a-z][a-z0-9-]*$")
TEXT_SUFFIXES = {".md", ".toml", ".yml", ".yaml", ".json", ".txt", ".sh", ".py", ".sql", ""}
CRLF, LF = b"\r\n", b"\n"


def _normalize_lf(root: Path) -> None:
    for p in root.rglob("*"):
        if p.is_file() and p.suffix in TEXT_SUFFIXES:
            b = p.read_bytes()
            if CRLF in b:
                p.write_bytes(b.replace(CRLF, LF))


# Пути, где слот владельца ОСТАЁТСЯ слотом: у этих документов владельца ещё нет, и подставлять туда
# владельца ПРОЕКТА — значит отвечать за вопрос, которого никто не задавал.
#
# Список ЯВНЫЙ, а не правило по виду пути («всё, что лежит в каталоге с именем templates»): такое
# правило молча расширилось бы на следующий каталог с похожим именем и так же молча пропустило бы
# каталог, названный иначе. Здесь же каждый адрес назван, и страж сверяет его поимённо.
#
# Последствие для `sdd new`: слот остаётся на месте, `create_spec` его заполняет, и в документе
# оказывается тот, кого назвали флагом `--owner`. Документы ПРОЕКТА (конституция,
# архитектура, реестр, PRD, инструкции) в список НЕ входят и владельца получают сразу:
# у них владелец известен в момент `init` — это тот, кто создаёт проект.
OWNER_SLOT_KEPT = ("SDD/specs/templates/",)


def keeps_owner_slot(rel_posix: str) -> bool:
    """Остаётся ли в этом файле слот владельца незаполненным (путь от корня проекта, posix)."""
    return rel_posix.startswith(OWNER_SLOT_KEPT)


def _tree_items(src: Path, dst: Path):
    """Файлы шаблона с их адресом в проекте: ОДИН обход и для записи, и для предпросмотра потерь.

    Обход общий НАМЕРЕННО: вторая копия правил «dot.» и отсева кешей разошлась бы с первой, и
    предпросмотр считал бы не по тем файлам, которые будут записаны."""
    for p in sorted(src.rglob("*")):
        rel = p.relative_to(src)
        if any(part in ("__pycache__", ".ruff_cache", ".pytest_cache") for part in rel.parts):
            continue
        parts = [("." + x[4:]) if x.startswith("dot.") else x for x in rel.parts]
        if src == template.TEMPLATE and p.is_file():
            p = template.localized_file(rel, languages().project)
        yield p, Path(*parts).as_posix(), dst.joinpath(*parts)


# Строка, которую `--no-vendor` снимает из `sdd.toml`: шаблон в ОДНОМ месте — его зовёт и запись,
# и предсказание потерь.
EXEMPT_LINE_RE = r'(?m)^exempt_prefixes = \["sddcp/"\][^\n]*\n'

# Файлы, которые `--overwrite` НЕ перезаписывает.
# Причина не в важности файла, а в НЕОБРАТИМОСТИ: `.env` закрыт шаблонным `.gitignore`, значит он вне
# git, и вернуть прежнее содержимое нечем. Остальные файлы шаблона отслеживаются, и названная потеря
# там действенна — человек восстановит их из истории. Здесь предупреждение было бы сообщением о
# свершившемся: настоящий пароль контура уже заменён стендовым умолчанием.
# Список спрашивают ОБЕ стороны — и запись, и предсказание потерь: разойдясь, они дадут предупреждение
# о потере, которой не было (или молчание о той, что случилась).
KEEP_ON_OVERWRITE = (".env",)

# --------------------------------------------------------------------------- порты стенда проекта
# У стенда созданного проекта СВОИ порты (числа — `template.PROJECT_STAND_PORTS`), и `init` пишет их из ОДНОГО
# ответчика (`stand_ports`) в ЧЕТЫРЕ места: `.env`, `[coord] dsn` и `[graph] port` в `sdd.toml`, умолчания
# рендера `docker-compose.yml` и ключ `[stand]`. Тот же ответчик и та же запись (`_with_ports`) стоят и у
# предсказания потерь, и у сверки сохранённого `.env`: разойдясь, они дали бы предупреждение о потере, которой не
# было. Переменные ОКРУЖЕНИЯ ответчик не читает: `set -a; . ./.env` чужого проекта оставляет экспорт в
# оболочке, и порты увели бы в его стенд.
PORT_VARS = ("COORD_PORT", "GRAPH_PORT", "GRAPH_UI_PORT")
# README.md — блок «Старт» называет те же числа, что подсказка `init`, и после согласования портов он обязан называть
# порты ЭТОГО проекта, а не умолчания.
PORT_FILES = (".env", "sdd.toml", "docker-compose.yml", "README.md")


def env_ports_comment() -> str:
    return doc_text(
        "core.init.module.1",
        "# Порты стенда этого проекта — сторона хоста в docker-compose.yml; те же числа init пишет в sdd.toml.\n",
    )


_ENV_PORT_RE = re.compile(r"^\s*(?:export\s+)?(COORD_PORT|GRAPH_PORT|GRAPH_UI_PORT)\s*=(.*)$")
_QUOTED_RE = re.compile(r"""^(["'])(.*?)\1(?:\s+#.*)?$""")


class PortError(ValueError):
    """Порт стенда не читается числом или закоммиченные места расходятся: отказ с именем переменной, до записи."""


def _port_value(raw: str, var: str, where: str) -> int:
    """Номер порта из значения `.env`. В TOML тип проверяется отдельно.
    Значение в кавычках и с комментарием после него (`"25432"  # …`) читается так же, как его читает оболочка."""
    text = raw.strip()
    quoted = _QUOTED_RE.match(text)
    if quoted:
        text = quoted.group(2).strip()
    elif not text.startswith(("'", '"')):
        text = re.split(r"\s+#", raw, maxsplit=1)[0].strip()
    if not text:
        raise PortError(
            tr(
                "core.init._port_value.1",
                "{var} в {where}: пустое значение. Compose подставит порт по умолчанию. Для init удалите строку или "
                "задайте число от 1 до 65535.",
                var=var,
                where=where,
            )
        )
    if not re.fullmatch(r"\d{1,5}", text) or not 1 <= int(text) <= 65535:
        raise PortError(
            tr(
                "core.init._port_value.2",
                "{var} в {where}: {value3!r} — не номер порта (целое от 1 до 65535)",
                var=var,
                where=where,
                value3=raw.strip(),
            )
        )
    return int(text)


def _env_ports(path: Path) -> dict[str, int]:
    """Порты из `.env`: только строки-присваивания трёх переменных; последнее присваивание старше (как у оболочки)."""
    out: dict[str, int] = {}
    message = tr(
        "core.init._env_ports.1", "Не удалось прочитать порты из .env. Сохраните файл в UTF-8 и повторите init."
    )
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise PortError(message) from None
    if "\0" in text:  # UTF-16 без BOM с латинскими именами может декодироваться без ошибки.
        raise PortError(message)
    for line in text.splitlines():
        m = _ENV_PORT_RE.match(line)
        if m:
            out[m.group(1)] = _port_value(m.group(2), m.group(1), ".env")
    return out


def _compose_ports(dst: Path) -> dict[str, int]:
    """Умолчания рендера `${VAR:-N}` в `docker-compose.yml` проекта; нечисловое умолчание — не порт, пропуск."""
    compose = dst / "docker-compose.yml"
    if not compose.is_file():
        return {}
    text = compose.read_text(encoding="utf-8", errors="replace")
    out: dict[str, int] = {}
    for var in PORT_VARS:
        m = re.search(r"\$\{" + var + r":-(\d{1,5})\}", text)
        if m:
            out[var] = int(m.group(1))
    return out


def _stand_key_ports(dst: Path, needed: tuple[str, ...] = PORT_VARS, *, warn_invalid: bool = False) -> dict[str, int]:
    """Ключ `[stand]` из `sdd.toml` проекта. Файла нет, он не читается или не разбирается (в том числе с BOM от
    редактора) — ключа нет: такой `sdd.toml` портов не называет, и порядок источника идёт дальше, к рендеру
    (`--overwrite` такой файл перепишет, `--force` пропустит).

    `[coord] dsn` и `[graph] port` портом стенда НЕ считаются: шаблон предлагает в них альтернативой сервер
    команды, и проект, переключённый на сервер, отдал бы стенду порты сервера."""
    from . import common as sdd
    from .template import STAND_KEYS, STAND_SECTION

    try:
        cfg = sdd.parse_config_text((dst / "sdd.toml").read_text(encoding="utf-8-sig"))
    except Exception:
        return {}
    stand = cfg.get(STAND_SECTION) if isinstance(cfg, dict) else None
    if not isinstance(stand, dict):
        return {}
    out: dict[str, int] = {}
    for var in needed:
        key = STAND_KEYS[var]
        if key not in stand:
            continue
        value = stand[key]
        if type(value) is not int or not 1 <= value <= 65535:
            message = tr(
                "core.init._stand_key_ports.1",
                "{var} в sdd.toml [{STAND_SECTION}] {key}: задайте целое число от 1 до 65535 без кавычек.",
                var=var,
                STAND_SECTION=STAND_SECTION,
                key=key,
            )
            if not warn_invalid:
                raise PortError(message)
            print(
                tr(
                    "core.init._stand_key_ports.2",
                    "[warn] --force пропустил файл с неверным портом. {message}",
                    message=message,
                ),
                file=sys.stderr,
            )
            continue
        out[var] = value
    return out


def _committed_ports(dst: Path, needed: tuple[str, ...] = PORT_VARS) -> dict[str, int]:
    """ЗАКОММИЧЕННАЯ пара — ключ `[stand]` в `sdd.toml` и умолчание рендера `docker-compose.yml` — по переменным из
    `needed`; нет нигде — нет в ответе. У проекта, созданного до ключа, порты стенда несёт только рендер.

    Ключ и рендер описывают ОДНО — локальный стенд, — и их расхождение по НУЖНОЙ переменной — отказ с именем
    переменной и обоих мест, а не тихий выбор. Переменная, которую задаёт `.env`, сюда не приходит: расхождение по
    ней ответ не меняет. `dsn` с ключом не сверяется: он вправе смотреть на сервер команды."""
    from .template import STAND_KEYS, STAND_SECTION

    keyed = _stand_key_ports(dst, needed)
    compose = _compose_ports(dst)
    out: dict[str, int] = {}
    for var in needed:
        if var in keyed:
            if var in compose and compose[var] != keyed[var]:
                raise PortError(
                    tr(
                        "core.init._committed_ports.1",
                        "{var}: в sdd.toml [{STAND_SECTION}] {value3} = {value4}, а умолчание docker-compose.yml — "
                        "{value5}; закоммиченные места расходятся — поправьте одно из них (или задайте {var} в .env) и "
                        "повторите",
                        var=var,
                        STAND_SECTION=STAND_SECTION,
                        value3=STAND_KEYS[var],
                        value4=keyed[var],
                        value5=compose[var],
                    )
                )
            out[var] = keyed[var]
        elif var in compose:
            out[var] = compose[var]
    return out


def _witnessed_ports(dst: Path) -> dict[str, int]:
    """Порты, которые `init` записал САМ: ключ `[stand]` и умолчание рендера совпадают. Нечитаемое — пусто."""
    try:
        keyed = _stand_key_ports(dst)
        compose = _compose_ports(dst)
    except Exception:
        return {}
    return {var: keyed[var] for var in PORT_VARS if var in keyed and compose.get(var) == keyed[var]}


def _skipped_port_drift(dst: Path, skipped: list[str], ports: dict[str, int]) -> list[str]:
    """Места портов в файлах, которые этот запуск ПРОПУСТИЛ как существующие (`--force`) и в которых числа не те,
    что ответил ответчик: подсказка назовёт ответ, а файл держит другое — это говорится, а не умалчивается."""
    from .template import STAND_KEYS, STAND_SECTION

    found: list[tuple[str, str, int]] = []
    if "sdd.toml" in skipped:
        keyed = _stand_key_ports(dst, warn_invalid=True)
        found += [(var, f"sdd.toml [{STAND_SECTION}] {STAND_KEYS[var]}", n) for var, n in keyed.items()]
    if "docker-compose.yml" in skipped:
        found += [(var, "docker-compose.yml", n) for var, n in _compose_ports(dst).items()]
    return [
        tr(
            "core.init._skipped_port_drift.1",
            "{var}: {where} = {n}, а ответ — {value4}",
            var=var,
            where=where,
            n=n,
            value4=ports[var],
        )
        for var, where, n in found
        if n != ports[var]
    ]


def stand_ports(dst: Path, overwrite: bool) -> dict[str, int]:
    """ОДИН ответчик о портах стенда проекта, по переменной:

    - `.env` есть и задаёт переменную — её значение (`.env` — источник истины);
    - `.env` есть, переменной нет: при `--overwrite` — умолчание во все места; иначе (`--force`) — закоммиченная
      пара, иначе умолчание;
    - `.env` нет вовсе (свежий проект, клон) — закоммиченная пара, иначе умолчание: клон публикует порты, которые
      стоят в его `sdd.toml` и рендере, а не откатывается к умолчаниям.
    Значение не число, расхождение закоммиченных мест по нужной переменной — `PortError` с именем переменной."""
    from .template import PROJECT_STAND_PORTS

    env_file = dst / ".env"
    env = _env_ports(env_file) if env_file.is_file() else None
    out: dict[str, int] = {}
    needed: list[str] = []
    for var in PORT_VARS:
        if env is not None and var in env:
            out[var] = env[var]
        elif env is not None and overwrite:
            out[var] = PROJECT_STAND_PORTS[var]
        else:
            needed.append(var)
    committed = _committed_ports(dst, tuple(needed)) if needed else {}
    for var in needed:
        out[var] = committed.get(var, PROJECT_STAND_PORTS[var])
    return {var: out[var] for var in PORT_VARS}


def _sub_once(text: str, pattern: str, repl: str, rel_posix: str, what: str) -> str:
    new, n = re.subn(pattern, repl, text, flags=re.M)
    if n != 1:
        raise RuntimeError(
            tr(
                "core.init._sub_once.1",
                "{rel_posix}: место порта «{what}» найдено {n} раз, а не один — шаблон разошёлся с записью портов "
                "(core/init.py, _with_ports)",
                rel_posix=rel_posix,
                what=what,
                n=n,
            )
        )
    return new


def _with_ports(rel_posix: str, data: bytes, ports: dict[str, int]) -> bytes:
    """Содержимое файла из `PORT_FILES` с портами стенда проекта — одна запись и для `init`, и для предсказания, и
    для сверки сохранённого `.env`. Каждое место обязано найтись ровно один раз: тихая замена ничего на ничего
    оставила бы проект на портах шаблона."""
    from .template import STAND_KEYS

    text = data.decode("utf-8")
    if rel_posix == ".env":
        # Записывается только `.env` из шаблона (существующий `--overwrite` не трогает), а шаблонный портов не
        # несёт — блок дописывается. Порт в шаблоне значил бы второй источник чисел: отказ, а не молчание.
        present = [var for var in PORT_VARS if re.search(rf"(?m)^\s*(?:export\s+)?{var}\s*=", text)]
        if present:
            raise RuntimeError(
                tr(
                    "core.init._with_ports.1",
                    ".env шаблона уже несёт {value1} — второй источник портов стенда",
                    value1=", ".join(present),
                )
            )
        if text and not text.endswith("\n"):
            text += "\n"
        text += env_ports_comment() + "".join(f"{var}={ports[var]}\n" for var in PORT_VARS)
    elif rel_posix == "sdd.toml":
        text = _sub_once(
            text,
            r'^(dsn = "[^"\n]*@127\.0\.0\.1:)\d+(/)',
            rf"\g<1>{ports['COORD_PORT']}\g<2>",
            rel_posix,
            "[coord] dsn",
        )
        text = _sub_once(text, r"^(port = )\d+", rf"\g<1>{ports['GRAPH_PORT']}", rel_posix, "[graph] port")
        for var, key in STAND_KEYS.items():
            text = _sub_once(text, rf"^({key} = )\d+", rf"\g<1>{ports[var]}", rel_posix, f"[stand] {key}")
    elif rel_posix == "docker-compose.yml":
        for var in PORT_VARS:
            text = _sub_once(
                text, r"\$\{" + var + r":-\d+\}", "${" + var + f":-{ports[var]}" + "}", rel_posix, "${" + var + ":-…}"
            )
    elif rel_posix == "README.md":
        text = _sub_once(
            text,
            r"(\[coord\] dsn (?:порт|port) )\d+(, \[graph\] port = )\d+",
            rf"\g<1>{ports['COORD_PORT']}\g<2>{ports['GRAPH_PORT']}",
            rel_posix,
            tr(
                "core.init._with_ports.3",
                "«Старт»: [coord] dsn порт",
            ),
        )
        text = _sub_once(
            text,
            r"COORD_PORT=\d+, GRAPH_PORT=\d+, GRAPH_UI_PORT=\d+",
            ", ".join(f"{var}={ports[var]}" for var in PORT_VARS),
            rel_posix,
            tr("core.init._with_ports.4", "«Старт»: порты стенда"),
        )
    return text.encode("utf-8")


def _same_dir(a: Path, b: Path) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def _rendered(p: Path, rel_posix: str, project: str, owner: str | None) -> bytes:
    """Содержимое, которое `init` ЗАПИШЕТ в этот файл, — один ответчик для записи и для сравнения.

    `{{OWNER}}` подставляется ЗДЕСЬ, рядом с `{{PROJECT}}`: оставленный плейсхолдер `doc_owner`
    считает отсутствием владельца, то есть «подставим позже» равно «владельца нет». Исключение —
    документы, у которых владельца ЕЩЁ нет (`OWNER_SLOT_KEPT`)."""
    text = p.read_text(encoding="utf-8").replace("{{PROJECT}}", project)
    if owner and not keeps_owner_slot(rel_posix):
        text = text.replace("{{OWNER}}", owner)
    return text.encode("utf-8")


def _reads_differently(target: Path, p: Path, rel_posix: str, project: str, owner: str | None) -> bool:
    """Отличается ли нынешний файл от того, что положила бы ЗАПИСЬ (обе её ветки — рендер и копия).

    Нечитаемый файл считается отличающимся: про него нельзя сказать, что он совпадает, — то же правило,
    что у `edits_at_risk`."""
    try:
        now = target.read_bytes()
    except OSError:
        return True
    expected = _rendered(p, rel_posix, project, owner) if p.suffix in TEXT_SUFFIXES else p.read_bytes()
    if rel_posix in PORT_FILES:
        # Запись дописывает порты (`.env`) — сверка идёт с тем же, что положила бы запись, тем же ответчиком.
        # Сырые байты шаблона назвали бы НЕТРОНУТЫЙ `.env` с портами отличающимся на каждом повторе.
        expected = _with_ports(rel_posix, expected, stand_ports(target.parent, overwrite=True))
    return now != expected


def edits_at_risk(
    src: Path, dst: Path, project: str, owner: str | None, vendor: bool = True, ports: dict[str, int] | None = None
) -> list[str]:
    """Файлы проекта, которые `--overwrite` перезапишет С ПОТЕРЕЙ правок: их содержимое отличается от
    того, что `init` ЗАПИШЕТ — с постобработкой, а не с одним рендером шаблона.

    Сравнение идёт с ПРОБНЫМ ПРОГОНОМ: шаблон рендерится во временное дерево теми же `_copy_tree` и
    `_postprocess`, что и настоящая запись. С одним рендером сравнивать нельзя: постобработка меняет файлы
    всегда (`.mcp.json` — команда серверов в обоих режимах; `--no-vendor` — снятие `exempt_prefixes`, пин
    платформы и удаление `pyproject.toml`), и на НЕТРОНУТОМ проекте предупреждение называло бы
    `['.mcp.json']` при вендоринге и `['.mcp.json', 'sdd.toml']` без него — то есть приучало бы человека
    его игнорировать. Копия логики постобработки тоже не годится: копия разойдётся на следующем её шаге,
    и ложное предупреждение вернётся молча.

    Считается ДО записи и отдельным проходом:
    список, собранный ПО ХОДУ записи, назвал бы файлы, когда их уже не вернуть. Нечитаемый файл
    считается рискованным: про него нельзя сказать, что он совпадает. Файл, которого в предсказании
    НЕТ (его `init` удалит), рискован при непустом содержимом — иначе оно исчезло бы молча.

    Несчитанное предсказание не превращается в пустой список: называются все существующие файлы и
    ПРИЧИНА отдельной строкой, потому что «потерь нет» и «не удалось узнать» — разные ответы.

    Порты стенда — у того же ответчика, что у записи (`ports`, по умолчанию `stand_ports`). И второй пробный
    прогон на портах, которые `init` записал сам (`_witnessed_ports`): правка ТОЛЬКО `.env` с повторным
    `--overwrite` — это перенос чисел, а не потеря, и `sdd.toml` с рендером, отличающиеся от нового рендера лишь
    прежними портами, человеком не правлены. Файл из `PORT_FILES` под угрозой, только если он отличается от ОБОИХ
    прогонов; порт, правленный рукой (не совпал ни с прошлыми, ни с новыми числами), назван."""
    tmp = Path(tempfile.mkdtemp(prefix="sdd-init-predict-"))
    try:
        if ports is None:
            ports = stand_ports(dst, overwrite=True)
        predicted = tmp / "project"
        predicted.mkdir(parents=True, exist_ok=True)
        written = _copy_tree(src, predicted, project, True, [], [], owner=owner)
        _postprocess(predicted, vendor, written, dst, ports)
        witnessed = _witnessed_ports(dst)
        before = {var: witnessed.get(var, ports[var]) for var in PORT_VARS}
        previous = None
        if before != ports:
            previous = tmp / "previous"
            previous.mkdir(parents=True, exist_ok=True)
            _postprocess(previous, vendor, _copy_tree(src, previous, project, True, [], [], owner=owner), dst, before)
        at_risk: list[str] = []
        for p, rel_posix, target in _tree_items(src, dst):
            if p.is_dir() or not target.exists():
                continue
            if rel_posix in KEEP_ON_OVERWRITE:
                continue  # его не перезапишут — называть потерю было бы ложью
            pred = predicted / rel_posix
            try:
                current = target.read_bytes()
                new = pred.read_bytes() if pred.exists() else None
            except OSError:
                at_risk.append(rel_posix)
                continue
            if new is None:
                if current.strip():  # init удалит файл: непустое содержимое и есть потеря
                    at_risk.append(rel_posix)
                continue
            if current != new:
                was = previous / rel_posix if previous is not None and rel_posix in PORT_FILES else None
                if was is not None and was.exists() and current == was.read_bytes():
                    continue  # отличается только портами, которые init записал сам
                at_risk.append(rel_posix)
        return at_risk
    except Exception as exc:  # предсказание не получено — говорим это, а не «потерь нет»
        existing = [rel for q, rel, target in _tree_items(src, dst) if not q.is_dir() and target.exists()]
        return [
            tr(
                "core.init.edits_at_risk.1",
                "(предсказание не получено: {value1}: {exc})",
                value1=type(exc).__name__,
                exc=exc,
            )
        ] + existing
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _copy_tree(
    src: Path,
    dst: Path,
    project: str,
    overwrite: bool,
    skipped: list[str],
    overwritten: list[str],
    owner: str | None = None,
    kept: list[str] | None = None,
) -> set[str]:
    """Отдаёт МНОЖЕСТВО записанных путей (posix от корня проекта), а не одно число.

    Постобработке `--no-vendor` нужно знать, какие файлы записал ИМЕННО ЭТОТ запуск: пользовательские
    `pyproject.toml` и `.mcp.json`, которые запись пропустила, она не правит. Число вызывающий берёт как
    `len(...)`, поэтому ответ команды (`files`) остаётся числом, а печать — «N файлов».

    `kept` — СВОЙ список, а не запись в `skipped`: «пропущен, потому что файл есть и перезаписи не
    просили» и «сохранён, потому что вернуть его нечем» — разные ответы, и постобработка опирается на
    то, что при `--overwrite` список `skipped` пуст.
    """
    written: set[str] = set()
    for p, rel_posix, target in _tree_items(src, dst):
        if p.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            continue
        if target.exists():
            if not overwrite:
                skipped.append(rel_posix)
                continue
            if rel_posix in KEEP_ON_OVERWRITE:
                # Называется только РАСХОЖДЕНИЕ: файл, совпавший с тем, что записала бы перезапись,
                # ничего не потерял, и строка о нём была бы шумом, который приучает пропускать
                # предупреждение.
                if kept is not None and _reads_differently(target, p, rel_posix, project, owner):
                    kept.append(rel_posix)
                continue  # не записан — значит и не в `written`: постобработка его не тронет
            overwritten.append(rel_posix)
        target.parent.mkdir(parents=True, exist_ok=True)
        if p.suffix in TEXT_SUFFIXES:
            target.write_bytes(_rendered(p, rel_posix, project, owner))
        else:
            shutil.copy2(p, target)
        written.add(rel_posix)
    return written


def _pin_creating_platform(toml: Path, dst: Path) -> str | None:
    """`sdd init --no-vendor`: проект будет исполнять внешний `sdd` — в `[platform] rev` пишется ревизия создавшей платформы,
    если она внешний чекаут; иначе блок `[platform]` шаблона остаётся закомментированным."""
    from . import common as sdd

    state = sdd.platform_state(pkg_dir=PKG, repo=dst, cfg={})
    if state["placement"] != "external" or not state.get("rev"):
        return None
    try:
        sdd.set_platform_pin(toml, state["rev"])
    except (OSError, ValueError):  # sdd.toml не шаблонный (--force поверх своего) — пин не пишется
        return None
    return state["rev"]


def _write_mcp_command(mcp: Path, vendor: bool) -> str:
    """Команда MCP-серверов в `.mcp.json` созданного проекта. Возвращает записанную команду.

    Шаблон не может нести готовую команду: вендоренный проект исполняет СВОЮ копию пакета
    интерпретатором, невендоренный — установленный `sdd`, и какой случай перед нами, знает только `init`.
    Подстановка идёт в ОБОИХ режимах: вендоренный проект — умолчание, и литерал шаблона, доехавший до
    файла как есть, оставил бы MCP-серверы без запуска (на Windows `python3` — заглушка Microsoft Store).

    Почему `python`, а не всегда `sys.executable` — интерпретатор, которым выполнен init: `.mcp.json` в шаблоне не в `.gitignore`, то есть файл попадает под git и достаётся
    второму участнику — абсолютный путь создателя у него не существует. Поэтому пишется переносимый
    литерал, и точный путь — только когда `python` в PATH не найден (иначе команда была бы заведомо
    мёртвой, то есть тем же дефектом с другой стороны).

    Правка идёт по РАЗОБРАННОМУ json, а не заменой литерала: замена привязана к тексту шаблона, и
    смена литерала в шаблоне тихо превратила бы её в no-op."""
    cfg = json.loads(mcp.read_text(encoding="utf-8"))
    command = ("python" if shutil.which("python") else sys.executable) if vendor else "sdd"
    for server, block in cfg.get("mcpServers", {}).items():
        tool = server.split("sdd-", 1)[-1]
        block["command"] = command
        block["args"] = ["-m", "sddcp", "mcp", tool] if vendor else ["mcp", tool]
    mcp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    return command


def _postprocess(
    dst: Path, vendor: bool, written: set[str], state_repo: Path, ports: dict[str, int]
) -> tuple[str | None, str | None]:
    """Шаги, которые `init` делает ПОСЛЕ записи дерева. → (пин платформы | None, команда MCP | None).

    Вынесено из `init_project` ради `edits_at_risk`: он предсказывает содержимое пробным прогоном и обязан
    звать ТЕ ЖЕ шаги, а не их копию — копия разойдётся на следующем шаге постобработки, и предупреждение
    начнёт называть файлы без правок.

    Правило одно на все шаги: правится только то, что записал ЭТОТ запуск (`written`).
    Проверка «записан сейчас», а не «нет в skipped»: при `--overwrite` skipped пуст, и второй предикат
    дал бы верный ответ случайно. Поэтому пользовательский `pyproject.toml` шаг `--no-vendor` не удаляет,
    а пользовательский `.mcp.json` шаг команды серверов не перезаписывает.

    `state_repo` отделён от `dst`: у пробного прогона дерево временное, а состояние создающей платформы
    спрашивается про НАСТОЯЩИЙ проект — иначе предсказание пина разошлось бы с записью.

    Первый шаг — порты стенда проекта (`ports` от `stand_ports`) в файлы `PORT_FILES`, записанные этим запуском;
    аргумент обязателен, чтобы ни один вызов не пропустил его молча."""
    for rel in PORT_FILES:
        if rel in written:
            path = dst / rel
            path.write_bytes(_with_ports(rel, path.read_bytes(), ports))
    pinned = None
    if not vendor:
        if "pyproject.toml" in written:
            (dst / "pyproject.toml").unlink(missing_ok=True)
        toml = dst / "sdd.toml"  # sddcp/ не вендорен — «вендоренный инструмент не код» не про этот проект
        if "sdd.toml" in written:
            text = toml.read_text(encoding="utf-8")
            toml.write_text(re.sub(EXEMPT_LINE_RE, "", text), encoding="utf-8", newline="\n")
            pinned = _pin_creating_platform(toml, state_repo)  # вендоренный проект пин не пишет
    mcp_command = _write_mcp_command(dst / ".mcp.json", vendor) if ".mcp.json" in written else None
    return pinned, mcp_command


def init_project(
    name: str,
    target: str | None = None,
    vendor: bool = True,
    force: bool = False,
    overwrite: bool = False,
    owner: str | None = None,
) -> dict:
    """`owner` ОБЯЗАТЕЛЕН: без владельца документов проекта правило «владелец не гейтит сам себя»
    охраняет не того. Брать его из `git config user.name` нельзя:
    в момент `init` git-репозитория проекта ещё НЕ существует (его создаёт шаг ПОСЛЕ подсказки),
    поэтому git ответил бы про ОКРУЖАЮЩИЙ репозиторий — ловушка «чей контекст». Отказ, а не
    плейсхолдер: `doc_owner`
    считает незаполненный `{{OWNER}}` отсутствием владельца, и `owner_of` молча доходит до
    фолбэка «автор первого коммита» — то есть владельцем становится тот, кто сделал init-коммит."""
    if not NAME_RE.match(name):
        return {
            "error": tr("core.init.init_project.1", "имя '{name}': строчные латинские буквы, цифры, дефисы", name=name)
        }
    if not (owner or "").strip():
        return {
            "error": tr(
                "core.init.init_project.2",
                "не задан owner: документы проекта (конституция, архитектура, реестр) без владельца выглядят как "
                "документы без владельца, и правило «владелец не гейтит сам себя» после этого охраняет не того — sdd "
                "init <name> --owner <имя, которым вы коммитите>",
            )
        }
    if not TEMPLATE.exists():
        return {
            "error": tr(
                "core.init.init_project.3",
                "шаблон не найден: {TEMPLATE} (пакет собран без template/)",
                TEMPLATE=TEMPLATE,
            )
        }
    lang = languages().project
    required = ("AGENTS.md", "SDD/AGENTS.md", "SDD/PROMPT.md")
    if lang == "en":
        required += ("sdd.toml", "README.md")
    for rel in required:
        if not (template.TRANSLATIONS / lang / rel).is_file() or not (template.TEMPLATE / rel).is_file():
            return {
                "error": tr(
                    "core.init.incomplete",
                    "Неполная установка. Отсутствует шаблон {lang} для {rel}. Переустановите пакет.",
                    lang=lang,
                    rel=rel,
                )
            }
    dst = Path(target or name).resolve()
    if common.find_root(dst, exact=True) == dst:
        return {
            "error": tr(
                "core.init.flat",
                "В {dst} уже есть specs/ и profiles/ рядом с AGENTS.md. Вложенная папка SDD/ скроет "
                "текущие спецификации. Продолжайте работу без init или укажите другой --target.",
                dst=dst,
            )
        }
    if dst.exists() and any(dst.iterdir()) and not (force or overwrite):
        return {
            "error": tr(
                "core.init.init_project.4",
                "{dst} не пуст — --force дополнит отсутствующими файлами, --overwrite перезапишет существующие",
                dst=dst,
            )
        }
    # Порты стенда — до любой записи: значение не число или расхождение закоммиченных мест — отказ с именем
    # переменной, а не полузаписанный проект.
    try:
        ports = stand_ports(dst, overwrite)
    except PortError as exc:
        return {"error": str(exc)}
    dst.mkdir(parents=True, exist_ok=True)
    skipped: list[str] = []
    overwritten: list[str] = []
    # Потери называются ДО записи, а не после: иначе человек узнаёт о них, когда возвращать уже нечего.
    # Печать здесь, в библиотеке, по той же причине — ответ команды печатается уже после копирования.
    would_lose = edits_at_risk(TEMPLATE, dst, name, owner, vendor, ports=ports) if overwrite else []
    if would_lose:
        # Текст называет ПОТЕРЮ, а не «отличие от шаблонных»: отличие от шаблона — негодный прокси, потому
        # что постобработанный файл отличается от шаблонного всегда.
        print(
            tr(
                "core.init.init_project.5",
                "[warn] --overwrite перезапишет файлы с правками, которые будут потеряны ({len}): {value2}",
                len=len(would_lose),
                value2=", ".join(would_lose),
            ),
            file=sys.stderr,
        )
    kept: list[str] = []
    written = _copy_tree(TEMPLATE, dst, name, overwrite, skipped, overwritten, owner=owner, kept=kept)
    if kept:
        # Молчание здесь запрещено отдельно от потерь: человек просил ПЕРЕЗАПИСАТЬ, и файл, оставшийся
        # прежним, он вправе узнать по имени — иначе «обновил шаблон» будет значить разное для разных
        # файлов без всякого следа.
        print(
            tr(
                "core.init.init_project.6",
                "[warn] --overwrite сохранил файлы, которые нечем восстановить — они вне git ({len}): {value2}. Нужно "
                "шаблонное значение — удалите файл и повторите",
                len=len(kept),
                value2=", ".join(kept),
            ),
            file=sys.stderr,
        )
    files = len(written)  # ответ команды и печать остаются числом
    pinned = None
    # Запуск ИЗНУТРИ проекта его же пакетом: `PKG` и есть `dst/sddcp`, и копия пакета самого в себя упала бы
    # `shutil.Error` на середине, оставив проект полузаписанным. У перенимающего другого `sdd` нет — повторный
    # `init` для согласования портов он запускает именно так, поэтому пакет здесь не копируется и не пропускается.
    own = dst / "sddcp"
    runs_itself = own.is_dir() and _same_dir(PKG, own)
    if vendor and not runs_itself and (overwrite or not own.exists()):
        shutil.copytree(PKG, own, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        _normalize_lf(own)
    elif vendor and not overwrite:
        skipped.append("sddcp/")
    # Постобработка — у одного ответчика `_postprocess`: её же зовёт предсказание потерь в
    # `edits_at_risk`, поэтому предупреждение `--overwrite` не называет файлы без правок. Правило «правится только записанное ЭТИМ
    # запуском» и причины каждого шага — в её docstring.
    pinned, mcp_command = _postprocess(dst, vendor, written, dst, ports)
    drift = _skipped_port_drift(dst, skipped, ports)
    if drift:
        # `--force` не трогает существующие файлы, и порт в них может быть не тем, что ответил ответчик (и что
        # назовёт подсказка): молчание здесь дало бы стенд на одних портах, а CLI — на других.
        print(
            tr(
                "core.init.init_project.7",
                "[warn] порты стенда в пропущенных файлах расходятся с ответом ({len}): {value2}. Согласует повторный "
                "init с --target . --overwrite из каталога проекта: он возьмёт числа из .env",
                len=len(drift),
                value2="; ".join(drift),
            ),
            file=sys.stderr,
        )
    for hook in (dst / "githooks").iterdir():
        try:
            hook.chmod(0o755)
        except Exception:
            pass
    return {
        "project": name,
        "dir": str(dst),
        "files": files,
        "vendored": vendor,
        "skipped": skipped,
        "overwritten": overwritten,
        "would_lose": would_lose,
        "kept": kept,
        "pinned": pinned,
        "mcp_command": mcp_command,
        "ports": ports,
        "port_drift": drift,
    }


def gate_step_hint(project: Path) -> str:
    """Шаг гейта в подсказке — по режиму гейтов СОЗДАННОГО проекта, а не окружающего репозитория.

    Режим берётся из `sdd.toml` проекта тем же разбором, что и у платформы (`common.parse_config_text`),
    поэтому минимальный файл, подложенный при `--force`, читается так же, как сгенерированный. Значение
    по умолчанию — `approvals`: оно же стоит в шаблоне, и при нечитаемом файле подсказка не вправе
    обещать режим, которого может не быть.
    """
    from . import common as sdd

    mode = "approvals"
    cfg = project / "sdd.toml"
    try:
        mode = str(
            (sdd.parse_config_text(cfg.read_text(encoding="utf-8")).get("gates", {}) or {}).get("mode", "approvals")
        ).lower()
    except Exception:
        pass
    if mode == "mr":
        # Команду `sdd approve` режим `mr` отвергает, поэтому называть её здесь нельзя: рецепт — в навыке,
        # который говорит про ОБА режима, и он приезжает в проект вместе с шаблоном.
        return tr("core.init.gate_step_hint.1", "гейт = смерженный MR: рецепт в навыке SDD/skills/gate-in-mr.md")
    return tr("core.init.gate_step_hint.2", "sdd approve prd --by <имя> (в одиночку — с --self)")


def run(args) -> int:
    missing = prereq.problem()  # проект, созданный там, где хуки работать не смогут, — молчаливая поломка
    if missing:
        print(f"[ERROR] {missing}")
        return 1
    out = init_project(
        args.name, args.target, not args.no_vendor, args.force, args.overwrite, owner=getattr(args, "owner", None)
    )
    if "error" in out:
        print(f"[ERROR] {out['error']}")
        return 1
    for f in out["skipped"]:
        print(tr("core.init.run.1", "  пропущен (существует): {f}", f=f))
    for f in out["overwritten"]:
        print(tr("core.init.run.2", "  перезаписан: {f}", f=f))
    cmd = "python -m sddcp" if out["vendored"] else "sdd"
    if out["mcp_command"] not in (None, "python", "sdd"):
        # `python` в PATH не нашёлся, поэтому в .mcp.json записан точный путь интерпретатора: он верен на
        # ЭТОЙ машине и не переносится на вторую — файл под git, и второму участнику строку править.
        print(
            tr(
                "core.init.run.3",
                "  .mcp.json: записан путь интерпретатора {mcp_command} — `python` в PATH не найден; на другой машине "
                "строку command придётся заменить своим путём",
                mcp_command=out["mcp_command"],
            )
        )
    print(
        tr(
            "core.init.run.4",
            "Проект '{project}' создан: {dir} ({files} файлов{value4})",
            project=out["project"],
            dir=out["dir"],
            files=out["files"],
            value4=tr("core.init.vendored", ", пакет sddcp вендорен") if out["vendored"] else "",
        )
    )
    install = (
        tr(
            "core.init.run.5",
            'pip install -e ".[all]"   # в отдельном venv: в окружении, где стоит платформа, снимает её установку '
            "(README.md, «Какой sdd исполняется»); без установки — python -m sddcp …",
        )
        if out["vendored"]
        else "sdd version"
    )
    # Шаг гейта называется по режиму СОЗДАННОГО проекта, а режим читается из его же `sdd.toml` — того,
    # который init только что записал в out['dir'].
    # `sdd.gates_mode()` здесь был бы неверен в точности: он отвечает про ОКРУЖАЮЩИЙ репозиторий —
    # платформу в режиме `mr`, — и проект, созданный в `approvals`, прочитал бы подсказку не про себя.
    gate_step = gate_step_hint(Path(out["dir"]))
    # Числа портов — ответ того же ответчика, что записал их в проект: подсказка называет состояние проекта.
    # Фраза о своих портах стоит ВЫШЕ защитной цепочки `&&`, а цепочка остаётся одной строкой.
    p = out["ports"]
    print(
        tr(
            "core.init.run.6",
            "Дальше:\n"
            "  cd {dir}\n"
            "  git init -b main && {HOOKS_PATH_FIX} && git config merge.ours.driver true\n"
            "  git add --chmod=+x githooks/*     # exec-бит хуков в индексе (Windows его не хранит)\n"
            "  {install}\n"
            "  # Для каждого проекта откройте отдельную оболочку. Смена каталога не сбрасывает переменные окружения.\n"
            "  # координация и граф — один из двух путей; CLI .env сам не читает, переменные — из окружения оболочки:\n"
            "  # (а) командный контур: в .env — COORD_PASSWORD и FALKOR_PASSWORD контура, затем\n"
            "  set -a; . ./.env; set +a && {cmd} coord init\n"
            "  # (б) соло-стенд из docker-compose.yml: править ничего не нужно — поставляемый sdd.toml уже на нём\n"
            "  #     ([coord] dsn порт {COORD_PORT}, [graph] port = {GRAPH_PORT}, строки password нет), и .env приехал "
            "рядом\n"
            "  # Порты стенда этого проекта свои и меняются тремя переменными .env: COORD_PORT={COORD_PORT}, "
            "GRAPH_PORT={GRAPH_PORT}, GRAPH_UI_PORT={GRAPH_UI_PORT}; после их правки повторный init с --target . "
            "--overwrite из каталога проекта переносит числа в sdd.toml, docker-compose.yml и README.md (команда целиком "
            "— README.md, абзац «Порт на хосте занят?»)\n"
            "  set -a; . ./.env; set +a && docker compose up -d && {cmd} coord init --wait 60 && {cmd} test conformance\n"
            "  # PowerShell вместо `set -a; . ./.env; set +a` — тот же файл и тот же набор переменных:\n"
            "  #   Get-Content .env | ForEach-Object {{ if ($_ -match '^ *([^#=]+)=(.*)$') {{ Set-Item "
            '"Env:$($Matches[1].Trim())" $Matches[2].Trim() }} }}\n'
            "  # метка записи графа для этого каталога (.sdd/graph-enabled, вне git); снять — {cmd} graph disable\n"
            "  {cmd} graph enable\n"
            "  # MCP-серверам (sdd-graph, sdd-coord) нужен COORD_PASSWORD В ОКРУЖЕНИИ: панель IDE не наследует экспорты\n"
            "  # вашей оболочки — задайте переменные там, где их увидит панель (.claude/settings.local.json, он в "
            ".gitignore).\n"
            "  # CODEOWNERS: замените @root на реальные логины GitLab — владельца продукта и техлида. Это аккаунты\n"
            "  # GitLab: пространство имён другое, чем у владельца документов, и подставлять одно вместо другого нельзя.\n"
            "  {cmd} validate\n"
            "  # В новом проекте сделайте первый коммит с трейлером spec: none по инструкции в README.md.\n"
            "  PRD-ядро → {gate_step}; затем SDD/PROMPT.md агенту → GATE 1.",
            dir=shlex.quote(out["dir"]),
            HOOKS_PATH_FIX=prereq.HOOKS_PATH_FIX,
            install=install,
            cmd=cmd,
            COORD_PORT=p["COORD_PORT"],
            GRAPH_PORT=p["GRAPH_PORT"],
            GRAPH_UI_PORT=p["GRAPH_UI_PORT"],
            gate_step=gate_step,
        )
    )
    return 0


def register(sub) -> None:
    p = sub.add_parser(
        "init", help=tr("core.init.register.1", "новый проект из чистого шаблона: sdd init <name> [--target DIR]")
    )
    p.add_argument(
        "name", help=tr("core.init.register.2", "имя проекта (a-z, 0-9, дефисы) — namespace графа и координации")
    )
    p.add_argument(
        "--owner",
        help=tr(
            "core.init.register.3",
            "владелец документов проекта — имя, которым вы КОММИТИТЕ (git user.name либо локальная часть e-mail): по "
            "нему гейты отличают автора от ревьюера. Обязателен: без него конституция, архитектура и реестр остаются без "
            "владельца",
        ),
    )
    p.add_argument(
        "--lang",
        choices=("ru", "en"),
        help=tr(
            "core.init.lang",
            "язык документов (новый проект — en, существующий — язык проекта)",
        ),
    )
    p.add_argument("--target", help=tr("core.init.register.4", "каталог (по умолчанию ./<name>)"))
    p.add_argument(
        "--no-vendor",
        action="store_true",
        help=tr(
            "core.init.register.5",
            "не копировать пакет sddcp (использовать установленный sdd)",
        ),
    )
    p.add_argument(
        "--force",
        action="store_true",
        help=tr("core.init.register.6", "дополнить непустой каталог только отсутствующими файлами"),
    )
    p.add_argument(
        "--overwrite",
        action="store_true",
        help=tr(
            "core.init.register.7",
            "перезаписать существующие файлы шаблона (список печатается)",
        ),
    )
    p.set_defaults(func=run)
