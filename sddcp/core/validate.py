"""`sdd validate [--fix]` — исполняемые проверки процесса. Код выхода: 0 чисто, 1 нарушения."""

from __future__ import annotations

import functools
import hashlib
import os
import posixpath
import re
import subprocess
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from ..i18n import tr
from . import common as sdd
from . import prereq


class Report:
    def __init__(self, done_text_since: str = "off"):
        self.done_text_since = done_text_since
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.info: list[str] = []
        self.done_text: dict[Path, str] | None = None if done_text_since == "off" else {}

    def err(self, msg: str) -> None:
        self.errors.append(msg)

    def warn(self, msg: str) -> None:
        self.warnings.append(msg)


def rel(path: Path) -> str:
    try:
        return path.relative_to(sdd.ROOT).as_posix()
    except ValueError:
        return str(path)


REQ_ROW_RE = sdd.REQ_ROW_RE  # один ответчик на вид id требования
REQ_LITERAL_RE = sdd.REQ_LITERAL_RE  # ответчик на «не заполнено?» живёт в common
APPROVED_RE = re.compile(
    r"^APPROVED\s+(\S+)\s+by\s+.+?\s+\d{4}-\d{2}-\d{2}\S*\s*$", re.M
)  # имя может содержать пробелы; ts в конце
RISK_COLUMN_RE = re.compile(r"^\|.*(риск|risk).*\|\s*$", re.I | re.M)
LINK_RE = re.compile(r"\]\(([^)\s]+)\)")
# Внутри строки границы примера — одинаковые серии из одной или двух обратных кавычек.
LINK_EXAMPLE_RE = re.compile(r"(?<![\\`])(`{1,2})(?!`)[^\n]*?(?<!`)\1(?!`)")


def check_spec_dirs(r: Report, *, only: frozenset[str] | None = None, pop: Population | None = None) -> None:
    """`only` сужает схему имени и обязательные файлы. Единственность `seq` и `uid` под населением `pop`: повтор у
    спеки из `only` печатается целиком, у остальных — только тот, которого нет в HEAD; front matter читается по
    первым строкам и только когда коммит трогает спеку (`uniqueness_scope`). Без `pop` — по всем спекам."""
    front, standing = (None, frozenset()) if pop is None else uniqueness_scope(pop)
    seen_seq: dict[str, str] = {}
    seen_uid: dict[str, str] = {}
    for d in sdd.spec_dirs():
        judged = only is None or rel(d) in only
        info = sdd.parse_spec_id(d.name)
        if not info:
            if judged:
                r.err(
                    tr(
                        "core.validate.check_spec_dirs.1",
                        "specs/{name}: имя не по схеме <тип>-<slug> (типы: {value2})",
                        name=d.name,
                        value2=", ".join(sdd.SPEC_TYPES),
                    )
                )
            continue
        required = ["spec.md"] if info["type"] == "quick" else ["requirements.md", "plan.md", "tasks.md"]
        for name in required:
            if judged and not sdd.exists(d / name):
                r.err(
                    tr(
                        "core.validate.check_spec_dirs.2",
                        "specs/{name}: отсутствует {name_2}",
                        name=d.name,
                        name_2=name,
                    )
                )
        if front is not None and d.name not in front:
            continue
        fm = front[d.name] if front is not None else (sdd.file_front_matter(sdd.main_doc(d)) or {})
        seq = (fm.get("seq") or "").strip()
        if seq:
            if seq in seen_seq and (judged or ("seq", d.name, seen_seq[seq]) not in standing):
                r.err(
                    tr(
                        "core.validate.check_spec_dirs.3",
                        "specs/{name}: seq {seq} уже занят ({value3})",
                        name=d.name,
                        seq=seq,
                        value3=seen_seq[seq],
                    )
                )
            seen_seq[seq] = d.name
        uid = (fm.get("uid") or "").strip()
        if uid:
            if uid in seen_uid and (judged or ("uid", d.name, seen_uid[uid]) not in standing):
                r.err(
                    tr(
                        "core.validate.check_spec_dirs.4",
                        "specs/{name}: uid дублирует {value2}",
                        name=d.name,
                        value2=seen_uid[uid],
                    )
                )
            seen_uid[uid] = d.name


def check_front_matter(r: Report, *, only: frozenset[str] | None = None) -> None:
    for d in judged_specs(only):
        info = sdd.parse_spec_id(d.name)
        if not info:
            continue
        main = sdd.main_doc(d)
        if sdd.exists(main):
            fm = sdd.file_front_matter(main)
            if fm is None:
                r.err(tr("core.validate.check_front_matter.1", "{rel}: нет front matter (---)", rel=rel(main)))
            else:
                if fm.get("id") != d.name:
                    r.err(
                        tr(
                            "core.validate.check_front_matter.2",
                            "{rel}: id '{value2}' != имя папки '{name}'",
                            rel=rel(main),
                            value2=fm.get("id"),
                            name=d.name,
                        )
                    )
                if fm.get("type") != info["type"]:
                    r.err(
                        tr(
                            "core.validate.check_front_matter.3",
                            "{rel}: type '{value2}' != тип из имени '{type}'",
                            rel=rel(main),
                            value2=fm.get("type"),
                            type=info["type"],
                        )
                    )
                if fm.get("status") not in sdd.STATUSES:
                    r.err(
                        tr(
                            "core.validate.check_front_matter.4",
                            "{rel}: недопустимый status '{value2}' (допустимо: {value3})",
                            rel=rel(main),
                            value2=fm.get("status"),
                            value3=", ".join(sdd.STATUSES),
                        )
                    )
                if not fm.get("owner") or sdd.is_unfilled(fm.get("owner", "")):
                    r.warn(tr("core.validate.check_front_matter.5", "{rel}: owner не заполнен", rel=rel(main)))
                if not fm.get("uid"):
                    r.err(
                        tr(
                            "core.validate.check_front_matter.6",
                            "{rel}: нет uid — создавайте спеки через `sdd new`",
                            rel=rel(main),
                        )
                    )
                if fm.get("schema_version") not in (None, sdd.SCHEMA_VERSION):
                    r.warn(f"{rel(main)}: schema_version {fm.get('schema_version')} != {sdd.SCHEMA_VERSION}")
        plan = d / "plan.md"
        if sdd.exists(plan):
            fm = sdd.file_front_matter(plan)
            if fm is None:
                r.err(tr("core.validate.check_front_matter.7", "{rel}: нет front matter (---)", rel=rel(plan)))
            else:
                if fm.get("id") != d.name:
                    r.err(
                        tr(
                            "core.validate.check_front_matter.8",
                            "{rel}: id '{value2}' != имя папки '{name}'",
                            rel=rel(plan),
                            value2=fm.get("id"),
                            name=d.name,
                        )
                    )
                if fm.get("status") not in sdd.STATUSES:
                    r.err(
                        tr(
                            "core.validate.check_front_matter.9",
                            "{rel}: недопустимый status '{value2}'",
                            rel=rel(plan),
                            value2=fm.get("status"),
                        )
                    )


def doc_status(path: Path) -> str | None:
    """Статус документа: у спеки — по её главному документу (`tasks.md` следует за `plan.md`), у остальных —
    по СВОЕМУ front matter.

    Статус инструкций агенту (`ROOT/AGENTS.md`) берётся из их собственного front matter, а не из статуса
    конституции: подмена стала бы ВТОРЫМ ответчиком на уже отвеченный вопрос — гейты, дрейф и проверка
    владельцев читают своё front matter, а проверка плейсхолдеров прочла бы чужое. В свежем проекте
    (конституция `draft`) это принимало бы незаполненные инструкции при ЛЮБОМ их статусе, а в обратную сторону
    называло бы документу статус, которого у него нет. Так же `gate_drift_incidents` на вопрос «вернули ли
    документ в in-review» получил бы про инструкции ответ о конституции.

    Документ без своего front matter статуса не получает (`None`) — и это НЕ то же самое, что `draft`:
    `check_placeholders` на неизвестный статус отвечает ошибкой. Для инструкций, пришедших из шаблона,
    front matter есть (`status: in-review`); проект, где его нет, увидит ошибку и заведёт его: у полноправного
    документа свой статус обязателен."""
    parent = path.parent
    if parent.parent == sdd.SPECS_DIR and parent.name != "templates":
        if path.name == "plan.md":
            return (sdd.file_front_matter(path) or {}).get("status")
        if path.name == "tasks.md":  # tasks.md пишется после gate3 — его статус = статус plan.md
            plan = parent / "plan.md"
            return (sdd.file_front_matter(plan) or {}).get("status") if sdd.exists(plan) else None
        return (sdd.file_front_matter(sdd.main_doc(parent)) or {}).get("status")
    fm = sdd.file_front_matter(path)
    return fm.get("status") if fm is not None else None


# `strip_code` и `unfilled_findings` живут в `common`: тот же вопрос
# задают `parse_tasks`, стражи таблиц, pre-commit и сборка графа. Здесь они — псевдонимы для вызывающих `validate`.
strip_code = sdd.strip_code
unfilled_findings = sdd.unfilled_findings


@functools.lru_cache(maxsize=8)
def _all_md_paths(root: Path, tree: int) -> tuple[Path, ...]:
    """ОДИН обход дерева за прогон: сырой список `*.md`, БЕЗ фильтров.

    Кешируется именно СЫРОЙ список, а фильтр остаётся поштучным, потому что вызовы `doc_paths` не
    эквивалентны: у них разные наборы `extra_skips`. Кеш готового отфильтрованного списка отдал бы
    одному из вызовов чужой ответ, то есть сделал бы проверку быстрой и НЕВЕРНОЙ.

    Чистится на входе в `run()`: внутри одного процесса дерево между прогонами меняется (так
    устроены тесты), и переживший прогон список отвечал бы об устаревшем дереве.

    Корень — АРГУМЕНТ, а не `sdd.ROOT` изнутри: `common.ROOT` подменяют на другое (например, синтетическое)
    дерево, и кеш без корня в ключе отдал бы одному корню пути другого. Ключ кеша обязан включать законно
    меняющийся параметр.

    Дерево — тоже АРГУМЕНТ (`tree` — `common.tree_token()`: 0 — диск, иначе ключ дерева прогона): под суждением
    коммита обход идёт по индексу, и список другого дерева, оставшийся в кеше, отдал бы суждению файлы, которых в
    коммите нет, и спрятал бы те, что есть только в нём."""
    return tuple(sorted(sdd.rglob(root, "*.md")))


def doc_paths(*extra_skips: Path) -> Iterator[Path]:
    """Единственный обход документов SDD в `validate`: `*.md` под корнем без `.git`,
    замороженных каталогов (`common.frozen_dirs()` — `legacy/`, история чужого процесса) и пропусков самой проверки
    (`extra_skips` — каталоги-предки: шаблоны, prompts, personal, approvals — у каждой проверки свои).
    Проверки не держат своих `rglob` и своих списков пропусков: иначе какая-то из них не знала бы про `legacy`.
    Staged-проверка pre-commit (`run(staged=True)`) идёт тем же набором проверок — пропуск приходит отсюда же."""
    skips = {*sdd.frozen_dirs(), *extra_skips}
    paths = _all_md_paths(sdd.ROOT, sdd.tree_token())  # обход один на прогон; фильтр — свой у каждого вызывающего
    for path in paths:
        if ".git" in path.parts or any(s in path.parents for s in skips):
            continue
        yield path


def judged_specs(only: frozenset[str] | None) -> list[Path]:
    """Каталоги спек, которые судит проверка: все или те, чей ключ (`rel`) в `only`."""
    dirs = sdd.spec_dirs()
    return dirs if only is None else [d for d in dirs if rel(d) in only]


def check_placeholders(r: Report, *, only: frozenset[str] | None = None) -> None:
    for path in doc_paths(
        sdd.TEMPLATES_DIR, sdd.ROOT / "prd" / "prompts", sdd.ROOT / "memory" / "personal", sdd.APPROVALS_DIR
    ):
        # Под населением документ спеки судится и тогда, когда в круге лишь каталог его спеки: статус он берёт у
        # плана или главного документа (`doc_status`), и коммит, меняющий только этот статус, иначе вносил бы
        # ошибку в нетронутый документ молча. Документы вне каталогов спек — по своему ключу.
        spec_dir = path.parent if path.parent.parent == sdd.SPECS_DIR and path.parent.name != "templates" else None
        if only is not None and rel(path) not in only and (spec_dir is None or rel(spec_dir) not in only):
            continue
        if "TEMPLATE" in path.name or path.name in ("INDEX.md", "journal.md"):
            continue  # журнал — лог коммитов, не текст спеки
        found = unfilled_findings(sdd.read_text(path))
        # Слоты СВОЕГО шаблона ищутся где угодно в тексте экземпляра, включая инлайн-код: в шаблоне
        # инструкций строки Toolchain (`Build`/`Test`/`Lint`) стоят именно там, и `strip_code` прятал бы их от
        # проверки — заполненным считалось бы всё, кроме команд сборки, тестов и линта.
        found += [s for s in sdd.slot_findings(path) if s not in found]
        if not found:
            continue
        status = doc_status(path)
        sample = ", ".join(sorted(set(found))[:3])
        if status in ("draft", "in-review"):
            continue
        if status in ("approved", "done"):
            r.err(
                tr(
                    "core.validate.check_placeholders.1",
                    "{rel}: незаполненные плейсхолдеры при статусе {status}: {sample}",
                    rel=rel(path),
                    status=status,
                    sample=sample,
                )
            )
        else:
            r.err(
                tr(
                    "core.validate.check_placeholders.2",
                    "{rel}: незаполненные плейсхолдеры: {sample}",
                    rel=rel(path),
                    sample=sample,
                )
            )


def check_origin(r: Report, *, only: frozenset[str] | None = None, pop: Population | None = None) -> None:
    """Под населением `pop` спеки вне `only` судятся только по токенам, которые коммит мог сломать: удалённый путь
    и ID ядра, чей вердикт он сменил (`origin_losses`); их front matter читается по первым строкам."""
    core_ids = sdd.core_id_status()
    lost = None if pop is None else origin_losses(pop, core_ids)
    for d in judged_specs(only) if lost is None else sdd.spec_dirs():
        own = only is None or rel(d) in only
        main = sdd.main_doc(d)
        fm = sdd.file_front_matter(main) if own else leading_front_matter(main)
        if not fm:
            continue
        origin = fm.get("origin", "").strip()
        if origin in ("none", ""):
            continue
        if origin == "[]":
            if own:
                r.warn(
                    tr(
                        "core.validate.check_origin.1",
                        "{rel}: origin пуст — укажите ID из ядра, путь к чартеру или none",
                        rel=rel(main),
                    )
                )
            continue
        for token in sdd.list_tokens(origin):
            if not own and not lost(token):
                continue
            if sdd.CORE_ID_RE.match(token):
                if not sdd.exists(sdd.PRD_CORE):
                    r.err(
                        tr(
                            "core.validate.check_origin.2",
                            "{rel}: origin '{token}', но prd/core.md не существует",
                            rel=rel(main),
                            token=token,
                        )
                    )
                elif token not in core_ids:
                    r.err(
                        tr(
                            "core.validate.check_origin.3",
                            "{rel}: origin '{token}' не найден в prd/core.md",
                            rel=rel(main),
                            token=token,
                        )
                    )
                elif core_ids[token] == "deprecated":
                    r.warn(
                        tr(
                            "core.validate.check_origin.4",
                            "{rel}: origin '{token}' помечен deprecated в ядре",
                            rel=rel(main),
                            token=token,
                        )
                    )
            elif token.startswith("incident:"):
                continue
            elif "/" in token:
                if not sdd.exists(sdd.ROOT / token):
                    r.err(
                        tr(
                            "core.validate.check_origin.5",
                            "{rel}: origin-файл '{token}' не существует",
                            rel=rel(main),
                            token=token,
                        )
                    )
            else:
                r.err(
                    tr(
                        "core.validate.check_origin.6",
                        "{rel}: origin '{token}' — не ID ядра, не путь и не none",
                        rel=rel(main),
                        token=token,
                    )
                )


def blank_code_blocks(text: str) -> str:
    return re.sub(r"```.*?```", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)


def check_links(r: Report, *, only: frozenset[str] | None = None, pop: Population | None = None) -> None:
    """Под населением `pop` документ вне `only` судится только ссылками на пути, которых коммит лишил дерево
    (`removed_paths`): остальные его ссылки коммит не меняет. Коммит без удалений документов вне `only` не читает."""
    gone = frozenset() if pop is None else removed_paths(pop)
    for path in doc_paths(sdd.TEMPLATES_DIR, sdd.ROOT / "prd" / "prompts", sdd.ROOT / "memory" / "personal"):
        own = only is None or gone is None or rel(path) in only
        if not own and not gone:
            continue
        text = blank_code_blocks(sdd.norm(sdd.read_text(path)))
        # Пробел сохраняет границу: части ссылки по разные стороны кода не склеиваются.
        text = LINK_EXAMPLE_RE.sub(" ", text)
        for m in LINK_RE.finditer(text):
            target = m.group(1)
            if target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            file_part = target.split("#")[0]
            if not file_part or sdd.is_unfilled(file_part):
                continue
            if not own and same_path(path.parent / file_part) not in gone:
                continue
            if not sdd.exists(path.parent / file_part):
                r.err(
                    tr(
                        "core.validate.check_links.1",
                        "{rel}:{value2}: битая ссылка: {target}",
                        rel=rel(path),
                        value2=text[: m.start()].count(chr(10)) + 1,
                        target=target,
                    )
                )


def requirement_ids(spec_dir: Path, *, findings: list[tuple[int, str]] | None = None) -> set[str]:
    main = sdd.main_doc(spec_dir)
    ids: set[str] = set()
    if sdd.exists(main):
        for n, line in enumerate(sdd.norm(sdd.read_text(main)).split("\n"), 1):
            # ID — ПЕРВАЯ ячейка через единственный разборщик строк таблиц: она не зависит от
            # числа хвостовых ячеек, поэтому строка с «|» внутри кода в описании ID не теряет
            cells = sdd.table_cells(line)
            if cells and REQ_ROW_RE.match(cells[0]):
                ids.add(cells[0])
            elif cells and findings is not None:
                token = re.match(sdd.REQ_CANDIDATE, cells[0])
                if token and not REQ_ROW_RE.fullmatch(token[0]):
                    findings.append(
                        (n, tr("core.validate.requirement_ids.1", "неверный ID требования {value1}", value1=token[0]))
                    )
    return ids


def check_requirement_home(r: Report, *, only: frozenset[str] | None = None) -> None:
    for d in judged_specs(only):
        main = sdd.main_doc(d)
        for doc in sorted(sdd.glob(d, "*.md")):
            if doc == main:
                continue
            for line in sdd.norm(sdd.read_text(doc)).split("\n"):
                cells = sdd.table_cells(line)
                if cells and REQ_ROW_RE.match(cells[0]):
                    r.warn(
                        tr(
                            "core.validate.check_requirement_home.1",
                            "{rel}: строка требования вне {name} — дом требований только {name_2}",
                            rel=rel(doc),
                            name=main.name,
                            name_2=main.name,
                        )
                    )
                    break


def _resource_kind_problem(token: str, allowed: list[str]) -> str | None:
    kind = token.split(":")[0]
    if allowed and kind not in allowed:
        return tr(
            "core.validate._resource_kind_problem.1",
            "ресурс '{token}' (kind {kind}) не разрешён профилем класса (resource_kinds: {value3})",
            token=token,
            kind=kind,
            value3=", ".join(allowed),
        )
    return None


def check_resource_token(r: Report, doc: Path, token: str, registry: dict, allowed: list[str]) -> None:
    if not sdd.RESOURCE_RE.match(token):
        r.err(
            tr(
                "core.validate.check_resource_token.1",
                "{rel}: resources '{token}' — не kind:name (kind ∈ {value3})",
                rel=rel(doc),
                token=token,
                value3=", ".join(sdd.RESOURCE_KINDS),
            )
        )
        return
    if token not in registry:
        r.err(
            tr(
                "core.validate.check_resource_token.2",
                "{rel}: resources '{token}' не найден в реестре ресурсов ({rel_2})",
                rel=rel(doc),
                token=token,
                rel_2=rel(sdd.registry_doc()),
            )
        )
        return
    if registry[token]["status"] == "deprecated":
        r.warn(
            tr(
                "core.validate.check_resource_token.3",
                "{rel}: resources '{token}' помечен deprecated",
                rel=rel(doc),
                token=token,
            )
        )
    elif registry[token]["status"] == "planned":
        r.warn(
            tr(
                "core.validate.check_resource_token.4",
                "{rel}: resources '{token}' помечен planned — ресурс ещё не реализован",
                rel=rel(doc),
                token=token,
            )
        )
    if problem := _resource_kind_problem(token, allowed):
        r.err(f"{rel(doc)}: {problem}")


def check_resources(r: Report, *, only: frozenset[str] | None = None) -> None:
    registry = sdd.resource_registry()
    for d in judged_specs(only):
        info = sdd.parse_spec_id(d.name)
        if not info:
            continue
        doc = sdd.plan_doc(d)
        if not sdd.exists(doc):
            continue
        fm = sdd.file_front_matter(doc) or {}
        tokens = sdd.list_tokens(fm.get("resources"))
        allowed = sdd.list_tokens(sdd.profile_for_type(info["type"]).get("resource_kinds"))
        if not tokens:
            if fm.get("status") in ("approved", "done") and info["type"] != "quick":
                r.warn(
                    tr(
                        "core.validate.check_resources.1",
                        "{rel}: resources не заполнен — impact и координация не увидят спеку",
                        rel=rel(doc),
                    )
                )
            continue
        for token in tokens:
            check_resource_token(r, doc, token, registry, allowed)


def check_tasks(r: Report, *, only: frozenset[str] | None = None) -> None:
    registry = sdd.resource_registry()
    historical = []
    for d in judged_specs(only):
        info = sdd.parse_spec_id(d.name)
        if not info:
            continue
        main, doc = sdd.main_doc(d), d / "tasks.md"
        main_status = doc_status(main)
        status = doc_status(doc)  # статус plan.md: до gate3 tasks.md — заготовка
        rows: list[tuple[int, str]] = []
        lines: list[tuple[int, str]] = []
        reqs = requirement_ids(d, findings=rows)
        tasks = [] if info["type"] == "quick" else sdd.parse_tasks(d, findings=lines)
        for path, state, findings in ((main, main_status, rows), (doc, status, lines)):
            # У завершённой спеки план может остаться approved. Прошлые ошибки не блокируют весь проект.
            emit = historical.append if main_status == "done" else r.err if state == "approved" else r.warn
            for n, reason in findings:
                emit(
                    tr("core.validate.check_tasks.1", "{rel}: строка {n} — {reason}", rel=rel(path), n=n, reason=reason)
                )
        if info["type"] == "quick":
            continue
        if status != "draft":  # в draft заготовки шаблона законны; дальше пропущенная строка — по
            for u in sdd.unparsed_tasks(d):
                if status not in ("approved", "done") and sdd.is_unfilled(u["reason"]):
                    continue  # шаблонная строка до gate3 — норма, не находка; после gate3 — предупреждение
                r.warn(
                    tr(
                        "core.validate.check_tasks.2",
                        "{rel}: {id} (строка {line}) не разобрана — {reason}; в ready() она не попадёт",
                        rel=rel(d / "tasks.md"),
                        id=u["id"],
                        line=u["line"],
                        reason=u["reason"],
                    )
                )
        if not tasks:
            continue
        allowed = sdd.list_tokens(sdd.profile_for_type(info["type"]).get("resource_kinds"))
        ids = [t["id"] for t in tasks]
        # В draft tasks.md ещё заполняется (строки-плейсхолдеры не парсятся) —
        # битые deps там предупреждение; с approved — ошибка.
        draft = main_status in ("draft", "in-review")
        report = r.warn if draft else r.err
        for t in sorted({x for x in ids if ids.count(x) > 1}):
            r.err(tr("core.validate.check_tasks.3", "{rel}: задача {t} объявлена несколько раз", rel=rel(doc), t=t))
        for t in tasks:
            for dep in t["deps"]:
                if dep not in ids:
                    report(
                        tr(
                            "core.validate.check_tasks.4",
                            "{rel}: {id} deps ссылается на несуществующую {dep}",
                            rel=rel(doc),
                            id=t["id"],
                            dep=dep,
                        )
                    )
            if t["id"] in t["deps"]:
                r.err(tr("core.validate.check_tasks.5", "{rel}: {id} зависит сама от себя", rel=rel(doc), id=t["id"]))
            for token in t["resources"]:
                if not sdd.is_resource_id(token):
                    r.err(
                        tr(
                            "core.validate.check_tasks.6",
                            "{rel}: {id} resources '{token}' — не kind:name",
                            rel=rel(doc),
                            id=t["id"],
                            token=token,
                        )
                    )
                elif token not in registry:
                    r.err(
                        tr(
                            "core.validate.check_tasks.7",
                            "{rel}: {id} resources '{token}' нет в реестре",
                            rel=rel(doc),
                            id=t["id"],
                            token=token,
                        )
                    )
                elif problem := _resource_kind_problem(token, allowed):
                    emit = r.err if status in ("approved", "done") else r.warn
                    if main_status == "done":
                        emit = historical.append
                    emit(f"{rel(doc)}: {t['id']} — {problem}")
            for q in t["reqs"]:
                if reqs and q not in reqs:
                    r.warn(
                        tr(
                            "core.validate.check_tasks.8",
                            "{rel}: {id} ссылается на {q}, которого нет в {name}",
                            rel=rel(doc),
                            id=t["id"],
                            q=q,
                            name=sdd.main_doc(d).name,
                        )
                    )
    if historical:
        r.warn(tr("core.validate.check_tasks.9", "Ошибки разметки в завершённых спеках: ") + "; ".join(historical))


ADR_FILE_REF_RE = re.compile(r"\badr/([\w-]+)\.md\b")


def check_adr_refs(r: Report, *, only: frozenset[str] | None = None, pop: Population | None = None) -> None:
    """ADR, на которые ссылаются plan.md, должны существовать (обещанные решения — написаны). Под населением `pop`
    планы спек вне `only` читаются, только если коммит удаляет ADR, и судятся только ссылками на удалённые ADR."""
    gone = frozenset() if pop is None else removed_paths(pop)
    back = gone is None or any(os.path.dirname(p) == same_path(sdd.ADR_DIR) for p in gone)
    for d in sdd.spec_dirs() if pop is not None and back else judged_specs(only):
        own = only is None or gone is None or rel(d) in only
        plan = d / "plan.md"
        if not sdd.exists(plan):
            continue
        for m in ADR_FILE_REF_RE.finditer(sdd.norm(sdd.read_text(plan))):
            if sdd.is_unfilled(m.group(1)):
                continue
            if not own and same_path(sdd.ADR_DIR / f"{m.group(1)}.md") not in gone:
                continue
            if not sdd.exists(sdd.ADR_DIR / f"{m.group(1)}.md"):
                status = (sdd.file_front_matter(plan) or {}).get("status")
                (r.err if status in ("approved", "done") else r.warn)(
                    tr(
                        "core.validate.check_adr_refs.1",
                        "{rel}: ссылка на несуществующий ADR adr/{value2}.md",
                        rel=rel(plan),
                        value2=m.group(1),
                    )
                )


def dod_sections() -> set[str]:
    """`## + feat / ai` → {feat, ai}; базовый профиль не считается."""
    path = sdd.SPECS_DIR / "definition-of-done.md"
    if not sdd.exists(path):
        return set()
    out: set[str] = set()
    for m in re.finditer(r"^## \+\s*([^\n(]+)", sdd.read_text(path), re.M):
        out |= {x.strip() for x in m.group(1).split("/") if x.strip()}
    return out


def check_profiles(r: Report) -> None:
    used = {(sdd.parse_spec_id(d.name) or {}).get("class") for d in sdd.spec_dirs()}
    for c in sorted(c for c in used if c):
        if not sdd.exists(sdd.profile_path(c)):
            r.warn(tr("core.validate.check_profiles.1", "profiles/{c}.md отсутствует — класс задач без профиля", c=c))
    sections = dod_sections()
    for path in sorted(sdd.glob(sdd.ROOT / "profiles", "*.md")):
        fm = sdd.file_front_matter(path) or {}
        if not fm.get("class"):
            continue
        for kind in sdd.list_tokens(fm.get("resource_kinds")):
            if kind not in sdd.RESOURCE_KINDS:
                r.err(
                    tr(
                        "core.validate.check_profiles.2",
                        "{rel}: resource_kinds '{kind}' не из {value3}",
                        rel=rel(path),
                        kind=kind,
                        value3="|".join(sdd.RESOURCE_KINDS),
                    )
                )
        for dod in sdd.list_tokens(fm.get("dod")):
            if sections and dod not in sections:
                r.err(
                    tr(
                        "core.validate.check_profiles.3",
                        "{rel}: dod '{dod}' без секции `## + {dod}` в specs/definition-of-done.md",
                        rel=rel(path),
                        dod=dod,
                    )
                )


def plan_step_rows(plan: Path) -> list[dict]:
    """Строки таблиц шагов плана: `[{step, prod}]`. Таблица шагов — та, чья шапка несёт колонку риск-класса
    (`RISK_COLUMN_RE`); первая клетка строки — номер шага. Один разбор на `prod_steps` и на сверки
    саморевью: второго чтения таблицы нет."""
    rows: list[dict] = []
    in_steps = False
    prev_table = False
    for line in sdd.read_text(plan).split("\n"):
        s = line.strip()
        is_row = s.startswith("|")
        if is_row and not prev_table:  # первая строка таблицы — шапка
            in_steps = bool(RISK_COLUMN_RE.match(s))
        prev_table = is_row
        if not is_row or not in_steps:
            continue
        cells = sdd.table_cells(s) or []  # единственный разборщик строк таблиц
        first = cells[0] if cells else ""
        if not first or first == "#" or set(first) <= set("-: ") or RISK_COLUMN_RE.match(s):
            continue
        rows.append({"step": first, "prod": "side_effect_prod" in s})
    return rows


def prod_steps(plan: Path) -> list[str]:
    """Номера шагов таблиц плана (Runbook / Migration Steps) с риск-классом side_effect_prod."""
    return [r["step"] for r in plan_step_rows(plan) if r["prod"]]


E2E_PATH_RESOURCES = ("cmp:core-hooks", "cmp:core-taskcmd", "cmp:core-validate")
"""Ресурсы, чей код исполняется ВНУТРИ git-хука или в пост-merge пути.

Список ЯВНЫЙ, а не вычисленный: неявный критерий «всё, что зовётся из хуков» пришлось бы считать по графу
вызовов, а список читается глазами и правится строкой. `cmp:core-validate` здесь не по названию, а по месту
исполнения — `hooks.py` зовёт `validate(fix=False, staged=True)` и ненулевым кодом ОТКЛОНЯЕТ коммит."""

E2E_OPTOUT_RE = re.compile(r"^e2e (?:не требуется|not required):[ \t]*\S", re.M)
r"""Опт-аут строкой В ДОКУМЕНТЕ. Без него дешевле всего обойти правило, убрав ресурс из `resources:`, —
а по тому же полю считается след лизы и пересечения с соседями, то есть обход был бы дороже дефекта.
Опт-аут — СВОЯ СТРОКА (`^`), а не упоминание: иначе документ, который ОПИСЫВАЕТ опт-аут (спека с этим правилом, профиль
класса, шаблон DoD), первым же от правила и освобождался бы: правило промолчало бы там, где обязано отказать.
Причина обязательна и ОДНОЙ СТРОКОЙ: класс `[ \t]` вместо `\s` намеренно — `\s` включает перевод строки,
и `\s*\S` принял бы за причину первое слово СЛЕДУЮЩЕЙ строки, то есть «e2e не требуется:»
без слов снимало бы отказ."""

APPROVED_NUM_RE = re.compile(r"\bAPPROVED\s+(\d+)\b")
STEP_REF_RE = re.compile(r"\b(?:шаг(?:а|е|у|ом)?|step)\s+(\d+)\b", re.I)


def check_selfcheck(r: Report, memo: dict | None = None, *, only: frozenset[str] | None = None) -> None:
    """Саморевью механизмом: три сверки, которые автор не видит в своём документе.

    (а) Условие DoD уже `ok`, а главный документ в `draft`/`in-review` — работа не начиналась, значит условие
        скорее всего не различает «до» и «после». Предупреждение. `approved`/`done` не проверяются вовсе.
    (б) Строка `APPROVED <n>` (в плане и главном документе — любое упоминание, в журнале — только полная строка
        `APPROVED_RE`, как её читает `check_approval_steps`), чей номер не совпадает ни с одним `side_effect_prod`-шагом
        таблицы плана. Ошибка: цена промаха — отвергнутая строка на единственном необратимом шаге.
    (в) Ссылка «шаг N» в прозе, где N нет первой клеткой ни одной строки таблицы шагов. Предупреждение.
        Ловит только НЕСУЩЕСТВУЮЩИЙ номер; существующий, но не тот шаг — предмет ревьюера.
    (г) Спека, чей `resources:` называет код в хуковом пути (`E2E_PATH_RESOURCES`), а условия `evidence:e2e`
        в DONE нет. `in-review` — ОШИБКА: статус сам означает «прошу
        gate2», то есть автор утверждает полноту. `draft` — предупреждение: отказ на черновике держал бы в
        заложниках КАЖДЫЙ коммит автора, потому что `validate` зовётся из pre-commit на каждом.
        `approved`/`done` — молчание: правило не ретроактивно, закрытые спеки его не знают. Снимается
        строкой «e2e не требуется: <причина>» в главном документе — иначе дешевле всего убрать ресурс из
        `resources:`, а по нему же считается след лизы."""
    for d in judged_specs(only):
        main = sdd.main_doc(d)
        status = (sdd.file_front_matter(main) or {}).get("status")
        # (а)
        if status in ("draft", "in-review") and sdd.dod_section(d):
            green = [i["text"] for i in dod_items(d, None, memo) if i["state"] == "ok"]
            if green:
                shown = "; ".join(t[:60] for t in green[:3]) + (
                    tr(
                        "core.validate.check_selfcheck.1",
                        " и ещё {value1}",
                        value1=len(green) - 3,
                    )
                    if len(green) > 3
                    else ""
                )
                r.warn(
                    tr(
                        "core.validate.check_selfcheck.2",
                        "specs/{name}: условие DoD зелёное до работы ({len}: {shown}) — статус {status}; проверьте, что "
                        "условие различает «до» и «после»",
                        name=d.name,
                        len=len(green),
                        shown=shown,
                        status=status,
                    )
                )
        # (г)
        if status in ("draft", "in-review") and sdd.dod_section(d):
            hot = sorted(
                set(sdd.list_tokens((sdd.file_front_matter(sdd.plan_doc(d)) or {}).get("resources")))
                & set(E2E_PATH_RESOURCES)
            )
            conds = [i.get("condition") or {} for i in sdd.parse_dod(d)]
            has_e2e = any(c.get("type") == "evidence" and (c.get("arg") or "").strip() == "e2e" for c in conds)
            if hot and not has_e2e and not E2E_OPTOUT_RE.search(sdd.read_text(main) or ""):
                msg = tr(
                    "core.validate.check_selfcheck.3",
                    "specs/{name}: {value2} — код в хуковом пути, а условия `evidence:e2e` в DONE нет; добавьте "
                    "пункт «- [ ] … <!-- check: evidence:e2e -->» либо строку «e2e не требуется: <причина>» в "
                    "{name_2}",
                    name=d.name,
                    value2=", ".join(hot),
                    name_2=main.name,
                )
                (r.err if status == "in-review" else r.warn)(msg)
        plan = d / "plan.md"
        if not sdd.exists(plan):
            continue
        rows = plan_step_rows(plan)
        if not rows:
            continue  # таблицы шагов нет — сверять не с чем
        steps = {x["step"] for x in rows}
        prods = {x["step"] for x in rows if x["prod"]}
        # (б) В плане и главном документе ищем упоминание APPROVED с номером даже в прозе.
        # В журнале используем тот же APPROVED_RE, что и check_approval_steps. Иначе ссылку
        # на одобрение внутри текста замечания можно ошибочно принять за само одобрение.
        # Тогда сверка отклонит коммит из-за цитаты в неизменяемой истории журнала.
        if prods:
            nums = {n for p in (plan, main) if sdd.exists(p) for n in APPROVED_NUM_RE.findall(sdd.read_text(p))}
            journal = d / "journal.md"
            if sdd.exists(journal):
                nums |= set(APPROVED_RE.findall(sdd.read_text(journal)))
            wrong = sorted(nums - prods, key=lambda n: (not n.isdigit(), int(n) if n.isdigit() else 0, n))
            if wrong:
                r.err(
                    tr(
                        "core.validate.check_selfcheck.4",
                        "specs/{name}: APPROVED {value2} не совпадает с шагом side_effect_prod плана ({value3}) — строка "
                        "одобрения на необратимом шаге будет отвергнута",
                        name=d.name,
                        value2=", ".join(wrong),
                        value3=", ".join(sorted(prods, key=int)),
                    )
                )
        # (в)
        prose = [sdd.read_text(p) for p in (plan, main) if sdd.exists(p)]
        missing = sorted({n for t in prose for n in STEP_REF_RE.findall(t)} - steps, key=int)
        if missing:
            r.warn(
                tr(
                    "core.validate.check_selfcheck.5",
                    "specs/{name}: в тексте упомянут шаг {value2}, которого нет в таблице шагов плана",
                    name=d.name,
                    value2=", ".join(missing),
                )
            )


def check_approval_steps(r: Report, *, only: frozenset[str] | None = None) -> None:
    """ops/devops со статусом done: каждый side_effect_prod-шаг плана подтверждён строкой
    `APPROVED <шаг> by <имя> <ISO-ts>` в journal.md (профили: approval:oncall / approval:change)."""
    for d in judged_specs(only):
        info = sdd.parse_spec_id(d.name) or {}
        if info.get("class") not in ("ops", "devops"):
            continue
        if (sdd.file_front_matter(sdd.main_doc(d)) or {}).get("status") != "done":
            continue
        plan = d / "plan.md"
        if not sdd.exists(plan):
            continue
        steps = prod_steps(plan)
        if not steps:
            if not RISK_COLUMN_RE.search(sdd.read_text(plan)):
                r.warn(
                    tr(
                        "core.validate.check_approval_steps.1",
                        "specs/{name}: класс {value2} со статусом done, но в plan.md нет таблицы с колонкой риск-класса "
                        "— шаги side_effect_prod не размечены, approval-гейт не проверялся",
                        name=d.name,
                        value2=info["class"],
                    )
                )
            continue
        journal = d / "journal.md"
        approved = set(APPROVED_RE.findall(sdd.read_text(journal))) if sdd.exists(journal) else set()
        missing = [s for s in steps if s not in approved]
        if missing:
            r.err(
                tr(
                    "core.validate.check_approval_steps.2",
                    "specs/{name}: статус done, но шаги side_effect_prod без одобрения в journal.md: {value2} (строка "
                    "`APPROVED <шаг> by <имя> <ISO-ts>`)",
                    name=d.name,
                    value2=", ".join(missing),
                )
            )


def index_row_keys(text: str) -> list[str]:
    """Ключи строк таблицы индекса — первая колонка (id спеки, имя файла ADR); шапка и разделитель пропущены."""
    keys = []
    for line in sdd.norm(text).split("\n"):
        s = line.strip()
        if not s.startswith("|") or set(s) <= set("|-: "):
            continue
        cells = sdd.table_cells(s) or []  # единственный разборщик строк таблиц
        cell = cells[0] if cells else ""
        if cell and cell not in ("ID", "ADR"):
            keys.append(cell)
    return keys


def index_problem(current: str, known: set[str], limit: int | None = 5) -> str:
    """Что в тексте индекса не мог дать генератор при документах `known`: строки без документа и дубли ключа;
    пусто — ничего. Печать называет первые `limit` ключей; сравнение двух ответов идёт с `limit=None`, иначе новая
    строка без документа пряталась бы за пятью стоящими."""
    keys = index_row_keys(current)
    alien = [k for k in dict.fromkeys(keys) if k not in known]
    dupes = [k for k in dict.fromkeys(keys) if keys.count(k) > 1]
    return "; ".join(
        p
        for p in (
            tr("core.validate.index_problem.1", "строки без документа: {value1}", value1=", ".join(alien[:limit]))
            if alien
            else "",
            tr("core.validate.index_problem.2", "дубли ключа: {value1}", value1=", ".join(dupes[:limit]))
            if dupes
            else "",
        )
        if p
    )


def check_indexes(r: Report, fix: bool, *, pop: Population | None = None) -> None:
    """Индекс — производные данные (`ГЕНЕРИРУЕТСЯ: sdd validate --fix`), и на `main` его пересобирает
    пост-merge половина `sdd integrate`. Поэтому «устарел» — предупреждение: требовать регенерацию от
    каждого пишущего означало бы требовать её и от ревьюера, чей коммит меняет одну строку `status:`, —
    а два таких review-MR от одного `main` конфликтовали бы по INDEX.md на сервере, где пользовательский
    драйвер `merge=ours` не исполняется.
    Ошибкой остаётся то, чего генератор не даёт вовсе: строка про несуществующий документ и дубль ключа.

    Под населением `pop` судится только ошибочная ветка индексов, которые задевает коммит (`reached_indexes`), и
    генератор не запускается: документ строки узнаётся по имени — ключ строки генератора и есть имя документа."""
    entries = (
        [
            (sdd.specs_index(), sdd.generate_specs_index(), "specs/INDEX.md", None, None),
            (sdd.adr_index(), sdd.generate_adr_index(), "adr/INDEX.md", None, None),
        ]
        if pop is None or fix
        else reached_indexes(pop)
    )
    for path, generated, label, known, before in entries:
        current = sdd.norm(sdd.read_text(path)).rstrip() if sdd.exists(path) else ""
        if generated is not None:
            if current == sdd.norm(generated).rstrip():
                continue
            if fix:
                sdd.write_text(path, generated)
                print(tr("core.validate.check_indexes.1", "[fix] {label} перегенерирован", label=label))
                continue
            known = set(index_row_keys(generated))
        what = index_problem(current, known)
        if what and (before is None or index_problem(current, known, None) != index_problem(current, before, None)):
            r.err(
                tr(
                    "core.validate.check_indexes.2",
                    "{label} правлен руками ({what}) — генератор таких строк не даёт: sdd validate --fix",
                    label=label,
                    what=what,
                )
            )
        elif not what and generated is not None:
            r.warn(
                tr(
                    "core.validate.check_indexes.3",
                    "{label} устарел — индекс пересоберёт sdd-integrate после merge (локально: sdd validate --fix); "
                    "коммит статуса его трогать не обязан",
                    label=label,
                )
            )


def last_approval_hashes(approval_file: Path, gate: str) -> dict[str, str]:
    return _last_approval(approval_file, gate)[0]


def _last_approval(approval_file: Path, gate: str) -> tuple[dict[str, str], bool]:
    if not sdd.exists(approval_file):
        return {}, False
    result: dict[str, str] = {}
    bypass = False
    current = None
    for line in sdd.norm(sdd.read_text(approval_file)).split("\n"):
        m = re.match(r"^## (\S+)\s*\|", line)
        if m:
            current = m.group(1)
            if current == gate:
                result = {}
                head = GATE_HEADER_RE.match(line)
                bypass = bool(head and re.search(r"\|\s*no-dod\s*(?=\||$)", line[head.end(3) :]))
            continue
        m = re.match(r"^sha256 ([0-9a-f]{64})\s+(.+)$", line.strip())
        if m and current == gate:
            result[m.group(2).strip()] = m.group(1)
    return result, bypass


GATE_HEADER_RE = re.compile(r"^## (\S+)\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*(?:\|.*)?$")
GATE_STATUS = {
    "prd": "approved",
    "gate1": "approved",
    "gate2": "approved",
    "gate3": "approved",
    "gate4": "done",
    "registry": "approved",
}


def approval_records(approval_file: Path) -> list[dict]:
    """Записи файла approvals по порядку: [{gate, at, by, hashes: {rel-путь: sha256}}]."""
    if not sdd.exists(approval_file):
        return []
    return approval_records_text(sdd.read_text(approval_file))


def approval_records_text(text: str) -> list[dict]:
    """То же по содержимому файла — источником может быть срез ветки (`git show <branch>:…`),
    а не рабочее дерево."""
    out: list[dict] = []
    for line in sdd.norm(text).split("\n"):
        head = GATE_HEADER_RE.match(line)
        if head:
            out.append({"gate": head.group(1), "at": head.group(2), "by": head.group(3), "note": None, "hashes": {}})
            continue
        note = re.match(r"^note:\s*(.*)$", line)
        if note and out and out[-1]["note"] is None:  # первая строка записи; до первого заголовка — как любая
            out[-1]["note"] = note.group(1).strip()  # посторонняя строка, молча
            continue
        m = re.match(r"^sha256 ([0-9a-f]{64})\s+(.+)$", line.strip())
        if m and out:
            out[-1]["hashes"][m.group(2).strip()] = m.group(1)
    return out


def git_gate_text(text: str) -> str:
    """Документ гейта из Git, как при чтении с диска и из индекса через utf-8-sig.
    Убирается ровно одна сигнатура. К уже декодированному тексту рабочего дерева не применять."""
    return text.removeprefix("\ufeff")


def hash_as_of_text(text: str, status: str | None, marks: bool = True) -> str:
    """sha256 текста так, как он выглядел бы со статусом момента записи гейта: строка `status:` приводится
    к ожидаемому значению, отметки `[x]` в секции DONE — к `[ ]`, остальное — как
    есть. Так возврат `approved → in-review` и отметка выполненного пункта DoD не считаются расхождением, а
    изменённый текст — считается. `marks=False` — хеш без нормализации отметок: другая форма записи гейта, где
    `[x]` вошли в хеш как есть (такие записи стоят у документов под gate4); `drift_of_record` принимает обе."""
    import hashlib

    text = sdd.norm(text)
    if marks:
        text = sdd.normalize_dod_marks(text)
    if status:
        text = sdd.with_status(
            text, status
        )  # только строка статуса front matter — `status:` в теле хешируется как текст
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def hash_as_of(path: Path, status: str | None) -> str:
    return hash_as_of_text(sdd.read_text(path), status)


def gate_of(key: str, status: str) -> str:
    """Имя гейта по документу и статусу — то же соответствие, что у `sdd approve`/`GATE_STATUS`."""
    if key == "prd/core.md":
        return "prd"
    if key in ("specs/constitution.md", "specs/architecture.md"):
        return "gate1"
    if key == "specs/resources.md":
        return "registry"
    if key.endswith("/plan.md"):
        return "gate3"
    return "gate4" if status == "done" else "gate2"


def cat_file_batch(specs: list[str], cwd: str) -> dict[str, str | None]:
    """Тексты объектов `<ревизия>:<путь>` одним `git cat-file --batch`; нет объекта — None. Размер в заголовке —
    в байтах, поэтому разбор идёт по байтам, декодирование — на выходе."""
    import subprocess

    from . import hooks

    try:
        proc = subprocess.run(
            ["git", "cat-file", "--batch"],
            input="".join(s + "\n" for s in specs).encode("utf-8"),
            capture_output=True,
            cwd=cwd,
            env={**os.environ, **hooks.GIT_ENV},
        )
    except Exception:
        return {}
    out: dict[str, str | None] = {}
    data, pos = proc.stdout, 0
    for spec in specs:
        nl = data.find(b"\n", pos)
        if nl < 0:
            break
        head = data[pos:nl].split()
        if len(head) < 3 or head[-2] != b"blob":
            out[spec] = None  # "missing": следующая запись
            pos = nl + 1
            continue
        size = int(head[-1])
        out[spec] = data[nl + 1 : nl + 1 + size].decode("utf-8", "replace")
        pos = nl + 1 + size + 1
    return out


def gate_commit_records(keys: list[str], ref: str = "HEAD", only: frozenset[str] | None = None) -> dict[str, dict]:
    """Режим `mr`: запись гейта — **гейт-коммит** в истории `ref`, последний,
    поставивший документу `status: approved|done`. Форма та же, что у записи `approvals/` ({gate, at, by, hashes}),
    плюс `commit` — поэтому `drift_of_record`, `gate_drift`, `gate_drift_incidents` и `gate_stale` не знают,
    откуда запись. Хеш — `hash_as_of_text` текста документа в этом коммите с тем же статусом (те же нормализации,
    что у записи approvals). Коммит, снявший статус (approved → in-review), гейтом не считается — берётся
    предыдущий. Какой статус коммит поставил, отвечает `status_of` по текстам обеих сторон
    (единственный ответчик на статус): `-G ^status:` — только предфильтр коммитов, трогавших строку `status:`,
    значение из диффа не читается (`"done"` в кавычках и `status:` в теле дали бы ложный ответ). Два вызова git на
    весь набор документов:
    один `log -G … --name-only` по всем путям (новейшие первыми) и один `cat-file --batch` за текстами обеих
    сторон каждого кандидата — иначе вызовов git было бы по числу документов. Нет истории/git —
    пусто.

    `only` — документы, чьи записи нужны (None — все `keys`). Pathspec прохода — все `keys` при любом `only`: git
    судит TREESAME по всему pathspec, и с путём одного документа обход слияния, TREESAME одному родителю по этому
    пути, шёл бы по одной стороне, а «первый годный кандидат сверху» стал бы другим коммитом. `only` сужает только
    чтение текстов кандидатов и выдачу; ответ о каждом документе из `only` тот же, что без него."""
    from . import hooks

    if not keys:
        return {}
    prefix = sdd.sdd_prefix()
    cwd = str(sdd.REPO)
    paths = set(f"{prefix}{k}" for k in keys)
    try:
        log = hooks.git(
            "log",
            "--format=%x01%H%x02%an%x02%ai",
            "--name-only",
            "-G",
            r"^status:",
            ref,
            "--",
            *sorted(paths),
            cwd=cwd,
            check=False,
        )
    except Exception:
        return {}
    cands: list[tuple[str, str, str, str]] = []  # (path, sha, by, at) — новейшие первыми
    for chunk in log.split("\x01")[1:]:
        header, _, body = chunk.partition("\n")
        parts = header.split("\x02")
        if len(parts) < 3:
            continue
        sha, by, at = parts[0], parts[1], parts[2]
        cands += [(f.strip(), sha, by, at) for f in body.splitlines() if f.strip() in paths]
    if only is not None:
        cands = [c for c in cands if (c[0][len(prefix) :] if c[0].startswith(prefix) else c[0]) in only]
    if not cands:
        return {}
    blobs = cat_file_batch([f"{sha}:{p}" for p, sha, _, _ in cands] + [f"{sha}^:{p}" for p, sha, _, _ in cands], cwd)
    out: dict[str, dict] = {}
    for path, sha, by, at in cands:
        key = path[len(prefix) :] if path.startswith(prefix) else path
        if key in out:
            continue
        after = blobs.get(f"{sha}:{path}") or ""
        status = sdd.status_of(after)
        if status not in ("approved", "done") or status == sdd.status_of(blobs.get(f"{sha}^:{path}") or ""):
            continue  # снял статус или не трогал его — не гейт-коммит
        out[key] = {
            "gate": gate_of(key, status),
            "at": at[:16],
            "by": by,
            "commit": sha,
            "hashes": {key: hash_as_of_text(git_gate_text(after), status)},
        }
    return out


def _status_at_head(key: str) -> str | None:
    """None означает, что в HEAD нет документа или статуса. Сбой чтения передаётся вызывающему коду."""
    from .gates import blob

    return sdd.status_of(blob("HEAD", f"{sdd.sdd_prefix()}{key}", cwd=str(sdd.REPO)))


def gate_commit_record(key: str, ref: str = "HEAD") -> dict | None:
    """Один документ — тонкая обёртка над `gate_commit_records`."""
    return gate_commit_records([key], ref).get(key)


class MergeUnreadable(RuntimeError):
    """Обе стороны слияния прочитать не удалось — это ОТВЕТ проверки, а не пустой индекс.

    Вид `merge_unreadable`, внятный текст с выходом (`git add` либо `git merge --abort`) и отказ на приёмке —
    так же это состояние разобрано для свежести прогонов. Отдельный класс, а не `GitError`, нужен ровно затем,
    чтобы вызывающий мог отличить «не смогли посмотреть ОБЕ стороны» от любого другого сбоя git и не подменить
    его молчанием «гейтов нет»: такая подмена скрывала бы дрейф гейтов."""

    kind = "merge_unreadable"


def merge_answer_once(memo: dict | None) -> str | None:
    """Ответ «идёт ли слияние» — ОДИН на прогон: ревизия, покрывающая обе стороны, или None вне слияния.

    НОСИТЕЛЬ — аргумент, а не память на модуле. Модульный кеш отдал бы второму построению `gate_record_index`
    устаревший ответ после `git merge --abort`; `memo is None` — поэтому не отказ, а законный путь БЕЗ памяти,
    по которому идут и `approve`, и `taskcmd`. Память живёт столько же, сколько прогон:
    её создаёт точка входа (`acceptance_memo`), и следующий прогон спрашивает заново: память не переживает
    прогон, что важно для долгоживущих процессов (например, MCP-сервера).

    ЛЕНИВО: здесь ничего не считается заранее — память наполняется на первой НУЖДЕ. Память стоит между двумя
    запретами: ПОМНИТЬ дольше вызова нельзя (второе построение индекса получило бы устаревший ответ), и
    СПРАШИВАТЬ git раньше, чем есть что сверять, тоже нельзя.

    ОДИН ОТВЕТ НА ДВА МАРШРУТА. Ответчика спрашивают из ДВУХ разных мест: `merge_aware_ref` (по разу на
    каждого потребителя индекса, `check_approvals` и `check_gate_drift`) и ленивое замыкание `history_ref`
    внутри `evidence_freshness`. Без общей памяти это ТРИ вопроса за прогон; память только в индексе дала бы
    2, а не 1; хуже — два читателя судили бы по РАЗНЫМ историям слияния, ровно против
    чего стоит докстринг `merge_aware_ref` («свежесть и дрейф судили бы по разным историям»).
    Делить ответ законно потому, что оба маршрута спрашивают про ОДИН каталог: `merge_aware_ref` идёт с
    `cwd=str(sdd.REPO)`, а `history_ref` — с `cwd=_rc()`, и `_rc()` возвращает ровно `str(sdd.REPO)`.

    ОТКАЗ ТОЖЕ ЗАПОМИНАЕТСЯ. Память только УСПЕХА сделала бы «один раз на прогон» ложью именно на пути
    отказа: `write-tree` падает на неслитом индексе, и каждый следующий читатель спрашивал бы снова.
    Исключение отдаётся тем же объектом, поэтому `merge_aware_ref` ловит его (`GitError` →
    `MergeUnreadable`), а `history_ref` пропускает наружу."""
    from . import hooks

    # `cwd` обязателен, и это не перестраховка: `--git-path MERGE_HEAD` отвечает путём ОТНОСИТЕЛЬНО
    # рабочего каталога git-процесса, поэтому без него помощник молча отвечает «слияния нет» всюду,
    # где команду запустили не из корня (докстринг `merge_revision` предупреждает ровно об этом, а
    # `gate_commit_records` рядом по той же причине ходит с `cwd=str(sdd.REPO)`). Из другого каталога ответ
    # был бы «HEAD» во ВСЕХ состояниях, включая идущее слияние, — расширение не действовало бы и выглядело
    # работающим.
    cwd = str(sdd.REPO)
    if memo is None:
        return hooks.merge_revision(cwd=cwd)
    key = ("merge_revision", cwd)
    if key not in memo:
        try:
            memo[key] = hooks.merge_revision(cwd=cwd)
        except hooks.GitError as exc:
            memo[key] = exc
            raise
    answer = memo[key]
    if isinstance(answer, BaseException):
        raise answer
    return answer


def merge_aware_ref(ref: str, memo: dict | None = None) -> str:
    """Ревизия, из истории которой берутся записи гейтов: во время слияния — покрывающая ОБЕ стороны.

    Во время слияния история не одна: создаваемый коммит — потомок HEAD и всех голов `MERGE_HEAD`, и
    записи гейтов живут на обеих сторонах. Проверка, читающая только `HEAD`, объявляет ложный дрейф на
    документе, который автор не трогал, — и отвергает слияние в ОБЕ стороны.

    Ревизию строит ОДИН ответчик — `hooks.merge_revision`, тот же, что у свежести прогонов
    (`evidence_freshness.history_ref`). Вторая копия работы с `MERGE_HEAD` разошлась бы
    с первой на первой же правке, и тогда свежесть и дрейф судили бы по разным историям.

    Явную ревизию не расширяем: вызывающий (`taskcmd.gate_stale_warnings`, `integrate --dry-run`) спрашивает про
    КОНКРЕТНОЕ дерево, и подмешивать туда вторую сторону значило бы отвечать не на его вопрос.

    Вызов стоит ЗДЕСЬ, а не внутри `gate_commit_records`: там `git log` обёрнут в `except Exception:
    return {}`, то есть «историю прочитать не удалось» уже неотличимо от «гейтов нет», и отказ ответчика,
    попав внутрь, стал бы тем же молчанием."""
    if ref != "HEAD":
        return ref
    from . import hooks

    try:
        # `cwd` и память прогона живут в `merge_answer_once` — там же объяснено,
        # почему каталог обязателен и почему ответ делится с ленивым маршрутом свежести.
        rev = merge_answer_once(memo)
    except hooks.GitError as exc:
        # `write-tree` падает на неслитом индексе — самый частый вид этого состояния. Ошибка идёт
        # НАРУЖУ названным видом: проглотить её здесь значило бы вернуть «гейтов нет», то есть ровно ту
        # неразличимость «гейтов нет» и «историю не прочитали».
        raise MergeUnreadable(
            tr(
                "core.validate.merge_aware_ref.1",
                "не удалось прочитать обе стороны слияния: {value1}. Разрешите конфликты (`git add`) или прервите "
                "слияние (`git merge --abort`) и повторите",
                value1=sdd.redact_dsn(exc),
            )
        ) from exc
    if rev is None:  # слияния нет — ревизия без изменений, ни одного лишнего решения
        return ref
    return rev


def gate_record_index(
    approvals: dict[str, str | None] | None = None, ref: str = "HEAD", memo: dict | None = None, keys=None
) -> dict[str, dict]:
    """Индекс «путь документа → последняя запись гейта» за **один** проход по `approvals/`.

    Режим `mr`: источник записей — гейт-коммиты истории `ref` (`gate_commit_record`), а не файлы; `approvals`
    тогда не читаются (файлы остаются архивом). Во время слияния ревизию
    даёт `merge_aware_ref` — одна на обе стороны.

    Файлы разбираются один раз на весь вызов, а не на каждый документ: иначе число разборов росло бы
    квадратично по числу спек.

    «Последняя» — по **времени записи** (`at`), а не по имени файла: перебор по алфавиту сделал бы победителем
    `registry.md` вместо более позднего `project.md`. При равном времени побеждает более поздняя строка
    (файлы — по имени, записи — по порядку в файле).

    `approvals` — переопределение источника для отдельных файлов: имя файла → содержимое (`None` — в этой
    ревизии файла нет). Так `integrate --dry-run` берёт записи из той же ревизии, что и документ.

    `keys` (режим mr) — документы, чьи записи нужны вызывающему; None — все кандидаты. Проход истории тот же
    при любом наборе (`gate_commit_records`, `only`), сужается выдача. Набор входит в ключ памяти: индекс
    другого набора — другой ответ, и второй вызов с другим набором — ещё один проход."""
    if sdd.gates_mode() == "mr":
        # ОДИН индекс на прогон, а не на вызывающего: иначе `memo`, ушедший только в `merge_aware_ref`,
        # оставил бы построение индекса заново на каждый вход с одинаковой подписью (ref=HEAD, approvals=None,
        # memo передан), и каждый звал бы `gate_candidates()` плюс чтение истории.
        # Ключ — РАЗРЕШЁННАЯ ревизия и набор документов, и этого достаточно именно здесь: в режиме mr `approvals` по
        # контракту не читаются (см. докстринг выше), поэтому от них ответ не зависит. Ревизия в
        # ключе обязательна: `taskcmd` спрашивает индекс с `ref=<ветка>`, и ключ без ревизии отдал
        # бы ему индекс HEAD — быстро и неверно.
        rref = merge_aware_ref(ref, memo)
        only = None if keys is None else frozenset(keys)
        key = ("gate_record_index:mr", rref, only)
        if memo is not None and key in memo:
            return memo[key]
        index = gate_commit_records([rel(doc) for doc in gate_candidates()], rref, only=only)
        if memo is not None:
            memo[key] = index
        return index
    over = approvals or {}
    names = {p.name for p in sdd.glob(sdd.APPROVALS_DIR, "*.md")} if sdd.exists(sdd.APPROVALS_DIR) else set()
    index: dict[str, dict] = {}
    for name in sorted(names | set(over)):
        if name in over:  # ревизия ветки: None — файла в ней нет
            text = over[name]
        elif name in names:
            try:  # файл только что был в glob — exists() не проверяем
                text = sdd.read_text(sdd.APPROVALS_DIR / name)
            except OSError:
                continue
        else:
            continue
        if text is None:
            continue
        for record in approval_records_text(text):
            for key in record["hashes"]:
                prev = index.get(key)
                if prev is None or (record.get("at") or "") >= (prev.get("at") or ""):
                    index[key] = record
    return index


def latest_gate_record(key: str, approvals: dict[str, str | None] | None = None) -> dict | None:
    """Последняя запись гейта, где встречается документ (`key` — путь относительно SDD-корня).
    Тонкая обёртка над `gate_record_index`: стоит полного прохода по approvals, поэтому для многих
    документов стройте индекс один раз и передавайте его (`gate_drift_for_text(..., index=...)`)."""
    return gate_record_index(approvals).get(key)


def drift_of_record(record: dict | None, key: str, text: str) -> dict | None:
    """Расхождение **конкретной записи** гейта с **конкретным текстом** документа — единственное место
    сравнения для обеих сторон пары: «документ уехал от записи» и
    «запись уехала от документа» отличаются только тем, откуда взяты половины. Статус нормализуется под
    гейт записи (`GATE_STATUS`), поэтому возврат `approved → in-review` без правки содержания расхождением
    не считается. None — совпало, записи нет или она про другой документ."""
    recorded = ((record or {}).get("hashes") or {}).get(key)
    if recorded is None:
        return None
    status = GATE_STATUS.get(record["gate"])
    actual = hash_as_of_text(text, status)
    if (
        actual == recorded or hash_as_of_text(text, status, marks=False) == recorded
    ):  # вторая форма: хеш с `[x]` как есть
        return None
    return {
        "doc": key,
        "gate": record["gate"],
        "by": record["by"],
        "at": record["at"],
        "note": record.get("note"),
        "recorded": recorded,
        "actual": actual,
    }


def gate_drift_for_text(
    doc: Path, text: str, approvals: dict[str, str | None] | None = None, index: dict[str, dict] | None = None
) -> dict | None:
    """Расхождение для конкретного содержимого документа (рабочая копия или `git show <branch>:<path>` —
    так `integrate --dry-run` считает `gate_stale` до merge, не трогая дерево). None — расхождения нет.
    `approvals` — записи гейтов той же ревизии, что и `text`; `index` — уже построенный
    `gate_record_index` (в цикле по документам стройте его один раз, иначе проход по approvals повторится
    на каждый документ)."""
    key = rel(doc)
    if index is None:
        index = gate_record_index(approvals)
    return drift_of_record(index.get(key), key, text)


def gate_drift(docs: list[Path] | None = None, memo: dict | None = None) -> list[dict]:
    """Документы, чья последняя запись гейта больше не соответствует содержимому: [{doc, gate, by, at, recorded, actual}].
    Сравнение — только с релевантной записью (последней, где встречается сам документ), с нормализацией статуса
    под этот гейт. Наивное «любая запись vs файл» дало бы ложные срабатывания по старым записям того же документа."""
    if not sdd.exists(sdd.APPROVALS_DIR) and sdd.gates_mode() != "mr":
        return []
    targets = docs if docs is not None else gate_candidates()
    index = gate_record_index(memo=memo)  # один проход на весь вызов, а не на каждый документ
    out: list[dict] = []
    for doc in targets:
        if not sdd.exists(doc):
            continue
        drift = gate_drift_for_text(doc, sdd.read_text(doc), index=index)
        if drift:
            out.append(drift)
    return out


# Гейты, из статуса которых owner штатно возвращается в in-review, — все, чей статус approved (prd, gate1, gate2, gate3,
# registry): популяция выводится из GATE_STATUS, а не перечисляется — ручной список отставал бы при каждом новом
# гейте, и документ в in-review под ним красил бы инвариант.
REVIEW_GATES = tuple(g for g, s in GATE_STATUS.items() if s == "approved")


def gate_drift_incidents(drift: list[dict] | None = None) -> list[dict]:
    """Расхождения, которые НЕ объясняются штатным ходом процесса: документ со
    `status: in-review` после записи гейта, чей статус — approved (gate2 у документа спеки, gate3 у plan.md — `GATE_STATUS`),
    правится по правилу «owner возвращает in-review и ждёт пере-approve» — это ожидаемый дрейф, `check_gate_drift` о нём
    предупреждает, но инвариант «здоровый репозиторий» его не считает. Популяция — оба гейта (plan.md под gate3
    в in-review иначе красил бы инвариант). Дрейф документа под approved/done или под gate4 — инцидент."""
    out = []
    for d in gate_drift() if drift is None else drift:
        if d.get("gate") in REVIEW_GATES and doc_status(sdd.ROOT / d["doc"]) == "in-review":
            continue
        out.append(d)
    return out


def gate_candidates() -> list[Path]:
    """Документы, которые вообще могут быть под гейтом (независимо от текущего статуса).

    ОДИН ответчик с `gated_doc_candidates()`: два тела разошлись бы ровно на одном документе, и
    правка, добавившая его в одно, оставила бы другое. А по ЭТОМУ набору строится индекс записей гейтов
    (`gate_record_index`), дрейф (`gate_drift`) и предупреждение `integrate --dry-run` (`taskcmd.py`), поэтому
    расхождение не безобидно: гейт на документ поставить стало бы можно, а `check_approvals`
    затем падал бы ошибкой «статус approved/done, но в истории нет коммита, поставившего его» — она
    repo-wide в pre-commit, то есть блокирует любой коммит, а не только гейт.

    Делегирование, а не копия: набор один, и две половины не могут разойтись.
    """
    return gated_doc_candidates()


def check_gate_drift(r: Report, memo: dict | None = None) -> None:
    """Гейт записан, документ с тех пор изменён — warn (возврат в `in-review` легален, ошибку даёт только
    `require_approval` для approved/done, поэтому здесь warn только для остальных статусов: ровно тот зазор,
    в котором расхождение иначе не видит никто)."""
    try:
        drifts = gate_drift(memo=memo)
    except MergeUnreadable as exc:
        # Тот же ответ, что у приёмки, и по той же причине: молчание здесь означало бы «расхождений нет»
        # на состоянии, где их просто не смотрели. Предупреждение, а не ошибка: эту проверку дублирует
        # `check_approvals`, и второй ошибкой человек получил бы одну беду дважды.
        r.warn(
            tr(
                "core.validate.check_gate_drift.1",
                "{kind}: расхождение гейтов не проверено — {exc}",
                kind=MergeUnreadable.kind,
                exc=exc,
            )
        )
        return
    for drift in drifts:
        status = (sdd.file_front_matter(sdd.ROOT / drift["doc"]) or {}).get("status")
        if status in ("approved", "done"):
            continue  # эту сторону закрывает require_approval (ошибка), дублировать warn'ом не нужно
        note = f"; note: {drift['note']}" if drift.get("note") else ""
        r.warn(
            tr(
                "core.validate.check_gate_drift.2",
                "{doc}: {gate} записан ({by}, {at}{note}), документ с тех пор изменён — после merge потребуется "
                "пере-approve (статус сейчас: {status})",
                doc=drift["doc"],
                gate=drift["gate"],
                by=drift["by"],
                at=drift["at"],
                note=note,
                status=status,
            )
        )


def check_orphan_gate4(r: Report) -> None:
    """Приёмка записана, спека не принята: в approvals есть gate4, а статус главного документа не `done`."""
    if not sdd.exists(sdd.APPROVALS_DIR):
        return
    for d in sdd.spec_dirs():
        record = next(
            (x for x in reversed(approval_records(sdd.APPROVALS_DIR / f"{d.name}.md")) if x["gate"] == "gate4"), None
        )
        if record is None:
            continue
        status = (sdd.file_front_matter(sdd.main_doc(d)) or {}).get("status")
        if status != "done":
            note = f"; note: {record['note']}" if record.get("note") else ""
            r.warn(
                tr(
                    "core.validate.check_orphan_gate4.1",
                    "specs/{name}: gate4 записан ({by}, {at}{note}), но статус спеки — {status}: приёмка отозвана или "
                    "потеряна",
                    name=d.name,
                    by=record["by"],
                    at=record["at"],
                    note=note,
                    status=status,
                )
            )


def approve_command(approval_file: Path, gate: str) -> str:
    """Команда пере-approve для подсказки: `prd` | `gate1` | `<spec-id> <gate>` (ревьюер ≠ owner)."""
    if approval_file.name == "prd.md":
        return "sdd approve prd --by <reviewer>"
    if approval_file.name == "project.md":
        return "sdd approve gate1 --by <reviewer>"
    if approval_file.stem == gate:  # реестр: цель и гейт — одно слово (`sdd approve registry`)
        return f"sdd approve {gate} --by <reviewer>"
    return f"sdd approve {approval_file.stem} {gate} --by <reviewer>"


def doc_owner(target: Path) -> str:
    """owner документа — `common.doc_owner` (один ответчик с approve и gates): свой → главный документ спеки; иначе `<owner>`."""
    return sdd.doc_owner(target) or "<owner>"


RECORD_ABSENT, RECORD_STALE = "absent", "stale"
SPEC_GATES = ("gate2", "gate3", "gate4")


def record_state(
    approval_file: Path, gate: str, key: str, text: str, *, hashes: dict[str, str] | None = None
) -> str | None:
    """Сверка ПОСЛЕДНЕЙ записи гейта `gate` с текстом документа `key` — одна на `require_approval` и на порядок гейтов
    `sdd approve`: без общей сверки approve счёл бы гейт пройденным там, где validate пишет «изменён после одобрения».

    None — запись свежа; `RECORD_ABSENT` — у последней записи гейта нет хеша этого документа (или записи нет вовсе);
    `RECORD_STALE` — хеш не совпал. Запись берётся последняя ИМЕННО этого гейта, а не последняя любого: у done-спеки
    последней по документу стоит gate4, и сверка gate2 с ней пропустила бы правку, которую gate4 уже поглотил.

    Свежа запись, совпавшая с текстом как есть (обе формы `[x]`), а у гейтов спеки — и с текстом, где строка статуса
    приведена к статусу гейта записи (`drift_of_record`). Вторая ветвь — для approve: ранний гейт он сверяет у
    документа в любом статусе (возврат в in-review, повторный gate4 у done), а смена одной строки статуса содержания
    не меняет. Документы проекта (prd, gate1, registry, agents) её не получают: у них строка статуса — часть
    одобренного. Первая ветвь — прямое сравнение хеша: текст, совпавший как есть, свеж у любого гейта и документа."""
    recorded = (last_approval_hashes(approval_file, gate) if hashes is None else hashes).get(key)
    if recorded is None:
        return RECORD_ABSENT
    plain = sdd.norm(text)
    if recorded in (sdd.hash_text(plain), hashlib.sha256(plain.encode("utf-8")).hexdigest()):
        return None
    if (
        gate in SPEC_GATES
        and drift_of_record({"gate": gate, "hashes": {key: recorded}, "by": "", "at": ""}, key, text) is None
    ):
        return None
    return RECORD_STALE


def drift_message(key: str, gate: str, approval_file: Path, owner: str) -> str:
    """Текст «изменён после одобрения» с ролями — один у validate и у отказа `sdd approve` по несвежей записи."""
    return tr(
        "core.validate.drift_message.1",
        "{key}: изменён после одобрения ({gate}) — требуется пере-approve: owner `{owner}` возвращает `status: "
        "in-review` в {key} и просит ревьюера: `{approve_command}`; ревьюер документ не правит",
        key=key,
        gate=gate,
        owner=owner,
        approve_command=approve_command(approval_file, gate),
    )


def require_approval(r: Report, target: Path, approval_file: Path, gate: str) -> None:
    """Approved/done-документ обязан иметь запись гейта с актуальным sha256; расхождение — ошибка с ролями:
    owner возвращает `in-review` и просит пере-approve, ревьюер документ не правит."""
    key = rel(target)
    text = sdd.read_text(target)
    if gate == "gate4" and r.done_text is not None:
        hashes, bypass = _last_approval(approval_file, gate)
        state = record_state(approval_file, gate, key, text, hashes=hashes)
        if state is None and not bypass:
            r.done_text[target] = text
    else:
        state = record_state(approval_file, gate, key, text)
    if state == RECORD_ABSENT:
        r.err(
            tr(
                "core.validate.require_approval.1",
                "{key}: статус approved/done, но нет записи {gate} в approvals/{name} — {approve_command}",
                key=key,
                gate=gate,
                name=approval_file.name,
                approve_command=approve_command(approval_file, gate),
            )
        )
    elif state == RECORD_STALE:
        r.err(drift_message(key, gate, approval_file, doc_owner(target)))


def check_gated_doc_owners(r: Report, docs: list | None = None) -> None:
    """Гейтуемый документ, у которого владельца НЕТ ВОВСЕ — предупреждение.

    Почему предупреждение, а не ошибка: отсутствие владельца не повод блокировать коммит, но и молчать
    нельзя. Оно невидимо до первого гейта, а там правило «владелец не гейтит сам себя» уже охраняет не
    того: `gates.owner_of` молча доходит до фолбэка «автор первого коммита», то есть владельцем документов
    проекта становится тот, кто сделал init-коммит.

    **Граница — владельца нет ВОВСЕ, а не «нет СВОЕГО `owner:`».** Часть гейтуемых документов (`plan.md`)
    наследует `owner:` у главного документа своей спеки. Буквальное чтение дало бы предупреждение на каждом
    таком документе при каждом прогоне, то есть тревогу в штатном состоянии: наследование у главного
    документа спеки — законный путь, он и реализован в `common.owner_record`. Предупреждаем там, где
    фолбэк доходит до автора коммита, — это и есть вредный случай.

    «Свой» и «унаследованный» различает ЕДИНСТВЕННЫЙ ответчик `common.owner_record`: он возвращает и
    владельца, и документ, чей `owner:` ответил. Второй разбор front matter здесь не заводится — иначе
    правило «пустое значение и незаполненный шаблон = владельца нет» разошлось бы с `approve` и `gates`.
    """
    for doc in gated_docs() if docs is None else docs:
        rel = sdd.rel_to_repo(doc)
        owner, source = sdd.owner_record(doc)
        if owner:
            continue
        r.warn(
            tr(
                "core.validate.check_gated_doc_owners.1",
                "{rel}: владельца нет ни в самом документе, ни в главном документе спеки — `owner_of` дойдёт до фолбэка "
                "«автор первого коммита», и правило «владелец не гейтит сам себя» будет охранять не того; поставьте "
                "`owner:` (в созданном проекте — `sdd init --owner`)",
                rel=rel,
            )
        )


def gated_doc_candidates() -> list:
    """Документы, которые ПОДЧИНЕНЫ гейтам, независимо от текущего статуса.

    Разделено с `gated_docs` ради `SDD/AGENTS.md`:
    он приходит как `in-review`, а гейтнутым становится обычной лестницей, поэтому «подчинён гейтам» и
    «уже гейтнут» — разные множества, и путать их нельзя. Инструкции агенту — такой же гейтуемый документ,
    как конституция: правка их требует гейта."""
    docs: list = []
    for row in sdd.project_documents():  # то же население, что у записи гейта и у `approve`
        if row["path"] not in docs:
            docs.append(row["path"])
    for d in sdd.spec_dirs():
        docs += [sdd.main_doc(d), d / "plan.md"]
    return [p for p in docs if sdd.exists(p)]


def gated_docs() -> list:
    """Из кандидатов — те, чей статус уже `approved`/`done`: ими мерят дрейф и запись гейта."""
    return [p for p in gated_doc_candidates() if (sdd.file_front_matter(p) or {}).get("status") in ("approved", "done")]


def check_hooks_path(r: Report, staged: bool = False) -> None:
    """`core.hooksPath` не указывает на `githooks` — хуки SDD молча не запускаются: ошибка с командой починки.
    Ответчик один на `validate`, вход `sdd hook` и `init` — `prereq.hooks_path_problem`. В pre-commit
    (`staged`) проверки нет: pre-commit идёт только через вход `sdd hook`, и тот судит настройку хуков ДО
    `validate` — второй ответ на тот же вопрос в том же коммите ничего не добавил бы."""
    if staged:
        return
    problem = prereq.hooks_path_problem(sdd.REPO)
    if problem:
        r.err(problem)


def check_hooks_exec_bit(r: Report) -> None:
    """Windows не хранит exec-бит: хуки попадают в индекс как 644 и на Linux не запускаются."""
    import shutil
    import subprocess

    if not (sdd.REPO / ".git").exists() or not sdd.is_dir(sdd.REPO / "githooks") or shutil.which("git") is None:
        return
    try:
        out = subprocess.run(
            ["git", "ls-files", "-s", "githooks"],
            capture_output=True,
            text=True,
            cwd=str(sdd.REPO),
            timeout=30,
            check=False,
        ).stdout
    except Exception:
        return
    bad = [ln.split()[-1] for ln in out.splitlines() if ln.startswith("100644")]
    if bad:
        r.warn(
            tr(
                "core.validate.check_hooks_exec_bit.1",
                "githooks без exec-бита в индексе ({value1}): git add --chmod=+x githooks/*",
                value1=", ".join(bad),
            )
        )


CONFLICT_OPEN_RE = re.compile(r"^<<<<<<< ", re.M)
CONFLICT_CLOSE_RE = re.compile(r"^>>>>>>> ", re.M)
CONFLICT_MID_RE = re.compile(r"^(=======|\|{7})$", re.M)


def conflict_marker_findings(text: str) -> list[str]:
    """Маркеры конфликта git в тексте без fenced-блоков: одиночные `<<<<<<< `/`>>>>>>> ` — сами по себе;
    `=======`/`|||||||` (diff3) — только при обоих парных маркерах (setext-подчёркивание — не конфликт)."""
    t = blank_code_blocks(sdd.norm(text))
    found = []
    if CONFLICT_OPEN_RE.search(t):
        found.append("<<<<<<<")
    if CONFLICT_CLOSE_RE.search(t):
        found.append(">>>>>>>")
    if len(found) == 2:
        found += sorted({m.group(1) for m in CONFLICT_MID_RE.finditer(t)})
    return found


def check_conflict_markers(r: Report, *, only: frozenset[str] | None = None) -> None:
    """Маркеры конфликта git в документах SDD — коммит с ними прошёл бы незамеченным (реестр парсится построчно)."""
    for path in doc_paths():
        if only is not None and rel(path) not in only:
            continue
        found = conflict_marker_findings(sdd.read_text(path))
        if found:
            r.err(
                tr(
                    "core.validate.check_conflict_markers.1",
                    "{rel}: маркеры конфликта git ({value2})",
                    rel=rel(path),
                    value2=", ".join(found),
                )
            )


def check_merge_driver(r: Report) -> None:
    """`.gitattributes` с merge=ours требует `git config merge.ours.driver true`, иначе git молча делает обычный merge (конфликт INDEX)."""
    import shutil
    import subprocess

    attrs = sdd.REPO / ".gitattributes"
    if (
        not (sdd.REPO / ".git").exists()
        or not sdd.exists(attrs)
        or "merge=ours" not in sdd.read_text(attrs)
        or shutil.which("git") is None
    ):
        return
    try:
        out = subprocess.run(
            ["git", "config", "--get", "merge.ours.driver"],
            capture_output=True,
            text=True,
            cwd=str(sdd.REPO),
            timeout=30,
            check=False,
        ).stdout.strip()
    except Exception:
        return
    if out.lower() not in ("true", "1"):
        r.warn(
            tr(
                "core.validate.check_merge_driver.1",
                "`.gitattributes` использует merge=ours (INDEX.md), но драйвер не настроен — merge даст конфликт: git "
                "config merge.ours.driver true",
            )
        )


ADR_SKIP = ("INDEX.md", "TEMPLATE.md")


def git_history_state() -> str:
    """Один ответчик на «есть ли у репозитория история» — для ADR-guard и записей гейтов режима mr:
    `no_repo` — нет `.git`; `unborn` — `git init` без первого коммита
    (`rev-parse --verify --quiet HEAD`: rc 1 и пустой stderr) — истории нет, проверять нечего; `ok`. git не найден
    или упал иначе → RuntimeError: вызывающий обязан сделать пропуск видимым (warn «ПРОВЕРКА ПРОПУЩЕНА» локально,
    ошибка в staged и в CI). «Нет истории» и «сбой» — разные исходы: иначе первый коммит проекта в режиме mr не прошёл
    бы pre-commit (e2e «init-коммит (spec: none) принят»)."""
    import shutil
    import subprocess

    if not (sdd.REPO / ".git").exists():
        return "no_repo"
    if shutil.which("git") is None:
        raise RuntimeError(tr("core.validate.git_history_state.1", "git не найден в PATH"))
    head = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", "HEAD"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=str(sdd.REPO),
        timeout=60,
        check=False,
    )
    if head.returncode != 0:
        if head.returncode == 1 and not head.stderr.strip():
            return "unborn"
        raise RuntimeError(f"git rev-parse HEAD: {head.stderr.strip()[:200] or f'rc {head.returncode}'}")
    return "ok"


def adr_immutability_violations(staged: bool = False) -> list[tuple[str, list[str]]]:
    """ADR, изменённые относительно HEAD (рабочая копия; `staged=True` — индекс, как в pre-commit), которые нарушают
    append-only (`adr.adr_change_violations`): [(путь, [нарушения])]. Новые ADR свободны; удаление — нарушение.
    Нет `.git` — пусто (истории нет, сравнивать не с чем); git отсутствует в PATH или упал → RuntimeError:
    вызывающий обязан сделать пропуск видимым (warn «ПРОВЕРКА ПРОПУЩЕНА» / ошибка в staged)."""
    import subprocess

    from .adr import adr_change_violations

    if git_history_state() != "ok":
        return []  # нет .git или unborn HEAD: истории нет, все ADR новые — тихо в обоих режимах; сбой git — RuntimeError
    adr_rel = sdd.ADR_DIR.relative_to(sdd.REPO).as_posix()

    def git(*args: str) -> str:
        proc = subprocess.run(
            ["git", *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=str(sdd.REPO),
            timeout=60,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"git {' '.join(args[:2])}: {proc.stderr.strip()[:200]}")
        return proc.stdout

    changed = git("diff", "--name-status", "--no-renames", *(["--cached"] if staged else []), "HEAD", "--", adr_rel)
    out: list[tuple[str, list[str]]] = []
    for line in changed.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        status, path = parts[0].strip(), parts[-1].strip()
        if status.startswith("A") or Path(path).name in ADR_SKIP or not path.endswith(".md"):
            continue  # новый ADR, индекс/шаблон — не ограничиваем
        old = git("show", f"HEAD:{path}")
        if status.startswith("D"):
            out.append(
                (
                    path,
                    [
                        tr(
                            "core.validate.adr_immutability_violations.1",
                            "ADR удалён — решение помечается Superseded, файл остаётся",
                        )
                    ],
                )
            )
            continue
        new = git("show", f":{path}") if staged else sdd.read_text(sdd.REPO / path)
        bad = adr_change_violations(old, new)
        if bad:
            out.append((path, bad))
    return out


def check_adr_immutability(r: Report, staged: bool = False) -> None:
    """Существующий ADR: правки вне «Уточнения»/Related/Status — ошибка. Сбой git:
    вручную — явный warn «ПРОВЕРКА ПРОПУЩЕНА», в pre-commit (staged) — ошибка, как в commit-range."""
    try:
        found = adr_immutability_violations(staged)
    except Exception as exc:
        if staged:
            r.err(
                tr(
                    "core.validate.check_adr_immutability.1",
                    "ADR-guard: неизменяемость ADR не проверена ({exc}) — pre-commit fail-closed, как commit-range; "
                    "почините git и повторите коммит",
                    exc=exc,
                )
            )
        elif os.environ.get("CI"):
            # В CI зелёный джоб с пропущенной проверкой — ложь в сторону «выполнено»: без git в образе
            # sdd-validate завершился бы success.
            r.err(
                tr(
                    "core.validate.check_adr_immutability.2",
                    "ADR-guard: неизменяемость ADR не проверена ({exc}) — в CI это ошибка, не предупреждение: джобу "
                    "нужен git (extends: .with-git в .gitlab-ci.yml)",
                    exc=exc,
                )
            )
        else:
            r.warn(
                tr(
                    "core.validate.check_adr_immutability.3",
                    "ПРОВЕРКА ПРОПУЩЕНА: неизменяемость ADR не проверялась ({exc})",
                    exc=exc,
                )
            )
        return
    for path, bad in found:
        stem = Path(path).stem
        r.err(
            tr(
                "core.validate.check_adr_immutability.4",
                "{path}: ADR неизменяем ({value2}) — уточнение: sdd adr amend {stem} --spec <id> --title … ; новое "
                "решение: новый ADR (Supersedes) + Superseded by в старом",
                path=path,
                value2="; ".join(bad),
                stem=stem,
            )
        )


def check_registry_duplicates(r: Report) -> None:
    """Дубль `kind:name` в реестре ресурсов: `merge=union` склеивает независимые правки построчно, и без этой
    проверки одинаковый ID из двух веток остаётся незамеченным — побеждает последняя строка."""
    doc = sdd.registry_doc()
    if not sdd.exists(doc):
        return
    seen: dict[str, list[int]] = {}
    for n, line in enumerate(sdd.norm(sdd.read_text(doc)).split("\n"), 1):
        stripped = line.strip()
        if not stripped.startswith("|") or sdd.is_unfilled(stripped):
            continue
        cells = sdd.table_cells(stripped) or []  # единственный разборщик строк таблиц
        if cells and sdd.is_resource_id(cells[0]):
            seen.setdefault(cells[0], []).append(n)
    for rid, rows in sorted(seen.items()):
        if len(rows) > 1:
            r.err(
                tr(
                    "core.validate.check_registry_duplicates.1",
                    "{rel}: дубль ресурса {rid} (строки {value3}) — след union-merge, оставьте одну строку",
                    rel=rel(doc),
                    rid=rid,
                    value3=", ".join(map(str, rows)),
                )
            )


def front_matter_duplicate_keys(path: Path) -> dict[str, list[int]]:
    """Ключи front matter, встречающиеся дважды (тот же союз union-merge: `file_front_matter` берёт одно значение)."""
    if not sdd.exists(path):
        return {}
    seen: dict[str, list[int]] = {}
    try:  # построчно с ранним выходом: файл целиком читать незачем — front matter в первых строках
        with sdd.open_text(path, encoding="utf-8-sig", errors="replace") as f:
            for n, raw in enumerate(f, 1):
                line = raw.rstrip("\n").rstrip("\r")
                if n == 1:
                    if line.strip() != "---":
                        return {}
                    continue
                if line.strip() == "---":
                    break
                if ":" in line and not line.startswith(" "):
                    seen.setdefault(line.split(":", 1)[0].strip(), []).append(n)
    except OSError:
        return {}
    return {k: v for k, v in seen.items() if len(v) > 1}


def check_front_matter_duplicates(r: Report, *, only: frozenset[str] | None = None) -> None:
    """Дублирующийся ключ front matter в любом документе SDD (status/owner из двух веток при merge=union)."""
    for path in doc_paths():
        if only is not None and rel(path) not in only:
            continue
        for key, rows in sorted(front_matter_duplicate_keys(path).items()):
            r.err(
                tr(
                    "core.validate.check_front_matter_duplicates.1",
                    "{rel}: дублирующийся ключ front matter '{key}' (строки {value3}) — след union-merge, оставьте одно "
                    "значение",
                    rel=rel(path),
                    key=key,
                    value3=", ".join(map(str, rows)),
                )
            )


def check_registry_migration(r: Report) -> None:
    """Недомигрированное состояние: реестр уже в specs/resources.md, но таблица осталась и в architecture.md."""
    if not sdd.exists(sdd.RESOURCES_DOC) or not sdd.exists(sdd.ARCHITECTURE):
        return
    for line in sdd.norm(sdd.read_text(sdd.ARCHITECTURE)).split("\n"):
        stripped = line.strip()
        if stripped.startswith("|") and not sdd.is_unfilled(stripped):
            cells = sdd.table_cells(stripped) or []  # единственный разборщик строк таблиц
            if cells and sdd.is_resource_id(cells[0]):
                r.warn(
                    tr(
                        "core.validate.check_registry_migration.1",
                        "{rel}: таблица реестра осталась в архитектуре, хотя источник — {rel_2}: перенесите строки или "
                        "удалите таблицу (ссылка-указатель остаётся)",
                        rel=rel(sdd.ARCHITECTURE),
                        rel_2=rel(sdd.RESOURCES_DOC),
                    )
                )
                return


SPEC_TABLE_JUDGED = ("draft", "in-review")  # статусы, в которых строку таблицы спеки ещё правит автор


def check_table_rows(r: Report, *, only: frozenset[str] | None = None) -> None:
    """Строка таблицы с числом ячеек ≠ шапке. Реестр ресурсов и ядро PRD — ДАННЫЕ:
    их читатели (`registry_from_text`, `core_id_status`) такую строку по позиции не читают и пропускают с отказом
    по имени, поэтому отказ — ОШИБКА `validate` с файлом, строкой и обоими числами: иначе запись молча пропала бы
    из реестра или ядра, и об этом не узнал бы никто. Слово статуса ядра вне словаря `CORE_STATUS_WORDS` —
    та же ошибка: `core_status_problems` отдаёт и его, с файлом, строкой и значением.

    Таблицы спек судятся по статусу САМОГО документа. `draft`/`in-review` — ошибка с адресом строки: автор ещё
    правит документ, и гейт на него с такой строкой не встанет. `approved`/`done`/`dropped` не судятся: принятый
    документ неизменяем без повторного гейта, а вечная ошибка или вечное предупреждение по нему — шум. Документ
    без `status` во front matter (журнал, отчёт без шапки) не судится тоже: судит статус документа, не спеки.
    Строки внутри ``` — пример кода, а не таблица: они вырезаются с сохранением нумерации строк. ID требования от этого не
    зависит при любом статусе: `requirement_ids` берёт первую ячейку, а она от числа хвостовых не зависит."""
    problems: list[str] = []
    if only is None or rel(sdd.registry_doc()) in only:
        problems += sdd.registry_problems()
    if only is None or rel(sdd.PRD_CORE) in only:
        problems += sdd.core_status_problems()
    for problem in problems:
        r.err(problem)
    for d in judged_specs(only):
        for doc in sorted(sdd.glob(d, "*.md")):
            text = sdd.read_text(doc)
            status = sdd.status_of(text)
            if status not in SPEC_TABLE_JUDGED:
                continue
            for p in sdd.table_rows(blank_code_blocks(sdd.norm(text)))[1]:
                r.err(
                    tr(
                        "core.validate.check_table_rows.1",
                        "{rel}:{line}: ячеек {cells}, в шапке {header} — документ в статусе {status}: «|» внутри ячейки "
                        "пишется как «\\|», иначе строка не совпадает с шапкой",
                        rel=rel(doc),
                        line=p.line,
                        cells=p.cells,
                        header=p.header,
                        status=status,
                    )
                )


# Граница «до неё — история» — факт ПРОЕКТА, а не продукта: `[gates] legacy_until` его `sdd.toml`
# (`common.gates_legacy_until`). Ключа нет — судится каждый гейт-коммит: проект, который начал в режиме mr,
# истории без приёмки не имеет. Проект, перешедший с approvals, объявляет последний коммит до перехода: гейты до
# него держали записи approvals/, и их приёмку задним числом не требуют. `sdd gates check` на MR проверяет
# приёмку независимо от границы, но локально его никто не запускает, поэтому граница — не повод молчать.


def acceptance_bypass(commit: str, memo: dict | None = None) -> set[str]:
    """Причины обхода приёмки из трейлеров гейт-коммита — тот же закрытый набор, что у `gates.check`.
    Сообщение — из графа прогона (`history_index`); коммита в графе нет или памяти прогона нет — `git log -1`."""
    from . import gates
    from .hooks import git
    from .taskcmd import HistoryIndexError

    try:
        index = history_index(memo)
    except HistoryIndexError:
        return set()  # как при сбое `git log -1`: обхода не видно, и приёмка судится
    message = index.message(commit) if index is not None else None
    if message is None:
        try:
            message = git("log", "-1", "--format=%B", commit, check=False)
        except Exception:
            return set()
    found, _ = gates.bypasses(message or "", "")
    return found


def legacy_boundary_once(memo: dict | None) -> dict:
    """Граница истории — один ответ на прогон для графа и для приёмки. Отдельный ключ памяти, а не
    `legacy_boundary`: тот ставит только `check_approvals`, и по его наличию читатели судят, что приёмку судили."""
    if memo is None:
        return resolve_legacy_boundary()
    if "history_boundary" not in memo:
        memo["history_boundary"] = resolve_legacy_boundary()
    return memo["history_boundary"]


def acceptance_bases_once(memo: dict | None) -> tuple[list[str], str | None]:
    """Базы приёмки — один ответ на прогон: они входят и в набор ссылок графа, и в диапазон MR."""
    if memo is None:
        return acceptance_bases()
    if "acceptance_bases" not in memo:
        memo["acceptance_bases"] = acceptance_bases()
    return memo["acceptance_bases"]


def history_index(memo: dict | None):
    """Граф коммитов прогона (`taskcmd.HistoryIndex`) — строится при первом вопросе к истории и живёт в памяти
    прогона. Без памяти прогона и у репозитория без истории (нет `.git`, нет первого коммита) — None: читатели
    спрашивают git так же, как без графа. Сбой git при построении (`HistoryIndexError`, в том числе таймаут)
    запоминается и поднимается у каждого читателя: тихий откат к вызовам git на спеку спрятал бы сбой."""
    from .taskcmd import HistoryIndexError

    if memo is None:
        return None
    if "history_index" not in memo:
        try:
            memo["history_index"] = _build_history_index(memo)
        except HistoryIndexError as exc:
            memo["history_index"] = exc
    got = memo["history_index"]
    if isinstance(got, HistoryIndexError):
        raise HistoryIndexError(str(got), missing=got.missing)
    return got


def _build_history_index(memo: dict):
    """Набор ссылок и население графа прогона. Сбой git до прохода — тот же `HistoryIndexError`, что сбой самого
    прохода: `git_history_state` сообщает «git не найден» и отказ `rev-parse` своим RuntimeError, `hooks.git` —
    GitMissing, GitError и таймаутом."""
    import shutil
    import subprocess

    from . import hooks
    from .taskcmd import HistoryIndex, HistoryIndexError, _rc, merge_heads

    cwd = _rc()
    try:
        state = git_history_state()
    except subprocess.TimeoutExpired as exc:
        raise HistoryIndexError(
            tr(
                "core.validate._build_history_index.1",
                "git rev-parse HEAD: нет ответа за {timeout:g} с",
                timeout=exc.timeout,
            )
        ) from exc
    except RuntimeError as exc:
        raise HistoryIndexError(str(exc), missing=shutil.which("git") is None) from exc
    if state != "ok":
        return None
    try:
        boundary = legacy_boundary_once(memo)
        heads = merge_heads(cwd=cwd)
        bases = acceptance_bases_once(memo)[0] if sdd.gates_mode() == "mr" else []
    except subprocess.TimeoutExpired as exc:
        raise HistoryIndexError(
            tr(
                "core.validate._build_history_index.2",
                "git {value1}: нет ответа за {timeout:g} с",
                value1=" ".join(map(str, exc.cmd[1:3])),
                timeout=exc.timeout,
            )
        ) from exc
    except (hooks.GitMissing, hooks.GitError) as exc:
        raise HistoryIndexError(str(exc), missing=isinstance(exc, hooks.GitMissing)) from exc
    # Население порций — все спеки прогона (граф оставляет тех, у кого есть трейлерные коммиты): порция читает
    # новейшие трейлерные коммиты сразу всех неразрешённых, и число чтений файлов не растёт с числом вопросов.
    # `@sha` строк прогона граф разрешает одним вызовом при первом вопросе о любом из них.
    dirs = list(sdd.spec_dirs())
    return HistoryIndex(
        boundary.get("head") or "HEAD",
        merge_heads=heads,
        bases=bases,
        boundary=boundary["value"] if boundary.get("state") == "ok" else None,
        cwd=cwd,
        population=[d.name for d in dirs],
        run_shas=lambda: [e["sha"] for d in dirs for e in sdd.evidence_lines(d) if e.get("sha")],
    )


def resolve_legacy_boundary() -> dict:
    """Граница проекта на этом прогоне — один ответ на все гейт-коммиты прогона.

    `state`: `none` — ключа нет: судится каждый гейт, git не зовётся вовсе; `malformed` — значение не в форме
    полного sha: судится каждый гейт, ошибку называет `check_legacy_until`; `missing` — объекта нет в этом клоне
    (мелкий клон, копия без истории): перепроверять не на чем, и `check_legacy_until` говорит это вслух; `ok` —
    граница есть, `head` — ревизия, на которой считается множество. Один вызов git на прогон: `rev-parse` отвечает
    и про HEAD, и про существование значения (неразрешённый аргумент он печатает как есть и выходит с rc ≠ 0)."""
    from .hooks import git

    value = sdd.gates_legacy_until()
    if value is None:
        return {"state": "none", "value": None, "head": None, "root": str(sdd.REPO)}
    if sdd.full_sha_problem(sdd.LEGACY_UNTIL_KEY, value):
        return {"state": "malformed", "value": value, "head": None, "root": str(sdd.REPO)}
    value = value.lower()
    lines = git("rev-parse", "HEAD", f"{value}^{{commit}}", check=False).split()
    head = lines[0] if lines and sdd.FULL_SHA_RE.fullmatch(lines[0]) else None
    state = "ok" if head and len(lines) > 1 and lines[1] == value else "missing"
    return {"state": state, "value": value, "head": head, "root": str(sdd.REPO)}


@functools.lru_cache(maxsize=8)
def post_cutover_commits(value: str, root: str, head: str) -> frozenset[str]:
    """Коммиты, НЕдостижимые из границы, — судимые гейты: ОДИН `git rev-list` на прогон, а не `is-ancestor` на
    каждую спеку. Кеш ключуется значением, корнем репозитория и HEAD: процесс, сменивший проект, его настройку
    или сделавший коммит, получает новое множество, а не прежнее.

    Сама граница — история (включительно): копия, объявившая границей свой init-коммит, тем самым относит к
    истории всё, что в нём лежит. Значение, которое не предок HEAD, следует тому же правилу достижимости: судится
    всё, что из него не достижимо."""
    from .hooks import git

    return frozenset(git("rev-list", f"{value}..{head}", check=False, cwd=root).split())


def after_cutover(commit: str, boundary: dict | None = None, memo: dict | None = None) -> bool:
    """Судится ли гейт-коммит, то есть стоит ли он за границей истории проекта.

    Ключа нет и значение не в форме — судится (строгий исход; о форме говорит `check_legacy_until`). Значения
    нет в клоне — не судится: перепроверять не на чем, и об этом тоже говорит `check_legacy_until`.
    Множество за границей — из графа прогона; без него — `post_cutover_commits`."""
    if not commit:
        return False
    b = boundary or resolve_legacy_boundary()
    if b["state"] in ("none", "malformed"):
        return True
    if b["state"] == "missing":
        return False
    from .taskcmd import HistoryIndexError

    try:
        index = history_index(memo)
    except HistoryIndexError:
        return True  # не решить — судится (строгий исход): сбой графа назовёт свежесть приёмки
    shas = index.post_cutover(b["value"], b["head"]) if index is not None else None
    if shas is None:
        shas = post_cutover_commits(b["value"], b["root"], b["head"])
    if commit in shas:
        return True
    return any(sha.startswith(commit) or commit.startswith(sha) for sha in shas)


def acceptance_bases() -> tuple[list[str], str | None]:
    """База приёмки: ревизия гейт-коммита годится, только если gate4 уже в базе MR.
    По порядку: `CI_MERGE_REQUEST_DIFF_BASE_SHA` — база, в merged-results пайплайне ещё и `CI_MERGE_REQUEST_TARGET_BRANCH_SHA`
    (HEAD там — временный merge с целевой веткой, её коммиты после diff base в диапазон не входят); любая заданная не
    читается — баз нет, причина словами; HEAD, если текущая ветка — default-ветка или пайплайн default-ветки; иначе все ссылки
    default-ветки (`refs/remotes/*/<default>`, `refs/heads/<default>`) — свежая удалённая перекрывает отставшую локальную.
    Ответ — `(sha баз, причина пустого списка)`."""
    from .hooks import GitMissing, default_branch, git

    def resolve(ref: str) -> str | None:
        try:
            return git("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}").strip() or None
        except GitMissing:
            raise
        except Exception:
            return None

    diff_base = os.environ.get("CI_MERGE_REQUEST_DIFF_BASE_SHA", "").strip()
    if diff_base:
        target = os.environ.get("CI_MERGE_REQUEST_TARGET_BRANCH_SHA", "").strip()
        given = [diff_base] + ([target] if target else [])
        shas = [resolve(v) for v in given]
        unreadable = next((v for v, sha in zip(given, shas, strict=True) if not sha), None)
        if unreadable:
            return [], tr(
                "core.validate.acceptance_bases.1",
                "база MR {value1} не читается — приёмка по рабочему дереву",
                value1=unreadable[:7],
            )
        return shas, None
    default = default_branch()
    branch = git("symbolic-ref", "--quiet", "--short", "HEAD", check=False).strip()
    ci_branch = os.environ.get("CI_COMMIT_BRANCH", "")
    if branch == default or (ci_branch and ci_branch == os.environ.get("CI_DEFAULT_BRANCH")):
        head = resolve("HEAD")
        if head:
            return [head], None
    refs = git(
        "for-each-ref", "--format=%(refname)", f"refs/remotes/*/{default}", f"refs/heads/{default}", check=False
    ).split()
    shas = [s for s in (resolve(ref) for ref in refs) if s]
    return (
        (shas, None)
        if shas
        else (
            [],
            tr(
                "core.validate.acceptance_bases.2",
                "база MR не найдена (нет ссылок ветки {default}) — приёмка по рабочему дереву",
                default=default,
            ),
        )
    )


def acceptance_range_commits(memo: dict | None = None) -> tuple[frozenset[str] | None, str | None]:
    """Диапазон MR для ретро-приёмки: коммиты HEAD, недостижимые ни из одной
    базы, — ОДИН `git rev-list` на прогон; `check_approvals` зовёт его один раз и передаёт множество каждому документу.
    Баз нет или git не ответил — `(None, причина)`: приёмка по рабочему дереву (fail-closed). С памятью прогона
    множество — из графа прогона, базы которого входят в его набор ссылок."""
    from .hooks import GitMissing, git
    from .taskcmd import HistoryIndexError

    bases, reason = acceptance_bases_once(memo)
    if not bases:
        return None, reason
    try:
        index = history_index(memo)
    except HistoryIndexError as exc:
        return None, tr(
            "core.validate.acceptance_range_commits.1",
            "диапазон MR не посчитан ({exc}) — приёмка по рабочему дереву",
            exc=exc,
        )
    shas = index.outside_bases(bases) if index is not None else None
    if shas is not None:
        return shas, None
    try:
        return frozenset(git("rev-list", "HEAD", "--not", *bases).split()), None
    except GitMissing:
        raise
    except Exception as exc:
        return None, tr(
            "core.validate.acceptance_range_commits.2",
            "диапазон MR не посчитан ({exc}) — приёмка по рабочему дереву",
            exc=exc,
        )


_RANGE_UNSET = object()


def check_acceptance_record(
    r: Report,
    key: str,
    target,
    rec: dict,
    mr_range=_RANGE_UNSET,
    memo: dict | None = None,
    *,
    worktree_only: bool = False,
) -> None:
    """`done` в режиме mr обязан быть принят так же, как его принимал `sdd approve`: DoD пройден и evidence
    свежий. Без этого правила `validate` проверял бы только форму гейт-коммита, а содержательную
    приёмку не проверял бы никто: `sdd approve` в режиме mr отказывает. Обход — трейлер `Gate-Bypass` в самом
    гейт-коммите: он остаётся в истории и виден в выводе, в отличие от молчания.

    `worktree_only` — судить, только если приёмка идёт по рабочему дереву: на ревизии гейта коммит, не тронувший
    спеку, её вердикт не меняет."""
    from . import approve
    from .hooks import GitMissing

    spec_dir = target.parent
    if spec_dir.name in ("specs", "prd") or not sdd.exists(spec_dir / target.name):
        return
    if memo is not None:
        memo["legacy_reached"] = True  # исходы границы (`check_legacy_until`) наступают, только если есть кого судить
    marks = memo.setdefault("acceptance_marks", {}) if memo is not None else {}
    # Что поставила сама запись — до границы: запись, которая done не ставила (gate4 в работе в pre-commit лежит
    # поверх записи gate2/gate3), границей не судится — создаваемый gate4 новее любой границы. Иначе граница,
    # накрывшая прежнюю запись, пропускала бы свежий gate4 молча.
    rev_src = sdd.RevisionSource(rec["commit"])
    # Засев из пакета прогона: тексты уже прочитаны ОДНИМ `cat_file_batch` в `check_approvals`.
    # Ключи пакета — `<ревизия>:<путь>`, источнику нужны пути, поэтому ревизия снимается здесь.
    blobs = (memo or {}).get("acceptance_blobs") or {}
    if blobs:
        pre = {k.split(":", 1)[1]: v for k, v in blobs.items() if k.startswith(f"{rec['commit']}:")}
        if pre:
            rev_src.prime(pre)
    revision_doc = rev_src.read(sdd.rel_to_repo(sdd.main_doc(spec_dir)))
    gate4_at_revision = revision_doc is not None and sdd.status_of(revision_doc) == "done"
    try:
        if gate4_at_revision and not after_cutover(rec["commit"], (memo or {}).get("legacy_boundary"), memo):
            marks[spec_dir.name] = {"class": "history", "bypass": set()}
            return  # гейт из истории проекта — его приёмку держала запись approvals
        skip = acceptance_bypass(rec["commit"], memo)
    except GitMissing:
        return
    marks[spec_dir.name] = {"class": "judged", "bypass": set(skip), "refused": False}
    # DoD — на ревизии гейт-коммита, поставившего done: приёмка — факт gate4, и позднее законное удаление проверенного
    # кода другой спекой не краснит принятую. Ревизию не прочитать (коммита нет в клоне, shallow, главного документа в
    # ревизии нет) — рабочее дерево отдельной веткой: dod_problem на источнике без главного документа ответил бы None,
    # то есть «DoD пройден». Evidence от источника не зависит.
    # Ревизия записи — только если сама запись поставила done (gate4): gate4 в работе (pre-commit, рабочее дерево до
    # коммита гейта) лежит поверх записи gate2/gate3, где пункты DoD ещё [ ], — там отвечает рабочее дерево: иначе ни
    # один gate4 в режиме mr не проходил бы pre-commit.
    # Ревизия — только для gate4 вне диапазона MR: gate4 в том же MR, что и следующий код, принимается по рабочему
    # дереву, иначе владелец мог бы убрать проверенный код после гейта ревьюера молча.
    if mr_range is _RANGE_UNSET:
        mr_range, _ = acceptance_range_commits(memo)
    elif callable(mr_range):  # фабрика check_approvals: диапазон — после проверки границы, один раз на прогон
        mr_range = mr_range()
    src, where = (
        rev_src,
        tr("core.validate.check_acceptance_record.1", " на ревизии гейт-коммита {value1}", value1=rec["commit"][:7]),
    )
    in_range = mr_range is not None and rec["commit"] in mr_range
    if not gate4_at_revision or mr_range is None or in_range:
        src, where = sdd.WORKTREE, ""
        if gate4_at_revision and in_range:  # назвать, почему не ревизия
            where = tr(
                "core.validate.check_acceptance_record.2",
                " (gate4 {value1} в диапазоне MR — приёмка по рабочему дереву{in_range_advice})",
                value1=rec["commit"][:7],
                in_range_advice=in_range_advice(),
            )
    elif worktree_only:
        return
    for why, problem, at in (
        ("no-dod", lambda: approve.dod_problem(spec_dir.name, src, memo), where),
        ("no-evidence", lambda: evidence_history_problem(spec_dir.name, memo), ""),
    ):  # история
        if why in skip:
            r.warn(
                tr(
                    "core.validate.check_acceptance_record.3",
                    "{key}: приёмка обойдена трейлером Gate-Bypass: {why} в гейт-коммите {value3} ({by}) — обход виден в "
                    "истории",
                    key=key,
                    why=why,
                    value3=rec["commit"][:7],
                    by=rec["by"],
                )
            )
            continue
        text = problem()
        if text:
            r.err(
                tr(
                    "core.validate.check_acceptance_record.4",
                    "{key}: статус done, но приёмка не пройдена{at} — {text}{approvals_transition_hint}",
                    key=key,
                    at=at,
                    text=text,
                    approvals_transition_hint=approvals_transition_hint(memo),
                )
            )
            marks[spec_dir.name]["refused"] = True  # сводные строки опираются на то, что отказ НАПЕЧАТАН
    if r.done_text is not None and gate4_at_revision and not marks[spec_dir.name]["refused"] and "no-dod" not in skip:
        r.done_text[target] = git_gate_text(revision_doc)


def in_range_advice() -> str:
    """Что делать, когда gate4 оказался в диапазоне MR. В пайплайне MR база задана, и gate4 лежит в том же MR.
    Иначе база — ссылки default-ветки, и совет обновить их (`git fetch`) имеет смысл, только если среди них есть
    удалённая: у проекта без remote обновлять нечего, и тогда называется локальная база, в которую gate4 не влит."""
    from .hooks import default_branch, git

    if os.environ.get("CI_MERGE_REQUEST_DIFF_BASE_SHA", "").strip():
        return tr("core.validate.in_range_advice.1", ": gate4 в том же MR")
    default = default_branch()
    if git("for-each-ref", "--format=%(refname)", f"refs/remotes/*/{default}", check=False).split():
        return tr("core.validate.in_range_advice.2", "; gate4 уже влит? обновите ссылки default-ветки: git fetch")
    return tr(
        "core.validate.in_range_advice.3",
        "; база — локальная ветка {default}, удалённой ссылки у неё нет, и gate4 в неё не влит",
        default=default,
    )


# Коммит, где строка режима стала mr, — САМЫЙ РАННИЙ из правивших её: позже ту же строку может править
# комментарий, и «последний» сделал бы историей настоящие гейты mr между переходом и этой правкой.
TRANSITION_COMMAND = "git log --first-parent --reverse --format=%H -G '^mode *= *\"mr\"' -- sdd.toml | head -1"


def approvals_gate4_recorded() -> bool:
    """В `approvals/` есть запись gate4 — проект принимал спеки в режиме approvals."""
    if not sdd.is_dir(sdd.APPROVALS_DIR):
        return False
    return any(
        rec["gate"] == "gate4" for path in sorted(sdd.glob(sdd.APPROVALS_DIR, "*.md")) for rec in approval_records(path)
    )


def approvals_transition_hint(memo: dict | None = None) -> str:
    """Подсказка к отказу приёмки для проекта, перешедшего с approvals на mr и не объявившего границу.

    Признак перехода — режим mr, ключа `[gates] legacy_until` нет, а в `approvals/` лежит запись gate4: гейты до
    перехода держали записи approvals, и без границы их приёмку судят задним числом. Подсказка называет ключ и
    команду, которая находит коммит перехода. Если mr задан только переменной окружения, а `sdd.toml` говорит
    другое, коммита перехода в истории `sdd.toml` нет, и команда его не нашла бы, — тогда подсказка называет
    переменную, а команды не печатает. Ответ один на прогон: записи approvals читаются один раз."""
    cache = memo if memo is not None else {}
    if "transition_hint" not in cache:
        cache["transition_hint"] = _transition_hint()
    return cache["transition_hint"]


def _transition_hint() -> str:
    if sdd.gates_mode() != "mr" or sdd.gates_legacy_until() is not None or not approvals_gate4_recorded():
        return ""
    head = tr(
        "core.validate._transition_hint.1",
        "; гейты до перехода — история: `{LEGACY_UNTIL_KEY} = <полный sha>`",
        LEGACY_UNTIL_KEY=sdd.LEGACY_UNTIL_KEY,
    )
    toml_mode = (sdd.config().get("gates") or {}).get("mode")
    if str(toml_mode or "").lower() != "mr":  # регистр — как у `gates_mode`: «MR» в sdd.toml — тоже mr
        return tr(
            "core.validate._transition_hint.2",
            "{head}; режим mr задан только переменной SDD_GATES_MODE, а sdd.toml говорит «{value2}» — коммита "
            "перехода в истории sdd.toml нет, коммит назовите сами",
            head=head,
            value2=toml_mode or "approvals",
        )
    return tr(
        "core.validate._transition_hint.3",
        "{head}; проверьте коммит, где режим стал mr: `{TRANSITION_COMMAND}`",
        head=head,
        TRANSITION_COMMAND=TRANSITION_COMMAND,
    )


def check_legacy_until(
    r: Report, staged: bool = False, memo: dict | None = None, *, pop: Population | None = None
) -> None:
    """Исходы границы истории приёмки — вслух, а не молчанием, и только когда есть кого судить.

    Работает только в режиме mr (в режиме approvals граница не читается) и только если в этом прогоне хотя бы одна
    done-спека дошла до приёмки: границу, которая ни на что не влияет, называть незачем. Значение не в форме
    полного sha — ошибка с именем ключа. Значения нет в клоне — та же тройка исходов, что у сбоя git в
    `check_approvals`: в pre-commit и в CI — ошибка, иначе ОДНО предупреждение за прогон: перепроверять приёмку не
    на чем, и молчание здесь выглядело бы как «проверено». Печатает отдельная функция, а не функции приёмки: это
    исход настройки проекта, а не приёмки конкретной спеки.

    `pop` — население pre-commit. Значения нет в клоне — среда клона, и под населением это ошибка на любом коммите.
    Ошибка формы под населением не печатается: граница не в форме отправляет pre-commit к полному validate
    (`hooks.FULL_VALIDATE_TRIGGERS`), и население при ней не строится."""
    if sdd.gates_mode() != "mr" or not (memo or {}).get("legacy_reached"):
        return
    b = (memo or {}).get("legacy_boundary") or {}
    key, value = sdd.LEGACY_UNTIL_KEY, b.get("value") or ""
    if b.get("state") == "malformed":
        if pop is None:
            r.err(
                tr(
                    "core.validate.check_legacy_until.1",
                    "{value1} — граница истории не читается, и судится каждый гейт",
                    value1=sdd.full_sha_problem(key, value),
                )
            )
    elif b.get("state") == "missing":
        where = tr(
            "core.validate.check_legacy_until.2",
            "{key} = {value2} нет в истории этого клона",
            key=key,
            value2=value[:7],
        )
        if staged:
            r.err(
                tr(
                    "core.validate.check_legacy_until.3",
                    "{where} — pre-commit не может решить, какие гейты история: нужна полная история (`git fetch "
                    "--unshallow`) либо верное значение",
                    where=where,
                )
            )
        elif sdd.ci_env():
            r.err(
                tr(
                    "core.validate.check_legacy_until.4",
                    "{where} — в CI это ошибка, а не пропуск: джобу нужна полная история (GIT_DEPTH: 0)",
                    where=where,
                )
            )
        else:
            r.warn(
                tr(
                    "core.validate.check_legacy_until.5",
                    "ПРОВЕРКА ПРОПУЩЕНА: {where} — приёмка done не перепроверяется (мелкий клон или копия без истории)",
                    where=where,
                )
            )


def check_metrics_since(r: Report) -> None:
    """Рубеж метрики `[metrics] since` не в форме полного sha — ошибка с именем ключа, в ОБОИХ режимах гейтов.

    Метрика режима не знает, поэтому и проверка формы от режима не зависит. Короткая форма опасна так же, как у
    границы приёмки: префикс совпадает и с началом другого коммита, и обрезка ушла бы не туда."""
    from . import metrics

    value = metrics.metrics_since()
    problem = sdd.full_sha_problem(metrics.METRICS_SINCE_KEY, value) if value else None
    if problem:
        r.err(
            tr(
                "core.validate.check_metrics_since.1",
                "{problem} — рубеж метрики не читается, и `sdd metrics` диапазон не обрезает",
                problem=problem,
            )
        )


@dataclass(frozen=True)
class GateScope:
    """Население ветки mr `check_approvals` под pre-commit. `staged` — staged гейтуемые документы: запись, дрейф и
    приёмка; `accepted` — done-документы спек со staged-путём: приёмка целиком; `worktree` — done-документы других
    спек, чья цель условия среди staged-путей: приёмка, только если она идёт по рабочему дереву; `reached` — в
    корпусе есть done-документ спеки, и исходы границы истории называются, даже если приёмку коммит не судит."""

    staged: frozenset[str]
    accepted: frozenset[str]
    worktree: frozenset[str]
    reached: bool

    @property
    def keys(self) -> frozenset[str]:
        return self.staged | self.accepted | self.worktree


def condition_targets(spec_dir: Path) -> set[str]:
    """Пути от корня проекта, которые читают условия `grep:`/`absent:`/`file:` DoD спеки в рабочем дереве, разбором
    `check_condition`. `passed:` и `evidence:` читают отчёт и журнал в каталоге самой спеки: их staged-правка делает
    её спекой со staged-путём."""
    out: set[str] = set()
    for item in sdd.parse_dod(spec_dir):
        cond = item.get("condition") or {}
        ctype, arg = cond.get("type", ""), (cond.get("arg") or "").strip()
        path = arg.partition(":")[0] if ctype in ("grep", "absent") else arg if ctype == "file" else ""
        path = path.strip().replace("\\", "/")
        if path:
            out.add(posixpath.normpath(path))
    return out


def project_prefix(pop: Population) -> str | None:
    """Путь корня проекта от корня git с косой чертой на конце (пусто — корень проекта и есть корень git). None —
    путь SDD-корня от корня git не кончается путём SDD-корня от корня проекта, и отношение корней не выведено."""
    sp = sdd.sdd_prefix()
    repo = pop.prefix[: len(pop.prefix) - len(sp)]
    if not pop.prefix.endswith(sp) or (repo and not repo.endswith("/")):
        return None  # отрезок не по границе каталога — `mySDD/` не кончается каталогом `SDD/`
    return repo


def repo_paths(pop: Population) -> set[str] | None:
    """Staged-пути населения от корня проекта — в системе путей условий DoD (`DocSource` читает `REPO / путь`), оба
    пути переименования и удалённые тоже. None — отношение корней не выведено (`project_prefix`)."""
    repo = project_prefix(pop)
    return None if repo is None else {p[len(repo) :] for _, p in pop.changes if p.startswith(repo)}


def gate_scope(pop: Population, gated: list) -> GateScope:
    """Что судит ветка mr `check_approvals` под населением `pop` среди гейтуемых документов `gated`. Без вызова
    git: запись, диапазон и источник приёмки судит та же ветка тем же кодом, что без населения."""
    touched = repo_paths(pop)
    staged: set[str] = set()
    accepted: set[str] = set()
    worktree: set[str] = set()
    reached = False
    for target in gated:
        key = rel(target)
        if key in pop.docs:
            staged.add(key)
        spec_dir = target.parent
        if spec_dir.name in ("specs", "prd") or (sdd.file_front_matter(target) or {}).get("status") != "done":
            continue  # приёмку судят только done-документы спек, как `check_acceptance_record`
        reached = True
        if rel(spec_dir) in pop.specs:
            accepted.add(key)
        elif spec_dir.parent == sdd.SPECS_DIR and (touched is None or condition_targets(spec_dir) & touched):
            worktree.add(key)  # отношение корней не выведено — судится шире, а не уже
    return GateScope(frozenset(staged), frozenset(accepted), frozenset(worktree), reached)


def check_approvals(
    r: Report, staged: bool = False, memo: dict | None = None, *, pop: Population | None = None
) -> None:
    if sdd.gates_mode() == "mr":
        from .hooks import GitError, GitMissing

        # гейт = смерженный MR: запись — гейт-коммит в истории. Approved/done без
        # такого коммита или с текстом, уехавшим от него, — та же ошибка, что «нет записи»/«изменён после одобрения».
        # Сначала — есть ли история: без этой развилки сбой git давал бы gate_commit_records → {}
        # и _status_at_head → None, и все approved/done уходили бы в continue «коммит в работе» без следа.
        try:
            history = git_history_state()
        except RuntimeError as exc:
            if staged:
                r.err(
                    tr(
                        "core.validate.check_approvals.1",
                        "записи гейтов в режиме mr не проверены ({exc}) — pre-commit fail-closed, как commit-range; "
                        "почините git и повторите коммит",
                        exc=exc,
                    )
                )
            elif os.environ.get("CI"):
                r.err(
                    tr(
                        "core.validate.check_approvals.2",
                        "записи гейтов в режиме mr не проверены ({exc}) — в CI это ошибка, не предупреждение: джобу "
                        "нужен git (extends: .with-git в .gitlab-ci.yml)",
                        exc=exc,
                    )
                )
            else:
                r.warn(
                    tr(
                        "core.validate.check_approvals.3",
                        "ПРОВЕРКА ПРОПУЩЕНА: записи гейтов в режиме mr не проверялись ({exc})",
                        exc=exc,
                    )
                )
            return
        if history != "ok":
            return  # нет .git или первого коммита: записей гейтов быть не может — тихо во всех режимах
        # Граница истории — одна на прогон и одна на все гейты: прямой вызов без памяти прогона получает свою.
        memo = {} if memo is None else memo
        memo["legacy_boundary"] = legacy_boundary_once(memo)
        scope = gated = None
        if pop is not None:
            gated = gated_docs()
            scope = gate_scope(pop, gated)
            if scope.reached:
                memo["legacy_reached"] = True  # исходы границы называются и без судимой приёмки
            if not scope.keys:
                return  # ни одна запись не нужна — прохода `-G` нет
        try:
            index = gate_record_index(memo=memo) if scope is None else gate_record_index(memo=memo, keys=scope.keys)
        except MergeUnreadable as exc:
            # Третье значение, а не два: «записи есть», «записей нет» и «посмотреть обе стороны не
            # удалось». Ответ НАЗВАН видом и отличим от пустого индекса — пустой дал бы по ошибке на
            # КАЖДЫЙ approved/done документ («в истории нет коммита, поставившего статус»), то есть
            # обвинил бы автора в том, чего он не делал. И это ОШИБКА, а не предупреждение: пока обе
            # стороны не читаются, приёмку ставить не на чем.
            r.err(
                tr(
                    "core.validate.check_approvals.4",
                    "{kind}: записи гейтов не проверены — {exc}",
                    kind=MergeUnreadable.kind,
                    exc=exc,
                )
            )
            return
        computed: list = []  # диапазон MR — лениво, один раз на прогон

        def mr_range() -> frozenset[str] | None:
            """Считается при первом обращении — его делает check_acceptance_record после проверки границы: гейт из
            истории проекта диапазона не требует, и тогда диапазон не считается и предупреждения о базе нет. Базы MR
            при этом разрешаются всё равно: они входят в набор ссылок графа прогона (`_build_history_index`)."""
            if not computed:
                computed.append(acceptance_range_commits(memo))
                if computed[0][0] is None and computed[0][1]:
                    r.warn(computed[0][1])
            return computed[0][0]

        # ПАКЕТ ОДИН НА ПРОГОН: приёмка каждой done-спеки читает на ревизии гейт-коммита свой
        # главный документ и свой журнал (`dod_problem` → `parse_dod` → `src.read`, условие
        # `evidence:` → `freshness_once(…, src)` → `latest_evidence` → `src.read(journal)`), и без пакета
        # это были бы ДВА `git show` на спеку. Пары собираются здесь, где уже известны и
        # документ, и ревизия записи гейта, читаются одним `cat_file_batch` и отдаются источникам
        # засевом (не-blob в пакет не идёт — проверки существования остаются поштучно).
        # Условия `grep`/`absent` своих путей здесь не отдают: их список лежит В САМОМ документе,
        # прочитать который и значит сделать первое чтение — их пакет это отдельная работа.
        want: list[str] = []
        for target in gated_docs() if gated is None else gated:
            rec0 = index.get(rel(target))
            if not rec0 or (sdd.file_front_matter(target) or {}).get("status") != "done":
                continue
            for p in (target, target.parent / "journal.md"):
                want.append(f"{rec0['commit']}:{sdd.rel_to_repo(p)}")
        if want and memo is not None:
            memo["acceptance_blobs"] = cat_file_batch(sorted(set(want)), str(sdd.REPO))
        for target in gated_docs() if gated is None else gated:
            key = rel(target)
            if scope is not None and key not in scope.keys:
                continue
            rec = index.get(key)
            text = sdd.read_text(target)
            status = (sdd.file_front_matter(target) or {}).get("status")
            if rec is None or drift_of_record(rec, key, text):
                if scope is not None and key not in scope.staged:
                    continue  # запись и текст документа вне коммита коммит не меняет — дело CI
                # коммит в работе сам ставит статус (pre-commit: HEAD ещё in-review) — он и станет гейт-коммитом,
                # проверять его против прежней записи нельзя: это отказало бы каждому пере-approve ревьюера.
                # Дрейф под гейтом — только когда статус в HEAD тот же, а текст уехал.
                try:
                    prior = _status_at_head(key)
                except (GitError, GitMissing) as exc:
                    r.err(
                        tr(
                            "core.validate.check_approvals.5",
                            "{key}: не удалось прочитать статус в HEAD — {exc}",
                            key=key,
                            exc=exc,
                        )
                    )
                    continue
                if prior != status:
                    continue
            if rec is None:
                r.err(
                    tr(
                        "core.validate.check_approvals.6",
                        "{key}: статус approved/done, но в истории нет коммита, поставившего его — в режиме mr статус "
                        "ставит ревьюер отдельным коммитом в MR (sdd gates check); owner возвращает in-review",
                        key=key,
                    )
                )
                continue
            drift = drift_of_record(rec, key, text)
            if drift:
                r.err(
                    tr(
                        "core.validate.check_approvals.7",
                        "{key}: изменён после гейт-коммита {value2} ({by}, {at}) — owner `{doc_owner}` возвращает "
                        "`status: in-review` и просит ревьюера поставить статус заново коммитом в MR; ревьюер документ "
                        "не правит",
                        key=key,
                        value2=rec["commit"][:7],
                        by=rec["by"],
                        at=rec["at"],
                        doc_owner=doc_owner(target),
                    )
                )
                continue
            if status == "done":
                check_acceptance_record(
                    r, key, target, rec, mr_range, memo, worktree_only=scope is not None and key in scope.worktree
                )
        return
    touched = None if pop is None else {p[len(pop.prefix) :] for _, p in pop.changes if p.startswith(pop.prefix)}

    def judged(doc: Path, record: Path) -> bool:
        """Под населением — документ или его запись `approvals/` среди staged-путей, удалённые тоже."""
        return touched is None or rel(doc) in touched or rel(record) in touched

    if not sdd.exists(sdd.APPROVALS_DIR):
        gated = gated_docs()
        if gated and (
            touched is None
            or any(k.startswith(f"{rel(sdd.APPROVALS_DIR)}/") for k in touched)
            or any(rel(g) in touched for g in gated)
        ):
            r.err(
                tr(
                    "core.validate.check_approvals.8",
                    "режим approvals: каталог approvals/ отсутствует, а документов approved/done — {len} (первый: "
                    '{rel}); sdd approve … или [gates] mode = "mr"',
                    len=len(gated),
                    rel=rel(gated[0]),
                )
            )
        return
    # Население документов проекта — у общего ответчика (`common.project_documents`), того же, что у
    # `approve.resolve_targets` и `approve.owner_for`. Повторный путь пропускается: строка реестра указывает
    # на архитектуру, пока нет `specs/resources.md`, а её уже закрыла более ранняя строка `gate1` — так
    # действует правило «свой гейт `registry`, пока реестр отдельный документ».
    seen: list = []
    for row in sdd.project_documents():
        path = row["path"]
        if path in seen:
            continue
        seen.append(path)
        if (sdd.file_front_matter(path) or {}).get("status") in ("approved", "done") and judged(path, row["record"]):
            require_approval(r, path, row["record"], row["gate"])
    for d in sdd.spec_dirs():
        approval_file = sdd.APPROVALS_DIR / f"{d.name}.md"
        main = sdd.main_doc(d)
        status = (sdd.file_front_matter(main) or {}).get("status")
        if status == "approved" and judged(main, approval_file):
            require_approval(r, main, approval_file, "gate2")
        elif status == "done" and judged(main, approval_file):
            require_approval(r, main, approval_file, "gate4")
        plan = d / "plan.md"
        if (
            sdd.exists(plan)
            and (sdd.file_front_matter(plan) or {}).get("status") in ("approved", "done")
            and judged(plan, approval_file)
        ):
            require_approval(r, plan, approval_file, "gate3")


def check_core_coverage(r: Report) -> None:
    core_ids = sdd.core_id_status()
    covered: set[str] = set()
    for d in sdd.spec_dirs():
        covered.update(sdd.list_tokens((sdd.file_front_matter(sdd.main_doc(d)) or {}).get("origin")))
    uncovered = [
        i
        for i, s in sorted(core_ids.items())
        if s == "active" and i not in covered and i.split("-")[0] in ("KPI", "PS")
    ]
    if uncovered and sdd.spec_dirs():
        r.warn(
            tr("core.validate.check_core_coverage.1", "ядро не покрыто спеками: {value1}", value1=", ".join(uncovered))
        )


def check_done_specs(r: Report, *, only: frozenset[str] | None = None) -> None:
    for d in judged_specs(only):
        if (sdd.file_front_matter(sdd.main_doc(d)) or {}).get("status") != "done":
            continue
        open_tasks = [t["id"] for t in sdd.parse_tasks(d) if not t["done"]]
        if open_tasks:
            r.err(
                tr(
                    "core.validate.check_done_specs.1",
                    "specs/{name}: статус done, но в tasks.md есть незакрытые задачи: {value2}",
                    name=d.name,
                    value2=", ".join(open_tasks),
                )
            )
        # Строку с заглушкой разбор задач пропускает, поэтому без этой проверки она не была бы ни открытой, ни
        # закрытой: у done-спеки она открыта.
        stubs = [
            tr("core.validate.check_done_specs.2", "{id} (строка {line})", id=u["id"], line=u["line"])
            for u in sdd.unparsed_tasks(d)
        ]
        if stubs:
            r.err(
                tr(
                    "core.validate.check_done_specs.3",
                    "specs/{name}: статус done, но строки задач с заглушкой не разобраны и считаются открытыми: {value2}",
                    name=d.name,
                    value2=", ".join(stubs),
                )
            )
        if not sdd.exists(d / "journal.md"):
            r.warn(
                tr(
                    "core.validate.check_done_specs.4",
                    "specs/{name}: статус done, но journal.md отсутствует",
                    name=d.name,
                )
            )


DOD_CHECK_TYPES = ("evidence", "file", "grep", "absent", "passed")
# Отказы условия, которые `validate` поднимает ОШИБКОЙ у спеки в любом статусе:
# неизвестный suite у `evidence:` — набор называется из `common.suite_set_text()`; grep-условие по журналу,
# все совпадения которого лежат в строках `remark` — условие стережёт текст замечания, а не замер.
UNKNOWN_SUITE = "неизвестный suite"
REMARK_GUARD = "условие стережёт текст замечания, не замер"
JOURNAL_PATH_RE = re.compile(r"(?:^|/)journal\.md$")


def _journal_kind_at(text: str, pos: int) -> str | None:
    """Вид записи журнала (`JOURNAL_HEAD_RE`, группа kind) у строки, где стоит позиция `pos`; не запись — None."""
    start = text.rfind("\n", 0, pos) + 1
    end = text.find("\n", pos)
    m = sdd.JOURNAL_HEAD_RE.match(text[start : len(text) if end < 0 else end])
    return m.group("kind").strip() if m else None


# Отчёт прогона спеки: коммитимый артефакт рядом с её документом.
# Имя фиксировано, адрес repo-relative — приёмка читает условия на РЕВИЗИИ через git show <rev>:<path>.
DOD_REPORT_NAME = "test-report.json"
# Короткий git-sha — 7 знаков, полный — 40; вне этих границ сверка перестаёт быть сверкой. Взаимный префикс
# БЕЗ нижней границы принял бы отчёт с "sha": "f" как свежий: "f" — законный префикс, но не свидетельство.
_SHA_MIN_LEN = 7
_SHA_RE = re.compile(r"^[0-9a-f]{7,40}$")


def _sha_matches(got: str, want: str) -> bool:
    """Один sha — префикс другого, и оба похожи на git-sha: 7–40 шестнадцатеричных знаков."""
    a, b = got.strip().lower(), want.strip().lower()
    if not (_SHA_RE.match(a) and _SHA_RE.match(b)):
        return False
    return a.startswith(b) or b.startswith(a)


def _spec_is_done(spec_dir, src: sdd.DocSource) -> bool:
    """Статус главного документа спеки ГЛАЗАМИ источника: рабочее дерево или ревизия гейт-коммита.

    Нужен одному вызывающему — условию `evidence:`, которому надо знать, пересуживается ли принятое или
    принимается сейчас. Читать статус из рабочего дерева нельзя: `gates check` смотрит ревизию, и там
    «done» рабочего дерева ответил бы про другое дерево. Нечитаемый документ — не `done`: при сомнении
    правило строже, а не мягче."""
    try:
        rel = sdd.main_doc(spec_dir).relative_to(sdd.REPO).as_posix()
    except ValueError:
        return False
    return (sdd.status_of(src.read(rel) or "") or "") == "done"


def evidence_freshness(
    spec_dir, suites, src: sdd.DocSource | None = None, historical: bool = False, memo: dict | None = None
) -> dict:
    """Единственный ответчик на «прогон видел весь код спеки». Для каждого suite берётся ПОСЛЕДНЯЯ строка этого
    suite (не последняя вообще) и сверяется по `@sha`, а
    не по дате: коммит прогона есть в истории ревизии, и кодовые коммиты спеки в него входят. Первое расхождение
    — ответ `{kind, suite, latest, message}`.

    `historical=True` — вопрос задаётся упрощённым правилом: один последний кодовый коммит по `%ct`. Так спрашивают
    читатели уже ПРИНЯТЫХ спек (`evidence_history_problem`, `check_evidence_sha`, условие `evidence:` у
    done-спеки): принятое не пересуживается по более строгому правилу — та же политика, что у вердикта
    мутаций и K<N. Кто решает приёмку СЕЙЧАС (gate4, mr, условие у спеки не в done), спрашивает строгим
    правилом: есть ли кодовый коммит спеки ВНЕ прогона.

    * `missing` — строки названного suite нет;  * `no_sha` — строка не называет коммит (запись без `@sha`);
    * `not_in_history` — коммита прогона нет в истории ревизии;  * `no_code` — кодового коммита с трейлером нет
      («код» — предикат хука в `taskcmd.last_code_commit`);  * `stale` — последний кодовый коммит в прогон не
      входит;  * `no_git` — git недоступен;  * `ok` — всё сошлось.

    Читатели выбирают, какие виды для них проблема, но спрашивают одного ответчика: приёмка gate4
    (`approve.evidence_problem`, в mr — через `gates.acceptance_problems`) отказывает на любом виде кроме `ok`; история
    (`check_evidence_sha`, условие DoD `evidence:` в `check_condition`) задним числом не переписывается — там `no_sha` и
    `no_code` молчат: строки без `@sha` допустимы. Даты не сравниваются нигде: сверка дня прогона с днём кодового
    коммита приняла бы старый прогон того же дня."""
    from . import hooks
    from .taskcmd import CODE_FP_RE, HistoryIndexError, _rc, code_commits_outside, code_fingerprint, last_code_commit

    spec_id = spec_dir.name
    rev = getattr(src, "rev", None)
    ref = rev or "HEAD"
    cwd = _rc()
    _history: list[str] = []

    def history_ref() -> str:
        """Ревизия, по которой сверяется ИСТОРИЯ (коммит прогона и последний кодовый коммит). Идёт слияние — обе его
        стороны: при обратном мерже `main` журналы чужих влитых спек уже в дереве, а их кодовые коммиты достижимы
        только со стороны `MERGE_HEAD`, и без обеих сторон ответом было бы `not_in_history` по чужой работе.
        Ревизию строит ОДИН ответчик — `hooks.merge_revision`; вне слияния он отвечает None, и ревизия не меняется.
        Явно названную `src.rev` не трогаем: там спрошено про КОНКРЕТНУЮ ревизию, а не про рабочее дерево.

        ЛЕНИВО и с памятью — git спрашивается только когда сверять уже есть что. Вызов помощника в начале функции
        запускал бы git у условия DoD `evidence:` даже там, где ответ `missing` и сверять нечего, а это нарушало бы
        требование «условие — данные, а не код»: без такого вызова код до git не доходит вовсе."""
        if rev is not None:
            return rev
        if not _history:
            _history.append(merge_answer_once(memo) or "HEAD")
        return _history[0]

    def ok(*args: str) -> bool:
        try:
            hooks.git(*args, cwd=cwd)
            return True
        except hooks.GitMissing:
            raise
        except Exception:
            return False

    # Граф прогона отвечает на предков, разрешение `@sha` и коммиты спеки; без памяти прогона графа нет, и
    # каждый вопрос идёт своим вызовом git, как у `approve` и `gates`. Граф строится при первом вопросе к
    # истории: ответы `missing` и `no_sha` git не зовут. Сбой git в графе — `HistoryIndexError`, исход ниже.
    _graph: list = []

    def graph():
        if not _graph:
            _graph.append(history_index(memo))
        return _graph[0]

    def graph_ref(index) -> str | None:
        """Ревизия истории, если граф её знает: HEAD, коммит графа или ревизия обеих сторон идущего слияния
        (синтетический узел графа); иначе None — вопрос о ней задаётся git."""
        h = history_ref()
        if index.node(h) is None and rev is None and h != "HEAD":
            index.add_synthetic(h)
        return h if index.node(h) is not None else None

    def in_history(sha: str) -> bool:
        index = graph()
        if index is None:
            return ok("cat-file", "-e", f"{sha}^{{commit}}") and ok("merge-base", "--is-ancestor", sha, history_ref())
        full = index.resolve(sha)
        if full is None:
            return False
        h = graph_ref(index)
        if h is None:
            return ok("merge-base", "--is-ancestor", sha, history_ref())
        return index.is_ancestor(full, h)

    def code_in_run(code_sha: str, sha: str) -> bool:
        index = graph()
        if index is not None:
            full = index.resolve(sha)
            if full is not None and index.node(full) is not None and code_sha in index.pos:
                return index.is_ancestor(code_sha, full)
        return ok("merge-base", "--is-ancestor", code_sha, sha)

    latest = None
    try:
        for suite in suites:
            hint = f'sdd task evidence {spec_id} "{suite} N/N"'
            latest = sdd.latest_evidence(spec_dir, (suite,), src)
            if latest is None:
                return {
                    "kind": "missing",
                    "suite": suite,
                    "latest": None,
                    "message": tr(
                        "core.validate.evidence_freshness.1",
                        "{spec_id}: в journal.md нет записи о прогоне '{suite}' — после прогона: {hint}",
                        spec_id=spec_id,
                        suite=suite,
                        hint=hint,
                    ),
                }
            sha = latest.get("sha")
            if not sha:
                return {
                    "kind": "no_sha",
                    "suite": suite,
                    "latest": latest,
                    "message": (
                        tr(
                            "core.validate.evidence_freshness.2",
                            "{spec_id}: запись о прогоне '{suite}' ({result} от {date}) не называет коммит @sha — "
                            "прогон не с чем сверить; прогоните и запишите: {hint} (команда ставит @sha сама)",
                            spec_id=spec_id,
                            suite=suite,
                            result=latest["result"],
                            date=latest["date"],
                            hint=hint,
                        )
                    ),
                }
            if not in_history(sha):
                return {
                    "kind": "not_in_history",
                    "suite": suite,
                    "latest": latest,
                    "message": (
                        tr(
                            "core.validate.evidence_freshness.3",
                            "{spec_id}: прогон @{sha} не в истории {value3} — ветка не влита или дерево другое; "
                            "evidence называет коммит, которого в этой истории нет",
                            spec_id=spec_id,
                            sha=sha,
                            value3=ref if rev else "HEAD",
                        )
                    ),
                }
            # `no_code` отвечает на ОТДЕЛЬНЫЙ вопрос — есть ли у спеки кодовые коммиты вообще, — и в предикат
            # ниже не сворачивается: на пустом множестве тот отвечал бы `ok` ПО ПОСТРОЕНИЮ, то есть молча
            # расширил бы приёмку.
            code = last_code_commit(spec_id, history_ref(), index=graph())
            if code is None:
                return {
                    "kind": "no_code",
                    "suite": suite,
                    "latest": latest,
                    "message": (
                        tr(
                            "core.validate.evidence_freshness.4",
                            "{spec_id}: кодового коммита с трейлером `spec: {spec_id}` нет — прогон сверять не с "
                            "чем; если спека кода не меняет, снимите условие evidence из DONE",
                            spec_id=spec_id,
                        )
                    ),
                }
            # ИСТОРИЯ НЕ ПЕРЕСУЖИВАЕТСЯ. Множественный предикат отвечает только там, где решение о
            # приёмке принимается СЕЙЧАС (gate4, mr, условие `evidence:` у спеки не в статусе done).
            # У принятых спек остаётся правило, действовавшее при их приёмке, — та же политика, по
            # которой не пересуживаются вердикт мутаций и K<N.
            #
            # Это не «два правила в одном ответчике», а одно правило платформы: история заморожена на
            # правиле момента приёмки. Без этого множественный предикат в исторической ветке видел бы
            # evil merge, которого упрощённое правило не видит, и `sdd validate` краснел бы на принятых
            # спеках, а джоба `sdd-validate` на main — вместе с ним.
            if historical:
                if not code_in_run(code["sha"], sha):
                    return {
                        "kind": "stale",
                        "suite": suite,
                        "latest": latest,
                        "message": (
                            tr(
                                "core.validate.evidence_freshness.5",
                                "{spec_id}: прогон @{sha} старше кода — последний кодовый коммит {value3} ({date}) в "
                                "него не входит; прогоните заново: {hint}",
                                spec_id=spec_id,
                                sha=sha,
                                value3=code["sha"][:7],
                                date=code["date"],
                                hint=hint,
                            )
                        ),
                    }
                continue
            # Вопрос ко ВСЕМУ множеству, а не к одному коммиту: есть ли кодовый коммит спеки ВНЕ прогона.
            # Вопрос «последний по %ct — предок прогона?» зависел бы от порядка часов: тот же граф с
            # переставленными временами давал бы `ok` и `stale` при одном и том же непроверенном коде.
            outside = code_commits_outside(spec_id, sha, history_ref(), index=graph())
            if outside:
                shown = ", ".join(f"{c['sha'][:7]} ({c['date']}{', merge' if c['merge'] else ''})" for c in outside[:5])
                tail = (
                    tr("core.validate.evidence_freshness.6", " и ещё {value1}", value1=len(outside) - 5)
                    if len(outside) > 5
                    else ""
                )
                return {
                    "kind": "stale",
                    "suite": suite,
                    "latest": latest,
                    "message": (
                        tr(
                            "core.validate.evidence_freshness.7",
                            "{spec_id}: прогон @{sha} старше кода — вне его {len} кодовых коммитов спеки: "
                            "{shown}{tail}; прогоните заново: {hint}",
                            spec_id=spec_id,
                            sha=sha,
                            len=len(outside),
                            shown=shown,
                            tail=tail,
                            hint=hint,
                        )
                    ),
                }
            # Строка с отпечатком кода (`код:<hex>`) сверяется по СОДЕРЖИМОМУ: код спеки на её штампе обязан дать тот
            # же отпечаток. Так штамп, передвинутый на новый код руками, мимо переноса с его сверкой, краснеет.
            # Строка без токена судится только штампом и историей; отпечаток не снят — отказ, а не «равен».
            token = CODE_FP_RE.search(latest.get("detail") or "")
            if token:
                at = code_fingerprint(spec_id, rev=sha)
                if "error" in at:
                    return {
                        "kind": "fingerprint_unreadable",
                        "suite": suite,
                        "latest": latest,
                        "message": tr(
                            "core.validate.evidence_freshness.8",
                            "{spec_id}: прогон @{sha} не сверить с кодом — {error}",
                            spec_id=spec_id,
                            sha=sha,
                            error=at["error"],
                        ),
                    }
                if at["fp"] != token.group("fp"):
                    return {
                        "kind": "code_changed",
                        "suite": suite,
                        "latest": latest,
                        "message": (
                            tr(
                                "core.validate.evidence_freshness.9",
                                "{spec_id}: прогон @{sha} не видел кода на своём штампе — отпечаток строки {value3}, "
                                "кода на @{sha} {fp}; прогоните заново: {hint}",
                                spec_id=spec_id,
                                sha=sha,
                                value3=token.group("fp"),
                                fp=at["fp"],
                                hint=hint,
                            )
                        ),
                    }
    except HistoryIndexError as exc:
        # Сбой git в графе прогона (отказ, таймаут прохода, выдача не в форме) — те же исходы, что у сбоя
        # вызова git на спеку, и без повтора вопроса таким вызовом: повтор спрятал бы сбой.
        if exc.missing:
            return {
                "kind": "no_git",
                "suite": None,
                "latest": latest,
                "message": tr(
                    "core.validate.evidence_freshness.10",
                    "{spec_id}: свежесть прогона не проверить — {exc}",
                    spec_id=spec_id,
                    exc=exc,
                ),
            }
        return {
            "kind": "merge_unreadable",
            "suite": None,
            "latest": latest,
            "message": tr(
                "core.validate.evidence_freshness.11",
                "{spec_id}: свежесть прогона не проверить — история прогона не прочитана: {exc}",
                spec_id=spec_id,
                exc=exc,
            ),
        }
    except hooks.GitMissing as exc:
        return {
            "kind": "no_git",
            "suite": None,
            "latest": latest,
            "message": tr(
                "core.validate.evidence_freshness.12",
                "{spec_id}: свежесть прогона не проверить — {exc}",
                spec_id=spec_id,
                exc=exc,
            ),
        }
    except hooks.GitError as exc:
        # Ревизию обеих сторон построить не удалось — чаще всего идёт слияние с НЕразрешёнными конфликтами, и
        # `write-tree` падает на неслитом индексе (код 128). Это обязано быть видно, а не подменяться тихим откатом
        # к HEAD, — но «видно» означает ОТВЕТ проверки, а не traceback приёмки: `check_condition` обещает в своём
        # докстринге, что не уронит ни `validate`, ни `approve`. Без этой ветки хватало бы ОДНОЙ спеки с
        # `@sha`-строкой где угодно в репозитории, чтобы во время любого конфликтного слияния `sdd validate` и
        # `sdd dod` не работали. `GitMissing` и `GitError` — сёстры от RuntimeError, поэтому эта ветка не
        # перехватывает `no_git`.
        return {
            "kind": "merge_unreadable",
            "suite": None,
            "latest": latest,
            "message": (
                tr(
                    "core.validate.evidence_freshness.13",
                    "{spec_id}: свежесть прогона не проверить — не удалось прочитать обе стороны слияния: {exc}. "
                    "Разрешите конфликты (`git add`) или прервите слияние (`git merge --abort`) и повторите",
                    spec_id=spec_id,
                    exc=exc,
                )
            ),
        }
    return {"kind": "ok", "suite": None, "latest": latest, "message": None}


# Виды ответа `evidence_freshness`, которые проблема и для истории: строки нет, прогон старше кода, коммита прогона
# нет в истории. `no_sha` и `no_code` — только для приёмки: принятые до правила спеки задним числом не переписываются.
# `merge_unreadable` здесь НАМЕРЕННО отсутствует, и это решение, а не недосмотр: приёмка (gate4) обязана отказать
# внятно, а исторический обход уже принятых спек не должен сыпать нарушениями каждый раз, когда у разработчика идёт
# конфликтное слияние. Состояние временное — оно уходит вместе с `git add` или `git merge --abort`.
HISTORY_KINDS = ("missing", "stale", "not_in_history")


def evidence_freshness_problem(spec_dir, suites, src: sdd.DocSource | None = None) -> str | None:
    """Приёмочная форма ответчика `evidence_freshness`: любой вид, кроме `ok`, — отказ с причиной."""
    res = evidence_freshness(spec_dir, tuple(suites), src)
    return None if res["kind"] == "ok" else res["message"]


def src_key(src: sdd.DocSource | None) -> str:
    """Опознание источника для ключа памяти прогона.

    `None` и `WORKTREE` — ОДНА работа, и это читается в коде, а не угадано: `common.parse_dod` и
    `common.dod_section` читают через `(src or WORKTREE).read(...)`. Ключ, различавший их, дал бы
    «повторов нет» там, где повтор есть. Отдаётся наружу, чтобы тест брал ключ У
    ПРОДУКТА, а не держал его вторую копию."""
    rev = getattr(src, "rev", None)
    return f"rev:{rev}" if rev else "worktree"


def acceptance_memo() -> dict:
    """Память вердикта приёмки на ОДИН прогон — носитель, а не модульный кеш.

    Создаётся в точке входа и передаётся аргументом, как `mr_range` у `check_approvals`. Модульная
    память отдавала бы устаревший ответ: ДВА построения `gate_record_index` обязаны спросить ответчика
    дважды, а ответ — смениться после `git merge --abort`. Отсюда же второе свойство: изменённое
    рабочее дерево при ТОМ ЖЕ sha гейта считается заново, потому что следующий прогон получает НОВУЮ
    память."""
    return {}


def freshness_once(
    memo: dict | None, spec_dir, suites, src: sdd.DocSource | None = None, historical: bool = False
) -> dict:
    """Ответ о свежести из памяти прогона; на ПРОМАХЕ считает и запоминает.

    Лениво по построению: ничего не считается заранее, только по нужде. Это обязательное свойство, и оно
    не вкус: звать git можно только когда есть что сверять, иначе условие DoD `evidence:` запускало бы git
    даже там, где ответ `missing`. Итого память стоит между двумя запретами: ПОМНИТЬ дольше вызова
    нельзя, СПРАШИВАТЬ раньше нужды тоже.

    `memo is None` — законный путь, а не отказ: `approve` и `taskcmd` зовут те же проверки без памяти
    прогона, и для них ответ считается без запоминания. Ключ — ВЕСЬ вопрос (спека, наборы, источник,
    historical), а не спека: `check_dod` спрашивает рабочее дерево, а приёмочный путь — ревизию
    гейт-коммита, и это РАЗНАЯ работа. Ключ по одной спеке слил бы их и ответил бы про другое дерево.

    Значение читается, но НЕ правится: три читателя берут из ответа `kind`, `message` и `latest`.
    Копия на каждый ответ здесь не делается сознательно — она стоила бы на каждом обращении, а читатели
    ответ не правят: он общий для всех обращений прогона."""
    if memo is None:
        return evidence_freshness(spec_dir, suites, src, historical, memo)
    key = (getattr(spec_dir, "name", str(spec_dir)), tuple(suites), src_key(src), historical)
    if key not in memo:
        memo[key] = evidence_freshness(spec_dir, suites, src, historical, memo)
    return memo[key]


def evidence_history_problem(spec_id: str, memo: dict | None = None) -> str | None:
    """Историческая форма того же ответчика — для `validate` на уже принятых спеках (строки без `@sha` и
    спеки без кодового коммита молчат). Suites — из условий DONE (`approve.evidence_required`)."""
    from .approve import evidence_required

    spec_dir = sdd.SPECS_DIR / spec_id
    suites = evidence_required(spec_id)
    if not suites:
        return None
    # Принятое не пересуживается по новым правилам — спрашиваем правилом момента приёмки.
    res = freshness_once(memo, spec_dir, tuple(suites), historical=True)
    return res["message"] if res["kind"] in HISTORY_KINDS else None


def check_condition(
    cond: dict, spec_dir, src: sdd.DocSource | None = None, memo: dict | None = None, *, _issue: dict | None = None
) -> tuple[bool, str]:
    """Выполнено ли машинное условие пункта DoD.
    → (ok, пояснение). Набор типов **закрытый**: произвольная команда в документе, который правят все,
    была бы дырой, а не гибкостью, поэтому неизвестный тип — не «пропустить», а `failed`
    плюс ошибка `validate`.

    * `evidence:<suite>` — в journal есть запись прогона этого suite, не старше последнего кодового
      коммита спеки (та же функция свежести, что у gate4);
    * `file:<путь>` — файл существует;
    * `grep:<путь>:<regex>` — в файле есть совпадение;
    * `absent:<путь>:<regex>` — совпадений нет;
    * `passed:<путь-к-файлу-тестов>:<имя-теста>` — НАЗВАННЫЙ тест прошёл в прогоне. Исход читается из
      отчёта `SDD/specs/<id>/test-report.json` (`{"sha": …, "tests": {"<путь>::<имя>": "passed|failed|
      error|skipped"}}`), который пишет `sdd test unit --report <spec-id>`. Зелёное только при статусе
      ровно `passed` И совпадении `sha` отчёта с `@sha` ПОЗДНЕЙШЕЙ строки прогона suite `unit`. Тип
      заведён потому, что `grep:<файл>:def test_…` удостоверяет, что тест НАПИСАН, а не что он прошёл:
      пустое тело и `assertEqual(1, 2)` зеленили бы своё условие одинаково.
      Команд условие не выполняет — читаются только данные.

    Regex файловых условий применяется к тексту **построчно** (`re.M`): `^`/`$` — начало и конец строки, как у
    `grep`, чьё имя условие носит. Без `re.M` якоря действовали бы на границах всего файла: условие «строка файла
    ровно `.env`» было бы невыполнимо (ложно-красное), а `absent` с якорями не находил бы то, что обязан запретить
    (ложно-зелёное). Других флагов
    нет: «grep» значит построчно и с учётом регистра.

    Любая осечка (нет пути, кривой regex, нечитаемый файл) — `failed` с внятным текстом, а не
    исключение: проверка приёмки не должна ронять ни `validate`, ни `approve`."""
    ctype, arg = cond.get("type", ""), (cond.get("arg") or "").strip()
    src = src or sdd.WORKTREE
    if ctype == "evidence":
        if not arg:
            return False, tr("core.validate.check_condition.1", "условие evidence без suite")
        if arg not in sdd.RUN_SUITES:  # набор — одно место; подсказка не зовёт команду, которая откажет
            if _issue is not None:
                _issue["reason"] = "unknown"
            return False, (
                tr(
                    "core.validate.check_condition.2",
                    "неизвестный suite '{arg}' условия evidence: suite ∈ {value3} (набор — common.RUN_SUITES)",
                    arg=arg,
                    value3=sdd.suite_set_text(),
                )
            )
        # Спека уже принята — спрашиваем правилом момента приёмки; идёт приёмка сейчас —
        # новым правилом. Статус читается ЧЕРЕЗ `src`: у `gates check` это ревизия гейт-коммита, и статус
        # рабочего дерева ответил бы там про другое дерево.
        done = _spec_is_done(spec_dir, src)
        res = freshness_once(memo, spec_dir, (arg,), src, historical=done)  # один ответчик с приёмкой
        if res["kind"] in HISTORY_KINDS:
            return False, res["message"]
        latest = res.get("latest") or {}
        stamp = f" @{latest['sha']}" if latest.get("sha") else ""
        tail = (
            ""
            if res["kind"] == "ok"
            else tr("core.validate.check_condition.3", "; свежесть не сверена: {kind}", kind=res["kind"])
        )
        # Красный прогон без принятия — пункт красный, чтобы `dod` не расходился с gate4. Вердикт берётся
        # у ВСЕХ suites, а не только у мутаций: иначе `e2e 0/5` со свежим `@sha` зеленил бы пункт, а gate4
        # его отвергал бы — два ответчика расходились бы на одном документе.
        # `mutation_acceptance_note` общий для всех suites, хотя имя называет мутации (хвост «, принято: …»
        # у принятого красного прогона).
        #
        # ШОВ ПО `done` — ТОТ ЖЕ, ЧТО У СВЕЖЕСТИ (`historical=done` строкой выше). Приёмка done-спеки
        # пересчитывается на ревизии её гейт-коммита через `approve.dod_problem` (этот же `check_condition`),
        # а он считает и `failed`: если бы вердиктом судилась и история, `sdd validate` дал бы `r.err` у принятых
        # спек и отклонил бы коммит собственным pre-commit. Принятые спеки не пересматриваются, поэтому задним
        # числом вердикт не выносится. Приёмку,
        # которая ставится СЕЙЧАС, он при этом не отпускает: там спрашивает `approve.evidence_problem` —
        # и на пути `mr` тоже, потому что `gates.acceptance_problems` зовёт именно его.
        if not done:
            from .approve import run_verdict

            verdict = run_verdict(spec_dir, arg, src)
            if verdict:
                return False, verdict
        from .approve import mutation_acceptance_note

        tail += mutation_acceptance_note(latest)
        return True, f"{arg} {latest.get('result')} ({latest.get('date')}){stamp}{tail}"
    if ctype == "passed":
        # Условие удостоверяет, что НАЗВАННЫЙ тест ПРОШЁЛ в прогоне, а не что в файле есть строка
        # `def test_…`. Читаются ДАННЫЕ отчёта; команды не выполняются — условие остаётся данными, а не кодом.
        import json

        # Разборщик ОДИН на читателя и производителя (common.parse_passed_arg): разойдясь, они дают
        # разный ответ по одному документу. `path::name` — форма КЛЮЧА отчёта, а не условия.
        parsed = sdd.parse_passed_arg(arg)
        if not parsed:
            return False, (
                tr(
                    "core.validate.check_condition.4",
                    "условие passed ждёт <путь-к-файлу-тестов>:<имя-теста> (одно двоеточие), получено: {arg!r}",
                    arg=arg,
                )
            )
        path, name = parsed
        try:
            rel = (spec_dir.relative_to(sdd.REPO) / DOD_REPORT_NAME).as_posix()
        except ValueError:
            rel = f"SDD/specs/{spec_dir.name}/{DOD_REPORT_NAME}"
        raw = src.read(rel)
        if not raw:
            # Пустой файл — не то же, что отсутствующий: «не найден» отправил бы чинить не туда
            # (а на ревизии «не найден» может значить ещё и сбой git).
            if src.exists(rel):
                return False, (
                    tr(
                        "core.validate.check_condition.5",
                        "{rel} пуст — отчёт есть, но в нём ничего нет; перезапишите: sdd test unit --report {name}",
                        rel=rel,
                        name=spec_dir.name,
                    )
                )
            return False, (
                tr(
                    "core.validate.check_condition.6",
                    "{rel} не найден — отчёта о прогоне нет; получить: sdd test unit --report {name} (он пишет отчёт по "
                    "тестам, названным условиями этой спеки). На ревизии та же причина бывает у сбоя git",
                    rel=rel,
                    name=spec_dir.name,
                )
            )
        try:
            report = json.loads(raw)
            tests = report["tests"]
            if not isinstance(tests, dict):
                raise ValueError(tr("core.validate.check_condition.7", "поле tests не объект"))
        except Exception as exc:
            return False, tr(
                "core.validate.check_condition.8",
                "{rel} не читается ({value2}: {exc}) — отчёт прогона повреждён",
                rel=rel,
                value2=type(exc).__name__,
                exc=exc,
            )
        got = str(report.get("sha") or "").strip()
        # Сверять с последней строкой suite `unit` — ИМЕННО того прогона, который отчёт и производит.
        # Максимум по ВСЕМ suites дал бы ложный ответ в обе стороны: более поздняя строка `mutations`
        # или `review` с другим @sha отвергала верный отчёт, а на обратном порядке — прикрывала
        # устаревший. `latest_evidence` тут не годится: его умолчание (e2e/ci-local) пропускает `unit`.
        latest = sdd.latest_evidence(spec_dir, ("unit",), src)
        want = str((latest or {}).get("sha") or "").strip()
        if not got:
            return False, tr(
                "core.validate.check_condition.9",
                "{rel}: в отчёте нет поля sha — отчёт не привязан ни к какому прогону",
                rel=rel,
            )
        if not want:
            return False, (
                tr(
                    "core.validate.check_condition.10",
                    "{rel}: в journal нет строки прогона suite `unit` с @sha — sha отчёта не с чем сверить; получить: "
                    'sdd task evidence {name} "unit N/N"',
                    rel=rel,
                    name=spec_dir.name,
                )
            )
        if not _sha_matches(got, want):
            return False, (
                tr(
                    "core.validate.check_condition.11",
                    "{rel}: отчёт не сходится со строкой прогона — sha отчёта {got!r}, @sha строки прогона unit {want!r} "
                    "(сверка требует не менее {value4} шестнадцатеричных знаков с обеих сторон)",
                    rel=rel,
                    got=got,
                    want=want,
                    value4=_SHA_MIN_LEN,
                )
            )
        key = f"{path}::{name}"
        status = tests.get(key)
        if status is None:
            return False, (
                tr(
                    "core.validate.check_condition.12",
                    "{rel}: теста {name} в отчёте нет (ключ {key}) — условие названо, а тест не прогонялся",
                    rel=rel,
                    name=name,
                    key=key,
                )
            )
        if status != "passed":
            # Статус приходит из файла, который правят руками: в ответ он идёт усечённым, иначе одна
            # длинная строка в отчёте зашумила бы вывод dod, gates и CI.
            shown = str(status)
            return False, (
                tr(
                    "core.validate.check_condition.13",
                    "{rel}: тест {name} — {value3}, а не passed",
                    rel=rel,
                    name=name,
                    value3=shown[:60] + "…" if len(shown) > 60 else shown,
                )
            )
        return True, tr("core.validate.check_condition.14", "{name}: passed (отчёт @{got})", name=name, got=got)
    if ctype in ("file", "grep", "absent"):
        rel, _, pattern = arg.partition(":") if ctype != "file" else (arg, "", "")
        rel = rel.strip()
        if not src.exists(rel):
            return False, tr("core.validate.check_condition.15", "путь не найден: {rel}", rel=rel)
        if ctype == "file":
            return True, tr("core.validate.check_condition.16", "файл есть: {rel}", rel=rel)
        if not pattern:
            return False, tr(
                "core.validate.check_condition.17", "условие {ctype} без регулярного выражения", ctype=ctype
            )
        try:
            rx = re.compile(pattern, re.M)  # построчно: ^/$ — границы строки
            text = src.read(rel) or ""
        except Exception as exc:
            return False, f"{type(exc).__name__}: {exc}"
        found = rx.search(text) is not None
        if ctype == "grep" and found and JOURNAL_PATH_RE.search(rel):
            # Совпадение ХОТЯ БЫ одно и ВСЕ — в строках `remark` → условие стережёт текст замечания. Ноль
            # совпадений сюда не доходит («все в remark» пусто-истинно при нуле).
            kinds = [_journal_kind_at(text, m.start()) for m in rx.finditer(text)]
            if all(k == "remark" for k in kinds):
                if _issue is not None:
                    _issue["reason"] = "remark_guard"
                return False, (
                    tr(
                        "core.validate.check_condition.18",
                        "условие стережёт текст замечания, не замер: все совпадения /{pattern}/ в {rel} ({len}) — в "
                        "строках remark; условие по журналу должно совпадать в строке замера (evidence, note, mutation), "
                        "а не в тексте или причине замечания",
                        pattern=pattern,
                        rel=rel,
                        len=len(kinds),
                    )
                )
        if ctype == "grep":
            return found, (
                tr("core.validate.check_condition.19", "совпадение найдено в {rel}", rel=rel)
                if found
                else tr(
                    "core.validate.check_condition.20", "нет совпадений с /{pattern}/ в {rel}", pattern=pattern, rel=rel
                )
            )
        return not found, (
            tr("core.validate.check_condition.21", "совпадений нет в {rel}", rel=rel)
            if not found
            else tr(
                "core.validate.check_condition.22",
                "найдено запрещённое совпадение /{pattern}/ в {rel}",
                pattern=pattern,
                rel=rel,
            )
        )
    if _issue is not None:
        _issue["reason"] = "unknown"
    return False, tr(
        "core.validate.check_condition.23",
        "неизвестный тип условия '{ctype}' (допустимы: {value2})",
        ctype=ctype,
        value2=", ".join(DOD_CHECK_TYPES),
    )


def dod_items(
    spec_dir, src: sdd.DocSource | None = None, memo: dict | None = None, *, _internal: bool = False
) -> list[dict]:
    """Пункты DoD с состоянием: `ok` — условие выполнено, `failed` — не
    выполнено, `manual` — условия нет (отметка автора, машиной не проверяется). `checked` остаётся
    отдельным полем: отметка и проверка — разные вопросы, и именно поэтому отмеченный пункт с
    невыполненным условием обязан ронять приёмку."""
    out = []
    unit_freshness = None
    for item in sdd.parse_dod(spec_dir, src):
        cond = item.get("condition")
        if not cond:
            out.append({**item, "state": "manual", "detail": ""})
            continue
        # Причина отказа нужна только валидатору. Она не зависит от языка detail и не входит в dod --json.
        item = item.copy()
        ok, detail = check_condition(cond, spec_dir, src, memo, _issue=item if _internal else None)
        # Само условие passed читает только отчёт и журнал. Историю кода сверяем один раз
        # для всех названных тестов и только после успешной проверки данных отчёта.
        if ok and cond.get("type") == "passed":
            if unit_freshness is None:
                done = _spec_is_done(spec_dir, src or sdd.WORKTREE)
                unit_freshness = freshness_once(memo, spec_dir, ("unit",), src, historical=done)
            if unit_freshness["kind"] in HISTORY_KINDS:
                ok, detail = False, unit_freshness["message"]
        out.append({**item, "state": "ok" if ok else "failed", "detail": detail})
    return out


def dod_problems(spec_dir, src: sdd.DocSource | None = None, memo: dict | None = None) -> dict[str, list[str]]:
    """Проблемы приёмки спеки: `{"unchecked": [текст пункта, ...]}`.
    Ключи: `unchecked` — пункт не отмечен; `failed` — условие пункта не выполнено (в том числе
    у отмеченного: галочка не заменяет проверку); `unknown` — тип условия вне закрытого набора,
    тихо пропустить его нельзя, иначе опечатка в `<!-- check: … -->` выглядела бы как
    выполненное требование; `empty_section` — заголовок DONE есть, а
    разобранных пунктов ноль: это не «правила нет», а «правило есть, но не прочитано».
    """
    return _dod_problems(spec_dir, src, dod_items(spec_dir, src, memo, _internal=True))


def _dod_problems(spec_dir, src, items: list[dict]) -> dict[str, list[str]]:
    unknown = [i for i in items if i["state"] == "failed" and i.get("reason") == "unknown"]
    empty = (not items) and sdd.dod_section(spec_dir, src)  # заголовок есть, ни один пункт не разобран
    return {
        "unchecked": [i["text"] for i in items if not i["checked"]],
        "failed": [f"{i['text']} — {i['detail']}" for i in items if i["state"] == "failed" and i not in unknown]
        + _orphan_messages(spec_dir, src),
        "unknown": [f"{i['text']} — {i['detail']}" for i in unknown],
        "remark_guard": [
            f"{i['text']} — {i['detail']}"
            for i in items
            if i["state"] == "failed" and i.get("reason") == "remark_guard"
        ],
        "empty_section": (
            [
                tr(
                    "core.validate._dod_problems.1",
                    "секция DONE есть, но ни один пункт не разобран — критерии записываются как `- [ ] …`",
                )
            ]
            if empty
            else []
        ),
    }


def _orphan_messages(spec_dir: Path, src: sdd.DocSource | None) -> list[str]:
    return [
        tr(
            "core.validate._orphan_messages.1",
            "{rel}: строка {line} — условие DoD на строке ПРОДОЛЖЕНИЯ пункта ({text}): разбор читает только первую "
            "строку пункта, поэтому условие не читается и пункт идёт как `manual` — перенесите условие на первую строку "
            "пункта",
            rel=rel(sdd.main_doc(spec_dir)),
            line=f["line"],
            text=f["text"],
        )
        for f in sdd.dod_orphan_conditions(spec_dir, src)
    ]


def check_dod_orphan_conditions(r: Report, *, only: frozenset[str] | None = None) -> None:
    """Условие DoD на строке ПРОДОЛЖЕНИЯ пункта — ошибка, а не тишина.
    Отказ называет файл и номер строки УСЛОВИЯ (не
    пункта), чем это кончается — разбор условия не читает, и пункт идёт как `manual`, — и чем
    лечится: перенести условие на первую строку пункта. Без этого отмеченный пункт с немым условием
    выглядит проверенным, а проверки не было ни разу. Перечислитель один —
    `common.dod_orphan_conditions`, тот же, что знает границы пунктов у разбора."""
    for d in judged_specs(only):
        for message in _orphan_messages(d, None):
            r.err(message)


def summary_group(memo: dict | None, spec_id: str, why: str) -> str | None:
    """В какую группу сводной строки идёт done-спека — по метке, которую ставит `check_acceptance_record`.

    `history` — гейт из истории проекта, его приёмку не перепроверяют, и строка называет границу проекта. `None`
    — спеку в сводку не брать: её приёмку судили, и об этом уже НАПЕЧАТАНО — отказ приёмки или строка об обходе
    трейлером по этой причине (`why`); сводка, повторив спеку, противоречила бы им. Судили, но ничего не
    напечатали, — спека остаётся в сводке, иначе она пропала бы из вывода целиком. Метки нет (режим approvals,
    запись гейта не найдена, вызов без памяти прогона) и этот последний случай — `plain`: строка без утверждения о
    том, когда спеку принимали."""
    mark = ((memo or {}).get("acceptance_marks") or {}).get(spec_id)
    if mark and mark["class"] == "history":
        return "history"
    if mark and mark["class"] == "judged" and (mark.get("refused") or why in mark.get("bypass", ())):
        return None
    return "plain"


def legacy_boundary_reason(memo: dict | None) -> str:
    """Почему приёмку из истории не перепроверяют — граница ПРОЕКТА, ключом и значением его `sdd.toml`. Значения
    нет в этом клоне — достижимость гейта из границы не посчитана, и утверждать «до перехода» не на чем."""
    boundary = (memo or {}).get("legacy_boundary") or {}
    value = (boundary.get("value") or "")[:7]
    if boundary.get("state") == "missing":
        return tr(
            "core.validate.legacy_boundary_reason.1",
            "приёмка не перепроверена: {LEGACY_UNTIL_KEY} = {value} нет в истории этого клона",
            LEGACY_UNTIL_KEY=sdd.LEGACY_UNTIL_KEY,
            value=value,
        )
    return tr(
        "core.validate.legacy_boundary_reason.2",
        "приняты до перехода проекта на режим mr ({LEGACY_UNTIL_KEY} = {value})",
        LEGACY_UNTIL_KEY=sdd.LEGACY_UNTIL_KEY,
        value=value,
    )


def summary_groups() -> dict[str, list[str]]:
    """Сводная строка — по группе на класс (`summary_group`); место печати при этом одно."""
    return {"history": [], "plain": []}


def shown_names(names: list[str]) -> str:
    return ", ".join(names[:6]) + (
        tr("core.validate.shown_names.1", " и ещё {value1}", value1=len(names) - 6) if len(names) > 6 else ""
    )


def _done_text_base(since: str, docs: set[Path]) -> dict[Path, str]:
    """Только документы с расхождением. Список имён отличает новый документ от ошибки чтения."""
    from .hooks import git

    if since == "start":
        return {}
    if not isinstance(since, str) or not sdd.FULL_SHA_RE.fullmatch(since):
        raise ValueError(tr("core.validate._done_text_base.1", "ожидается полный SHA коммита, start или off"))
    root = str(sdd.REPO)
    since = since.lower()
    if git("merge-base", since, "HEAD", cwd=root).strip() != since:
        raise ValueError(
            tr("core.validate._done_text_base.2", "{since} не является SHA коммита-предка HEAD", since=since)
        )
    if not docs:
        return {}
    names = set(
        git(
            "ls-tree", "-r", "-z", "--name-only", since, "--", sdd.sdd_prefix() + "specs", cwd=root, errors="strict"
        ).split("\0")
    )
    paths = {d: sdd.rel_to_repo(d) for d in docs}
    keys = {d: f"{since}:{path}" for d, path in paths.items() if path in names}
    blobs = cat_file_batch(list(keys.values()), root) if keys else {}
    for d, key in keys.items():
        if blobs.get(key) is None:
            raise ValueError(tr("core.validate._done_text_base.3", "не удалось прочесть {rel} в снимке", rel=rel(d)))
    # Рабочий документ читается как utf-8-sig. Убираем ровно одну сигнатуру и в снимке.
    return {d: git_gate_text(blobs[key]) for d, key in keys.items()}


def _done_text_drift(r: Report, failed: list[tuple[Path, int, dict, str]]) -> None:
    """Сопоставить результаты после сбора всех преемников, не перечитывая файлы условий."""
    from .hooks import GitError, GitMissing

    docs = {doc for doc, *_ in failed}
    try:
        base = _done_text_base(r.done_text_since, docs)
    except (GitError, GitMissing, OSError, ValueError, subprocess.TimeoutExpired) as exc:
        r.warn(
            tr(
                "core.validate._done_text_drift.1",
                "[gates] done_text_since: проверка расхождений неполна ({exc}). Проверьте SHA, доступность истории и "
                "достижимость базы из HEAD.",
                exc=exc,
            )
        )
        return
    if not failed:
        return

    accepted = r.done_text or {}
    successors: dict[str, list[str]] = {}
    for doc, text in accepted.items():
        if "replaces_done" not in text:
            continue
        header = sdd.front_matter_lines(text) or []
        if sum(line.partition(":")[0].strip() == "replaces_done" for line in header) != 1:
            continue
        raw = (sdd.parse_front_matter(text) or {}).get("replaces_done", "")
        if not re.fullmatch(r"\[[^\[\]]*\]", raw) or any(not item.strip() for item in raw[1:-1].split(",")):
            continue
        for link in sdd.list_tokens(raw):
            successors.setdefault(link, []).append(doc.parent.name)

    versions = {
        doc: hash_as_of_text(accepted[doc], "done", marks=False)
        for doc in docs
        if doc not in base or sdd.norm(base[doc]) != sdd.norm(accepted[doc])
    }
    for doc, pos, cond, detail in failed:
        if doc not in versions:
            continue
        source = doc.parent.name
        link = f"{source}@{versions[doc]}/{pos}"
        claimants = successors.get(link, [])
        if len(claimants) == 1 and claimants[0] != source:
            r.info.append(
                tr(
                    "core.validate._done_text_drift.2",
                    "{link} — условие заменено в {value2}",
                    link=link,
                    value2=claimants[0],
                )
            )
        else:
            r.warn(
                tr(
                    "core.validate._done_text_drift.3",
                    "{link} — расхождение после приёмки: {type}:{arg} — {detail}",
                    link=link,
                    type=cond["type"],
                    arg=cond["arg"],
                    detail=detail,
                )
            )


def check_dod(r: Report, memo: dict | None = None, *, only: frozenset[str] | None = None) -> None:
    """`done`-спеки с неотмеченными пунктами DONE — сводной строкой, а не строкой на спеку: прошлое остаётся
    видимым, но не шумит. Не ошибка: документ под записью gate4 неизменяем, отметить пункты задним числом нельзя,
    и убрать спеку из списка можно только повторной приёмкой, не правкой файла. Какие спеки идут в строку и что
    она о них утверждает, решает класс приёмки (`summary_groups`); место печати при этом одно."""
    groups = summary_groups()
    failed = []
    for d in judged_specs(only):
        items = dod_items(d, None, memo, _internal=True)
        problems = _dod_problems(d, None, items)
        # Ошибка у ЛЮБОЙ спеки, не только done: опечатка в типе условия или suite — молча пропущенное условие
        # выглядело бы как выполненное; grep-условие по журналу, стерегущее текст замечания, — тоже.
        # Одно место печати, а не два: обе находки — ошибки одной проверки.
        for bad in problems["unknown"] + problems["remark_guard"]:
            r.err(f"specs/{d.name}: {bad}")
        doc = sdd.main_doc(d)
        if (sdd.file_front_matter(doc) or {}).get("status") != "done":
            continue
        if r.done_text is not None and doc in r.done_text:
            for pos, item in enumerate(items, 1):
                cond = item["condition"] or {}
                if item["checked"] and item["state"] == "failed" and cond.get("type") in ("file", "grep", "absent"):
                    failed.append((doc, pos, cond, item["detail"]))
        group = summary_group(memo, d.name, "no-dod")
        if group is None:
            continue
        stale = groups[group]
        n = len(problems["unchecked"])
        if n:
            stale.append(f"{d.name} ({n})")
        if problems["empty_section"]:
            stale.append(tr("core.validate.check_dod.1", "{name} (секция есть, пункты не разобраны)", name=d.name))
    if r.done_text is not None and only is None:
        _done_text_drift(r, failed)
    tails = {
        "history": tr(
            "core.validate.check_dod.2",
            "{legacy_boundary_reason}; документ под записью gate4 неизменяем, снимается только повторной приёмкой",
            legacy_boundary_reason=legacy_boundary_reason(memo),
        ),
        "plain": tr(
            "core.validate.check_dod.3",
            "отметить задним числом нельзя: документ под записью gate4 неизменяем, снимается только повторной приёмкой",
        ),
    }
    for cls, stale in groups.items():
        if stale:
            r.warn(
                tr(
                    "core.validate.check_dod.4",
                    "done-спек с неотмеченными пунктами DONE: {len} ({shown_names}) — {value3}",
                    len=len(stale),
                    shown_names=shown_names(stale),
                    value3=tails[cls],
                )
            )


def check_evidence_sha(r: Report, memo: dict | None = None, *, only: frozenset[str] | None = None) -> None:
    """Прогон обязан быть с тем деревом, что лежит в истории — тот же
    ответчик, что у приёмки gate4 (`evidence_freshness`). Suites — названные условиями
    DONE спеки; условий нет — suite позднейшей строки с `@sha`. «Старше кода» у `done`-спеки — ОШИБКА (принятая
    спека с прогоном, не видевшим свой код, — дефект приёмки, а не история), у остальных — предупреждение; коммит не в
    истории — предупреждение (копия e2e, неслитые ветки); строка без `@sha` и спека без кодового коммита молчат — записи
    до правила остаются валидными, историю не переписываем."""
    from . import hooks
    from .approve import evidence_required
    from .taskcmd import _rc

    try:
        hooks.git("rev-parse", "--verify", "HEAD", cwd=_rc())
    except Exception:
        return  # нет git или истории (свежий init) — сверять не с чем
    for d in judged_specs(only):
        rows = [e for e in sdd.evidence_lines(d) if e.get("sha")]
        if not rows:
            continue
        suites = tuple(evidence_required(d.name)) or (max(rows, key=lambda e: (e["date"], e["ts"]))["suite"],)
        try:
            # тот же обход включает принятые спеки: правило момента приёмки
            res = freshness_once(memo, d, suites, historical=True)
        except Exception:
            continue
        if res["kind"] == "stale":
            status = (sdd.file_front_matter(sdd.main_doc(d)) or {}).get("status")
            (r.err if status == "done" else r.warn)(res["message"])
        elif res["kind"] == "not_in_history":
            r.warn(res["message"])


def check_skills(r: Report, *, pop: Population | None = None) -> None:
    """`skills:` профиля — не мёртвое поле: каждое имя обязано разрешаться в файл
    каталога, а навык — объявлять применимость к этому классу. Файл, на который не ссылается ни один профиль,
    — предупреждение (осиротевший рецепт), не ошибка: навык может ждать своего класса.

    Под населением `pop` судятся только имена, чей файл навыка среди staged-путей: профили меняет только коммит,
    который судится полным validate, и ошибка имени с нетронутым файлом — та же, что в HEAD."""
    touched = (
        None
        if pop is None
        else {same_path(sdd.ROOT / k) for k in staged_keys(pop) if k.startswith(f"{rel(sdd.SKILLS_DIR)}/")}
    )
    if touched is not None and not touched:
        return
    referenced: set[str] = set()
    for cls in sorted(sdd.TYPE_TO_CLASS.values()):
        path = sdd.profile_path(cls)
        if not sdd.exists(path):
            continue
        for name in sdd.list_tokens((sdd.file_front_matter(path) or {}).get("skills")):
            referenced.add(name)
            if touched is not None and same_path(sdd.skill_path(name)) not in touched:
                continue
            fm = sdd.skill_front_matter(name)
            if fm is None:
                r.err(
                    tr(
                        "core.validate.check_skills.1",
                        "профиль {cls}: навык '{name}' не найден: {rel}",
                        cls=cls,
                        name=name,
                        rel=rel(sdd.skill_path(name)),
                    )
                )
                continue
            if fm.get("name") != name:
                r.err(
                    tr(
                        "core.validate.check_skills.2",
                        "{rel}: поле name '{value2}' не совпадает с именем файла '{name}'",
                        rel=rel(sdd.skill_path(name)),
                        value2=fm.get("name"),
                        name=name,
                    )
                )
            applies = sdd.list_tokens(fm.get("applies_to"))
            if applies and "all" not in applies and cls not in applies:
                r.err(
                    tr(
                        "core.validate.check_skills.3",
                        "профиль {cls}: навык '{name}' объявлен для {value3} — класс {cls} в applies_to не назван",
                        cls=cls,
                        name=name,
                        value3=", ".join(applies),
                    )
                )
            if fm.get("status") == "deprecated":
                r.warn(
                    tr(
                        "core.validate.check_skills.4",
                        "профиль {cls}: ссылается на устаревший навык '{name}' ({rel})",
                        cls=cls,
                        name=name,
                        rel=rel(sdd.skill_path(name)),
                    )
                )
    orphans = [n for n in sdd.skill_names() if n not in referenced]
    if orphans:
        r.warn(
            tr(
                "core.validate.check_skills.5",
                "навыки без ссылок из профилей: {len} ({value2}) — каталог рецептов не связан с классами задач",
                len=len(orphans),
                value2=", ".join(orphans[:6]),
            )
        )


def check_done_evidence(r: Report, memo: dict | None = None) -> None:
    """`done`-спеки, чей DONE называет условие `evidence:<suite>` (требуемость — из данных документа, не из профиля
    класса), без единой записи прогона названного suite — сводной строкой, а не строкой на спеку: постоянные
    предупреждения о закрытом прошлом обесценили бы вывод. Классы приёмки — те же, что у сводной строки о DONE
    (`summary_groups`)."""
    from .approve import evidence_required

    groups = summary_groups()
    for d in sdd.spec_dirs():
        if (sdd.file_front_matter(sdd.main_doc(d)) or {}).get("status") != "done":
            continue
        group = summary_group(memo, d.name, "no-evidence")
        if group is None:
            continue
        suites = evidence_required(d.name)
        if suites and any(sdd.latest_evidence(d, (s,)) is None for s in suites):
            groups[group].append(d.name)
    tails = {
        "history": tr(
            "core.validate.check_done_evidence.1",
            "{legacy_boundary_reason}; запись о прогоне задним числом не дописывается",
            legacy_boundary_reason=legacy_boundary_reason(memo),
        ),
        "plain": tr(
            "core.validate.check_done_evidence.2",
            "запись о прогоне задним числом не дописывается (sdd task evidence не переписывает историю)",
        ),
    }
    for cls, missing in groups.items():
        if missing:
            r.warn(
                tr(
                    "core.validate.check_done_evidence.3",
                    "done-спек без записи о прогоне названного в DONE suite в journal.md: {len} ({shown_names}) — "
                    "{value3}",
                    len=len(missing),
                    shown_names=shown_names(missing),
                    value3=tails[cls],
                )
            )


@dataclass(frozen=True)
class Population:
    """Население pre-commit — то, что коммит меняет.

    `changes` — пары (статус, путь) вывода `git diff --cached --name-status --no-renames`, путь от корня git:
    удаление и переименование видны обоими путями. `prefix` — путь SDD-корня от корня git с косой чертой на
    конце (`SDD/`, `proj/SDD/`; пусто, если SDD-корень и есть корень git). `docs` — ключи (`rel`) staged-документов
    `*.md` под SDD-корнем, которые есть в индексе. `specs` — ключи `specs/<имя>` каталогов спек, где есть
    staged-путь, в том числе удалённый. Значение строится на прогон и передаётся аргументом."""

    changes: tuple[tuple[str, str], ...] = ()
    prefix: str = ""
    docs: frozenset[str] = frozenset()
    specs: frozenset[str] = frozenset()

    @classmethod
    def of(cls, changes, prefix: str) -> Population:
        """Из пар (статус, путь от корня git) и пути SDD-корня от корня git. Префикс передаётся явно:
        `sdd.sdd_prefix()` отвечает от корня репозитория проекта, а пути вывода git идут от корня git, и у
        проекта в подкаталоге они расходятся."""
        specs_dir = rel(sdd.SPECS_DIR)
        # Путь — как его напечатал git: пробел в начале или в конце имени файла — часть имени.
        pairs = tuple((status.strip()[:1], path) for status, path in changes if path)
        docs: set[str] = set()
        specs: set[str] = set()
        for status, path in pairs:
            if not path.startswith(prefix):
                continue
            key = path[len(prefix) :]
            parts = key.split("/")
            if key.startswith(f"{specs_dir}/") and len(parts) > len(specs_dir.split("/")) + 1:
                specs.add("/".join(parts[: len(specs_dir.split("/")) + 1]))
            if status != "D" and (sdd.ROOT / key).match("*.md"):
                docs.add(key)
        return cls(pairs, prefix, frozenset(docs), frozenset(specs))


def narrowed(check, only: frozenset[str] | None, *, pop: Population | None = None):
    """Проверка строки L1, суженная до населения `only`; None — та же проверка без сужения. `pop` — само население
    для проверок, у которых есть и строка L4 или L5: они судят ещё то, что коммит отнимает у документов вне `only`."""
    if only is None:
        return check
    return functools.partial(check, only=only) if pop is None else functools.partial(check, only=only, pop=pop)


def unless_narrowed(check, pop: Population | None):
    """Проверка, которая под населением pre-commit не запускается: она только предупреждает (строка W1) или её вход —
    триггер полного validate. Население, которое строит хук, триггера не несёт, а без правки входа такой проверке
    нечего вносить."""
    return check if pop is None else (lambda r: None)


def staged_keys(pop: Population, deleted: bool = False) -> set[str]:
    """Ключи (`rel`) staged-путей под SDD-корнем — любого статуса или только удалённых."""
    return {p[len(pop.prefix) :] for s, p in pop.changes if p.startswith(pop.prefix) and (not deleted or s == "D")}


def same_path(path) -> str:
    """Путь в форме сравнения: без `..` и `.`, в регистре файловой системы."""
    return os.path.normcase(os.path.normpath(str(path)))


def removed_paths(pop: Population) -> frozenset[str] | None:
    """Пути, которых коммит лишает дерево, в форме `same_path`: удалённые staged-пути (старые пути переименований
    тоже) и каталоги над ними, которых больше нет. Путь, который ещё лежит на диске, не лишён. None — коммит удаляет,
    а отношение корней не выведено (`project_prefix`): обратные ссылки тогда судятся у всех документов."""
    if not any(status == "D" for status, _ in pop.changes):
        return frozenset()
    repo = project_prefix(pop)
    if repo is None:
        return None
    top = sdd.REPO
    for _ in range(repo.count("/")):
        top = top.parent
    out: set[str] = set()
    for status, p in pop.changes:
        if status != "D":
            continue
        path = top / p
        while path != top and not sdd.exists(path) and same_path(path) not in out:
            out.add(same_path(path))
            path = path.parent
    return frozenset(out)


def leading_front_matter(path: Path) -> dict | None:
    """Тот же ответ, что `file_front_matter`, по первым строкам: строки читаются до закрывающей `---` (или до конца,
    если её нет) и разбираются тем же `parse_front_matter`."""
    if not sdd.exists(path):
        return None
    lines: list[str] = []
    with sdd.open_text(path, encoding="utf-8-sig", errors="replace", newline="") as f:
        for line in f:
            lines.append(line)
            if (len(lines) == 1 and line.lstrip("\ufeff").strip() != "---") or (
                len(lines) > 1 and line.strip() == "---"
            ):
                break
    return sdd.parse_front_matter("".join(lines))


def repeats(front: dict[str, dict]) -> set[tuple[str, str, str]]:
    """Повторы `seq` и `uid` по правилу `check_spec_dirs`: (поле, спека, держатель значения до неё); спеки — в
    порядке каталогов."""
    out: set[tuple[str, str, str]] = set()
    seen: dict[str, dict[str, str]] = {"seq": {}, "uid": {}}
    for name in sorted(front, key=lambda n: sdd.SPECS_DIR / n):
        for field in ("seq", "uid"):
            value = (front[name].get(field) or "").strip()
            if value:
                if value in seen[field]:
                    out.add((field, name, seen[field][value]))
                seen[field][value] = name
    return out


def uniqueness_scope(pop: Population) -> tuple[dict[str, dict], frozenset]:
    """(front matter спек по первым строкам, повторы HEAD) для единственности `seq` и `uid` под населением.

    Коммит без staged-пути в спеках повторов не меняет и спек не трогает: front matter не читается. Без staged
    главного документа — добавленного, правленого, удалённого — повторы HEAD те же, что у дерева индекса. Иначе они
    собираются заново из front matter HEAD этих документов одним `cat-file --batch`, и только если повтор есть у
    спеки вне коммита: повтор спеки коммита печатается и так. HEAD не прочитан — повторов HEAD нет, судится шире."""
    if not pop.specs:
        return {}, frozenset()
    front = {d.name: leading_front_matter(sdd.main_doc(d)) or {} for d in sdd.spec_dirs() if sdd.parse_spec_id(d.name)}
    found = repeats(front)
    specs_dir = rel(sdd.SPECS_DIR)
    mains: dict[str, str] = {}
    for key in staged_keys(pop):
        spec, file = posixpath.split(key)
        name = posixpath.basename(spec)
        if (
            posixpath.dirname(spec) == specs_dir
            and sdd.parse_spec_id(name)
            and file == sdd.main_doc(sdd.SPECS_DIR / name).name
        ):
            mains[name] = key
    if not mains:
        return front, frozenset(found)
    if all(f"{specs_dir}/{name}" in pop.specs for _, name, _ in found):
        return front, frozenset()
    specs = {name: f"HEAD:{pop.prefix}{key}" for name, key in mains.items()}
    blobs = cat_file_batch(sorted(specs.values()), str(sdd.REPO))
    if any(s not in blobs for s in specs.values()):
        return front, frozenset()
    head = {name: fm for name, fm in front.items() if name not in mains}
    head.update({name: sdd.parse_front_matter(blobs[s]) or {} for name, s in specs.items() if blobs[s] is not None})
    return front, frozenset(repeats(head))


def core_ids_of(text: str | None) -> frozenset[str] | None:
    """Ключи `core_id_status` для текста ядра: ID в строках, которые `table_rows` прочитал без отказа; None — ядра
    нет."""
    if text is None:
        return None
    text = sdd.norm(text[1:] if text.startswith("\ufeff") else text)
    refused = {p.line for p in sdd.table_rows(text)[1]}
    return frozenset(
        i
        for n, line in enumerate(text.split("\n"), 1)
        if n not in refused
        for i in sdd.CORE_ID_IN_TEXT_RE.findall(line)
    )


def core_verdict(token: str, ids) -> str:
    """Что `check_origin` скажет об ID ядра `token` при ID ядра `ids`: ядра нет, ID нет или ID есть."""
    return "no-core" if ids is None else "ok" if token in ids else "absent"


def origin_losses(pop: Population, core_ids):
    """Предикат «токен origin спеки вне коммита мог сломаться этим коммитом» или None: коммит не удаляет путей и не
    трогает ядро. ID ядра — если его вердикт сейчас плохой и в HEAD другой; путь — если коммит его удалил. HEAD ядра —
    один `cat-file`, и только когда есть ID, плохой сейчас; не прочитан — ID судится. Вердикт — есть ID или нет:
    ID, ставший `deprecated`, у спек вне коммита даёт лишь предупреждение, а коммит предупреждение не отказывает."""
    gone = removed_paths(pop)
    if gone is None:
        return lambda token: True
    core_key = rel(sdd.PRD_CORE)
    core_staged = core_key in staged_keys(pop)
    if not gone and not core_staged:
        return None
    now = core_ids if sdd.exists(sdd.PRD_CORE) else None
    head: list[tuple[bool, frozenset[str] | None]] = []

    def lost(token: str) -> bool:
        if sdd.CORE_ID_RE.match(token):
            verdict = core_verdict(token, now)
            if not core_staged or verdict == "ok":
                return False
            if not head:
                spec = f"HEAD:{pop.prefix}{core_key}"
                blobs = cat_file_batch([spec], str(sdd.REPO))
                head.append((spec in blobs, core_ids_of(blobs.get(spec))))
            read, ids = head[0]
            return not read or verdict != core_verdict(token, ids)
        if token.startswith("incident:") or "/" not in token:
            return False
        return same_path(sdd.ROOT / token) in gone

    return lost


def reached_indexes(pop: Population) -> list[tuple]:
    """(путь, None, метка, документы строк, документы до коммита | None) индексов, которые задевает коммит. None
    вместо документов до коммита — индекс staged и судится целиком; иначе коммит удалил документ, у которого могла
    быть строка, и до коммита документом был и он."""
    keys = staged_keys(pop)
    gone_specs = {posixpath.basename(s) for s in pop.specs if not sdd.is_dir(sdd.ROOT / s)} - {"templates"}
    adr = rel(sdd.ADR_DIR)
    gone_adr = {
        posixpath.basename(k)
        for k in staged_keys(pop, deleted=True)
        if posixpath.dirname(k) == adr and (sdd.ROOT / k).match("*.md") and not sdd.exists(sdd.ROOT / k)
    }
    gone_adr -= {"INDEX.md", "TEMPLATE.md"}
    out = []
    for path, label, gone, names in (
        (sdd.specs_index(), "specs/INDEX.md", gone_specs, lambda: {d.name for d in sdd.spec_dirs()}),
        (sdd.adr_index(), "adr/INDEX.md", gone_adr, lambda: {p.name for p in sdd.adr_files()}),
    ):
        staged = rel(path) in keys
        if staged or gone:
            known = names()
            out.append((path, None, label, known, None if staged else known | gone))
    return out


# Перечень pre-commit: (проверка, ветка кода, чьё население) → строка контракта. L — pre-commit отклоняет сам; C —
# вправе оставить CI; W1 — только предупреждает, под населением pre-commit не запускается. Разбор графа (ingest) не
# вызов `run`, а шаг хука — его население стоит в строках L4 и L5. Полноту держит тест обходом исходника: у каждой
# проверки `run` и каждой `def check_*` — ключ.
PRECOMMIT_SCOPE: dict[tuple[str, str, str], str] = {
    # L1 — staged-документы и спеки со staged-путём
    ("check_spec_dirs", "имя каталога и обязательные файлы", "спеки со staged-путём"): "L1",
    ("check_conflict_markers", "*", "staged-документы"): "L1",
    ("check_front_matter", "*", "спеки со staged-путём"): "L1",
    ("check_front_matter_duplicates", "*", "staged-документы"): "L1",
    ("check_placeholders", "*", "staged-документы и спеки со staged-путём"): "L1",
    ("check_links", "исходящие ссылки", "staged-документы"): "L1",
    ("check_requirement_home", "*", "спеки со staged-путём"): "L1",
    ("check_origin", "исходящий origin", "спеки со staged-путём"): "L1",
    ("check_resources", "resources плана", "спеки со staged-путём"): "L1",
    ("check_tasks", "*", "спеки со staged-путём"): "L1",
    ("check_adr_refs", "исходящие ссылки плана", "спеки со staged-путём"): "L1",
    ("check_table_rows", "*", "staged-документы и спеки со staged-путём"): "L1",
    ("check_done_specs", "*", "спеки со staged-путём"): "L1",
    ("check_dod", "*", "спеки со staged-путём"): "L1",
    ("check_dod_orphan_conditions", "*", "спеки со staged-путём"): "L1",
    ("check_approval_steps", "*", "спеки со staged-путём"): "L1",
    ("check_selfcheck", "*", "спеки со staged-путём"): "L1",
    ("check_evidence_sha", "строки @sha", "спеки со staged-путём"): "L1",
    ("check_acceptance_record", "приёмка done-спеки", "done-спеки со staged-путём"): "L1",
    # L2 — гейты staged-документов
    ("check_approvals", "режим mr", "staged гейтуемые документы"): "L2",
    ("check_approvals", "режим approvals", "staged гейтуемые документы и записи approvals/"): "L2",
    ("check_acceptance_record", "staged gate4", "staged гейтуемые документы"): "L2",
    ("check_adr_immutability", "*", "staged ADR"): "L2",
    # L3 — приёмка по рабочему дереву
    ("check_acceptance_record", "приёмка по рабочему дереву", "done-спеки, чья цель условия среди staged-путей"): "L3",
    # L4 — глобальные инварианты
    (
        "check_spec_dirs",
        "единственность seq",
        "спеки со staged-путём и повтор, который меняет добавленный, правленый или удалённый главный документ",
    ): "L4",
    (
        "check_spec_dirs",
        "единственность uid",
        "спеки со staged-путём и повтор, который меняет добавленный, правленый или удалённый главный документ",
    ): "L4",
    ("check_spec_dirs", "единственность слага", "новая или правленая front matter"): "L4",
    (
        "check_indexes",
        "строки без документа и дубли ключа",
        "staged INDEX.md, удалённый или переименованный каталог спеки или файл ADR",
    ): "L4",
    ("check_skills", "*", "навыки, чей файл staged"): "L4",
    ("template_drift_blocks", "*", "staged файлы процесса"): "L4",
    ("ingest", "битые ссылки графа", "ссылки из staged-документов и на узлы staged-путей"): "L4",
    # L5 — обратные ссылки
    ("check_links", "обратные ссылки", "референты удалённых и переименованных путей"): "L5",
    ("check_adr_refs", "обратные ссылки", "планы, ссылающиеся на удалённый или переименованный ADR"): "L5",
    ("check_origin", "обратные ссылки", "спеки, чей origin называет снятый ID ядра или удалённый файл"): "L5",
    ("ingest", "обратные ссылки графа", "ссылки документов вне коммита на узлы, которые коммит отнимает"): "L5",
    # L6 — среда клона
    ("check_approvals", "сбой git", "клон"): "L6",
    ("check_legacy_until", "граница не в клоне", "клон"): "L6",
    ("hook_refusal", "путь хуков", "клон"): "L6",
    ("check_hooks_path", "путь хуков вне pre-commit", "клон"): "L6",
    # L7 — смена правил судится полным validate
    ("check_resources", "реестр ресурсов", "все спеки"): "L7",
    ("check_registry_duplicates", "*", "реестр ресурсов"): "L7",
    ("check_profiles", "*", "профили и критерии DoD"): "L7",
    ("check_metrics_since", "*", "настройка проекта"): "L7",
    ("check_approvals", "режим гейтов и граница истории", "все done-спеки"): "L7",
    ("check_legacy_until", "граница истории", "все done-спеки"): "L7",
    # W1 — только предупреждения
    ("check_registry_migration", "*", "архитектура и реестр"): "W1",
    ("check_gated_doc_owners", "*", "гейтуемые документы"): "W1",
    ("check_gate_drift", "предупреждение о дрейфе", "кандидаты гейтов"): "W1",
    ("check_orphan_gate4", "*", "записи approvals/"): "W1",
    ("check_core_coverage", "*", "ядро и origin всех спек"): "W1",
    ("check_done_evidence", "*", "done-спеки"): "W1",
    ("check_hooks_exec_bit", "*", "индекс githooks/"): "W1",
    ("check_merge_driver", "*", "настройка клона"): "W1",
    ("check_indexes", "устаревший индекс", "INDEX.md"): "W1",
    # C — вправе оставить CI
    ("check_approvals", "приёмка done-спеки", "done-спеки без staged-пути, gate4 вне диапазона MR"): "C1",
    ("check_acceptance_record", "ревизия гейта", "done-спеки без staged-пути, gate4 вне диапазона MR"): "C1",
    ("*", "ошибка уже в HEAD", "объекты, которых коммит не трогает"): "C2",
    ("check_approvals", "расхождение гейта, влитое без конфликта", "гейтуемые документы вне коммита"): "C2",
    ("check_evidence_sha", "строки @sha", "спеки без staged-пути"): "C3",
}

# Состояние уровня модуля, переживающее прогон, — 'модуль.имя' → вид. Ответ validate и pre-commit зависит только от
# дерева, индекса, истории и настройки проекта: процесс, который отвечает не впервые, обязан ответить как свежий.
# `answer` — от состояния зависит ответ; тест сравнивает тёплый ответ с холодным, заселив и прочитав такое состояние.
# `warn_once` — множество уже напечатанных предупреждений: гасит повтор строки в процессе, а на пути ответа validate
# и pre-commit не читается. Полноту перечня держит тест обходом исходника validate, hooks, taskcmd и common.
STATE_THAT_OUTLIVES_A_RUN: dict[str, str] = {
    "validate._all_md_paths": "answer",
    "validate.post_cutover_commits": "answer",
    "common._DSN_WARNED": "warn_once",
    "common._GRAPH_WARNED": "warn_once",
    "taskcmd._GRAPH_REBUILD_WARNED": "warn_once",
}


def run(fix: bool = False, staged: bool = False, pop: Population | None = None) -> int:
    """staged=True — pre-commit: ADR сверяются по индексу (`git show :<path>`), а не по рабочей копии.
    `pop` — население pre-commit: проверки строки L1 судят его спеки и документы; проверки, которые только
    предупреждают (строка W1) или чей вход — триггер полного validate, не запускаются; проверки строк L4 и L5
    получают само население и судят ещё то, что коммит отнимает у документов вне него; остальные судят весь корпус.
    Население не несёт триггера полного validate: их решает хук (`hooks.commit_population`), и тот, кто строит
    население сам, триггер в него не кладёт. None — все проверки по всему корпусу."""
    sdd.setup_stdout()
    if not sdd.exists(sdd.ROOT / "AGENTS.md"):
        print(
            tr(
                "core.validate.run.1",
                "[ERROR] SDD-корень не найден (cwd={value1}); задайте SDD_ROOT",
                value1=Path.cwd(),
            )
        )
        return 1
    since = "off" if staged or pop is not None else sdd.config().get("gates", {}).get("done_text_since", "off")
    r = Report(since)
    # Память вердикта приёмки живёт РОВНО этот прогон и передаётся аргументом.
    # Трое читателей спрашивают одну и ту же свежесть: приёмка (`check_acceptance_record`),
    # `check_evidence_sha` и условия `evidence:` внутри пунктов DoD (`check_condition`); без общей памяти
    # одна и та же свежесть считалась бы повторно для каждого из них.
    # Носитель здесь, а не на модуле: модульная память отдавала бы ответ одного построения индекса гейтов
    # другому — два построения обязаны давать два вопроса. Память умирает с прогоном — отсюда же и пересчёт:
    # изменённое дерево при том же sha гейта считается заново.
    memo = acceptance_memo()
    _all_md_paths.cache_clear()  # память обхода живёт РОВНО этот прогон
    only = None if pop is None else pop.specs | pop.docs
    try:
        check_adr_immutability(r, staged)
        for check in (
            narrowed(check_conflict_markers, only),
            narrowed(check_spec_dirs, only, pop=pop),
            narrowed(check_front_matter, only),
            narrowed(check_placeholders, only),
            narrowed(check_origin, only, pop=pop),
            narrowed(functools.partial(check_evidence_sha, memo=memo), only),
            functools.partial(check_skills, pop=pop),
            narrowed(check_links, only, pop=pop),
            narrowed(check_requirement_home, only),
            narrowed(check_resources, only),
            narrowed(check_tasks, only),
            narrowed(check_adr_refs, only, pop=pop),
            unless_narrowed(check_profiles, pop),
            unless_narrowed(check_registry_duplicates, pop),
            narrowed(check_front_matter_duplicates, only),
            unless_narrowed(check_registry_migration, pop),
            narrowed(check_table_rows, only),
        ):
            check(r)
        check_indexes(r, fix, pop=pop)
        check_approvals(r, staged, memo, pop=pop)  # staged: сбой git в pre-commit — ошибка
        check_legacy_until(r, staged, memo, pop=pop)
        unless_narrowed(check_metrics_since, pop)(r)
        for check in (
            unless_narrowed(check_gated_doc_owners, pop),
            unless_narrowed(functools.partial(check_gate_drift, memo=memo), pop),
            unless_narrowed(check_orphan_gate4, pop),
            unless_narrowed(check_core_coverage, pop),
            narrowed(check_done_specs, only),
            unless_narrowed(functools.partial(check_done_evidence, memo=memo), pop),
            narrowed(functools.partial(check_dod, memo=memo), only),
            narrowed(check_dod_orphan_conditions, only),
            narrowed(check_approval_steps, only),
            narrowed(functools.partial(check_selfcheck, memo=memo), only),
            functools.partial(check_hooks_path, staged=staged),
            unless_narrowed(check_hooks_exec_bit, pop),
            unless_narrowed(check_merge_driver, pop),
        ):
            check(r)
    except subprocess.TimeoutExpired as exc:
        # git_history_state и hooks.git передают argv. Не печатаем команду или потоки процесса.
        if not isinstance(exc.cmd, (list, tuple)) or not exc.cmd or exc.cmd[0] != "git":
            raise
        r.err(tr("core.validate.run.2", "Git не ответил за {timeout:g} с. Проверка прервана.", timeout=exc.timeout))
    for msg in r.info:
        print(f"[info]  {msg}")
    for w in r.warnings:
        print(f"[warn]  {w}")
    for e in r.errors:
        print(f"[ERROR] {e}")
    if r.errors:
        if not staged:
            # `staged=True` — это вызов из pre-commit, и он пишет свою запись сам: иначе один отказ
            # дал бы ДВЕ строки следа и счёт отказов по следу стал бы неверным
            from . import tracelog

            tracelog.write("refusal", "validate", "validate-errors")
        print(
            tr(
                "core.validate.run.3",
                "\nНарушений: {len}. Предупреждений: {len_2}.",
                len=len(r.errors),
                len_2=len(r.warnings),
            )
        )
        return 1
    print(tr("core.validate.run.4", "OK. Проверки пройдены. Предупреждений: {len}.", len=len(r.warnings)))
    return 0


def register(sub) -> None:
    p = sub.add_parser(
        "validate", help=tr("core.validate.register.1", "проверки процесса; --fix перегенерирует индексы")
    )
    p.add_argument("--fix", action="store_true")
    p.set_defaults(func=lambda a: run(a.fix))
