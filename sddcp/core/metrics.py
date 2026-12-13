"""`sdd metrics` — показатели процесса из данных, а не из памяти.

Источников два: история `main` (смены статуса гейтовых документов, трейлеры `spec:`) и события
координации. Ручного ввода нет. Пустой источник даёт «нет данных», а не ноль: метрика, которая
на пустоте печатает 0 %, врёт увереннее, чем отсутствие метрики.

В режиме `mr` гейт фиксирует влитый коммит смены статуса. Для такого гейта файла в approvals
может не быть, поэтому коммит, автора и дату метрика берёт из истории `main`.

Повтор трейлера `spec:` после влития сам по себе не доказывает исправление. Например,
результат прогона следующей задачи той же спеки тоже несёт этот трейлер. Исправления
приёмки до gate4, наоборот, не видны в окне после влития. Два отдельных счётчика
показывают разные величины, у каждой свой знаменатель.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from ..i18n import Languages, tr, using
from . import common as sdd
from .hooks import GitError, GitMissing, default_branch, git, remote_default_ref


def no_data() -> str:
    return tr("core.metrics.module.1", "нет данных")


GATE_TOOLS = ("impact", "why", "trace")
# Оговорка к «пользе графа». Без неё число читается как «доля полезных обращений к
# графу», тогда как числитель собран из ДОБРОВОЛЬНЫХ пометок: агент, помечающий лишь повлиявшие вызовы,
# получает высокую долю выбором того, о чём сообщать. Знаменатель не добровольный — его даёт
# локальный след `graph_call`, запись в котором появляется на каждом обращении к графу, — но
# оговорку нельзя убрать целиком: самозаявленность остаётся в числителе. Автопубликации
# события на чтении графа нет, и метрика обязана сказать это в своём выводе, а не в
# документации.


def graph_self_reported() -> str:
    return tr(
        "core.metrics.module.2",
        "знаменатель — записи `graph_call` локального следа этого чекаута (все обращения к графу, а не только "
        "удачные), и добровольным он не является; а вот числитель остаётся самозаявленным: это пометки `influenced` "
        "у событий `decision` общей ленты, о влиянии агент сообщил сам. Источники разные, поэтому доля сравнивает "
        "локальные вызовы этого чекаута с общими пометками",
    )


# Рубеж метрики — коммит, которым ПРОЕКТ ввёл метрику: спеки, принятые раньше, в знаменатель не попадают, и это
# сказано в выводе. Это факт проекта, а не продукта, поэтому он — ключ `[metrics] since` его `sdd.toml`; ключа нет
# — обрезки нет. Рубеж — коммит, а не дата: у `gates.Commit` даты нет вовсе, а ancestry git отвечает на тот же
# вопрос без разбора строк.
METRICS_SINCE_KEY = "[metrics] since"
SHOWN = 7  # рубеж в выводе — первыми семью знаками; в git идёт полное значение
GATE_SUBJECT_PREFIXES = ("gate2:", "gate3:", "gate4:")
# Трейлер, который не называет спеку: пост-merge коммиты интегратора и разбор замечаний идут с `none`.
NO_SPEC_TRAILERS = ("", "none")
REVERT_RE = re.compile(r'^revert\s+"(?P<orig>.+)"', re.IGNORECASE)


@dataclass
class Metric:
    """Показатель: значение либо «нет данных» с причиной. Знаменатель виден всегда — доля без
    популяции не утверждает ничего.

    `note` — оговорка о том, чего в числе НЕТ (как собран знаменатель). Она идёт рядом с числом, а не
    в документации: читают строку вывода, а не исходник. Печатается и при «нет данных», потому что
    говорит о природе знаменателя, а не о его величине."""

    name: str
    value: float | None = None
    numerator: int = 0
    denominator: int = 0
    reason: str = ""
    note: str = ""
    samples: list[str] = field(default_factory=list)

    @property
    def has_data(self) -> bool:
        return self.denominator > 0

    def as_dict(self) -> dict:
        d = {"name": self.name, "numerator": self.numerator, "denominator": self.denominator}
        if self.has_data:
            d["value"] = round(self.value, 4) if self.value is not None else None
        else:
            d["value"] = None
            d["reason"] = self.reason or no_data()
        if self.note:
            d["note"] = self.note
        if self.samples:
            d["samples"] = self.samples[:5]
        return d

    def line(self) -> str:
        name = {
            "приёмка с первого раза": tr("core.metrics.first_pass_gate4.1", "приёмка с первого раза"),
            "правки после приёмки": tr("core.metrics.edits_after_done.1", "правки после приёмки"),
            "принятые спеки, которые чинили": tr(
                "core.metrics.fix_specs_after_done.1", "принятые спеки, которые чинили"
            ),
            "польза графа": tr("core.metrics.graph_usefulness.1", "польза графа"),
        }.get(self.name, self.name)
        note = f" — {self.note}" if self.note else ""
        if not self.has_data:
            return tr(
                "core.metrics.line.1",
                "{name}: {NO_DATA} ({value3}){note}",
                name=name,
                NO_DATA=no_data(),
                value3=self.reason or tr("core.metrics.empty_period", "пустой период"),
                note=note,
            )
        pct = f"{self.value * 100:.0f}%" if self.value is not None else "—"
        return tr(
            "core.metrics.line.2",
            "{name}: {pct} ({numerator} из {denominator}){note}",
            name=name,
            pct=pct,
            numerator=self.numerator,
            denominator=self.denominator,
            note=note,
        )


def _status_changes(base: str, head: str) -> list:
    """Смены статуса гейтовых документов в диапазоне истории — тем же ответчиком, что у приёмки."""
    from . import gates

    return gates.parse_status_changes(base, head)


def _root_status_changes(root: str) -> list:
    """Смены статуса в САМОМ корневом коммите. Диапазон `base..head` своей базы не содержит, а корень, ставший
    базой умолчания, обязан войти в счёт: у сжатого импорта существующего проекта все приёмки лежат именно в нём.
    Родителя у корня нет, и `gates.blob("<корень>^", …)` по построению пуст, поэтому тот же ответчик
    `gates.status_change` судит файлы корня как дифф против пустого дерева — второго разбора статуса нет."""
    from . import gates

    author, email, message = (git("show", "-s", "--format=%an%x02%ae%x02%B", root).split("\x02", 2) + ["", ""])[:3]
    files = [
        f for f in git("diff-tree", "--root", "-r", "--name-only", "--no-commit-id", root).splitlines() if f.strip()
    ]
    commit = gates.Commit(root, author, email, message.strip(), files)
    out = []
    for f in files:
        if gates.GATE_DOC_RE.match(f):
            ch = gates.status_change(commit, f)
            if ch:
                out.append(ch)
    return out


def _with_root(changes: list, base: str, root: str | None) -> list:
    """Корень, ставший базой умолчания, входит в счёт сам — его смены идут первыми, как в истории. Рубеж метрики,
    сдвинувший базу с корня, уводит их из счёта вместе с остальными спеками до рубежа."""
    return _root_status_changes(root) + changes if root and base == root else changes


def first_pass_gate4(changes: list) -> Metric:
    """Доля спек, дошедших до `done` без возврата статуса назад.

    Возврат — любой переход `approved → in-review` или `done → approved` у того же документа до
    записи `done`: он означает, что приёмку (или её текст) переигрывали. Спеки, не дошедшие до
    `done` в диапазоне, в знаменатель не попадают — «ещё не принято» не то же самое, что «принято
    со второго раза»."""
    m = Metric("приёмка с первого раза")
    by_doc: dict[str, list] = {}
    for ch in changes:
        by_doc.setdefault(ch.path, []).append(ch)
    for path, seq in by_doc.items():
        if not any(c.new == "done" for c in seq):
            continue
        m.denominator += 1
        reverts = [c for c in seq if (c.old, c.new) in (("approved", "in-review"), ("done", "approved"))]
        if not reverts:
            m.numerator += 1
        else:
            m.samples.append(
                tr(
                    "core.metrics.first_pass_gate4.2",
                    "{value1}: {len} возврат(а)",
                    value1=path.split("/")[-2],
                    len=len(reverts),
                )
            )
    if not m.denominator:
        m.reason = tr("core.metrics.first_pass_gate4.3", "в диапазоне ни одна спека не дошла до done")
    else:
        m.value = m.numerator / m.denominator
    return m


def _log_commits(base: str, head: str) -> list[tuple[str, str, str, list[str]]]:
    """Коммиты диапазона: (sha, тема, трейлер `spec:`, файлы). Файлы нужны обоим счётчикам —
    без `--name-only` правило «правка документов спеки» проверить нечем."""
    raw = git("log", "--format=%x01%H%x02%s%x02%b%x03", "--name-only", "--reverse", f"{base}..{head}", check=False)
    out = []
    for rec in raw.split("\x01")[1:]:
        meta, _, files_part = rec.partition("\x03")
        sha, _, rest = meta.partition("\x02")
        subj, _, body = rest.partition("\x02")
        if not sha.strip():
            continue
        spec = ""
        for line in (body or "").splitlines():
            if line.lower().startswith("spec:"):
                spec = line.split(":", 1)[1].strip()
                break
        files = [f.strip() for f in files_part.splitlines() if f.strip()]
        out.append((sha.strip(), subj, spec, files))
    return out


def _merge_shas(base: str, head: str) -> set[str]:
    """SHA merge-коммитов диапазона — от самого git (`--merges`), а не по форме темы.

    Тему читать ненадёжно: условие вида `" merge branch" in subject` (с ведущим пробелом)
    не совпадает ни с одним реальным мержем GitLab `Merge branch '…' into 'main'`, и метрика видела бы
    ноль влитий. git знает ответ точно."""
    try:
        raw = git("log", "--merges", "--format=%H", f"{base}..{head}", check=False)
    except (GitError, GitMissing):
        return set()
    return {ln.strip() for ln in raw.splitlines() if ln.strip()}


def _is_merge(sha: str, subject: str, merge_shas: set[str]) -> bool:
    """Влитие: merge-коммит по данным git либо коммит интеграции (`integrate: …`) — тот не merge,
    но означает то же событие. Форма темы здесь только дополняет git, а не заменяет его."""
    return sha in merge_shas or subject.strip().lower().startswith(("integrate:", "merge branch"))


def known_spec_ids() -> set[str]:
    """Существующие id спек — источник нормализации имён веток. Список файлов, а не догадка о суффиксах."""
    from . import common

    return {p.name for p in common.spec_dirs()}


def _spec_of_merge(subject: str, known: set[str] | None = None) -> str:
    """Спека из темы влития: `integrate: spec/<id>/… → main` или `Merge branch 'spec/<id>…'`.

    У ветки могут быть суффиксы `-draft`, `-rev1`, `-impl`, `-tasks` или вложенные части пути.
    Например, для сопоставления `spec/<id>-rev1` с трейлером `spec: <id>` нужен самый
    длинный подходящий идентификатор из списка существующих спек. Для веток ревью
    вида `review/gate4-<id>` действует то же правило. Без подходящего идентификатора
    влитие остаётся без привязки к спеке."""
    cand = ""
    for marker in ("spec/", "review/gate2-", "review/gate3-", "review/gate4-", "review/gate24-"):
        if marker in subject:
            cand = subject.split(marker, 1)[1].split("/")[0].split("'")[0].split(" ")[0].strip()
            break
    if not cand:
        return ""
    ids = known_spec_ids() if known is None else known
    if cand in ids:
        return cand
    best = ""
    for spec_id in ids:  # самый длинный id, являющийся префиксом имени ветки
        if cand.startswith(spec_id) and len(spec_id) > len(best):
            best = spec_id
    return best


def _done_specs(changes: list) -> list[tuple[str, str]]:
    """(id спеки, sha коммита приёмки) для смен статуса в `done` — знаменатель обоих счётчиков."""
    from . import gates

    return [(gates.spec_id_of(ch.path), ch.commit.sha) for ch in changes if ch.new == "done"]


def edits_after_done(base: str, head: str, changes: list | None = None) -> Metric:
    """Доля принятых спек, документы которых правили ПОСЛЕ приёмки.

    Считается по файлам, а не по трейлеру: правки после `done` обычно не несут трейлера своей спеки —
    разбор замечаний и пост-merge
    коммиты интегратора идут с `spec: none`. Фильтр по `spec:<id>` дал бы вечный «0 из N», который
    выглядит как чистый процесс, а означает, что правило не может сработать никогда.

    Не считаются: сами влития, гейт-коммиты (`gate2:`/`gate3:`/`gate4:` — это и есть приёмка) и
    коммиты, трейлер которых называет ДРУГУЮ спеку (чужая работа, задевшая каталог соседа)."""
    m = Metric("правки после приёмки")
    try:
        changes = _status_changes(base, head) if changes is None else changes
        commits = _log_commits(base, head)
    except (GitError, GitMissing) as exc:
        m.reason = tr("core.metrics.edits_after_done.2", "git недоступен: {exc}", exc=exc)
        return m
    merge_shas = _merge_shas(base, head)
    pos = {c[0]: i for i, c in enumerate(commits)}
    for spec, done_sha in _done_specs(changes):
        # Приёмка в самой базе бывает в `changes` только у включённого корня (`_with_root`): `base..head` базы не
        # содержит. После неё — весь диапазон.
        i = pos.get(done_sha, -1 if done_sha == base else None)
        if i is None:
            continue
        m.denominator += 1
        prefix = f"{sdd.sdd_prefix()}specs/{spec}/"
        for c in commits[i + 1 :]:
            if not any(f.startswith(prefix) for f in c[3]):
                continue
            if _is_merge(c[0], c[1], merge_shas):
                continue
            if c[1].strip().lower().startswith(GATE_SUBJECT_PREFIXES):
                continue
            if c[2] not in NO_SPEC_TRAILERS and c[2] != spec:
                continue
            m.numerator += 1
            m.samples.append(f"{spec}: {c[1][:48]}")
            break
    if not m.denominator:
        m.reason = tr("core.metrics.edits_after_done.3", "в диапазоне ни одна спека не дошла до done")
    else:
        m.value = m.numerator / m.denominator
    return m


def _fix_spec_texts() -> list[tuple[str, str]]:
    """(id, текст главного документа) спек класса `fix` — кандидаты в «чинившие» кого-то."""
    from . import common

    out = []
    for p in common.spec_dirs():
        doc = common.main_doc(p)
        if not doc.exists():
            continue
        text = doc.read_text(encoding="utf-8", errors="replace")
        if re.search(r"^type:\s*fix\b", text, re.M):
            out.append((p.name, text))
    return out


def _first_commit_ts(spec: str) -> int | None:
    raw = git("log", "--reverse", "--format=%ct", "--", f"{sdd.sdd_prefix()}specs/{spec}/", check=False)
    first = raw.split("\n")[0].strip() if raw else ""
    return int(first) if first.isdigit() else None


def _commit_ts(sha: str) -> int | None:
    raw = git("show", "-s", "--format=%ct", sha, check=False).strip()
    return int(raw) if raw.isdigit() else None


def fix_specs_after_done(base: str, head: str, changes: list | None = None) -> Metric:
    """Доля принятых спек, которые позже пришлось чинить отдельной спекой класса `fix` или откатом.

    Это и есть «влитие, которое пришлось чинить»: правка принятой спеки идёт не
    коммитом с её трейлером (так почти не бывает), а новой fix-спекой, называющей её в своём тексте,
    либо revert'ом её влития. Направление проверяется по времени: fix-спека засчитывается, только
    если её первый коммит появился ПОСЛЕ приёмки названной спеки — иначе это просто упоминание.

    Чего счётчик не ловит (сказано прямо, а не подразумевается): правки, сделанные ДО gate4 своей
    спеки: они видны первым показателем как возврат статуса."""
    m = Metric("принятые спеки, которые чинили")
    try:
        changes = _status_changes(base, head) if changes is None else changes
        commits = _log_commits(base, head)
    except (GitError, GitMissing) as exc:
        m.reason = tr("core.metrics.fix_specs_after_done.2", "git недоступен: {exc}", exc=exc)
        return m
    done = _done_specs(changes)
    if not done:
        m.reason = tr("core.metrics.fix_specs_after_done.3", "в диапазоне ни одна спека не дошла до done")
        return m
    fixes = _fix_spec_texts()
    known = known_spec_ids()
    reverted: set[str] = set()
    for c in commits:
        mm = REVERT_RE.match(c[1].strip())
        if mm:
            target = _spec_of_merge(mm.group("orig"), known)
            if target:
                reverted.add(target)
    for spec, done_sha in done:
        m.denominator += 1
        if spec in reverted:
            m.numerator += 1
            m.samples.append(tr("core.metrics.fix_specs_after_done.4", "{spec}: откат влития", spec=spec))
            continue
        done_ts = _commit_ts(done_sha)
        for fix_id, text in fixes:
            if fix_id == spec:
                continue
            if not re.search(rf"(?<![\w-]){re.escape(spec)}(?![\w-])", text):
                continue
            fix_ts = _first_commit_ts(fix_id)
            if done_ts and fix_ts and fix_ts > done_ts:
                m.numerator += 1
                m.samples.append(
                    tr("core.metrics.fix_specs_after_done.5", "{spec}: чинила {fix_id}", spec=spec, fix_id=fix_id)
                )
                break
    m.value = m.numerator / m.denominator
    return m


def graph_usefulness(events: list[dict], calls: list[dict], calls_why: str = "") -> Metric:
    """Доля вызовов graph-инструментов, помеченных «повлияло на решение».

    **Знаменатель — записи локального следа** `kind: graph_call` (`tracelog.read(kind="graph_call")`),
    а не пометки: пометка добровольна, вызов — нет. Числитель остаётся координационным и
    САМОЗАЯВЛЕННЫМ: событие `decision` с `payload.tool` из `GATE_TOOLS` и `payload.influenced`.
    Пометкой считается именно `decision`, а не любое событие с полем `tool`: виды ленты —
    claimed | released | expired | decision | spec_status | resource_changed | refusal, и `claimed` с
    полем `tool` (лиза, взятая под работу с графом) вызовом инструмента не является.
    Решение с полями `spec`, `summary` и `resources` без `tool` тоже не даёт пометки.

    Источники РАЗНЫЕ — локальный файл против общей ленты, — и это делает возможным числитель больше
    знаменателя: пометка сделана там, где след не ведётся, или след почищен. Доля больше 100 % была бы
    ложью о данных, поэтому в таком случае метрика НЕ делит, а называет оба числа и причину.

    Три состояния пустоты различимы, и каждое — своё сообщение:
    * координация недоступна/не настроена — причина приходит от `coordination_events` и ставится
      вызывающим;
    * вызовов графа в этом чекауте нет — причина от `tracelog.read` (`calls_why`), и она называет ПУТЬ,
      который читался;
    * вызовы есть, пометок нет — честный 0 %, то есть ЗНАЧЕНИЕ, а не пустота: причины у него нет.
    """
    m = Metric("польза графа", note=graph_self_reported())
    if not calls:
        m.reason = calls_why or tr(
            "core.metrics.graph_usefulness.2",
            "вызовов графа в этом чекауте нет: записей `graph_call` в следе не найдено",
        )
        return m
    marked = [e for e in events if e.get("kind") == "decision" and (e.get("payload") or {}).get("tool") in GATE_TOOLS]
    m.denominator = len(calls)
    m.numerator = sum(1 for e in marked if (e.get("payload") or {}).get("influenced"))
    if m.numerator > m.denominator:
        m.reason = tr(
            "core.metrics.graph_usefulness.3",
            "пометок БОЛЬШЕ, чем вызовов: {numerator} пометок общей ленты против {denominator} вызовов локального "
            "следа — доля не считается, потому что числитель и знаменатель пришли из разных источников",
            numerator=m.numerator,
            denominator=m.denominator,
        )
        return m
    m.value = m.numerator / m.denominator
    return m


def coordination_events(limit: int = 1000, svc=None) -> tuple[list[dict], str, str]:
    """События координации, причина их отсутствия и оговорка о НЕПОЛНОТЕ обхода.

    Три значения, а не два, и третье — не роскошь: «нет данных» и «данные есть, но не все» — разные
    факты, и склеивать их значило бы соврать о полноте.

    Обход идёт ПО СТРАНИЦАМ до конца ленты: один `changes(cursor=0, limit=1000)` дал бы окно самых
    СТАРЫХ событий, и при ленте длиннее лимита метрика не видела бы новейшие, а любая новая пометка
    была бы ей не видна в принципе. У обхода две аварийные половины, и каждая НАЗЫВАЕТСЯ: курсор перестал расти (ответ
    сервера, повторяющий курсор, иначе дал бы бесконечный цикл в команде отчёта) и `resync` ПЕРВОЙ страницы —
    курсор устарел относительно горизонта retention, то есть лента обрезана: оговорка пишется, а лента
    дочитывается до конца. `resync` последующих страниц не берётся: события, которые сборщик хранит ниже
    горизонта, могут занять больше страницы, и курсор следующей страницы попадает в разрыв под горизонтом —
    это артефакт обхода, а не потеря.

    Метрика только читает данные. События в общую ленту она не публикует.

    `svc` — служба координации, если вызывающий её уже держит (конформанс читает ленту своей изолированной
    схемы); без неё служба строится из окружения.

    Ловим только отказы координации (`store.coordination_errors`), а не любое исключение: широкий
    `except Exception` превратил бы опечатку в имени или сломанный импорт в честное на вид
    «координация недоступна» — подмена ошибки данными.
    Ошибка программы обязана падать громко."""
    from ..coord.service import CoordService
    from ..coord.store import coordination_errors

    if svc is None and not sdd.coord_dsn():
        # «не настроена» — не сбой и не ошибка программы, а известное состояние, и сказать это нужно
        # словами. Расширять `except` ради него нельзя — тогда под ту же ветку
        # попали бы опечатки и сломанные импорты.
        return (
            [],
            tr(
                "core.metrics.coordination_events.1",
                "координация не настроена (SDD_COORD_DSN или sdd.toml [coord].dsn)",
            ),
            "",
        )
    events: list[dict] = []
    truncated = ""
    try:
        svc = svc if svc is not None else CoordService.from_env()
        cursor, first = 0, True
        while True:
            out = svc.changes(cursor=cursor, limit=limit)
            events.extend(out.get("events", []))
            if first and out.get("resync"):
                truncated = tr(
                    "core.metrics.coordination_events.2",
                    "лента обрезана горизонтом retention (`resync`): полноты нет, счёт по доступной части",
                )
            first = False
            nxt = out.get("next_cursor")
            if not out.get("events") or nxt is None or nxt <= cursor:
                if nxt is not None and nxt <= cursor and out.get("events"):
                    truncated = tr(
                        "core.metrics.coordination_events.3",
                        "обход прекращён: курсор перестал расти на {cursor} — полноты нет, счёт по прочитанной части",
                        cursor=cursor,
                    )
                break
            cursor = nxt
    except coordination_errors() as exc:
        return (
            [],
            tr(
                "core.metrics.coordination_events.4",
                "координация недоступна ({value1})",
                value1=sdd.redact_dsn(str(exc))[:120],
            ),
            "",
        )
    return events, "", truncated


def _rev_exists(rev: str) -> bool:
    try:
        return bool(git("rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}", check=False).strip())
    except (GitError, GitMissing):
        return False


def _is_ancestor(rev: str, of: str) -> bool:
    """`merge-base --is-ancestor` отвечает кодом возврата: рефлексивно (коммит — предок самого себя)."""
    try:
        git("merge-base", "--is-ancestor", rev, of)
    except (GitError, GitMissing):
        return False
    return True


def metrics_since() -> str | None:
    """Рубеж метрики проекта — `[metrics] since` его `sdd.toml`, при каждом вызове, а не при импорте и не значением
    по умолчанию аргумента: значение по умолчанию связывается один раз при определении функции, и смена настройки
    в процессе до функции не дошла бы. Пустая строка — то же, что ключа нет."""
    value = sdd.config().get("metrics", {}).get("since")
    text = str(value).strip() if value is not None else ""
    return text or None


def since_cutoff(base: str, head: str, cutoff: str | None = None) -> tuple[str, str]:
    """Нижняя граница диапазона — рубеж метрики проекта (`metrics_since`), если он задан и годен.

    Спеку, принятую до введения метрики, нельзя считать ни «принятой с первого раза», ни обратное: данных о её
    пути у метрики нет. Поэтому такие спеки не попадают в знаменатель, а не попадают в него как удача. Возвращает
    (эффективная база, пояснение для вывода); пустое пояснение — диапазон не обрезан. Рубежа нет, он не в форме
    полного sha или его нет в клоне — обрезать нечем; о двух последних говорят `validate` и `collect`."""
    cutoff = metrics_since() if cutoff is None else cutoff
    if not cutoff or sdd.full_sha_problem(METRICS_SINCE_KEY, cutoff):
        return base, ""
    if not _rev_exists(cutoff) or not _rev_exists(base):
        return base, ""
    if not _is_ancestor(cutoff, head) or _is_ancestor(cutoff, base):
        return base, ""  # рубеж вне истории head либо запрошенная база и так не старше него
    return cutoff, (
        tr(
            "core.metrics.since_cutoff.1",
            "диапазон обрезан по введению метрики ({value1}): спеки, принятые раньше, в знаменатель не попадают",
            value1=cutoff[:SHOWN],
        )
    )


def _root_of(ref: str) -> str | None:
    """Корневой коммит истории `ref` — база умолчания, когда история короче окна. Корней несколько (слияние
    независимых историй) — берётся первый, о чём говорит пояснение в выводе."""
    try:
        roots = git("rev-list", "--max-parents=0", ref, check=False).split()
    except (GitError, GitMissing):
        return None
    return roots[0] if roots else None


DEFAULT_SPAN = 50  # сколько коммитов назад берётся база умолчания


def default_range(cwd: str | None = None) -> tuple[str | None, str | None, str | None]:
    """(база, голова, причина отсутствия) умолчания диапазона — от НАСТОЯЩЕГО remote, не от литерала.

    Умолчание не литерал `gitlab/main~50..gitlab/main`: у принимающего remote зовётся `origin` или иначе,
    литерал не разрешался бы, а сообщение винило бы git, хотя git отвечал осмысленно. Ссылку ищет общий ответчик
    `hooks.remote_default_ref`: он отдаёт ПОЛНЫЙ ref и фиксирует порядок предпочтения remote'ов,
    поэтому ответ не зависит от порядка выдачи `for-each-ref`. Второй реализации «как найти
    default-ветку» здесь не заводится."""
    ref = remote_default_ref(cwd=cwd)
    if ref is None:
        # База и голова ВСЁ РАВНО называются — тем, что искали: иначе в строке «диапазон:» встанет
        # `None..None`, хотя отсутствие ревизии не задаёт диапазон.
        want = f"refs/remotes/*/{default_branch(cwd=cwd)}"
        return (
            want,
            want,
            (
                tr(
                    "core.metrics.default_range.1",
                    "ссылки default-ветки нет ни у одного remote этого чекаута (искали {want}) — добавьте remote и сделайте "
                    "git fetch, либо задайте диапазон явно: --base <ревизия> --head <ревизия>",
                    want=want,
                )
            ),
        )
    return f"{ref}~{DEFAULT_SPAN}", ref, None


def collect(base: str | None = None, head: str | None = None) -> dict:
    no_range = None
    root_note = ""
    root_base = None
    if base is None or head is None:
        defaulted = base is None
        d_base, d_head, no_range = default_range()
        base, head = base or d_base, head or d_head
        # История короче окна умолчания: ссылка default-ветки есть, а `<ref>~N` не разрешается. Тогда база —
        # корень истории включительно, и отчёт даёт число. Совет «сделайте git fetch» здесь был бы ложью: fetch не
        # создаст недостающих коммитов. Ссылки нет вовсе — остаётся прежняя названная причина: считать не от чего.
        if defaulted and not no_range and not _rev_exists(base):
            root = _root_of(head)
            if root:
                root_note = tr(
                    "core.metrics.collect.1",
                    "история короче окна умолчания ({DEFAULT_SPAN} коммитов) — счёт от корня истории {value2}",
                    DEFAULT_SPAN=DEFAULT_SPAN,
                    value2=root[:SHOWN],
                )
                base = root_base = root
    # Ссылки нет — в git идти нечем, и `since_cutoff` тоже не о чем спрашивать: отсечку пропускаем,
    # а причину несёт `no_range` до единственного места, где показатель гасится.
    effective_base, cutoff_note = (base, None) if no_range else since_cutoff(base, head)
    since = metrics_since()
    missing_note = ""
    if since and not no_range and not sdd.full_sha_problem(METRICS_SINCE_KEY, since) and not _rev_exists(since):
        missing_note = tr(
            "core.metrics.collect.2",
            "рубеж {METRICS_SINCE_KEY}={value2} не найден в клоне — диапазон не обрезан",
            METRICS_SINCE_KEY=METRICS_SINCE_KEY,
            value2=since[:SHOWN],
        )
    shown_base = effective_base[:SHOWN] if cutoff_note else (effective_base[:SHOWN] if root_note else effective_base)
    excluded = 0
    if cutoff_note:
        try:
            excluded = first_pass_gate4(_with_root(_status_changes(base, effective_base), base, root_base)).denominator
        except (GitError, GitMissing):
            excluded = 0
    try:
        if no_range:
            raise GitError(no_range)  # не сбой git: ссылки, от которой считается диапазон, нет
        changes = _with_root(_status_changes(effective_base, head), effective_base, root_base)
        first = first_pass_gate4(changes)
    except (GitError, GitMissing) as exc:
        # негодная ревизия (shallow-клон, опечатка в --base) гасит показатели по одному, а не роняет
        # команду трейсбеком: симметрично тому, как это сделано у счётчиков по git
        # ТРИ разных факта, называть их одним нельзя: git не найден (`GitMissing`); ссылки
        # диапазона нет в чекауте (`no_range` — причина уже названа вместе с советом); git ответил
        # осмысленно, но ревизия не разрешилась (`GitError`, rc 128). У принимающего последние два
        # читались бы как «git недоступен» при живом git, и принимающий искал бы git вместо ссылки.
        changes = None
        first = Metric(
            "приёмка с первого раза",
            reason=(
                tr("core.metrics.collect.4", "git недоступен: {exc}", exc=exc)
                if isinstance(exc, GitMissing)
                else no_range
                if no_range
                else tr(
                    "core.metrics.collect.5",
                    "диапазон истории не разрешается ({effective_base}..{head}): git ответил, но такой ревизии в этом "
                    "чекауте нет — проверьте ссылку и сделайте git fetch. {exc}",
                    effective_base=effective_base,
                    head=head,
                    exc=exc,
                )
            ),
        )
    # Диапазон не вычислялся — у ВСЕХ показателей по истории одна настоящая причина. Иначе соседние показатели
    # спросили бы git заново тем же диапазоном и назвали бы причиной «git недоступен» при живом git или «ни одна
    # спека не дошла до done» о диапазоне, которого не было.
    unevaluated = first.reason if changes is None else ""
    events, why, truncated = coordination_events()
    from . import tracelog

    calls, calls_why = tracelog.read(kind="graph_call")
    graph = graph_usefulness(events, calls, calls_why)
    if why:
        graph = Metric("польза графа", reason=why, note=graph_self_reported())
    if truncated:
        # Неполнота обхода идёт в ОГОВОРКУ, а не в причину: причина означает «нет данных», а здесь
        # данные есть — неполна лента. Склеивание этих двух фактов и было бы ложью о полноте.
        graph.note = f"{graph.note} | {truncated}"
    rng = {"base": shown_base, "head": head}
    if cutoff_note:
        rng.update(
            {"requested_base": base, "since": effective_base[:SHOWN], "excluded_specs": excluded, "note": cutoff_note}
        )
    elif missing_note or root_note:
        rng["note"] = " | ".join(n for n in (root_note, missing_note) if n)
    if unevaluated:
        edits = Metric("правки после приёмки", reason=unevaluated)
        fixes = Metric("принятые спеки, которые чинили", reason=unevaluated)
    else:
        edits = edits_after_done(effective_base, head, changes)
        fixes = fix_specs_after_done(effective_base, head, changes)
    return {
        "range": rng,
        "metrics": [first.as_dict(), edits.as_dict(), fixes.as_dict(), graph.as_dict()],
        "sources": {
            "git": f"{shown_base}..{head}",
            "coordination": why or tr("core.metrics.collect.9", "события прочитаны"),
        },
    }


def run(args) -> int:
    sdd.setup_stdout()
    data = collect(args.base, args.head)
    if getattr(args, "json", False):
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    print(tr("core.metrics.run.1", "диапазон: {base}..{head}", base=data["range"]["base"], head=data["range"]["head"]))
    if data["range"].get("note"):
        # «спека жила до введения метрики» обязана быть сказана словами, а не молча вычтена
        print(
            tr(
                "core.metrics.run.2",
                "  {note}; исключено спек: {value2} (запрошено от {value3})",
                note=data["range"]["note"],
                value2=data["range"].get("excluded_specs", 0),
                value3=data["range"].get("requested_base"),
            )
        )
    for d in data["metrics"]:
        # При сборке строки из данных отчёта сохраняем пояснение note.
        # Оно сообщает читателю, как интерпретировать значение метрики.
        m = Metric(
            d["name"], d.get("value"), d["numerator"], d["denominator"], d.get("reason", ""), note=d.get("note", "")
        )
        print(f"  {m.line()}")
    print(
        tr(
            "core.metrics.run.3",
            "источники: git {git}; координация — {coordination}",
            git=data["sources"]["git"],
            coordination=data["sources"]["coordination"],
        )
    )
    # Имени файла здесь быть не может: этот код исполняется у КАЖДОГО проекта, а `docs/metrics.md` —
    # документ платформы, которого шаблон не везёт; совет указывал бы в пустоту
    # Остаётся то, что верно у любого проекта:
    # длительности и популяции описаны в документации процесса этого проекта.
    print(tr("core.metrics.run.4", "длительности шагов и их популяции описаны в документации процесса проекта"))
    return 0


def register(sub) -> None:
    p = sub.add_parser(
        "metrics", help=tr("core.metrics.register.1", "показатели процесса из истории main и событий координации")
    )
    # Умолчания НЕ литералы: имя remote у принимающего своё, и литерал `gitlab/main` не разрешался
    # `None` значит «спросить `default_range()`»,
    # и спрашивается оно в `collect`, а не здесь: регистрация парсера идёт на КАЖДОЙ команде, и git
    # в ней стоил бы вызова всем остальным.
    p.add_argument(
        "--base",
        default=None,
        help=tr("core.metrics.register.2", "начало диапазона истории (умолчание: <default-ветка remote>~50)"),
    )
    p.add_argument(
        "--head",
        default=None,
        help=tr("core.metrics.register.3", "конец диапазона истории (умолчание: default-ветка remote)"),
    )
    p.add_argument("--json", action="store_true", help=tr("core.metrics.register.4", "то же объектом"))
    p.set_defaults(func=run)


# Неизменные русские значения для старых вызовов и зеркала шаблона.
with using(Languages("ru", "ru")):
    NO_DATA = no_data()
    GRAPH_SELF_REPORTED = graph_self_reported()
