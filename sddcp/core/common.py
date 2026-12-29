"""Общая модель SDD: пути, идентичность, парсеры frontmatter/таблиц/задач, реестр ресурсов.
Только стандартная библиотека (Python 3.11+): ядро CLI работает без установки зависимостей.

Идентичность спеки — `<type>-<slug>` (бесконфликтна между клонами) + `uid` (uuidv7);
`seq` — необязательный порядковый алиас, выделяемый координационным сервисом.
Ресурсы — `kind:name` из реестра (`registry_doc()`: `specs/resources.md`, иначе `specs/architecture.md`);
задачи `tasks.md` парсятся (deps, resources) для графа и координации.
"""

from __future__ import annotations

import contextlib
import contextvars
import errno
import fnmatch
import hashlib
import io
import os
import posixpath
import re
import secrets
import sys
import time
from pathlib import Path
from typing import NamedTuple

from ..i18n import Languages, doc_text, tr, using

SCHEMA_VERSION = "1"

# ------------------------------------------------------------ корень и конфиг


def find_root(start: str | os.PathLike | None = None, *, exact: bool = False) -> Path | None:
    """Поиск от SDD_ROOT или вверх от cwd. Для init проверяем только сам каталог назначения."""
    env = None if exact else os.environ.get("SDD_ROOT")
    if env:
        p = Path(env).resolve()
        return p if (p / "AGENTS.md").exists() else None
    here = Path(start or os.getcwd()).resolve()
    for c in [here] if exact else [here, *here.parents]:
        if (c / "SDD" / "AGENTS.md").exists() and (c / "SDD" / "specs").is_dir():
            return c / "SDD"
        if (c / "AGENTS.md").exists() and (c / "specs").is_dir() and (c / "profiles").is_dir():
            return c
    return None


ROOT = find_root() or (Path.cwd() / "SDD")
# Раскладки: `<repo>/SDD/AGENTS.md` (sdd init) → REPO = родитель; `<repo>/AGENTS.md` + specs/ + profiles/ → REPO = ROOT.
REPO = ROOT.parent if ROOT.name == "SDD" else ROOT
SPECS_DIR = ROOT / "specs"
TEMPLATES_DIR = SPECS_DIR / "templates"
ADR_DIR = ROOT / "adr"
PRD_CORE = ROOT / "prd" / "core.md"
APPROVALS_DIR = ROOT / "approvals"
PROFILES_DIR = ROOT / "profiles"
SKILLS_DIR = ROOT / "skills"  # каталог рецептов: `skills:` профиля → файл
ARCHITECTURE = SPECS_DIR / "architecture.md"
# Замороженные каталоги SDD-корня: история чужого процесса, которую импорт хранит байт
# в байт. Список один: `validate.doc_paths` их не обходит, в `SOURCE_DIRS`,
# `spec_dirs()` и индексы они не входят — замороженное не планируется и не проверяется.
FROZEN_DIRS = ("legacy",)


def frozen_dirs() -> set[Path]:
    """Пути замороженных каталогов текущего корня (`ROOT / name`); каталога нет — пропускать нечего."""
    return {ROOT / name for name in FROZEN_DIRS}


RESOURCES_DOC = SPECS_DIR / "resources.md"
CONFIG_FILE = REPO / "sdd.toml"


def parse_config_text(text: str) -> dict:
    """Разбор текста sdd.toml — один у `config()` и у конфигурации из ревизии git (`hooks.config_at`): правила
    `[hooks]` базы MR читаются тем же разбором, что и рабочее дерево. Читатель один — `tomllib` (Python 3.11+,
    минимум пакета): второй, «упрощённый» разборщик молча расходился бы с ним на формах, которых нет в шаблоне."""
    import tomllib

    return tomllib.loads(text)


def config() -> dict:
    """sdd.toml в корне репозитория ({} если нет). Секреты — только из окружения. Под суждением коммита — sdd.toml
    дерева прогона: режим гейтов и граница истории принадлежат коммиту. Кодировка — строгий UTF-8, как у
    `Path.read_text(encoding="utf-8")`: недопустимый байт настройки — ошибка, а не заменённый символ."""
    if not exists(CONFIG_FILE):
        return {}
    with open_text(CONFIG_FILE, encoding="utf-8") as f:
        text = f.read()
    return parse_config_text(text)


def project_languages(target: Path | None = None, *, requested=None, personal=None):
    """Указанный каталог не наследует язык родителя. Отсутствие настроек в старом дереве означает ru."""
    from .. import i18n
    from ..i18n import tr

    path = CONFIG_FILE if target is None else target / "sdd.toml"
    has_config = exists(path)
    existing = has_config or is_dir(target / "SDD" if target is not None else ROOT)
    if not existing and target is not None:
        existing = find_root(target, exact=True) is not None
    try:
        if target is None:
            cfg = config()
        else:
            cfg = parse_config_text(read_text(path, encoding="utf-8")) if has_config else {}
    except (ValueError, OSError) as exc:
        with i18n.using(i18n.select(existing=existing, personal=personal)):
            raise ValueError(
                tr("language.toml", "Не удалось прочитать {path} ({reason})", path=path, reason=exc)
            ) from exc
    project = cfg.get("project", {})
    if not isinstance(project, dict):
        with i18n.using(i18n.select(existing=existing, personal=personal)):
            raise ValueError(tr("language.project", "sdd.toml должен задавать [project] как таблицу"))
    return i18n.select(existing=existing, configured=project.get("lang"), requested=requested, personal=personal)


def configured_project_name() -> str | None:
    """Имя проекта, если оно ЗАДАНО (`SDD_PROJECT` или `[project] name`), иначе None.

    Отдельный ответчик, а не правка `project_name()`: у той семь потребителей (ci_local, template, coord-сервис,
    taskcmd, mcp, ingest), и им нужно имя, которое всегда разрешается. Но у записи в ОБЩИЙ граф цена молчаливого
    умолчания другая: сборка из временного клона без `sdd.toml` создала бы на сервере мусорный граф с именем
    `sdd`. Поэтому «задано ли имя» и «каким именем пользоваться» — разные вопросы, и спрашивают их в разных
    местах."""
    return os.environ.get("SDD_PROJECT") or config().get("project", {}).get("name") or None


def project_name() -> str:
    """Namespace проекта: имя графа и проект координации. Умолчание `sdd` — для потребителей, которым имя нужно
    всегда; тот, кто ПИШЕТ в общий граф, спрашивает `configured_project_name()` и отказывается без имени."""
    return configured_project_name() or "sdd"


# ------------------------------------------------------------ платформа: чем исполняется sdd

PIN_RE = re.compile(r"^[0-9a-f]{7,40}$")
PLATFORM_GIT_BUDGET_S = 3.0  # срок на все вызовы git одной проверки: зависший git не держит хук дольше
# `git rev-parse --local-env-vars` — переменные, привязывающие git к репозиторию. Git запускает хуки проекта с
# GIT_DIR и GIT_INDEX_FILE (в linked worktree и при `commit -a` — абсолютными); с ними git чекаута платформы читал бы HEAD,
# индекс и remotes проекта.
GIT_LOCAL_ENV = (
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_CONFIG",
    "GIT_CONFIG_PARAMETERS",
    "GIT_CONFIG_COUNT",
    "GIT_OBJECT_DIRECTORY",
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_IMPLICIT_WORK_TREE",
    "GIT_GRAFT_FILE",
    "GIT_INDEX_FILE",
    "GIT_NO_REPLACE_OBJECTS",
    "GIT_REPLACE_REF_BASE",
    "GIT_PREFIX",
    "GIT_SHALLOW_FILE",
    "GIT_COMMON_DIR",
)


def platform_git_env(environ=None) -> dict:
    """Окружение git-вызовов по чекауту платформы: окружение процесса без `GIT_LOCAL_ENV` и `GIT_CONFIG_KEY_n`/`GIT_CONFIG_VALUE_n`."""
    source = os.environ if environ is None else environ
    return {
        k: v
        for k, v in source.items()
        if k.upper() not in GIT_LOCAL_ENV and not k.upper().startswith(("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_"))
    }


def _git_out(args: list[str], cwd, budget: dict | None = None) -> str | None:
    """git без сети в окружении `platform_git_env`; ошибка или нет git — None (проверка платформы не роняет команду).
    `budget` — `{"deadline": <time.monotonic>, "timed_out": bool}` одной проверки: вызов получает остаток срока, после срока не
    запускается; таймаут отмечается в `timed_out`."""
    import subprocess

    left = budget["deadline"] - time.monotonic() if budget else PLATFORM_GIT_BUDGET_S
    try:
        if left <= 0:
            raise subprocess.TimeoutExpired(["git", *args], 0)
        p = subprocess.run(
            ["git", *args],
            cwd=str(cwd),
            env=platform_git_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=left,
        )
    except subprocess.TimeoutExpired:
        if budget is not None:
            budget["timed_out"] = True
        return None
    except (OSError, subprocess.SubprocessError):
        return None
    return p.stdout if p.returncode == 0 else None


def _default_upstream(refs: str) -> str | None:
    """`refs/remotes/<remote>/<default-ветка>`: сначала цель `refs/remotes/<remote>/HEAD`, потом `main` или `master`; удалённые
    по порядку `origin`, `gitlab`, остальные по имени — устаревший `backup/main` не перебивает `gitlab/HEAD`.
    `refs` — вывод `git for-each-ref --format='%(refname) %(symref)' refs/remotes`."""
    heads: dict[str, str] = {}
    branches: dict[str, set[str]] = {}
    for line in refs.splitlines():
        parts = line.split()
        m = re.match(r"^refs/remotes/([^/]+)/(.+)$", parts[0]) if parts else None
        if not m:
            continue
        remote, branch = m.groups()
        if branch == "HEAD":
            if len(parts) > 1:
                heads[remote] = parts[1]
        else:
            branches.setdefault(remote, set()).add(branch)
    order = sorted(set(heads) | set(branches), key=lambda r: ({"origin": 0, "gitlab": 1}.get(r, 2), r))
    for remote in order:
        if remote in heads:
            return heads[remote]
    for remote in order:
        for name in ("main", "master"):
            if name in branches.get(remote, set()):
                return f"refs/remotes/{remote}/{name}"
    return None


def ci_env() -> bool:
    """`CI` задана и не выключена (`0`, `false`, `no`, `off` — не CI)."""
    return os.environ.get("CI", "").strip().lower() not in ("", "0", "false", "no", "off")


def _platform_section(cfg: dict) -> dict:
    section = cfg.get("platform", {})
    return section if isinstance(section, dict) else {}


def platform_pin(cfg: dict | None = None) -> tuple[str | None, bool]:
    """`[platform] rev` и `[platform] enforce` проекта (`cfg` — разобранный sdd.toml, по умолчанию `config()`); `enforce` — только
    булево `true`."""
    section = _platform_section(cfg if cfg is not None else config())
    rev = section.get("rev")
    return (str(rev).strip() or None) if rev is not None else None, section.get("enforce") is True


def platform_config_problems(cfg: dict | None = None) -> list[str]:
    """Значения `[platform]`, которые молча выключили бы проверку: не таблица, `enforce` не булево."""
    cfg = cfg if cfg is not None else config()
    if "platform" not in cfg:
        return []
    if not isinstance(cfg["platform"], dict):
        return [
            tr(
                "core.common.platform_config_problems.1",
                "[platform] в sdd.toml — не таблица: пин и enforce не прочитаны",
            )
        ]
    enforce = cfg["platform"].get("enforce")
    if enforce is not None and not isinstance(enforce, bool):
        return [
            tr(
                "core.common.platform_config_problems.2",
                "[platform] enforce = {enforce!r} не распознан (true или false без кавычек) — строгий режим выключен",
                enforce=enforce,
            )
        ]
    return []


def platform_state(pkg_dir=None, repo=None, cfg: dict | None = None, ci: bool | None = None) -> dict:
    """Чем исполняется `sdd` — один ответчик для `cli.main`, `sdd version` и `sdd init --no-vendor`.

    `placement`: `external` — git-корень каталога пакета не содержит корень проекта (editable-установка чужого чекаута);
    `project` — содержит (свой чекаут платформы или вендоренный `sddcp/`): отставание и правки там — обычная работа ветки;
    `none` — пакет не в git. Только для `external`: `rev` (HEAD), `dirty` (правки под каталогом пакета), `upstream` —
    `refs/remotes/<remote>/<default>`, `behind` — `rev-list --count HEAD..<upstream>` по локальным ссылкам, без fetch (в CI не
    считается); `pin_relation` — `equal` / `behind` (ревизия — предок пина) / `ahead` (пин — предок ревизии) / `diverged` /
    `unknown` (пина нет в объектах чекаута) по `rev-list --left-right --count HEAD...<pin>`; `pin_ahead` — коммитов ревизии
    сверх пина, `pin_behind` — коммитов пина, которых нет в ревизии; `pin_distance` = `pin_ahead + pin_behind`: при `diverged` —
    сумма обеих сторон (замечание gate2). Пин — только строка sha (`rev = 1234567` числом — «не распознан»). `config_problems` —
    `platform_config_problems`; `timed_out` — git не уложился в `PLATFORM_GIT_BUDGET_S`, состояние неполное.

    Git-вызовы — в окружении без локальных переменных репозитория вызывающего git (`platform_git_env`), `status` — с
    `--no-optional-locks` (индекс чужого чекаута не переписывается). Не больше пяти вызовов git на общий срок
    `PLATFORM_GIT_BUDGET_S`. Каждый вызов читает чекаут заново, состояние между вызовами не хранится: HEAD, правки под
    пакетом, ссылки upstream и объекты, среди которых ищется пин, меняются снаружи процесса (fetch, правка, переключение
    ветки), а ключ из этих входов стоил бы тех же вызовов git, что и сам ответ."""
    pkg = Path(pkg_dir) if pkg_dir else Path(__file__).resolve().parent.parent
    project = Path(repo) if repo else REPO
    ci = ci_env() if ci is None else ci
    cfg = config() if cfg is None else cfg
    pin, enforce = platform_pin(cfg)
    problems = platform_config_problems(cfg)
    pin_valid = pin is None or (isinstance(_platform_section(cfg).get("rev"), str) and bool(PIN_RE.match(pin.lower())))
    budget = {"deadline": time.monotonic() + PLATFORM_GIT_BUDGET_S, "timed_out": False}
    state = {
        "placement": "none",
        "rev": None,
        "dirty": None,
        "upstream": None,
        "behind": None,
        "pin": pin,
        "pin_valid": pin_valid,
        "pin_relation": None,
        "pin_distance": None,
        "pin_ahead": None,
        "pin_behind": None,
        "toplevel": None,
        "pkg_dir": str(pkg),
        "enforce": enforce,
        "ci": ci,
        "config_problems": problems,
        "timed_out": False,
    }
    head = (_git_out(["rev-parse", "--show-toplevel", "HEAD"], pkg, budget) or "").split("\n")
    if len(head) >= 2 and head[0].strip() and head[1].strip():
        top = Path(head[0].strip()).resolve()
        try:
            inside = project.resolve() == top or top in project.resolve().parents
        except OSError:
            inside = False
        state.update(toplevel=str(top), rev=head[1].strip(), placement="project" if inside else "external")
    if state["placement"] == "external":
        top = Path(state["toplevel"])
        status = _git_out(["--no-optional-locks", "status", "--porcelain", "--", str(pkg)], top, budget)
        state["dirty"] = bool(status.strip()) if status is not None else None
        refs = _git_out(["for-each-ref", "--format=%(refname) %(symref)", "refs/remotes"], top, budget)
        state["upstream"] = _default_upstream(refs or "")
        if state["upstream"] and not ci:
            count = (_git_out(["rev-list", "--count", f"HEAD..{state['upstream']}"], top, budget) or "").strip()
            state["behind"] = int(count) if count.isdigit() else None
        if pin and pin_valid:
            parts = (_git_out(["rev-list", "--left-right", "--count", f"HEAD...{pin}"], top, budget) or "").split()
            if len(parts) == 2 and all(x.isdigit() for x in parts):
                ahead, behind = int(parts[0]), int(parts[1])
                state.update(
                    pin_ahead=ahead,
                    pin_behind=behind,
                    pin_distance=ahead + behind,
                    pin_relation=(
                        "equal"
                        if not ahead and not behind
                        else "behind"
                        if not ahead
                        else "ahead"
                        if not behind
                        else "diverged"
                    ),
                )
            elif not budget["timed_out"]:
                state["pin_relation"] = "unknown"
    state["timed_out"] = budget["timed_out"]
    return state


def platform_warnings(state: dict) -> list[str]:
    """Строки предупреждения `cli.main` (без префикса `[warn] платформа: `), не больше одной на случай: нераспознанная настройка
    `[platform]`, git не уложился в срок, расхождение с пином, пин неизвестен или не распознан, отставание чекаута, правки под
    пакетом; `none` с пином — «ревизия неизвестна»."""
    pin = state.get("pin")
    out: list[str] = list(state.get("config_problems") or [])
    if state.get("timed_out"):
        out.append(
            tr(
                "core.common.platform_warnings.1",
                "git чекаута платформы не ответил за {PLATFORM_GIT_BUDGET_S:g} с — сверка неполная",
                PLATFORM_GIT_BUDGET_S=PLATFORM_GIT_BUDGET_S,
            )
        )
    if state.get("placement") == "none":
        return out + (
            [
                tr(
                    "core.common.platform_warnings.2",
                    "ревизия платформы неизвестна (пакет не в git) — пин не сверить",
                )
            ]
            if pin and not state.get("timed_out")
            else []
        )
    if state.get("placement") != "external":
        return []
    top, rev7, pin7 = state.get("toplevel"), (state.get("rev") or "")[:7], (pin or "")[:7]
    if pin and not state.get("pin_valid"):
        out.append(
            tr(
                "core.common.platform_warnings.3",
                "пин платформы «{pin}» не распознан ([platform] rev — строка sha из 7–40 hex) — сверка пропущена",
                pin=pin,
            )
        )
    rel, dist = state.get("pin_relation"), state.get("pin_distance")
    if rel == "behind":
        out.append(
            tr(
                "core.common.platform_warnings.4",
                "ревизия {rev7} отстаёт от пина {pin7} на {dist} коммит(ов) — git -C {top} pull или sdd version --pin",
                rev7=rev7,
                pin7=pin7,
                dist=dist,
                top=top,
            )
        )
    elif rel == "ahead":
        out.append(
            tr(
                "core.common.platform_warnings.5",
                "ревизия {rev7} впереди пина {pin7} на {dist} коммит(ов) — sdd version --pin, если так задумано",
                rev7=rev7,
                pin7=pin7,
                dist=dist,
            )
        )
    elif rel == "diverged":
        out.append(
            tr(
                "core.common.platform_warnings.6",
                "ревизия {rev7} разошлась с пином {pin7}: {dist} коммит(ов) расхождения ({value4} своих, {value5} пина) "
                "— git -C {top} pull или sdd version --pin",
                rev7=rev7,
                pin7=pin7,
                dist=dist,
                value4=state.get("pin_ahead"),
                value5=state.get("pin_behind"),
                top=top,
            )
        )
    elif rel == "unknown":
        out.append(
            tr(
                "core.common.platform_warnings.7",
                "пин {pin7} неизвестен чекауту {top} — git -C {top} fetch",
                pin7=pin7,
                top=top,
            )
        )
    if state.get("behind"):
        upstream = str(state.get("upstream") or "").replace("refs/remotes/", "")
        out.append(
            tr(
                "core.common.platform_warnings.8",
                "чекаут {top} отстаёт от {upstream} на {behind} коммит(ов) по локальным ссылкам — git -C {top} pull",
                top=top,
                upstream=upstream,
                behind=state["behind"],
            )
        )
    if state.get("dirty"):
        out.append(
            tr(
                "core.common.platform_warnings.9",
                "незакоммиченные правки в {value1} — ревизия {rev7} не описывает исполняемый код",
                value1=state.get("pkg_dir"),
                rev7=rev7,
            )
        )
    return out


def set_platform_pin(config_file: Path, rev: str) -> None:
    """`[platform] rev = "<rev>"` в sdd.toml: строка `rev` существующей секции заменяется, секция без неё получает строку, иначе
    секция дописывается в конец. Прочие строки, комментарии, переводы строк (CRLF) и BOM — байт в байт.
    Заголовок `[[…]]` — тоже смена секции; `platform` точечным ключом или inline-таблицей — ValueError. Текст,
    который не разбирается в `[platform] rev = <rev>`, не пишется — ValueError; файл остаётся как был."""
    path = Path(config_file)
    raw = path.read_bytes()
    bom = b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b""
    text = raw[len(bom) :].decode("utf-8")
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.split(nl)
    section, start, new = "", None, None
    for i, line in enumerate(lines):
        header = re.match(r"^\s*(\[\[?)([^\[\]]+)\]\]?\s*(#.*)?$", line)
        if header:
            name = header.group(2).strip()
            section = name if header.group(1) == "[" else f"[[{name}]]"
            if section == "platform" and start is None:
                start = i
            continue
        if not section and re.match(r"^\s*platform\s*[.=]", line):
            raise ValueError(
                tr(
                    "core.common.set_platform_pin.1",
                    "platform задан точечным ключом или inline-таблицей — впишите [platform] rev вручную",
                )
            )
        if section == "platform" and re.match(r"^\s*rev\s*=", line):
            lines[i] = f'rev = "{rev}"'
            new = nl.join(lines)
            break
    if new is None and start is not None:
        lines.insert(start + 1, f'rev = "{rev}"')
        new = nl.join(lines)
    if new is None:
        body = text if not text or text.endswith(nl) else text + nl
        new = f'{body}{nl if body else ""}[platform]{nl}rev = "{rev}"{nl}'
    unreadable = _pin_readback_error(new, rev)
    if unreadable:
        raise ValueError(
            tr(
                "core.common.set_platform_pin.2",
                "после записи sdd.toml не читается как [platform] rev ({unreadable}) — впишите пин вручную",
                unreadable=unreadable,
            )
        )
    path.write_bytes(bom + new.encode("utf-8"))


def _pin_readback_error(text: str, rev: str) -> str | None:
    """Почему текст sdd.toml после `set_platform_pin` не даёт `[platform] rev = <rev>`; None — даёт."""
    try:
        parsed = parse_config_text(text)
    except ValueError as exc:
        return str(exc)
    got = _platform_section(parsed).get("rev")
    return None if got == rev else f"rev = {got!r}"


def gates_mode(cfg: dict | None = None) -> str:
    """approvals (записи `sdd approve`) | mr (гейт = смерженный MR, CODEOWNERS)."""
    mode = os.environ.get("SDD_GATES_MODE") or (config() if cfg is None else cfg).get("gates", {}).get("mode")
    return "mr" if str(mode).lower() == "mr" else "approvals"


LEGACY_UNTIL_KEY = "[gates] legacy_until"
FULL_SHA_RE = re.compile(r"[0-9a-fA-F]{40}|[0-9a-fA-F]{64}")


def gates_legacy_until() -> str | None:
    """Граница истории приёмки проекта: `[gates] legacy_until` его `sdd.toml` — последний коммит, до которого
    гейты ставились не через MR. Гейт-коммит, достижимый из него включительно, — история и не перепроверяется.

    Это факт ПРОЕКТА, поэтому у продукта нет значения по умолчанию: ключа нет — судится каждый гейт (проект,
    начавший в режиме mr, истории без приёмки не имеет). Читается при каждом вызове, а не при импорте: смена
    проекта или его `sdd.toml` видна сразу. Пустая строка — то же, что ключа нет."""
    value = config().get("gates", {}).get("legacy_until")
    text = str(value).strip() if value is not None else ""
    return text or None


def full_sha_problem(key: str, value: str) -> str | None:
    """None — значение в форме полного sha коммита (40 hex; 64 для репозитория sha256); иначе ошибка с именем
    ключа. Сокращённый sha — не форма, а риск: префикс совпадает и с началом другого коммита того же проекта,
    а граница, которая молча указывает не туда, хуже границы, которой нет."""
    if FULL_SHA_RE.fullmatch(value or ""):
        return None
    return tr(
        "core.common.full_sha_problem.1",
        "{key} = {value!r}: нужен полный sha коммита (40 знаков hex, 64 — в репозитории sha256); сокращённый совпал "
        "бы и с началом другого коммита проекта",
        key=key,
        value=value,
    )


DSN_VAR_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
_DSN_WARNED: set[str] = set()


def coord_dsn(warn: bool = False) -> str | None:
    """DSN координационного хранилища: SDD_COORD_DSN → sdd.toml [coord].dsn → None.

    `warn=True` передаёт ВЫЗЫВАЮЩИЙ, которому координация НУЖНА,
    и критерий «нужна» один: без координации ИСХОД шага меняется — не сделан резерв, не опубликовано
    событие, не снята лиза. Шаг, который при отсутствии DSN просто пропускает необязательное действие,
    молчит: предупреждение в штатной ситуации — то, из-за чего перестают читать предупреждения
    (хукам на checkout/branch, например, координация не нужна вовсе).

    Текст и дедупликация остаются ЗДЕСЬ, а не переезжают в четырнадцать вызовов: иначе появился бы
    второй источник формулировки, и они разошлись бы — как расходятся любые две копии одного ответа.

    Значение из `sdd.toml` раскрывает `${VAR}` из окружения процесса: пароль в конфиге
    не хранится, а нераскрытая переменная — это НЕ повод молча уйти в другой контур.
    Такой DSN считается незаданным: `None` и одно предупреждение на процесс — обычно это `COORD_PASSWORD`.
    Умолчание на стенд здесь опасно: копия, чей контур — сервер команды, при пустой переменной молча писала бы
    гейты и лизы в локальный стенд, и на сервере их никто бы не увидел."""
    env = os.environ.get("SDD_COORD_DSN")
    if env:
        return env
    raw = config().get("coord", {}).get("dsn") or None
    if not raw:
        return None
    missing = sorted({m.group(1) for m in DSN_VAR_RE.finditer(raw) if not os.environ.get(m.group(1))})
    if missing:
        key = ",".join(missing)
        if warn and key not in _DSN_WARNED:
            _DSN_WARNED.add(key)
            # Путь документа платформы здесь стоять не может: этот код исполняется у КАЖДОГО проекта, а
            # документов о контуре платформы шаблон не везёт — совет указывал бы в пустоту. Называем то,
            # что есть у любого проекта: переменную и способ её подать.
            print(
                tr(
                    "core.common.coord_dsn.1",
                    "[warn] координация не настроена: в [coord] dsn не задана переменная {value1} (переменные контура — "
                    "в окружении оболочки, CLI их сам не читает: set -a; . ./.env; set +a)",
                    value1=", ".join(missing),
                ),
                file=sys.stderr,
            )
        return None
    return DSN_VAR_RE.sub(lambda m: os.environ[m.group(1)], raw)


def coord_contour(dsn: str | None = None) -> str | None:
    """Адрес для диагностики только из однозначного URI с пользователем."""
    from urllib.parse import parse_qsl, urlsplit

    dsn = dsn if dsn is not None else coord_dsn()
    if not dsn or dsn.count("@") != 1 or re.search(r"\s", dsn):
        return None
    try:
        uri = urlsplit(dsn)
        if uri.scheme not in ("postgres", "postgresql") or not uri.username or not uri.hostname:
            return None
        if any(k in ("host", "hostaddr", "port", "service") for k, _ in parse_qsl(uri.query, keep_blank_values=True)):
            return None
        endpoint = uri.netloc.partition("@")[2]
        if not re.fullmatch(r"(?:[\w.-]+|\[[0-9a-fA-F:.]+\])(?::[0-9]+)?", endpoint) or uri.port == 0:
            return None
        return endpoint
    except ValueError:
        return None


def announce_contour(prefix: str | None = None, stream=None) -> None:
    """Печатает контур одной строкой (по умолчанию в stderr: stdout координационных команд — JSON)."""
    contour = coord_contour()
    if contour:
        if prefix is None:
            prefix = tr("core.common.announce_contour.1", "координация")
        print(f"[contour] {prefix}: {contour}", file=stream or sys.stderr)


_GRAPH_WARNED: set[str] = set()


def graph_hint() -> str:
    return tr(
        "core.common.module.1",
        "адрес — [graph] своего sdd.toml (стенд — без ключа password; сервер — ключ-ссылка ${FALKOR_PASSWORD} и "
        "пароль в окружении сессии, .env); запись — из копии, где она включена: sdd graph enable",
    )


STAND_GRAPH = ("127.0.0.1", 6379)  # умолчание ТЕСТОВ (конформанс, ci-local), не конфигурации


def _graph_from_config() -> tuple[tuple[str, int, str | None] | None, str | None]:
    """Контур графа из `[graph]` sdd.toml: `(host, port, password)` и причина, если его нет. `password` — ссылка
    `${VAR}` (пароль в файле не хранится); нераскрытая или пустая переменная — контура нет."""
    g = config().get("graph", {}) or {}
    host, port = g.get("host"), g.get("port")
    if not host or not port:
        return None, tr("core.common._graph_from_config.1", "в sdd.toml нет [graph] host/port")
    raw = g.get("password")
    if raw in (None, ""):
        return (str(host), int(port), None), None
    raw = str(raw)
    missing = sorted({m.group(1) for m in DSN_VAR_RE.finditer(raw) if not os.environ.get(m.group(1))})
    if missing:
        return None, tr(
            "core.common._graph_from_config.2",
            "в [graph] password не задана переменная {value1}",
            value1=", ".join(missing),
        )
    return (str(host), int(port), DSN_VAR_RE.sub(lambda m: os.environ[m.group(1)], raw)), None


def _graph_address() -> tuple[tuple[str, int, str | None] | None, str | None]:
    """АДРЕС графа и причина, если его нет. `FALKOR_HOST`/`FALKOR_PORT` окружения старше `[graph]`, пароль тогда —
    `FALKOR_PASSWORD`, если задан; иначе host/port/password из `[graph]` с раскрытием `${VAR}`. Разрешения писать
    адрес не даёт: его даёт метка копии."""
    env_host, env_port = os.environ.get("FALKOR_HOST"), os.environ.get("FALKOR_PORT")
    if env_host or env_port:
        g = config().get("graph", {}) or {}
        return (
            env_host or str(g.get("host") or STAND_GRAPH[0]),
            int(env_port or g.get("port") or STAND_GRAPH[1]),
            os.environ.get("FALKOR_PASSWORD") or None,
        ), None
    return _graph_from_config()


def _graph_answer(for_write: bool) -> tuple[tuple[str, int, str | None] | None, str | None, str | None]:
    """Единственный источник ответчиков графа: (контур или None, вид причины — «адрес» | «метка» | None, её текст).
    Сторона записи спрашивает адрес и метку копии, сторона чтения — только адрес."""
    address, reason = _graph_address()
    if address is None:
        return None, "адрес", reason or tr("core.common._graph_answer.2", "контур графа не задан")
    refusal = _graph_write_refusal() if for_write else None
    if refusal:
        return None, "метка", refusal
    return address, None, None


def graph_contour(*, for_write: bool = True) -> tuple[str, int, str | None] | None:
    """Контур графа — куда идёт команда графа и с каким паролем; по умолчанию сторона записи. Причина вида «адрес»
    печатается в stderr один раз на процесс: настройка не та, и это стоит сказать. Причина вида «метка» не
    печатается: копия без включённой записи — штатное состояние, а не тревога."""
    contour, kind, reason = _graph_answer(for_write)
    if kind == "адрес" and reason not in _GRAPH_WARNED:
        _GRAPH_WARNED.add(reason)
        print(
            tr(
                "core.common.graph_contour.2",
                "[warn] граф не настроен: {reason} ({GRAPH_HINT})",
                reason=reason,
                GRAPH_HINT=graph_hint(),
            ),
            file=sys.stderr,
        )
    return contour


def graph_configured() -> bool:
    """Можно ли писать граф отсюда — публичный МОЛЧАЛИВЫЙ предикат стороны записи над тем же источником, что у
    `graph_contour()`: спросить и не пожаловаться."""
    return _graph_answer(True)[0] is not None


def graph_refusal() -> tuple[str, str] | None:
    """Почему сторона записи отвечает «нет»: (вид — «адрес» | «метка», текст) либо None. Молчит. Потребитель
    ветвится по ВИДУ, а не по тексту причины."""
    contour, kind, reason = _graph_answer(True)
    return (
        None
        if contour is not None
        else (kind or "адрес", reason or tr("core.common.graph_refusal.2", "контур графа не задан"))
    )


def graph_unconfigured_reason() -> str:
    """Текст причины стороны записи для отказа потребителя: сначала причина адреса, затем причина метки."""
    refusal = graph_refusal()
    return refusal[1] if refusal else tr("core.common.graph_unconfigured_reason.1", "контур графа не задан")


def stand_key_port(var: str) -> int | None:
    """Порт ЛОКАЛЬНОГО стенда этого проекта из ключа `[stand]` sdd.toml (`COORD_PORT` → `coord_port`, `GRAPH_PORT` →
    `graph_port`); ключа нет — None, и тесты остаются на литерале продукта: у платформы ключа нет.

    Ключ описывает ПОРТ, а не адрес: пользователь, пароль и база стенда — умолчание продукта, хост — 127.0.0.1.
    `[coord] dsn` и `[graph]` для тестов не читаются — они вправе смотреть на сервер команды.
    Значение не номер порта — ValueError с именем ключа: испорченный ключ не уводит тесты на литерал молча."""
    from .template import STAND_KEYS, STAND_SECTION

    stand = config().get(STAND_SECTION)
    key = STAND_KEYS[var]
    if not isinstance(stand, dict) or key not in stand:
        return None
    value = stand[key]
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 65535:
        raise ValueError(
            tr(
                "core.common.stand_key_port.1",
                "sdd.toml [{STAND_SECTION}] {key} = {value!r} — не номер порта (целое от 1 до 65535)",
                STAND_SECTION=STAND_SECTION,
                key=key,
                value=value,
            )
        )
    return value


def stand_graph_contour() -> tuple[str, int, str | None]:
    """Контур графа для ТЕСТОВ (конформанс C24, очистка ci_local): `FALKOR_HOST`/`FALKOR_PORT`, без них — порт
    стенда из ключа `[stand]` sdd.toml проекта, без ключа — литерал стенда; пароля у стенда нет. `[graph]` не
    читается — как `STAND_DSN` у координации: иначе после перевода toml на сервер локальный конформанс писал бы
    `ConformanceProbe` в серверный граф."""
    env_host, env_port = os.environ.get("FALKOR_HOST"), os.environ.get("FALKOR_PORT")
    if env_host or env_port:
        return (env_host or STAND_GRAPH[0], int(env_port or STAND_GRAPH[1]), os.environ.get("FALKOR_PASSWORD") or None)
    key_port = stand_key_port("GRAPH_PORT")
    return (STAND_GRAPH[0], key_port if key_port is not None else STAND_GRAPH[1], None)


# ------------------------------------------- метка записи графа
#
# Адрес графа (`[graph]`, `FALKOR_*`) едет с каждой копией дерева: клон, worktree, архив несут `sdd.toml`. Поэтому
# РАЗРЕШЕНИЕ писать граф живёт не в адресе, а в метке копии — файле вне git, привязанном к пути копии и машине.
# Метка читается от корня копии в момент вызова; окружения она не читает.

GRAPH_MARKER = ".sdd/graph-enabled"


def _graph_marker_path() -> Path:
    return CONFIG_FILE.parent / GRAPH_MARKER


def _copy_identity() -> tuple[str, str]:
    """(корень копии, имя машины) — то, что метка записывает и с чем сверяется. Корень — каталог `sdd.toml`,
    без символических ссылок и регистра пути там, где файловая система к регистру безразлична."""
    import socket

    return os.path.normcase(os.path.realpath(CONFIG_FILE.parent)), socket.gethostname()


def _read_graph_marker() -> dict[str, str] | None:
    """Поля метки (`root`, `host`) либо None, если метки нет. Метка — состояние копии, а не коммита: она вне git и
    читается с диска и под суждением коммита."""
    path = _graph_marker_path()
    if not path.is_file():
        return None
    fields = {}
    for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        key, sep, value = line.partition("=")
        if sep:
            fields[key.strip()] = value.strip()
    return fields


def _graph_write_refusal() -> str | None:
    """Почему ЭТА копия не может писать граф, либо None. Каждая причина называет `sdd graph enable`."""
    marker = _read_graph_marker()
    if marker is None:
        return tr("core.common._graph_write_refusal.1", "запись графа в этой копии не включена — sdd graph enable")
    root, host = _copy_identity()
    if marker.get("root") != root:
        return tr(
            "core.common._graph_write_refusal.2",
            "метка записи графа — от другой копии ({value1}); в этой: sdd graph enable",
            value1=marker.get("root") or "?",
        )
    if marker.get("host") != host:
        return tr(
            "core.common._graph_write_refusal.3",
            "метка записи графа — с другой машины ({value1}); на этой: sdd graph enable",
            value1=marker.get("host") or "?",
        )
    return None


def _graph_marker_ignored() -> bool | None:
    """Игнорирует ли git путь метки: да или нет; None — спросить нечем (git нет или каталог ещё не репозиторий)."""
    root = CONFIG_FILE.parent
    if (_git_out(["rev-parse", "--is-inside-work-tree"], root) or "").strip() != "true":
        return None
    return _git_out(["check-ignore", "-q", "--", GRAPH_MARKER], root) is not None


def enable_graph() -> tuple[str, str | None]:
    """Включить запись графа из этой копии: метка с корнем и машиной. Ответ — строка stdout и предупреждение для
    stderr либо None. Своя метка не переписывается; метка другой копии или машины переписывается на свою."""
    root, host = _copy_identity()
    marker = _read_graph_marker()
    if marker is not None and marker.get("root") == root and marker.get("host") == host:
        return tr(
            "core.common.enable_graph.1", "запись графа уже включена: {root} на машине {host}", root=root, host=host
        ), None
    path = _graph_marker_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"root={root}\nhost={host}\n", encoding="utf-8", newline="\n")
    warning = None
    if _graph_marker_ignored() is False:
        warning = tr(
            "core.common.enable_graph.2",
            "[warn] метка {GRAPH_MARKER} не игнорируется git — добавьте .sdd/ в .gitignore; закоммиченная метка в "
            "клоне встанет на другой путь и откажет по корню",
            GRAPH_MARKER=GRAPH_MARKER,
        )
    return (
        tr(
            "core.common.enable_graph.3",
            "запись графа включена: {root} на машине {host}; метка {GRAPH_MARKER}, снять — sdd graph disable",
            root=root,
            host=host,
            GRAPH_MARKER=GRAPH_MARKER,
        ),
        warning,
    )


def disable_graph() -> str:
    """Выключить запись графа из этой копии: снять метку. Без метки — сказать, что снимать нечего."""
    path = _graph_marker_path()
    if not path.is_file():
        return tr("core.common.disable_graph.1", "запись графа не была включена — снимать нечего")
    path.unlink()
    return tr(
        "core.common.disable_graph.2", "запись графа выключена: метка {GRAPH_MARKER} снята", GRAPH_MARKER=GRAPH_MARKER
    )


# ------------------------------------------- bash для shell-прогонов

# Срок на `bash --version`: не отвечающий bash даёт «не найден» с причиной, а не зависший прогон.
BASH_VERSION_BUDGET_S = 5.0
# Что делать, когда GNU bash не нашёлся. Текст один на все места: тесты по нему ПРОПУСКАЮТСЯ, `sdd test`
# по нему отдаёт rc 2. Механизмы разные, причина одна — расхождение возникает именно между ними.


def git_bash_hint() -> str:
    return tr("core.common.module.2", "на Windows его даёт Git Bash (например C:/Program Files/Git/usr/bin/bash.exe)")


def gnu_bash_found() -> tuple[str | None, str]:
    """`(путь, причина)` для GNU bash — один ответчик на все места, где запускается shell-скрипт.

    Путь абсолютный либо `None`; причина пуста ровно тогда, когда путь есть. Найденное принимается ТОЛЬКО
    если `bash --version` называет `GNU bash`: признак — ОТВЕТ инструмента, а не расположение файла.
    Проверять «лежит рядом с git» нельзя: в установке Git для Windows `bash` лежит в `Git/usr/bin`, а `git` —
    в `Git/mingw64/bin`, то есть такая проверка отказала бы там, где всё в порядке.

    Ответ НЕ кэшируется намеренно. Кэш сделал бы подменённый в тесте `shutil.which` невидимым для всех
    следующих тестов — то есть тест проходил бы, не проверив ничего; а цена честного ответа — один
    `bash --version` (около 15 мс) на каждый вызов, и вызовов за прогон десятки, не тысячи.
    """
    import shutil
    import subprocess

    found = shutil.which("bash")
    if not found:
        return None, tr(
            "core.common.gnu_bash_found.1",
            "GNU bash не найден — {GIT_BASH_HINT}; запустите скрипт вручную",
            GIT_BASH_HINT=git_bash_hint(),
        )
    try:
        p = subprocess.run(
            [found, "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=BASH_VERSION_BUDGET_S,
        )
    except subprocess.TimeoutExpired:
        return None, (
            tr(
                "core.common.gnu_bash_found.2",
                "{found} не ответил на `--version` за {BASH_VERSION_BUDGET_S:g} с, GNU bash не подтверждён — "
                "{GIT_BASH_HINT}; запустите скрипт вручную",
                found=found,
                BASH_VERSION_BUDGET_S=BASH_VERSION_BUDGET_S,
                GIT_BASH_HINT=git_bash_hint(),
            )
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return None, (
            tr(
                "core.common.gnu_bash_found.3",
                "{found} не запускается ({value2}), GNU bash не подтверждён — {GIT_BASH_HINT}; запустите скрипт вручную",
                found=found,
                value2=type(exc).__name__,
                GIT_BASH_HINT=git_bash_hint(),
            )
        )
    out = (p.stdout or "") + (p.stderr or "")
    if "GNU bash" not in out:
        first = (out.strip().splitlines() or [""])[0]
        # Причина называет, ЧТО нашлось: иначе отказ читался бы как «bash нет» при наличии файла.
        return None, (
            tr(
                "core.common.gnu_bash_found.4",
                "найден {found}, но это не GNU bash ({value2}) — {GIT_BASH_HINT}; запустите скрипт вручную",
                found=found,
                value2=first or tr("core.common.unknown_version", "версия не названа"),
                GIT_BASH_HINT=git_bash_hint(),
            )
        )
    return found, ""


def gnu_bash() -> str | None:
    """Абсолютный путь к GNU bash либо `None` (подробности и причина — `gnu_bash_found`)."""
    return gnu_bash_found()[0]


def gnu_bash_reason() -> str:
    """Причина, по которой GNU bash не годится; пустая строка — годится."""
    return gnu_bash_found()[1]


# ---------------------------------------------------------------- константы

SPEC_TYPES = ("quick", "feat", "ai", "fix", "refactor", "infra", "arch", "analysis", "ops")
TYPE_TO_TEMPLATE = {
    "quick": "quick",
    "feat": "feature",
    "ai": "ai-feature",
    "fix": "bugfix",
    "refactor": "refactor",
    "infra": "infrastructure",
    "arch": "architecture",
    "analysis": "analysis",
    "ops": "ops",
}
TYPE_TO_CLASS = {
    "quick": "quick",
    "feat": "dev",
    "ai": "dev",
    "fix": "dev",
    "refactor": "dev",
    "infra": "devops",
    "arch": "architecture",
    "analysis": "analysis",
    "ops": "ops",
}
CLASSES = ("quick", "dev", "devops", "architecture", "analysis", "ops")

SPEC_DIR_RE = re.compile(rf"^(?P<type>{'|'.join(SPEC_TYPES)})-(?P<slug>[a-z0-9][a-z0-9-]*)$")
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
STATUSES = ("draft", "in-review", "approved", "done", "dropped")
PLACEHOLDER_RE = re.compile(r"\{\{[A-Za-z0-9_]+\}\}")
REQ_LITERAL_RE = re.compile(r"\b(?:REQ|NFR|AIQ)-NN\b")
# Вид id требования — ОДИН ответчик на весь процесс: в копиях знание расходится — разбор, не знающий `AIQ`,
# не сделал бы строки `AIQ-NN` узлами графа, хотя `validate` и `remark` их принимают. Копии не
# синхронизируются, а не заводятся: синхронизация снова разойдётся. `REQ_KINDS` отдельно, потому что
# перекрёстные ссылки собираются из него же (`<spec>#<вид>-<номер>`), а не переписывают перечисление своей строкой.
REQ_KINDS = ("REQ", "NFR", "AIQ")
REQ_ROW_RE = re.compile(rf"^(?:{'|'.join(REQ_KINDS)})-\d+$")
# Ссылку с буквенным суффиксом читаем целиком для диагностики, но не признаём её числовую часть ссылкой.
REQ_CANDIDATE = rf"(?:{'|'.join(REQ_KINDS)})-\d+(?:[^\W\d_]\w*)?"
REQ_REF_SUFFIX = rf"#((?:{'|'.join(REQ_KINDS)})-\d+)\b"  # хвост ссылки на требование: <spec-id> + это


def strip_code(text: str) -> str:
    """Текст без блоков кода: fenced (```…```) и inline (`…`). Пример кода в спеке — законный жанр, и
    упоминание шаблона внутри него не является незаполненным шаблоном.

    Три проверки одной строки — плейсхолдеры в фигурных скобках, `[NEEDS CLARIFICATION]` и `REQ-NN` — читают
    ОДИН текст: по разному тексту они расходятся, и fenced-блок или inline-код дают ложные отказы гейта на
    живых спеках. Живёт в `common`, а не в `validate`, потому что тот же вопрос задают `parse_tasks`, стражи
    таблиц, pre-commit и сборка графа."""
    text = re.sub(r"```.*?(?:```|\Z)", "", text, flags=re.S)  # незакрытый блок — до конца документа
    return re.sub(r"`[^`\n]*`", "", text)


def strip_html_comments(text: str) -> str:
    """Текст без HTML-комментариев (`<!-- … -->`; незакрытый — до конца документа, как у незакрытого fenced).

    Отдельный ответчик, а НЕ расширение `strip_code`: на той висят `unfilled_findings` → `is_unfilled`, то есть
    гейт `approve`, `check_placeholders`, разбор задач и стражи таблиц. Научи `strip_code` резать комментарии — и
    закомментированная строка станет «заполненной» для них всех: тихое ослабление приёмки вместо починки.

    Нужен там, где комментарий — не текст документа. Сборка графа не строит рёбра по ссылке внутри
    `<!-- … -->`: `adr/нет-такого.md` в комментарии плана дал бы БИТУЮ ссылку и код возврата 1 на инертном
    тексте. Разбор строк прогона не засчитывает `review ok` из комментария журнала. У обоих вопросов один
    ответчик."""
    return re.sub(r"<!--.*?(?:-->|\Z)", "", text, flags=re.S)


def prose_of(text: str) -> str:
    """Проза документа: без блоков кода и без HTML-комментариев — то, по чему собираются ссылки графа."""
    return strip_html_comments(strip_code(text))


def unfilled_findings(text: str) -> list[str]:
    """Что в тексте не заполнено — **единственный** ответчик на этот вопрос. Код (fenced и inline) вырезается,
    затем ищутся плейсхолдеры в двойных фигурных скобках, `[NEEDS CLARIFICATION]` и литералы
    `REQ-NN`/`NFR-NN`/`AIQ-NN`. Гейт (`approve`), валидатор (`check_placeholders`), разбор задач и все стражи
    шаблонных строк зовут эту функцию: у двух ответчиков с разными правилами пример кода проходил бы `validate`
    и получал отказ гейта, а задача с примером `{{slug}}` в inline-коде исчезала бы из `ready()` как
    «плейсхолдер»."""
    prose = strip_code(text)
    found = PLACEHOLDER_RE.findall(prose)
    if "[NEEDS CLARIFICATION" in prose:
        found.append("[NEEDS CLARIFICATION]")
    found += REQ_LITERAL_RE.findall(prose)  # литералы REQ-NN/NFR-NN/AIQ-NN — тоже незаполненные плейсхолдеры
    return found


PKG_TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "template"


def template_of(path: Path) -> Path | None:
    """Шаблон, экземпляром которого является документ, — или `None`, если документ ничьим экземпляром не является.

    Сегодня в наборе один: инструкции агенту (`ROOT/AGENTS.md`) делаются из `sddcp/template/SDD/AGENTS.md`.
    Словарь берётся из шаблона ПАКЕТА, а не из `SDD/AGENTS.TEMPLATE.md`: в проекте, созданном `sdd init`,
    второго файла нет вовсе, а шаблон пакета едет с кодом, и его совпадение с
    платформенной копией держит `sdd template check`. Функция, а не константа: `ROOT` подменяется в тестах."""
    instances = {ROOT / "AGENTS.md": PKG_TEMPLATE_DIR / "SDD" / "AGENTS.md"}
    for doc, tmpl in instances.items():
        try:
            same = path.resolve() == doc.resolve()
        except OSError:
            same = False
        if same:
            return tmpl if tmpl.exists() else None
    return None


def template_slots(path: Path) -> set[str]:
    """Словарь слотов ТОГО шаблона, из которого сделан документ (пусто — документ не экземпляр шаблона)."""
    tmpl = template_of(path)
    return set(PLACEHOLDER_RE.findall(read_package_text(tmpl))) if tmpl else set()


def slot_findings(path: Path) -> list[str]:
    """Незаполненные слоты СВОЕГО шаблона в документе-экземпляре — где угодно в тексте, включая инлайн-код.

    Второй ответчик рядом с `unfilled_findings`, а не его расширение: тот спрашивают гейт, разбор задач,
    стражи таблиц и сборка графа, и он отвечает по ФОРМЕ («виден ли токен читателю» — код вырезан
    `strip_code`, чтобы пример кода не давал ложных отказов). Движение там двигает всех
    четырёх, поэтому вопрос задаётся другой: «обязан ли ЭТОТ документ не содержать слотов СВОЕГО шаблона».

    По виду токена различать нельзя: документы со статусом `approved`/`done` цитируют те же имена в верхнем
    регистре, и правило «верхний регистр в коде одобренного документа — находка»
    остановило бы каждый коммит в дереве (pre-commit валидация общерепозиторная). Поэтому различитель —
    принадлежность словарю: в требованиях спеки `{{LINT_COMMAND}}` остаётся цитатой, в инструкциях — полем.

    Если шаблон пакета пропадёт, ответ станет пустым молча; ловит это модульный тест на синтетическом
    экземпляре."""
    slots = template_slots(path)
    if not slots:
        return []
    text = read_text(path)
    return [slot for slot in PLACEHOLDER_RE.findall(text) if slot in slots]


def is_unfilled(text: str) -> bool:
    """Страж шаблонной строки: `True`, если в строке остался незаполненный шаблон. Тот же ответчик, что у гейта,
    — стражи таблиц, ссылок и front matter не держат своего правила (сырое `in` по двойным скобкам), иначе
    пример кода в ячейке или строка `{{ x }}` получали бы у них другой ответ, чем у `validate`."""
    return bool(unfilled_findings(text))


CORE_ID_RE = re.compile(r"^(KPI|PS|NG|AP|CON|RISK|OQ)-\d+$")

RESOURCE_KINDS = ("cmp", "db", "env", "pipeline", "secret", "system", "doc", "data", "contract", "service")
RESOURCE_RE = re.compile(rf"^(?P<kind>{'|'.join(RESOURCE_KINDS)}):(?P<name>[a-z0-9][a-z0-9-]*)$")

TASK_RE = re.compile(
    r"^\s*- \[(?P<done>[ xX])\]\s+(?P<id>T-\d+)\s+"
    r"(?:\[(?P<prio>P\d)\]\s+)?(?P<rest>.+)$"
)
TASK_REQ_RE = re.compile(rf"(?:→|->)\s*({REQ_CANDIDATE}(?:\s*,\s*{REQ_CANDIDATE})*)")
TASK_DEPS_RE = re.compile(r"\(deps:\s*([^)]*)\)")
TASK_RES_RE = re.compile(r"\(resources:\s*([^)]*)\)")


# ------------------------------------------------------------------ утилиты


def setup_stdout() -> None:
    """UTF-8 вывод на любой консоли (Windows cp1251 иначе падает на «→»)."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


# ------------------------------------------------------------ дерево, которое судит прогон
#
# В коммит уходит индекс, а не рабочее дерево. Суждение коммита читает документы из индекса, который git дал хуку;
# любая другая команда — с диска. Источник один на прогон и лежит в слоте `_TREE`: None — диск, иначе `IndexTree`.
# Чтения и перечни, которыми судится коммит, идут через функции ниже, а не методами `Path`: метод `Path` не знает,
# какое дерево судят, и прочёл бы диск. Без дерева каждая функция — тот же вызов метода `Path` с теми же аргументами,
# поэтому путь команд вне хука от слота не зависит.

_TREE: contextvars.ContextVar = contextvars.ContextVar("sddcp_judged_tree", default=None)


def judged_tree():
    """Дерево, которое судит прогон (`IndexTree`), или None — судится диск."""
    return _TREE.get()


def tree_token() -> int:
    """Ключ кешей, чей ответ зависит от дерева прогона: 0 — диск, иначе случайное число загруженного дерева. Случайное,
    а не номер по счёту: счётчик был бы ещё одним состоянием модуля, переживающим прогон."""
    tree = _TREE.get()
    return 0 if tree is None else tree.token


@contextlib.contextmanager
def judging(tree):
    """`with judging(tree):` — функции дерева внутри блока читают `tree` (None — диск). Выход из блока любым путём —
    успех, отказ, исключение — возвращает слот, каким он был до входа, и закрывает процесс чтения дерева: после блока
    не живут ни слот, ни процесс. Процесс, который открыла загрузка дерева, до входа в блок закрывает вызывающий.
    Одно дерево — один блок: выход вложенного блока с тем же деревом закрыл бы процесс под внешним, и следующее чтение
    внешнего открыло бы второй. Вход и выход — события аудита `sddcp.judging` (`enter`, `exit`): по ним наблюдатель
    `sys.addaudithook` отличает чтения суждения от чтений до и после него."""
    sys.audit("sddcp.judging", "enter")
    token = _TREE.set(tree)
    try:
        yield tree
    finally:
        try:
            if tree is not None:
                tree.close()
        finally:
            _TREE.reset(token)
            sys.audit("sddcp.judging", "exit")


def exists(path: Path) -> bool:
    tree = _TREE.get()
    return path.exists() if tree is None else tree.exists(path)


def is_file(path: Path) -> bool:
    tree = _TREE.get()
    return path.is_file() if tree is None else tree.is_file(path)


def is_dir(path: Path) -> bool:
    tree = _TREE.get()
    return path.is_dir() if tree is None else tree.is_dir(path)


def iterdir(path: Path):
    tree = _TREE.get()
    return path.iterdir() if tree is None else tree.iterdir(path)


def glob(path: Path, pattern: str):
    tree = _TREE.get()
    return path.glob(pattern) if tree is None else tree.glob(path, pattern)


def rglob(path: Path, pattern: str):
    tree = _TREE.get()
    return path.rglob(pattern) if tree is None else tree.rglob(path, pattern)


def read_bytes(path: Path) -> bytes:
    tree = _TREE.get()
    return path.read_bytes() if tree is None else tree.read_bytes(path)


def open_text(path: Path, encoding: str | None = None, errors: str | None = None, newline: str | None = None):
    """Текстовый поток файла дерева прогона. Без `encoding` и `errors` — чтение документов процесса (как у
    `read_text`); с любым из них — как `Path.open` с теми же аргументами. Блоб индекса декодирует тот же
    `io.TextIOWrapper`, что и файл диска: BOM и переводы строк разбирает один код, а не два, которые могут разойтись."""
    if encoding is None and errors is None:
        encoding, errors = "utf-8-sig", "replace"
    tree = _TREE.get()
    if tree is None:
        return path.open(encoding=encoding, errors=errors, newline=newline)
    return io.TextIOWrapper(io.BytesIO(tree.read_bytes(path)), encoding=encoding, errors=errors, newline=newline)


def read_text(path: Path, encoding: str | None = None, errors: str | None = None) -> str:
    """Текст файла дерева прогона. Без `encoding` и `errors` — чтение документов процесса: UTF-8 без BOM, недопустимый
    байт заменяется, переводы строк CRLF и CR становятся LF. С любым из них — как `Path.read_text` с теми же
    аргументами."""
    if encoding is None and errors is None:
        encoding, errors = "utf-8-sig", "replace"
    tree = _TREE.get()
    if tree is None:
        return path.read_text(encoding=encoding, errors=errors)
    with open_text(path, encoding=encoding, errors=errors) as f:
        return f.read()


def read_package_text(path: Path) -> str:
    """Текст файла самого пакета (шаблон, из которого сделан документ) — с диска и под суждением коммита: правила
    исполняет пакет, который запущен, а не тот, что лежит в коммите."""
    return path.read_text(encoding="utf-8-sig", errors="replace")


# Причины, по которым индекс не читается как дерево коммита: имя причины — для строки отказа и трассы хука.
INDEX_CONTENT_UNREAD = "index-content-unread"
INDEX_CASE_COLLISION = "index-case-collision"
INDEX_LINK_OUTSIDE = "index-link-outside"
# Срок ответа процесса чтения индекса — тот же, что у вызовов git хука: зависший git не держит коммит.
INDEX_GIT_TIMEOUT_S = 60.0
# Наибольшая запись вопросов в канал пакетного чтения, в байтах. Столько помещается в пустой канал на любой системе
# (POSIX обещает не меньше 512 байт за раз, канал Windows — 4 КБ), а следующая запись идёт только после ответов на
# предыдущую, когда канал снова пуст: запись не ждёт, читает ли git, и срок ответа покрывает весь вопрос. Большая
# запись встала бы навсегда, перестань git читать вход.
INDEX_BATCH_WRITE = 512
# Сколько ссылок разрешается на одном пути внутри дерева: больше — цикл или цепочка, которой коммит не прочтёт за
# разумное число шагов.
INDEX_LINK_HOPS = 8
# Переменные, которыми git называет хуку индекс, каталог git и рабочее дерево коммита.
INDEX_GIT_PATH_VARS = ("GIT_INDEX_FILE", "GIT_DIR", "GIT_WORK_TREE")
LINK_MODE, GITLINK_MODE = "120000", "160000"
INDEX_MODES = frozenset({"100644", "100755", LINK_MODE, GITLINK_MODE})
# Тип записи объекта-дерева git — биты типа её режима. Режим git читает восьмеричным числом, и в старых деревьях он
# бывает с нулём впереди (`040000` — тот же каталог, что `40000`): сравнение байтов режима такой каталог потеряло бы.
# Блоб — файл или ссылка; прочие типы git читает подмодулем.
_TREE_MODE_RE = re.compile(rb"[0-7]+")
_TREE_TYPE_MASK, _TREE_DIR = 0o170000, 0o040000
_TREE_BLOBS = frozenset({0o100000, 0o120000})
# id пустого блоба в обоих форматах объектов git: считается, а не записывается литералом — это имя объекта, а не
# данные.
EMPTY_BLOB_IDS = frozenset(hashlib.new(name, b"blob 0\0").hexdigest() for name in ("sha1", "sha256"))
_OBJECT_ID_RE = re.compile(rb"[0-9a-f]{40}|[0-9a-f]{64}")


class IndexReadError(Exception):
    """Индекс не читается как дерево коммита. `reason` — имя причины: `index-content-unread` (git не ответил, ответ не
    той формы или оборван, запись в стадии слияния), `index-case-collision` (две записи или два написания каталога,
    различные только регистром, там, где форма сравнения путей регистр снимает), `index-link-outside` (ссылка ведёт
    вне дерева коммита, на путь, которого в нём нет, или ссылок на пути больше `INDEX_LINK_HOPS`). Не `OSError`:
    обработчик «файл не прочитан» не должен принять сбой источника за отсутствие файла."""

    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason


def index_git_env(environ=None, cwd=None) -> dict:
    """Окружение процессов чтения индекса: окружение хука с переменными, которыми git назвал индекс коммита
    (`GIT_INDEX_FILE` — временный при `commit -a` и `commit <пути>`), а в иных формах вызова и каталог git, и рабочее
    дерево. Относительное значение git даёт от cwd хука, а процесс индекса стартует в корне git; поэтому значение
    делается абсолютным от `cwd` (по умолчанию — cwd процесса) — только в возвращённой копии, окружение процесса не
    меняется. Локаль — C: текст ошибки git в причине отказа один на любой машине."""
    env = dict(os.environ if environ is None else environ)
    base = os.getcwd() if cwd is None else os.fspath(cwd)
    for name in INDEX_GIT_PATH_VARS:
        value = env.get(name)
        if value and not os.path.isabs(value):
            env[name] = os.path.normpath(os.path.join(base, value))
    env["LC_ALL"] = env["LANG"] = "C"
    return env


def index_git(*args: str, cwd: Path, batch: bool = False, errors=None):
    """Процесс git над индексом коммита (`subprocess.Popen`): окружение `index_git_env`, cwd — корень git. Подкоманда и
    опции — литералы в местах вызова. `batch` — процесс с входом для пакетного чтения; иначе вход пуст. `errors` —
    файл для вывода ошибок; без него — канал, который вычитывает `communicate`. Долгоживущему процессу нужен файл:
    его канал ошибок, пока процесс жив, никто не читает, и заполненный канал остановил бы git посреди ответа."""
    import subprocess

    argv = ["git", *args]
    return subprocess.Popen(
        argv,
        cwd=str(cwd),
        env=index_git_env(),
        stdin=subprocess.PIPE if batch else subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE if errors is None else errors,
    )


def _index_form(rel: str) -> str:
    """Путь записи индекса от корня git в форме сравнения путей: без `.` и `..`, разделители и регистр — как у
    файловой системы."""
    return os.path.normcase(os.path.normpath(rel))


class _IndexBatch:
    """Один долгоживущий `git cat-file --batch`: вопрос — строка (id объекта или `HEAD^{tree}`), ответы читает
    отдельный поток. Поток нужен сроку: чтение канала процесса нельзя прервать по времени в том же потоке, который его
    ждёт, а ответа ждут не дольше `INDEX_GIT_TIMEOUT_S`. Вопросы уходят частями не больше `INDEX_BATCH_WRITE` байт,
    каждая — после ответов на предыдущую, поэтому и запись не ждёт без срока. Вывод ошибок git идёт во временный файл и
    читается, когда процесс уже завершился."""

    def __init__(self, top: Path):
        import queue
        import tempfile
        import threading

        self.closed = False
        self.errors = tempfile.TemporaryFile()
        try:
            self.proc = index_git("cat-file", "--batch", cwd=top, batch=True, errors=self.errors)
        except BaseException:
            self.errors.close()
            raise
        self.answers: queue.SimpleQueue = queue.SimpleQueue()
        self.reader = threading.Thread(target=self._read, name="sddcp-index-batch", daemon=True)
        try:
            self.reader.start()
        except BaseException:
            # без потока ответов процесс никто не прочтёт и не закроет: он не должен пережить сбой
            self.close(kill=True)
            raise

    def _read(self) -> None:
        out = self.proc.stdout
        try:
            while True:
                line = out.readline()
                if not line:
                    self.answers.put(("eof", b""))
                    return
                head = line[:-1] if line.endswith(b"\n") else line
                parts = head.split(b" ")
                if (
                    line.endswith(b"\n")
                    and len(parts) == 3
                    and _OBJECT_ID_RE.fullmatch(parts[0])
                    and parts[2].isdigit()
                ):
                    size = int(parts[2])
                    body = out.read(size + 1)
                    if len(body) != size + 1 or not body.endswith(b"\n"):
                        self.answers.put(("eof", b""))
                        return
                    self.answers.put((parts[1].decode("ascii", "replace"), body[:-1]))
                elif line.endswith(b" missing\n"):
                    self.answers.put(("missing", b""))
                else:
                    self.answers.put(("form", head[:120]))
                    return
        except (OSError, ValueError):
            self.answers.put(("eof", b""))

    def ask(self, queries: list[str]) -> list[tuple[str, bytes]]:
        """Ответы на вопросы по порядку: (тип объекта или `missing`, содержимое). Сбой, срок, обрыв и ответ не той
        формы — `IndexReadError`."""
        lines = [q.encode("utf-8", "surrogateescape") + b"\n" for q in queries]
        for line in lines:
            if len(line) > INDEX_BATCH_WRITE:
                raise ValueError(
                    tr(
                        "core.common.ask.1",
                        "вопрос пакетному чтению длиннее {INDEX_BATCH_WRITE} байт: его запись могла бы ждать git без "
                        "срока",
                        INDEX_BATCH_WRITE=INDEX_BATCH_WRITE,
                    )
                )
        out: list[tuple[str, bytes]] = []
        start = 0
        while start < len(lines):
            end, size = start, 0
            while end < len(lines) and size + len(lines[end]) <= INDEX_BATCH_WRITE:
                size += len(lines[end])
                end += 1
            self._send(b"".join(lines[start:end]))
            out += self._receive(end - start)
            start = end
        return out

    def _send(self, payload: bytes) -> None:
        try:
            self.proc.stdin.write(payload)
            self.proc.stdin.flush()
        except (OSError, ValueError) as exc:
            raise IndexReadError(
                INDEX_CONTENT_UNREAD,
                tr(
                    "core.common._send.1",
                    "git cat-file --batch не принял вопрос ({exc}){value2}",
                    exc=exc,
                    value2=self._stderr(),
                ),
            ) from exc

    def _receive(self, count: int) -> list[tuple[str, bytes]]:
        import queue

        out = []
        for _ in range(count):
            try:
                kind, body = self.answers.get(timeout=INDEX_GIT_TIMEOUT_S)
            except queue.Empty:
                raise IndexReadError(
                    INDEX_CONTENT_UNREAD,
                    tr(
                        "core.common._receive.1",
                        "git cat-file --batch не ответил за {INDEX_GIT_TIMEOUT_S:g} с",
                        INDEX_GIT_TIMEOUT_S=INDEX_GIT_TIMEOUT_S,
                    ),
                ) from None
            if kind == "eof":
                raise IndexReadError(
                    INDEX_CONTENT_UNREAD,
                    tr(
                        "core.common._receive.2",
                        "ответ git cat-file --batch оборван{value1}",
                        value1=self._stderr(),
                    ),
                )
            if kind == "form":
                raise IndexReadError(
                    INDEX_CONTENT_UNREAD,
                    tr(
                        "core.common._receive.3",
                        "ответ git cat-file --batch не в форме: {body!r}",
                        body=body,
                    ),
                )
            out.append((kind, body))
        return out

    def _stderr(self) -> str:
        """Конец текста ошибок git, если процесс уже завершился, — для причины отказа."""
        import subprocess

        try:
            self.proc.wait(timeout=1)
            size = self.errors.seek(0, os.SEEK_END)
            self.errors.seek(max(0, size - 4096))
            text = self.errors.read().decode("utf-8", "replace").strip()
        except (OSError, ValueError, subprocess.TimeoutExpired):
            return ""
        return f": {text[-200:]}" if text else ""

    def close(self, kill: bool = False) -> None:
        """Закрыть вход и дождаться выхода git; `kill` — сначала убить: после сбоя ответа процесс больше не нужен, и
        ждать, пока он допишет вывод, который никто не прочтёт, незачем."""
        import subprocess

        if self.closed:
            return
        self.closed = True
        proc = self.proc
        if kill:
            with contextlib.suppress(OSError):
                proc.kill()
        with contextlib.suppress(OSError, ValueError):
            proc.stdin.close()
        try:
            proc.wait(timeout=INDEX_GIT_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        if self.reader.ident is not None:
            self.reader.join(timeout=INDEX_GIT_TIMEOUT_S)
        for stream in (proc.stdout, self.errors):
            with contextlib.suppress(OSError, ValueError):
                stream.close()


class IndexTree:
    """Дерево коммита из индекса git, который хук получил от git: состав — один `git ls-files -s -z` от корня git,
    содержимое — по требованию из одного долгоживущего `git cat-file --batch` с кешем по id блоба. Дальше — память:
    файл — запись индекса, каталог существует, если под ним есть запись.

    Ключ — путь от корня git в форме сравнения путей (`normcase(normpath(…))`): к ней приводятся и запись индекса, и
    спрошенный путь. Путь, который лексически вне корня, разрешается `resolve` (короткие имена Windows, ссылки над
    корнем) и спрашивается ещё раз; путь вне корня git и путь внутри каталога git (`.git`) — не дерево коммита, его
    читает диск. Две записи под одним ключом, файл и каталог под одним ключом, каталог в двух написаниях — отказ
    `index-case-collision` при обращении к этому пути, а не молчаливый выбор одной. Ссылка (режим `120000`)
    разрешается внутри дерева в любом компоненте пути, как её разрешает файловая система: текст блоба — цель от
    каталога ссылки; ссылка на файл читается записью цели, ссылка на каталог — каталог. `..` в пути и в тексте ссылки
    снимается лексически, как в форме ключа; `..` сразу за ссылкой, после которого системы приходят в разные каталоги,
    — отказ `index-link-outside`. Подмодуль (режим `160000`) — каталог без содержимого, как его оставляет клон без
    инициализации подмодулей.

    Первый сбой чтения остаётся в `failure`: вызывающий узнаёт о нём и тогда, когда исключение по дороге поглотил
    чей-то обработчик."""

    def __init__(self, top: Path):
        self.top = Path(top).resolve()
        self.token = secrets.randbits(62) + 1
        self.failure: IndexReadError | None = None
        self._top_form = os.path.normcase(str(self.top))
        self._entries: dict[str, str] = {}  # ключ → путь записи (файл или подмодуль)
        self._files: dict[str, tuple[str, str, str]] = {}  # ключ → (путь записи, режим, id блоба)
        # ключ каталога → {ключ потомка: (имя, каталог ли, путь от корня git)}
        self._dirs: dict[str, dict[str, tuple[str, bool, str]]] = {"": {}}
        self._collided: dict[str, list[str]] = {}
        self._blobs: dict[str, bytes] = {}
        self._resolved: dict[str, str | None] = {}
        self._batch: _IndexBatch | None = None
        self._broken: IndexReadError | None = None

    # -------------------------------------------------------------- загрузка

    def _fail(self, reason: str, message: str):
        error = IndexReadError(reason, message)
        if self.failure is None:
            self.failure = error
        raise error

    def _list(self) -> list[tuple[str, str, str]]:
        """Записи индекса (режим, id блоба, путь от корня git) — `git ls-files -s -z`."""
        import subprocess

        try:
            proc = index_git("ls-files", "-s", "-z", cwd=self.top)
        except OSError as exc:
            self._fail(INDEX_CONTENT_UNREAD, tr("core.common._list.1", "git ls-files не запущен: {exc}", exc=exc))
        try:
            out, err = proc.communicate(timeout=INDEX_GIT_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
            self._fail(
                INDEX_CONTENT_UNREAD,
                tr(
                    "core.common._list.2",
                    "git ls-files не ответил за {INDEX_GIT_TIMEOUT_S:g} с",
                    INDEX_GIT_TIMEOUT_S=INDEX_GIT_TIMEOUT_S,
                ),
            )
        if proc.returncode != 0:
            text = err.decode("utf-8", "replace").strip()[:200]
            self._fail(
                INDEX_CONTENT_UNREAD,
                tr(
                    "core.common._list.3",
                    "git ls-files завершился с кодом {returncode}: {text}",
                    returncode=proc.returncode,
                    text=text,
                ),
            )
        records = out.split(b"\0")
        if records[-1] == b"":
            records.pop()
        entries = []
        for record in records:
            head, tab, name = record.partition(b"\t")
            fields = head.split(b" ")
            if (
                not tab
                or not name
                or len(fields) != 3
                or fields[0].decode("ascii", "replace") not in INDEX_MODES
                or not _OBJECT_ID_RE.fullmatch(fields[1])
                or not fields[2].isdigit()
            ):
                self._fail(
                    INDEX_CONTENT_UNREAD,
                    tr(
                        "core.common._list.4",
                        "запись git ls-files не в форме «режим id стадия<TAB>путь»: {value1!r}",
                        value1=record[:120],
                    ),
                )
            path = name.decode("utf-8", "surrogateescape")
            if fields[2] != b"0":
                self._fail(
                    INDEX_CONTENT_UNREAD,
                    tr(
                        "core.common._list.5",
                        "запись индекса {path} в стадии слияния {value2}: неразрешённый конфликт не читается как файл "
                        "коммита",
                        path=path,
                        value2=fields[2].decode(),
                    ),
                )
            entries.append((fields[0].decode(), fields[1].decode(), path))
        return entries

    def _load(self, staged) -> None:
        """Состав дерева коммита. Запись с пустым блобом — файл коммита, если её путь в staged-диффе со статусом
        A, M или T, либо его нет в staged-диффе и он есть в HEAD. Иначе это intent-to-add (`git add -N`): git
        перечисляет её в индексе и читает пустым блобом, но в дерево коммита она не входит — в том числе поверх
        пути HEAD, снятого из индекса (staged D)."""
        marks: dict[str, set[str]] = {}
        for status, rel in staged:
            marks.setdefault(_index_form(rel), set()).add(status)
        kept, doubtful = [], []
        for mode, sha, name in self._list():
            if sha in EMPTY_BLOB_IDS and mode != GITLINK_MODE:
                found = marks.get(_index_form(name))
                if found is None:
                    doubtful.append((mode, sha, name))
                    continue
                if not found & {"A", "M", "T"}:
                    continue
            kept.append((mode, sha, name))
        if doubtful:
            in_head = self._in_head([name for _, _, name in doubtful], len(doubtful[0][1]) // 2)
            kept += [entry for entry in doubtful if entry[2] in in_head]
        for mode, sha, name in kept:
            self._add(mode, sha, name)

    def _in_head(self, names: list[str], id_size: int) -> set[str]:
        """Какие из путей `names` — файлы (блобы) в HEAD. Деревья HEAD читаются по id в том же процессе пакетного
        чтения: корень (`HEAD^{tree}`), затем по вопросу на уровень — только каталоги, над которыми лежат спрошенные
        пути. Каждое дерево читается один раз: цена — число каталогов, а не записей, и путь в вопрос не попадает —
        имена разбираются из содержимого дерева, поэтому любое имя индекса спрашивается одинаково. На нерождённом HEAD
        корень отвечает `missing`: в HEAD нет ничего."""
        wanted: dict[str, set[str]] = {}
        for name in names:
            parent, _, base = name.rpartition("/")
            wanted.setdefault(parent, set()).add(base)
        needed: set[str] = set()
        for parent in wanted:
            while parent and parent not in needed:
                needed.add(parent)
                parent = parent.rpartition("/")[0]
        kind, body = self._ask(["HEAD^{tree}"])[0]
        if kind == "missing":
            return set()
        found: set[str] = set()
        level = [("", kind, body)]
        while level:
            asked: list[tuple[str, str]] = []
            for path, kind, body in level:
                if kind != "tree":
                    self._fail(
                        INDEX_CONTENT_UNREAD,
                        tr(
                            "core.common._in_head.1",
                            "дерево HEAD {value1} не прочитано: git cat-file --batch ответил «{kind}»",
                            value1=path or ".",
                            kind=kind,
                        ),
                    )
                for form, name, oid in self._tree_entries(path, body, id_size):
                    sub = f"{path}/{name}" if path else name
                    if form == _TREE_DIR:
                        if sub in needed:
                            asked.append((sub, oid))
                    elif form in _TREE_BLOBS and name in wanted.get(path, ()):
                        found.add(sub)
            answers = self._ask([oid for _, oid in asked]) if asked else []
            level = [(sub, kind, body) for (sub, _), (kind, body) in zip(asked, answers, strict=True)]
        return found

    def _tree_entries(self, path: str, body: bytes, id_size: int):
        """Записи объекта-дерева git: (тип по режиму, имя, id) — `<режим> <имя>\0<id байтами>` подряд. Режим —
        восьмеричное число, как его читает git; не число — дерево не в форме."""
        at = 0
        while at < len(body):
            space = body.find(b" ", at)
            nul = body.find(b"\0", space + 1) if space >= 0 else -1
            if nul < 0 or nul + 1 + id_size > len(body) or not _TREE_MODE_RE.fullmatch(body, at, space):
                self._fail(
                    INDEX_CONTENT_UNREAD,
                    tr(
                        "core.common._tree_entries.1",
                        "дерево HEAD {value1} не в форме объекта-дерева git",
                        value1=path or ".",
                    ),
                )
            yield (
                int(body[at:space], 8) & _TREE_TYPE_MASK,
                body[space + 1 : nul].decode("utf-8", "surrogateescape"),
                body[nul + 1 : nul + 1 + id_size].hex(),
            )
            at = nul + 1 + id_size

    @classmethod
    def from_files(cls, top: Path, files: dict[str, bytes]):
        """Read a fixed set of regular files without consulting the index."""
        tree = cls(top)
        for name, data in files.items():
            oid = hashlib.sha256(data).hexdigest()
            tree._add("100644", oid, name)
            tree._blobs[oid] = data
        if tree._collided:
            raise ValueError("unsupported_path")
        return tree

    def _add(self, mode: str, sha: str, name: str) -> None:
        key = _index_form(name)
        if key in self._entries:
            self._collided.setdefault(key, [self._entries[key]]).append(name)
            return
        self._entries[key] = name
        gitlink = mode == GITLINK_MODE
        if not gitlink:
            self._files[key] = (name, mode, sha)
        parts = name.split("/")
        parent = ""
        for i, part in enumerate(parts):
            rel = "/".join(parts[: i + 1])
            child = _index_form(rel)
            is_dir = gitlink or i < len(parts) - 1
            siblings = self._dirs.setdefault(parent, {})
            seen = siblings.get(child)
            if seen is None:
                siblings[child] = (part, is_dir, rel)
            elif seen[1] != is_dir or (is_dir and seen[2] != rel):
                # файл и каталог под одним ключом или каталог в двух написаниях: в коммите это два пути
                names = self._collided.setdefault(child, [seen[2]])
                if rel not in names:
                    names.append(rel)
            if is_dir:
                self._dirs.setdefault(child, {})
            parent = child

    # -------------------------------------------------------------- пути

    def _relative(self, form: str) -> str | None:
        if form == self._top_form:
            return ""
        prefix = self._top_form.rstrip(os.sep) + os.sep
        return form[len(prefix) :] if form.startswith(prefix) else None

    def key(self, path) -> str | None:
        """Ключ пути в дереве; None — путь не принадлежит дереву коммита и читается с диска."""
        form = os.path.normcase(os.path.abspath(path))
        rel = self._relative(form)
        if rel is None:
            if form not in self._resolved:
                try:
                    self._resolved[form] = self._relative(os.path.normcase(str(Path(form).resolve())))
                except OSError:
                    self._resolved[form] = None
            rel = self._resolved[form]
        if rel is None or os.path.normcase(".git") in rel.split(os.sep):
            return None
        return rel

    def _check(self, key: str) -> None:
        if key in self._collided:
            names = ", ".join(self._collided[key])
            self._fail(
                INDEX_CASE_COLLISION,
                tr(
                    "core.common._check.1",
                    "пути индекса различаются только регистром ({names}), а пути здесь сравниваются без регистра: какой "
                    "из них несёт коммит, не выбрать",
                    names=names,
                ),
            )

    def _find(self, key: str, hops: list | None = None) -> tuple[str | None, tuple[str, str, str] | None]:
        """Путь дерева со ссылками, разрешёнными в каждом компоненте: (ключ каталога, None), (ключ файла, запись
        файла) или (None, None) — пути нет, в том числе когда посреди пути стоит файл."""
        hops = [0, None] if hops is None else hops
        done, entry = "", None
        parts = key.split(os.sep) if key else []
        for i, part in enumerate(parts):
            here = f"{done}{os.sep}{part}" if done else part
            self._check(here)
            entry = None
            if here not in self._dirs:
                entry = self._files.get(here)
                if entry is None:
                    return None, None
                if entry[1] == LINK_MODE:
                    here, entry = self._follow(entry, hops)
                    if here is None:
                        return None, None
            if entry is not None and i < len(parts) - 1:
                return None, None
            done = here
        return done, entry

    def _follow(self, link: tuple[str, str, str], hops: list) -> tuple[str | None, tuple[str, str, str] | None]:
        """Цель ссылки внутри дерева, найденная как `_find`: текст блоба — путь от каталога ссылки. Текст с `/` или
        `/.` в конце требует каталога: цель-файл тогда — пути нет, (None, None), как у файловой системы. Цель вне дерева
        коммита, цели в нём нет, `..` за ссылкой, который системы читают по-разному (`_pardir`), или ссылок на одном
        пути больше `INDEX_LINK_HOPS` — отказ `index-link-outside` с именем ссылки."""
        hops[0] += 1
        if hops[1] is None:
            hops[1] = link[0]
        if hops[0] > INDEX_LINK_HOPS:
            self._fail(
                INDEX_LINK_OUTSIDE,
                tr(
                    "core.common._follow.1",
                    "ссылка {value1}: ссылок на пути больше {INDEX_LINK_HOPS} — цикл или слишком длинная цепочка",
                    value1=hops[1],
                    INDEX_LINK_HOPS=INDEX_LINK_HOPS,
                ),
            )
        text = self._blob(link[2], link[0]).decode("utf-8", "surrogateescape")
        base = posixpath.dirname(link[0])
        target = posixpath.normpath(posixpath.join(base, text))
        if (
            not text
            or text.startswith(("/", "\\"))
            or re.match(r"[A-Za-z]:", text)
            or target == ".."
            or target.startswith("../")
        ):
            self._fail(
                INDEX_LINK_OUTSIDE,
                tr(
                    "core.common._follow.2",
                    "ссылка {value1} → {text}: цель вне дерева коммита",
                    value1=link[0],
                    text=text,
                ),
            )
        # цель не выходит из дерева, поэтому `..` в тексте всегда снимает компонент внутри него
        walked = base.split("/") if base else []
        for part in text.split("/"):
            if part == "..":
                self._pardir(_index_form("/".join(walked)), hops, link[0])
                walked.pop()
            elif part not in ("", "."):
                walked.append(part)
        found, entry = self._find("" if target == "." else _index_form(target), hops)
        if found is None:
            self._fail(
                INDEX_LINK_OUTSIDE,
                tr(
                    "core.common._follow.3",
                    "ссылка {value1} → {text}: цели нет в дереве коммита",
                    value1=link[0],
                    text=text,
                ),
            )
        if entry is not None and text.endswith(("/", "/.")):
            return None, None
        return found, entry

    def _pardir(self, key: str, hops: list, owner: str | None = None) -> None:
        """`..` сразу за последним компонентом `key` снимается лексически, как в форме ключа. Если этот компонент —
        ссылка, система, которая разрешает ссылку до `..` (POSIX), поднимается от её цели, а та, что снимает `..` до
        ссылки (Windows), — от каталога ссылки. Где это разные каталоги, путь читается по-разному на разных системах:
        отказ `index-link-outside` с именем ссылки (`owner` — ссылка, в тексте которой стоит `..`)."""
        parent, _, name = key.rpartition(os.sep)
        base, entry = self._find(parent, hops)
        if base is None or entry is not None:
            return
        link = self._files.get(f"{base}{os.sep}{name}" if base else name)
        if link is None or link[1] != LINK_MODE:
            return
        target, entry = self._follow(link, hops)
        if not target or entry is not None or target.rpartition(os.sep)[0] != base:
            where = tr("core.common._pardir.1", " в тексте ссылки {owner}", owner=owner) if owner else ""
            self._fail(
                INDEX_LINK_OUTSIDE,
                tr(
                    "core.common._pardir.2",
                    "ссылка {value1}: «..» за ней{where} ведёт от цели ссылки не в её каталог — путь читается по-разному "
                    "там, где ссылка разрешается до «..», и там, где после",
                    value1=link[0],
                    where=where,
                ),
            )

    def _pardirs(self, path) -> None:
        """`..` спрошенного пути — тот же разбор (`_pardir`) для каждого `..`, который снимает компонент внутри
        дерева; путь без `..` разбора не стоит."""
        if os.pardir not in os.fspath(path):
            return
        full = Path(os.getcwd(), path)
        hops: list = [0, None]
        walked = Path(full.anchor)
        for part in full.parts[1:]:
            if part != os.pardir:
                walked = walked / part
                continue
            key = self.key(walked)
            if key:
                self._pardir(key, hops)
            walked = walked.parent

    def _locate(self, path) -> tuple[str | None, tuple[str, str, str] | None] | None:
        """Путь в дереве как у `_find`; None — путь не принадлежит дереву коммита и читается с диска."""
        self._pardirs(path)
        key = self.key(path)
        return None if key is None else self._find(key)

    # -------------------------------------------------------------- содержимое

    def _ask(self, queries: list[str]) -> list[tuple[str, bytes]]:
        if self._broken is not None:
            self._fail(self._broken.reason, str(self._broken))
        try:
            if self._batch is None:
                try:
                    self._batch = _IndexBatch(self.top)
                except OSError as exc:
                    raise IndexReadError(
                        INDEX_CONTENT_UNREAD,
                        tr(
                            "core.common._ask.1",
                            "git cat-file --batch не запущен: {exc}",
                            exc=exc,
                        ),
                    ) from exc
            return self._batch.ask(queries)
        except IndexReadError as error:
            self._broken = error
            self.close(kill=True)
            self._fail(error.reason, str(error))
        except BaseException as exc:
            # прерванный вопрос оставил бы в канале ответы, которых никто не дождался, и следующий вопрос получил бы
            # чужой ответ: процесс закрыт, а дерево больше не читается
            self._broken = IndexReadError(
                INDEX_CONTENT_UNREAD,
                tr(
                    "core.common._ask.2",
                    "пакетное чтение git cat-file --batch прервано: {exc!r}",
                    exc=exc,
                ),
            )
            if self.failure is None:
                self.failure = self._broken
            self.close(kill=True)
            raise

    def _blob(self, sha: str, name: str) -> bytes:
        data = self._blobs.get(sha)
        if data is None:
            kind, data = self._ask([sha])[0]
            if kind != "blob":
                self._fail(
                    INDEX_CONTENT_UNREAD,
                    tr(
                        "core.common._blob.1",
                        "блоб {name} не прочитан: git cat-file --batch ответил «{kind}»",
                        name=name,
                        kind=kind,
                    ),
                )
            self._blobs[sha] = data
        return data

    def close(self, kill: bool = False) -> None:
        """Закрыть процесс пакетного чтения (`kill` — убить, не дожидаясь выхода); следующее чтение откроет новый."""
        batch, self._batch = self._batch, None
        if batch is not None:
            batch.close(kill)

    # -------------------------------------------------------------- вопросы `Path`

    def exists(self, path: Path) -> bool:
        found = self._locate(path)
        if found is None:
            return path.exists()
        return found[0] is not None

    def is_file(self, path: Path) -> bool:
        found = self._locate(path)
        if found is None:
            return path.is_file()
        return found[1] is not None

    def is_dir(self, path: Path) -> bool:
        found = self._locate(path)
        if found is None:
            return path.is_dir()
        return found[0] is not None and found[1] is None

    def _children(self, path: Path, found) -> dict[str, tuple[str, bool, str]]:
        if found[0] is None:
            raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT), str(path))
        if found[1] is not None:
            raise NotADirectoryError(errno.ENOTDIR, os.strerror(errno.ENOTDIR), str(path))
        return self._dirs[found[0]]

    def iterdir(self, path: Path):
        found = self._locate(path)
        if found is None:
            return path.iterdir()
        out = []
        for child, (name, _, _) in self._children(path, found).items():
            self._check(child)
            out.append(path / name)
        return out

    @staticmethod
    def _plain(pattern: str) -> None:
        if not pattern or "/" in pattern or "\\" in pattern or "**" in pattern:
            raise ValueError(
                tr(
                    "core.common._plain.1",
                    "шаблон {pattern!r}: дерево индекса разбирает только шаблон имени одного уровня",
                    pattern=pattern,
                )
            )

    def glob(self, path: Path, pattern: str):
        found = self._locate(path)
        if found is None:
            return path.glob(pattern)
        self._plain(pattern)
        if found[0] is None or found[1] is not None:
            return []
        out = []
        for child, (name, _, _) in self._dirs[found[0]].items():
            if fnmatch.fnmatch(name, pattern):
                self._check(child)
                out.append(path / name)
        return out

    def rglob(self, path: Path, pattern: str):
        found = self._locate(path)
        if found is None:
            return path.rglob(pattern)
        self._plain(pattern)
        if found[0] is None or found[1] is not None:
            return []
        out, pending = [], [(path, found[0])]
        while pending:
            base, base_key = pending.pop()
            for child, (name, is_dir, _) in self._dirs.get(base_key, {}).items():
                if fnmatch.fnmatch(name, pattern):
                    self._check(child)
                    out.append(base / name)
                if is_dir:
                    self._check(child)
                    pending.append((base / name, child))
        return out

    def read_bytes(self, path: Path) -> bytes:
        found = self._locate(path)
        if found is None:
            return path.read_bytes()
        if found[0] is None:
            raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT), str(path))
        if found[1] is None:
            raise IsADirectoryError(errno.EISDIR, os.strerror(errno.EISDIR), str(path))
        return self._blob(found[1][2], found[1][0])


def load_index_tree(top: Path, staged) -> IndexTree:
    """Индекс, который git дал хуку, как дерево коммита (`IndexTree`). `top` — корень git; `staged` — пары (статус,
    путь от корня git) staged-диффа: по ним запись intent-to-add отличается от пустого файла. Сбой git, ответ не той
    формы, запись в стадии слияния — `IndexReadError`; процесс, открытый до сбоя, закрыт. Процесс, который загрузка
    открыла для вопросов к HEAD, живёт до выхода из `judging`; если до входа в блок дело не дошло, его закрывает
    вызывающий (`tree.close()`): окно между загрузкой и блоком — его."""
    tree = IndexTree(top)
    try:
        tree._load(staged)
    except BaseException:
        tree.close(kill=True)
        raise
    return tree


def write_text(path: Path, text: str) -> None:
    """Всегда LF и UTF-8 — файлы одинаковы на Windows-станциях и Linux-хостах."""
    path.write_text(text, encoding="utf-8", newline="\n")


def norm(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def dod_span(text: str) -> tuple[int, int] | None:
    """Границы тела секции DONE в уже нормализованном тексте: от заголовка `## DONE` до следующего заголовка
    любого уровня. Единственный ответчик на «где DONE» — им пользуются и parse_dod, и normalize_dod_marks."""
    head = DOD_HEADER_RE.search(text)
    if not head:
        return None
    nxt = re.search(r"^#{1,4}\s", text[head.end() :], re.M)
    return head.end(), (head.end() + nxt.start()) if nxt else len(text)


DOD_MARK_RE = re.compile(r"^(?P<lead>\s*(?:[-*+]|\d+[.)])\s*)\[[xX]\]", re.M)


def normalize_dod_marks(text: str) -> str:
    """Отметка `[x]` в секции DONE — то, что процесс требует после гейта, а не правка предмета гейта:
    маркеры чекбоксов ТОЛЬКО внутри DONE приводятся к `[ ]`, текст критерия и
    условие остаются как есть; вне секции DONE ничего не меняется."""
    span = dod_span(text)
    if not span:
        return text
    a, b = span
    return text[:a] + DOD_MARK_RE.sub(lambda m: m.group("lead") + "[ ]", text[a:b]) + text[b:]


def hash_text(text: str) -> str:
    """sha256 содержимого как его видит гейт: CRLF/LF нормализованы, отметки DONE — как `[ ]`."""
    return hashlib.sha256(normalize_dod_marks(norm(text)).encode("utf-8")).hexdigest()


def sha256_of(path: Path) -> str:
    """Хеш нормализованного содержимого (не зависит от CRLF/LF и от отметок `[x]` в секции DONE)."""
    return hash_text(read_text(path))


def sha256_raw_of(path: Path) -> str:
    """Хеш без нормализации отметок: только CRLF/LF-нормализация, отметки `[x]` в хеше. Проверки принимают
    обе формы, чтобы done-спеки, чья запись хеширует `[x]`, не стали «изменёнными»."""
    return hashlib.sha256(norm(read_text(path)).encode("utf-8")).hexdigest()


def uuid7() -> str:
    """UUIDv7 (RFC 9562): время в старших битах — сортируем, глобально уникален."""
    ms = time.time_ns() // 1_000_000
    value = (ms << 80) | (0x7 << 76) | (secrets.randbits(12) << 64) | (0b10 << 62) | secrets.randbits(62)
    h = f"{value:032x}"
    return f"{h[:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:]}"


def list_tokens(value: str | None) -> list[str]:
    """`[a, b]` / `a, b` / `none` / `[]` -> список токенов."""
    value = (value or "").strip()
    if value in ("", "none", "[]"):
        return []
    return [t.strip() for t in value.strip("[]").split(",") if t.strip()]


LIST_KEYS = {"origin", "resources", "resource_kinds", "dod", "skills", "gates", "evidence", "deps", "replaces_done"}


def sdd_prefix() -> str:
    """Путь SDD-корня относительно репозитория с завершающим `/` (`SDD/`) или `` при раскладке в корне."""
    try:
        rel = ROOT.resolve().relative_to(REPO.resolve()).as_posix()
    except ValueError:
        return "SDD/"
    return "" if rel in (".", "") else rel + "/"


def strip_quotes(value: str) -> str:
    v = value.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in ('"', "'"):
        v = v[1:-1]
    return v


def strip_comment(value: str) -> str:
    """Отрезает `#`-комментарий: только после пробела (или в начале) и вне кавычек; парные кавычки снимаются."""
    out, quote = [], None
    for i, ch in enumerate(value):
        if quote:
            out.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in ('"', "'"):
            quote = ch
            out.append(ch)
            continue
        if ch == "#" and (i == 0 or value[i - 1] in " \t"):
            break
        out.append(ch)
    v = "".join(out).strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in ('"', "'"):
        v = v[1:-1]
    return v


def front_matter_lines(text: str) -> list[str] | None:
    """Строки front matter между первой строкой `---` и следующей `---` (без самих маркеров); нет или не
    закрыт — None. ЕДИНСТВЕННАЯ граница front matter: её читают и `parse_front_matter`, и `status_of`, и
    подмена статуса перед хешем — `status:` за второй `---` для всех них содержимое.
    Ведущий UTF-8 BOM (пишет Windows PowerShell 5.1; `git show` отдаёт его как есть) снимается здесь, один раз для всех
    читателей: иначе владелец и статус BOM-документа в ревизии терялись бы."""
    lines = norm(text).lstrip("﻿").split("\n")
    if not lines or lines[0].strip() != "---":
        return None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            return lines[1:i]
    return None


def parse_front_matter(text: str):
    body = front_matter_lines(text)
    if body is None:
        return None
    fm = {}
    for line in body:
        if ":" in line and not line.startswith(" "):
            key, value = line.split(":", 1)
            key = key.strip()
            # `#`-комментарий режется только у списковых/ссылочных полей; title/intent с `#` остаются целыми
            fm[key] = strip_comment(value) if key in LIST_KEYS else strip_quotes(value)
    return fm


def status_line_index(lines: list[str]) -> int | None:
    """Индекс строки `status:` среди строк front matter по правилу `parse_front_matter` (ключ без отступа;
    при повторе побеждает последняя — `fm[key] = …` перезаписывает)."""
    found = None
    for i, line in enumerate(lines):
        if ":" in line and not line.startswith(" ") and line.split(":", 1)[0].strip() == "status":
            found = i
    return found


def status_of(text: str) -> str | None:
    """Единственный ответчик на «какой статус у документа»:
    только front matter, те же кавычки, что снимает `parse_front_matter` (`status: "done"` → `done`). Нет front
    matter, не закрыт, ключа нет — None. Оба слоя гейта (`gates`, `validate`) читают статус текста и blob'а только
    отсюда: регулярка `\\S+` по всему файлу приняла бы `"done"` за не-гейт (обход одним коммитом владельца), а
    `status: done` в fenced-блоке тела — за приёмку."""
    body = front_matter_lines(text)
    if body is None:
        return None
    i = status_line_index(body)
    return None if i is None else strip_quotes(body[i].split(":", 1)[1])


def with_status(text: str, status: str) -> str:
    """Текст с `status: <status>` во front matter — той же строкой, что видит `status_of`; строк `status:` в теле
    не касается. Нет front matter или строки статуса — текст как есть (нормализованный)."""
    text = norm(text)
    body = front_matter_lines(text)
    i = None if body is None else status_line_index(body)
    if i is None:
        return text
    lines = text.split("\n")
    lines[1 + i] = f"status: {status}"
    return "\n".join(lines)


def redact_dsn(text: str) -> str:
    """Маскирует пароль в DSN вида scheme://user:pass@host внутри произвольного текста (сообщения об ошибках)."""
    return re.sub(
        r"(\w+://[^:/@\s]+):\S+@", r"\1:***@", str(text)
    )  # жадно до последнего @ токена: пароль может содержать @


def file_front_matter(path: Path):
    return parse_front_matter(read_text(path)) if exists(path) else None


def set_front_matter_field(path: Path, key: str, value: str) -> bool:
    text = read_text(path)
    lines = norm(text).split("\n")
    if not lines or lines[0].strip() != "---":
        return False
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            lines.insert(i, f"{key}: {value}")
            write_text(path, "\n".join(lines))
            return True
        if lines[i].startswith(f"{key}:"):
            lines[i] = f"{key}: {value}"
            write_text(path, "\n".join(lines))
            return True
    return False


def set_front_matter_status(path: Path, new_status: str) -> bool:
    return set_front_matter_field(path, "status", new_status)


# ------------------------------------------------------------------ спеки


def parse_spec_id(name: str) -> dict | None:
    m = SPEC_DIR_RE.match(name)
    if not m:
        return None
    return {"type": m.group("type"), "slug": m.group("slug"), "class": TYPE_TO_CLASS[m.group("type")]}


def spec_dirs():
    if not exists(SPECS_DIR):
        return []
    return sorted(p for p in iterdir(SPECS_DIR) if is_dir(p) and p.name != "templates")


def main_doc(spec_dir: Path) -> Path:
    info = parse_spec_id(spec_dir.name)
    return spec_dir / ("spec.md" if info and info["type"] == "quick" else "requirements.md")


def plan_doc(spec_dir: Path) -> Path:
    info = parse_spec_id(spec_dir.name)
    return spec_dir / ("spec.md" if info and info["type"] == "quick" else "plan.md")


# ------------------------------------------------------- evidence


# Голова записи журнала — ОДИН шаблон на всех читателей и писателей: `- <дата> <время> | <кто> | <вид> |`,
# группы `ts`, `time`, `who`, `kind`. `EVIDENCE_RE`
# ВЫВОДИТСЯ из него (тот же шаблон с `kind` = evidence) — второго «подобного» шаблона в дереве нет, иначе `validate`
# судил бы вид строки одним, а `parse_evidence` другим. `JOURNAL_HEAD_RE` без якоря `^`: `.match` спрашивает
# «голова в начале?», `.search` — «голова в хвосте?» (страж `taskcmd.journal_append`); `EVIDENCE_RE` якорится сам —
# он ходит по целому тексту журнала построчно (`re.M`).
def journal_head_pattern(kind: str = r"[^|\s][^|]*?") -> str:
    """Текст шаблона головы записи журнала с видом `kind` (regex-фрагмент; умолчание — любой непустой вид)."""
    return (
        r"-\s*(?P<ts>\d{4}-\d{2}-\d{2})[ T](?P<time>\d{2}:\d{2})\s*\|\s*(?P<who>[^|]+?)"
        r"\s*\|\s*(?P<kind>" + kind + r")\s*\|"
    )


JOURNAL_HEAD_RE = re.compile(journal_head_pattern())
EVIDENCE_RE = re.compile("^" + journal_head_pattern("evidence") + r"\s*(?P<body>.+?)\s*$", re.M)


def journal_line_text(text: str) -> str:
    """ОДИН санитайзер дописываемых строк журнала: переводы строк и повторные пробелы → один пробел.
    Им проходят текст и причина замечания, строка прогона, строки `process` и `integrate` — всё, что идёт через
    `taskcmd.journal_append`; своих правил у писателей нет."""
    return " ".join((text or "").split())


JOURNAL_STAMP_RE = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}")


class JournalLineRefused(ValueError):
    """Строка журнала отвергнута. `reason` — МАШИННАЯ причина, по ней вызывающий выбирает совет:
    `no_head` — в начале нет головы записи; `head_in_tail` — в хвосте после свёртки стоит ещё одна
    голова, цитата записи (`sample`); `bad_field` — поле головы (штамп, подписант, вид) пусто или несёт трубу `|`
    либо разметку, которую читатель режет поперёк полей (`JOURNAL_FIELD_MARKUP`), то есть само похоже на границу
    полей: «dev-a | evidence» в `--by`/`user.name` сдвинул бы поля, и строка process читалась бы записью прогона
    с головой «ровно одна и в начале». Отказ fail-closed с образцом и безопасной формой, а не молчаливая правка:
    цитата записи в `--why` делала бы условие `evidence:` выполненным."""

    def __init__(self, message: str, *, reason: str, sample: str = "", line: str = "") -> None:
        super().__init__(message)
        self.reason = reason
        self.sample = sample
        self.line = line


# Что поле головы нести не может: трубу (сдвигает поля сама) и разметку, которую читатель режет ПОПЕРЁК полей.
# `parse_evidence` судит не сырую строку, а `prose_of` — без кода (`strip_code`:
# inline и fenced) и без HTML-комментариев (`strip_html_comments`). Маркер в подписанте в паре с маркером в теле
# вырезает « | remark | …», и склейка даёт голову «… | dev-a | evidence | …», хотя сырая строка у стража позиции
# законна: подписант «dev-a`» сделал бы `evidence:unit` выполненным. Тройная кавычка — частный случай «`».
JOURNAL_FIELD_MARKUP: tuple[str, ...] = ("|", "`", "<!--", "-->")


def journal_record(who: str, kind: str, body: str, stamp: str | None = None) -> str:
    """ЕДИНСТВЕННЫЙ сборщик головы записи журнала из ПОЛЕЙ: `- <штамп> | <кто> | <вид> | <тело>`.
    Поля головы проходят тот же санитайзер и не могут быть пустыми или нести трубу `|` — экранирование не
    спасает: «dev-a \\| evidence» регулярка головы тоже читает как сдвиг полей (who = «dev-a \\», kind =
    evidence), — а также обратную кавычку и маркеры HTML-комментария (`JOURNAL_FIELD_MARKUP`): их читатель режет
    поперёк полей вместе с парным маркером в теле. Штамп — только `<дата> <время>`. Тело сворачивается здесь,
    голову В ТЕЛЕ ловит страж позиции в `taskcmd.journal_append`. Писатели (`evidence`, `process`, `integrate`,
    `mark`, `remark`) голову f-строкой не собирают — иначе каждый вносил бы свой вход для трубы. Второй и последний
    сборщик — `journal_commit_line` рядом: строку коммита `journal_sync`, у которой автор — факт истории."""
    import datetime

    stamp = stamp or datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    fields = (
        (
            tr(
                "core.common.journal_record.1",
                "штамп",
            ),
            journal_line_text(stamp),
        ),
        (
            tr(
                "core.common.journal_record.2",
                "подписант",
            ),
            journal_line_text(who),
        ),
        (tr("core.common.journal_record.3", "вид"), journal_line_text(kind)),
    )
    for name, value in fields:
        mark = next((m for m in JOURNAL_FIELD_MARKUP if m in value), None)
        problem = (
            tr(
                "core.common.journal_record.4",
                "пуст",
            )
            if not value
            else tr(
                "core.common.journal_record.5",
                "несёт трубу `|`",
            )
            if mark == "|"
            else tr(
                "core.common.journal_record.6",
                "несёт разметку «{mark}», которую читатель журнала режет поперёк полей",
                mark=mark,
            )
            if mark
            else ""
            if name != fields[0][0] or JOURNAL_STAMP_RE.fullmatch(value)
            else tr(
                "core.common.journal_record.8",
                "не вида <дата> <время>",
            )
        )
        if problem:
            raise JournalLineRefused(
                tr(
                    "core.common.journal_record.9",
                    "строка журнала не записана: поле головы «{name}» = «{value}» {problem} — поля головы не могут "
                    "быть пустыми, нести трубу, обратную кавычку, маркер комментария <!-- --> или иной штамп, чем "
                    "<дата> <время>; исправьте {name} (подписант — git user.name / .sdd/agent / --by) и повторите",
                    name=name,
                    value=value,
                    problem=problem,
                ),
                reason="bad_field",
                sample=value,
            )
    return f"- {fields[0][1]} | {fields[1][1]} | {fields[2][1]} | {journal_line_text(body)}"


# Нейтрализация автора строки коммита: маркер поля заменяется похожим знаком, который читатель не режет;
# ключи — ровно `JOURNAL_FIELD_MARKUP`.
JOURNAL_AUTHOR_NEUTRAL: dict[str, str] = {"|": "¦", "`": "'", "<!--": "‹!--", "-->": "--›"}


def journal_author_text(author: str) -> str:
    """Автор коммита для головы строки `journal_sync` — нейтрализация маркеров поля. Замена идёт до неподвижной точки:
    «<!-->» несёт оба маркера внахлёст; перевод строки — пробелом, остальные пробелы не трогаются."""
    text = (author or "").replace("\r", " ").replace("\n", " ")
    while (mark := next((m for m in JOURNAL_FIELD_MARKUP if m in text), None)) is not None:
        text = text.replace(mark, JOURNAL_AUTHOR_NEUTRAL[mark])
    return text


def journal_commit_line(stamp: str, author: str, sha: str, subject: str) -> str:
    """Сборщик строки коммита `journal_sync`: `- <штамп> | <автор> | `<sha7>` | <тема>`; труба в теме
    экранируется. Штамп — формат `spec_commit_leases`, sha — шестнадцатеричный: иное — ошибка вызывающего,
    а не история, поэтому ValueError."""
    sha7 = (sha or "")[:7]
    if not JOURNAL_STAMP_RE.fullmatch(stamp or "") or not re.fullmatch(r"[0-9a-f]{7}", sha7):
        raise ValueError(
            tr(
                "core.common.journal_commit_line.1",
                "строка коммита не собрана: штамп «{stamp}» или sha «{sha}» не того вида",
                stamp=stamp,
                sha=sha,
            )
        )
    topic = (subject or "").replace("|", "\\|")
    return f"- {stamp} | {journal_author_text(author)} | `{sha7}` | {topic}"


# `mutations K/N` — такой же машинный факт приёмки, как прогон: K убито из N,
# вердикт по числам и `accepted-by` живёт в `approve.evidence_problem`, здесь только разбор строки.
# `review` — прогон чек-листа независимым ревьюером: здесь тоже только
# разбор, вердикт «ревьюер не владелец и не гейтующий» живёт в приёмке, а не в свежести
# Набор suites — ОДИН источник и для разбора, и для вердикта по числам:
# `approve.evidence_problem` обходит прогоны по этому же списку, и два списка разошлись бы молча — новый suite
# читался бы, а судился нет. Порядок в альтернативе влияет на разбор.
RUN_SUITES: tuple[str, ...] = ("e2e", "ci-local", "unit", "conformance", "mutations", "review")
EVIDENCE_RUN_RE = re.compile(r"\b(?P<suite>" + "|".join(RUN_SUITES) + r")\s+(?P<result>\d+/\d+|OK|ok)\b")


def suite_set_text() -> str:
    """Набор суит ОДНОЙ строкой для всех сообщений — отказа `sdd task evidence`, подсказки `sdd dod`, ошибки
    `validate`: «e2e|ci-local|unit|conformance|mutations|review».
    Строится из `RUN_SUITES`, а не пишется рядом: литерал рядом с разбором отстал бы от него, и команда
    отказывала бы словами про набор, которого у разбора нет."""
    return "|".join(RUN_SUITES)


EVIDENCE_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
# Коммит прогона — штамп `@<sha7>` ПОСЛЕДНИМ токеном строки.
# Якорь на `@`: хеш в свободном хвосте («дерево main <sha>») полем не становится. Якорь на конец строки:
# упоминание «прежний @<sha>» в деталях — не штамп; по первому совпадению строка перепрогона разбиралась бы
# как старый коммит. Пишет штамп `sdd task evidence`, агент — не руками.
EVIDENCE_SHA_RE = re.compile(r"(?<![\w@])@(?P<sha>[0-9a-f]{7,40})(?=\s*$)")
# Пометка ПЕРЕНОСА штампа: `@sha` строки прогона переписывается при
# rebase, и прежний sha — то самое дерево, на котором прогон ШЁЛ, — иначе терялся бы. Пометка стоит ПЕРЕД
# `@sha`, а не после, и это не косметика: `EVIDENCE_SHA_RE` требует sha в КОНЦЕ строки (`(?=\s*$)`), и
# заметка после него сделала бы штамп непрочитанным для проверки свежести — то есть сломала бы условия
# `evidence:` у всех спек. Переносов может быть много, а исходное дерево одно: пометка не накапливается,
# в ней всегда ПЕРВЫЙ sha.
# Служебные поля читаются с конца, чтобы такой же пример в пояснении не стал отпечатком или переносом.
_TRANSFER = r"\((?:перенос с|carried over from) @(?P<sha>[0-9a-f]{7,40})\)"
_CODE_FP = r"(?:код|code):(?P<fp>[0-9a-f]{12})"
_STAMP_END = r"(?:\s+@[0-9a-f]{7,40})?\s*$"
EVIDENCE_TRANSFER_RE = re.compile(r"\s*" + _TRANSFER + r"(?=" + _STAMP_END + r")")
EVIDENCE_CODE_RE = re.compile(r"(?<!\S)" + _CODE_FP + r"(?=(?:\s+" + _TRANSFER + r")?" + _STAMP_END + r")")
# task evidence дописывает дату после пояснения, перед служебными полями.
EVIDENCE_END_DATE_RE = re.compile(EVIDENCE_DATE_RE.pattern + r"(?:\s+" + _CODE_FP + r")?\s*$")


class DocSource:
    """Откуда читаются документы при проверке приёмки: рабочее дерево (по умолчанию) или ревизия git.

    Правила приёмки (DoD, evidence) должны отвечать одинаково в двух моментах: когда `sdd approve` смотрит
    на рабочее дерево и когда `sdd gates check` смотрит на ревизию гейт-коммита. Источник — параметр, а не
    вторая копия правил: у `dod_problem`/`evidence_problem` один текст кода.
    Путь всегда относительный корню репозитория (`SDD/specs/x/spec.md`, `sddcp/core/gates.py`)."""

    def read(self, rel: str) -> str | None:
        p = REPO / rel
        return read_text(p) if is_file(p) else None

    def exists(self, rel: str) -> bool:
        return is_file(REPO / rel)

    def spec_dir_names(self) -> list[str]:
        """Имена каталогов спек в источнике. Метод, а не функция рядом: `RevisionSource` умеет только ЧИТАТЬ
        путь (`git show <rev>:<path>`), а модели координации нужен ЛИСТИНГ — узнать, какие спеки вообще есть.
        В рабочем дереве это обход файловой системы (`spec_dirs()`), в ревизии — `git ls-tree`."""
        return [d.name for d in spec_dirs()]

    @property
    def label(self) -> str:
        return tr("core.common.label.1", "рабочее дерево")


class RevisionSource(DocSource):
    """Документы одной ревизии. Ошибку чтения не кешируем как отсутствие документа."""

    def __init__(self, rev: str):
        self.rev = rev
        self._cache: dict[str, str | None] = {}

    def read(self, rel: str) -> str | None:
        if rel not in self._cache:
            from .gates import blob

            self._cache[rel] = blob(self.rev, rel) or None
        return self._cache[rel]

    def prime(self, texts: dict[str, str | None]) -> None:
        """Засеять кеш готовыми текстами: пакет читает ВЫЗЫВАЮЩИЙ, источник про пакет не знает.

        Почему засев, а не чтение пакетом здесь: механизм пакетного чтения (`cat_file_batch`)
        живёт в `validate`, а `common` импортировать `validate` не должен — иначе слой документов
        начнёт зависеть от слоя проверок. Поэтому `validate` собирает пары `<ревизия>:<путь>`,
        читает их одним вызовом и отдаёт результат сюда; второй копии разбора пакета не
        появляется.

        `setdefault`, а не присваивание: уже прочитанный поштучно ответ остаётся как есть —
        засев НЕ переопределяет то, что источник уже знает, и порядок вызовов на ответ не влияет.
        """
        for rel, text in texts.items():
            self._cache.setdefault(rel, text)

    def exists(self, rel: str) -> bool:
        return self.read(rel) is not None

    def spec_dir_names(self) -> list[str]:
        """Каталоги спек РЕВИЗИИ — `git ls-tree -d --name-only <rev>:SDD/specs`.

        Почему листинг, а не обход файловой системы: каталогов ревизии на диске нет вовсе, а `read` умеет
        только адресный `git show`. Без листинга модель из ревизии знала бы лишь те спеки, имена которых ей
        кто-то назвал, — то есть ничего.

        Недостижимый ref (нет объекта, shallow-клон, ветка не скачана) — НЕ пустой список, а `GitError`:
        пустой ответ означал бы, что проверка не нашла спек и след ресурсов пуст.
        Если ревизия доступна, а каталога `SDD/specs` в ней нет, пустой ответ корректен."""
        from . import hooks

        rel = rel_to_repo(SPECS_DIR)
        probe = hooks.git("rev-parse", "--verify", "--quiet", f"{self.rev}^{{commit}}", check=False).strip()
        if not probe:
            raise hooks.GitError(
                tr(
                    "core.common.spec_dir_names.1",
                    "ревизия '{rev}' недостижима: объекта нет в репозитории (shallow-клон? ветка не скачана? неверный "
                    "ref?)",
                    rev=self.rev,
                )
            )
        out = hooks.git("ls-tree", "-d", "--name-only", f"{self.rev}:{rel}", check=False)
        return [line.strip().rstrip("/").rsplit("/", 1)[-1] for line in out.splitlines() if line.strip()]

    @property
    def label(self) -> str:
        return tr("core.common.label.2", "ревизия {value1}", value1=self.rev[:8])


WORKTREE = DocSource()


def rel_to_repo(path: Path) -> str:
    """Путь относительно корня репозитория в POSIX-виде — адрес документа для `DocSource`."""
    try:
        return path.resolve().relative_to(REPO.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def doc_owner(doc: str | Path, src: DocSource = WORKTREE) -> str | None:
    """Кто владелец документа — один ответчик для `approve`, `gates` и `validate`.

    `owner:` из front matter документа в источнике `src` (рабочее дерево или ревизия); пустое значение и незаполненный
    шаблон (`{{OWNER}}`) — «владельца нет» (regex по тексту захватил бы следующую строку `created: …`). У
    документа внутри каталога спеки без владельца — `owner:` главного документа в том же источнике по тем же правилам;
    иначе None: первый автор и предупреждения — у потребителя. `doc` — путь от корня репозитория или `Path`
    (`rel_to_repo`; вне репозитория рабочее дерево читает его как есть)."""
    return owner_record(doc, src)[0]


def owner_record(doc: str | Path, src: DocSource = WORKTREE) -> tuple[str | None, str | None]:
    """`doc_owner` и документ, чей `owner:` ответил (свой или главный) — потребителю, который называет источник ответа."""
    rel = rel_to_repo(doc) if isinstance(doc, Path) else doc

    def own(path: str) -> str | None:
        text = src.read(path)
        value = ((parse_front_matter(text) or {}).get("owner") or "").strip() if text else ""
        return value if value and not is_unfilled(value) else None

    owner = own(rel)
    if owner:
        return owner, rel
    p = Path(rel)
    main = main_doc(p.parent).as_posix()
    if p.parent.parent != Path(rel_to_repo(SPECS_DIR)) or main == p.as_posix():
        return None, None
    owner = own(main)
    return (owner, main) if owner else (None, None)


def journal_unquoted(text: str, *, inline_code: bool) -> str:
    """Журнал без цитат — ПОСТРОЧНО и с сохранением нумерации строк: одна строка журнала — одна запись.

    Цитатный БЛОК — только открытый в НАЧАЛЕ строки: fenced-блок (строка начинается с «```», до строки, которая
    начинается с «```») или HTML-комментарий (строка начинается с «<!--», до «-->»); строки блока гасятся, и цитата
    записи прогона в таком блоке записью не становится. Маркер ВНУТРИ строки — хвост записи:
    причина и текст замечания, тема коммита — действует только до конца СВОЕЙ строки: иначе непарный «```» или
    «<!--» в хвосте гасил бы все записи ниже до конца документа. Порядок внутри строки — как у `prose_of`: «```…```»,
    затем инлайн-код (только при `inline_code` — проза для `parse_evidence`; у маски для `evidence_records` его нет:
    инлайн-код в настоящей строке цитатой её не делает), затем комментарий."""
    out: list[str] = []
    block = ""
    for line in norm(text).split("\n"):
        head = line.lstrip()
        if block == "```":
            if head.startswith("```"):
                block = ""
            out.append("")
            continue
        if block == "<!--":
            end = line.find("-->")
            if end < 0:
                out.append("")
                continue
            block, line = "", line[end + 3 :]  # хвост после закрытия — обычный текст строки
            head = line.lstrip()
        if head.startswith("```") and "```" not in head[3:]:
            block = "```"
            out.append("")
            continue
        if head.startswith("<!--") and "-->" not in head[4:]:
            block = "<!--"
            out.append("")
            continue
        line = re.sub(r"```.*?(?:```|$)", "", line)
        if inline_code:
            line = re.sub(r"`[^`]*`", "", line)
        out.append(re.sub(r"<!--.*?(?:-->|$)", "", line))
    return "\n".join(out)


def quoted_mask(text: str) -> str:
    """Журнал, где цитаты (fenced-блок, HTML-комментарий) заменены пустыми строками, — с СОХРАНЕНИЕМ нумерации
    строк, построчно (`journal_unquoted`). `prose_of` здесь не годится: он цитаты вырезает (номера строк уезжают),
    а вызывающему, который правит строку по индексу, нужен текст той же высоты; и он снимает инлайн-код, хотя
    инлайн-код в настоящей строке («unit 7/7 (`sdd test unit`)») цитатой её не делает."""
    return journal_unquoted(text, inline_code=False)


def evidence_records(text: str) -> list[tuple[int, dict]]:
    """Записи прогонов ВМЕСТЕ С НОМЕРАМИ СТРОК в исходном тексте — единственный ответчик на «где они в журнале».

    Существует потому, что вопросы «это запись?» и «какая строка журнала её несёт?» решаются вместе: журнал,
    поданный в `parse_evidence` ПОСТРОЧНО, прячет от `prose_of` пару маркеров цитаты — открывающий и
    закрывающий не видны вместе, и вырезание не срабатывает. Тогда цитата настоящей записи внутри ```-блока
    выбиралась бы как «последняя запись» и получала боевой `@sha`, а настоящая, более ранняя запись оставалась
    бы нетронутой — журнал портился бы молча. Здесь цитаты снимаются читателем журнала (`quoted_mask` →
    `journal_unquoted`: блок, открытый в начале строки, гасится до закрытия, маркер в хвосте строки — до конца
    своей строки), нумерация сохраняется, поэтому делить журнал вызывающему не нужно.
    """
    masked = quoted_mask(text).split("\n")
    return [(i, rows[0]) for i, line in enumerate(masked) if line and (rows := parse_evidence(line + "\n"))]


def parse_evidence(text: str) -> list[dict]:
    """Строки прогонов из журнала спеки: `- <ts> | <кто> | evidence | <suite> <результат> [<дата>] [(детали)]`.
    Перед результатом в хвосте записи допустима вводная фраза ревьюера, например `gate4 review`.
    Берётся первый распознанный прогон. Дата — поле в конце или сразу после результата
    (старый формат), иначе дата самой строки.
    → [{ts, who, suite, result, date, sha, detail}] в порядке появления; `sha` — коммит прогона (`@<sha7>`)
    или None, если строка его не называет."""
    out: list[dict] = []
    # Цитата — не запись: строка прогона внутри ```-блока или `<!-- … -->` журнала не является фактом приёмки,
    # иначе «фейковое ревью» в цитате проходило бы гейт. Но журнал — ряд записей, и цитата не переходит границу
    # строки записи: читатель журнала — `journal_unquoted`, а не `prose_of` целого документа.
    # `norm` первым: он чинит переводы строк, а распознавание fenced-блока зависит от разбиения на строки.
    for m in EVIDENCE_RE.finditer(journal_unquoted(norm(text), inline_code=True)):
        body = m.group("body")
        run = EVIDENCE_RUN_RE.search(body)
        if not run:
            continue
        sha = EVIDENCE_SHA_RE.search(body)
        tail = body[run.end() : sha.start() if sha else None].strip()
        date = EVIDENCE_END_DATE_RE.search(EVIDENCE_TRANSFER_RE.sub("", tail)) or EVIDENCE_DATE_RE.match(tail)
        out.append(
            {
                "ts": f"{m.group('ts')} {m.group('time')}",
                "who": m.group("who").strip(),
                "suite": run.group("suite"),
                "result": run.group("result"),
                "date": date[1] if date else m.group("ts"),
                "sha": sha.group("sha") if sha else None,
                "detail": body,
            }
        )
    return out


def evidence_lines(spec_dir: Path, src: DocSource | None = None) -> list[dict]:
    """`parse_evidence` по `journal.md` спеки (нет журнала — пусто). `src` — рабочее дерево или ревизия."""
    text = (src or WORKTREE).read(rel_to_repo(spec_dir / "journal.md"))
    return parse_evidence(text) if text else []


def latest_evidence(
    spec_dir: Path, suites: tuple[str, ...] = ("e2e", "ci-local"), src: DocSource | None = None
) -> dict | None:
    """Позднейшая (по дате прогона, затем по ts строки) запись нужных suites — None, если записей нет."""
    rows = [e for e in evidence_lines(spec_dir, src) if e["suite"] in suites]
    # При равенстве до минуты верное состояние даёт последняя добавленная строка.
    return max(reversed(rows), key=lambda e: (e["date"], e["ts"]), default=None)


def spec_resources(spec_dir: Path) -> list[str]:
    fm = file_front_matter(plan_doc(spec_dir)) or {}
    return list_tokens(fm.get("resources"))


def known_spec_ids() -> set[str]:
    return {d.name for d in spec_dirs() if parse_spec_id(d.name)}


def spec_ref_regex() -> re.Pattern | None:
    """Ссылки на существующие спеки — по точному списку ID (без ложных срабатываний)."""
    ids = sorted(known_spec_ids(), key=len, reverse=True)
    if not ids:
        return None
    return re.compile(r"(?<![A-Za-z0-9-])(" + "|".join(map(re.escape, ids)) + r")(?![A-Za-z0-9-])")


# ------------------------------------------------------------------ задачи

# ------------------------------------------------------- DoD

DOD_HEADER_RE = re.compile(r"^#{2,4}\s+DONE\b", re.M)
DOD_ITEM_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s*\[(?P<mark>.)\]\s*(?P<text>.+?)\s*$", re.M)
DOD_CHECK_RE = re.compile(r"<!--\s*check:\s*(?P<type>[a-z]+)\s*:\s*(?P<arg>.+?)\s*-->")


def parse_passed_arg(arg: str):
    """`<путь-к-файлу-тестов>:<имя-теста>` → (путь, имя); None, если форма не та.

    ОДИН разборщик на читателя условия (`validate.check_condition`) и на производителя отчёта
    (`sddcp/tests.py`): разойдясь, они дают разный ответ по одному документу. Свой разбор производителя на
    форме `path::name` (это ключ ОТЧЁТА, а не условия) молча сделал бы ключ с «:::» — опечатка в ОДНОМ
    условии заблокировала бы ВЕСЬ отчёт спеки, и причина называла бы не то."""
    path, _, name = (arg or "").strip().rpartition(":")
    path, name = path.strip(), name.strip()
    if not path or not name or path.endswith(":"):
        return None
    return path, name


def dod_section(spec_dir: Path, src: DocSource | None = None) -> bool:
    """Есть ли в главном документе спеки заголовок секции DONE (`##`…`####`) — **независимо** от того,
    разобрался ли хоть один пункт. Наличие правила и результат его применения — разные факты: их слияние
    (`applicable = bool(items)`) означало бы «чем хуже разобран документ, тем спокойнее ответ», и
    незнакомые формы записи критериев проходили бы gate4 молча."""
    text = (src or WORKTREE).read(rel_to_repo(main_doc(spec_dir)))
    return bool(text and DOD_HEADER_RE.search(norm(text)))


def parse_dod(spec_dir: Path, src: DocSource | None = None) -> list[dict]:
    """Пункты секции DONE главного документа спеки: `[{text, checked, condition}]`, где `condition` —
    `{"type": …, "arg": …}` из хвоста `<!-- check: тип:аргумент -->` или None.

    Разбор терпим к обычным формам markdown: ведущие пробелы, маркеры
    `-`/`*`/`+`, нумерация `1.`/`1)`. Терпимость — вторая линия, а не решение: сколько форм ни добавь,
    останется незнакомая, и тогда «заголовок есть, пунктов ноль» обязано стать состоянием `empty_section`
    (см. `dod_section`), а не тишиной. Отмечен только `[x]`/`[X]`: «почти готово» приёмкой не является.
    Секции нет (классы без DONE-списка: их DoD — класс-чеклист `specs/definition-of-done.md`) →
    пустой список: правило к спеке не применяется."""
    raw = (src or WORKTREE).read(rel_to_repo(main_doc(spec_dir)))
    if raw is None:
        return []
    text = norm(raw)
    span = dod_span(text)  # границы секции — тем же ответчиком, что у хеша гейта
    if not span:
        return []
    body = text[span[0] : span[1]]
    out: list[dict] = []
    for m in DOD_ITEM_RE.finditer(body):
        item, cond = m.group("text"), None
        cm = DOD_CHECK_RE.search(item)
        if cm:
            cond = {"type": cm.group("type"), "arg": cm.group("arg")}
            item = DOD_CHECK_RE.sub("", item).strip()
        out.append({"text": item, "checked": m.group("mark") in ("x", "X"), "condition": cond})
    return out


DOD_CHECK_LITERAL = "<!-- check:"
"""Предикат аномалии — ЛИТЕРАЛ, а не `DOD_CHECK_RE`: регексп условия терпим к пробелам, и его
применение к строке продолжения означало бы «условие там почти работает». Такая строка —
ошибка, поэтому ищется ровно то написание, которое читатель принимает за рабочее условие."""


def dod_orphan_conditions(spec_dir: Path, src: DocSource | None = None) -> list[dict]:
    """Условия DoD, оставшиеся на строке ПРОДОЛЖЕНИЯ пункта: `[{line, text}]`, номер — строки
    ДОКУМЕНТА. `DOD_ITEM_RE` читает пункт ОДНОЙ
    строкой, поэтому `<!-- check: … -->`, перенесённый на следующую строку, не разбирается вовсе:
    пункт молча идёт как `manual` — отметка есть, проверки нет, и приёмка об этом не узнаёт.

    Границы секции и пунктов спрашиваются у тех же ответчиков, что у `parse_dod` (`dod_span`,
    `DOD_ITEM_RE`): своя копия правила границ разошлась бы с разбором и дала бы на одном документе
    другой ответ — та же причина, по которой `parse_passed_arg` сделан одним разборщиком на двоих.

    Область продолжения — от конца ПЕРВОЙ строки пункта до начала строки следующего пункта или до
    конца секции. Поэтому образец условия ДО первого пункта продолжением не является по построению,
    а хвостовой комментарий quick-шаблона (слово `check:` в обратных кавычках), который уезжает в
    каждую новую спеку, не даёт находки из-за литерального предиката."""
    raw = (src or WORKTREE).read(rel_to_repo(main_doc(spec_dir)))
    if raw is None:  # спека без главного документа: правило не применяется
        return []
    text = norm(raw)
    span = dod_span(text)
    if not span:  # нет секции DONE — нет и пунктов, чьё продолжение читать
        return []
    body = text[span[0] : span[1]]
    items = [(m.start(), m.end()) for m in DOD_ITEM_RE.finditer(body)]
    out: list[dict] = []
    for i, (_, first_line_end) in enumerate(items):
        stop = items[i + 1][0] if i + 1 < len(items) else len(body)
        at = span[0] + first_line_end  # конец ПЕРВОЙ строки пункта в тексте документа
        first = text.count("\n", 0, at) + 1
        for k, line in enumerate(text[at : span[0] + stop].split("\n")[1:], 1):
            if DOD_CHECK_LITERAL in line:
                out.append({"line": first + k, "text": line.strip()})
    return out


def unparsed_tasks(spec_dir: Path) -> list[dict]:
    """Строки tasks.md, которые похожи на задачу, но в разбор не попали: `[{id, line, reason}]`.
    Причина — незаполненный шаблон по `unfilled_findings`: `parse_tasks` такие строки пропускает, чтобы
    шаблонные заготовки не считались задачами, а немой пропуск убрал бы задачу из `ready()` при чистом
    `validate`. Ответчик тот же, что у гейта, поэтому пример кода (фигурные скобки в inline-коде) задачей
    быть не мешает. Тишина — не «правило не применилось», а «правило применилось, и никто не узнал»."""
    path = spec_dir / "tasks.md"
    if not exists(path):
        return []
    out = []
    for n, line in enumerate(norm(read_text(path)).split("\n"), 1):
        m = TASK_RE.match(line)
        if not m:
            continue
        found = unfilled_findings(line)  # тот же ответчик, что у гейта: пример `{{slug}}` в коде — не находка
        if found:
            out.append(
                {
                    "id": m.group("id"),
                    "line": n,
                    "reason": tr(
                        "core.common.unparsed_tasks.1",
                        "не заполнено: {value1} — строка не разбирается как задача",
                        value1=", ".join(dict.fromkeys(found)),
                    ),
                }
            )
    return out


def parse_tasks(spec_dir: Path, *, findings: list[tuple[int, str]] | None = None) -> list[dict]:
    """tasks.md -> [{id, done, priority, text, reqs, deps, resources, parallel}].
    Строки с плейсхолдером в разбор не входят — их перечисляет `unparsed_tasks`, а `validate` называет."""
    path = spec_dir / "tasks.md"
    if not exists(path):
        return []
    return parse_tasks_text(read_text(path), findings=findings)


def _task_markup_errors(links: list[list[str]], deps: list[str], resources: list[str]) -> list[str]:
    """Проверяем исходные маркеры до отбора первой группы и фильтрации элементов."""
    problems = []
    if not deps:
        problems.append(tr("core.common._task_markup_errors.1", "нет deps, укажите (deps: —) или список зависимостей"))
    for name, groups in (("deps", deps), ("resources", resources), ("→", links)):
        if len(groups) > 1:
            problems.append(tr("core.common._task_markup_errors.2", "повтор маркера {name}", name=name))
    for group in deps:
        if not re.fullmatch(r"\s*(?:—|T-\d+(?:\s*,\s*T-\d+)*)\s*", group):
            problems.append(
                tr(
                    "core.common._task_markup_errors.3",
                    "неверное значение deps '{group}', ожидается — или список номеров задач через запятую",
                    group=group,
                )
            )
    for group in links:
        for ref in group:
            if not REQ_ROW_RE.fullmatch(ref):
                problems.append(tr("core.common._task_markup_errors.4", "неверный ID требования {ref}", ref=ref))
    return problems


def parse_tasks_text(text: str, *, findings: list[tuple[int, str]] | None = None) -> list[dict]:
    """Тот же разбор задач, но из ТЕКСТА: документ может прийти не из файла, а из ревизии
    (`DocSource.read`). Правила разбора остаются одни на оба пути —
    вторая копия разошлась бы с первой ровно там, где её никто не сверяет.

    `norm()` здесь обязателен: blob из `git show` приходит с теми переводами строк, что лежат в объекте,
    и без нормализации модель из ревизии разбиралась бы иначе, чем та же модель из файла."""
    tasks = []
    for n, line in enumerate(norm(text).split("\n"), 1):
        m = TASK_RE.match(line)
        if not m or is_unfilled(line):  # один ответчик на «плейсхолдер?» — см. unfilled_findings
            continue
        rest = m.group("rest")
        links = [[r.strip() for r in group.split(",")] for group in TASK_REQ_RE.findall(rest)]
        dm, rsm = TASK_DEPS_RE.findall(rest), TASK_RES_RE.findall(rest)
        if findings is not None:
            for reason in _task_markup_errors(links, dm, rsm):
                findings.append((n, f"{m['id']} — {reason}"))
        reqs = [ref for ref in links[0] if REQ_ROW_RE.fullmatch(ref)] if links else []
        deps = (
            [d.strip() for d in dm[0].replace("—", "").split(",") if d.strip() and re.fullmatch(r"T-\d+", d.strip())]
            if dm
            else []
        )
        resources = [r.strip() for r in rsm[0].split(",") if r.strip()] if rsm else []
        text = TASK_RES_RE.sub("", TASK_DEPS_RE.sub("", TASK_REQ_RE.sub("", rest)))
        text = re.sub(r"\s*\[P\]\s*$", "", text).strip(" —-")
        tasks.append(
            {
                "id": m.group("id"),
                "done": m.group("done").lower() == "x",
                "priority": m.group("prio") or "",
                "text": text.strip(),
                "reqs": reqs,
                "deps": deps,
                "resources": resources,
                "parallel": "[P]" in rest,
            }
        )
    return tasks


# ----------------------------------------------------------- таблицы markdown

# ЕДИНСТВЕННЫЙ разборщик строк таблиц: при делении строки `split("|")` ячейка с `\|` сдвигает все
# последующие — владелец становился бы статусом, deprecated читался бы как active, а число ячеек с шапкой
# не сверял бы никто. Здесь `\|` — экранированная черта (в значении остаётся `|`),
# а строка тела с числом ячеек ≠ шапке не отдаётся читателю вовсе: её нельзя читать по позиции.
_TABLE_SPLIT_RE = re.compile(r"(?<!\\)\|")


class TableProblem(NamedTuple):
    """Строка таблицы, которую читать нельзя: число ячеек не равно шапке. Печатается с файлом и строкой."""

    path: str
    line: int
    cells: int
    header: int

    def __str__(self) -> str:
        return tr(
            "core.common.__str__.1",
            "{value1}:{line}: ячеек {cells}, в шапке {header} — строка не прочитана",
            value1=self.path or "<text>",
            line=self.line,
            cells=self.cells,
            header=self.header,
        )


def table_cells(line: str) -> list[str] | None:
    """Ячейки строки markdown-таблицы — или None, если строка не таблицы. `\\|` внутри ячейки не делит её."""
    s = line.strip()
    if not s.startswith("|"):
        return None
    body = s[1:]
    if body.endswith("|") and not body.endswith("\\|"):
        body = body[:-1]
    return [c.strip().replace("\\|", "|") for c in _TABLE_SPLIT_RE.split(body)]


def is_table_separator(cells: list[str]) -> bool:
    """Разделитель шапки (`|---|:--:|`): ячейки только из `-`, `:` и пробелов."""
    return bool(cells) and not (set("".join(cells)) - set("-: "))


def table_rows(text: str, path: str = "") -> tuple[list[dict], list[TableProblem]]:
    """Строки тел ВСЕХ таблиц текста с их шапками, и `problems` — по одной на строку тела с числом ячеек ≠ шапке.

    Таблица — подряд идущие строки, начинающиеся с `|`: первая — шапка, разделитель пропускается, строка не
    таблицы закрывает её. Строка с отказом в `rows` не попадает: тихого сдвига не бывает, читатель видит её
    только в `problems` (путь, строка, ожидаемое и фактическое число ячеек)."""
    rows: list[dict] = []
    problems: list[TableProblem] = []
    header: list[str] | None = None
    for n, line in enumerate(norm(text).split("\n"), 1):
        cells = table_cells(line)
        if cells is None:
            header = None
            continue
        if header is None:
            header = cells
            continue
        if is_table_separator(cells):
            continue
        if len(cells) != len(header):
            problems.append(TableProblem(path, n, len(cells), len(header)))
            continue
        rows.append({"line": n, "header": header, "cells": cells, "raw": line})
    return rows, problems


def _doc_label(path: Path) -> str:
    """Имя документа для строк отказа: относительно репозитория, иначе как есть."""
    try:
        return path.relative_to(REPO).as_posix()
    except ValueError:
        return str(path)


# ------------------------------------------------------------------ ядро PRD

CORE_ID_IN_TEXT_RE = re.compile(r"\b(?:KPI|PS|NG|AP|CON|RISK|OQ)-\d+\b")


def _cell_text(cell: str) -> str:
    return re.sub(r"[*~`_]", "", cell).strip()


# Словарь колонки «Статус» ядра — ОДИН на всех читателей (`validate` и граф). Выведен из шаблона
# `sddcp/template/SDD/prd/core-TEMPLATE.md`: ячейки статуса там `active` и `open`, текст называет `deprecated`;
# тест держит равенство «ячейки шаблона ⊆ словарь ⊆ слова шаблона» с двух сторон.
CORE_STATUS_WORDS = ("active", "open", "deprecated")


class CoreStatusProblem(NamedTuple):
    """Ячейка «Статус» ядра со словом вне `CORE_STATUS_WORDS`. Печатается с файлом, строкой и значением: слово
    вне словаря молча становилось бы `active`, и закрытый вопрос выглядел бы открытым обязательством."""

    path: str
    line: int
    value: str

    def __str__(self) -> str:
        return tr(
            "core.common.__str__.2",
            "{value1}:{line}: статус '{value}' не из словаря ({value4})",
            value1=self.path or "<text>",
            line=self.line,
            value=self.value,
            value4=", ".join(CORE_STATUS_WORDS),
        )


def core_status_cell(cell: str) -> str:
    """Текст ячейки «Статус» без зачёркнутого: `~~active~~ deprecated` — статус deprecated, а зачёркнутое слово —
    история, не статус. Разметка (`*`, `` ` ``, `_`) снимается, как у первой ячейки."""
    return _cell_text(re.sub(r"~~.*?~~", "", cell))


def core_status_word(cell: str) -> str:
    """Слово статуса — ПЕРВОЕ слово ячейки «Статус» без зачёркнутого, в нижнем регистре; пояснение после него
    (`deprecated (с 2026-10)`, `open — ждём ответа`) статус не меняет. Слово вне `CORE_STATUS_WORDS` отдаётся как
    есть (`not active` → `not`, пустая ячейка → ``), и `read_core_status` называет ячейку ошибкой: статус по
    второму слову угадывать нельзя — отрицание или замена читались бы молчаливым «active»."""
    m = re.match(r"[\w-]+", core_status_cell(cell))
    return m.group(0).lower() if m else ""


def core_id_status():
    """Статус ID ядра — из его собственной строки: строки markdown-таблицы, первая ячейка которой
    (без `*`, `~`, `` ` ``, `_`) равна ID; значение — слово ячейки «Статус» этой таблицы (`core_status_word`:
    слово из `CORE_STATUS_WORDS`; слово вне словаря отдаётся как есть и уходит ошибкой в `core_status_problems()`),
    а в таблице без колонки «Статус» — deprecated/active по слову в собственной строке. Упоминания ID в других строках (принципы, ограничения, глоссарий, чужие строки) статус не задают: иначе
    закрытый вопрос, упомянутый в активной строке выше, оставался бы active, а преемник,
    названный в deprecated-строке, закрывался бы. Несколько собственных строк — первая из таблицы с
    колонкой «Статус», иначе первая: сводка без «Статус» выше определения статус не задаёт.
    ID без собственной строки — по первому упоминанию.

    Строки таблиц читает `table_rows`: строка с числом ячеек ≠ шапке не
    читается ни по позиции, ни «по всей строке» — она не попадает и в упоминания, а уходит в
    `core_status_problems()`; таблица без колонки «Статус» даёт слово в собственной строке."""
    return read_core_status()[0]


def core_status_problems() -> list[str]:
    """Строки ядра, прочитанные с отказом: число ячеек ≠ шапке (файл, строка, оба числа) или слово статуса вне
    `CORE_STATUS_WORDS` (файл, строка, значение); для `validate` — ошибки, для графа — предупреждения."""
    return [str(p) for p in read_core_status()[1]]


def read_core_status() -> tuple[dict, list[TableProblem | CoreStatusProblem]]:
    """({ID: статус}, problems) — один разбор на `core_id_status`, `core_status_problems` и граф."""
    if not exists(PRD_CORE):
        return {}, []
    text = norm(read_text(PRD_CORE))
    label = _doc_label(PRD_CORE)
    rows, problems = table_rows(text, label)
    refused = {p.line for p in problems}
    own: dict[str, tuple[bool, str]] = {}  # ID → (строка из таблицы с колонкой «Статус», статус)
    mentioned: dict[str, str] = {}  # ID → статус первого упоминания (фолбэк и порядок ключей)
    for row in rows:
        cells, names = row["cells"], [_cell_text(c) for c in row["header"]]
        status_col = next((i for i, name in enumerate(names) if name in ("Статус", "Status")), None)
        head = _cell_text(cells[0])
        if CORE_ID_IN_TEXT_RE.fullmatch(head):
            by_cell = status_col is not None
            if by_cell:
                status = core_status_word(cells[status_col])
                if status not in CORE_STATUS_WORDS:
                    problems.append(CoreStatusProblem(label, row["line"], core_status_cell(cells[status_col])))
            else:
                status = "deprecated" if "deprecated" in row["raw"].lower() else "active"
            entry = (by_cell, status)
            if head not in own or (entry[0] and not own[head][0]):
                own[head] = entry
    for n, line in enumerate(text.split("\n"), 1):
        if n in refused:  # непрочитанная строка не упоминание: её текста читатель не видел
            continue
        for i in CORE_ID_IN_TEXT_RE.findall(line):
            mentioned.setdefault(i, "deprecated" if "deprecated" in line.lower() else "active")
    return {i: (own[i][1] if i in own else status) for i, status in mentioned.items()}, problems


# --------------------------------------------------------------- профили


def profile_path(spec_class: str) -> Path:
    return PROFILES_DIR / f"{spec_class}.md"


def skill_path(name: str) -> Path:
    """Файл навыка каталога: `SDD/skills/<name>.md` — один ответчик на «где рецепт»."""
    return SKILLS_DIR / f"{str(name).strip()}.md"


def skill_front_matter(name: str) -> dict | None:
    """Front matter навыка (None — файла нет): `name`, `title`, `applies_to`, `status`."""
    return file_front_matter(skill_path(name))


def skill_names() -> list[str]:
    """Имена навыков каталога по файлам (без расширения), в алфавитном порядке."""
    return sorted(p.stem for p in glob(SKILLS_DIR, "*.md")) if is_dir(SKILLS_DIR) else []


def profile_for_type(spec_type: str) -> dict:
    return file_front_matter(profile_path(TYPE_TO_CLASS.get(spec_type, ""))) or {}


# --------------------------------------------------------------- ресурсы


def is_resource_id(token: str) -> bool:
    return bool(RESOURCE_RE.match(token))


def _resource_columns(cells):
    if cells[0].strip().lower() != "id":
        return None
    mapping = {}
    for i, cell in enumerate(cells):
        low = cell.strip().lower()
        if any(k in low for k in ("ресурс", "name", "имя", "компонент")):
            mapping.setdefault("name", i)
        elif "ответствен" in low or "responsib" in low:
            mapping["responsibility"] = i
        elif "завис" in low or "depend" in low:
            mapping["depends_on"] = i
        elif "владел" in low or "owner" in low:
            mapping["owner"] = i
        elif "статус" in low or "status" in low:
            mapping["status"] = i
    return mapping


def registry_doc() -> Path:
    """Документ-источник реестра ресурсов: `specs/resources.md` (свой гейт `registry`), а пока его нет —
    `specs/architecture.md` (совместимость со сгенерированными проектами и чекаутами до миграции).
    Функция, а не константа: пути зависят от cwd и подменяются в тестах, файл может появиться после импорта.

    Пути считаются от КАТАЛОГА, а не от производных констант (`RESOURCES_DOC`, `ARCHITECTURE`): те вычислены
    при импорте, и подмена `SPECS_DIR` в тесте их не двигает. Через фолбэк на `ARCHITECTURE` этот ответчик
    утащил бы в население документов проекта архитектуру ПЛАТФОРМЫ — синтетический корень получил бы требование
    записи `registry` к чужому файлу."""
    resources = SPECS_DIR / "resources.md"
    return resources if exists(resources) else SPECS_DIR / "architecture.md"


def project_documents() -> list[dict]:
    """Документы проекта как ДАННЫЕ — **единственный** ответчик на «какие документы подчинены гейтам, какой у
    них гейт, где их запись и с кем сверять `--by`».

    Одна строка на ДОКУМЕНТ: `path`, `target` (цель `sdd approve`), `record` (файл записи), `gate` (имя
    гейта), `owner_doc` (у кого спрашивают владельца). Цель с несколькими документами — несколько строк с
    одним `target`: у `gate1` это архитектура и конституция с общей записью `project.md`.

    Население читают `approve.resolve_targets`, `approve.owner_for`, `validate.check_approvals` и
    `validate.gated_doc_candidates` — все отсюда. Свой список у любого из них разошёлся бы с остальными:
    документ, добавленный в один слой, в режиме `approvals` остался бы без цели гейта («спека specs/agents
    не найдена»), а его `approved` без записи никто бы не назвал.

    Строка реестра указывает на `registry_doc()`, то есть при отсутствии `specs/resources.md` — на
    архитектуру: цель `sdd approve registry` в таком проекте обязана оставаться разрешимой. Требование
    записи при этом не удваивается, потому что читатель населения отбрасывает ПОВТОРНЫЙ путь: архитектуру
    уже закрыла строка `gate1`, которая идёт раньше.

    Функция, а не константа, и пути считаются от каталогов (`SPECS_DIR`, `ROOT`), а не от производных
    констант вроде `ARCHITECTURE`: те вычислены при импорте, и подмена каталога в тесте их не двигает."""
    constitution = SPECS_DIR / "constitution.md"
    architecture = SPECS_DIR / "architecture.md"
    agents = ROOT / "AGENTS.md"
    registry = registry_doc()
    return [
        {"path": PRD_CORE, "target": "prd", "record": APPROVALS_DIR / "prd.md", "gate": "prd", "owner_doc": PRD_CORE},
        {
            "path": architecture,
            "target": "gate1",
            "record": APPROVALS_DIR / "project.md",
            "gate": "gate1",
            "owner_doc": architecture,
        },
        {
            "path": constitution,
            "target": "gate1",
            "record": APPROVALS_DIR / "project.md",
            "gate": "gate1",
            "owner_doc": constitution,
        },
        {
            "path": registry,
            "target": "registry",
            "record": APPROVALS_DIR / "registry.md",
            "gate": "registry",
            "owner_doc": registry,
        },
        {
            "path": agents,
            "target": "agents",
            "record": APPROVALS_DIR / "agents.md",
            "gate": "agents",
            "owner_doc": agents,
        },
    ]


def resource_registry() -> dict:
    """ID -> {kind, name, responsibility, depends_on, owner, status} из таблицы реестра ресурсов
    (`registry_doc()`: specs/resources.md, иначе specs/architecture.md)."""
    doc = registry_doc()
    if not exists(doc):
        return {}
    return registry_from_text(read_text(doc))


def registry_from_text(text: str) -> dict:
    """Тот же реестр ресурсов, но из ТЕКСТА документа (источник может быть ревизией, а не файлом).
    Разбор таблицы — один на оба пути; `norm()` по той же причине, что и в `parse_tasks_text`.
    Строка с числом ячеек ≠ шапке в реестр не попадает и по позиции не читается — она в `registry_problems`."""
    return read_registry(text)[0]


def registry_problems(text: str | None = None) -> list[str]:
    """Строки реестра, не прочитанные `registry_from_text` (число ячеек ≠ шапке): файл, строка, оба числа.
    Без `text` читается документ реестра; для `validate`."""
    if text is None:
        doc = registry_doc()
        text = read_text(doc) if exists(doc) else ""
    return [str(p) for p in read_registry(text)[1]]


def read_registry(text: str, path: str = "") -> tuple[dict, list[TableProblem]]:
    """({ID: строка реестра}, problems) — один разбор на `registry_from_text` и `registry_problems`."""
    result: dict = {}
    default = {"name": 1, "responsibility": 2, "depends_on": 3, "owner": 4, "status": 5}
    rows, problems = table_rows(text, path or _doc_label(registry_doc()))
    for row in rows:
        cells = row["cells"]
        if len(cells) < 2 or is_unfilled(row["raw"]) or not is_resource_id(cells[0]):
            continue
        cols = _resource_columns(row["header"]) or default  # шапка ЭТОЙ таблицы; не-реестровая — умолчания

        def cell(key, cols=cols, cells=cells):
            i = cols.get(key, default.get(key))
            return cells[i].strip() if i is not None and i < len(cells) else ""

        deps = [
            d.strip()
            for d in cell("depends_on").replace("—", " ").split(",")
            if d.strip() and is_resource_id(d.strip())
        ]
        result[cells[0]] = {
            "kind": cells[0].split(":")[0],
            "name": cell("name"),
            "responsibility": cell("responsibility"),
            "depends_on": deps,
            "owner": cell("owner"),
            "status": cell("status") or "active",
        }
    return result, problems


# ---------------------------------------------------------------- индексы


def specs_index_header() -> str:
    return doc_text(
        "core.common.module.5",
        "# Specs Index\n"
        "\n"
        "> ГЕНЕРИРУЕТСЯ: `sdd validate --fix`. Руками не редактировать.\n"
        "\n"
        "| ID | Seq | Type | Class | Status | Owner | Origin | Resources |\n"
        "|----|-----|------|-------|--------|-------|--------|-----------|\n",
    )


def specs_index_empty_hint() -> str:
    return doc_text(
        "core.common.module.6", "\n_Спеков пока нет. Создайте первую: `sdd new feat <slug> --owner <имя>`_\n"
    )


def generate_specs_index() -> str:
    rows = []
    for d in spec_dirs():
        info = parse_spec_id(d.name) or {"type": "?", "class": "?"}
        fm = file_front_matter(main_doc(d)) or {}
        rows.append(
            "| {id} | {seq} | {t} | {c} | {s} | {o} | {org} | {res} |".format(
                id=d.name,
                seq=fm.get("seq") or "—",
                t=fm.get("type", info["type"]),
                c=info["class"],
                s=fm.get("status", "?"),
                o=fm.get("owner", "?"),
                org=fm.get("origin", "?") or "—",
                res=", ".join(spec_resources(d)) or "—",
            )
        )
    return specs_index_header() + ("\n".join(rows) + "\n" if rows else specs_index_empty_hint())


def adr_index_header() -> str:
    return doc_text(
        "core.common.module.7",
        "# ADR Index\n"
        "\n"
        "> ГЕНЕРИРУЕТСЯ: `sdd validate --fix`. Руками не редактировать.\n"
        "\n"
        "| ADR | Title | Status |\n"
        "|-----|-------|--------|\n",
    )


def adr_index_empty_hint() -> str:
    return doc_text(
        "core.common.module.8",
        "\n_ADR пока нет. Создаются агентом из `adr/TEMPLATE.md` при значимых архитектурных решениях._\n",
    )


def adr_files():
    if not exists(ADR_DIR):
        return []
    return sorted(p for p in glob(ADR_DIR, "*.md") if p.name not in ("INDEX.md", "TEMPLATE.md"))


def adr_id_of(path: Path) -> str:
    """ID ADR = имя файла: adr/<ГГГГММДД>-<тема>.md → ADR-<ГГГГММДД>-<тема>."""
    return f"ADR-{path.stem}"


def generate_adr_index() -> str:
    rows = []
    for p in adr_files():
        text = norm(read_text(p))
        title = next((ln[2:].strip() for ln in text.split("\n") if ln.startswith("# ")), p.stem)
        m = re.search(r"\*\*Status:\*\*\s*([A-Za-z]+)", text)
        rows.append(f"| {p.name} | {title} | {m.group(1) if m else '?'} |")
    return adr_index_header() + ("\n".join(rows) + "\n" if rows else adr_index_empty_hint())


def specs_index() -> Path:
    """Индекс спек лежит в каталоге, который он индексирует: путь берётся от `SPECS_DIR` в момент вызова.
    Путь, связанный с корнем на импорте, расходился бы с подменённым каталогом: индекс одного дерева уходил бы
    в другое."""
    return SPECS_DIR / "INDEX.md"


def adr_index() -> Path:
    """Индекс ADR — в каталоге `ADR_DIR` на момент вызова, по тому же правилу, что `specs_index`."""
    return ADR_DIR / "INDEX.md"


def write_indexes() -> None:
    """Индексы спек и ADR — каждый в свой каталог и только если текст изменился. Запись тем же текстом — тоже
    запись в дерево: на дереве только для чтения она падает, а в рабочей копии трогает файл без причины.
    Каталога нет — нечего индексировать: он не создаётся ради одного индекса."""
    for path, text in ((specs_index(), generate_specs_index()), (adr_index(), generate_adr_index())):
        if not path.parent.is_dir() or (path.is_file() and path.read_bytes() == text.encode("utf-8")):
            continue
        write_text(path, text)


# ------------------------------------------------------------ отпечаток

SOURCE_DIRS = ("prd", "specs", "adr", "memory", "profiles")


def fingerprint(root: Path = ROOT, *, tree: IndexTree | None = None) -> str:
    """sha256 всех .md-источников графа: меняется файл — меняется отпечаток (graph_status).

    Порядок обхода задаётся кортежем компонентов (`parts`), а не сравнением `Path` и не склейкой пути в строку.

    `sorted(base.rglob("*.md"))` сравнивает `Path`, а на Windows `PurePath` сравнивается БЕЗ УЧЁТА РЕГИСТРА —
    `INDEX.md` и `architecture.md` меняются местами, порядок хеширования другой, отпечаток другой: один и тот же
    коммит дал бы на Windows и в контейнере CI разные отпечатки, и `graph_status().stale` на Windows возвращал бы
    true ВСЕГДА — свежесть графа стала бы вечным шумом, а инструменты — «advisory» навсегда.

    Склейка в строку (`as_posix()`) разницу НЕ лечит: разделитель `/` (0x2F) коллирует против `-` (0x2D), `.`
    (0x2E) и цифр иначе, чем граница компонента — `specs/feat-x.md` и `specs/feat/x.md` встают в другом порядке.
    Сравнение `PurePosixPath` — это сравнение кортежа компонентов, поэтому ключ `parts` воспроизводит линуксовый
    порядок на любой ОС: отпечаток совпадает с `Meta.fingerprint` графа, собранного в CI."""
    h = hashlib.sha256()
    for d in SOURCE_DIRS:
        base = root / d
        if not (tree.exists(base) if tree else base.exists()):
            continue
        paths = tree.rglob(base, "*.md") if tree else base.rglob("*.md")
        for p in sorted(paths, key=lambda q: q.relative_to(root).parts):
            if "templates" in p.parts or "prompts" in p.parts or "personal" in p.parts or p.name == "journal.md":
                continue
            h.update(p.relative_to(root).as_posix().encode("utf-8"))
            data = tree.read_bytes(p) if tree else p.read_bytes()
            h.update(hashlib.sha256(data.replace(b"\r\n", b"\n")).digest())
    return h.hexdigest()


# Неизменные русские значения для старых вызовов и зеркала шаблона.
with using(Languages("ru", "ru")):
    GRAPH_HINT = graph_hint()
    SPECS_INDEX_HEADER = specs_index_header()
    SPECS_INDEX_EMPTY_HINT = specs_index_empty_hint()
    ADR_INDEX_HEADER = adr_index_header()
    ADR_INDEX_EMPTY_HINT = adr_index_empty_hint()
