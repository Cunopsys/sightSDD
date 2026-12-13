"""`sdd gates check|emit --base <ref> [--head <ref>]` — гейты в режиме `mr` по истории git.

check (только `[gates] mode = "mr"`): для каждого коммита диапазона, переводящего `status:` гейтового
документа в `approved`/`done`:
  - коммит меняет только строки `status:` (плюс индексы/журналы) — «гейт-коммит»;
  - автор коммита ≠ `owner` спеки (нет owner — автор первого коммита спеки);
  - в сообщении нет агентских трейлеров `Lease:`/`Session:`.
  Второй слой: итоговый `git diff base..head` по гейтовым документам — каждая смена статуса на
  `approved`/`done` обязана соответствовать корректному гейт-коммиту (иначе она пришла через merge-коммит,
  squash или конфликт-резолюшн → нарушение). Откат `approved → draft` разрешён любому.
  База обязана существовать и быть предком head (fail-closed), иначе exit 1.
emit (только `mr`; в режиме approvals события публикует `sdd approve`): `spec_status{status, by, source: ci,
  commit, doc}` в координацию для каждого документа со сменой статуса (holder `ci/<CI_PIPELINE_ID>`),
  последняя смена в диапазоне выигрывает. Best-effort.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from ..i18n import tr
from . import common as sdd
from .hooks import GitError, GitMissing, git, git_failure, git_top, range_base

GATE_STATUSES = ("approved", "done")
AGENT_TRAILER_RE = re.compile(r"^(lease|session):\s*\S", re.IGNORECASE | re.MULTILINE)
PREFIX = re.escape(sdd.sdd_prefix())  # `SDD/` или `` (раскладка с AGENTS.md в корне репозитория)
# Популяция гейтовых документов. Одна с `validate.gate_candidates()` — сверяет тест.
# Реестр `specs/resources.md` — свой гейт `registry`,
# и без него джоб `sdd-gates` не видел бы самый частый гейт репозитория.
# `AGENTS.md` — инструкции агенту, полноправный гейтуемый документ: без него
# `commit-msg` отклонял настоящий гейт-коммит («путь не является гейтуемым документом»), а `parse_status_changes`
# не собрал бы смену статуса, то есть и протащенный в обход гейт приёмке был бы невидим. Приставка обязательна:
# `{PREFIX}AGENTS.md` — документ процесса, корневой `AGENTS.md` репозитория — указатель на него и не гейтуется.
GATE_DOC_RE = re.compile(
    rf"^{PREFIX}(specs/[^/]+/(requirements|spec|plan)\.md|specs/(constitution|architecture|resources)\.md|prd/core\.md|AGENTS\.md)$"
)
SPEC_DOC_RE = re.compile(rf"^{PREFIX}specs/[^/]+/[^/]+\.md$")  # документ внутри каталога спеки
NEUTRAL_RE = re.compile(rf"^{PREFIX}(specs/INDEX\.md|adr/INDEX\.md|specs/[^/]+/journal\.md|approvals/.*)$")
# Обход приёмки — только явным трейлером гейт-коммита: он остаётся в истории и виден в выводе.
BYPASS_RE = re.compile(r"^Gate-Bypass:\s*(?P<why>\S+)\s*$", re.IGNORECASE | re.MULTILINE)
BYPASS_REASONS = ("no-evidence", "no-dod")
# Лестница статусов: `approved` — из `in-review`, `done` — из `approved`. Откаты свободны (rollback — не гейт).
STATUS_LADDER = {"approved": "in-review", "done": "approved"}


@dataclass
class Commit:
    sha: str
    author_name: str
    author_email: str
    message: str
    files: list[str] = field(default_factory=list)


@dataclass
class StatusChange:
    commit: Commit
    path: str
    old: str
    new: str
    only_status: bool  # дифф файла — только строка status:


def spec_id_of(path: str) -> str:
    """Цель события для гейтуемого документа: id спеки либо короткое имя документа проекта.

    ТОТАЛЬНА на множестве `GATE_DOC_RE` и только на нём. Позиционный разбор дал бы ДВА разных неверных
    поведения: на пути из одного сегмента (`{PREFIX}AGENTS.md`) он доходил бы до `parts[1]` — `IndexError`, из-за которого
    `emit` терял ВЕСЬ диапазон; а на пути без приставки резал бы четыре символа слепо и отвечал бы осмысленно
    на вид, но неверно (`docs/future.md` → `future`). Отказ сводит оба случая к одному и видимому:
    `emit` печатает его рядом с пропущенным путём.

    Страж против повторного расхождения популяции и разбора — тест «у каждого документа
    `validate.gated_doc_candidates()` есть цель»: расширение популяции без правки разбора иначе
    осталось бы незамеченным до первого гейта.
    """
    if not GATE_DOC_RE.match(path):
        raise ValueError(
            tr(
                "core.gates.spec_id_of.1",
                "цели события нет: {path} не является гейтуемым документом (население — GATE_DOC_RE, оно же "
                "validate.gated_doc_candidates())",
                path=path,
            )
        )
    parts = path[len(sdd.sdd_prefix()) :].split("/")  # specs/<id>/x.md | specs/<имя>.md | prd/core.md | AGENTS.md
    if parts[0] == "prd":
        return "prd"
    if len(parts) == 1:
        # Документ проекта в корне префикса. Имя строчное: словарь целей строчный весь (`prd`,
        # `constitution`, `registry`), и `agents` уже живёт в нём — `remark.project_doc` принимает это
        # слово, и цель `approve agents` названа им же.
        return parts[0].rsplit(".", 1)[0].lower()
    if len(parts) == 2:
        name = parts[1].rsplit(".", 1)[0]  # constitution | architecture | resources
        return (
            "registry" if name == "resources" else name
        )  # цель реестра — `registry`: одно имя с `sdd approve registry`
    return parts[1]


def commits(base: str, head: str) -> list[Commit]:
    out: list[Commit] = []
    raw = git(
        "log", "--no-merges", "--reverse", "--format=%x01%H%x02%an%x02%ae%x02%B", "--name-only", f"{base}..{head}"
    )
    for chunk in raw.split("\x01")[1:]:
        header, _, tail = chunk.partition("\n")
        parts = header.split("\x02")
        sha, an, ae = parts[0], parts[1], parts[2]
        body_lines, files = [], []
        # тело сообщения и список файлов разделены пустой строкой; файлы — последний блок без пустых строк
        blocks = tail.rstrip("\n").split("\n\n")
        if len(blocks) > 1:
            files = [f.strip() for f in blocks[-1].splitlines() if f.strip()]
            body_lines = blocks[:-1]
        elif (
            blocks and blocks[0] and all("/" in x or "." in x for x in blocks[0].splitlines()) and not parts[3].strip()
        ):
            files = [f.strip() for f in blocks[0].splitlines() if f.strip()]
        message = (parts[3] if len(parts) > 3 else "") + "\n" + "\n\n".join(body_lines)
        out.append(Commit(sha, an, ae, message.strip(), files))
    return out


# Сообщения git, означающие «объекта нет», а не «среда сломана». Локаль подпроцесса зафиксирована
# (`hooks.GIT_ENV`, LC_ALL=C), поэтому текст стабилен — на том же основании `taskcmd._no_history` отличает
# «нет истории» от поломки. Список — дословные фрагменты сообщений git при этой локали: три формы дают три
# разных случая отсутствия. Всё, что сюда не попало, — ошибка среды и обязано падать: живой отказ
# «fatal: … Filename too long» ни одной из этих форм не совпадает.
BLOB_ABSENT = (
    "does not exist in",  # путь отсутствует в валидной ревизии
    "invalid object name",  # ревизии нет: родитель root-коммита, опечатка в ref
    "exists on disk, but not in",  # ревизия синтаксически годна, но объекта с таким именем нет
)


def blob(ref: str, path: str, *, cwd: str | None = None) -> str:
    """Текст документа в ревизии — ЕДИНСТВЕННЫЙ ответчик приёмки на «что написано в `<ревизия>:<путь>`».

    Читает `git cat-file blob`, а не `git show`: `show` делает stat аргумента и на Windows падает
    «Filename too long», когда cwd плюс `<sha40>:<путь>` перешагивают MAX_PATH; `cat-file` берёт объект из
    базы и путей рабочего дерева не касается (`docs/windows-long-paths.md`).

    Нет документа или ревизии (root-коммит, новый файл) — пустая строка. ЛЮБАЯ другая
    ошибка git поднимается наружу: с `check=False` она превратилась бы в пустую строку, а из пустой строки
    `status_of` даёт `None`, и приёмка сделала бы вывод «статус не менялся» и «документ правлен после гейта» —
    ложный вердикт вместо отказа: корректный status-only гейт-коммит там, где git падает, давал бы «нарушений 1»,
    а там, где не падает, проходил бы — расхождение между средами.

    `GitMissing` («git не найден») — не потомок `GitError` и проходит наружу сам: «нет git» не может
    означать «нет документа»."""
    try:
        return git("cat-file", "blob", f"{ref}:{path}", cwd=cwd)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise GitError(git_failure(exc)) from exc
    except GitError as exc:
        if any(sign in str(exc) for sign in BLOB_ABSENT):
            return ""
        raise


def status_change(commit: Commit, path: str) -> StatusChange | None:
    """Смена статуса коммитом — `status_of(до) → status_of(после)`: один ответчик с `parse_front_matter`.
    Регулярка `\\S+` по строкам диффа ошиблась бы: `status: "done"` в
    кавычках не попал бы в GATE_STATUSES (обход обоих слоёв одним коммитом владельца), а `status: done` в
    fenced-блоке тела считался бы приёмкой. `only_status` — тексты обеих сторон с одинаково подставленной
    строкой статуса совпадают: кроме неё во front matter и в теле не изменилось ничего."""
    before, after = blob(f"{commit.sha}^", path), blob(commit.sha, path)
    old, new = sdd.status_of(before), sdd.status_of(after)
    if new is None or new == old:
        return None
    return StatusChange(commit, path, old or "", new, only_status_between(before, after))


def only_status_between(before: str, after: str) -> bool:
    """Отличаются ли два ТЕКСТА только строкой статуса — тот же ответчик, что у записи гейта.
    Отдельная функция, не часть `status_change`:
    той нужен `Commit`, а локальной проверке в `commit-msg` коммита ещё нет — у неё есть HEAD и индекс.

    Приём: подставить в ОБА текста одинаковую строку статуса и сравнить.
    Этим он отличается от регулярки по диффу: `status: "done"` в кавычках
    обошёл бы оба слоя одним коммитом владельца, а `status: done` в fenced-блоке тела считался бы
    приёмкой. Регулярка «одна изменённая строка, в ней status:» ошиблась бы в обоих случаях."""
    new = sdd.status_of(after)
    if new is None:
        return False
    return sdd.with_status(before, new) == sdd.with_status(after, new)


def parse_status_changes(base: str, head: str) -> list[StatusChange]:
    changes: list[StatusChange] = []
    for c in commits(base, head):
        for f in c.files:
            if GATE_DOC_RE.match(f):
                ch = status_change(c, f)
                if ch:
                    changes.append(ch)
    return changes


def doc_status_at(ref: str, path: str) -> str:
    """Статус документа в ревизии — `status_of` (front matter, без кавычек); нет документа/статуса — ``."""
    return sdd.status_of(blob(ref, path)) or ""


def substantive_change(base: str, head: str, path: str) -> bool:
    """Изменился ли документ между двумя ревизиями ПО СУЩЕСТВУ — единственный ответчик обоих путей второго слоя.

    Отметка выполненного пункта DoD — не правка документа: её не считает дрейфом
    ни запись гейта, ни `validate`. Второй слой обязан отвечать так же — и на ОБА своих вопроса: «какие документы
    изменены в диапазоне» (`final_status_changes`) и «был ли последний коммит документа его гейт-коммитом»
    (`last_toucher`). Нормализация только во втором дала бы владельцу, отметившему DoD перед gate4,
    «корректного гейт-коммита нет» от первого.

    Документа нет в одной из ревизий (добавлен, удалён) — считаем изменением: fail-closed. Читает тем же
    единственным ответчиком `blob()`, что и первый слой: свой `git show … check=False` дал бы на ошибке чтения
    пустую строку → «документ изменён» → «правлен ПОСЛЕ гейт-коммита». Так
    fail-closed остаётся только для настоящего отсутствия, а отказ чтения поднимается наружу."""
    a, b = blob(base, path), blob(head, path)
    if not a or not b:
        return True
    return sdd.normalize_dod_marks(a) != sdd.normalize_dod_marks(b)


def final_status_changes(base: str, head: str) -> dict[str, tuple[str, str]]:
    """Гейтовые документы, изменённые в итоговом диффе диапазона (любое изменение — содержимое или статус):
    path → (статус в base, статус в head). Видит merge-коммиты, squash и конфликт-резолюшн."""
    # `:/` — pathspec от корня репозитория: результат не зависит от cwd (fail-closed второго слоя).
    # Две точки здесь верны и менять их не надо: вопрос — итоговый дифф MR (чем head отличается от base
    # как деревья), поэтому видны merge-коммиты, squash и конфликт-резолюшн. Три точки (от merge-base)
    # ответили бы на другой вопрос — «что сделала ветка» — и пропустили бы правку, внесённую при слиянии
    # (каждое место называет свой вопрос).
    changed = [
        p.strip()
        for p in git("diff", "--name-only", f"{base}..{head}", "--", f":/{sdd.sdd_prefix()}").splitlines()
        if GATE_DOC_RE.match(p.strip())
    ]
    # `git diff --name-only` считает изменением и отметку `[x]` в секции DONE; по существу это не правка, и
    # спрашивать об этом надо тем же ответчиком, что и правило «правка после гейта»
    changed = [p for p in changed if substantive_change(base, head, p)]
    return {p: (doc_status_at(base, p), doc_status_at(head, p)) for p in changed}


def owner_of(commit: Commit, path: str, ref: str | None = None) -> str:
    """Владелец документа в ревизии `ref` (по умолчанию — коммита) — `common.owner_record`, один ответчик с approve.owner_for и
    validate.doc_owner: свой `owner:` → главный документ спеки в той же ревизии;
    пустой и шаблонный `owner:` — «нет»; нет и там — автор первого коммита.

    Для гейт-коммита `ref` — БАЗА диапазона: иначе владелец, поменявший `owner:` на другого в том же
    MR, одобрял бы себя сам — документ в ревизии гейта называет владельцем уже не его. Владелец на входе в
    диапазон — тот, кого база и знала."""
    owner, source = sdd.owner_record(path, sdd.RevisionSource(ref or commit.sha))
    if owner:
        if (
            source != path
        ):  # документ спеки без owner: — владелец спеки из главного документа, а не первый автор каталога:
            print(
                tr(
                    "core.gates.owner_of.1",
                    "[warn] {path}: owner: не задан в самом документе — владелец взят из главного документа спеки "
                    "{source} ({normalize_person}); это норма",
                    path=path,
                    source=source,
                    normalize_person=normalize_person(owner),
                )
            )  # спеки первый автор — ревьюер
        return normalize_person(owner)

    # НОВАЯ спека: документа нет в базе диапазона, потому что каталог создан ВНУТРИ этого же диапазона.
    # Тогда прежнего владельца, которого защищает `ref=base`, не существует: защищать нечего, а
    # фолбэк «автор первого коммита каталога» даёт двуликий дефект — владелец проходит гейт на своей новой
    # спеке, а ревьюер, заведший каталог, получает ложный отказ.
    #
    # Как и при чтении владельца через RevisionSource, ошибку git передаём вызывающему коду.
    #
    # Сужение намеренное: правило касается ТОЛЬКО случая «в базе документа нет». Для спеки, существующей
    # в базе, ревизия владельца не меняется — иначе владелец, переписавший `owner:` в том же MR, одобрял
    # бы себя сам.
    if ref is not None and not blob(ref, path).strip():
        fresh, fresh_source = sdd.owner_record(path, sdd.RevisionSource(commit.sha))
        if fresh:
            where = (
                ""
                if fresh_source == path
                else tr(
                    "core.gates.owner_of.2",
                    " (из главного документа {fresh_source})",
                    fresh_source=fresh_source,
                )
            )
            print(
                tr(
                    "core.gates.owner_of.3",
                    "[warn] {path}: документа нет в базе диапазона — спека новая, владелец читается в ревизии "
                    "гейта{where}: {normalize_person}",
                    path=path,
                    where=where,
                    normalize_person=normalize_person(fresh),
                )
            )
            return normalize_person(fresh)

    # каталог спеки — её первый коммит; одиночный документ (реестр, конституция, PRD) — первый коммит самого файла,
    # иначе владельцем реестра стал бы автор первого коммита во всём `specs/`
    scope = path.rsplit("/", 1)[0] if SPEC_DOC_RE.match(path) else path
    first = git("log", "--diff-filter=A", "--format=%an", "--", f":/{scope}").strip().splitlines()
    owner = first[-1] if first else ""
    print(
        tr(
            "core.gates.owner_of.4",
            "[warn] {path}: ВЛАДЕЛЕЦ НЕ ОБЪЯВЛЕН НИГДЕ — гейт сверяется с автором первого коммита {scope} ({value3}); "
            "это фолбэк, а не норма: объявленного владельца найти не удалось",
            path=path,
            scope=scope,
            value3=owner or "?",
        )
    )
    return normalize_person(owner)


def normalize_person(value: str) -> str:
    v = value.strip()
    if " #" in v:
        v = v.split(" #", 1)[0].strip()
    return v.strip("\"'").strip().lstrip("@").lower()


def same_person(owner: str, commit: Commit) -> bool:
    o = normalize_person(owner)
    return bool(o) and o in {
        commit.author_name.strip().lower(),
        commit.author_email.strip().lower(),
        commit.author_email.split("@")[0].strip().lower(),
    }


def bypasses(message: str, tag: str) -> tuple[set[str], list[str]]:
    """Причины обхода приёмки из трейлеров гейт-коммита и жалобы на неизвестные."""
    found, bad = set(), []
    for m in BYPASS_RE.finditer(message):
        why = m.group("why").strip().lower()
        if why in BYPASS_REASONS:
            found.add(why)
        else:
            bad.append(
                tr(
                    "core.gates.bypasses.1",
                    "{tag}: неизвестный обход Gate-Bypass: {why} (допустимы: {value3})",
                    tag=tag,
                    why=why,
                    value3=", ".join(BYPASS_REASONS),
                )
            )
    return found, bad


def acceptance_problems(ch: StatusChange, tag: str) -> list[str]:
    """Приёмка gate4 командой: `done` ставится по DoD и evidence документа В РЕВИЗИИ ГЕЙТ-КОММИТА.

    Без этого правила `sdd gates check` смотрел бы только на форму коммита, а содержательную приёмку держит
    `sdd approve`, которого в режиме `mr` нет: спека переводилась бы в `done` с неотмеченным DoD и без записи
    о прогоне, и единственная серверная защита молчала бы. Ответчик — тот же, что у `sdd approve`
    (`approve.dod_problem` / `approve.evidence_problem`), источником текста служит ревизия."""
    if ch.new != "done" or not SPEC_DOC_RE.match(ch.path):
        return []
    from . import approve

    spec_id = spec_id_of(ch.path)
    src = sdd.RevisionSource(ch.commit.sha)
    skip, bad = bypasses(ch.commit.message, tag)
    # gater — автор гейт-коммита: принять свою выжившую мутацию нельзя
    for why, problem in (
        ("no-dod", lambda: approve.dod_problem(spec_id, src)),
        ("no-evidence", lambda: approve.evidence_problem(spec_id, src, gater=ch.commit)),
    ):
        if why in skip:
            print(
                tr(
                    "core.gates.acceptance_problems.1",
                    "[warn] обход: {why}, коммит {value2}, автор {author_name}",
                    why=why,
                    value2=ch.commit.sha[:8],
                    author_name=ch.commit.author_name,
                )
            )
            continue
        text = problem()
        if text:
            bad.append(f"{tag}: {text}")
    return bad


def check_change(ch: StatusChange, base: str | None = None) -> list[str]:
    """Нарушения одного гейт-коммита (пусто — корректный гейт)."""
    if ch.new not in GATE_STATUSES:
        return []  # откат/in-review — разрешён любому
    bad: list[str] = []
    c, tag = ch.commit, f"{ch.commit.sha[:8]} {ch.path} {ch.old or '?'}→{ch.new}"
    extra = [f for f in c.files if f != ch.path and not NEUTRAL_RE.match(f) and not GATE_DOC_RE.match(f)]
    if not ch.only_status or extra:
        bad.append(
            tr(
                "core.gates.check_change.1",
                "{tag}: гейт-коммит должен менять только строку status: (лишнее: {value2})",
                tag=tag,
                value2=", ".join(extra) if extra else tr("core.gates.check_change.contents", "содержимое документа"),
            )
        )
    if AGENT_TRAILER_RE.search(c.message):
        bad.append(
            tr(
                "core.gates.check_change.2",
                "{tag}: гейт-коммит несёт агентские трейлеры Lease:/Session: — статус ставит ревьюер",
                tag=tag,
            )
        )
    owner = owner_of(c, ch.path, ref=base)  # владелец на входе в диапазон, а не в ревизии гейта
    if same_person(owner, c):
        bad.append(
            tr(
                "core.gates.check_change.3",
                "{tag}: автор коммита ({author_name} <{author_email}>) совпадает с owner '{owner}'",
                tag=tag,
                author_name=c.author_name,
                author_email=c.author_email,
                owner=owner,
            )
        )
    want = STATUS_LADDER.get(ch.new)
    if want and ch.old and ch.old != want:
        bad.append(
            tr(
                "core.gates.check_change.4",
                "{tag}: лестница статусов нарушена — {new} ставится только из {want} (в коммите было {old})",
                tag=tag,
                new=ch.new,
                want=want,
                old=ch.old,
            )
        )
    bad += order_problems(ch, tag, base)
    bad += acceptance_problems(ch, tag)
    return bad


def order_problems(ch: StatusChange, tag: str, base: str | None = None) -> list[str]:
    """Порядок гейтов спеки в режиме mr — тем же ответчиком, что у `sdd approve` (`approve.gate_order_problem`).

    Гейт выводится из документа и нового статуса: главный документ → `approved` — gate2, `plan.md` → `approved` —
    gate3, главный документ → `done` — gate4; прочие переходы (например, `plan.md` → `done`) в список не входят и
    здесь не судятся. Пройден ли гейт — статус его документа в ревизии гейт-коммита. Список `gates` читается из
    профиля в ревизии БАЗЫ диапазона, как владелец документа: правка профиля в том же MR порядок этого MR не
    меняет. Без базы (вызов вне диапазона) — профиль ревизии гейт-коммита, как у `owner_of`."""
    if ch.new not in GATE_STATUSES or not SPEC_DOC_RE.match(ch.path):
        return []
    from . import approve

    spec_id = spec_id_of(ch.path)
    info = sdd.parse_spec_id(spec_id) or {}
    main = "spec.md" if info.get("type") == "quick" else "requirements.md"
    name = ch.path.rsplit("/", 1)[-1]
    gate = {(main, "approved"): "gate2", ("plan.md", "approved"): "gate3", (main, "done"): "gate4"}.get((name, ch.new))
    if gate is None:
        return []
    try:
        gates, shown = approve.profile_gates(spec_id, read=lambda rel: blob(base or ch.commit.sha, rel))
    except (GitError, GitMissing) as exc:
        return [
            tr(
                "core.gates.order_problems.1",
                "{tag}: профиль класса в ревизии базы не прочитан ({exc}) — порядок гейтов не проверен",
                tag=tag,
                exc=exc,
            )
        ]
    if gates is None:
        return [f"{tag}: {shown}"]
    spec_dir = ch.path.rsplit("/", 1)[0]

    def status(rel: str) -> str | None:
        try:
            return sdd.status_of(blob(ch.commit.sha, rel)) or ""
        except (GitError, GitMissing):
            return None

    def passed(earlier: str) -> bool | None:
        got = status(f"{spec_dir}/{'plan.md' if earlier == 'gate3' else main}")
        return None if got is None else got in ("approved", "done")

    problem = approve.gate_order_problem(spec_id, gate, gates, shown, passed, lambda: status(f"{spec_dir}/plan.md"))
    return [f"{tag}: {problem}"] if problem else []


def last_toucher(path: str, base: str, head: str) -> tuple[str, str] | None:
    """`(sha, автор)` последнего коммита диапазона, изменившего документ по существу, — только чтобы НАЗВАТЬ правку в
    тексте нарушения. Ищет среди всех коммитов `base..head`, включая merge: `commits()`
    берёт `--no-merges`, и правка, внесённая merge-коммитом, в нём не видна. Критерием нарушения не служит —
    критерий `substantive_change(gate_sha, head, path)`. Нет такого коммита — None (правка вне истории коммитов)."""
    out = git("log", "--format=%H%x02%an", f"{base}..{head}", "--", f":/{path}", check=False)
    for line in out.splitlines():
        sha, _, author = line.partition("")
        if sha and substantive_change(f"{sha}~1", sha, path):
            return sha, author
    return None


def violations(
    changes: list[StatusChange],
    final: dict[str, tuple[str, str]] | None = None,
    base: str | None = None,
    cs: list[Commit] | None = None,
    head: str = "HEAD",
) -> list[str]:
    bad: list[str] = []
    valid: dict[tuple[str, str], str] = {}
    for ch in changes:
        problems = check_change(ch, base)
        bad += problems
        if ch.new in GATE_STATUSES and not problems:
            valid[(ch.path, ch.new)] = ch.commit.sha
    for path, (old, new) in (final or {}).items():
        if new not in GATE_STATUSES:
            continue
        gate_sha = valid.get((path, new))
        if gate_sha is None:
            bad.append(
                tr(
                    "core.gates.violations.1",
                    "{path} {value2}→{new}: документ изменён в диапазоне, итоговый статус {new}, но корректного "
                    "гейт-коммита нет (merge-коммит, squash, конфликт-резолюшн или правка после гейта) — нужен отдельный "
                    "status-only коммит ревьюера",
                    path=path,
                    value2=old or "?",
                    new=new,
                )
            )
            continue
        # (в) правка после гейта: документ в head по существу не тот, что в гейт-коммите. Один вопрос закрывает
        # обычный коммит после гейта, merge с правкой, squash и evil-merge — «последний не-merge коммит» их не видит;
        # отметки DoD правкой не считаются (тот же ответчик, что у final_status_changes). head — ревизия check, не литерал.
        if substantive_change(gate_sha, head, path):
            last = last_toucher(path, gate_sha, head)
            who = (
                tr(
                    "core.gates.violations.2",
                    "коммит {value1} ({value2})",
                    value1=last[0][:8],
                    value2=last[1],
                )
                if last
                else tr(
                    "core.gates.violations.3",
                    "правка вне не-merge истории (merge/squash)",
                )
            )
            bad.append(
                tr(
                    "core.gates.violations.4",
                    "{path} {value2}→{new}: документ правлен ПОСЛЕ гейт-коммита {value4} — {who}; одобрено не то, что "
                    "осталось в ветке",
                    path=path,
                    value2=old or "?",
                    new=new,
                    value4=gate_sha[:8],
                    who=who,
                )
            )
    bad += gate4_reset_problems(changes, cs, base, head)
    return bad


def gate4_reset_problems(
    changes: list[StatusChange], cs: list[Commit] | None, base: str | None = None, head: str = "HEAD"
) -> list[str]:
    """Код после gate4 делает гейт недействительным (модель GitHub: одобрение
    сбрасывается новыми коммитами). Для каждого документа — последняя смена статуса в диапазоне; если она на `done`
    (гейт-коммит `G`, корректен он или нет — некорректный называют свои правила), нарушение даёт код, которого `G` не видел:
    (а) не-merge коммит `cs` вне истории `G` — `rev-list G..head` без `--ancestry-path`, иначе боковая ветка, влитая после
    gate4, проходила молча; (б) merge-коммит после `G`, которого нет в базе, со своими файлами — evil merge.
    «Код» — файл вне docs-only по `hooks.is_docs_or_config` с `[hooks]` БАЗЫ (`hooks.config_at`): `sdd.toml`, поменянный в
    том же диапазоне, код не освобождает. Откат после gate4 без повторного гейта — последняя смена не `done`, одобрения
    в итоге нет; docs-only коммит и чистый merge гейт не сбрасывают; gate4 заново после кода — новый последний."""
    from .hooks import config_at, exempt_prefixes, is_docs_or_config

    if cs is None:
        return []
    last: dict[str, StatusChange] = {}
    for ch in changes:  # по порядку коммитов диапазона: побеждает последняя смена статуса
        last[ch.path] = ch
    gates = {path: ch for path, ch in last.items() if ch.new == "done"}
    if not gates:
        return []
    prefixes = exempt_prefixes(config_at(base) if base else None)

    def code_of(files: list[str]) -> list[str]:
        return [f for f in files if not is_docs_or_config(f, prefixes)]

    bad: list[str] = []
    for path, ch in gates.items():
        gate = ch.commit.sha
        unseen = set(git("rev-list", f"{gate}..{head}").split())
        found = next(
            (
                (tr("core.gates.gate4_reset_problems.1", "кодовый коммит {value1}", value1=c.sha[:8]), code)
                for c in cs
                if c.sha in unseen and (code := code_of(c.files))
            ),
            None,
        )
        found = found or next(
            (
                (
                    tr("core.gates.gate4_reset_problems.2", "merge-коммит {value1} со своими файлами", value1=sha[:8]),
                    code,
                )
                for sha, files in merges_with_own_files(gate, head, base)
                if (code := code_of(files))
            ),
            None,
        )
        if found:
            what, code = found
            bad.append(
                tr(
                    "core.gates.gate4_reset_problems.3",
                    "{value1} {path} {value3}→done: гейт недействителен — после него {what} ({value5}{value6}); owner "
                    "возвращает `status: in-review`, ревьюер ставит `approved` и `done` заново коммитами после кода",
                    value1=gate[:8],
                    path=path,
                    value3=ch.old or "?",
                    what=what,
                    value5=", ".join(code[:3]),
                    value6=" …" if len(code) > 3 else "",
                )
            )
    return bad


def merges_with_own_files(gate: str, head: str, base: str | None) -> list[tuple[str, list[str]]]:
    """Merge-коммиты после `gate`, которых нет в базе, и их собственные файлы — общий помощник `hooks.merge_own_files`
    (у двух родителей `git show --remerge-diff`, у octopus `git diff-tree -r --cc`). Чистый
    merge — в том числе когда стороны правили разные куски одного файла (`git log --cc` назвал бы такой файл) — своих файлов не имеет и не возвращается."""
    from .hooks import merge_own_files

    shas = git("rev-list", "--merges", f"{gate}..{head}", *(["--not", base] if base else [])).split()
    return [(sha, files) for sha in shas if (files := merge_own_files(sha))]


def check(base: str, head: str) -> int:
    # default-ветка могла уйти вперёд, пока жила ветка: тогда база — общий предок, и об этом говорится
    # строкой, а не молчанием
    base, requested = range_base(base, head)
    if requested:
        print(
            tr(
                "core.gates.check.1",
                "[info] gates check: база '{value1}' больше не предок '{head}' (default-ветка ушла вперёд; force-push'а "
                "не видно) — диапазон считается от общего предка {value3}",
                value1=requested[:12],
                head=head,
                value3=base[:12],
            )
        )
    cs = commits(base, head)
    changes = parse_status_changes(base, head)
    final = final_status_changes(base, head)
    bad = violations(changes, final, base=base, cs=cs, head=head)
    for b in bad:
        print(f"[ERROR] {b}")
    gates = [c for c in changes if c.new in GATE_STATUSES]
    n = len(git("rev-list", f"{base}..{head}").split())
    if n == 0:
        print(
            tr(
                "core.gates.check.2",
                "[warn] gates check: диапазон {value1}..{head} пуст — проверять нечего (shallow-клон? неверная база?)",
                value1=base[:12],
                head=head,
            )
        )
    print(
        tr(
            "core.gates.check.3",
            "gates check {value1}..{head}: коммитов {n}, смен статуса {len}, изменённых документов {len_2}, гейтов "
            "{len_2_2}, нарушений {len_2_2_2}",
            value1=base[:12],
            head=head,
            n=n,
            len=len(changes),
            len_2=len(final),
            len_2_2=len(gates),
            len_2_2_2=len(bad),
        )
    )
    return 1 if bad else 0


def emit(base: str, head: str) -> int:
    # та же подмена, что в check: emit публикует события ПО ЭТОМУ диапазону, и молчаливая смена базы
    # молча изменила бы набор опубликованных событий
    base, requested = range_base(base, head)
    if requested:
        print(
            tr(
                "core.gates.emit.1",
                "[info] gates emit: база '{value1}' больше не предок '{head}' — события считаются от общего предка "
                "{value3}",
                value1=requested[:12],
                head=head,
                value3=base[:12],
            )
        )
    changes = parse_status_changes(base, head)
    last: dict[str, StatusChange] = {}
    for ch in changes:
        try:
            last[spec_id_of(ch.path)] = ch
        except ValueError as exc:
            # Один путь без цели не отменяет публикацию ОСТАЛЬНЫХ целей диапазона, но пропуск
            # НАЗЫВАЕТСЯ — иначе лечение заменит потерю диапазона потерей одной цели без следа. Ветвь —
            # вторая линия: `parse_status_changes` отдаёт только совпавшие с `GATE_DOC_RE`, и пока
            # `spec_id_of` тотален на этом множестве, сюда не попадает ничего. Нужна она на случай, когда
            # популяцию и разбор разведут снова: иначе событие `gate4` из одного диапазона с гейтом `AGENTS.md`
            # пропало бы вместе с ним.
            print(
                tr(
                    "core.gates.emit.2",
                    "[warn] gates emit: смена статуса пропущена ({exc}) — остальные цели публикуются",
                    exc=exc,
                )
            )
    if not last:
        print(tr("core.gates.emit.3", "gates emit: смен статуса нет"))
        return 0
    if not sdd.coord_dsn():
        print(tr("core.gates.emit.4", "gates emit: SDD_COORD_DSN не задан — события не опубликованы"))
        return 0
    sdd.announce_contour("gates emit", stream=sys.stdout)
    holder = f"ci/{os.environ.get('CI_PIPELINE_ID') or 'local'}"
    try:
        from ..coord.service import CoordService

        svc = CoordService.from_env(holder=holder)
        for sid, ch in last.items():
            # ключ — гейт-коммит: retry джоба spec-status не даёт дубля события и не
            # повторяет снятие; `done` от доверенного источника снимает запись completed цели в бэкенде
            out = svc.emit(
                "spec_status",
                f"spec:{sid}",
                {
                    "status": ch.new,
                    "by": ch.commit.author_name,
                    "source": "ci",
                    "commit": ch.commit.sha[:12],
                    "doc": ch.path,
                },
                idempotency_key=f"spec_status:{ch.commit.sha[:12]}:{sid}",
            )
            cleared = out.get("completed_cleared") if isinstance(out, dict) else None
            print(
                f"spec_status spec:{sid} → {ch.new} (by {ch.commit.author_name}, {ch.commit.sha[:8]}; "
                f"cursor {out.get('cursor') if isinstance(out, dict) else '?'}"
                + (f", completed_cleared={str(cleared).lower()}" if cleared is not None else "")
                + ")"
            )
    except Exception as exc:
        print(
            tr("core.gates.emit.5", "[warn] события spec_status не опубликованы ({value1})", value1=sdd.redact_dsn(exc))
        )
    return 0


def _range_mode(head: str, root: Path) -> str:
    """Режим диапазона задаёт его голова. Отсутствие файла и ошибка git различаются."""
    rel = sdd.CONFIG_FILE.resolve().relative_to(root).as_posix()
    if not git("ls-tree", "--full-tree", "-z", head, "--", rel):
        return sdd.gates_mode({})
    # На Windows subprocess читает канал в потоке. Ошибку кодировки проверяем в вызывающем потоке.
    text = git("cat-file", "blob", f"{head}:{rel}", errors="surrogateescape")
    text.encode("utf-8")
    cfg = sdd.parse_config_text(text)
    if not isinstance(cfg.get("gates", {}), dict):
        raise ValueError(tr("core.gates._range_mode.1", "ожидалась таблица [gates]"))
    return sdd.gates_mode(cfg)


def run(args) -> int:
    sdd.setup_stdout()
    base = args.base or os.environ.get("CI_MERGE_REQUEST_DIFF_BASE_SHA") or os.environ.get("CI_COMMIT_BEFORE_SHA") or ""
    has_base = bool(base) and set(base) != {"0"}
    try:
        mode = sdd.gates_mode() if not has_base or os.environ.get("SDD_GATES_MODE") else None
        if has_base and mode != "approvals":
            root = git_top()
            if root is None:
                print(tr("core.gates.run.1", "[ERROR] gates: не удалось определить корень Git рабочей копии"))
                return 1
            if mode is None:
                mode = _range_mode(args.head, root)
            # Git отдаёт пути от корня репозитория, а гейты разбирают их от корня проекта.
            # При несовпадении можно пропустить свои изменения и опубликовать чужие.
            if mode == "mr" and sdd.REPO.resolve() != root:
                print(tr("core.gates.run.2", "[ERROR] gates: для режима mr проект должен находиться в корне Git"))
                return 1
    except (GitMissing, GitError, OSError, subprocess.TimeoutExpired, ValueError) as exc:
        print(
            tr(
                "core.gates.run.3",
                "[ERROR] gates: не удалось определить режим по sdd.toml ({value1})",
                value1=type(exc).__name__,
            )
        )
        return 1
    if mode != "mr":
        print(
            f"gates {args.which}: [gates] mode = approvals — "
            + tr(
                "core.gates.run.4",
                "гейты фиксирует sdd approve (SDD/approvals/), события spec_status публикует он же; проверка по "
                "git пропущена",
            )
        )
        return 0
    if not has_base:
        print(
            tr(
                "core.gates.run.5",
                "gates: нужна база диапазона (--base <ref> | CI_MERGE_REQUEST_DIFF_BASE_SHA | CI_COMMIT_BEFORE_SHA)",
            )
        )
        return 0 if args.which == "emit" else 1
    try:
        return check(base, args.head) if args.which == "check" else emit(base, args.head)
    except (GitMissing, GitError) as exc:
        print(f"[ERROR] {exc}")
        return 1


def register(sub) -> None:
    p = sub.add_parser(
        "gates",
        help=tr("core.gates.register.1", "гейты в режиме mr по истории git: check (MR) | emit (main → spec_status)"),
    )
    p.add_argument("which", choices=["check", "emit"])
    p.add_argument(
        "--base",
        help=tr(
            "core.gates.register.2",
            "база диапазона; по умолчанию CI_MERGE_REQUEST_DIFF_BASE_SHA / CI_COMMIT_BEFORE_SHA",
        ),
    )
    p.add_argument(
        "--head",
        default="HEAD",
        help=tr("core.gates.register.3", "в merged-results-пайплайнах — CI_MERGE_REQUEST_SOURCE_BRANCH_SHA"),
    )
    p.set_defaults(func=run)
