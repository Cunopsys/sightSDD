"""`sdd task done <spec-id>#T-NN [--undo] [--force] [--check] [--ref REF]` — отметка задачи в tasks.md на main (шаг интегратора);
`sdd task journal <spec-id> [--ref REF]` — дозапись journal.md строками коммитов спеки;
`sdd task evidence <spec-id> "<suite> <результат>" [--who]` — строка прогона в journal.md (её требует gate4).

Отметка требует связи с работой под координацией: хотя бы один коммит спеки, достижимый из `--ref`
(по умолчанию HEAD = `main` интегратора), несёт трейлер `Lease: <uuid>`, равный `lease_id` события
`released{outcome: done}` по `task:<spec>#T-NN` (`done_lease_ids`). Ритуал claim → release без коммита
под этим lease'ом → отказ. «Коммиты спеки» = коммиты с трейлером `spec: <id>`
∪ коммиты, трогающие `SDD/specs/<id>/`; из сообщения берутся все `Lease:` (`hooks.LEASE_RE`).
Источник lease'ов — только события: за горизонтом retention (`gc --days`) сверка невозможна → отказ.
`--force` — без проверки, со строкой в journal.md. `--check` — только проверка, tasks.md не меняется.
journal.md — производные данные: строки `дата | автор | hash | subject` для коммитов
спеки дописывает `journal_sync` при `task done` (и `sdd approve gate4`) в тот же docs-коммит интегратора;
post-commit хук журнал не пишет, второй коммит на задачу не нужен. Ручные строки (evidence, `--force`) не трогаются.

Агенты не правят tasks.md в ветках задач: факт завершения
до merge живёт в координации (`completed`), после merge интегратор ставит `[x]` этой командой
и коммитит (docs-only коммит, `spec:` не требуется).
"""

from __future__ import annotations

import os
import re
import sys
from collections.abc import Callable, Iterator
from functools import cache
from pathlib import Path

from ..i18n import Languages, doc_text, languages, tr, using
from . import common as sdd


def hint() -> str:
    return tr("core.taskcmd.module.1", "--force с пометкой в journal")


def journal_header() -> str:
    return doc_text(
        "core.taskcmd.module.2",
        "# Journal — {ref}\n"
        "\n"
        "> Журнал коммитов спеки: строки дописывает интегратор (`sdd task done` / `sdd approve gate4` / `sdd task "
        "journal`).\n"
        "> Формат: дата | автор | hash | сообщение\n"
        "\n",
    )


JOURNAL_LINE_RE = re.compile(r"^- [^|\n]+\| [^|\n]+\| `([0-9a-f]{7,40})` \|", re.M)  # только формат строки журнала


def _rc() -> str:
    """Корень репозитория для git-вызовов — не зависит от cwd процесса."""
    return str(sdd.REPO)


# Уточнение перед T-NN принадлежит ровно одному упоминанию на той же строке. Номер задачи
# сравнивается целиком: T-1 и T-10 различны, REVERT-03 не называет задачу.
TASK_REF_RE = re.compile(
    r"(?<![0-9A-Za-z_-])(?:spec/(?P<branch>[a-z0-9-]+)/|(?P<target>[a-z0-9-]+)#|"
    r"(?P<word>[a-z0-9-]+)[ \t]+)?(?P<task>T-\d+)(?![0-9A-Za-z_-])"
)


def _task_refs(text: str, spec_id: str, read_seq: Callable[[], str | None]) -> Iterator[str]:
    """Голый номер относится к текущей спеке. Чужая квалифицированная ссылка её не подтверждает."""
    for match in TASK_REF_RE.finditer(text):
        explicit = match["branch"] or match["target"]
        if explicit and explicit != spec_id:
            continue
        word = match["word"]
        if word:
            if word.isdigit() and word != read_seq():
                continue
            if sdd.parse_spec_id(word) and word != spec_id:
                continue
        yield match["task"]


def spec_commit_leases(spec_id: str, ref: str = "HEAD") -> dict:
    """Коммиты спеки, достижимые из ref: трейлер `spec: <id>` ∪ правки `SDD/specs/<id>/`; все их `Lease:`.
    → {"commits": n, "leases": [uuid…] (lower, порядок первого появления), "by_commit": {hash: [uuid…]},
       "meta": {hash: {ct, author, date, subject}}, "tasks_by_commit": {hash: [T-NN…]},
       "order": [hash…] (хронологически по committer date)}.

    `tasks_by_commit[sha]` — номера задач, которые называет коммит (тема, тело или трейлер ветки
    `spec/<id>/T-NN`). Нужны спековому уровню сверки: спековая лиза покрывает несколько задач одним UUID,
    и без привязки «этот коммит — про эту задачу» одна `released(done)` закрывала бы все задачи спеки
    разом, включая нетронутые. Тело коммита разбирается и ради `Lease:`, и ради номеров задач.

    Ключ ОТДЕЛЬНЫЙ, а не поле внутри `meta`: формат `spec_commit_leases` не меняется, потому что его разбирают
    `task done`/`journal_sync`/`integrate`, и номера поэтому лежат отдельным ключом. Ослаблять соглашение
    о формате ради своего поля нельзя, когда есть совместимое место: `--format` тоже не меняется."""
    from . import gates, hooks

    @cache
    def read_seq() -> str | None:
        # Числовую ссылку сверяем по той же ревизии, что и коммиты. Без номера
        # в документе такие ссылки не подтверждают задачу, остальные формы независимы.
        path = sdd.main_doc(sdd.SPECS_DIR / spec_id).relative_to(sdd.REPO).as_posix()
        try:
            text = gates.blob(ref, path, cwd=_rc())
        except (hooks.GitError, hooks.GitMissing):
            return None
        return (sdd.parse_front_matter(text) or {}).get("seq")

    fmt = "--format=%x1e%H%x1f%ct%x1f%an <%ae>%x1f%ad%x1f%s%x1f%B"
    specs_rel = sdd.SPECS_DIR.relative_to(sdd.REPO).as_posix()
    date = "--date=format:%Y-%m-%d %H:%M"
    by_trailer = hooks.git(
        "log",
        ref,
        date,
        "--regexp-ignore-case",
        f"--grep=^spec:[[:space:]]*{re.escape(spec_id)}[[:space:]]*$",
        fmt,
        cwd=_rc(),
    )
    by_path = hooks.git("log", ref, date, fmt, "--", f"{specs_rel}/{spec_id}/", cwd=_rc())
    by_commit: dict[str, list[str]] = {}
    prev_by_commit: dict[str, list[str]] = {}
    meta: dict[str, dict] = {}
    tasks_by_commit: dict[str, list[str]] = {}
    for out in (by_trailer, by_path):
        for rec in out.split("\x1e"):
            if rec.count("\x1f") < 5:
                continue
            sha, ct, author, when, subject, body = rec.split("\x1f", 5)
            sha = sha.strip()
            if sha and sha not in by_commit:
                by_commit[sha] = [x.lower() for x in hooks.LEASE_RE.findall(body)]
                # Трейлер предшественника — отдельным ключом, а не в общий пул `Lease:`: сверка
                # обязана различать закрытую лизу и её предшественника, иначе цепочка подразумевается
                prev_by_commit[sha] = [x.lower() for x in hooks.PREV_LEASE_RE.findall(body)]
                # `%B` — всё сообщение целиком, тема в нём уже есть; склейка с `subject` лишь страхует формат.
                # Дубли убираем, порядок сохраняем: коммит может назвать T-01 и в теме, и в трейлере ветки.
                tasks_by_commit[sha] = list(dict.fromkeys(_task_refs(f"{subject}\n{body}", spec_id, read_seq)))
                meta[sha] = {
                    "ct": int(ct or 0),
                    "author": author.strip(),
                    "date": when.strip(),
                    "subject": subject.strip(),
                }
    leases: list[str] = []
    for ids in by_commit.values():
        leases.extend(x for x in ids if x not in leases)
    try:  # порядок графа (родители раньше потомков), а не committer date: коммиты в одну секунду не путаются
        walk = hooks.git("rev-list", "--reverse", "--topo-order", ref, cwd=_rc()).split()
        order = [s for s in walk if s in by_commit]
        order += sorted((s for s in by_commit if s not in set(order)), key=lambda s: (meta[s]["ct"], s))
    except Exception:
        order = sorted(by_commit, key=lambda s: (meta[s]["ct"], s))
    prev: list[str] = []
    for ids in prev_by_commit.values():
        prev.extend(x for x in ids if x not in prev)
    return {
        "commits": len(by_commit),
        "leases": leases,
        "by_commit": by_commit,
        "meta": meta,
        "tasks_by_commit": tasks_by_commit,
        "order": order,
        "prev": prev,
        "prev_by_commit": prev_by_commit,
    }


def last_code_commit(spec_id: str, ref: str = "HEAD", index: HistoryIndex | None = None) -> dict | None:
    """`{sha, date}` последнего коммита спеки, меняющего КОД (от него считается свежесть evidence).
    «Код» — одно определение с хуком commit-msg: путь, для которого
    `hooks.is_docs_or_config(path, hooks.exempt_prefixes())` ложно; документы процесса (`[hooks] doc_prefixes` проекта — у
    платформы `SDD/` и `docs/`, по умолчанию только `SDD/`) и корневые конфиги кодом не считаются: иначе коммит в `docs/future.md`
    с трейлером спеки стал бы «последним кодовым» (ложное «прогон старше кода»). Отдельный `git log`: формат
    `spec_commit_leases` (\\x1e/\\x1f) парсят `task done`/`journal_sync`/`integrate`, его трогать нельзя. Только
    коммиты с трейлером `spec: <id>` (кодовые всегда его несут); нет таких/нет git → None."""
    # С графом прогона (`HistoryIndex`) ответ — из памяти и файлов немногих новейших трейлерных коммитов. Вопрос,
    # которого граф не решает по построению (перечень — у `HistoryIndex`), задаётся тем же вызовом git, что и без
    # графа, и граф запоминает ответ до конца прогона. Сбой git в графе — `HistoryIndexError` наружу: повтор
    # вопроса вызовом git спрятал бы сбой.
    if index is not None:
        answer = index.last_code_commit(spec_id, ref)
        if answer is index.UNANSWERED:
            answer = index.remember_last_code_commit(spec_id, ref, last_code_commit(spec_id, ref))
        return answer
    from . import hooks

    prefixes = hooks.exempt_prefixes()
    out = hooks.git(
        "log",
        ref,
        "--regexp-ignore-case",
        f"--grep=^spec:[[:space:]]*{re.escape(spec_id)}[[:space:]]*$",
        "--format=%x1e%ct%x1f%cd%x1f%H",
        "--date=format:%Y-%m-%d",
        "--name-only",
        cwd=_rc(),
    )
    best: tuple[int, str, str] | None = None
    for rec in out.split("\x1e"):
        if "\x1f" not in rec:
            continue
        head, _, files = rec.partition("\n")
        ct, _, rest = head.partition("\x1f")
        date, _, sha = rest.partition("\x1f")
        code = [f.strip() for f in files.splitlines() if f.strip() and not hooks.is_docs_or_config(f.strip(), prefixes)]
        if code and (best is None or int(ct or 0) > best[0]):
            best = (int(ct or 0), date.strip(), sha.strip())
    return {"date": best[1], "sha": best[2]} if best else None


def code_commits_outside(
    spec_id: str, run_sha: str, ref: str = "HEAD", index: HistoryIndex | None = None
) -> list[dict]:
    """Кодовые коммиты спеки, достижимые из `ref` и НЕ достижимые из `run_sha` — то есть тот код, которого
    в прогоне не было.

    Полный `sdd validate` может несколько раз вызвать проверку с одной и той же тройкой
    (spec, run_sha, ref). Кеш на время процесса опасен. Даже при неизменных аргументах
    между двумя проверками могут появиться коммиты и `ref` будет указывать на другую ревизию.
    В этом случае кеш вернул бы устаревший `ok` вместо `stale`.
    Для проверки ключа пришлось бы каждый раз получать SHA ссылки через git либо сбрасывать
    кеш во всех местах, где меняется дерево. Поэтому результат между вызовами не сохраняется.

    Заменяет вопрос «последний кодовый коммит — предок прогона?» на «есть ли кодовый коммит ВНЕ прогона?».
    Вопрос про один последний по `%ct` коммит зависел бы от часов: кодовый коммит, не вошедший в прогон, был бы
    виден, только если он самый поздний. Два одинаковых графа, различающиеся лишь временами коммитов, давали бы
    `ok` и `stale` при одном и том же непроверенном коде.

    Диапазон берётся БЕЗ `--ancestry-path`: иначе боковая ветка, влитая после прогона, проходит молча —
    причина записана у соседа (`gates.gate4_reset_problems`), решающего ту же задачу для гейта.

    Merge-коммиты диапазона обрабатываются отдельно: `git log --name-only` не печатает их файлов, и такой
    коммит считался бы бескодовым, даже когда приносит файл, которого нет ни в одном родителе (evil merge).
    Ответчик тут ОДИН и общий — `hooks.merge_own_files` (обёртку `gates.merges_with_own_files`
    здесь НЕ зовём: она сама перебирает все merge диапазона без фильтра по трейлеру и навязывает
    дорогой порядок); своего разбора
    merge здесь нет и быть не должно. Трейлер спеки обязателен и для merge: без него чужой evil merge в
    диапазоне делал бы прогон этой спеки несвежим.

    «Код» — тот же предикат, что у `last_code_commit` и у хука commit-msg.
    """
    # С графом прогона (`HistoryIndex`) диапазон и трейлеры — из памяти, файлы — одним вызовом по коммитам спеки
    # из диапазона. Время жизни графа — один прогон, его держит вызывающий, поэтому новые коммиты между
    # вопросами разных прогонов граф не прячет. Вопрос, которого граф не решает по построению (перечень — у
    # `HistoryIndex`), задаётся тем же вызовом git, что и без графа. Сбой git в графе — `HistoryIndexError`
    # наружу.
    if index is not None:
        answer = index.code_commits_outside(spec_id, run_sha, ref)
        if answer is index.UNANSWERED:
            answer = code_commits_outside(spec_id, run_sha, ref)
        return answer
    from . import hooks

    prefixes = hooks.exempt_prefixes()
    rng = f"{run_sha}..{ref}"
    out: dict[str, dict] = {}
    # ОДИН запрос на оба вида коммитов: merge опознаётся по числу родителей в `%P`. Два запроса
    # (обычные плюс `--merges`) вдвое умножили бы число процессов git, а их цена здесь и есть предмет:
    # предикат зовётся много раз за полный `sdd validate`.
    log = hooks.git(
        "log",
        rng,
        "--regexp-ignore-case",
        f"--grep=^spec:[[:space:]]*{re.escape(spec_id)}[[:space:]]*$",
        "--format=%x1e%cd%x1f%H%x1f%P",
        "--date=format:%Y-%m-%d",
        "--name-only",
        cwd=_rc(),
    )
    for rec in log.split("\x1e"):
        if "\x1f" not in rec:
            continue
        head, _, files = rec.partition("\n")
        date, _, rest = head.partition("\x1f")
        sha, _, parents = rest.partition("\x1f")
        sha, date = sha.strip(), date.strip()
        if not sha:
            continue
        if len(parents.split()) > 1:
            # merge: его файлов `--name-only` не печатает, поэтому спрашиваем ОБЩИЙ ответчик
            # `hooks.merge_own_files` — и только для тех merge, что уже отобраны тем же `--grep` по
            # трейлеру. Обратный порядок (все merge диапазона, фильтр после) звал бы
            # `git show --remerge-diff` на каждый merge диапазона; здесь — только на отобранные.
            code = [f for f in hooks.merge_own_files(sha) if not hooks.is_docs_or_config(f, prefixes)]
            if code:
                out[sha] = {"sha": sha, "date": date, "files": code, "merge": True}
            continue
        code = [f.strip() for f in files.splitlines() if f.strip() and not hooks.is_docs_or_config(f.strip(), prefixes)]
        if code:
            out[sha] = {"sha": sha, "date": date, "files": code, "merge": False}
    return sorted(out.values(), key=lambda c: c["date"])


CODE_FP_RE = sdd.EVIDENCE_CODE_RE
NO_BLOB = "-"
"""Blob файла, которого нет: удалённый файл входит в отпечаток, и его удаление — изменение кода."""
_BLOB_BATCH = 200  # путей на один вызов git: длина командной строки Windows ограничена


def spec_code_files(spec_id: str, rev: str) -> set[str]:
    """Кодовые файлы, которые трогали коммиты спеки в истории `rev`. «Коммит спеки» и «код» — те же, что у
    `code_commits_outside`: трейлер `spec: <id>`, предикат хука `is_docs_or_config` с `exempt_prefixes`, у слияний —
    собственные файлы (`hooks.merge_own_files`), потому что `--name-only` их не печатает."""
    from . import hooks

    prefixes = hooks.exempt_prefixes()
    log = hooks.git(
        "-c",
        "core.quotepath=off",
        "log",
        rev,
        "--regexp-ignore-case",
        f"--grep=^spec:[[:space:]]*{re.escape(spec_id)}[[:space:]]*$",
        "--format=%x1e%H%x1f%P",
        "--name-only",
        cwd=_rc(),
    )
    files: set[str] = set()
    for rec in log.split("\x1e"):
        if "\x1f" not in rec:
            continue
        head, _, names = rec.partition("\n")
        sha, _, parents = head.partition("\x1f")
        paths = hooks.merge_own_files(sha.strip()) if len(parents.split()) > 1 else names.splitlines()
        files.update(f.strip() for f in paths if f.strip() and not hooks.is_docs_or_config(f.strip(), prefixes))
    return files


def _blobs(paths: list[str], rev: str | None) -> dict[str, str]:
    """Blob каждого пути: в ревизии — из её дерева, в рабочем дереве — содержимое на диске, хешированное так же, как
    `git add` (фильтры и `.gitattributes` пути). Пути нет — `NO_BLOB`."""
    from . import hooks

    out = {p: NO_BLOB for p in paths}
    for i in range(0, len(paths), _BLOB_BATCH):
        chunk = paths[i : i + _BLOB_BATCH]
        if rev is not None:
            listing = hooks.git("-c", "core.quotepath=off", "ls-tree", "-r", "-z", rev, "--", *chunk, cwd=_rc())
            for entry in listing.split("\0"):
                meta, _, path = entry.partition("\t")
                parts = meta.split()
                if path and len(parts) == 3 and parts[1] == "blob":
                    out[path] = parts[2]
            continue
        present = [p for p in chunk if (Path(_rc()) / p).is_file()]
        if present:
            shas = hooks.git("hash-object", "--", *present, cwd=_rc()).split()
            if len(shas) != len(present):
                raise RuntimeError(
                    tr(
                        "core.taskcmd._blobs.1",
                        "hash-object вернул {len} хешей на {len_2} путей",
                        len=len(shas),
                        len_2=len(present),
                    )
                )
            out.update(zip(present, shas, strict=True))
    return out


def code_fingerprint(spec_id: str, rev: str | None = None) -> dict:
    """Отпечаток кода спеки — ОДИН ответчик у записи строки прогона, переноса штампа и приёмки.

    Отпечаток — первые 12 hex sha256 по отсортированным парам «путь, blob» множества S. S — кодовые файлы, которые
    трогали коммиты спеки в истории ревизии (`spec_code_files`). `rev=None` — рабочее дерево, то есть то, что читал
    прогон: S берётся из истории HEAD, к нему добавляются кодовые файлы с незакоммиченной правкой (изменённые
    относительно HEAD и неотслеживаемые не из `.gitignore`), blob — содержимое на диске. Иначе — ревизия `rev` и её
    blob'ы. Сравнивается содержимое, а не история: после rebase кодовые коммиты спеки другие, а код тот же.

    → `{"fp", "files", "uncommitted"}` или `{"error"}`: сбой git — ошибка, а не отпечаток, иначе сравнение с ним
    отвечало бы «равен» или «различен» на непрочитанном коде."""
    import hashlib

    from . import hooks

    try:
        files = spec_code_files(spec_id, rev or "HEAD")
        uncommitted: list[str] = []
        if rev is None:
            prefixes = hooks.exempt_prefixes()
            changed = hooks.git("-c", "core.quotepath=off", "diff", "--name-only", "HEAD", cwd=_rc()).splitlines()
            new = hooks.git(
                "-c", "core.quotepath=off", "ls-files", "--others", "--exclude-standard", cwd=_rc()
            ).splitlines()
            uncommitted = sorted(
                {f.strip() for f in changed + new if f.strip() and not hooks.is_docs_or_config(f.strip(), prefixes)}
            )
            files |= set(uncommitted)
        ordered = sorted(files)
        blobs = _blobs(ordered, rev)
    except Exception as exc:
        return {
            "error": tr(
                "core.taskcmd.code_fingerprint.1",
                "отпечаток кода спеки не снят: {value1}",
                value1=sdd.redact_dsn(exc) or exc.__class__.__name__,
            )
        }
    text = "\n".join(f"{p}\0{blobs[p]}" for p in ordered)
    return {"fp": hashlib.sha256(text.encode("utf-8")).hexdigest()[:12], "files": ordered, "uncommitted": uncommitted}


def evidence_transfers(spec_id: str) -> list[dict]:
    """Перенесённые строки прогона, которые судит приёмка: последняя строка каждого набора с пометкой «перенос с @…».
    Отпечаток кода на штампе считается заново (`code_fingerprint`), поэтому «код тот же» — замер, а не слово строки.
    → `[{suite, origin, stamp, same, detail}]`; `same` — None, если сверить нечем (нет токена или отпечаток не снят)."""
    spec_dir = sdd.SPECS_DIR / spec_id
    out: list[dict] = []
    for suite in sdd.RUN_SUITES:
        latest = sdd.latest_evidence(spec_dir, (suite,))
        body = (latest or {}).get("detail") or ""
        moved = sdd.EVIDENCE_TRANSFER_RE.search(body)
        if not moved or not latest.get("sha"):
            continue
        token = CODE_FP_RE.search(body)
        at = (
            code_fingerprint(spec_id, rev=latest["sha"])
            if token
            else {
                "error": tr(
                    "core.taskcmd.evidence_transfers.1",
                    "в строке нет отпечатка кода",
                )
            }
        )
        same = (at["fp"] == token.group("fp")) if token and "fp" in at else None
        out.append(
            {
                "suite": suite,
                "origin": moved.group("sha"),
                "stamp": latest["sha"],
                "same": same,
                "detail": at.get("error"),
            }
        )
    return out


def transfer_line(t: dict) -> str:
    """Строка о переносе для `sdd dod` и записи gate4: откуда и куда перенесён штамп и что сказала сверка кода."""
    verdict = (
        tr(
            "core.taskcmd.transfer_line.1",
            "отпечаток кода тот же",
        )
        if t["same"]
        else tr(
            "core.taskcmd.transfer_line.2",
            "отпечаток кода ДРУГОЙ",
        )
        if t["same"] is False
        else tr("core.taskcmd.transfer_line.3", "отпечаток кода не сверен: {detail}", detail=t["detail"])
    )
    return tr(
        "core.taskcmd.transfer_line.4",
        "прогон {suite} перенесён с @{origin} на @{stamp}, {verdict}",
        suite=t["suite"],
        origin=t["origin"],
        stamp=t["stamp"],
        verdict=verdict,
    )


# Строка трейлера `spec: <id>` — тот же ответ, что у `git log --grep=^spec:[[:space:]]*<id>[[:space:]]*$
# --regexp-ignore-case` под `LC_ALL=C` (`hooks.GIT_ENV`). git сверяет сообщение построчно, и `re.M` даёт те же
# границы строки. Регистр локаль C сворачивает только в ASCII: `re.A` — для слова `spec:` (иначе длинная s U+017F
# совпала бы с «s»), `_ASCII_LOWER` — для имени спеки (иначе знак Кельвина U+212A совпал бы с «k»).
# Класс — `[[:space:]]` локали C без перевода строки: внутри одной строки перевода строки не бывает.
_TRAILER_LINE_RE = re.compile(r"^spec:[ \t\r\f\v]*(.*?)[ \t\r\f\v]*$", re.A | re.I | re.M)
_ASCII_LOWER = str.maketrans("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz")

# Байты, которые `git log --name-only` без `-z` печатает в C-кавычках (`quote.c`, `cq_lookup`): управляющие, `"`,
# `\` и DEL — всегда, байты от 0x80 — при `core.quotePath` (по умолчанию да). Здесь — короткие формы вида `\t`,
# остальные байты идут восьмеричной формой `\ooo`.
_CQ_SHORT = {0x07: "a", 0x08: "b", 0x09: "t", 0x0A: "n", 0x0B: "v", 0x0C: "f", 0x0D: "r", 0x22: '"', 0x5C: "\\"}


def _cq_must_quote(b: int, quote_path: bool) -> bool:
    return b < 0x20 or b in (0x22, 0x5C, 0x7F) or (b >= 0x80 and quote_path)


class HistoryIndexError(RuntimeError):
    """git не ответил на вопрос графа прогона: отказ, таймаут, git не найден, выдача не в ожидаемой форме.

    Вопрос к истории этого прогона тогда не решить, и читатель отвечает своим исходом сбоя git, а не повторяет
    вопрос вызовом git на каждую спеку: повтор спрятал бы сбой и вернул цену, ради которой граф строится.
    `missing` — git не найден (исход `no_git`); остальное — история не прочитана (`merge_unreadable`)."""

    def __init__(self, message: str, missing: bool = False):
        super().__init__(message)
        self.missing = missing


def merge_heads(cwd: str | None = None) -> list[str]:
    """Головы идущего слияния — то же чтение `MERGE_HEAD`, что у `hooks.merge_revision`; слияния нет — пусто.

    Они входят в набор ссылок графа прогона и в родители его синтетической ревизии слияния: без них граф не
    видел бы вторую сторону слияния, которую видит ревизия `hooks.merge_revision`."""
    from . import hooks

    path = hooks.git("rev-parse", "--git-path", "MERGE_HEAD", check=False, cwd=cwd).strip()
    if not path:
        return []
    merge_head = Path(path)
    if not merge_head.is_absolute() and cwd is not None:
        merge_head = Path(cwd) / merge_head
    if not merge_head.is_file():
        return []
    return merge_head.read_text(encoding="utf-8").split()


class HistoryIndex:
    """Граф коммитов одного прогона: один безфайловый `git log -z` по набору ссылок, ответы — из памяти.

    Набор ссылок: HEAD, головы `MERGE_HEAD`, базы MR, граница истории. База, недостижимая из HEAD (локальная
    ветка позади удалённой), входит набором, а не выводится из HEAD. Каждая ссылка называет существующий
    коммит: неразрешимая ссылка роняет проход, поэтому границу, которой нет в клоне, вызывающий не передаёт.

    Выдача git читается NUL-разделённой: тело коммита может содержать любой байт, кроме NUL, и
    разделитель-символ внутри текста разорвал бы запись вместе с её трейлерами. Предки — битовые множества,
    посчитанные от родителей к детям, пока граф не длиннее `ANCESTRY_LIMIT`.

    Файлы читаются только у трейлерных коммитов, без которых ответ не построить, вызовом
    `git log -z --no-walk=unsorted --stdin --name-only` — та же семантика, что у обхода с `--name-only`:
    переименования по настройке, у слияний файлов нет. Их число следует работе спек, а не длине истории.

    Состояния вне прогона нет: граф — объект вызывающего, и всё, что граф запомнил, уходит вместе с ним.

    Сбой git (отказ, таймаут, git не найден, выдача не в форме) — `HistoryIndexError`; после него каждый шаг,
    которому нужен git, поднимает тот же сбой. `UNANSWERED` — вопрос, которого граф не решает по построению:
    ревизии или коммита прогона нет в графе (граф длиннее `ANCESTRY_LIMIT` не знает ни одной ревизии),
    `@sha` не разрешилось, имя спеки вне правила имени (`_literal_name`), вопрос о диапазоне в истории с
    перекосом часов (`skewed`), у кодовых кандидатов `last_code_commit` один `%ct` (ответ тогда — первый из них
    в порядке выдачи `git log <ref>`, и этот вопрос граф отдаёт git). Его вызывающий задаёт тем же вызовом git,
    что и без графа; `post_cutover` и `outside_bases` на такой вопрос отвечают None."""

    UNANSWERED = object()
    PORTIONS = (4, 16)  # затем остаток: не больше трёх чтений файлов для ревизии вопроса
    # Предки — по битовому множеству на коммит, и каждое длиной до числа коммитов графа: память растёт квадратом
    # этого числа (≈ n²/7.5 байт: граф на пределе ниже — около 120 МБ). Граф длиннее предела предков не считает.
    ANCESTRY_LIMIT = 30_000
    # Свой предел ожидания: зависший git не держит коммит бесконечно. Предел `hooks.git` рассчитан на один
    # вызов на спеку, а не на проход по всей истории на нагруженной машине.
    TIMEOUT = 300.0
    _MORE = object()
    _TIE = object()

    def __init__(
        self,
        head: str = "HEAD",
        *,
        merge_heads=(),
        bases=(),
        boundary: str | None = None,
        cwd: str | None = None,
        population=(),
        run_shas=None,
        timeout: float | None = None,
    ):
        """`head` — ревизия вопросов о HEAD; `merge_heads`, `bases`, `boundary` — остальной набор ссылок.
        `population` — спеки прогона: порция файлов берётся сразу по всем, у кого есть трейлерные коммиты.
        `run_shas` — все `@sha` прогона (или функция, которая их отдаёт): они разрешаются одним вызовом при
        первом вопросе о любом из них."""
        from . import hooks

        self.cwd = _rc() if cwd is None else str(cwd)
        self.timeout = self.TIMEOUT if timeout is None else timeout
        self.broken: HistoryIndexError | None = None
        self.calls = {"pass": 0, "files": 0, "files_named": 0, "batch_check": 0, "merge_files": 0}
        self.prefixes = hooks.exempt_prefixes()
        self.merge_heads = [h for h in merge_heads if h]
        if not sdd.FULL_SHA_RE.fullmatch(head):
            out = self._git("rev-parse", "--verify", f"{head}^{{commit}}").decode("ascii", "replace").strip()
            if not sdd.FULL_SHA_RE.fullmatch(out):
                raise self._fail(
                    tr(
                        "core.taskcmd.__init__.1",
                        "rev-parse {head}: ответ не в форме ({value2!r})",
                        head=head,
                        value2=out[:60],
                    )
                )
            head = out
        tips = list(dict.fromkeys(t for t in (head, *self.merge_heads, *bases, boundary) if t))
        # `--no-show-signature`: проверка подписей (`log.showSignature`) печатала бы свой текст между записями.
        out = self._git(
            "log", "-z", "--no-show-signature", "--format=%H%n%P%n%ct%n%cd%n%B", "--date=format:%Y-%m-%d", *tips, "--"
        )
        self.calls["pass"] += 1
        self.sha: list[str] = []
        self.parents_sha: list[list[str]] = []
        self.ct: list[int] = []
        self.date: list[str] = []
        self.msg: list[str] = []
        records = out.decode("utf-8", "replace").split("\0")
        if records and records[-1] == "":
            records.pop()
        for rec in records:
            parts = rec.split("\n", 4)
            if len(parts) < 5 or not sdd.FULL_SHA_RE.fullmatch(parts[0]) or not parts[2].isdigit():
                raise self._fail(
                    tr("core.taskcmd.__init__.2", "проход истории: запись не в форме ({value1!r})", value1=rec[:60])
                )
            sha, parents, ct, date, body = parts
            self.sha.append(sha)
            self.parents_sha.append(parents.split())
            self.ct.append(int(ct))
            self.date.append(date)
            self.msg.append(body)
        self.pos = {s: i for i, s in enumerate(self.sha)}
        if head not in self.pos:
            raise self._fail(
                tr("core.taskcmd.__init__.3", "проход истории: нет записи HEAD {value1}", value1=head[:12])
            )
        self.head = self.pos[head]
        # Родители вне графа (граница мелкого клона) отбрасываются: git за ними тоже не идёт.
        self.parents = [[self.pos[p] for p in ps if p in self.pos] for ps in self.parents_sha]
        # Перекос часов — коммит старше своего родителя по `%ct`. Диапазон git обходит очередью по времени и
        # бросает обход, когда в очереди остались одни исключённые коммиты старше последнего включённого: при
        # перекосе исключённая сторона не доходит до общих предков, и git печатает коммиты, достижимые из неё.
        # Множество предков ответило бы иначе, поэтому вопросы о диапазонах тогда идут git.
        self.skewed = any(self.ct[i] < self.ct[p] for i, ps in enumerate(self.parents) for p in ps)
        self.bounded = len(self.sha) <= self.ANCESTRY_LIMIT
        self.anc = self._ancestry() if self.bounded else []
        self.trailers: dict[str, list[int]] = {}
        for i, body in enumerate(self.msg):
            for m in _TRAILER_LINE_RE.finditer(body):
                named = self.trailers.setdefault(m.group(1).translate(_ASCII_LOWER), [])
                if not named or named[-1] != i:
                    named.append(i)
        for named in self.trailers.values():
            named.sort(key=lambda i: (-self.ct[i], i))
        keys = dict.fromkeys(str(p).translate(_ASCII_LOWER) for p in population)
        # спеку, чьи вопросы идут git, порции файлов не читают
        self.population = [k for k in keys if k in self.trailers and self._literal_name(k)]
        self._run_shas = run_shas
        self.files: dict[int, list[str]] = {}
        self._merge_files: dict[int, list[str]] = {}
        self._round = 0
        self._resolved: dict[str, str | None] = {}
        self._walks: dict[int, dict[int, int]] = {}
        self._remembered: dict[tuple, dict | None] = {}
        self._quote_path: bool | None = None

    # --- git -------------------------------------------------------------------------------------------------

    def _git(self, *args: str, stdin: str | None = None, ok_codes=(0,)) -> bytes:
        """Байты без перевода концов строк: трейлер сверяется с сообщением так, как его видит `--grep`.
        Отказ, таймаут и отсутствие git — `HistoryIndexError`, и он же — у каждого следующего вызова."""
        import shutil
        import subprocess

        from . import hooks

        if self.broken is not None:
            raise self.broken
        try:
            if shutil.which("git") is None:
                raise HistoryIndexError(tr("core.taskcmd._git.1", "git не найден в PATH"), missing=True)
            try:
                proc = subprocess.run(
                    ["git", *args],
                    input=None if stdin is None else stdin.encode("utf-8"),
                    capture_output=True,
                    cwd=self.cwd,
                    timeout=self.timeout,
                    env={**os.environ, **hooks.GIT_ENV},
                )
            except subprocess.TimeoutExpired as exc:
                raise HistoryIndexError(
                    tr(
                        "core.taskcmd._git.2",
                        "git {value1}: нет ответа за {timeout:g} с",
                        value1=args[0],
                        timeout=self.timeout,
                    )
                ) from exc
            except OSError as exc:
                raise HistoryIndexError(f"git {args[0]}: {exc}", missing=isinstance(exc, FileNotFoundError)) from exc
            if proc.returncode not in ok_codes:
                err = proc.stderr.decode("utf-8", "replace").strip()[:300]
                raise HistoryIndexError(
                    tr(
                        "core.taskcmd._git.3",
                        "git {value1} завершился с кодом {returncode}: {err}",
                        value1=args[0],
                        returncode=proc.returncode,
                        err=err,
                    )
                )
        except HistoryIndexError as exc:
            self.broken = exc
            raise
        return proc.stdout

    def _fail(self, message: str) -> HistoryIndexError:
        """Выдача git не в ожидаемой форме — тот же сбой, что отказ git."""
        self.broken = HistoryIndexError(message)
        return self.broken

    def _ancestry(self) -> list[int]:
        """Предки каждого коммита (включая сам коммит) — битовое множество; родители считаются раньше детей."""
        n = len(self.sha)
        anc = [0] * n
        done = [False] * n
        for start in range(n):
            if done[start]:
                continue
            stack = [(start, 0)]
            while stack:
                i, k = stack[-1]
                ps = self.parents[i]
                if k < len(ps):
                    stack[-1] = (i, k + 1)
                    if not done[ps[k]]:
                        stack.append((ps[k], 0))
                    continue
                stack.pop()
                if done[i]:
                    continue
                bits = 1 << i
                for p in ps:
                    bits |= anc[p]
                anc[i] = bits
                done[i] = True
        return anc

    def _bits_to_shas(self, bits: int) -> frozenset[str]:
        return frozenset(self.sha[i] for i, c in enumerate(bin(bits)[:1:-1]) if c == "1")

    # --- узлы и предки ---------------------------------------------------------------------------------------

    def node(self, ref: str) -> int | None:
        """Узел ревизии: `HEAD` или полный sha коммита графа; иначе None — граф о ней не знает. У графа без
        предков (длиннее `ANCESTRY_LIMIT`) узлов нет: каждый вопрос о ревизии идёт git."""
        if not self.bounded:
            return None
        if ref == "HEAD":
            return self.head
        return self.pos.get(ref)

    def add_synthetic(self, sha: str) -> int | None:
        """Ревизия обеих сторон идущего слияния (`hooks.merge_revision`) — узел с родителями HEAD и головами
        `MERGE_HEAD`, тем же набором, из которого её строит `commit-tree`; его предки — предки HEAD и всех голов.
        Слияния нет — None: вне слияния ревизия не расширяется. Графу без предков узел не из чего строить — None."""
        if not self.bounded:
            return None
        if sha in self.pos:
            return self.pos[sha]
        if not self.merge_heads:
            return None
        parents = [self.sha[self.head], *self.merge_heads]
        i = len(self.sha)
        self.sha.append(sha)
        self.parents_sha.append(parents)
        self.parents.append([self.pos[p] for p in parents if p in self.pos])
        self.ct.append(max(self.ct, default=0) + 1)
        self.date.append("")
        self.msg.append("")
        bits = 1 << i
        for p in self.parents[i]:
            bits |= self.anc[p]
        self.anc.append(bits)
        self.pos[sha] = i
        return i

    def is_ancestor(self, sha: str, ref: str) -> bool | None:
        """`merge-base --is-ancestor <sha> <ref>` по полному sha; None — ревизии `ref` нет в графе.
        Коммит вне графа не предок: все предки ревизии графа лежат в графе."""
        node = self.node(ref)
        if node is None:
            return None
        i = self.pos.get(sha)
        return i is not None and (self.anc[node] >> i) & 1 == 1

    def resolve(self, sha: str) -> str | None:
        """Полный sha коммита по `@sha` строки прогона; None — коммита нет или имя неоднозначно.

        Все `@sha` прогона разрешаются одним `git cat-file --batch-check`: строка `<sha>^{commit}` отвечает, как
        `cat-file -e <sha>^{commit}`, строка `<sha>` — как разбор имени у `merge-base`, который подсказки типа
        не получает. Членство в графе судится уже по полному sha: в общем `.git` совпадения коротких имён
        реальны, и граф одних достижимых коммитов ответил бы «есть» там, где git отвечает «неоднозначно»."""
        if sha in self._resolved:
            return self._resolved[sha]
        want = [sha]
        if self._run_shas is not None:
            more = self._run_shas() if callable(self._run_shas) else self._run_shas
            self._run_shas = None
            want += [s for s in more if s and s not in self._resolved]
        want = list(dict.fromkeys(want))
        # Имя с переводом строки строкой ввода не передать; git такого имени не разрешает и сам.
        for s in [s for s in want if "\n" in s or "\r" in s]:
            self._resolved[s] = None
        want = [s for s in want if s not in self._resolved]
        if want:
            out = self._git("cat-file", "--batch-check", stdin="".join(f"{s}^{{commit}}\n{s}\n" for s in want))
            self.calls["batch_check"] += 1
            lines = out.decode("utf-8", "replace").split("\n")
            if lines and lines[-1] == "":
                lines.pop()
            if len(lines) != 2 * len(want):
                raise self._fail(
                    tr(
                        "core.taskcmd.resolve.1",
                        "cat-file --batch-check: {len} строк на {value2} вопросов",
                        len=len(lines),
                        value2=2 * len(want),
                    )
                )
            for k, s in enumerate(want):
                peeled, plain = lines[2 * k].split(), lines[2 * k + 1].split()
                found = (
                    len(peeled) == 3
                    and peeled[1] == "commit"
                    and sdd.FULL_SHA_RE.fullmatch(peeled[0])
                    and len(plain) == 3
                    and sdd.FULL_SHA_RE.fullmatch(plain[0])
                )
                self._resolved[s] = peeled[0] if found else None
        return self._resolved[sha]

    def post_cutover(self, value: str, head: str = "HEAD") -> frozenset[str] | None:
        """Коммиты, достижимые из `head` и недостижимые из границы, — то же множество, что `rev-list value..head`;
        None — одной из ревизий нет в графе или в истории перекос часов (`skewed`)."""
        h, v = self.node(head), self.node(value)
        if h is None or v is None or self.skewed:
            return None
        return self._bits_to_shas(self.anc[h] & ~self.anc[v])

    def outside_bases(self, bases: list[str]) -> frozenset[str] | None:
        """Коммиты HEAD, недостижимые ни из одной базы, — то же множество, что `rev-list HEAD --not <базы>`;
        None — какой-то базы или HEAD нет в графе или в истории перекос часов (`skewed`)."""
        nodes = [self.node(b) for b in bases]
        if any(n is None for n in nodes) or self.node("HEAD") is None or self.skewed:
            return None
        seen = 0
        for n in nodes:
            seen |= self.anc[n]
        return self._bits_to_shas(self.anc[self.head] & ~seen)

    def message(self, sha: str) -> str | None:
        """Сообщение коммита в том виде, в каком его отдаёт `hooks.git("log", "-1", "--format=%B", sha)`:
        текстовый режим (концы строк — `\\n`) и перевод строки, которым `--format` завершает запись;
        None — коммита нет в графе."""
        i = self.pos.get(sha)
        if i is None:
            return None
        return (self.msg[i] + "\n").replace("\r\n", "\n").replace("\r", "\n")

    # --- файлы трейлерных коммитов ---------------------------------------------------------------------------

    def _listed(self, name: bytes) -> list[str]:
        """Имя файла из `-z` в том виде, в каком его разбирает обход без `-z` (`last_code_commit`,
        `code_commits_outside`): C-кавычки git, затем `splitlines()` и `strip()` текстового режима. Ответ «код или
        документ» судит строку, и имя в кавычках там — код; другая строка здесь дала бы другой ответ."""
        listed = None
        if any(_cq_must_quote(b, True) for b in name):
            if self._quote_path is None and any(b >= 0x80 for b in name):
                out = self._git("config", "--bool", "--get", "core.quotePath", ok_codes=(0, 1))
                self._quote_path = out.decode("ascii", "replace").strip() != "false"
            quote_path = True if self._quote_path is None else self._quote_path
            if any(_cq_must_quote(b, quote_path) for b in name):
                text = bytearray(b'"')
                for b in name:
                    if not _cq_must_quote(b, quote_path):
                        text.append(b)
                    elif b in _CQ_SHORT:
                        text += ("\\" + _CQ_SHORT[b]).encode("ascii")
                    else:
                        text += f"\\{b:03o}".encode("ascii")
                text += b'"'
                listed = text.decode("utf-8", "replace")
        if listed is None:
            listed = name.decode("utf-8", "replace")
        return [f.strip() for f in listed.splitlines() if f.strip()]

    def _fetch(self, idxs: list[int]) -> None:
        """Файлы названных коммитов одним `git log -z --no-walk=unsorted --stdin --name-only`. Выдача идёт в
        порядке ввода: запись — `/` и полный sha, затем имена файлов, первое — после перевода строки; у слияния
        имён нет. Путь git с косой черты не начинается, поэтому файл, названный чьим-то sha, заголовком записи
        не прочтётся."""
        want = [i for i in dict.fromkeys(idxs) if i not in self.files]
        if not want:
            return
        out = self._git(
            "log",
            "-z",
            "--no-show-signature",
            "--no-walk=unsorted",
            "--stdin",
            "--name-only",
            "--format=/%H",
            stdin="".join(self.sha[i] + "\n" for i in want),
        )
        self.calls["files"] += 1
        self.calls["files_named"] += len(want)
        tokens = out.split(b"\0")
        if tokens and tokens[-1] == b"":
            tokens.pop()
        got: dict[int, list[str]] = {}
        k, cur, first = 0, None, False
        for tok in tokens:
            if k < len(want) and tok == b"/" + self.sha[want[k]].encode("ascii"):
                cur, first = want[k], True
                got[cur] = []
                k += 1
                continue
            if cur is None or (first and not tok.startswith(b"\n")):
                raise self._fail(
                    tr("core.taskcmd._fetch.1", "log --name-only -z: запись не в форме ({value1!r})", value1=tok[:60])
                )
            if first:
                tok, first = tok[1:], False
            got[cur] += self._listed(tok)
        if k != len(want):
            raise self._fail(
                tr("core.taskcmd._fetch.2", "log --name-only -z: нет записи {value1}", value1=self.sha[want[k]][:12])
            )
        self.files.update(got)

    def _is_code(self, i: int) -> bool:
        from . import hooks

        return any(not hooks.is_docs_or_config(f, self.prefixes) for f in self.files[i])

    def _merge_own_files(self, i: int) -> list[str]:
        """Свои файлы слияния — у общего ответчика `hooks.merge_own_files`; ответ о коммите не меняется за прогон."""
        from . import hooks

        if i not in self._merge_files:
            self._merge_files[i] = hooks.merge_own_files(self.sha[i])
            self.calls["merge_files"] += 1
        return self._merge_files[i]

    def _decide(self, cands: list[int]):
        """Кандидаты — от новейшего по `%ct`. Кодовый коммит с наибольшим `%ct`; None — кодового нет; `_MORE` —
        нужны файлы ещё чьих-то кандидатов; `_TIE` — у двух кодовых один `%ct`."""
        best, found = None, []
        for i in cands:
            if best is not None and self.ct[i] < best:
                break
            if i not in self.files:
                return self._MORE
            if self._is_code(i):
                best = self.ct[i] if best is None else best
                found.append(i)
        if not found:
            return None
        return self._TIE if len(found) > 1 else found[0]

    def _cands(self, key: str, reach: int) -> list[int]:
        """Трейлерные коммиты спеки, достижимые из ревизии вопроса, от новейшего по `%ct`."""
        return [i for i in self.trailers.get(key, ()) if (reach >> i) & 1]

    def _take(self, key: str, n: int | None, reach: int) -> list[int]:
        """Следующие `n` непрочитанных трейлерных коммитов спеки, достижимых из ревизии вопроса, от новейшего
        (None — все). Порция не делит коммиты с одним `%ct`: ответ сравнивает `%ct`, и граница внутри равенства
        оставила бы его без файлов. Недостижимые не берутся: база MR впереди HEAD несёт новейшие коммиты спек,
        которых вопрос о HEAD не видит, и порция по ним не приблизила бы ответ."""
        rest = [i for i in self._cands(key, reach) if i not in self.files]
        if n is None or n >= len(rest):
            return rest
        end = n
        while end < len(rest) and self.ct[rest[end]] == self.ct[rest[end - 1]]:
            end += 1
        return rest[:end]

    def _next_portion(self, key: str, reach: int) -> None:
        """Порция сразу по всем спекам населения, неразрешённым для ревизии вопроса: первая — 4 новейших
        трейлерных коммита каждой, вторая — 16 следующих, третья — остаток. Так число чтений файлов не растёт
        с числом вопросов. После третьей дочитывается только спрашивающая спека: вопрос о другой ревизии, чьих
        кандидатов третья порция не покрыла."""
        if self._round <= len(self.PORTIONS):
            n = self.PORTIONS[self._round] if self._round < len(self.PORTIONS) else None
            self._round += 1
            keys = [key] + [
                k for k in self.population if k != key and self._decide(self._cands(k, reach)) is self._MORE
            ]
        else:
            n, keys = None, [key]
        want: list[int] = []
        for k in keys:
            want += self._take(k, n, reach)
        if not want:
            want = self._take(key, None, reach)
        if not want:
            # файлы всех кандидатов прочитаны, а ответа нет — дефект самого графа, а не сбой git: наружу как есть
            raise RuntimeError(
                tr(
                    "core.taskcmd._next_portion.1",
                    "HistoryIndex: у {key} нет коммитов без файлов, а ответа нет",
                    key=key,
                )
            )
        self._fetch(want)

    def _walk(self, node: int) -> dict[int, int]:
        """Порядок, в котором `git log <ref>` выдаёт коммиты: очередь по `%ct` (новейший первым), равные — в
        порядке постановки, родители ставятся по порядку `%P` при первой встрече. Ограничение диапазоном
        относительный порядок оставшихся коммитов не меняет: в очередь их ставят только коммиты диапазона."""
        if node in self._walks:
            return self._walks[node]
        import heapq

        order: dict[int, int] = {}
        seen = {node}
        heap = [(-self.ct[node], 0, node)]
        ctr = 1
        while heap:
            _, _, i = heapq.heappop(heap)
            order[i] = len(order)
            for p in self.parents[i]:
                if p not in seen:
                    seen.add(p)
                    heapq.heappush(heap, (-self.ct[p], ctr, p))
                    ctr += 1
        self._walks[node] = order
        return order

    # --- ответы ----------------------------------------------------------------------------------------------

    @staticmethod
    def _literal_name(key: str) -> bool:
        """Имя спеки (регистр ASCII свёрнут, как его сворачивает и `--regexp-ignore-case` под локалью C) — по
        правилу имени `sdd.SLUG_RE`. У такого имени `re.escape` экранирует только `-`, `\\-` BRE git читает
        буквально, и трейлер совпадает так же, как его сравнивает граф. Вне правила `re.escape` даёт `\\+`,
        `\\?`, `\\|`, которые BRE git читает как повтор и выбор, — такой вопрос идёт git."""
        return sdd.SLUG_RE.fullmatch(key) is not None

    def last_code_commit(self, spec_id: str, ref: str):
        """Ответ `taskcmd.last_code_commit` из графа; `UNANSWERED` — вопрос для git (см. класс)."""
        node = self.node(ref)
        key = spec_id.translate(_ASCII_LOWER)
        asked = (key, ref if node is None else node)
        if asked in self._remembered:
            got = self._remembered[asked]
            return dict(got) if got is not None else None
        if node is None or not self._literal_name(key):
            return self.UNANSWERED
        reach = self.anc[node]
        cands = self._cands(key, reach)
        res = self._decide(cands)
        while res is self._MORE:
            self._next_portion(key, reach)
            res = self._decide(cands)
        if res is self._TIE:
            return self.UNANSWERED
        if res is None:
            return None
        return {"date": self.date[res], "sha": self.sha[res]}

    def remember_last_code_commit(self, spec_id: str, ref: str, answer: dict | None) -> dict | None:
        """Ответ git на вопрос, который граф не решил, — до конца жизни графа: тот же вопрос того же прогона
        второй раз git не задаётся. Ключ — спека и узел ревизии (`HEAD` и её sha — один вопрос)."""
        node = self.node(ref)
        self._remembered[(spec_id.translate(_ASCII_LOWER), ref if node is None else node)] = (
            dict(answer) if answer is not None else None
        )
        return answer

    def code_commits_outside(self, spec_id: str, run_sha: str, ref: str):
        """Ответ `taskcmd.code_commits_outside` из графа; `UNANSWERED` — вопрос для git (см. класс)."""
        from . import hooks

        key = spec_id.translate(_ASCII_LOWER)
        node = self.node(ref)
        if node is None or self.skewed or not self._literal_name(key):
            return self.UNANSWERED
        run = self.resolve(run_sha)
        if run is None or run not in self.pos:
            return self.UNANSWERED
        reach = self.anc[node] & ~self.anc[self.pos[run]]
        cands = self._cands(key, reach)
        if not cands:
            return []
        self._fetch([i for i in cands if len(self.parents_sha[i]) <= 1])
        order = self._walk(node)
        cands.sort(key=lambda i: order.get(i, len(order)))
        out: list[dict] = []
        for i in cands:
            sha, date = self.sha[i], self.date[i]
            if len(self.parents_sha[i]) > 1:
                # у слияния файлов `--name-only` не печатает: свои файлы — у общего ответчика, по слиянию
                code = [f for f in self._merge_own_files(i) if not hooks.is_docs_or_config(f, self.prefixes)]
                if code:
                    out.append({"sha": sha, "date": date, "files": code, "merge": True})
                continue
            code = [f for f in self.files[i] if not hooks.is_docs_or_config(f, self.prefixes)]
            if code:
                out.append({"sha": sha, "date": date, "files": code, "merge": False})
        return sorted(out, key=lambda c: c["date"])


def SPEC_TRAILER_RE(spec_id: str):
    """Трейлер `spec: <id>` отдельной строкой — тот же вид, что ищет `git log --grep` выше."""
    return re.compile(rf"^spec:[ \t]*{re.escape(spec_id)}[ \t]*$", re.MULTILINE | re.IGNORECASE)


def journal_sync(spec_id: str, ref: str = "HEAD") -> dict:
    """Дописать в specs/<id>/journal.md строки для коммитов спеки (spec_commit_leases), которых там ещё нет
    (дедупликация по `hash`, хронологический порядок); ручные строки не трогаются. Строку собирает
    `common.journal_commit_line` (автор нейтрализуется, `|` в subject экранируется), не f-строка здесь.
    → {"ok", "spec", "added": n, "hashes": [hash7…], "file"}; спеки нет → {"error"}."""
    d = sdd.SPECS_DIR / spec_id
    if not d.is_dir():
        return {"error": tr("core.taskcmd.journal_sync.1", "спека specs/{spec_id} не найдена", spec_id=spec_id)}
    commits = spec_commit_leases(spec_id, ref)
    journal = d / "journal.md"
    existed = journal.exists()
    text = sdd.norm(sdd.read_text(journal)) if existed else journal_header().format(ref=spec_id)
    known = {h[:7] for h in JOURNAL_LINE_RE.findall(text)}
    lines: list[str] = []
    for sha in commits["order"]:
        if sha[:7] in known:
            continue
        m = commits["meta"][sha]
        lines.append(sdd.journal_commit_line(m["date"], m["author"], sha, m["subject"]))
    if lines:
        if text and not text.endswith("\n"):
            text += "\n"
        text += "\n".join(lines) + "\n"
    if lines or not existed:
        sdd.write_text(journal, text)
    return {
        "ok": True,
        "spec": spec_id,
        "added": len(lines),
        "hashes": [ln.split("`")[1] for ln in lines],
        "file": journal.relative_to(sdd.REPO).as_posix(),
    }


def head_sha() -> str:
    """Короткий SHA рабочего дерева — тот же ответчик и для записи строки прогона, и для её правки."""
    try:
        from . import hooks

        sha = hooks.git("rev-parse", "--short", "HEAD", check=False, cwd=_rc()).strip().split("\n")[0]
    except Exception:
        return ""
    return sha if re.fullmatch(r"[0-9a-f]{7,40}", sha or "") else ""


def amend_evidence_sha(spec_id: str) -> dict:
    """`sdd task evidence <spec> --amend-sha`: `@sha` ПОСЛЕДНЕЙ строки прогона переписывается на текущий HEAD.

    Строка прогона пишется до последнего коммита реализации чаще, чем кажется: агент прогоняет тесты, пишет
    строку, потом коммитит — и запись мгновенно «старше кода». Правило свежести верное, поэтому меняется не
    оно, а момент: либо строка пишется последним шагом, либо этот флаг переносит её на дерево, которое
    действительно прогонялось.
    Новой записи не создаётся: одна и та же цифра прогона не должна появляться в журнале дважды.

    Перенос разрешён, только если код спеки с прогона тот же: отпечаток в строке (`код:<hex>`, его пишет
    `write_evidence` по рабочему дереву прогона) равен отпечатку HEAD (`code_fingerprint`). Иначе — отказ с полем
    `kind`, строка не меняется: `code_changed` (код другой — прогон его не видел), `no_fingerprint` (строку не с чем
    сверить), `fingerprint_error` (отпечаток HEAD не снят — непрочитанный код не считается тем же)."""
    d = sdd.SPECS_DIR / spec_id
    journal = d / "journal.md"
    if not d.is_dir() or not journal.exists():
        return {
            "error": tr(
                "core.taskcmd.amend_evidence_sha.1",
                "нет записи о прогоне: specs/{spec_id}/journal.md — сначала sdd task evidence",
                spec_id=spec_id,
            )
        }
    text = sdd.norm(sdd.read_text(journal))
    lines = text.split("\n")
    # Передаём в common.evidence_records журнал целиком, чтобы разборщик видел границы
    # цитат. Иначе при поиске последнего прогона можно присвоить @sha примеру внутри
    # блока кода и оставить саму запись о прогоне без отметки.
    idx = [i for i, _ in sdd.evidence_records(text)]
    if not idx:
        return {
            "error": tr(
                "core.taskcmd.amend_evidence_sha.2",
                "нет записи о прогоне в specs/{spec_id}/journal.md — сначала sdd task evidence",
                spec_id=spec_id,
            )
        }
    i = idx[-1]
    sha = head_sha()
    if not sha:
        return {
            "ok": True,
            "spec": spec_id,
            "line": lines[i],
            "amended": False,
            "note": tr("core.taskcmd.amend_evidence_sha.3", "git недоступен — @sha не проставлен"),
        }
    old = sdd.EVIDENCE_SHA_RE.search(lines[i])
    if old and old.group("sha") == sha:
        return {
            "ok": True,
            "spec": spec_id,
            "line": lines[i],
            "amended": False,
            "note": tr("core.taskcmd.amend_evidence_sha.4", "уже актуальна"),
        }
    hint = tr(
        "core.taskcmd.amend_evidence_sha.5",
        'прогоните заново и запишите строку командой: sdd task evidence {spec_id} "<suite> N/N"',
        spec_id=spec_id,
    )
    token = CODE_FP_RE.search(lines[i])
    if not token:
        return {
            "error": tr(
                "core.taskcmd.amend_evidence_sha.6",
                "строка без отпечатка кода: перенос не проверить — {hint}",
                hint=hint,
            ),
            "kind": "no_fingerprint",
            "line": lines[i],
        }
    now_fp = code_fingerprint(spec_id, rev="HEAD")
    if "error" in now_fp:
        return {
            "error": tr(
                "core.taskcmd.amend_evidence_sha.7",
                "{error} — перенос не проверен",
                error=now_fp["error"],
            ),
            "kind": "fingerprint_error",
            "line": lines[i],
        }
    if now_fp["fp"] != token.group("fp"):
        outside = ""
        if old:
            try:
                commits = code_commits_outside(spec_id, old.group("sha"), "HEAD")
            except Exception:
                commits = []
            if commits:
                outside = tr(
                    "core.taskcmd.amend_evidence_sha.8",
                    "; кодовые коммиты спеки вне прогона: {value1}",
                    value1=", ".join(c["sha"][:7] for c in commits[:5]),
                ) + (
                    tr("core.taskcmd.amend_evidence_sha.9", " и ещё {value1}", value1=len(commits) - 5)
                    if len(commits) > 5
                    else ""
                )
        return {
            "error": (
                tr(
                    "core.taskcmd.amend_evidence_sha.10",
                    "код спеки после прогона изменился (отпечаток строки {value1}, HEAD {fp}) — {hint}{outside}",
                    value1=token.group("fp"),
                    fp=now_fp["fp"],
                    hint=hint,
                    outside=outside,
                )
            ),
            "kind": "code_changed",
            "line": lines[i],
        }
    if old:
        # Перештамповка — ПЕРЕНОС, а не подмена. Прежний sha
        # называет дерево, на котором прогон ШЁЛ; без него по журналу уже не восстановить, что
        # проверялось, а это и есть содержание строки прогона. При повторных переносах сохраняется
        # ПЕРВЫЙ sha: исходное дерево одно, а переездов бывает много.
        prev = sdd.EVIDENCE_TRANSFER_RE.search(lines[i])
        origin = prev.group("sha") if prev else old.group("sha")
        line = sdd.EVIDENCE_TRANSFER_RE.sub("", lines[i], count=1)
        lines[i] = sdd.EVIDENCE_SHA_RE.sub(
            doc_text(
                "core.taskcmd.amend_evidence_sha.11",
                "(перенос с @{origin}) @{sha}",
                origin=origin,
                sha=sha,
            ),
            line,
            count=1,
        ).rstrip()
    else:
        lines[i] = lines[i].rstrip() + f" @{sha}"
    # Замена на месте — тем же единственным писателем, что и дописывание:
    # прямой `write_text` журнала вне `journal_append`/`journal_sync` — 0, страж головы у перештампованной строки тот же.
    journal_append(spec_id, lines[i], at=i)
    return {
        "ok": True,
        "spec": spec_id,
        "line": lines[i],
        "amended": True,
        "file": journal.relative_to(sdd.REPO).as_posix(),
    }


def _journal_who() -> str:
    """Кто подписывает строку журнала: git `user.name` → имя агента сессии → `unknown`.

    Порядок именно такой, потому что журнал ведётся именами авторов коммитов, и `user.name` там точнее
    имени агента сессии. Ответчик один на все строки журнала: вторая копия этого выбора разошлась бы с
    первой ровно там, где `user.name` не задан (тот же класс, что две реализации `normalize_person`).
    """
    try:
        from . import hooks

        who = hooks.git("config", "user.name", check=False, cwd=_rc()).strip()
    except Exception:
        who = ""
    if who:
        return who
    try:
        from ..coord.service import agent_name

        return agent_name()
    except Exception:
        return "unknown"


def write_evidence(spec_id: str, run: str | list[str], who: str | None = None) -> dict:
    """`sdd task evidence <spec-id> "<suite> <результат> [детали]"` — строка прогона в journal.md автора:
    `- <ts> | <кто> | evidence | <run> <дата>`. `who` по умолчанию — имя агента
    сессии (`.sdd/agent`), иначе git user.name. Строка нужна для gate4: см. `approve.evidence_problem`."""
    import datetime

    batch = isinstance(run, list)
    runs = [" ".join((item or "").split()) for item in (run if batch else [run])]
    if batch and (
        not runs or not who or not who.strip() or sdd.PLACEHOLDER_RE.search(who) or not sdd.parse_spec_id(spec_id)
    ):
        return {"error": tr("batch.input", "нужны идентификатор спецификации, непустой пакет и автор --who")}
    for run in runs:
        if not run:
            return {"error": tr("core.taskcmd.write_evidence.1", "нужен текст прогона, например: e2e 101/101")}
        if not sdd.parse_evidence(f"- 2026-01-01 00:00 | x | evidence | {run} 2026-01-01\n"):
            return {
                "error": tr(
                    "core.taskcmd.write_evidence.2",
                    "'{run}' не распознаётся как прогон: ожидается <suite> <результат>, suite ∈ {value2} (например: e2e "
                    "101/101)",
                    run=run,
                    value2=sdd.suite_set_text(),
                )
            }  # набор — одно место
    who = who or _journal_who()
    now = datetime.datetime.now()
    sha = head_sha()  # коммит прогона пишет команда, а не агент
    if batch:
        from . import trace

        try:
            pairs = trace.batch_pairs(spec_id, trace.resolve(sha))
        except trace.TraceError:
            pairs = set()
        for number, item in enumerate(runs, 1):
            label = trace._SCOPE.fullmatch(item)
            if (
                not label
                or not sdd.EVIDENCE_RUN_RE.match(item)
                or item.split()[0] == "review"
                or (label["task"], label["req"]) not in pairs
            ):
                return {
                    "error": tr(
                        "batch.invalid",
                        "строка {number}: проверьте результат, метку и связь задачи с требованием в HEAD",
                        number=number,
                    )
                }
    # Отпечаток кода спеки по рабочему дереву — тому, что читал прогон, включая незакоммиченное; токен стоит перед
    # штампом, и перенос (`amend_evidence_sha`) и приёмка сверяют с ним код. Не снят — строка без токена и
    # предупреждение: переносить такую строку будет нельзя.
    fp = (
        code_fingerprint(spec_id)
        if sha
        else {"error": tr("core.taskcmd.write_evidence.3", "отпечаток кода не снят: git недоступен")}
    )
    token = doc_text("core.taskcmd.write_evidence.4", " код:{fp}", fp=fp["fp"]) if "fp" in fp else ""
    try:  # голова — одним сборщиком, тело — под стражем позиции
        if batch and ("fp" not in fp or head_sha() != sha):
            return {"error": tr("batch.revision", "не удалось подтвердить одну ревизию и отпечаток для пакета")}
        lines = [
            sdd.journal_record(
                who,
                "evidence",
                f"{run} {now.strftime('%Y-%m-%d')}{token}" + (f" @{sha}" if sha else ""),
                stamp=now.strftime("%Y-%m-%d %H:%M"),
            )
            for run in runs
        ]
        path = journal_append(spec_id, lines if batch else lines[0])
    except sdd.JournalLineRefused as exc:  # труба в --who или голова записи в деталях — отказ с причиной
        return {"error": str(exc)}
    if path is None:
        return {"error": tr("core.taskcmd.write_evidence.5", "спека specs/{spec_id} не найдена", spec_id=spec_id)}
    out = {"ok": True, "spec": spec_id, "line": "\n".join(lines), "file": path}
    if "fp" in fp:
        out["fingerprint"] = {"fp": fp["fp"], "files": len(fp["files"]), "uncommitted": fp["uncommitted"]}
    else:
        out["fingerprint_warning"] = tr(
            "core.taskcmd.write_evidence.6",
            "{error} — строку без отпечатка перенести будет нельзя",
            error=fp["error"],
        )
    # Записать красный прогон — законно и нужно; но о последствии автор узнаёт В МОМЕНТ записи, а не на
    # гейте. Поэтому предупреждение, а не отказ: строка уже в журнале.
    warn = "\n".join(filter(None, map(_red_run_warning, runs)))
    if warn:
        out["warning"] = warn
    return out


def _red_run_warning(run: str) -> str | None:
    """Предупреждение о записи `K < N` (или о числах, которые не сходятся) — иначе None.

    Числа читаются ТЕМ ЖЕ разбором, что у вердикта приёмки (`sdd.parse_evidence` + `approve._mutation_numbers`),
    а не своей регуляркой: разойдясь, предупреждение обещало бы не то, что потом скажет гейт."""
    from .approve import _mutation_numbers

    rows = sdd.parse_evidence(f"- 2026-01-01 00:00 | x | evidence | {run} 2026-01-01\n")
    if not rows:
        return None
    suite, result = rows[0].get("suite"), str(rows[0].get("result") or "")
    killed, total = _mutation_numbers(result)
    if killed is None or total is None:
        return None
    if total == 0 or killed > total:
        return tr(
            "core.taskcmd._red_run_warning.1",
            "{suite} {killed}/{total}: числа не сходятся — такую строку приёмка отвергнет всегда, и `accepted-by` её "
            "не снимает",
            suite=suite,
            killed=killed,
            total=total,
        )
    if killed < total:
        return tr(
            "core.taskcmd._red_run_warning.2",
            "{suite} {killed}/{total}: прогон красный — gate4 и условие `evidence:{suite}` его не примут, пока в "
            "строке нет `accepted-by <кто>: <почему>` от третьего (не автор и не гейтующий); зелёный прогон "
            "закрывает это сам",
            suite=suite,
            killed=killed,
            total=total,
        )
    return None


INCOMPATIBLE_FLAGS = {  # ни одна пара флагов не отбрасывает другой молча — отказ rc 2 до действия
    "integrate": (("emit_only", "dry_run"), ("emit_only", "no_coord"), ("emit_only", "post_merge")),
    "done": (("undo", "check"), ("undo", "force"), ("undo", "ref"), ("check", "force")),
    "evidence": (("amend_sha", "run"), ("amend_sha", "who")),
}


def _flag_names() -> dict[str, str]:
    return {
        "emit_only": "--emit-only",
        "dry_run": "--dry-run",
        "no_coord": "--no-coord",
        "post_merge": "--post-merge",
        "undo": "--undo",
        "check": "--check",
        "force": "--force",
        "ref": "--ref",
        "amend_sha": "--amend-sha",
        "run": tr("core.taskcmd.module.3", "текст прогона"),
        "who": "--who",
    }


def incompatible_flags(command: str, args) -> list[str]:
    """Пары флагов команды, заданные вместе и несовместимые: одна таблица на `integrate`, `task done`, `task evidence`.
    В каждой такой паре один флаг молча отбрасывался бы (`--post-merge --dry-run` сделал бы коммит и событие; `--undo
    --check` снял бы отметку) — поэтому отказ до любого действия, а не выбор за пользователя."""
    names = _flag_names()
    return [
        f"{names[a]} + {names[b]}"
        for a, b in INCOMPATIBLE_FLAGS[command]
        if getattr(args, a, None) and getattr(args, b, None)
    ]


def _trace_evidence_refusal(rule: str) -> None:
    """След отказа `sdd task evidence`. Отдельная обёртка, а не три
    вызова писателя: команда у всех трёх одна, и повторять её строкой в каждом отказе значило бы
    завести три места, где её можно разойтись."""
    from . import tracelog

    tracelog.write("refusal", "task evidence", rule)


def run_evidence(args) -> int:
    sdd.setup_stdout()
    batch = getattr(args, "batch", None)
    if batch is not None and (args.run or args.amend_sha or not args.who.strip()):
        print(tr("batch.flags", "[ERROR] --batch требует --who и несовместим с одиночным результатом и --amend-sha"))
        return 2
    bad = incompatible_flags("evidence", args)
    if bad:
        print(
            tr(
                "core.taskcmd.run_evidence.1",
                "[ERROR] флаги несовместимы: {value1} — --amend-sha переписывает @sha последней строки прогона и не "
                "принимает ни текст прогона, ни --who",
                value1="; ".join(bad),
            )
        )
        _trace_evidence_refusal("evidence-flags-conflict")
        return 2
    spec_id = args.spec.replace("spec:", "", 1)
    if getattr(args, "amend_sha", False):
        out = amend_evidence_sha(spec_id)
        if "error" in out:
            print(f"[ERROR] {out['error']}")
            _trace_evidence_refusal("evidence-amend-failed")
            return 1
        print(f"{out.get('file', spec_id)}: {out['line']}" + (f"  ({out['note']})" if out.get("note") else ""))
        return 0
    if batch is not None:
        try:
            args.run = Path(batch).read_text(encoding="utf-8-sig").splitlines()
        except (OSError, UnicodeError):
            print(tr("batch.read", "[ERROR] не удалось прочитать файл пакета в UTF-8"))
            return 1
    if not args.run:
        print(
            tr(
                "core.taskcmd.run_evidence.2",
                "[ERROR] нужен текст прогона, например: e2e 101/101 (или --amend-sha для правки последней строки)",
            )
        )
        _trace_evidence_refusal("evidence-run-text-required")
        return 1
    out = write_evidence(spec_id, args.run, args.who or None)
    if "error" in out:
        print(f"[ERROR] {out['error']}")
        return 1
    print(f"{out['file']}: {out['line']}")
    fp = out.get("fingerprint")
    if fp:
        extra = f": {', '.join(fp['uncommitted'])}" if fp["uncommitted"] else ""
        print(
            tr(
                "core.taskcmd.run_evidence.3",
                "[info] отпечаток кода спеки код:{fp} — файлов {files}, незакоммиченных {len}{extra}",
                fp=fp["fp"],
                files=fp["files"],
                len=len(fp["uncommitted"]),
                extra=extra,
            )
        )
    if out.get("fingerprint_warning"):
        print(f"[warn] {out['fingerprint_warning']}")
    if out.get("warning"):
        print(f"[warn] {out['warning']}")
    return 0


CURSOR_FILE = sdd.REPO / ".sdd" / "cursor"


def read_cursor(project: str | None = None) -> int | None:
    """Курсор читателя из `.sdd/cursor`: позиция «моего прочитанного» в changes().
    Координация хранит события, а не позиции клиентов, поэтому курсор живёт в чекауте рядом с `session`/`agent`.
    Чужой проект (сменили SDD_PROJECT) или битый файл → None: читатель начнёт с хвоста."""
    import json

    try:
        data = json.loads(CURSOR_FILE.read_text(encoding="utf-8"))
        if data.get("project") != (project or sdd.project_name()):
            return None
        value = int(data.get("cursor"))
    except Exception:
        return None
    return value if value >= 0 else None


def write_cursor(cursor: int, project: str | None = None) -> None:
    """Атомарная запись курсора (временный файл + os.replace, как `.sdd/session`); ошибки не фатальны:
    потерянный курсор означает лишь чтение хвоста на следующем `sdd sync`."""
    import json
    import os as _os

    payload = {"project": project or sdd.project_name(), "cursor": int(cursor)}
    try:
        CURSOR_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = CURSOR_FILE.with_name(f"cursor.{_os.getpid()}.tmp")
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            json.dump(payload, f, ensure_ascii=False)
            f.write("\n")
        _os.replace(tmp, CURSOR_FILE)
    except OSError:
        pass


def release_check(spec_id: str, task_id: str, ref: str = "HEAD") -> dict:
    """{"ok": True, "matched": [...]} — коммит спеки под lease'ом release(done) есть в ref;
    иначе {"error": "<кратко> — <детали>; --force …", "release_leases": [...], "commit_leases": [...], "hint": "--force"}."""
    target = f"task:{spec_id}#{task_id}"
    spec_target = f"spec:{spec_id}"
    both = tr(
        "core.taskcmd.release_check.1",
        "{target} и {spec_target}",
        target=target,
        spec_target=spec_target,
    )  # отказ называет ОБЕ проверенные цели: иначе не видно, что искали
    try:
        from ..coord.service import CoordService

        svc = CoordService.from_env()
        # При аренде уровня спеки событие released(done) относится к `spec:<id>`,
        # при аренде задачи — к `task:<id>#T-NN`. Для сверки подходят обе формы.
        has = svc.has_release(target) or svc.has_release(spec_target)
        task_leases = [x.lower() for x in svc.done_lease_ids(target)]
        spec_leases = [x.lower() for x in svc.done_lease_ids(spec_target)]
        release_leases = task_leases + [x for x in spec_leases if x not in task_leases]
        # Цепочка пере-claim спрашивается ЧЕРЕЗ getattr: сервис здесь утиный, и прямой вызов
        # нового метода превратил бы любой старый двойник в «координация недоступна».
        chain: dict[str, str] = {}
        ask_chain = getattr(svc, "lease_chain", None)
        if ask_chain is not None:
            chain = {**ask_chain(spec_target), **ask_chain(target)}
    except Exception as exc:
        return {
            "error": tr(
                "core.taskcmd.release_check.2",
                "координация недоступна ({value1}) — проверить release(done) нельзя; {HINT}",
                value1=sdd.redact_dsn(exc),
                HINT=hint(),
            ),
            "release_leases": [],
            "commit_leases": [],
            "hint": "--force",
        }
    if not has and not release_leases:
        return {
            "error": tr(
                "core.taskcmd.release_check.3",
                "по {both} нет события released(done)/записи completed — задача не была взята и завершена через "
                "координацию; {HINT}",
                both=both,
                HINT=hint(),
            ),
            "release_leases": [],
            "commit_leases": [],
            "hint": "--force",
        }
    try:
        commits = spec_commit_leases(spec_id, ref)
    except Exception as exc:
        return {
            "error": tr(
                "core.taskcmd.release_check.4",
                "git недоступен ({exc}) — сверить Lease: коммитов с release(done) нельзя; {HINT}",
                exc=exc,
                HINT=hint(),
            ),
            "release_leases": release_leases,
            "commit_leases": [],
            "hint": "--force",
        }
    commit_leases = commits["leases"]
    if not release_leases:
        return {
            "error": tr(
                "core.taskcmd.release_check.5",
                "lease-трейлер не найден: по {both} есть запись completed, но событий released(done) нет — они за "
                "горизонтом retention (sdd coord gc --days) или удалены, сверить Lease: невозможно; {HINT}",
                both=both,
                HINT=hint(),
            ),
            "release_leases": [],
            "commit_leases": commit_leases,
            "hint": "--force",
        }
    matched = [x for x in release_leases if x in commit_leases]
    # Цепочка лиз одной цели: работа шла под лизой, лиза истекла, цель взята заново — и
    # `release(done)` новой лизы не сходится с `Lease:` коммитов — без связи задача не отмечалась бы никогда.
    # Трейлер `prev_lease_id:`
    # принимается ТОЛЬКО когда цепочку подтверждает координация: среди событий `claimed` есть запись, где
    # закрытая done-лиза называет этот id своим предшественником. Без подтверждения это просто текст в
    # сообщении, и принимать его на слово значило бы завести второй обход вместо первого.
    confirmed_prev = {prev for lease, prev in chain.items() if lease in release_leases}
    matched_prev = [p for p in commits.get("prev", []) if p in confirmed_prev]
    if not matched and matched_prev:
        return {
            "ok": True,
            "matched": matched_prev,
            "level": "chain",
            "verdict": tr(
                "core.taskcmd.release_check.6",
                "подтверждено по цепочке лиз: коммит несёт prev_lease_id {value1}, и освобождённая лиза по "
                "{both} называет его своим предшественником",
                value1=matched_prev[0],
                both=both,
            ),
            "release_leases": release_leases,
            "commit_leases": commit_leases,
            "commits": commits["commits"],
        }
    if not matched:
        return {
            "error": tr(
                "core.taskcmd.release_check.7",
                "lease-трейлер не найден: ни один из {commits} коммитов спеки от {ref} не несёт Lease: из released(done) "
                "по {both} — работа шла не под lease'ом ни задачи, ни спеки (release_leases={release_leases} "
                "commit_leases={commit_leases}); {HINT}",
                commits=commits["commits"],
                ref=ref,
                both=both,
                release_leases=release_leases,
                commit_leases=commit_leases,
                HINT=hint(),
            ),
            "release_leases": release_leases,
            "commit_leases": commit_leases,
            "hint": "--force",
        }
    # Уровень подтверждения — часть ответа, а не догадка читателя. Лиза задачи старше: она заявлена на
    # `task:<spec>#T-NN`, поэтому её совпадения достаточно — привязка уже в самой лизе.
    task_matched = [x for x in matched if x in task_leases]
    if task_matched:
        return {
            "ok": True,
            "matched": task_matched,
            "level": "task",
            "verdict": tr("core.taskcmd.release_check.8", "подтверждено по лизе задачи {target}", target=target),
            "release_leases": release_leases,
            "commit_leases": commit_leases,
            "commits": commits["commits"],
        }
    # Спековый уровень: лиза покрывает НЕСКОЛЬКО задач одним UUID, а пул `Lease:` собран по всей спеке.
    # Пересечения «лиза есть в каком-то коммите спеки» мало — оно подтверждает и задачу, у которой нет ни
    # одного своего коммита, то есть одна released(done) закрывала бы все задачи разом.
    # Поэтому требуем коммит, который называет ИМЕННО эту задачу и несёт подтверждающую лизу.
    own = [
        sha
        for sha in commits["order"]
        if task_id in commits["tasks_by_commit"].get(sha, ())
        and any(x in matched for x in commits["by_commit"].get(sha, ()))
    ]
    if not own:
        named = sorted({t for sha in commits["order"] for t in commits["tasks_by_commit"].get(sha, ())})
        return {
            "error": tr(
                "core.taskcmd.release_check.9",
                "под спековой лизой нет коммита задачи {task_id}: лиза из released(done) по {spec_target} есть в "
                "коммитах спеки, но ни один из них не называет {task_id} — спековая лиза покрывает несколько задач, "
                "поэтому для неё нужен коммит именно этой (задачи, названные коммитами: {value4}); {HINT}",
                task_id=task_id,
                spec_target=spec_target,
                value4=", ".join(named) or tr("core.taskcmd.none", "ни одной"),
                HINT=hint(),
            ),
            "release_leases": release_leases,
            "commit_leases": commit_leases,
            "named_tasks": named,
            "hint": "--force",
        }
    spec_matched = [x for x in matched if any(x in commits["by_commit"].get(sha, ()) for sha in own)]
    return {
        "ok": True,
        "matched": spec_matched,
        "level": "spec",
        "verdict": tr(
            "core.taskcmd.release_check.10",
            "подтверждено по спековой лизе {spec_target} (коммиты задачи: {value2})",
            spec_target=spec_target,
            value2=", ".join(sha[:7] for sha in own),
        ),
        "release_leases": release_leases,
        "commit_leases": commit_leases,
        "task_commits": [sha[:7] for sha in own],
        "commits": commits["commits"],
    }


def mark(target: str, undo: bool = False, force: bool = False, ref: str = "HEAD", check: bool = False) -> dict:
    if "#" not in target:
        return {"error": tr("core.taskcmd.mark.1", "ожидается <spec-id>#T-NN")}
    spec_id, task_id = target.replace("task:", "", 1).split("#", 1)
    d = sdd.SPECS_DIR / spec_id
    if not d.is_dir():
        return {"error": tr("core.taskcmd.mark.2", "спека specs/{spec_id} не найдена", spec_id=spec_id)}
    path = d / "tasks.md"
    if not path.exists():
        return {"error": tr("core.taskcmd.mark.3", "{spec_id}: tasks.md отсутствует (quick-спека?)", spec_id=spec_id)}
    forced_note = None
    verdict: dict = {}
    if not undo:
        selected = languages()
        with using(Languages(selected.project, selected.project) if force and not check else selected):
            verdict = release_check(spec_id, task_id, ref)
        if check:
            warns: list[dict] = []
            if "error" not in verdict:  # те же warnings[], что в integrate --dry-run
                try:
                    from ..coord.service import CoordService

                    svc = CoordService.from_env()
                    done_targets = {c["target"] for c in svc.store.completed(svc.project)}
                    warns = _warnings_for(svc, [f"task:{spec_id}#{task_id}"], done_targets)
                except Exception:
                    warns = []
            return {**verdict, "target": f"task:{spec_id}#{task_id}", "ref": ref, "check": True, "warnings": warns}
        if "error" in verdict and not force:
            return verdict
        if "error" in verdict and force:
            forced_note = verdict["error"].split(" — ")[0]
    journal_out: dict = {}
    if not undo:
        try:
            journal_out = journal_sync(spec_id, ref)  # строки коммитов спеки — в тот же docs-коммит, что [x]
        except Exception as exc:
            journal_out = {
                "warn": tr(
                    "core.taskcmd.mark.4",
                    "journal не обновлён ({exc}) — sdd task journal {spec_id}",
                    exc=exc,
                    spec_id=spec_id,
                )
            }
    text = sdd.norm(sdd.read_text(path))
    box_from, box_to = ("[x]", "[ ]") if undo else ("[ ]", "[x]")
    pattern = re.compile(rf"^(\s*- )\[{re.escape(box_from[1])}\](\s+{re.escape(task_id)}\s)", re.M)
    new, n = pattern.subn(lambda m: f"{m.group(1)}{box_to}{m.group(2)}", text, count=1)
    if n == 0:
        # два исхода — полем, а не текстом: _finish отличает «уже сделано» от «строки нет»
        already = re.compile(rf"^(\s*- )\[{re.escape(box_to[1])}\](\s+{re.escape(task_id)}\s)", re.M)
        if already.search(text):
            return {
                "error": tr(
                    "core.taskcmd.mark.5",
                    "{spec_id}#{task_id}: задача уже {value3} ({box_to})",
                    spec_id=spec_id,
                    task_id=task_id,
                    value3=tr("core.taskcmd.undone", "снята") if undo else tr("core.taskcmd.marked", "отмечена"),
                    box_to=box_to,
                ),
                "reason": "already",
            }
        return {
            "error": tr(
                "core.taskcmd.mark.6",
                "{spec_id}#{task_id}: строки задачи нет в tasks.md",
                spec_id=spec_id,
                task_id=task_id,
            ),
            "reason": "missing",
        }
    # Строка журнала собирается и проверяется ДО отметки: отказ стража после отметки оставил бы [x] без
    # следа в журнале. Обе записи идут через journal_record + journal_append (санитайзер и страж).
    note = None
    try:
        if forced_note:
            note = sdd.journal_record("integrator", "process", f"task done --force {task_id}: {forced_note}")
        elif verdict.get("level") == "spec":
            # Уровень подтверждения обязан оставить ПОСТОЯННЫЙ след: `journal.md` — единственное место, где
            # читатель потом увидит, что задача закрыта не лизой задачи, а спековой, и каким коммитом.
            # Одна строка на отметку, а не на коммит: строки коммитов пишет journal_sync.
            where = ", ".join(verdict.get("task_commits", [])) or "—"
            note = sdd.journal_record(
                _journal_who(),
                "process",
                doc_text(
                    "core.taskcmd.mark.7",
                    "task done {task_id}: подтверждено по спековой лизе spec:{spec_id}, коммиты задачи: {where}",
                    task_id=task_id,
                    spec_id=spec_id,
                    where=where,
                ),
            )
        if note is not None:
            journal_line_checked(note)
    except sdd.JournalLineRefused as exc:
        return {
            "error": tr(
                "core.taskcmd.mark.8",
                "{spec_id}#{task_id}: отметка не поставлена — {exc}",
                spec_id=spec_id,
                task_id=task_id,
                exc=exc,
            ),
            "reason": "journal_refused",
        }
    sdd.write_text(path, new)
    if note is not None:
        journal_append(spec_id, note)
    return {
        "ok": True,
        "target": f"task:{spec_id}#{task_id}",
        "marked": box_to,
        "forced": bool(forced_note),
        "matched": verdict.get("matched", []),
        "journal": journal_out.get("added", 0),
        # уровень подтверждения доходит до вызывающего: иначе `ok` от спековой лизы неотличим от лизы задачи
        **({"level": verdict["level"], "verdict": verdict["verdict"]} if "level" in verdict else {}),
        **({"journal_warn": journal_out["warn"]} if "warn" in journal_out else {}),
        "file": path.relative_to(sdd.REPO).as_posix(),
        "next": "commit: tasks: <T-NN> done + journal.md (docs-only)"
        if not undo
        else "commit: tasks: <T-NN> undo (docs-only)",
    }


def run(args) -> int:
    sdd.setup_stdout()
    bad = incompatible_flags("done", args)
    if bad:
        print(
            tr(
                "core.taskcmd.run.1",
                "[ERROR] флаги несовместимы: {value1} — --undo снимает отметку без сверки, --check только проверяет",
                value1="; ".join(bad),
            )
        )
        return 2
    out = mark(args.target, args.undo, args.force, args.ref or "HEAD", args.check)
    if "error" in out:
        print(f"[ERROR] {out['error']}")
        if "release_leases" in out:
            print(f"  release(done) lease_ids: {out['release_leases']}")
            print(
                tr(
                    "core.taskcmd.run.2",
                    "  Lease: в коммитах спеки:  {commit_leases}",
                    commit_leases=out["commit_leases"],
                )
            )
        return 1
    if out.get("check"):
        print(
            tr(
                "core.taskcmd.run.3",
                "OK {target}: коммит спеки от {ref} несёт Lease: {matched} (коммитов спеки: {commits}, release(done): "
                "{release_leases})",
                target=out["target"],
                ref=out["ref"],
                matched=out["matched"],
                commits=out["commits"],
                release_leases=out["release_leases"],
            )
        )
        if out.get("verdict"):
            print(f"  {out['verdict']}")  # уровень виден и в --check, а не только во внутреннем словаре
        for w in out.get("warnings", []):
            print(f"[warn] {w['kind']}: {w['target']} — {w['detail']}", file=sys.stderr)
        return 0
    lease = f", Lease: {out['matched'][0]}" if out.get("matched") else (", --force" if out.get("forced") else "")
    journal = f", journal += {out['journal']}" if out.get("journal") else ""
    print(f"{out['file']}: {out['target']} → {out['marked']}{lease}{journal}  ({out['next']})")
    if out.get("verdict"):
        print(f"  {out['verdict']}")  # человек видит УРОВЕНЬ, а не только первый UUID из matched
    if out.get("journal_warn"):
        print(f"[warn] {out['journal_warn']}")
    return 0


def run_journal(args) -> int:
    sdd.setup_stdout()
    out = journal_sync(args.spec.replace("spec:", "", 1), args.ref or "HEAD")
    if "error" in out:
        print(f"[ERROR] {out['error']}")
        return 1
    print(
        tr(
            "core.taskcmd.run_journal.1",
            "{file}: += {added} {hashes}  (docs-only коммит интегратора)",
            file=out["file"],
            added=out["added"],
            hashes=out["hashes"],
        )
    )
    return 0


def register(sub) -> None:
    p = sub.add_parser(
        "task",
        help=tr(
            "core.taskcmd.register.1",
            "задачи: done <spec-id>#T-NN [--undo|--force|--check] [--ref REF] — отметка [x] на main (интегратор); "
            "journal <spec-id> — дозапись journal.md строками коммитов спеки",
        ),
    )
    s = p.add_subparsers(dest="task_cmd", required=True)
    j = s.add_parser("journal")
    j.add_argument("spec", help="<spec-id>")
    j.add_argument(
        "--ref", default="HEAD", help=tr("core.taskcmd.register.2", "откуда искать коммиты спеки (по умолчанию HEAD)")
    )
    j.set_defaults(func=run_journal)
    e = s.add_parser("evidence")
    e.add_argument("spec", help="<spec-id>")
    e.add_argument(
        "run",
        nargs="?",
        default="",
        help=tr("core.taskcmd.register.3", "'<suite> <результат> [детали]', например: \"e2e 101/101 (T-03)\""),
    )
    e.add_argument(
        "--who",
        default="",
        help=tr("core.taskcmd.register.4", "кто прогонял (по умолчанию — агент сессии / git user.name)"),
    )
    e.add_argument(
        "--amend-sha",
        action="store_true",
        help=tr(
            "core.taskcmd.register.5",
            "переписать @sha ПОСЛЕДНЕЙ строки прогона на текущий HEAD (после последнего коммита кода)",
        ),
    )
    e.add_argument(
        "--batch",
        metavar="FILE",
        help=tr("batch.help", "файл UTF-8 с результатами и метками trace, по одному на строку. Укажите --who"),
    )
    e.set_defaults(func=run_evidence)
    d = s.add_parser("done")
    d.add_argument("target", help=tr("core.taskcmd.register.6", "<spec-id>#T-NN (или task:<spec-id>#T-NN)"))
    d.add_argument("--undo", action="store_true", help=tr("core.taskcmd.register.7", "снять отметку (без проверки)"))
    d.add_argument(
        "--force",
        action="store_true",
        help=tr("core.taskcmd.register.8", "без сверки Lease: с release(done); пометка в journal.md"),
    )
    d.add_argument(
        "--check", action="store_true", help=tr("core.taskcmd.register.9", "только проверка (tasks.md не меняется)")
    )
    d.add_argument(
        "--ref",
        default=None,
        help=tr(
            "core.taskcmd.register.10",
            "откуда искать коммиты спеки (по умолчанию HEAD = main интегратора); default None — чтобы явный --ref "
            "отличался от умолчания (пара с --undo)",
        ),
    )
    d.set_defaults(func=run)
    i = sub.add_parser(
        "integrate",
        help=tr(
            "core.taskcmd.register.11",
            "интегратор: merge <branch> в main → validate --fix → task done по сверке Lease: → один docs-коммит → "
            "событие merged",
        ),
    )
    i.add_argument(
        "branch",
        nargs="?",
        help=tr(
            "core.taskcmd.register.12",
            "ветка задачи, например spec/<id>/T-NN (с --post-merge — необязательна: берётся из merge-коммита)",
        ),
    )
    i.add_argument(
        "--post-merge",
        metavar="SHA",
        help=tr(
            "core.taskcmd.register.13",
            "пост-merge половина по уже сделанному merge (джоб CI после кнопки Merge): task done по Lease:, журнал, "
            "docs-коммит, merged — rc 2, если SHA не merge-коммит",
        ),
    )
    i.add_argument(
        "--dry-run",
        action="store_true",
        help=tr("core.taskcmd.register.14", "без merge: коммиты, lease'ы, цели, checks и warnings"),
    )
    i.add_argument(
        "--no-coord",
        action="store_true",
        help=tr(
            "core.taskcmd.register.15",
            "без координации: merge + validate --fix + коммит, без task done/события",
        ),
    )
    i.add_argument(
        "--emit-only",
        action="store_true",
        help=tr(
            "core.taskcmd.register.16",
            "только опубликовать потерянное событие merged уже смерженной ветки (pending-файл, иначе реконструкция из "
            "git)",
        ),
    )
    i.set_defaults(func=run_integrate)
    y = sub.add_parser(
        "sync",
        help=tr(
            "core.taskcmd.register.17",
            "агент: git fetch + git merge --ff-only <remote>/<default> (кончик сервера, тот же, что у integrate) + "
            "события changes() с сохранённого курсора (rc 3 — требуется действие)",
        ),
    )
    y.add_argument(
        "--limit",
        type=int,
        default=50,
        help=tr(
            "core.taskcmd.register.18",
            "размер СТРАНИЦЫ (и хвост при первом запуске); лента дочитывается несколькими страницами, а "
            "выше потолка сервера значение зажимается — читать больше оно не заставит",
        ),
    )
    y.add_argument(
        "--no-merge", action="store_true", help=tr("core.taskcmd.register.19", "только события: ни fetch, ни merge")
    )
    y.add_argument(
        "--cursor",
        type=int,
        default=None,
        help=tr("core.taskcmd.register.20", "читать с этого курсора (перезаписывает .sdd/cursor)"),
    )
    y.set_defaults(func=run_sync)
    dd = sub.add_parser(
        "dod",
        help=tr(
            "core.taskcmd.register.21",
            "состояние приёмки спеки: пункты DONE, их условия и состояния (rc 1 — приёмке что-то мешает)",
        ),
    )
    dd.add_argument("spec", help="<spec-id>")
    dd.add_argument(
        "--json",
        action="store_true",
        help=tr(
            "core.taskcmd.register.22",
            "явно: stdout и так один JSON, строки для человека — в stderr",
        ),
    )
    dd.set_defaults(func=run_dod)


# ------------------------------------------------------------------ sdd dod


def dod(spec_id: str) -> dict:
    """`sdd dod <spec-id>` — состояние приёмки спеки как данные.

    → `{spec, applicable, items: [{text, checked, condition, state, detail}], ok, unchecked, failed, unknown}`.
    Состояния считает `validate.dod_items`: `ok` — машинное условие выполнено, `failed` — не выполнено
    (в том числе у отмеченного пункта: галочка не заменяет проверку), `manual` — условия нет.
    `ok: true` — приёмке ничто не мешает: все пункты отмечены, ни одного `failed`, ни одного условия
    с неизвестным типом.

    `applicable: false` — у главного документа нет **заголовка** секции DONE, то есть DoD этого класса живёт в
    `specs/definition-of-done.md` и на спеку не проецируется. Без этого поля пустой ответ обманывал:
    `{ok: true, items: []}` читалось как «приёмка сошлась», хотя не проверялось ничего.
    `ok` при этом остаётся `true` — «правило не применимо» не проблема,
    меняется только различимость. Спеки нет → `{error}`.

    `applicable` считается по заголовку, а не по числу пунктов: иначе пять форм записи критериев (отступ, `*`,
    нумерация, `###`, пустая секция) выглядели бы как «правила нет» — чем хуже разобран документ, тем
    спокойнее был бы ответ. «Заголовок есть, пунктов ноль» — `empty_section`, `ok: false`."""
    from . import validate

    spec_dir = sdd.SPECS_DIR / spec_id
    if not spec_dir.is_dir():
        return {"error": tr("core.taskcmd.dod.1", "спека specs/{spec_id} не найдена", spec_id=spec_id)}
    items = validate.dod_items(spec_dir)
    problems = validate.dod_problems(spec_dir)
    # applicable — по заголовку, не по числу разобранных пунктов: «правила нет» и «правило есть, и я его
    # не прочитал» — разные ответы
    return {
        "spec": spec_id,
        "applicable": sdd.dod_section(spec_dir),
        "items": items,
        "unchecked": problems["unchecked"],
        "failed": problems["failed"],
        "unknown": problems["unknown"],
        "empty_section": problems["empty_section"],
        "transfers": [transfer_line(t) for t in evidence_transfers(spec_id)],
        "ok": not (problems["unchecked"] or problems["failed"] or problems["unknown"] or problems["empty_section"]),
    }


def run_dod(args) -> int:
    """stdout — ровно один JSON, человеческие строки в stderr (как `integrate`/`sync`): состояние приёмки
    читают и глазами, и командой. `--json` ничего не меняет и оставлен для явности вызова из скриптов.
    rc 0 — приёмке ничто не мешает; 1 — есть неотмеченные пункты, `failed` или неизвестный тип условия."""
    import json

    sdd.setup_stdout()
    out = dod(args.spec)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    if "error" in out:
        print(f"[ERROR] {out['error']}", file=sys.stderr)
        return 1
    mark = {"ok": "+", "failed": "!", "manual": "·"}
    for i in out["items"]:
        box = "x" if i["checked"] else " "
        tail = f" — {i['detail']}" if i.get("detail") else ""
        print(f"  [{box}] {mark.get(i['state'], '?')} {i['text']}{tail}", file=sys.stderr)
    for bad in out["unknown"]:
        print(f"[ERROR] {bad}", file=sys.stderr)
    for moved in out.get("transfers", []):
        print(f"[info] {moved}", file=sys.stderr)
    if not out["applicable"]:  # пустой ответ обязан объяснять себя — и только когда заголовка действительно нет
        info = sdd.parse_spec_id(out["spec"]) or {}
        print(
            tr(
                "core.taskcmd.run_dod.1",
                "[info] {spec}: правило DoD не применяется — у класса `{value2}` секции DONE нет по шаблону; критерии "
                "приёмки класса — в specs/definition-of-done.md",
                spec=out["spec"],
                value2=info.get("type", "?"),
            ),
            file=sys.stderr,
        )
        return 0
    if out["empty_section"]:  # заголовок есть, пунктов ноль: «правило есть, и я его не прочитал»
        print(f"[warn] {out['spec']}: {out['empty_section'][0]}", file=sys.stderr)
        return 1
    if out["ok"]:
        print(
            tr(
                "core.taskcmd.run_dod.2",
                "[info] {spec}: DoD сходится ({len} пунктов)",
                spec=out["spec"],
                len=len(out["items"]),
            ),
            file=sys.stderr,
        )
        return 0
    if out["unchecked"]:
        print(
            tr("core.taskcmd.run_dod.3", "[warn] не отмечено пунктов: {len}", len=len(out["unchecked"])),
            file=sys.stderr,
        )
    if out["failed"]:
        print(
            tr(
                "core.taskcmd.run_dod.4",
                "[warn] условие не выполнено: {len} — отметка не заменяет проверку",
                len=len(out["failed"]),
            ),
            file=sys.stderr,
        )
    return 1


# ------------------------------------------------------------------ sdd sync


def my_targets(svc) -> dict:
    """Мои цели — три источника, у каждого holder-scope:

    * `held` — живые lease'ы этого holder'а из `read_state()` (снимок без уборки: `sync` не пишет);
    * `completed` — **мои** записи `completed` (`completed_by[target] == holder`), а не проектный
      `ready().completed_pending`: тот список общий, и через него чужая закрытая задача той же спеки
      сделала бы спеку «моей» — и `merged_mine` встал бы на чужой merge;
    * ветки задач этого чекаута (`branch_targets()`) — память, переживающая и истечение lease'а, и
      простановку `[x]`; без неё между задачами множество целей пустело бы, и merge собственной ветки
      проходил бы молча.

    `active` — {target: holder} всех живых lease'ов проекта (для `lost_targets`, чтобы `sync` не звал
    пишущий `list()`). `chain_ready` источником не служит: он даёт те же спеки, что и мои
    `completed`, но только через пишущий `ready()`."""
    out = {"held": set(), "completed": set(), "resources": set(), "specs": set(), "active": {}, "me": git_user()}
    try:
        state = svc.read_state()
        leases = state.get("leases", [])
        out["active"] = {x["target"]: x["holder"] for x in leases}
        for x in leases:
            if x["holder"] == svc.holder:
                out["held"].add(x["target"])
                out["resources"] |= set(x.get("resources") or [])
        out["completed"] = {tgt for tgt, holder in (state.get("completed_by") or {}).items() if holder == svc.holder}
    except Exception:
        try:  # координация старой версии: без read_state остаются активные lease'ы
            out["held"] = {x["target"] for x in svc.list(holder=svc.holder)}
        except Exception:
            pass
    out["branches"] = branch_targets()
    for target in out["held"] | out["completed"] | out["branches"]:
        if target.startswith(("task:", "spec:")):
            out["specs"].add(target.split(":", 1)[1].split("#", 1)[0])
    return out


def classify_events(
    events: list[dict], mine: dict, page: dict | None = None, cursor: int | None = None, ref: str | None = None
) -> list[dict]:
    """`warnings[] {target, kind, detail}`: `merged_mine` — событие `merged` называет
    мою спеку/цель, совет rebase называет `ref` — ref того же ответа `default_tip()`, что у git-стадии `sync`
    (иначе `diverged` и `merged_mine` одного ответа советовали бы два разных ref). Без ref не подсказываем команду.
    `spec_status_mine` — `spec_status` о моей спеке («приняли»/«вернули»), информирующий сигнал:
    приёмка ветки ревью даёт `merged` с пустыми `targets`, поэтому решение по спеке передаёт
    отдельное событие. `decision_overlap` — `decision`/`resource_changed` по
    ресурсу моих целей; `resync` — поле ответа `changes()`. `lease_lost` считается отдельно (`lost_targets`).
    События `remark` здесь игнорируются: сигнал `remark_open` строится из СОСТОЯНИЯ свёртки
    (`open_remark_signals`), а не из окна — иначе он жил бы один раз в той странице, где пришёл `add`,
    и исчезал со сдвигом курсора при всё ещё открытом замечании.

    За выход курсора за горизонт retention отвечает `store.changes` (`cursor < oldest - 1`).
    Клиент читает готовое поле. При `cursor == oldest - 1` доступно уже следующее событие,
    поэтому предупреждать о пропуске при первом `sync` на этой границе нельзя."""
    warnings: list[dict] = []
    seen_status: set[tuple[str, str]] = set()
    resync = (page or {}).get("resync")
    if resync:
        warnings.append(
            {"target": f"cursor:{cursor}" if cursor is not None else "cursor", "kind": "resync", "detail": str(resync)}
        )
    for e in events:
        kind, target, payload = e.get("kind"), e.get("target") or "", e.get("payload") or {}
        if kind == "merged":
            own = mine["held"] | mine["completed"] | mine.get("branches", set())
            targets = [t for t in payload.get("targets", []) if t in own]
            specs = {t.split(":", 1)[1].split("#", 1)[0] for t in payload.get("targets", []) if ":" in t}
            if targets or (specs & mine["specs"]):
                named = ", ".join(targets) or ", ".join(sorted(specs & mine["specs"]))
                onto = (
                    f"{ref} (git rebase {ref})" if ref else tr("core.taskcmd.classify_events.1", "кончик default-ветки")
                )
                warnings.append(
                    {
                        "target": target,
                        "kind": "merged_mine",
                        "detail": tr(
                            "core.taskcmd.classify_events.2",
                            "{value1} влита: {named} — ветку следующей задачи перебазируйте на {onto}",
                            value1=payload.get("branch", target),
                            named=named,
                            onto=onto,
                        ),
                    }
                )
        elif kind == "spec_status":
            spec_id = target.split(":", 1)[1] if target.startswith("spec:") else ""
            status = str(payload.get("status") or "")
            if spec_id in mine["specs"] and (spec_id, status) not in seen_status:
                seen_status.add((spec_id, status))  # approve пишет статус и в спеку, и в документ плана
                what = {
                    "approved": tr("core.taskcmd.classify_events.3", "принята — можно брать задачи (ready)"),
                    "in-review": tr(
                        "core.taskcmd.classify_events.4",
                        "возвращена на доработку — правьте документ, гейт ставится заново",
                    ),
                    "done": tr(
                        "core.taskcmd.classify_events.5",
                        "закрыта",
                    ),
                    "dropped": tr(
                        "core.taskcmd.classify_events.6",
                        "снята",
                    ),
                }.get(
                    status,
                    tr(
                        "core.taskcmd.classify_events.7",
                        "статус: {status}",
                        status=status,
                    ),
                )
                warnings.append(
                    {
                        "target": target,
                        "kind": "spec_status_mine",
                        "detail": tr(
                            "core.taskcmd.classify_events.8",
                            "ваша спека {spec_id} {what} ({value3})",
                            spec_id=spec_id,
                            what=what,
                            value3=payload.get("by") or tr("core.taskcmd.reviewer", "ревьюер"),
                        ),
                    }
                )
        elif kind in ("decision", "resource_changed"):
            touched = set(payload.get("resources", [])) | ({target} if target.count(":") == 1 else set())
            overlap = sorted(touched & mine["resources"])
            if overlap:
                warnings.append(
                    {
                        "target": target,
                        "kind": "decision_overlap",
                        "detail": tr(
                            "core.taskcmd.classify_events.9",
                            "{kind} задевает ваши ресурсы ({value2}): прочитайте ADR и при необходимости "
                            "поправьте план",
                            kind=kind,
                            value2=", ".join(overlap),
                        ),
                    }
                )
    return warnings


def open_remark_signals(state: dict, me: str) -> list[dict]:
    """`remark_open` из СОСТОЯНИЯ: открытые замечания, адресованные мне, —
    по одному на `id`, на каждый `sync`, пока замечание открыто. Сигнал из окна `changes()` исчезал бы
    со сдвигом курсора: доставка «не более одного раза» у канала, обещанного состоянием.
    `state` — ответ `remarks()`; пустое `me` — тишина: адресность без адресата не проверить."""
    from .approve import same_person

    if not me:
        return []
    out: list[dict] = []
    for r in state.get("remarks", []):
        if r.get("state") != "open" or not same_person(r.get("to"), me):
            continue
        rid = r.get("id", "")
        where = f"{r.get('doc', '?')}{' ' + r['req'] if r.get('req') else ''}"
        first = str(r.get("text") or "").splitlines()[0][:90]
        out.append(
            {
                "target": f"spec:{r.get('spec', '')}",
                "kind": "remark_open",
                "detail": tr(
                    "core.taskcmd.open_remark_signals.1",
                    "замечание {rid} к {where} от {value3}: {first} — решите: sdd remark resolve {rid} "
                    "--accepted|--rejected --why '…'",
                    rid=rid,
                    where=where,
                    value3=r.get("by", tr("core.taskcmd.reviewer_by", "ревьюера")),
                    first=first,
                ),
            }
        )
    return out


def lost_targets(active: dict, mine: dict, known: set[str] | None = None, holder: str | None = None) -> list[dict]:
    """`lease_lost` без `renew`: цель, которую я считал своей, отсутствует среди
    живых lease'ов или удерживается другим holder'ом. `renew` продлил бы лизу и замаскировал истечение TTL,
    на котором держится перехват, — `sync` остаётся читающей командой.

    `active` — {target: holder} живых lease'ов (из `read_state()`, а не из пишущего `list()`): истёкшие
    отсеяны запросом, поэтому сигнал не зависит от того, успел ли кто-нибудь реапнуть."""
    expected = set(known or set()) | mine["held"]
    if not expected:
        return []
    out: list[dict] = []
    for target in sorted(expected):
        who = active.get(target)
        if who is None:
            out.append(
                {
                    "target": target,
                    "kind": "lease_lost",
                    "detail": tr(
                        "core.taskcmd.lost_targets.1",
                        "остановитесь: цель больше не за вами (истёк TTL) — claim заново, следующий коммит несёт "
                        "новый Lease:",
                    ),
                }
            )
        elif holder is not None and who != holder:
            out.append(
                {
                    "target": target,
                    "kind": "lease_lost",
                    "detail": tr(
                        "core.taskcmd.lost_targets.2",
                        "остановитесь: цель держит другой holder ({value1}) — согласуйте или возьмите следующую задачу",
                        value1=who.split("/")[-1],
                    ),
                }
            )
    return out


def rebase_hint(mine: dict, tip: dict | None = None) -> str | None:
    """Подсказка про ветки цепочки: ветки задач моих спек, ещё не влитые в кончик default-ветки.
    Только текст — rebase выполняет агент (риск конфликта в его ветке). Кончик — ответ `default_tip()`:
    тот, что уже спросил `sync` (`tip`), а без него — свой вопрос БЕЗ fetch: подсказка сети не трогает.
    От локальной default-ветки считать нельзя: в отдельном клоне её не двигает ни одна команда, и влитая на
    сервере ветка числилась бы невлитой."""
    from . import hooks

    if not mine["specs"]:
        return None
    try:
        answer = tip if tip is not None else default_tip(fetch=False)
        main_name = answer["ref"]
        rows = hooks.git("branch", "--no-merged", answer["tip"], "--format=%(refname:short)", check=False, cwd=_rc())
    except Exception:
        return None
    branches = [
        b.strip()
        for b in rows.splitlines()
        if b.strip().startswith("spec/") and b.strip().split("/")[1] in mine["specs"]
    ]
    # `--no-merged` значит «ещё НЕ ВЛИТЫ», и это ось, НЕЗАВИСИМАЯ от «отстают»: ветка бывает впереди при
    # нулевом отставании — тогда `git rebase` отвечал бы «up to date» и ничего не менял, — и
    # бывает позади без своих коммитов, тогда `--no-merged` молчит вовсе. Поэтому текст говорит «не влиты»,
    # а не «отстают».
    return (
        tr(
            "core.taskcmd.rebase_hint.1",
            "ветки задач ещё не влиты в {main_name}: {value2} — это НЕ отставание; отставание считается отдельно: git "
            "rev-list --left-right --count {main_name}...<ветка>",
            main_name=main_name,
            value2=", ".join(branches),
        )
        if branches
        else None
    )


def branch_target(head: str | None = None) -> str | None:
    """Цель, которую агент считает своей, по git-ветке `spec/<spec-id>/T-NN` (AGENTS: одна задача = одна ветка
    = один holder). Нужна как источник ожиданий, не зависящий от координации: с истечением TTL цель исчезает и
    из `list(holder=me)`, и из `ready()`, поэтому без ветки потеря лизы не видна."""
    import re

    from . import hooks

    if head is None:
        try:
            head = hooks.git("rev-parse", "--abbrev-ref", "HEAD", cwd=_rc()).strip()
        except Exception:
            return None
    parts = (head or "").split("/")
    if len(parts) == 3 and parts[0] == "spec" and parts[1] and re.fullmatch(r"T-\d+", parts[2]):
        return f"task:{parts[1]}#{parts[2]}"
    return None


def git_user() -> str:
    """`git config user.name` этого чекаута — им подписаны коммиты и по нему адресуются замечания."""
    from . import hooks

    try:
        return hooks.git("config", "user.name", check=False, cwd=_rc()).strip()
    except Exception:
        return ""


def branch_targets() -> set[str]:
    """Цели веток задач этого чекаута: текущая ветка плюс локальные `spec/<spec-id>/T-NN` **моих** спек.
    Ветка — ожидание, которое переживает истечение lease'а и
    простановку `[x]`.

    «Моя» определяется по владельцу спеки (`owner` в front matter ↔ `git config user.name`), а не по тому,
    что ветка лежит в этом клоне: два агента ведут работу в одном репозитории, и `git branch` показывает
    ветки обоих. Спека не найдена или git
    молчит → ветка считается своей: терять сигнал о собственной работе хуже, чем изредка сказать лишнее.
    Сбой git → пусто: `sync` не обязан падать из-за подсказки."""
    from . import hooks
    from .approve import same_person

    out: set[str] = set()
    current = branch_target()
    if current:
        out.add(current)  # текущая ветка — всегда моя, кто бы ни был её последним автором
    try:
        rows = hooks.git("branch", "--list", "spec/*", "--format=%(refname:short)", check=False, cwd=_rc())
        me = hooks.git("config", "user.name", check=False, cwd=_rc()).strip()
    except Exception:
        return out
    for row in rows.splitlines():
        target = branch_target(row.strip())
        if not target:
            continue
        spec_id = target.split(":", 1)[1].split("#", 1)[0]
        owner = spec_owner(spec_id)
        if me and owner is not None and not same_person(owner, me):
            continue  # ветка задачи чужой спеки — не моё ожидание
        out.add(target)
    return out


def spec_owner(spec_id: str) -> str | None:
    """`owner` спеки из front matter главного документа; спеки нет / документ не читается → None."""
    try:
        d = sdd.SPECS_DIR / spec_id
        return ((sdd.file_front_matter(sdd.main_doc(d)) or {}).get("owner") or None) if d.is_dir() else None
    except Exception:
        return None


# Сколько страниц ленты `sdd sync` дочитывает за ОДИН вызов. Величина в одном месте: её подменяет тест,
# её называет предупреждение об обрезке, и по ней же считают цену вызова.
#
# Почему предел вообще есть: читатель может отстать на тысячи событий — десятки страниц по 50.
# Безусловное дочитывание превратило бы один `sync` в сотню запросов и ответ на тысячи событий — цена,
# которой никто не просил.
SYNC_MAX_PAGES = 20


def drain(svc, cursor: int, limit: int) -> tuple[list[dict], dict]:
    """События с курсора ДО КОНЦА ленты, но не больше `SYNC_MAX_PAGES` страниц за вызов.

    → (события в порядке курсора, ПОСЛЕДНЯЯ прочитанная страница). Курсор вызывающий берёт у страницы,
    то есть он равен концу последней ВОШЕДШЕЙ страницы и никогда не обгоняет отданное.

    Признак «лента кончилась» — неполная страница. На границе «ровно страница» это стоит одного лишнего
    запроса, который вернёт ноль: цена названа в тесте, иначе «дочитывать до конца» и «на короткой ленте
    ничего не изменилось» противоречили бы друг другу ровно на
    этом входе."""
    from ..coord.store import effective_page

    # Конец ленты судится по ЭФФЕКТИВНОМУ размеру страницы, а не по запрошенному: сервер зажимает
    # `limit` своим потолком, и при большем значении КАЖДАЯ страница приходит «неполной». Считать такую
    # страницу концом ленты значило бы молча терять всё остальное при `--limit` выше потолка. Число
    # берётся у ответчика хранилища, а не повторяется здесь: две копии разошлись бы молча.
    full = effective_page(limit)
    events: list[dict] = []
    page: dict = {"events": [], "next_cursor": cursor}
    at, resync, hit_cap = cursor, None, True
    for n in range(max(1, SYNC_MAX_PAGES)):
        page = dict(svc.changes(at, limit))  # копия: страница двойника/клиента не наша, чтобы её править
        # `resync` принадлежит ПЕРВОЙ странице — он про курсор читателя, — а ответ судят по ПОСЛЕДНЕЙ: сигнал
        # «события потеряны» переносится с первой, иначе он молча исчезал бы со второй. С последующих страниц
        # он не берётся вовсе: события, которые сборщик хранит ниже горизонта (цели с записью или лизой,
        # открытые замечания), могут занять больше страницы, и курсор следующей страницы обхода попадает в
        # разрыв под горизонтом — это артефакт самого обхода, а не потеря у читателя.
        if n == 0:
            resync = page.get("resync")
        else:
            page.pop("resync", None)
        got = page.get("events", []) or []
        events += got
        at = page.get("next_cursor", at)
        if len(got) < full:
            hit_cap = False  # страница неполная — лента кончилась, а не упёрлись в предел
            break
    if resync:
        page["resync"] = resync
    page["hit_cap"] = hit_cap
    return events, page


def name_what_is_left(out: dict, svc, skipped_before: int = 0, hit_cap: bool = False) -> None:
    """Назвать ЧИСЛОМ всё, что осталось непрочитанным: обрезку, потерю за горизонтом и хвост первого запуска.

    Числа спрашиваются у координации (`store.stats` → `last_cursor`), а не считаются клиентом по длине
    страницы: клиентский пересчёт мог разойтись с серверным на единицу,
    и ответ с уверенным неверным числом хуже ответа без числа.

    Пустой список `warnings` и код 0 сами по себе не подтверждают полноту ответа.
    Клиенту нужно знать, сколько событий осталось за курсором."""
    at = int(out.get("next_cursor") or 0)
    resync = any(w.get("kind") == "resync" for w in out["warnings"])
    # Хранилище спрашивается, только когда остаток ВОЗМОЖЕН: упёрлись в предел или курсор за горизонтом
    # retention. Неполная последняя страница означает, что лента на тот момент кончилась, и запрос
    # `stats` там — плата ни за что: честный счёт обращений к хранилищу не терпит лишнего вызова на КАЖДЫЙ
    # `sync`, и счётчик, смотрящий только на методы службы, такой вызов не увидит.
    if hit_cap or resync:
        last = int(svc.store.stats(svc.project).get("last_cursor") or 0)
        remaining = max(0, last - at)
        # Обрезка — это ПРЕДЕЛ, а не «в ленте что-то появилось»: неполная страница означает, что лента на
        # тот момент кончилась, и события, пришедшие после, не обрезка, а просто более новые. Без этого
        # различия предупреждение сыпалось бы на каждом коротком ответе — шум вместо сигнала.
        if remaining and hit_cap:
            out["warnings"].append(
                {
                    "target": f"cursor:{at}",
                    "kind": "behind",
                    "detail": tr(
                        "core.taskcmd.name_what_is_left.1",
                        "за курсором осталось {remaining} событий: прочитан предел {SYNC_MAX_PAGES} страниц за вызов — "
                        "повторите sdd sync",
                        remaining=remaining,
                        SYNC_MAX_PAGES=SYNC_MAX_PAGES,
                    ),
                }
            )
        oldest = out.get("oldest_cursor")
        if oldest is not None and resync:
            available = max(0, last - (int(oldest) - 1))
            for w in out["warnings"]:
                if w.get("kind") == "resync":
                    w["detail"] = tr(
                        "core.taskcmd.name_what_is_left.2",
                        "{detail}; с горизонта retention доступно к чтению {available} событий",
                        detail=w["detail"],
                        available=available,
                    )
    # Хвост первого запуска считается БЕЗ обращения к хранилищу и строится в ОДНОМ месте: две копии
    # этого предупреждения (в ветке раннего возврата и здесь) разошлись бы при первой правке текста.
    if skipped_before:
        out["warnings"].append(
            {
                "target": f"cursor:{at}",
                "kind": "tail_only",
                "detail": tr(
                    "core.taskcmd.name_what_is_left.3",
                    "первый запуск читает ХВОСТ: {skipped_before} событий старше хвоста пропущены намеренно (не стена "
                    "истории) — за ними sdd sync --cursor <n>",
                    skipped_before=skipped_before,
                ),
            }
        )


def sync(limit: int = 50, no_merge: bool = False, cursor: int | None = None) -> dict:
    """`sdd sync`: fetch и fast-forward к кончику default-ветки СЕРВЕРА + события `changes()` с курсора читателя.
    Только чтение координации и `merge --ff-only` — ни claim, ни renew, ни коммитов. Квалификация событий —
    `classify_events`.

    Кончик — ответ `default_tip()`, того же ответчика, что у `integrate`: своего fetch и своего выбора ref у
    `sync` нет. Сливается и default-ветка, на которой стоит HEAD: в отдельном клоне локальную `main` не двигает
    ни одна другая команда. Ветка со своими коммитами, разошедшаяся с кончиком, — предупреждение `diverged`, а
    не отказ: это нормальное рабочее состояние, и ранний возврат отнимал бы у агента события ленты."""
    import subprocess

    from . import hooks

    stage = "precondition"
    try:
        head = hooks.git("rev-parse", "--abbrev-ref", "HEAD", cwd=_rc()).strip()
    except Exception as exc:
        return {"error": tr("core.taskcmd.sync.1", "git недоступен ({exc})", exc=exc), "stage": stage}
    out: dict = {"ok": True, "branch": head, "merged": None, "events": [], "next_cursor": None, "warnings": []}
    answer = None
    if not no_merge:
        if hooks.git("status", "--porcelain", cwd=_rc()).strip():
            return {
                "error": tr("core.taskcmd.sync.2", "рабочее дерево не чистое — закоммитьте или уберите изменения"),
                "stage": stage,
                "branch": head,
                "hint": tr("core.taskcmd.sync.3", "git status; затем sdd sync"),
            }
        stage = "merge"
        try:
            answer = default_tip()
        except Exception as exc:
            # Ответчик не ответил вовсе — бросил исключение: fetch завис (`hooks.fetch_default` бросает
            # TimeoutExpired через 300 с), git не запустился (OSError), ошибка в самом ответчике. Его вызовы git
            # идут с check=False, поэтому «git вернул не 0» сюда не доходит. Любой такой отказ — тип и текст в
            # detail. Сдвигать не к чему, но лента событий от этого не зависит — тот же исход, что у невосстановимой
            # базы: предупреждение, а не traceback без JSON.
            answer = None
            out["base_source"] = "unrecoverable"
            out["base_warnings"] = []  # ответчик не ответил — его предупреждений нет
            out["warnings"].append(
                {
                    "target": f"branch:{head}",
                    "kind": "base_unavailable",
                    "detail": (
                        tr(
                            "core.taskcmd.sync.4",
                            "кончик default-ветки не получен ({value1}: {value2}) — fast-forward не выполнен",
                            value1=type(exc).__name__,
                            value2=sdd.redact_dsn(str(exc))[:160],
                        )
                    ),
                }
            )
    if answer is not None:
        out["base_source"] = answer["source"]
        # Предупреждения ответчика — отдельным полем, не в `warnings[]`: те — сигналы, по пустоте которых агент
        # судит «делать нечего», а источник базы назван всегда, в том числе там, где действия он не требует
        # (локальная `main` впереди сервера до push).
        out["base_warnings"] = list(answer["warnings"])
        tip_sha = hooks.git(
            "rev-parse", "--verify", "--quiet", f"{answer['tip']}^{{commit}}", check=False, cwd=_rc()
        ).strip()
        common = hooks.git("merge-base", "HEAD", tip_sha, check=False, cwd=_rc()).strip() if tip_sha else ""
        if not common:
            # Кончика нет как объекта или у ветки с ним нет общего предка: сдвигать не к чему, но лента
            # событий от этого не зависит — предупреждение, а не ранний возврат. О событиях detail молчит:
            # он пишется до их стадии, и при лежащей координации соврал бы.
            why = (
                tr("core.taskcmd.sync.5", "нет общего предка у {head} и {ref}", head=head, ref=answer["ref"])
                if tip_sha
                else tr("core.taskcmd.sync.6", "кончик '{ref}' не найден в репозитории", ref=answer["ref"])
            )
            out["warnings"].append(
                {
                    "target": f"branch:{head}",
                    "kind": "base_unavailable",
                    "detail": tr("core.taskcmd.sync.7", "{why} — fast-forward не выполнен", why=why),
                }
            )
        else:
            out["base_tip"] = tip_sha[:12]
            counts = hooks.git(
                "rev-list", "--left-right", "--count", f"{tip_sha}...HEAD", check=False, cwd=_rc()
            ).split()
            behind, ahead = (int(counts[0]), int(counts[1])) if len(counts) == 2 else (0, 0)
            # Расхождение — ОБА счёта ненулевые. Свои коммиты при нулевом «позади» (ветка содержит кончик) —
            # обычная работа над задачей: сдвигать нечего, сигнала нет.
            if behind and ahead:
                out["warnings"].append(
                    {
                        "target": f"branch:{head}",
                        "kind": "diverged",
                        "detail": (
                            tr(
                                "core.taskcmd.sync.8",
                                "{head} позади {ref} на {behind} и впереди на {ahead} коммит(ов) — fast-forward невозможен: "
                                "git rebase {ref_2} (конфликты решает holder ветки), затем sdd sync",
                                head=head,
                                ref=answer["ref"],
                                behind=behind,
                                ahead=ahead,
                                ref_2=answer["ref"],
                            )
                        ),
                    }
                )
            elif behind:
                before = hooks.git("rev-parse", "HEAD", cwd=_rc()).strip()
                proc = subprocess.run(
                    ["git", "merge", "--ff-only", tip_sha],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    cwd=_rc(),
                )
                if proc.returncode != 0:  # не расхождение (его счёт выше), а помеха рабочего дерева
                    return {
                        "error": tr("core.taskcmd.sync.9", "ff-merge {ref} не выполнен", ref=answer["ref"]),
                        "stage": stage,
                        "branch": head,
                        "detail": (proc.stderr or proc.stdout).strip()[:300],
                        "base_source": answer["source"],
                        "base_warnings": out["base_warnings"],
                        "hint": tr("core.taskcmd.sync.10", "git status; затем sdd sync"),
                    }
                after = hooks.git("rev-parse", "HEAD", cwd=_rc()).strip()
                out["merged"] = {"from": before[:12], "to": after[:12]} if before != after else None
    # --- события с курсора читателя: вся стадия под try, иначе падение координации в полёте даёт
    # traceback и пустой stdout вместо JSON
    stage = "coord"
    try:
        from ..coord.service import CoordService

        svc = CoordService.from_env()
        # Слива следа здесь НЕТ и быть не может: `emit` — пишущий метод, а `sdd sync` не вправе вызвать
        # ни одного (`sync` только читает и делает ff-merge). Места слива: `claim`, `release` и ПИШУЩАЯ
        # половина `integrate` (`_finish`), куда `--dry-run` не доходит.
        saved = read_cursor(svc.project) if cursor is None else int(cursor)
        skipped_before = 0
        if saved is None:  # первый запуск: хвост, а не стена истории
            head_page = svc.changes(0, 1)
            newest = svc.store.stats(svc.project).get("last_cursor") or 0
            saved = max(0, int(newest) - max(1, limit))
            out["first_run"] = True
            before_first = max(0, int(head_page.get("oldest_cursor") or 0) - 1)
            saved = max(saved, before_first)
            # Сколько событий ОСТАЛОСЬ ПОЗАДИ хвоста — по замыслу, но молча это выглядело бы как полный ответ.
            skipped_before = saved - before_first
        events, page = drain(svc, saved, limit)
        out["events"] = events
        out["next_cursor"] = page.get("next_cursor", saved)
        out["oldest_cursor"] = page.get("oldest_cursor")
        write_cursor(out["next_cursor"], svc.project)
        mine = my_targets(svc)  # квалификация событий
        known = set()
        target = branch_target()  # ветка задачи — ожидание, переживающее истечение TTL
        if target and target not in mine["completed"]:
            try:
                known = set() if svc.has_release(target) else {target}  # release(done) → ждём merge, а не потеряли
            except Exception:
                known = {target}
        # Ref текстов — ответ git-стадии; без него (`--no-merge`, отказ ответчика) — свой вопрос БЕЗ fetch, как у
        # подсказки. Один ответ на все тексты: `merged_mine`, `diverged` и подсказка называют один ref. Отказ
        # этого вопроса не роняет стадию событий: тексты тогда называют форму AGENTS.
        told = answer
        if told is None:
            try:
                told = default_tip(fetch=False)
            except Exception:
                told = None
        # `+=`, а не `=`: предупреждения git-стадии (`diverged`, `base_unavailable`) уже в ответе
        out["warnings"] += classify_events(
            out["events"], mine, page, saved, ref=told["ref"] if told else None
        ) + lost_targets(mine["active"], mine, known, svc.holder)
        name_what_is_left(out, svc, skipped_before, page.get("hit_cap", False))
        try:  # один вызов свёртки за sync;
            out["warnings"] += open_remark_signals(svc.remarks(), mine.get("me") or "")
        except Exception:  # сбой свёртки молчит и не стирает уже прочитанные события
            pass
        # Не ответил ни один вопрос — подсказки нет: свой вопрос `rebase_hint` был бы вторым тем же.
        hint = rebase_hint(mine, told) if told is not None else None
        if hint:
            out["hint"] = hint
    except Exception as exc:  # advisory: синхронизация с main не зависит от БД
        out["coord"] = "skipped"  # уже прочитанные события и курсор остаются в ответе
        out["coord_error"] = sdd.redact_dsn(exc)
    return out


def run_sync(args) -> int:
    import json

    sdd.setup_stdout()
    out = sync(args.limit, args.no_merge, args.cursor)
    print(json.dumps(out, ensure_ascii=False, indent=2))  # stdout — ровно один JSON-объект
    # Источник базы назван и на пути ошибки: отказ ff после подмены кончика без этих строк читался бы молча
    for w in out.get("base_warnings", []):
        print(f"[warn] base: {w}", file=sys.stderr)
    if "error" in out:
        print(f"[ERROR] {out['error']}" + (f" — {out['hint']}" if out.get("hint") else ""), file=sys.stderr)
        return 1
    if out.get("coord") == "skipped":
        # «merge выполнен» — только когда HEAD сдвинут: при `--no-merge`, нечего сдвигать, `diverged` и
        # `base_unavailable` слияния не было, и строка лгала бы
        print(
            tr(
                "core.taskcmd.run_sync.1",
                "[warn] координация недоступна ({value1}) — события не прочитаны",
                value1=out.get("coord_error"),
            )
            + (tr("core.taskcmd.run_sync.2", ", merge выполнен") if out.get("merged") else ""),
            file=sys.stderr,
        )
    if out.get("merged"):
        print(f"[info] {out['branch']}: {out['merged']['from']} → {out['merged']['to']}", file=sys.stderr)
    for w in out.get("warnings", []):
        print(f"[warn] {w.get('kind')}: {w.get('detail')}", file=sys.stderr)
    if out.get("hint"):
        print(f"[info] {out['hint']}", file=sys.stderr)
    # `behind` здесь по той же причине, что `lease_lost` и `resync`: ответ НЕ полон, и агенту надо
    # сделать шаг — повторить sync. Без кода возврата обрезка доходила бы только до того, кто читает
    # JSON глазами.
    if any(w.get("kind") in ("lease_lost", "resync", "behind") for w in out.get("warnings", [])):
        return 3  # успех, но требуется действие
    return 0


# ------------------------------------------------------------------ sdd integrate


def safe_quote_form() -> str:
    return tr(
        "core.taskcmd.module.4",
        "цитируйте запись в безопасной форме: экранируйте трубы `\\|` или снимите ведущий дефис",
    )


def journal_line_checked(line: str) -> str:
    """Строка журнала после ОДНОГО санитайзера и стража ПОЗИЦИИ головы.

    Свёртка — `common.journal_line_text` (переводы строк и повторные пробелы → один пробел). Предмет отказа —
    позиция: у законной строки голова `- <дата> <время> | <кто> | <вид> |` стоит ровно одна и в
    начале, а в хвосте (текст замечания, причина, детали прогона) головы нет. Так проходят все нынешние писатели
    (`evidence`, `approve` `process`, `integrate`, `mark`, `remark`). Подделка живёт в двух местах: в хвосте —
    цитата записи в `--why` могла бы лечь отдельной строкой и зеленить `evidence:`, — и в
    ПОЛЯХ головы (труба в подписанте сдвигает поля); поля собирает `common.journal_record`,
    здесь судится позиция. Отказ — `JournalLineRefused` с машинной причиной, образцом и выполнимой безопасной
    формой, не молчаливая правка."""
    folded = sdd.journal_line_text(line)
    head = sdd.JOURNAL_HEAD_RE.match(folded)
    if not head:
        raise sdd.JournalLineRefused(
            tr(
                "core.taskcmd.journal_line_checked.1",
                "строка журнала не записана: в начале нет головы записи `- <дата> <время> | <кто> | <вид> |`: "
                "«{value1}» — соберите строку через common.journal_record(who, kind, body)",
                value1=folded[:120],
            ),
            reason="no_head",
            line=folded,
        )
    inner = sdd.JOURNAL_HEAD_RE.search(folded, head.end())
    if inner:
        sample = inner.group(0)
        # Причина названа измеримо: свёрнутая строка записью НЕ является (parse_evidence 0),
        # опасна цитата записи ВНУТРИ строки — любой разрыв строки перед ней (правка руками, построчная подача)
        # делает её записью названного вида.
        raise sdd.JournalLineRefused(
            tr(
                "core.taskcmd.journal_line_checked.2",
                "строка журнала не записана: в хвосте после головы «{value1}» стоит ещё одна голова записи "
                "«{sample}» — цитата записи внутри строки: любой разрыв строки перед ней делает её записью вида "
                "`{value3}`; {SAFE_QUOTE_FORM}",
                value1=head.group(0),
                sample=sample,
                value3=inner.group("kind"),
                SAFE_QUOTE_FORM=safe_quote_form(),
            ),
            reason="head_in_tail",
            sample=sample,
            line=folded,
        )
    return folded


def journal_append(spec_id: str, line: str | list[str], *, at: int | None = None) -> str | None:
    """ЕДИНСТВЕННЫЙ писатель строк journal.md, кроме строк коммитов `journal_sync`: строка прогона
    (`evidence`), исход замечания (`remark`), обход (`approve` `process`), итог `integrate` — все через него, одним
    санитайзером и одним стражем (`journal_line_checked`). `at` — номер строки, которую строка ЗАМЕНЯЕТ на месте
    (перештамповка `@sha`, `amend_evidence_sha`): дописывания нет, страж тот же. Заголовок как у journal_sync,
    дедупликация дописываемой строки по точному тексту. → относительный путь файла или None (спеки нет);
    `JournalLineRefused` — строка похожа на запись и НЕ записана."""
    d = sdd.SPECS_DIR / spec_id
    if not d.is_dir():
        return None
    pending = [journal_line_checked(item) for item in (line if isinstance(line, list) else [line])]
    journal = d / "journal.md"
    text = sdd.norm(sdd.read_text(journal)) if journal.exists() else journal_header().format(ref=spec_id)
    if at is not None:
        lines = text.split("\n")
        if not 0 <= at < len(lines):
            raise IndexError(
                tr(
                    "core.taskcmd.journal_append.1",
                    "journal.md спеки {spec_id}: строки {at} нет (строк {len})",
                    spec_id=spec_id,
                    at=at,
                    len=len(lines),
                )
            )
        (lines[at],) = pending
        sdd.write_text(journal, "\n".join(lines).rstrip("\n") + "\n")
    else:
        existing = {ln.strip() for ln in text.splitlines()}
        additions = [ln for ln in dict.fromkeys(pending) if ln not in existing]
        updated = text
        if additions:
            if updated and not updated.endswith("\n"):
                updated += "\n"
            updated += "\n".join(additions) + "\n"
        if isinstance(line, list):
            lines = updated.split("\n")
            visible = {lines[i].strip() for i, _ in sdd.evidence_records(updated)}
            if not set(pending) <= visible:
                raise sdd.JournalLineRefused(
                    tr("batch.hidden", "пакет не виден читателю журнала, проверьте разметку journal.md"),
                    reason="hidden_batch",
                )
        if additions:
            sdd.write_text(journal, updated)
    return journal.relative_to(sdd.REPO).as_posix()


def _branch_leases(branch: str, rng: str | None = None, base: str | None = None) -> tuple[list[str], list[str]]:
    """(коммиты диапазона без merge-коммитов, lease'ы из их трейлеров Lease:, lower, порядок появления).
    Один вызов git на ветку.

    Нужны коммиты ветки, которых нет в базовой ревизии. Две точки в `git log <base>..<branch>`
    задают именно эту разность. Три точки дали бы симметрическую разность, и в `commits`
    попали бы коммиты основной ветки и чужие трейлеры `Lease:`. У `branch_diff` другая задача,
    поэтому там три точки используются намеренно.

    Для `--emit-only` вызывающий передаёт диапазон `rng` по родителям merge-коммита.
    В остальных случаях база — ветка по умолчанию. При `--dry-run` локальный `HEAD` может
    отставать от неё. Выбор такого `HEAD` дал бы лишние коммиты и чужие аренды.
    При обычном `integrate` совпадение `HEAD` с основной веткой проверяется заранее.
    Если имя основной ветки уже известно, его можно передать в `base`, чтобы не запрашивать
    имя повторно для каждой ветки."""
    from . import hooks

    if rng is None and base is None:
        base = hooks.default_branch(cwd=_rc())  # прямой вызов; integrate передаёт main_name — один git на ветку
    out = hooks.git("log", "--no-merges", "--format=%x1e%H%x1f%B", rng or f"{base}..{branch}", cwd=_rc())
    shas: list[str] = []
    leases: list[str] = []
    for rec in out.split("\x1e"):
        if "\x1f" not in rec:
            continue
        sha, body = rec.split("\x1f", 1)
        shas.append(sha.strip())
        for lid in hooks.LEASE_RE.findall(body):
            if lid.lower() not in leases:
                leases.append(lid.lower())
    return shas, leases


def _pending_path(merge_commit: str):
    return sdd.REPO / ".sdd" / f"pending-merged-{merge_commit}.json"


def _save_pending(payload: dict) -> str | None:
    """Payload события merged → .sdd/pending-merged-<sha>.json (основной источник для --emit-only)."""
    import json

    try:
        p = _pending_path(payload["merge_commit"])
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
        return p.relative_to(sdd.REPO).as_posix()
    except Exception:
        return None


def _warnings_for(svc, targets: list[str], completed_targets: set[str]) -> list[dict]:
    """`warnings[]`: stale_release — done-события есть, но последний release ≠ done
    (запись completed снята фактом влития, чужим ready без remote с отметкой или своим abandon/failed); retention —
    has_release есть, done-событий уже нет."""
    warnings: list[dict] = []
    for t in targets:
        try:
            ids = svc.done_lease_ids(t)
            if ids and t not in completed_targets:
                warnings.append(
                    {
                        "target": t,
                        "kind": "stale_release",
                        "detail": tr(
                            "core.taskcmd._warnings_for.1",
                            "события released(done) есть, но запись completed снята (факт влития, чужой "
                            "ready без remote с отметкой или abandon/failed) — отметка пойдёт по старому lease",
                        ),
                    }
                )
            if not ids and svc.has_release(t):
                warnings.append(
                    {
                        "target": t,
                        "kind": "retention",
                        "detail": tr(
                            "core.taskcmd._warnings_for.2",
                            "completed есть, события released(done) за горизонтом retention — сверка Lease: невозможна",
                        ),
                    }
                )
        except Exception:
            break
    return warnings


def branch_diff(branch: str, base: str = "HEAD") -> list[str]:
    """Файлы, которые изменила **сама ветка**.

    **Вопрос:** что ветка сделала с файлами относительно точки расхождения — это `<base>...<branch>`, три
    точки, то есть дифф от merge-base (в `git diff` три точки значат именно это, а не симметрическую
    разность, как в `git log`; соседний `_branch_leases` задаёт другой вопрос и берёт две). Две точки
    (`<base>..<branch>`) отвечают на другой вопрос — «чем различаются деревья» — и
    включают правки `main`: отставшая ветка выглядела бы меняющей документы, которых не касалась.

    Меняется только ЛЕВЫЙ ЯКОРЬ, а не способ сравнения: на
    отставшем чекауте `merge-base(HEAD, branch)` — не то же, что `merge-base(<remote>/<default>, branch)`.
    Умолчание `HEAD` действует для вызывающих, которые базу не передают."""
    from . import hooks

    return [
        f.strip() for f in hooks.git("diff", "--name-only", f"{base}...{branch}", cwd=_rc()).splitlines() if f.strip()
    ]


def branch_approvals(branch: str, diff: list[str], prefix: str) -> dict[str, str | None]:
    """Файлы `approvals/*.md`, которые ветка меняет, — их содержимое в ветке: имя файла → текст
    (`None` — ветка файл удалила). Нужен, чтобы гейт-запись и документ сравнивались из одной ревизии.
    `diff` — список от `branch_diff()` (merge-base): двухточечный дифф подсунул бы сюда approvals,
    изменённые в `main`, и запись ветки «нашлась» бы там, где ветка её не трогала."""
    from . import hooks

    root = f"{prefix}approvals/"
    out: dict[str, str | None] = {}
    for path in diff:
        if not (path.startswith(root) and path.endswith(".md")):
            continue
        text = hooks.git("show", f"{branch}:{path}", cwd=_rc(), check=False)
        out[path[len(root) :]] = text or None
    return out


def branch_gate_records(approvals: dict[str, str | None]) -> dict[str, dict]:
    """Записи гейтов, которые несёт ветка: путь документа (от SDD-корня) → последняя запись про него.
    Порядок тот же, что у `validate.latest_gate_record`: файлы по алфавиту, внутри файла — последняя запись."""
    from . import validate

    out: dict[str, dict] = {}
    for name in sorted(approvals):
        text = approvals[name]
        if not text:
            continue
        for record in validate.approval_records_text(text):
            for key in record["hashes"]:
                out[key] = record
    return out


def default_tip(fetch: bool = True) -> dict:
    """Кончик default-ветки — ОДИН ответчик для `sync`, `rebase_hint` и, через `resolve_base`, `integrate`.

    → {"tip": <sha или имя локальной ветки>, "ref": <имя для текста>, "source": "remote"|"remote-stale"|"local"|
       "local-ahead", "warnings": [str…]}. `source` и `warnings` существуют потому, что подмена обязана быть
    СЛЫШНОЙ: молчаливый откат к локальной ветке — это и есть дефект. `ref` — то, что человек напечатает в
    `git rebase <ref>`: именованный ref сервера (`origin/main`), а там, где кончик локальный, — имя ветки.

    Порядок: `fetch_default()` (сеть — отдельный отключаемый шаг, не внутри резолвера) → `remote_base_sha()`.
    Пусто — значит ref'а нет вовсе (клон без remote, копия e2e): берём локальную default-ветку и говорим об
    этом вслух. Fetch не прошёл при существующем ref — ссылки на месте, но могли устареть: это ДРУГОЙ случай
    и другой `source`, сливать их нельзя. `fetch=False` — для вызывающего, которому сеть запрещена
    (`sdd sync --no-merge`): ссылки берутся как есть, и это названо так же, как неудавшийся fetch.

    Половина «диапазон» (`range_base`) здесь НЕ живёт намеренно: на ветке, которая ПОЗАДИ кончика без своих
    коммитов, `range_base` отказывает «обратным диапазоном», а для `sync` это ровно обычный случай —
    fast-forward. Диапазон нужен `integrate`, и его добавляет `resolve_base`."""
    from . import hooks

    fetched = hooks.fetch_default(cwd=_rc()) if fetch else False
    sha = hooks.remote_base_sha(cwd=_rc())
    warnings: list[str] = []
    if not sha:
        local = hooks.default_branch(cwd=_rc())
        warnings.append(
            tr(
                "core.taskcmd.default_tip.1",
                "remote не найден: база взята от локальной ветки '{local}'. Счёт коммитов, лиз и целей может быть "
                "ЗАВЫШЕН, если ваша '{local}' отстала от сервера",
                local=local,
            )
        )
        return {"tip": local, "ref": local, "source": "local", "warnings": warnings}
    if not fetched:
        warnings.append(
            tr(
                "core.taskcmd.default_tip.2",
                "fetch не прошёл: база взята по имеющимся ссылкам remote — они могли устареть",
            )
            if fetch
            else tr(
                "core.taskcmd.default_tip.3",
                "fetch не делался: база взята по имеющимся ссылкам remote — они могли устареть",
            )
        )
    # ЗЕРКАЛЬНЫЙ случай: не чекаут отстал от сервера, а СЕРВЕР отстал от локальной default-ветки (коммиты
    # ещё не запушены). Тогда база от `<remote>/<default>` втягивает в диапазон ветки коммиты самой main —
    # тот же сбой с обратной стороны. Один устаревший ref ломает три шага сразу: тот же ответ уходит базой
    # в `gate_stale_warnings`.
    # Правило: база — более ПРОДВИНУТЫЙ из известных кончиков. Считается двумя счётчиками, а не проверкой
    # предковости: `rev-list --count` отвечает stdout'ом, и расхождение (оба счётчика ненулевые) отличимо
    # от «строго впереди» — там базу оставляем за remote'ом, и общего предка находит `range_base`.
    local_name = hooks.default_branch(cwd=_rc())
    local_sha = hooks.git(
        "rev-parse", "--verify", "--quiet", f"{local_name}^{{commit}}", cwd=_rc(), check=False
    ).strip()
    source = "remote-stale" if not fetched else "remote"
    remote_ref = hooks.remote_default_ref(cwd=_rc())
    ref = remote_ref.removeprefix("refs/remotes/") if remote_ref else sha[:12]
    if local_sha and local_sha != sha:
        ahead = hooks.git("rev-list", "--count", f"{sha}..{local_sha}", cwd=_rc(), check=False).strip() or "0"
        behind = hooks.git("rev-list", "--count", f"{local_sha}..{sha}", cwd=_rc(), check=False).strip() or "0"
        if ahead != "0" and behind == "0":
            warnings.append(
                tr(
                    "core.taskcmd.default_tip.4",
                    "remote отстал: '{local_name}' впереди {value2} на {ahead} коммит(ов) и содержит его — база взята от "
                    "локальной ветки, иначе её собственные коммиты попали бы в диапазон ветки",
                    local_name=local_name,
                    value2=sha[:12],
                    ahead=ahead,
                )
            )
            sha, ref, source = local_sha, local_name, "local-ahead"
        elif ahead != "0" and behind != "0":
            warnings.append(
                tr(
                    "core.taskcmd.default_tip.5",
                    "локальная '{local_name}' и {value2} РАЗОШЛИСЬ (+{ahead}/-{behind}) — база остаётся за remote'ом, "
                    "диапазон считается от общего предка",
                    local_name=local_name,
                    value2=sha[:12],
                    ahead=ahead,
                    behind=behind,
                )
            )
    return {"tip": sha, "ref": ref, "source": source, "warnings": warnings}


def resolve_base(branch: str) -> dict:
    """База диапазона для `integrate` и его спутников: кончик — ответ `default_tip()`, диапазон — `range_base`.

    → {"base": <sha или имя>, "tip": …, "source": "remote"|"remote-stale"|"local"|"local-ahead",
       "requested": <sha|None>, "warnings": [str…]}.

    `range_base` зовётся с `cwd=_rc()`: ушедшая вперёд база — норма, а не отказ, и вторым значением он
    возвращает запрошенную, чтобы вызывающий назвал обе."""
    from . import hooks

    answer = default_tip()
    sha, source, warnings = answer["tip"], answer["source"], list(answer["warnings"])
    if source == "local":
        # `tip` обязателен на КАЖДОМ непустом пути ответа: вызывающий читает его ключом, а не `.get`, чтобы
        # пропущенное поле падало сразу и громко, а не превращалось в тихий `None` где-то в проходе (б).
        # Здесь кончик — имя локальной ветки: `git show main:<path>` разрешается в её вершину, то есть ровно
        # то же поведение, что и без подстановки SHA. (Путь `unrecoverable` поля не несёт намеренно:
        # вызывающий проверяет `"error" in resolved` и до чтения `tip` не доходит.)
        return {"base": sha, "tip": sha, "source": "local", "requested": None, "warnings": warnings}
    try:
        actual, requested = hooks.range_base(sha, branch, cwd=_rc())
    except hooks.GitError as exc:
        # Три невосстановимых случая (нет объекта базы, обратный диапазон, нет общего предка) `range_base`
        # РАЗЛИЧАЕТ своими сообщениями, но бросает. `integrate` на этом месте не бросает и всегда
        # отвечает словарём; отдать вызывающему traceback вместо `{"error": …}` значит
        # заменить «отказ с внятной причиной» на аварию. Причину сохраняем дословно.
        return {
            "error": tr("core.taskcmd.resolve_base.1", "база диапазона непригодна: {exc}", exc=exc),
            "source": "unrecoverable",
            "warnings": [],
        }
    if requested:
        warnings.append(
            tr(
                "core.taskcmd.resolve_base.2",
                "база {value1} ушла вперёд относительно ветки — диапазон считается от общего предка {value2}",
                value1=requested[:12],
                value2=actual[:12],
            )
        )
    # `base` и `tip` — РАЗНЫЕ ответы на разные вопросы, и одним полем их держать нельзя.
    # `base` — merge-base: от него считаются коммиты и лизы ВЕТКИ, и отмотка `range_base` здесь верна.
    # `tip` — кончик default-ветки: из него читается текст документа «как он выглядит в main СЕЙЧАС»
    # (проход (б) `gate_stale_warnings`). На merge-base правок main ещё нет, `git show` отдаёт пустоту, и
    # проход молча делает `continue` — ноль предупреждений там, где обязано быть одно. С ИМЕНЕМ ветки
    # `git show main:<path>` сам даёт кончик, а с SHA merge-base — пустоту, поэтому кончик передаётся
    # отдельным полем.
    return {"base": actual, "tip": sha, "source": source, "requested": requested, "warnings": warnings}


def gate_stale_warnings(
    branch: str, base: str | None = None, tip: str | None = None, main_name: str | None = None
) -> list[dict]:
    """`warnings[] {kind: gate_stale}` — гейт-документы, которые ветка меняет так, что запись гейта перестанет
    им соответствовать. Считается ДО merge и не трогает дерево: список файлов
    `branch_diff(<branch>, base)`, содержимое — `git show <branch>:<path>` (+1 `show` на документ).
    Список файлов — от merge-base (`branch_diff`): проверяется то, что сделала ветка, а не то, чем она
    разошлась с `main`.

    `base` передаёт вызывающий — та же база, от которой посчитан остальной ответ `--dry-run`, иначе
    предупреждения считались бы от `HEAD` отставшего
    чекаута, и тот же ответ содержал бы два разных мнения о том, что такое `main`. Умолчание `None` → `HEAD`,
    поведение для вызывающих без базы.
    Запись гейта берётся из той же ревизии, что и документ: для файлов `approvals/`, которые ветка меняет,
    источником служит их содержимое в ветке — иначе ветка пере-approve (документ и его новая запись в одном
    диффе) сравнивалась бы со старой записью дерева интегратора и давала ложный сигнал.
    Проходов два, по числу сторон пары: (а) документы, изменённые веткой,
    против записей ветки; (б) документы, которых ветка НЕ трогает, но чьи записи она несёт, — против текста
    `main` (`git show <tip>:<path>`, где `tip` — КОНЧИК default-ветки, а не merge-base): ревьюер одобрил свою
    копию, а документ с тех пор уехал. Кончик передаёт вызывающий отдельным полем: от merge-base правок main
    ещё нет, и проход (б) видел бы пустой текст вместо уехавшего документа. Документ,
    попавший в (а), в (б) не считается — одно расхождение, одно предупреждение.
    Нет git/истории или сломанный вызов → пусто: предупреждение не обязано ронять интеграцию."""
    from . import hooks, validate

    try:
        prefix = sdd.sdd_prefix()
        gated: dict[str, Path] = {}
        for doc in validate.gate_candidates():
            try:  # документ вне репозитория (пути-константы модуля) в diff ветки попасть не может
                gated[doc.relative_to(sdd.REPO).as_posix()] = doc
            except ValueError:
                continue
        anchor = base or "HEAD"  # база передана вызывающим: тот же ответ, что у остального --dry-run
        tip_anchor = tip or "HEAD"  # КОНЧИК default-ветки — только для прохода (б); без него — HEAD, как у anchor
        diff = branch_diff(branch, base=anchor)
        changed = [f for f in diff if f in gated]
        approvals = branch_approvals(branch, diff, prefix)
        out: list[dict] = []
        mr = sdd.gates_mode() == "mr"
        # режим mr: записи — гейт-коммиты истории ветки; «запись, которую несёт ветка» — гейт-коммит из anchor..branch
        index = validate.gate_record_index(approvals, ref=branch)  # один проход на весь вызов
        if mr:
            # Диапазон — от `anchor`, то есть от ТОЙ ЖЕ базы, что у остального ответа: второй, независимый
            # резолвер базы внутри той же функции дал бы два мнения о том, что такое `main`.
            # На отставшем чекауте локальная `main` устарела, и чужой гейт-коммит, давно
            # уехавший в main, попал бы в «записи, которые несёт ветка»: ветка получила бы предупреждение о
            # документе, которого не касалась. Режим `mr` — продакшн-режим гейтов платформы, поэтому это
            # важнее всего именно там.
            new_commits = set(hooks.git("rev-list", f"{anchor}..{branch}", cwd=_rc(), check=False).split())
            branch_records = {key: rec for key, rec in index.items() if rec.get("commit") in new_commits}
        else:
            branch_records = branch_gate_records(approvals)
    except hooks.GitMissing:
        return []  # git недоступен вовсе — проверять нечего, это не поломка
    except Exception as exc:
        # Подготовка (список документов, дифф, индекс) сорвалась до первой находки: терять нечего,
        # но молчать нельзя — молчание читается как «расхождений нет».
        if _no_history(exc):
            return []  # пустой репозиторий или ветка без merge-base: данных нет
        return [_stale_error(branch, exc)]
    # Дальше — try на КАЖДЫЙ документ: ошибка одного добавляется к находкам, а не заменяет их
    # (один try на весь проход при сбое на n-м документе терял бы n-1 найденных расхождений, оставив одну
    # ошибку).
    for path in changed:  # (а) ветка меняет документ
        try:
            text = hooks.git("show", f"{branch}:{path}", cwd=_rc())
            if mr:
                text = validate.git_gate_text(text)
            drift = validate.gate_drift_for_text(gated[path], text, approvals, index=index)
        except Exception as exc:
            out.append(_stale_error(path[len(prefix) :] if path.startswith(prefix) else path, exc))
            continue
        if drift:
            out.append(
                {
                    "target": drift["doc"],
                    "kind": "gate_stale",
                    "detail": tr(
                        "core.taskcmd.gate_stale_warnings.1",
                        "{gate} записан ({by}, {at}), ветка меняет документ — после merge потребуется пере-approve",
                        gate=drift["gate"],
                        by=drift["by"],
                        at=drift["at"],
                    ),
                }
            )
    for key, record in branch_records.items():  # (б) ветка меняет запись, документ — в main
        path = f"{prefix}{key}"
        if path in set(changed) or path not in gated:
            continue  # уже посчитано проходом (а) либо документ не под гейтом
        try:
            # КОНЧИК, а не merge-base: вопрос прохода (б) — «как документ выглядит в main СЕЙЧАС», а на
            # merge-base правки main ещё нет, `git show` вернул бы пустоту, и `continue` ниже съел бы документ
            # целиком. Диапазон при этом по-прежнему считается от `anchor`: это разные вопросы.
            text = hooks.git("show", f"{tip_anchor}:{path}", cwd=_rc(), check=False)
            if not text:
                continue  # документа в базе ещё нет (его создаёт другая ветка)
            if mr:
                text = validate.git_gate_text(text)
            drift = validate.drift_of_record(record, key, text)
            if drift and not main_name:
                main_name = hooks.default_branch(cwd=_rc())
        except Exception as exc:
            out.append(_stale_error(key, exc))
            continue
        if drift:
            out.append(
                {
                    "target": key,
                    "kind": "gate_stale",
                    "detail": tr(
                        "core.taskcmd.gate_stale_warnings.2",
                        "{gate} записан веткой ({by}, {at}), но документ в {main_name} изменился после этой "
                        "записи — обновите ветку (git merge {main_name}) и одобрите заново",
                        gate=drift["gate"],
                        by=drift["by"],
                        at=drift["at"],
                        main_name=main_name,
                    ),
                }
            )
    return out


def _stale_error(target: str, exc: Exception) -> dict:
    """Ошибка проверки как находка: с именем документа (или ветки, если сорвалась подготовка)."""
    return {
        "target": target,
        "kind": "gate_stale_error",
        "detail": tr(
            "core.taskcmd._stale_error.1",
            "проверка gate_stale не выполнена ({value1}: {value2}) — расхождение «запись гейта ↔ документ» по "
            "{target} осталось непроверенным",
            value1=type(exc).__name__,
            value2=str(exc)[:160],
            target=target,
        ),
    }


def _no_history(exc: Exception) -> bool:
    """Отсутствие истории — не поломка: пустой репозиторий, ветка без merge-base, неизвестная ревизия.
    Отличаем по тексту git-ошибки, чтобы не превращать нормальное состояние в предупреждение."""
    text = str(exc).lower()
    return any(
        s in text
        for s in (
            "unknown revision",
            "bad revision",
            "does not have any commits",
            "no merge base",
            "ambiguous argument",
        )
    )


def _published(commit: str, remotes: list[str]) -> bool:
    """Compare with the server's actual default tip, not a possibly stale tracking ref."""
    import subprocess

    from . import hooks

    if not remotes:
        return True
    remote = next((name for name in hooks.REMOTE_ORDER if name in remotes), min(remotes))
    try:
        result = subprocess.run(
            ["git", "ls-remote", "--symref", "--exit-code", remote, "HEAD"],
            capture_output=True,
            timeout=30,
            cwd=_rc(),
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    ref = "refs/heads/" + hooks.default_branch(cwd=_rc())
    return result.returncode == 0 and result.stdout.decode(errors="replace").splitlines() == [
        f"ref: {ref}\tHEAD",
        f"{commit}\tHEAD",
    ]


def emit_only(branch: str) -> dict:
    """`sdd integrate --emit-only <branch>`: публикация потерянного события merged уже смерженной ветки —
    из pending-файла (основной путь) либо реконструкцией из git (fallback; ff: merge_commit = tip)."""
    import json
    import subprocess

    from . import hooks

    if (
        subprocess.run(
            ["git", "merge-base", "--is-ancestor", branch, "HEAD"], capture_output=True, cwd=_rc()
        ).returncode
        != 0
    ):
        return {
            "error": tr(
                "core.taskcmd.emit_only.1",
                "'{branch}' ещё не смержена в HEAD — сначала sdd integrate",
                branch=branch,
            ),
            "stage": "precondition",
            "branch": branch,
        }
    remotes = hooks.git("remote", cwd=_rc()).splitlines()
    head = hooks.git("rev-parse", "HEAD", cwd=_rc()).strip()
    if not _published(head, remotes):
        return {
            "error": tr("core.taskcmd.unpublished", "Общая ветка не подтверждает HEAD. Проверьте push и повторите."),
            "stage": "precondition",
            "branch": branch,
        }
    payload, pending = None, None
    for p in sorted((sdd.REPO / ".sdd").glob("pending-merged-*.json")):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        if data.get("branch") == branch:
            sha = data.get("merge_commit")
            if (
                not isinstance(sha, str)
                or not re.fullmatch(r"[a-f0-9]{40,64}", sha)
                or subprocess.run(
                    ["git", "merge-base", "--is-ancestor", sha, "HEAD"], capture_output=True, cwd=_rc()
                ).returncode
            ):
                return {
                    "error": tr("core.taskcmd.stale_pending", "HEAD не содержит merge из pending."),
                    "stage": "precondition",
                    "branch": branch,
                }
            payload, pending = data, p
            break
    # A Git merge alone may still be missing its task marks. Only replay a verified delivery.
    verified = payload.pop("_published_head", None) if payload else None
    if remotes and verified != head:
        return {
            "error": tr(
                "core.taskcmd.unverified_pending",
                "Для этой ревизии нет подтверждённого события. Выполните sdd integrate --post-merge <SHA>.",
            ),
            "stage": "precondition",
            "branch": branch,
        }
    if payload is None:  # fallback: реконструкция из git
        tip = hooks.git("rev-parse", branch, cwd=_rc()).strip()
        merge_commit, rng = None, None
        for rec in hooks.git("log", "--merges", "--format=%H %P", "-n", "200", "HEAD", cwd=_rc()).splitlines():
            parts = rec.split()
            if len(parts) >= 3 and parts[2] == tip:
                merge_commit, rng = parts[0], f"{parts[1]}..{parts[2]}"
                break
        if merge_commit is None:  # ff-merge: второго родителя нет, tip = merge_commit
            merge_commit = tip
            commits, leases = [], []
            for rec in hooks.git("log", "--format=%x1e%H%x1f%B", "-n", "50", tip, cwd=_rc()).split("\x1e"):
                if "\x1f" not in rec:
                    continue
                sha, body = rec.split("\x1f", 1)
                if not hooks.LEASE_RE.search(body) and not hooks.SPEC_REF_RE.search(body):
                    break  # точка расхождения с прежним main — по трейлерам
                commits.append(sha.strip())
                for lid in hooks.LEASE_RE.findall(body):
                    if lid.lower() not in leases:
                        leases.append(lid.lower())
        else:
            commits, leases = _branch_leases(branch, rng=rng)
        try:
            from ..coord.service import CoordService

            svc = CoordService.from_env()
            lease_targets = svc.targets_for_leases(leases) if leases else {}
        except Exception as exc:
            return {
                "error": tr(
                    "core.taskcmd.emit_only.2",
                    "координация недоступна ({value1})",
                    value1=sdd.redact_dsn(exc),
                ),
                "stage": "emit",
                "branch": branch,
            }
        targets = sorted(set(lease_targets.values()))
        payload = {
            "branch": branch,
            "merge_commit": merge_commit,
            "commits": commits,
            "targets": targets,
            "leases": leases,
            "skipped": [{"lease": x, "reason": "no_release"} for x in leases if x not in lease_targets],
        }
    try:
        from ..coord.service import CoordService

        svc = CoordService.from_env()
        ev = svc.emit("merged", f"branch:{branch}", payload, idempotency_key=f"merged:{payload['merge_commit']}")
    except Exception as exc:
        return {
            "error": tr(
                "core.taskcmd.emit_only.3",
                "координация недоступна ({value1}) — pending-файл сохранён, повторите позже",
                value1=sdd.redact_dsn(exc),
            ),
            "stage": "emit",
            "branch": branch,
        }
    if pending is not None:
        try:
            pending.unlink()
        except Exception:
            pass
    return {
        "ok": True,
        "emit_only": True,
        "branch": branch,
        "merge_commit": payload["merge_commit"],
        "targets": payload.get("targets", []),
        "event": {"cursor": ev.get("cursor")},
        "source": "pending" if pending is not None else "git",
    }


_GRAPH_REBUILD_WARNED: set[str] = set()
"""Причины, о которых уже сказано в этом процессе.

Подсказка о недоступном графе печатается ОДИН раз на процесс, а не на каждый вызов: предупреждение,
срабатывающее в штатной ситуации, обучает не читать предупреждения. Тесты, которым нужна чистая история,
очищают это множество сами."""


def _rebuild_failed(reason: str) -> dict:
    """Неудача пересборки: РОВНО одна подсказка на причину в процессе и ответ-словарь."""
    if reason not in _GRAPH_REBUILD_WARNED:
        _GRAPH_REBUILD_WARNED.add(reason)
        print(
            tr(
                "core.taskcmd._rebuild_failed.1",
                "[warn] граф не пересобран ({reason}) — влитие не затронуто, соберите позже: sdd graph ingest",
                reason=reason,
            ),
            file=sys.stderr,
        )
    return {"state": "failed", "why": reason}


def _rebuild_graph() -> dict:
    """Пересборка графа знаний после влития — ПОБОЧНЫЙ шаг пост-merge половины.

    Четыре условия, каждое видно в коде:
    1. ТОЛЬКО при настроенном графе, и спрашивается это МОЛЧАЛИВЫМ предикатом `sdd.graph_configured()`:
       общий ответчик `graph_contour()` печатает сам, а в штатной ситуации «граф не настроен» жаловаться
       нечему — подсказка принадлежит вызову, а не ответчику;
    2. best-effort: исключение не меняет ни код возврата влития (0), ни сделанное до него — влитие не
       становится заложником доступности FalkorDB;
    3. при недоступном графе РОВНО одна подсказка на процесс (дедуп по причине), а не строка на вызов;
    4. время пересборки названо и измеряется.

    Ответ — словарь для поля `graph` в ответе `_finish`: `skipped` (не настроен), `rebuilt` или `failed`
    с причиной. None не возвращается никогда: вызывающий судит по полю, а не по отсутствию ответа."""
    if not sdd.graph_configured():
        return {"state": "skipped", "why": tr("core.taskcmd._rebuild_graph.1", "граф не настроен")}
    try:
        from contextlib import redirect_stdout

        from ..graph.ingest import ingest

        # `ingest` печатает отказ в stdout — это контракт `sdd graph ingest`. Здесь stdout принадлежит вызывающему, и
        # у `sdd integrate` это ровно один JSON-объект: строка отказа, дописанная к нему, сломала бы разбор ответа
        # даже при верных коде возврата и предупреждении. Поэтому пересборка внутри влития говорит в stderr.
        with redirect_stdout(sys.stderr):
            rc = ingest(quiet=True)
    except Exception as exc:
        return _rebuild_failed(sdd.redact_dsn(str(exc))[:200])
    # КОД ВОЗВРАТА — часть ответа, а не формальность: `ingest` отказывает кодом, а не исключением (ветка
    # не default, нет имени проекта, сломанная модель), и без этой проверки шаг докладывал бы «пересобран»
    # там, где граф отказался (напр. «HEAD не на default-ветке»): быстрый отказ выдавался бы за время
    # пересборки, а ответ говорил бы `rebuilt`.
    if rc != 0:
        return _rebuild_failed(tr("core.taskcmd._rebuild_graph.2", "sdd graph ingest вернул код {rc}", rc=rc))
    return {"state": "rebuilt", "rc": rc}


def _drain_trace(svc) -> None:
    """Слив локального следа в координацию — ПОБОЧНАЯ услуга команды, а не её условие.

    Вызов идёт через `getattr`, потому что `svc` здесь утиный: подменённая в тестах служба метода не
    несёт, и прямой `svc.drain_trace_outbox()` превратил бы ОТСУТСТВИЕ побочной услуги в отказ команды —
    AttributeError попал бы в широкий `except` стадии precondition и вышел бы наружу как «координация
    недоступна». Ошибку слива глотаем и здесь: сам `drain_trace_outbox` внутри best-effort, но
    второй рубеж дешевле, чем сеть, решающая судьбу merge. Первичная запись — локальный след.
    """
    drain = getattr(svc, "drain_trace_outbox", None)
    if drain is None:
        return
    try:
        drain()
    except Exception:
        pass


def integrate(branch: str, dry_run: bool = False, no_coord: bool = False) -> dict:
    """`sdd integrate <branch>`: предусловия → merge (конфликт → abort) → validate --fix (subprocess, если merge
    затронул sddcp/) → task done по сверке Lease: → итоговая строка journal → один docs-коммит →
    событие merged (провал публикации → pending-файл + `--emit-only`). Провал — данные со stage и рецептом;
    после успешного merge git не откатывается (ORIG_HEAD у интегратора)."""
    import subprocess

    from . import hooks

    stage = "precondition"
    try:
        hooks.git("rev-parse", "--verify", "--quiet", f"{branch}^{{commit}}", cwd=_rc())
    except Exception as exc:
        return {
            "error": tr(
                "core.taskcmd.integrate.1",
                "ветка '{branch}' не найдена ({exc})",
                branch=branch,
                exc=exc,
            ),
            "stage": stage,
            "branch": branch,
        }
    main_name = hooks.default_branch(cwd=_rc())
    head = hooks.git("rev-parse", "--abbrev-ref", "HEAD", cwd=_rc()).strip()
    if head != main_name and not dry_run:  # --dry-run разрешён с любой ветки: диапазон и «влита ли» считаются от main
        return {
            "error": tr(
                "core.taskcmd.integrate.2",
                "integrate выполняется на {main_name} (сейчас: {head})",
                main_name=main_name,
                head=head,
            ),
            "stage": stage,
            "branch": branch,
        }
    if hooks.git("status", "--porcelain", cwd=_rc()).strip() and not dry_run:
        return {
            "error": tr(
                "core.taskcmd.integrate.3",
                "рабочее дерево не чистое — закоммитьте или уберите изменения",
            ),
            "stage": stage,
            "branch": branch,
        }
    # «влита ли» — против main, не HEAD: с чужого (отставшего) чекаута влитая ветка иначе не распознавалась,
    # а невлитая могла быть признана влитой
    if (
        subprocess.run(
            ["git", "merge-base", "--is-ancestor", branch, main_name], capture_output=True, cwd=_rc()
        ).returncode
        == 0
    ):
        return {
            "error": tr(
                "core.taskcmd.integrate.4",
                "already merged: '{branch}' уже предок {main_name}",
                branch=branch,
                main_name=main_name,
            ),
            "stage": stage,
            "branch": branch,
        }
    # База диапазона — SHA именованного ref после fetch, а не ИМЯ локальной ветки: `main_name` выше остаётся
    # для предусловия и «влита ли» (им нужно имя), а счёт коммитов и целей идёт от remote-ref.
    resolved = resolve_base(branch)
    if "error" in resolved:  # диапазон восстановить нечем — отказ словарём, а не traceback наружу
        return {"error": resolved["error"], "stage": stage, "branch": branch}
    commits, leases = _branch_leases(branch, base=resolved["base"])
    svc = None
    lease_targets: dict[str, str] = {}
    if not no_coord:
        try:
            from ..coord.service import CoordService

            svc = CoordService.from_env()
            lease_targets = svc.targets_for_leases(leases) if leases else {}
        except Exception as exc:
            return {
                "error": tr(
                    "core.taskcmd.integrate.5",
                    "координация недоступна ({value1}) — цели ветки не определить; --no-coord: merge + validate + коммит "
                    "без task done/события",
                    value1=sdd.redact_dsn(exc),
                ),
                "stage": stage,
                "branch": branch,
                "hint": "--no-coord",
            }
    targets = sorted(set(lease_targets.values()))
    skipped = [{"lease": lid, "reason": "no_release"} for lid in leases if lid not in lease_targets]
    # Пометки о базе строятся ОДИН раз и едут ОБОИМИ путями: пишущий путь несёт `base_source` и строку,
    # объясняющую человеку, почему счёт может быть завышен, ровно как `--dry-run`.
    base_warns = [{"kind": "base", "target": branch, "detail": w} for w in resolved["warnings"]]
    base = {
        "branch": branch,
        "commits": commits,
        "leases": leases,
        "targets": targets,
        "skipped": skipped,
        "base_sha": resolved["base"],
        "base_source": resolved["source"],
        **({"base_requested": resolved["requested"]} if resolved["requested"] else {}),
        **({"warnings": base_warns} if base_warns else {}),
    }
    if dry_run:
        checks: dict[str, str] = {}
        completed_targets: set[str] = set()
        if svc is not None:
            try:  # чтение без побочных эффектов
                completed_targets = {c["target"] for c in svc.read_state()["completed"]}
            except Exception:
                pass
            for t in expand_targets(targets, checks_skipped := []):
                v = release_check(*t.replace("task:", "", 1).split("#", 1), ref=branch)
                checks[t] = "ok" if v.get("ok") else f"refused: {v.get('error', '?').split(' — ')[0]}"
            skipped.extend(checks_skipped)  # причины пропуска видны и в предпросмотре, а не только в прогоне
        warnings = _warnings_for(svc, targets, completed_targets) if svc is not None else []
        warnings += base_warns  # тот же список, что уносит пишущий путь через `base`
        warnings += gate_stale_warnings(branch, base=resolved["base"], tip=resolved["tip"], main_name=main_name)
        return {"ok": True, "dry_run": True, **base, "checks": checks, "warnings": warnings}
    # --- merge
    stage = "merge"
    merge_options = ["--no-ff"] if not no_coord and hooks.git("remote", cwd=_rc()).strip() else []
    proc = subprocess.run(
        # A merge parent pair lets --post-merge reconstruct the original range after push.
        ["git", "merge", "--no-edit", *merge_options, branch],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=_rc(),
    )
    if proc.returncode != 0:
        files = [
            f
            for f in hooks.git("diff", "--name-only", "--diff-filter=U", check=False, cwd=_rc()).splitlines()
            if f.strip()
        ]
        subprocess.run(["git", "merge", "--abort"], capture_output=True, cwd=_rc())
        return {
            "error": "conflict",
            "stage": stage,
            "branch": branch,
            "files": files,
            "detail": (proc.stderr or proc.stdout).strip()[:300],
        }
    merge_commit = hooks.git("rev-parse", "HEAD", cwd=_rc()).strip()
    base["merge_commit"] = merge_commit
    payload = {
        "branch": branch,
        "merge_commit": merge_commit,
        "commits": commits,
        "targets": targets,
        "leases": leases,
        "skipped": skipped,
    }
    return _finish(branch, merge_commit, base, payload, svc, no_coord, "ORIG_HEAD..HEAD", main_name=main_name)


def expand_targets(targets: list[str], skipped: list[dict]) -> list[str]:
    """Цели, по которым бот ставит отметки: `task:` — как есть, `spec:<id>` — незакрытые задачи этой спеки.

    Для работы под спековой лизой событие `released(done)` лежит по `spec:<id>`. Без разворачивания такая цель
    ушла бы в `skipped` с причиной «quick spec: sdd approve <id> gate4 руками» — сообщением для quick-спек без
    `tasks.md`, к этому случаю отношения не имеющим, — и бот не отметил бы НИ ОДНОЙ задачи: все отметки
    пришлось бы ставить руками через `--force`.

    Разворачивание законно ТОЛЬКО поверх привязки коммита к задаче (`release_check`, спековый уровень): сама
    по себе спековая цель не означает, что сделаны все задачи. Каждая развёрнутая цель проходит сверку
    отдельно, и неподтверждённая попадёт в `skipped` со своей причиной — иначе одно событие отметило бы всю
    спеку разом. Список незакрытых задач берётся у `sdd.parse_tasks` — тем же ответчиком, которым `validate`
    говорит «в tasks.md есть незакрытые задачи»; второго разбора `tasks.md` здесь нет.
    """
    out: list[str] = []
    for t in targets:
        if t.startswith("task:"):
            out.append(t)
            continue
        if not t.startswith("spec:"):
            skipped.append(
                {
                    "target": t,
                    "reason": tr("core.taskcmd.expand_targets.1", "цель не task:/spec: — отметки не ставятся"),
                }
            )
            continue
        spec_id = t.split(":", 1)[1]
        d = sdd.SPECS_DIR / spec_id
        if not (d / "tasks.md").exists():  # тот самый случай, для которого причина и написана
            skipped.append(
                {
                    "target": t,
                    "reason": tr("core.taskcmd.expand_targets.2", "quick spec: sdd approve <id> gate4 руками"),
                }
            )
            continue
        open_ids = [x["id"] for x in sdd.parse_tasks(d) if not x["done"]]
        if not open_ids:
            skipped.append({"target": t, "reason": tr("core.taskcmd.expand_targets.3", "незакрытых задач нет")})
            continue
        out.extend(f"task:{spec_id}#{i}" for i in open_ids)
    return out


def _marked_in_main(completed: list[dict]) -> list[str]:
    """Цели записей `completed`, уже отмеченные в дереве main, — для суточного прохода сборщика. `task:<spec>#T-NN`
    отмечена, когда у задачи `[x]` в `tasks.md` спеки (`parse_tasks`); `spec:<id>` — когда шапка главного документа
    спеки несёт `status: done`. Факт берётся из дерева main, прошедшего гейты, поэтому условие источника
    `settle_allowed` здесь не нужно.

    Читаются только спеки, названные в записях, и каждая — один раз: работа растёт с числом записей и размером их
    файлов, а не с числом задач проекта, поэтому `load_model()` здесь не зовётся. Спеки нет в дереве (её ветка ещё не
    влита) — цель не отмечена, и запись остаётся. Имя, не похожее на каталог спеки, и прочие виды целей не читаются."""
    marked: set[str] = set()
    tasks_of: dict[str, dict[str, bool]] = {}
    for row in completed:
        target = str(row.get("target") or "")
        kind, _, name = target.partition(":")
        spec_id, _, task_id = name.partition("#")
        if kind not in ("task", "spec") or sdd.parse_spec_id(spec_id) is None:
            continue
        spec_dir = sdd.SPECS_DIR / spec_id
        if kind == "task" and task_id:
            if spec_id not in tasks_of:
                tasks_of[spec_id] = {t["id"]: t["done"] for t in sdd.parse_tasks(spec_dir)}
            if tasks_of[spec_id].get(task_id):
                marked.add(target)
        elif kind == "spec" and not task_id:
            doc = sdd.main_doc(spec_dir)
            if doc.is_file() and sdd.status_of(sdd.read_text(doc)) == "done":
                marked.add(target)
    return sorted(marked)


def _gc_line(out: dict) -> str:
    """Одна строка stderr суточного прохода: прошёл он или пропущен, и в обоих случаях — сколько записей `completed`
    ждут влития и возраст старшей. stdout `integrate` — строго один JSON-объект, поэтому строка идёт в stderr."""
    oldest = out.get("completed_oldest_s")
    tail = tr(
        "core.taskcmd._gc_line.1", "ждут влития записей {value1}, старшая — ", value1=out.get("completed_pending", 0)
    ) + (
        tr("core.taskcmd._gc_line.2", "нет")
        if oldest is None
        else tr("core.taskcmd._gc_line.3", "{oldest} с", oldest=oldest)
    )
    if out.get("ran"):
        return tr(
            "core.taskcmd._gc_line.4",
            "[info] gc: прошёл — событий снято {value1}, записей снято по отметкам {value2}; {tail}",
            value1=out.get("events_deleted", 0),
            value2=out.get("completed_deleted", 0),
            tail=tail,
        )
    return tr(
        "core.taskcmd._gc_line.5",
        "[info] gc: пропущен — суточный проход уже был ({value1}); {tail}",
        value1=out.get("last_run") or "?",
        tail=tail,
    )


def _finish(
    branch: str,
    merge_commit: str,
    base: dict,
    payload: dict,
    svc,
    no_coord: bool,
    diff_range: str,
    who: str = "integrator",
    main_name: str | None = None,
) -> dict:
    """Пост-merge половина `sdd integrate` — **один код** для локального пути (после `git merge`) и для джоба CI
    (`--post-merge <sha>`): validate --fix (subprocess, если diff_range затронул
    sddcp/) → task done по сверке Lease: против release(done) (ref = merge-коммит) → строки журнала → один
    docs-коммит → снятие записей completed отмеченных целей → суточный проход сборщика (поле `gc`) → событие merged
    с ключом merged:<sha>. Идемпотентность второго пути: уже отмеченная
    задача — `already_marked`, а не ошибка; без изменений docs-коммита нет; ответ называет исход словами
    (`nothing`), а не молчит."""
    import contextlib
    import datetime
    import subprocess
    import sys

    from . import hooks

    targets, skipped = base["targets"], base["skipped"]
    main_name = main_name or hooks.default_branch(cwd=_rc())
    head_before = hooks.git(
        "rev-parse", "HEAD", cwd=_rc()
    ).strip()  # merge-коммит (локальный путь) или tip main (повтор джоба)
    # --- validate --fix (merge затронул sddcp/ → subprocess со свежесмерженным кодом)
    stage = "validate"
    code_changed = bool(hooks.git("diff", "--name-only", diff_range, "--", "sddcp/", check=False, cwd=_rc()).strip())
    if code_changed:
        print(
            tr(
                "core.taskcmd._finish.1",
                "[warn] merge затронул sddcp/ — validate --fix выполняется subprocess'ом (merged code executed)",
            ),
            file=sys.stderr,
        )
        vp = subprocess.run(
            [sys.executable, "-m", "sddcp", "validate", "--fix"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=_rc(),
        )
        sys.stderr.write(vp.stdout + vp.stderr)
        rc_validate = vp.returncode
    else:
        from . import validate

        with contextlib.redirect_stdout(sys.stderr):
            rc_validate = validate.run(fix=True)
    if rc_validate != 0:
        return {
            "error": "validate",
            "stage": stage,
            **base,
            "hint": tr(
                "core.taskcmd._finish.2",
                "git reset --hard ORIG_HEAD — откатывает merge и правки --fix (INDEX); либо исправить и sdd task "
                "done руками",
            ),
        }
    # --- task done по сверке, итоговая строка journal
    stage = "task_done"
    marked: list[str] = []
    already: list[str] = []
    # Причины пропусков попадут и в journal, и в общее событие merged.
    project = languages().project
    with using(Languages(project, project)):
        expanded = expand_targets(targets, skipped)
    for t in expanded:
        with using(Languages(project, project)):
            out = mark(t.replace("task:", "", 1), ref=merge_commit)
        if out.get("ok"):
            marked.append(t)
        elif out.get("reason") == "already":  # второй путь по тому же merge: не дефект, а «уже сделано»
            already.append(t)
            skipped.append({"target": t, "reason": "already_marked"})
        elif out.get("reason") == "missing":  # строки задачи в tasks.md нет (переименована/удалена) — не «уже сделано»
            skipped.append({"target": t, "reason": "missing_in_tasks"})
        else:
            skipped.append({"target": t, "reason": out.get("error", "?").split(" — ")[0]})
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    for spec_id in sorted({t.split(":", 1)[1].split("#", 1)[0] for t in marked}):
        mine = ", ".join(t.split("#", 1)[1] for t in marked if t.startswith(f"task:{spec_id}#"))
        journal_append(
            spec_id,
            sdd.journal_record(
                who, "integrate", f"integrate {branch} → {main_name}: {mine} (merge {merge_commit[:7]})", stamp=stamp
            ),
        )
    # Долгий след НЕотмеченного. Причина пропуска живёт в поле ответа и исчезает вместе с терминалом,
    # поэтому неотмеченная задача выглядела бы как «так и было».
    # Строка идёт в журнал ТОЙ спеки, к которой относится цель; цели без спеки (`branch:…`)
    # пропускаются: им некуда писать.
    unmarked: dict[str, list[str]] = {}
    for item in skipped:
        target = str(item.get("target") or "")
        if not target.startswith(("task:", "spec:")):
            continue
        if item.get("reason") == "already_marked":
            continue  # это НЕ пропуск: цель отметил прежний проход того же merge-коммита
        name = target.split(":", 1)[1]
        unmarked.setdefault(name.split("#", 1)[0], []).append(f"{name} — {item.get('reason') or '?'}")
    for spec_id, rows in sorted(unmarked.items()):
        tail = doc_text(
            "core.taskcmd._finish.3",
            "НЕ отмечено при влитии {branch} → {main_name} (merge {value3}): {value4}",
            branch=branch,
            main_name=main_name,
            value3=merge_commit[:7],
            value4="; ".join(sorted(rows)),
        )
        # Идемпотентность второго прохода: `journal_append` дедуплицирует по
        # ТОЧНОМУ тексту строки, а в тексте есть метка времени, поэтому повтор дал бы второй абзац и
        # docs-коммит там, где ответ обязан сказать «уже сделано». Сверяем сигнатуру без метки.
        journal = sdd.SPECS_DIR / spec_id / "journal.md"
        if tail in (sdd.read_text(journal) if journal.exists() else ""):
            continue
        journal_append(spec_id, sdd.journal_record(who, "integrate", tail, stamp=stamp))
    base["marked"] = marked
    # --- один docs-коммит
    stage = "commit"
    hooks.git("add", "-A", cwd=_rc())
    if hooks.git("status", "--porcelain", cwd=_rc()).strip():
        marks = ", ".join(t.split("#", 1)[1] for t in marked)
        outcome = marks or ("no new marks" if targets else "no targets")
        msg = f"integrate: {branch} → {main_name} ({outcome})"
        # маркер только на этот вызов: pre-commit пропустит повторный validate (он уже прогнан выше), но не ingest
        env = {**os.environ, "SDD_PRECOMMIT_SKIP": "integrate"}
        proc = subprocess.run(
            ["git", "commit", "-q", "-m", msg],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=_rc(),
            env=env,
        )
        if proc.returncode != 0:
            pending = _save_pending(payload)
            return {
                "error": "commit",
                "stage": stage,
                **base,
                "pending": pending,
                "detail": (proc.stderr or proc.stdout).strip()[:300],
                "hint": tr(
                    "core.taskcmd._finish.4",
                    "Исправьте ошибку и выполните git commit для отметок и журнала. С remote после успешной отправки выполните sdd integrate --post-merge <SHA> с SHA слияния. Без remote выполните sdd integrate --emit-only {branch}.",
                    branch=branch,
                ),
            }
    docs_commit = hooks.git("rev-parse", "HEAD", cwd=_rc()).strip()
    result = {"ok": True, **base, "commit": docs_commit if docs_commit != head_before else None}
    if not marked and docs_commit == head_before:  # три исхода: «сделано» / «нечего делать» / «не смог»
        result["nothing"] = (
            tr(
                "core.taskcmd._finish.5",
                "уже сделано: {value1} отмечены раньше (merge {value2})",
                value1=", ".join(already),
                value2=merge_commit[:7],
            )
            if already
            else tr("core.taskcmd._finish.6", "целей нет: у коммитов ветки нет Lease: с release(done)")
            if not targets
            else tr("core.taskcmd._finish.7", "ни одна цель не отмечена (см. skipped)")
        )
    if no_coord:
        return {**result, "coord": "skipped", "event": None}
    remotes = hooks.git("remote", cwd=_rc()).splitlines()
    if not _published(docs_commit, remotes):
        return {
            **result,
            "coord": "awaiting_push",
            "event": None,
            "event_error": tr(
                "core.taskcmd.unpublished", "Общая ветка не подтверждает HEAD. Проверьте push и повторите."
            ),
            "retry": f"sdd integrate --post-merge {merge_commit}",
        }
    # сбой координации — поле ошибки шага и строка [warn]; прочее — ошибка программы: pending merged, [ERROR] и проброс.
    # Сделанное выше (docs-коммит, [x], journal) не откатывается
    from ..coord.store import coordination_errors

    coord_errors = coordination_errors()
    # --- резерв slug:<id> спек, попавших в main: при серверном влитии локальные хуки
    # не срабатывают, поэтому снимает пост-merge половина тем же отбором; сбой не отменяет сделанного выше
    try:
        result["slug_released"] = hooks.release_merged_slug_leases(svc)
    except coord_errors as exc:
        result["slug_release_error"] = sdd.redact_dsn(exc)
        print(
            tr(
                "core.taskcmd._finish.8",
                "[warn] slug-lease не сняты ({slug_release_error}) — снимет следующий пост-merge или TTL",
                slug_release_error=result["slug_release_error"],
            ),
            file=sys.stderr,
        )
    except Exception as exc:
        _post_merge_internal_error(
            exc,
            payload,
            branch,
            tr(
                "core.taskcmd._finish.9",
                "settle_completed и событие merged не вызывались. Резерв slug снимается при интеграции или по TTL.",
            ),
        )
        raise
    # --- снятие completed отмеченных целей: факт — [x] в main; тот же SHA, что у
    # merged (свой префикс: один ключ двумя операциями контракт запрещает); повтор по тому же merge — сохранённый ответ
    # On a retry after push, the marks were committed by the first pass.
    confirmed = marked + already if remotes else marked
    if confirmed:
        try:
            settled = svc.settle_completed(confirmed, idempotency_key=f"settle:merged:{merge_commit}")
            result["settled"] = list(settled.get("cleared", [])) if isinstance(settled, dict) else []
        except coord_errors as exc:
            print(
                tr(
                    "core.taskcmd._finish.10",
                    "[warn] completed не снят ({value1}). При наличии remote после отправки повторите sdd integrate --post-merge <SHA> с SHA слияния.",
                    value1=sdd.redact_dsn(exc),
                ),
                file=sys.stderr,
            )
            result["settled"] = None
        except Exception as exc:
            _post_merge_internal_error(
                exc,
                payload,
                branch,
                tr(
                    "core.taskcmd._finish.11",
                    "событие merged не вызывалось.",
                ),
            )
            raise
    # --- суточный проход сборщика: после снятия записей этого влития и до события merged. Записи читаются и
    # сверяются с main ДО транзакции сборщика, отмеченные снимаются внутри неё — под тем же замком и с той же меткой.
    # Ошибки — как у соседних шагов: сбой координации даёт поле `gc` с причиной и строку [warn], rc прежний; ошибка
    # программы — pending merged, [ERROR] и проброс.
    try:
        state = svc.read_state()
        gc_out = svc.gc(daily=True, settle_targets=_marked_in_main(state.get("completed") or []))
        result["gc"] = gc_out
        print(_gc_line(gc_out), file=sys.stderr)
    except coord_errors as exc:
        result["gc"] = {"error": sdd.redact_dsn(exc)}
        print(
            tr(
                "core.taskcmd._finish.12",
                "[warn] gc: суточный проход не выполнен ({error}) — метки нет, следующий integrate попробует снова",
                error=result["gc"]["error"],
            ),
            file=sys.stderr,
        )
    except Exception as exc:
        _post_merge_internal_error(
            exc,
            payload,
            branch,
            tr("core.taskcmd._finish.13", "суточный проход сборщика и событие merged не вызывались"),
        )
        raise
    # --- слив следа: место выбрано тем же критерием «уже пишет В КООРДИНАЦИЮ», что и claim/release. Здесь,
    # а не в предусловии `integrate`, потому что `--dry-run` возвращается раньше `_finish` и публиковать не
    # вправе, а `--no-coord` вышел выше этой строки. Конфликт merge тоже сюда не доходит.
    _drain_trace(svc)
    # --- пересборка графа: побочный шаг границы, как `validate --fix` и отметки выше.
    # Место выбрано тем же критерием: пост-merge половина уже имеет право на побочные действия, а до
    # неё граф пересобирать нечего — файлы спеки попадают в main именно здесь.
    result["graph"] = _rebuild_graph()
    # --- событие merged
    try:
        ev = svc.emit("merged", f"branch:{branch}", payload, idempotency_key=f"merged:{merge_commit}")
        return {**result, "event": {"cursor": ev.get("cursor")}}
    except coord_errors as exc:
        pending = _save_pending({**payload, "_published_head": docs_commit} if remotes else payload)
        return {
            **result,
            "event": None,
            "event_error": sdd.redact_dsn(exc),
            "pending": pending,
            "retry": f"sdd integrate --emit-only {branch}",
        }
    except Exception as exc:
        _post_merge_internal_error(exc, payload, branch, "")
        raise


def _post_merge_internal_error(exc: BaseException, payload: dict, branch: str, skipped: str) -> None:
    """Ошибка программы в пост-merge — не сбой координации: до проброса сохраняется
    pending события merged (`--emit-only` повторит его) и печатается одна строка [ERROR] с тем, что дальше не сделано.
    Ошибка записи pending исходную не маскирует — вторая строка [warn], исключение пробрасывает вызывающий."""
    pending = _save_pending(payload)
    print(
        tr(
            "core.taskcmd._post_merge_internal_error.1",
            "[ERROR] пост-merge: внутренняя ошибка ({value1}: {value2}), не сбой координации. С remote после успешной отправки выполните sdd integrate --post-merge <SHA> с SHA слияния. Без remote выполните sdd integrate --emit-only {branch}.",
            value1=type(exc).__name__,
            value2=sdd.redact_dsn(exc),
            branch=branch,
        )
        + (f" {skipped}" if skipped else ""),
        file=sys.stderr,
    )
    if pending is None:
        print(
            tr(
                "core.taskcmd._post_merge_internal_error.2",
                "[warn] pending события merged не записан (.sdd/pending-merged-<sha>.json) — исходная ошибка выше",
            ),
            file=sys.stderr,
        )


def _would_mark(target: str, ref: str) -> dict:
    """Ответ настоящего `mark(target, ref)` без записи — для `post_merge --dry-run`: `{"would": True}` или `{"reason": …}`
    с тем же словом, что `_finish` кладёт в `skipped` (`already_marked`, `missing_in_tasks`, отказ сверки)."""
    spec_id, task_id = target.replace("task:", "", 1).split("#", 1)
    path = sdd.SPECS_DIR / spec_id / "tasks.md"
    if not path.exists():
        return {
            "reason": tr(
                "core.taskcmd._would_mark.1", "{spec_id}: tasks.md отсутствует (quick-спека?)", spec_id=spec_id
            )
        }
    text = sdd.norm(sdd.read_text(path))
    if re.search(rf"^\s*- \[x\]\s+{re.escape(task_id)}\s", text, re.M):
        return {"reason": "already_marked"}
    if not re.search(rf"^\s*- \[ \]\s+{re.escape(task_id)}\s", text, re.M):
        return {"reason": "missing_in_tasks"}
    verdict = release_check(spec_id, task_id, ref)
    if "error" in verdict:
        return {"reason": verdict["error"].split(" — ")[0]}
    # Уровень доходит и до предпросмотра: интегратор видит ДО merge, что задача закрыта спековой лизой,
    # а не лизой задачи — иначе `--dry-run` и настоящий прогон говорят разное об одном и том же.
    return {"would": True, **({"level": verdict["level"], "verdict": verdict["verdict"]} if "level" in verdict else {})}


MERGE_SUBJECT_RE = re.compile(r"Merge branch '([^']+)'")


def post_merge(merge_commit: str, branch: str | None = None, no_coord: bool = False, dry_run: bool = False) -> dict:
    """`sdd integrate --post-merge <sha>`: пост-merge половина по уже сделанному merge — путь джоба CI после кнопки
    Merge. Ветка и её коммиты — от **второго** родителя merge-коммита
    (`<p1>..<p2>`: то, что пришло веткой и чего не было в main); первый родитель — прежний main. Не merge-коммит
    (ff/squash) — отказ `not_merge` (их запрещает настройка проекта, это вторая линия). Чекаут обязан стоять на
    merge-коммите: docs-коммит ложится поверх него."""
    import subprocess

    from . import hooks

    stage = "precondition"
    try:
        sha = hooks.git("rev-parse", "--verify", "--quiet", f"{merge_commit}^{{commit}}", cwd=_rc()).strip()
    except Exception as exc:
        return {
            "error": tr(
                "core.taskcmd.post_merge.1",
                "коммит '{merge_commit}' не найден ({exc})",
                merge_commit=merge_commit,
                exc=exc,
            ),
            "stage": stage,
        }
    parents = hooks.git("log", "-1", "--format=%P", sha, cwd=_rc()).split()
    if len(parents) < 2:
        return {
            "error": tr(
                "core.taskcmd.post_merge.2",
                "не merge-коммит: у {value1} один родитель — нужен merge-коммит (настройки проекта: merge_method=merge, "
                "squash_option=never)",
                value1=sha[:7],
            ),
            "stage": stage,
            "not_merge": True,
            "merge_commit": sha,
        }
    head = hooks.git("rev-parse", "HEAD", cwd=_rc()).strip()
    # чекаут — на merge-коммите или на его потомке: повтор джоба по тому же merge видит main с docs-коммитом первого
    # прохода (задача уже [x]) и обязан ответить «уже сделано», а не отметить второй раз
    if (
        subprocess.run(["git", "merge-base", "--is-ancestor", sha, head], capture_output=True, cwd=_rc()).returncode
        != 0
    ):
        return {
            "error": tr(
                "core.taskcmd.post_merge.3",
                "--post-merge выполняется на merge-коммите или его потомке: HEAD {value1} не содержит {value2} (git "
                "checkout {value3} или tip main после него)",
                value1=head[:7],
                value2=sha[:7],
                value3=sha[:7],
            ),
            "stage": stage,
            "merge_commit": sha,
        }
    if not dry_run and hooks.git("status", "--porcelain", cwd=_rc()).strip():  # --dry-run не пишет — как у integrate
        return {
            "error": tr(
                "core.taskcmd.post_merge.4",
                "рабочее дерево не чистое — закоммитьте или уберите изменения",
            ),
            "stage": stage,
            "merge_commit": sha,
        }
    p1, p2 = parents[0], parents[1]
    if branch is None:
        m = MERGE_SUBJECT_RE.search(hooks.git("log", "-1", "--format=%s", sha, cwd=_rc()))
        branch = m.group(1) if m else f"merge:{sha[:7]}"
    commits, leases = _branch_leases(branch, rng=f"{p1}..{p2}")  # второй родитель — ветка
    svc = None
    lease_targets: dict[str, str] = {}
    if not no_coord:
        try:
            from ..coord.service import CoordService

            svc = CoordService.from_env()
            lease_targets = svc.targets_for_leases(leases) if leases else {}
        except Exception as exc:
            return {
                "error": tr(
                    "core.taskcmd.post_merge.5",
                    "координация недоступна ({value1}) — цели merge не определить",
                    value1=sdd.redact_dsn(exc),
                ),
                "stage": stage,
                "branch": branch,
                "merge_commit": sha,
            }
    targets = sorted(set(lease_targets.values()))
    skipped = [{"lease": lid, "reason": "no_release"} for lid in leases if lid not in lease_targets]
    base = {
        "branch": branch,
        "commits": commits,
        "leases": leases,
        "targets": targets,
        "skipped": skipped,
        "merge_commit": sha,
        "post_merge": True,
    }
    payload = {
        "branch": branch,
        "merge_commit": sha,
        "commits": commits,
        "targets": targets,
        "leases": leases,
        "skipped": skipped,
    }
    if dry_run:  # ни validate --fix, ни mark, ни journal, ни коммита, ни settle, ни события
        would: list[str] = []
        # Уровень подтверждения доходит и до предпросмотра: единственный путь через `_would_mark` — этот,
        # поэтому уровень собирается здесь и назван в ответе (`integrate --dry-run` зовёт `release_check` напрямую).
        would_level: dict[str, str] = {}
        for t in expand_targets(targets, skipped):
            v = _would_mark(t, sha)
            if v.get("would"):
                would.append(t)
                if v.get("level"):
                    would_level[t] = v["level"]
            else:
                skipped.append({"target": t, "reason": v["reason"]})
        warnings: list = []
        if svc is not None:
            try:  # чтение без побочных эффектов
                done_targets = {c["target"] for c in svc.read_state()["completed"]}
                warnings = _warnings_for(svc, targets, done_targets)
            except Exception:
                warnings = []
        slug: dict = {}
        if svc is not None:  # тот же отбор, что у настоящего прохода, без release
            try:
                slug = {"would_release_slug": hooks.release_merged_slug_leases(svc, dry_run=True)}
            except Exception as exc:
                slug = {"would_release_slug": None, "slug_release_error": sdd.redact_dsn(exc)}
        return {
            "ok": True,
            "dry_run": True,
            **base,
            "would_mark": would,
            "would_level": would_level,
            "warnings": warnings,
            **slug,
            **({"coord": "skipped"} if no_coord else {}),
        }
    proc = subprocess.run(["git", "diff", "--quiet", p1, sha, "--", "sddcp/"], capture_output=True, cwd=_rc())
    # автор строки журнала — тот, кто сделал шаг: джоб CI (ci/<pipeline>), не «integrator»
    who = f"ci/{os.environ['CI_PIPELINE_ID']}" if os.environ.get("CI_PIPELINE_ID") else "post-merge"
    return _finish(
        branch, sha, base, payload, svc, no_coord, f"{p1}..{sha}" if proc.returncode else f"{sha}..{sha}", who=who
    )


def run_integrate(args) -> int:
    import json
    import sys

    sdd.setup_stdout()
    bad = incompatible_flags("integrate", args)
    if bad:  # rc 2 и у not_merge — различаются полем incompatible
        print(
            json.dumps(
                {
                    "error": tr(
                        "core.taskcmd.run_integrate.1",
                        "флаги несовместимы: {value1}",
                        value1="; ".join(bad),
                    ),
                    "incompatible": bad,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 2
    if getattr(args, "post_merge", None):
        out = post_merge(args.post_merge, getattr(args, "branch", None), args.no_coord, args.dry_run)
    elif not getattr(args, "branch", None):
        out = {
            "error": tr(
                "core.taskcmd.run_integrate.2",
                "нужна ветка: sdd integrate <branch> — или sdd integrate --post-merge <sha> после merge в GitLab",
            )
        }
    else:
        out = emit_only(args.branch) if args.emit_only else integrate(args.branch, args.dry_run, args.no_coord)
    print(json.dumps(out, ensure_ascii=False, indent=2))  # stdout — строго один JSON-объект
    # Пометки — в stderr, той же строкой, что у остальных команд: JSON на stdout остаётся единственным
    # объектом. `warnings[]` идёт в stderr на всех путях, включая --dry-run, а не только в JSON.
    for w in out.get("warnings", []):
        print(f"[warn] {w['kind']}: {w['target']} — {w['detail']}", file=sys.stderr)
    if "error" in out:
        return 2 if out.get("not_merge") else 1  # 2 — вход не merge-коммит
    if out.get("ok") and out.get("event") is None and not out.get("dry_run") and out.get("coord") != "skipped":
        print(
            tr(
                "core.taskcmd.run_integrate.3",
                "[warn] событие merged не опубликовано: {value1} — повторите: {value2}",
                value1=out.get("event_error"),
                value2=out.get("retry"),
            ),
            file=sys.stderr,
        )
        return 3  # успех без сигнала — retry-код
    return 0
