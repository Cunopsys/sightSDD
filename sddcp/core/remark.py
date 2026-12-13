"""`sdd remark add|list|resolve` — замечание ревьюера как данные.

Канал «ревьюер → автор» без посредника: замечание публикуется событием координации `remark`, состояние
собирается свёрткой (`CoordService.remarks`), доставку даёт `sdd sync`. У замечания обязательно есть
адресат, документ и состояние `open|accepted|rejected` — без состояния канал превращается в ленту, поэтому
ответов и тредов здесь нет: несогласие оформляется как `resolve --rejected --why`.

Контракт вывода общий для агентских команд: stdout — ровно один JSON, строки для человека в stderr,
rc 0 — сделано, rc 1 — отказ. Отказ при недоступной координации — именно отказ, а не «тихо принято»:
канал без доставки хуже отсутствия канала.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import re
import sys

from ..i18n import doc_text, tr
from . import common as sdd


def _now() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")


DOC_FILES = {"requirements": "requirements.md", "plan": "plan.md", "tasks": "tasks.md", "spec": "spec.md"}
REQ_RE = sdd.REQ_ROW_RE  # один ответчик на вид id требования


def _svc():
    from ..coord.service import CoordService

    return CoordService.from_env()


def _me() -> str:
    """Личность замечания — тот же ответчик, что holder лизы (`coord.service.agent_identity`);
    `git config user.name` — только запасной путь, и тогда с предупреждением (`_warn_identity`)."""
    try:
        from ..coord.service import agent_identity

        return agent_identity()[0]
    except Exception:
        return "unknown"


def _warn_identity() -> None:
    """Предупреждения к личности — в stderr: JSON в stdout не меняется, отказа нет."""
    try:
        from ..coord.service import agent_identity, identity_warnings

        for w in identity_warnings(*agent_identity()):
            print(f"[warn] {w}", file=sys.stderr)
    except Exception:
        pass


def project_doc(name: str):
    """Гейтуемый документ ПРОЕКТНОГО уровня по короткому имени — или None.

    Коллизии с id спеки нет по построению: id спеки обязан нести тип (`feat-…`, `fix-…`, `quick-…`), а
    короткие имена типа не несут, и ни одно из них не является каталогом в `specs/`. Пути считаются на
    КАЖДЫЙ вызов, а не в константе модуля: `sdd.SPECS_DIR` и `sdd.RESOURCES_DOC` подменяются в тестах и
    зависят от корня проекта.

    `agents` входит в набор потому, что `SDD/AGENTS.md` — полноправный гейтуемый документ;
    пока у него нет front matter, замечание к нему адресуемо так же, как к остальным — канал возражения не
    обязан ждать гейта."""
    paths = {
        "prd": sdd.PRD_CORE,
        "constitution": sdd.SPECS_DIR / "constitution.md",
        "architecture": sdd.SPECS_DIR / "architecture.md",
        "resources": sdd.RESOURCES_DOC,
        "agents": sdd.ROOT / "AGENTS.md",
    }
    path = paths.get((name or "").strip())
    try:
        return path if path is not None and path.exists() else None
    except OSError:
        return None


def spec_owner(spec_id: str) -> str | None:
    d = sdd.SPECS_DIR / spec_id
    try:
        return ((sdd.file_front_matter(sdd.main_doc(d)) or {}).get("owner") or None) if d.is_dir() else None
    except Exception:
        return None


def doc_path(spec_id: str, doc: str):
    """Файл документа спеки: у quick главный документ — `spec.md`, у остальных `requirements.md` и т.д.
    Возвращает None, если такого документа у спеки нет — замечание к отсутствующему документу неадресуемо."""
    d = sdd.SPECS_DIR / spec_id
    path = d / DOC_FILES.get(doc, "")
    return path if doc in DOC_FILES and path.exists() else None


def add_fingerprint(spec_id: str, by: str, doc: str, req: str, to: str, text: str) -> str:
    """Ключ идемпотентности `add`: `sha256` от всего, что различает запись, — спека, автор, документ,
    требование, адресат и ПОЛНЫЙ текст. `to` входит в ключ: сверка в `add` сравнивает и адресата, значит
    то же замечание другому адресату — другая запись, и без `to` в ключе она получала бы ложный отказ
    «под ключом лежит другое». Обрезки нет как класса ошибки: `text[:120]` склеил бы два длинных замечания
    с общим началом в одно, и второе молча терялось бы, а длинные замечания как раз и начинаются
    одинаково."""
    raw = chr(0x1F).join((spec_id, by, doc, req, to, text))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def add(spec_id: str, doc: str, text: str, req: str = "", to: str = "") -> dict:
    """Создать замечание. Проверяется всё, что делает его адресуемым: спека, документ из закрытого
    набора и наличие `req` в тексте этого документа. Номер выдаёт координация (`next_remark_id`), а не счёт
    увиденных замечаний: одновременный `add` двух ревьюеров иначе получил бы один id."""
    text = (text or "").strip()
    if not text:
        return {
            "error": tr("core.remark.add.1", "пустой текст замечания"),
            "hint": 'sdd remark add <spec> --doc plan --text "…"',
        }
    pdoc = project_doc(spec_id)
    if pdoc is None and not (sdd.SPECS_DIR / spec_id).is_dir():
        return {
            "error": tr(
                "core.remark.add.2",
                "цель '{spec_id}' не найдена: ни спеки specs/{spec_id}, ни документа проекта",
                spec_id=spec_id,
            ),
            "hint": tr(
                "core.remark.add.3",
                "спека — <type>-<slug>; документ проекта — prd|constitution|architecture|resources|agents",
            ),
        }
    if pdoc is not None:
        # У документа проекта нет набора «requirements|plan|tasks|spec»: сам документ и есть цель,
        # поэтому `doc` для него не требуется. Нумерация, состояния и `--req` — те же.
        path, doc = pdoc, doc or spec_id
    else:
        if doc not in DOC_FILES:
            return {
                "error": tr("core.remark.add.4", "doc '{doc}' не из {value2}", doc=doc, value2="|".join(DOC_FILES)),
                "hint": "--doc requirements|plan|tasks|spec",
            }
        path = doc_path(spec_id, doc)
        if path is None:
            return {
                "error": tr(
                    "core.remark.add.5",
                    "у спеки {spec_id} нет документа {value2}",
                    spec_id=spec_id,
                    value2=DOC_FILES[doc],
                ),
                "hint": tr("core.remark.add.6", "quick-спека держит всё в spec.md — используйте --doc spec"),
            }
    req = (req or "").strip()
    if req:
        if not REQ_RE.match(req):
            return {
                "error": tr("core.remark.add.7", "req '{req}' не вида REQ-NN/NFR-NN/AIQ-NN", req=req),
                "hint": "--req REQ-04",
            }
        if req not in sdd.read_text(path):
            where = (
                path.name
                if pdoc is not None
                else tr("core.remark.add.8", "{value1} спеки {spec_id}", value1=DOC_FILES[doc], spec_id=spec_id)
            )
            return {
                "error": tr("core.remark.add.9", "{req} не найден в {where}", req=req, where=where),
                "hint": tr(
                    "core.remark.add.10", "замечание к несуществующему требованию неадресуемо — проверьте номер"
                ),
            }
    by = _me()
    to = (to or "").strip() or (sdd.doc_owner(pdoc) if pdoc is not None else spec_owner(spec_id)) or by
    try:
        svc = _svc()
        rid = svc.next_remark_id(
            spec_id, idempotency_key=f"remark-id:{add_fingerprint(spec_id, by, doc, req, to, text)}"
        )
        record = {
            "id": rid,
            "spec": spec_id,
            "doc": doc,
            "req": req,
            "text": text,
            "by": by,
            "to": to,
            "state": "open",
            "at": _now(),
        }
        out = svc.emit("remark", f"spec:{spec_id}", record, idempotency_key=f"remark:{rid}:open")
        published = _published_event(svc, out.get("cursor"))
    except Exception as exc:  # канал без доставки хуже отсутствия канала
        return {
            "error": tr(
                "core.remark.add.11",
                "координация недоступна ({value1}) — замечание НЕ создано",
                value1=sdd.redact_dsn(exc),
            ),
            "hint": tr(
                "core.remark.add.12",
                "docker compose up -d coord-db; затем повторите — ключ идемпотентности защитит от дубля",
            ),
        }
    mismatch = [k for k in ("id", "text", "by", "to") if (published or {}).get(k) != record[k]]
    if mismatch:
        lying = (published or {}).get("id") or tr("core.remark.add.13", "событие не найдено")
        return {
            "error": tr(
                "core.remark.add.14", "замечание НЕ создано: под этим ключом уже лежит другое ({lying})", lying=lying
            ),
            "hint": tr(
                "core.remark.add.15",
                "тексты различаются? сообщите об этом — ключ обязан их различать; повтор той же команды вернул "
                "бы ту же запись без ошибки",
            ),
        }
    return record


def _published_event(svc, cursor) -> dict | None:
    """Что реально легло в ленту под этим курсором: `add` не считает успехом
    свою локальную запись — при дедупликации `emit` возвращает курсор СТАРОГО события, и только чтение ленты
    показывает, чьё оно. Команда верит хранилищу, а не себе."""
    try:
        page = svc.changes(int(cursor) - 1, 1)
    except (TypeError, ValueError):
        return None
    for e in page.get("events", []):
        if e.get("cursor") == cursor:
            return e.get("payload") or {}
    return None


def listing(spec_id: str | None = None, mine: bool = False, only_open: bool = False, to: str = "") -> dict:
    """Замечания как данные: `{remarks, since_cursor, orphan_resolves, filters}`.
    `since_cursor` — факт (с какого курсора собрано состояние), `orphan_resolves` — доказанная потеря
    (`resolve` без `add`). Клиент не может доказать полноту истории по доступным событиям,
    поэтому в ответе нет флага полноты."""
    who = (to or "").strip() or (_me() if mine else "")
    try:
        state = _svc().remarks(spec=spec_id)
    except Exception as exc:
        return {
            "error": tr(
                "core.remark.listing.1",
                "координация недоступна ({value1})",
                value1=sdd.redact_dsn(exc),
            ),
            "hint": "docker compose up -d coord-db",
        }
    from .approve import same_person

    rows = [
        r
        for r in state["remarks"]
        if (not who or same_person(r.get("to"), who)) and (not only_open or r.get("state") == "open")
    ]
    return {
        "remarks": rows,
        "since_cursor": state["since_cursor"],
        "orphan_resolves": state["orphan_resolves"],
        "filters": {"spec": spec_id or "", "to": who, "open": bool(only_open)},
    }


def resolve(rid: str, state: str, why: str = "") -> dict:
    """Закрыть замечание: переход только `open → accepted|rejected`, `rejected` требует `--why`
    (отклонение без причины — молчание, оформленное как решение). Строку в `journal.md` спеки пишет
    команда: событие живёт в окне retention, а журнал — навсегда. Пишет только в ветке спеки или в default-ветке
    (`journal_place`); иначе `journal: null`, причина в `journal_error` и готовая строка в `journal_line`."""
    if state not in ("accepted", "rejected"):
        return {
            "error": tr(
                "core.remark.resolve.1",
                "state '{state}' не из accepted|rejected",
                state=state,
            ),
            "hint": tr(
                "core.remark.resolve.2",
                "--accepted или --rejected --why '…'",
            ),
        }
    why = (why or "").strip()
    if state == "rejected" and not why:
        return {
            "error": tr(
                "core.remark.resolve.3",
                "--rejected требует --why",
            ),
            "hint": tr(
                "core.remark.resolve.4",
                "отклонение без причины — это молчание, а не решение",
            ),
        }
    if "#" not in rid:
        return {
            "error": tr("core.remark.resolve.5", "id '{rid}' не вида <spec>#<n>", rid=rid),
            "hint": "sdd remark list --open",
        }
    spec_id = rid.split("#", 1)[0]
    try:
        svc = _svc()
        current = {r["id"]: r for r in svc.remarks(spec=spec_id)["remarks"]}.get(rid)
    except Exception as exc:
        return {
            "error": tr(
                "core.remark.resolve.6",
                "координация недоступна ({value1}) — решение НЕ записано",
                value1=sdd.redact_dsn(exc),
            ),
            "hint": "docker compose up -d coord-db",
        }
    if current is None:
        return {
            "error": tr("core.remark.resolve.7", "замечание {rid} не найдено", rid=rid),
            "hint": "sdd remark list --spec " + spec_id,
        }
    if current.get("state") != "open":
        return {
            "error": tr(
                "core.remark.resolve.8", "замечание {rid} уже закрыто ({state})", rid=rid, state=current["state"]
            ),
            "hint": tr(
                "core.remark.resolve.9",
                "переход только open → accepted|rejected; спорное решение обсуждается в новой спеке",
            ),
        }
    record = {
        **{k: v for k, v in current.items() if k != "cursor"},
        "state": state,
        "why": why,
        "resolved_by": _me(),
        "at": _now(),
    }  # by — автор, resolved_by — закрывший
    try:
        svc.emit("remark", f"spec:{spec_id}", record, idempotency_key=f"remark:{rid}:{state}")
    except Exception as exc:
        return {
            "error": tr(
                "core.remark.resolve.10",
                "координация недоступна ({value1}) — решение НЕ записано",
                value1=sdd.redact_dsn(exc),
            ),
            "hint": "docker compose up -d coord-db",
        }
    line = None
    try:
        line = format_journal_line(record)
        reason, hint = journal_place(spec_id)
        if reason:  # решение в ленте, строка не легла в чужую историю: причина и
            return {**record, "journal": None, "journal_error": reason, "journal_line": line}  # готовая строка
        journal_line(record)
    except sdd.JournalLineRefused as exc:  # в хвосте причины — голова записи; строка НЕ записана,
        return {
            **record,
            "journal": None,  # отказ называет образец и безопасную форму, решение в ленте уже есть
            "journal_error": str(exc),
            "journal_refused": exc.reason,
            "journal_line": line,
        }
    except Exception as exc:  # решение уже в ленте, и отменить его нельзя —
        return {
            **record,
            "journal": None,  # команда не падает traceback'ом и не притворяется, что всё
            "journal_error": f"{type(exc).__name__}: {exc}",
            "journal_line": line,
        }  # прошло: оба факта в ответе
    return {**record, "journal": line, **({"journal_hint": hint} if hint else {})}


TASK_BRANCH_TAIL = r"[/-]T-\d+(?:$|[/-])"


def branch_spec(branch: str) -> str | None:
    """Спека, которой принадлежит ветка: ID стоит на границе сегментов — в начале имени
    или после `/`, дальше конец имени, `/` или `-`; из всех совпавших ID — самый длинный: `spec/quick-x-own-impl` —
    ветка `quick-x-own`, а не короче совпавшей `quick-x`. `SPECS_DIR` не читается — None, ветка чужая."""
    try:
        ids = [p.name for p in sdd.spec_dirs()]
    except OSError:
        return None
    found = [i for i in ids if re.search(rf"(?:^|/){re.escape(i)}(?:$|[/-])", branch)]
    return max(found, key=len) if found else None


def journal_place(spec_id: str) -> tuple[str | None, str | None]:
    """Где писать строку решения: `(причина отказа, подсказка)`. Строка пишется, только если
    каталог спеки есть в дереве, HEAD — ветка и ветка — default или ветка этой спеки: иначе она ложится незакоммиченной
    правкой в чужую историю (journal одной спеки в ветке другой). Подсказка при записи: default-ветка
    в режиме mr агентам не цель коммита, а ветка задачи уедет в default только с кодом — обе называют
    docs-ветку спеки."""
    if not (sdd.SPECS_DIR / spec_id).is_dir():
        # У ДОКУМЕНТА ПРОЕКТА каталога спеки нет как класса, а не «пропал»: путь тупиковый, и принимающий
        # искал бы поломку дерева вместо того, чтобы узнать, где запись решения вообще живёт.
        # Набор имён берётся у ПРОДУКТА (`project_doc`), а не вторым списком здесь.
        if project_doc(spec_id) is not None:
            return (
                tr(
                    "core.remark.journal_place.1",
                    "{spec_id} — документ проекта, а не спека: журнала у таких документов нет как класса, и строке "
                    "решения негде лежать. Решение остаётся в ленте замечаний: sdd remark list --spec {spec_id}",
                    spec_id=spec_id,
                )
            ), None
        return tr(
            "core.remark.journal_place.2",
            "каталога спеки нет в дереве ({value1})",
            value1=_rel(sdd.SPECS_DIR / spec_id),
        ), None
    from . import hooks

    cwd = str(sdd.REPO)
    try:
        branch = hooks.git("symbolic-ref", "--quiet", "--short", "HEAD", check=False, cwd=cwd).strip()
        if not branch:
            hooks.git("rev-parse", "--verify", "--quiet", "HEAD", cwd=cwd)  # не читается — GitError ниже
            return tr("core.remark.journal_place.3", "HEAD не ветка (detached)"), None
        default = hooks.default_branch(cwd)
    except Exception as exc:
        return tr(
            "core.remark.journal_place.4",
            "git недоступен или HEAD не читается ({value1}: {exc})",
            value1=type(exc).__name__,
            exc=exc,
        ), None
    docs = tr("core.remark.journal_place.5", "отдельной docs-веткой спеки (docs/{spec_id}-…)", spec_id=spec_id)
    if branch == default:
        if sdd.gates_mode() == "mr":
            return None, (
                tr(
                    "core.remark.journal_place.6",
                    "режим mr: строка записана в default-ветку {default}, а она агентам не цель коммита — перенесите "
                    "строку {docs} и MR",
                    default=default,
                    docs=docs,
                )
            )
        return None, None
    if branch_spec(branch) != spec_id:
        return tr(
            "core.remark.journal_place.7",
            "ветка {branch} не ветка спеки {spec_id} и не default-ветка {default}",
            branch=branch,
            spec_id=spec_id,
            default=default,
        ), None
    if re.search(rf"(?:^|/){re.escape(spec_id)}{TASK_BRANCH_TAIL}", branch):
        return None, (
            tr(
                "core.remark.journal_place.8",
                "ветка {branch} — ветка задачи: строка уедет в {default} только вместе с кодом задачи; решение без кода "
                "— {docs}",
                branch=branch,
                default=default,
                docs=docs,
            )
        )
    return None, None


def _rel(path) -> str:
    try:
        return path.relative_to(sdd.REPO).as_posix()
    except ValueError:
        return path.as_posix()


def format_journal_line(record: dict) -> str:
    """Текст строки исхода — один для записи и для ответа при отказе записи (`journal_line` в JSON). Текст замечания
    и причина проходят ОДИН санитайзер `common.journal_line_text` ОДИНАКОВО: многострочный текст — одна строка,
    а не первая; `splitlines()[0]` резал бы текст, а причину писал как есть — и перевод строки в `--why`
    рождал бы вторую строку журнала, то есть запись прогона."""
    first = sdd.journal_line_text(record["text"])
    why = sdd.journal_line_text(record.get("why") or "")
    tail = f" — {why}" if why else ""
    body = doc_text(
        "core.remark.format_journal_line.1",
        "{id} {state} (автор {by}, {doc}{value5}): {first}{tail}",
        id=record["id"],
        state=record["state"],
        by=record["by"],
        doc=record["doc"],
        value5=" " + record["req"] if record["req"] else "",
        first=first,
        tail=tail,
    )
    # Голова — одним сборщиком: подписант с трубой не сдвинет поля в «| evidence |».
    return sdd.journal_record(record.get("resolved_by") or _me(), "remark", body, stamp=record["at"])


def journal_line(record: dict) -> str:
    """Строка исхода в `journal.md` спеки — через `taskcmd.journal_append`, единственного писателя: тот же
    санитайзер и тот же страж головы, что у `evidence`, `process` и `integrate`; файл напрямую не пишется. Событие
    живёт в окне retention, журнал — в истории git. Где писать, решает `resolve` через `journal_place`;
    `JournalLineRefused` — цитата записи в хвосте, строка НЕ записана."""
    from .taskcmd import journal_append

    line = format_journal_line(record)
    if journal_append(record["spec"], line) is None:
        raise FileNotFoundError(
            tr("core.remark.journal_line.1", "спеки specs/{spec} нет — строка не записана", spec=record["spec"])
        )
    return line


# ------------------------------------------------------------------ CLI


def run_add(args) -> int:
    _warn_identity()
    out = add(args.spec, args.doc, args.text, args.req, args.to)
    return _emit(out, ok=lambda o: f"{o['id']} → {o['to']} ({o['doc']}{' ' + o['req'] if o['req'] else ''})")


def run_list(args) -> int:
    if args.mine:
        _warn_identity()
    out = listing(args.spec or None, args.mine, args.open, args.to)
    if "error" not in out:
        for r in out["remarks"]:
            where = f"{r['doc']}{' ' + r['req'] if r.get('req') else ''}"
            print(
                f"  {r['state']:9} {r['id']:24} {where:22} → {r['to']}: {r['text'].splitlines()[0][:70]}",
                file=sys.stderr,
            )
        if out["orphan_resolves"]:
            print(
                tr(
                    "core.remark.run_list.1",
                    "[warn] потеряны события add у замечаний: {value1} — их решения видны, а текст нет (вычищено gc)",
                    value1=", ".join(out["orphan_resolves"]),
                ),
                file=sys.stderr,
            )
        print(
            tr(
                "core.remark.run_list.2",
                "[info] состояние собрано с курсора {since_cursor}; полноту истории клиент не проверяет — доказанная "
                "потеря только в orphan_resolves",
                since_cursor=out["since_cursor"],
            ),
            file=sys.stderr,
        )
    return _emit(out, ok=lambda o: tr("core.remark.run_list.3", "замечаний: {len}", len=len(o["remarks"])))


def run_resolve(args) -> int:
    _warn_identity()
    state = "accepted" if args.accepted else "rejected"
    out = resolve(args.id, state, args.why)
    if "journal_error" in out:  # решение опубликовано, строка журнала не записана: это не
        sdd.setup_stdout()  # успех и не молчание — оба факта названы, rc требует действия
        print(json.dumps(out, ensure_ascii=False, indent=2))
        journal = _rel(sdd.SPECS_DIR / out["spec"] / "journal.md")
        reason = out.get("journal_refused")  # совет — по МАШИННОЙ причине отказа
        if reason == "head_in_tail":  # цитата записи в причине — безопасная форма
            advice = tr(
                "core.remark.run_resolve.1",
                "перепишите цитату в строке journal_line в безопасной форме (экранируйте трубы `\\|` или снимите "
                "ведущий дефис) и допишите её в {journal} в ветке спеки",
                journal=journal,
            )
        elif reason == "bad_field":  # труба/пустота в подписанте, виде или штампе — чинится имя, не цитата
            advice = tr(
                "core.remark.run_resolve.2",
                "поле головы (подписант из git user.name / .sdd/agent, вид, штамп) пусто или несёт трубу `|` — "
                "исправьте имя подписанта и допишите строку в {journal} руками в форме `- <дата> <время> | <кто> | "
                "remark | …`",
                journal=journal,
            )
        elif reason == "no_head":
            advice = tr(
                "core.remark.run_resolve.3",
                "у строки нет головы записи — соберите её как `- <дата> <время> | <кто> | remark | …` и допишите в "
                "{journal} в ветке спеки",
                journal=journal,
            )
        else:
            advice = tr(
                "core.remark.run_resolve.4",
                "допишите строку journal_line в {journal} в ветке спеки и закоммитьте; решение без кода задачи — "
                "отдельной docs-веткой спеки (docs/{spec}-…)",
                journal=journal,
                spec=out["spec"],
            )
        print(
            tr(
                "core.remark.run_resolve.5",
                "[ERROR] решение {id} → {state} ОПУБЛИКОВАНО, но строка журнала не записана ({journal_error}) — {advice}",
                id=out["id"],
                state=out["state"],
                journal_error=out["journal_error"],
                advice=advice,
            ),
            file=sys.stderr,
        )
        return 1
    rc = _emit(
        out,
        ok=lambda o: tr(
            "core.remark.run_resolve.6",
            "{id} {state}; строка в journal спеки {spec}",
            id=o["id"],
            state=o["state"],
            spec=o["spec"],
        ),
    )
    if out.get("journal_hint"):
        print(f"[warn] {out['journal_hint']}", file=sys.stderr)
    return rc


def _emit(out: dict, ok) -> int:
    sdd.setup_stdout()
    print(json.dumps(out, ensure_ascii=False, indent=2))  # stdout — ровно один JSON
    if "error" in out:
        print(f"[ERROR] {out['error']}" + (f" — {out['hint']}" if out.get("hint") else ""), file=sys.stderr)
        return 1
    print(f"[info] {ok(out)}", file=sys.stderr)
    return 0


def register(sub) -> None:
    p = sub.add_parser(
        "remark", help=tr("core.remark.register.1", "замечание ревьюера как данные: add | list | resolve")
    )
    s = p.add_subparsers(dest="remark_cmd", required=True)
    a = s.add_parser("add", help=tr("core.remark.register.2", "создать замечание к документу спеки или проекта"))
    a.add_argument(
        "spec",
        help=tr(
            "core.remark.register.3", "<spec-id> ИЛИ документ проекта: prd|constitution|architecture|resources|agents"
        ),
    )
    # `--doc` обязателен только у спеки: у документа проекта сам документ и есть цель,
    # и требовать для него выбор из набора спековых документов значило бы требовать бессмыслицу.
    a.add_argument(
        "--doc",
        default="",
        choices=sorted(DOC_FILES) + [""],
        help=tr("core.remark.register.4", "документ спеки (для документа проекта не нужен)"),
    )
    a.add_argument(
        "--req", default="", help=tr("core.remark.register.5", "REQ-NN/NFR-NN, к которому относится замечание")
    )
    a.add_argument("--text", required=True, help=tr("core.remark.register.6", "текст замечания"))
    a.add_argument("--to", default="", help=tr("core.remark.register.7", "адресат (по умолчанию — owner спеки)"))
    a.set_defaults(func=run_add)
    ls = s.add_parser("list", help=tr("core.remark.register.8", "замечания как данные"))
    ls.add_argument("--spec", default="", help=tr("core.remark.register.9", "только этой спеки"))
    ls.add_argument(
        "--mine",
        action="store_true",
        help=tr(
            "core.remark.register.10",
            "адресованные мне (личность агента: SDD_HOLDER, .sdd/agent, SDD_AGENT; иначе git config)",
        ),
    )
    ls.add_argument("--open", action="store_true", help=tr("core.remark.register.11", "только открытые"))
    ls.add_argument("--to", default="", help=tr("core.remark.register.12", "адресованные этому агенту"))
    ls.set_defaults(func=run_list)
    r = s.add_parser("resolve", help=tr("core.remark.register.13", "закрыть замечание решением"))
    r.add_argument("id", help="<spec>#<n>")
    g = r.add_mutually_exclusive_group(required=True)
    g.add_argument("--accepted", action="store_true", help=tr("core.remark.register.14", "учтено"))
    g.add_argument("--rejected", action="store_true", help=tr("core.remark.register.15", "отклонено (требует --why)"))
    r.add_argument("--why", default="", help=tr("core.remark.register.16", "обоснование (обязательно для --rejected)"))
    r.set_defaults(func=run_resolve)
