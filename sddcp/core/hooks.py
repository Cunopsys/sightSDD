"""`sdd hook pre-commit | commit-msg <file> | post-commit | post-merge | commit-range <base>` — git-хуки и CI-проверка.

- pre-commit: судит содержимое коммита — индекс, который git дал хуку, а не рабочее дерево. `sdd validate` судит
  население коммита — staged-пути индекса (`commit_population`); коммит, меняющий правила, и коммит в состоянии, где
  населению верить нельзя (`FULL_VALIDATE_TRIGGERS`: идущее слияние, граница истории не в форме), судятся полным
  validate. Затем целостность графовых ссылок (`sdd graph ingest --dry-run`) и сверка шаблона. Вопрос о коммите, на
  который git не ответил, — отказ со своей причиной (`pre_commit`).
- commit-msg: коммит кода обязан ссылаться на спеку трейлером `spec: <type>-<slug>`. Исключения:
  документация процесса (`[hooks] doc_prefixes` проекта; без ключа — только SDD/), корневые конфиги, осознанный опт-аут
  `spec: none`, префиксы из `sdd.toml [hooks].exempt_prefixes` (в сгенерированном проекте — вендоренный `sddcp/`; в
  репозитории платформы это код) и освобождение по факту (`exempt_reason`): revert со строкой `This reverts commit <sha>`
  и изменением, обратным названному (patch-id), merge во время merge без своих файлов (MERGE_HEAD, `merge_own_files`),
  `fixup!`/`squash!` до rebase.
- commit-range <base>: то же для всех коммитов диапазона (CI, MR) правилами `[hooks]` БАЗЫ (правка sdd.toml в MR свой код
  не освобождает); тема `Merge`, `fixup!`, `squash!` здесь не освобождает; merge-коммиты диапазона со своими файлами
  (`merge_own_files`) проверяются как кодовые; revert, переписанный rebase, освобождает копия названного коммита в диапазоне;
  при `[hooks] require_lease = true` дополнительно требует трейлер `Lease: <uuid>` в коммитах с кодом.
- «Код» (единственное определение для обеих проверок): коммит, среди файлов которого есть хотя бы один путь,
  НЕ покрытый `exempt_prefixes()` (`doc_prefixes()` + `[hooks].exempt_prefixes`) и не корневой
  конфиг из allowlist — см. `is_docs_or_config`. Коммит только из таких путей — docs-only: ни `spec:`, ни `Lease:`
  не требуются. `tests/` и `githooks/` — код: то же определение читает
  `taskcmd.last_code_commit` для свежести прогона, и коммит только в тесты с трейлерами — кодовый коммит спеки;
  иначе такой коммит был бы docs-only и невидим для свежести: у спеки не было бы кодового коммита.
- post-commit: коммит/merge на default-ветке снимает slug-lease спек, попавших в main (best-effort);
  journal.md хук НЕ пишет — строки коммитов дописывает интегратор (`sdd task done` / `approve gate4`).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING

from ..i18n import doc_text, tr
from . import common as sdd
from . import prereq, tracelog

if TYPE_CHECKING:
    from .validate import Population


class Refusal(str):
    """Причина отказа, несущая машинно-читаемое ПРАВИЛО для следа.

    Наследник `str` намеренно: причину читают многие существующие места (`if problem:`,
    `print(f"commit-msg: {problem}")`, `bad.append(f"{sha}: {problem}")`, вызовы в тестах),
    и смена типа на кортеж или dataclass заставила бы править их все —
    правка, которая к следу отношения не имеет, зато ломает то, что работает.

    Слаг живёт РЯДОМ с текстом, в самой точке отказа, а не в таблице соответствий «текст → правило»:
    таблица — второй источник истины, и она разойдётся с текстами при первой же правке формулировки.
    """

    rule: str

    def __new__(cls, rule: str, text: str):
        obj = super().__new__(cls, text)
        obj.rule = rule
        return obj


def rule_of(problem) -> str:
    """Правило у причины отказа; причина без слага даёт `unknown`, а не падение — след не вправе
    ломать отказ, который он описывает."""
    return getattr(problem, "rule", "") or tracelog.UNKNOWN


def trace_refusal(command: str, rule: str) -> None:
    """Запись отказа в локальный след. Обёртка одна на все точки отказа хука: `sha` берётся здесь
    (у хука он уже под рукой — лишний `git rev-parse` на каждый отказ удорожал бы его), а `holder`
    резолвит сам писатель у единственного ответчика."""
    try:
        sha = git("rev-parse", "HEAD", check=False).strip() or None
    except GIT_NO_ANSWER:
        # git, не ответивший и на этот вопрос, отказа не отменяет: след пишется с заглушкой, а не теряется; None отдал
        # бы вопрос писателю следа, и на том же зависании его собственный вопрос потерял бы строку молча
        sha = tracelog.UNKNOWN
    tracelog.write("refusal", command, rule, sha=sha)
    # Публикация события отсюда НЕ делается: она синхронна, а на недоступной координации может
    # ждать секунды — отказ хука стал бы медленным ровно тогда, когда координация лежит; отказ обязан
    # быть дешёвым, поэтому в точке отказа пишется только локальный след.


SPEC_REF_RE = re.compile(r"^spec:\s*([a-z0-9][a-z0-9-]*)\s*$", re.IGNORECASE | re.MULTILINE)
LEASE_RE = re.compile(r"^lease:\s*([0-9a-f-]{36})\s*$", re.IGNORECASE | re.MULTILINE)
PREV_LEASE_RE = re.compile(r"^prev_lease_id:\s*([0-9a-f-]{36})\s*$", re.IGNORECASE | re.MULTILINE)
"""Трейлер «работа шла под ЭТОЙ, уже истёкшей лизой».

Отдельное имя, а не второй `Lease:`: сверка отметок обязана различать «лиза, закрытая `release(done)`» и
«её предшественник», иначе цепочка не проверяется, а подразумевается. Принимается такой трейлер ТОЛЬКО
когда цепочка подтверждена координацией (`CoordService.lease_chain`), поэтому дыры он не открывает: коммит
под мёртвой лизой не проходит `commit-msg` вовсе, значит `prev` покрывает ровно ту работу,
которая делалась, пока лиза жила."""
# освобождение от трейлеров: префиксы — только в теме (`\A` без MULTILINE: иначе строка
# тела «Merge notes…» освобождала кодовый коммит), `spec: none` — отдельной строкой в любом месте сообщения
EXEMPT_SUBJECT_RE = re.compile(r"\A(Merge |Revert |fixup!|squash!)", re.IGNORECASE)
# в хуках тема — только заявка, решает факт: тему пишет автор коммита
REVERT_SUBJECT_RE = re.compile(r"\ARevert ", re.IGNORECASE)
LOCAL_SUBJECT_RE = re.compile(r"\A(fixup!|squash!)", re.IGNORECASE)
REVERTS_LINE_RE = re.compile(r"^This reverts commit ([0-9a-f]{7,40})\b", re.MULTILINE)
SPEC_NONE_RE = re.compile(r"^spec:\s*none\s*$", re.IGNORECASE | re.MULTILINE)
ROOT_CONFIG_SUFFIXES = (".md", ".toml", ".yml", ".yaml", ".json", ".txt")
ROOT_CONFIG_NAMES = ("CODEOWNERS", "LICENSE", ".gitattributes", ".gitignore")


class GitMissing(RuntimeError):
    pass


class GitError(RuntimeError):
    """git завершился с ошибкой — проверка обязана падать, а не считать диапазон пустым (fail-closed)."""


GIT_ENV = {"LC_ALL": "C", "LANG": "C"}  # сообщения git стабильно английские: их читает _no_history


def git(*args: str, check: bool = True, cwd: str | None = None, errors: str = "replace") -> str:
    """`cwd` — корень репозитория для команд с относительными pathspec (cwd — часть контракта вызова).
    Локаль подпроцесса зафиксирована (`GIT_ENV`): `taskcmd._no_history` отличает «нет истории» от поломки
    по тексту ошибки git, и на локализованном git классификация перевернулась бы — детерминированный вход
    дешевле умного разбора."""
    # `errors` — байты вывода не в UTF-8: по умолчанию заменяются; `surrogateescape` сохраняет их, когда имя из вывода
    # сравнивают с именем, прочитанным тем же способом
    if shutil.which("git") is None:
        raise GitMissing(
            tr(
                "core.hooks.git.1",
                "git не найден в PATH (в CI-образе python:*-slim git нет — см. .with-git в .gitlab-ci.yml)",
            )
        )
    proc = subprocess.run(
        ["git", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors=errors,
        timeout=60,
        check=False,
        cwd=cwd,
        env={**os.environ, **GIT_ENV},
    )
    if check and proc.returncode != 0:
        raise GitError(
            tr(
                "core.hooks.git.2",
                "git {value1}… завершился с кодом {returncode}: {value3}",
                value1=" ".join(args[:3]),
                returncode=proc.returncode,
                value3=proc.stderr.strip()[:300],
            )
        )
    return proc.stdout


def default_branch(cwd: str | None = None) -> str:
    """Имя default-ветки: `origin/HEAD` → локальные `main`/`master` → `main`."""
    ref = git("symbolic-ref", "--quiet", "refs/remotes/origin/HEAD", check=False, cwd=cwd).strip()
    if ref:
        return ref.removeprefix("refs/remotes/origin/")
    local = {
        ln.strip().lstrip("* ").strip()
        for ln in git("branch", "--list", "main", "master", check=False, cwd=cwd).splitlines()
        if ln.strip()
    }
    return "main" if "main" in local or "master" not in local else "master"


REMOTE_ORDER = ("origin", "gitlab")  # тот же порядок предпочтения, что у платформенной сверки


def remote_default_ref(cwd: str | None = None) -> str | None:
    """Именованный ref default-ветки у remote: `refs/remotes/<remote>/<default>` или None.

    Зачем отдельный ответчик, если есть `default_branch`: тот отдаёт ИМЯ ветки (`main`), и вызывающий
    почти неизбежно берёт локальную `main`, которая в агентском чекауте отстаёт. Диапазон, посчитанный
    от неё, врёт: `integrate --dry-run` показывал бы лишние коммиты.
    `FETCH_HEAD` тоже не годится: он общий на репозиторий и его перезаписывает любой параллельный
    fetch — два воркера прочитали бы чужую базу.

    Порядок remote'ов фиксирован (`origin`, затем `gitlab`, затем остальные по имени), чтобы ответ не
    зависел от порядка выдачи `for-each-ref`."""
    default = default_branch(cwd=cwd)
    refs = [
        r.strip()
        for r in git("for-each-ref", "--format=%(refname)", f"refs/remotes/*/{default}", check=False, cwd=cwd).split()
        if r.strip()
    ]
    if not refs:
        return None

    def rank(ref: str) -> tuple[int, str]:
        remote = ref.removeprefix("refs/remotes/").removesuffix("/" + default)
        return (REMOTE_ORDER.index(remote) if remote in REMOTE_ORDER else len(REMOTE_ORDER), remote)

    return sorted(refs, key=rank)[0]


def fetch_default(cwd: str | None = None) -> bool:
    """Обновить ссылки remote'ов. Отдельный шаг, а не часть `remote_default_ref`: сеть в резолвере —
    скрытый побочный эффект, который нельзя ни отключить, ни подменить в тесте. Неуспех не считается
    ошибкой вызывающего (сеть могла отсутствовать) — база тогда берётся по тем ссылкам, что есть."""
    return subprocess.run(["git", "fetch", "--quiet"], capture_output=True, timeout=300, cwd=cwd).returncode == 0


def remote_base_sha(cwd: str | None = None) -> str:
    """SHA именованного ref `<remote>/<default>` — база диапазона. Пусто, если ссылки нет
    (свежий клон без remote'ов): вызывающий обязан различить «базы нет» и «база устарела»."""
    ref = remote_default_ref(cwd=cwd)
    if not ref:
        return ""
    return git("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", check=False, cwd=cwd).strip()


def ensure_range(base: str, head: str = "HEAD") -> None:
    """База существует и является предком head; иначе GitError (shallow-клон, неверный ref, обратный диапазон)."""
    if subprocess.run(["git", "cat-file", "-e", f"{base}^{{commit}}"], capture_output=True, timeout=60).returncode != 0:
        raise GitError(
            tr(
                "core.hooks.ensure_range.1",
                "база '{base}' не найдена в репозитории (shallow-клон? GIT_DEPTH? неверный ref?)",
                base=base,
            )
        )
    if (
        subprocess.run(["git", "merge-base", "--is-ancestor", base, head], capture_output=True, timeout=60).returncode
        != 0
    ):
        raise GitError(
            tr(
                "core.hooks.ensure_range.2",
                "база '{base}' не является предком '{head}' — диапазон некорректен (force-push? обратный диапазон?)",
                base=base,
                head=head,
            )
        )


def range_base(base: str, head: str = "HEAD", cwd: str | None = None) -> tuple[str, str | None]:
    """База диапазона, когда default-ветка ушла вперёд.

    `cwd` — репозиторий, в котором спрашиваем (`None`: git поднимается от каталога процесса). Параметр нужен, потому что `taskcmd`
    держит дисциплину `cwd` и зовёт git с `cwd=_rc()` везде, и без этого параметра новый вызов
    стал бы там единственным путём без `cwd`. Соседний `ensure_range` `cwd` не принимает.

    Отдаёт `(фактическая база, запрошенная или None)`. База ВОЗВРАЩАЕТСЯ, а не чинится внутри
    `ensure_range`, потому что вызывающим она нужна не только для сверки предка: `gates.check` печатает её
    в вердикте, `gates.emit` по этому диапазону публикует события, `worker` той же величиной заполняет
    `base_sha` заявки. Подмена внутри проверки не дошла бы ни до печати, ни до строки заявки, и «база,
    против которой шли проверки», разошлась бы с записанной.

    Подмена НЕ молчит: вторым элементом возвращается запрошенная база, и вызывающий обязан её назвать.
    Иначе force-push (переписанная история) стал бы неотличим от «ветка ушла вперёд» — один тихий отказ
    сменился бы другим тихим успехом.

    Отказ сохраняется там, где диапазон нечем восстановить: нет объекта базы, нет общего предка
    (несвязанные истории), голова — предок базы (обратный диапазон)."""
    if (
        subprocess.run(
            ["git", "cat-file", "-e", f"{base}^{{commit}}"], capture_output=True, timeout=60, cwd=cwd
        ).returncode
        != 0
    ):
        raise GitError(
            tr(
                "core.hooks.range_base.1",
                "база '{base}' не найдена в репозитории (shallow-клон? GIT_DEPTH? неверный ref?)",
                base=base,
            )
        )
    if (
        subprocess.run(
            ["git", "merge-base", "--is-ancestor", base, head], capture_output=True, timeout=60, cwd=cwd
        ).returncode
        == 0
    ):
        return base, None  # обычный случай: база уже предок головы, подменять нечего
    if (
        subprocess.run(
            ["git", "merge-base", "--is-ancestor", head, base], capture_output=True, timeout=60, cwd=cwd
        ).returncode
        == 0
    ):
        raise GitError(
            tr(
                "core.hooks.range_base.2",
                "обратный диапазон: '{head}' — предок базы '{base}'; проверять нечего (перепутаны местами база и голова?)",
                head=head,
                base=base,
            )
        )
    common = git("merge-base", base, head, check=False, cwd=cwd).strip()
    if not common:
        raise GitError(
            tr(
                "core.hooks.range_base.3",
                "у '{base}' и '{head}' нет общего предка — диапазон восстановить нечем (несвязанные истории? "
                "shallow-клон?)",
                base=base,
                head=head,
            )
        )
    return common, base


def _prefix_list(value) -> list[str]:
    if isinstance(value, str):  # минимальный TOML-парсер отдаёт список строкой
        value = [x.strip().strip("\"'") for x in sdd.list_tokens(value)]
    return [str(x).strip() for x in (value or []) if str(x).strip()]


def _hooks_section(cfg: dict | None) -> dict:
    """`[hooks]` переданной конфигурации (`config_at` базы диапазона) или sdd.toml рабочего дерева, если `cfg` не передан."""
    return (sdd.config() if cfg is None else cfg).get("hooks", {}) or {}


def doc_prefixes(cfg: dict | None = None) -> tuple[str, ...]:
    """Каталоги документов процесса проекта: освобождены от `spec:`/`Lease:` и не код для свежести прогона.
    Источник — `[hooks] doc_prefixes` из sdd.toml проекта; ключа нет — только SDD-корень
    (в плоской раскладке — пусто). Платформа держит `docs/` явным ключом; у продукта `docs/` бывает кодом (векторы формата
    импортированного проекта), поэтому решает проект. Префикс без `/` нормализуется: иначе `docs` освободил бы и `docs-foo/`."""
    raw = _hooks_section(cfg).get("doc_prefixes")
    if raw is None:
        return tuple(p for p in (sdd.sdd_prefix(),) if p)
    return tuple(p if p.endswith("/") else p + "/" for p in _prefix_list(raw))


def exempt_prefixes(cfg: dict | None = None) -> tuple[str, ...]:
    extra = _prefix_list(_hooks_section(cfg).get("exempt_prefixes", []))
    return doc_prefixes(cfg) + tuple(extra)


def is_docs_or_config(path: str, prefixes: tuple[str, ...]) -> bool:
    """Путь не требует spec: — документация процесса, exempt-префиксы или корневой конфиг по allowlist."""
    if path.startswith(prefixes):
        return True
    if "/" not in path:  # корень: только allowlist конфигов; всё остальное (main.py, Makefile, Dockerfile) — код
        return path in ROOT_CONFIG_NAMES or path.lower().endswith(ROOT_CONFIG_SUFFIXES)
    return False


def require_lease(cfg: dict | None = None) -> bool:
    v = _hooks_section(cfg).get("require_lease", False)
    return str(v).lower() in ("1", "true", "yes")


INTEGRATOR_ONLY = ("specs/*/tasks.md", "specs/*/journal.md", "specs/INDEX.md", "adr/INDEX.md", "approvals/*")


def outside_integrator_files(files: list[str]) -> str | None:
    """Первый staged-файл, который `sdd integrate` в свой docs-коммит не пишет (иначе None).
    Узкий список: маркер пропуска validate не должен работать для произвольных docs-коммитов."""
    import fnmatch

    prefix = sdd.sdd_prefix()  # `SDD/` или `` (раскладка в корне репозитория)
    for f in files:
        if prefix and not f.startswith(prefix):
            return f
        rel = f[len(prefix) :] if prefix else f
        if not any(fnmatch.fnmatch(rel, pat) for pat in INTEGRATOR_ONLY):
            return f
    return None


def index_in_branch_commit_warnings(staged: list[str]) -> list[str]:
    """В режиме mr индекс — производный файл main, его пишет пост-merge. Индекс в коммите ветки
    сервер GitLab сольёт без `merge=ours`, и после влития соседнего MR будет конфликт. Предупреждение, не отказ:
    у docs-коммита интегратора (маркер `SDD_PRECOMMIT_SKIP=integrate`), соло-режима и разрешения конфликта законные пути."""
    if sdd.gates_mode() != "mr" or os.environ.get("SDD_PRECOMMIT_SKIP") == "integrate":
        return []
    indexes = {sdd.rel_to_repo(p) for p in (sdd.specs_index(), sdd.adr_index())}
    return [
        tr(
            "core.hooks.index_in_branch_commit_warnings.1",
            "INDEX.md в коммите ветки: {f} — сервер сольёт его без merge=ours, и после влития соседнего MR будет "
            "конфликт; git restore --staged {f} && git checkout -- {f}",
            f=f,
        )
        for f in staged
        if f in indexes
    ]


# Статус строки `git diff --name-status` — одна буква. Иной токен на месте статуса — вывод не той формы, и судить
# по нему нельзя.
STAGED_STATUSES = frozenset("ACDMRTUX")

# Причины отказа pre-commit, когда вопрос о коммите остался без ответа: имя — правило следа отказа. Судить коммит
# наугад нельзя: «не узнали» не становится ни пустым коммитом, ни суждением по диску. Причины чтения самого индекса
# (`index-content-unread`, `index-case-collision`, `index-link-outside`) называет `common.IndexReadError`.
INDEX_LIST_UNREAD = "index-list-unread"  # git не ответил на staged-список
INDEX_LIST_FORM = "index-list-form"  # staged-список не из пар «статус, путь»
GIT_ROOT_UNKNOWN = "git-root-unknown"  # корень git не выведен
SDD_ROOT_OUTSIDE = "sdd-root-outside"  # SDD-корень вне репозитория коммита
MERGE_UNKNOWN = "merge-unknown"  # git не ответил, идёт ли слияние

# Вопрос, на который git не ответил за отведённое время, — тоже без ответа: `hooks.git` отдаёт его исключением
# `subprocess.TimeoutExpired`, а не `GitError`, и без этого он вышел бы из хука трассировкой без причины.
GIT_NO_ANSWER = (GitError, GitMissing, subprocess.TimeoutExpired)


def git_failure(exc: Exception) -> str:
    """Причина сбоя вопроса git словами строки отказа: таймаут — «<команда> не ответил за N с»."""
    if isinstance(exc, subprocess.TimeoutExpired):
        cmd = exc.cmd
        command = os.fsdecode(cmd) if isinstance(cmd, (str, bytes)) else " ".join(map(os.fsdecode, cmd))
        limit = (
            tr("core.hooks.git_failure.1", " за {timeout:g} с", timeout=exc.timeout) if exc.timeout is not None else ""
        )
        return tr("core.hooks.git_failure.2", "{command} не ответил{limit}", command=command, limit=limit)
    return str(exc)


def staged_answer() -> list[tuple[str, str]] | Refusal:
    """Пары (статус, путь от корня git) staged-диффа — вход населения коммита и отметки, по которым дерево индекса
    отличает пустой файл от записи intent-to-add, — или причина, по которой список не прочитан: `index-list-unread`
    (сбой git) или `index-list-form` (вывод не из пар «буква статуса, непустой путь»). `--no-renames`: удаление и
    переименование видны обоими путями, иначе старый путь переименования выпадает и его референты не судятся. `-z`:
    путь — как есть, не-ASCII без экранирования `core.quotePath`, пробелы в начале и в конце имени — часть имени.
    Байты имени не в UTF-8 сохраняются (`surrogateescape`), как их сохраняет дерево индекса: заменённый байт не дал
    бы имени найти свою запись."""
    try:
        out = git("diff", "--cached", "--name-status", "--no-renames", "-z", errors="surrogateescape")
    except GIT_NO_ANSWER as exc:
        return Refusal(
            INDEX_LIST_UNREAD,
            tr(
                "core.hooks.staged_answer.1",
                "staged-список коммита не прочитан: {git_failure}",
                git_failure=git_failure(exc),
            ),
        )
    tokens = out.split("\0")
    if tokens[-1] == "":
        tokens.pop()
    if len(tokens) % 2:
        return Refusal(
            INDEX_LIST_FORM,
            tr(
                "core.hooks.staged_answer.2",
                "staged-список коммита не из пар «статус, путь»: полей {len}, нечётное число",
                len=len(tokens),
            ),
        )
    pairs = [(tokens[i], tokens[i + 1]) for i in range(0, len(tokens), 2)]
    for status, path in pairs:
        if status not in STAGED_STATUSES or not path:
            return Refusal(
                INDEX_LIST_FORM,
                tr(
                    "core.hooks.staged_answer.3",
                    "staged-список коммита не из пар «статус, путь»: пара {value1!r}, {value2!r}",
                    value1=status[:40],
                    value2=path[:120],
                ),
            )
    return pairs


def staged_changes() -> list[tuple[str, str]] | None:
    """Пары staged-диффа (`staged_answer`); None — список не прочитан: сбой git или вывод не из пар. Сужать по
    такому списку нельзя: пустой список не судил бы ничего."""
    answer = staged_answer()
    return None if isinstance(answer, Refusal) else answer


def top_answer() -> Path | Refusal:
    """Корень git рабочего дерева, разрешённый `resolve`, как у `config_at`, — или причина, по которой он не выведен
    (`git-root-unknown`): сбой git, таймаут или пустой ответ."""
    try:
        out = git("rev-parse", "--show-toplevel").strip()
    except GIT_NO_ANSWER as exc:
        cause = git_failure(exc)
    else:
        if out:
            return Path(out).resolve()
        cause = tr("core.hooks.top_answer.1", "git rev-parse --show-toplevel дал пустой ответ")
    return Refusal(
        GIT_ROOT_UNKNOWN,
        tr(
            "core.hooks.top_answer.2",
            "корень git коммита не выведен: {cause}, и пути коммита не сопоставить с SDD-корнем",
            cause=cause,
        ),
    )


def git_top() -> Path | None:
    """Корень git (`top_answer`); None — не выведен."""
    answer = top_answer()
    return None if isinstance(answer, Refusal) else answer


def sdd_root_from_top(top: Path) -> str | None:
    """Путь SDD-корня от корня git с «/» на конце (пусто — SDD-корень и есть корень git): префикс населения. Не
    `sdd_prefix()`: тот отвечает от корня проекта, а пути git идут от корня git, и у проекта в подкаталоге они
    расходятся. None — SDD-корень вне этого корня git."""
    found = _from_top(sdd.ROOT, top, directory=True)
    if not found:
        return None
    return "" if found[0] == "./" else found[0]


def _from_top(path: Path, top: Path, directory: bool = False) -> tuple[str, ...]:
    """Путь от корня git (`top` уже разрешён, как его отдаёт `git_top`): каталог — с «/» на конце, файл — как есть.
    Путь вне корня git коммит не меняет — пусто."""
    try:
        rel = path.resolve().relative_to(top).as_posix()
    except ValueError:
        return ()
    return (rel + "/",) if directory else (rel,)


def _boundary_out_of_form() -> bool:
    """Граница истории приёмки в режиме mr не в форме полного sha — тот же признак, по которому
    `validate.resolve_legacy_boundary` отвечает «malformed». Без git и без путей."""
    if sdd.gates_mode() != "mr":
        return False
    value = sdd.gates_legacy_until()
    return value is not None and bool(sdd.full_sha_problem(sdd.LEGACY_UNTIL_KEY, value))


# Триггеры полного validate — один перечень: (имя, правило). Триггер — staged-путь, правка которого меняет вердикт
# документов, которых коммит не трогает, или состояние клона и проекта, при котором вердикт населения не выводится:
# такой коммит судится полным validate. Правило по корню git отвечает путями от него — каталог с «/» на конце, иначе
# файл; пусто — здесь триггер не действует. Правило состояния отвечает да или нет, и staged-пути ему не нужны.
# Правила считаются в момент вызова: корень, реестр, режим гейтов и граница — значения этого прогона, а не импорта.
FULL_VALIDATE_TRIGGERS = (
    # staged-дифф слияния несёт всё влитое
    ("идущее слияние", lambda top: _merge_in_progress(check=True)),
    # ошибка формы границы появляется и исчезает с любым done-документом, который доходит до приёмки, а какие
    # доходят, знает только полный validate
    # цена: пока граница не в форме, каждый коммит судится полным validate, и его отклоняет любая ошибка, уже
    # лежащая в дереве
    ("граница истории не в форме", lambda top: _boundary_out_of_form()),
    # от корня git, а не проекта: пакет, который исполняет хук, обёртка ищет у корня git
    ("код продукта", lambda top: ("sddcp/",)),
    ("хуки", lambda top: ("githooks/",)),
    ("настройка проекта", lambda top: _from_top(sdd.CONFIG_FILE, top)),
    ("профили", lambda top: _from_top(sdd.ROOT / "profiles", top, directory=True)),
    ("критерии DoD", lambda top: _from_top(sdd.SPECS_DIR / "definition-of-done.md", top)),
    # и `resources.md` любого статуса: его удаление или появление переносит реестр в другой документ
    (
        "реестр ресурсов",
        lambda top: tuple(
            dict.fromkeys(_from_top(sdd.SPECS_DIR / "resources.md", top) + _from_top(sdd.registry_doc(), top))
        ),
    ),
    # в режиме mr запись gate4 в approvals/ меняет подсказку в конце каждой ошибки приёмки
    # (`approvals_transition_hint`), то есть текст вердикта спек, которых коммит не трогает
    (
        "записи approvals в режиме mr",
        lambda top: _from_top(sdd.APPROVALS_DIR, top, directory=True) if sdd.gates_mode() == "mr" else (),
    ),
)


def full_validate_reason(pairs: list[tuple[str, str]], top: Path) -> str | None:
    """Имя первого сработавшего триггера `FULL_VALIDATE_TRIGGERS`, иначе None. Путь любого статуса: удаление
    профиля или реестра и оба пути переименования меняют правила так же, как правка. Сравнение — в форме
    `same_path`: регистр и разделители файловой системы не дают промаха. Сбой git на вопросе о слиянии выходит
    наружу (`GitError`, `GitMissing`, таймаут `subprocess.TimeoutExpired`): «не узнали» не становится «слияния нет»."""
    from .validate import same_path

    paths = {same_path(path) for _, path in pairs}
    for name, rule in FULL_VALIDATE_TRIGGERS:
        hit = rule(top)
        if isinstance(hit, bool):  # правило состояния
            if hit:
                return name
            continue
        for target in hit:
            form = same_path(target)
            if form in paths or (target.endswith("/") and any(p.startswith(form + os.sep) for p in paths)):
                return name
    return None


def commit_population(pairs: list[tuple[str, str]], top: Path) -> Population | None:
    """Население коммита для `validate.run(pop=…)`; None — коммит судится полным validate. Решение «население или
    полный validate» — только здесь. `top` — корень git, который хук уже спросил: вопрос один на прогон. None —
    сомнение в сужении без сбоя: путь индекса лежит под SDD-корнем в другом регистре или сработал триггер, в том
    числе идущее слияние. Сбой git на вопросе о слиянии выходит наружу (`GIT_NO_ANSWER`): «не узнали» не становится ни
    «слияния нет», ни полным validate — хук отказывает с причиной. SDD-корня вне `top` населения нет (None), и хук
    до этого вопроса не доходит. Пустой список (коммит без staged-путей) — пустое население: внести такой коммит
    ничего не может, а среда клона судится и при нём."""
    from .validate import Population, same_path

    prefix = sdd_root_from_top(top)
    if prefix is None:
        return None
    # регистр SDD-корня на диске может расходиться с регистром путей индекса: путь, который под корнем только в форме
    # сравнения, население не увидело бы, и коммит судился бы пустым
    under = same_path(prefix) + os.sep
    if prefix and any(not path.startswith(prefix) and same_path(path).startswith(under) for _, path in pairs):
        return None
    if full_validate_reason(pairs, top) is not None:
        return None
    return Population.of(pairs, prefix)


def refusal_line(problem: Refusal) -> str:
    """Строка отказа pre-commit с причиной и именем её правила — тем же, что в следе отказа."""
    return tr(
        "core.hooks.refusal_line.1",
        "pre-commit: {problem} — коммит отклонён ({rule})",
        problem=problem,
        rule=problem.rule,
    )


def refuse_commit(problem: Refusal) -> int:
    """Отказ pre-commit с причиной: строка отказа и след отказа."""
    print(refusal_line(problem))
    trace_refusal("pre-commit", problem.rule)
    return 1


def pre_commit() -> int:
    """Суждение коммита — индекса, который git дал хуку, а не рабочего дерева. Вопросы о коммите задаются по одному:
    staged-список, корень git, SDD-корень от корня git, содержимое индекса (`common.load_index_tree`); вопрос без
    ответа — отказ со своей причиной, а не суждение по диску и не полный validate. Дальше всё, чем судится коммит,
    читается из дерева индекса (`common.judging`): предупреждения, пропуск интегратора, население и триггеры,
    validate, разбор графа, сверка шаблона, предупреждения реестра. Сбой чтения дерева посреди суждения — отказ его
    причиной, даже если исключение по дороге поглотил чей-то обработчик: первый сбой дерево хранит в `failure`."""
    answer = staged_answer()
    if isinstance(answer, Refusal):
        return refuse_commit(answer)
    pairs = answer
    top = top_answer()
    if isinstance(top, Refusal):
        return refuse_commit(top)
    if sdd_root_from_top(top) is None:
        return refuse_commit(
            Refusal(
                SDD_ROOT_OUTSIDE,
                tr(
                    "core.hooks.pre_commit.1",
                    "SDD-корень {value1} вне репозитория коммита {value2}: коммит не несёт файлов, которые хук судит",
                    value1=sdd.ROOT.as_posix(),
                    value2=top.as_posix(),
                ),
            )
        )
    try:
        tree = sdd.load_index_tree(top, pairs)
    except sdd.IndexReadError as error:
        return refuse_commit(
            Refusal(
                error.reason,
                tr(
                    "core.hooks.pre_commit.2",
                    "индекс коммита не читается как дерево коммита: {error}",
                    error=error,
                ),
            )
        )
    failure = None
    try:
        with sdd.judging(tree):
            rule = _judge_commit(pairs, top)
    except sdd.IndexReadError as error:
        rule, failure = None, error
    finally:
        tree.close()  # и тогда, когда до входа в суждение дело не дошло: процесс чтения не переживает прогон
    failure = tree.failure or failure
    if failure is not None:
        return refuse_commit(
            Refusal(
                failure.reason,
                tr(
                    "core.hooks.pre_commit.3",
                    "индекс коммита не читается как дерево коммита: {failure}",
                    failure=failure,
                ),
            )
        )
    if rule is not None:
        trace_refusal("pre-commit", rule)
        return 1
    return 0


def _judge_commit(pairs: list[tuple[str, str]], top: Path) -> str | None:
    """Суждение коммита под деревом индекса: правило отказа (строку отказа печатает тот, кто отказал) или None —
    коммит принят."""
    from .validate import run as validate

    staged = [path for _, path in pairs]
    for w in index_in_branch_commit_warnings(staged):
        print(f"[warn]  {w}")
    skip_validate = False
    if os.environ.get("SDD_PRECOMMIT_SKIP") == "integrate":
        if (outside := outside_integrator_files(staged)) is None:
            skip_validate = True
            print(
                tr(
                    "core.hooks._judge_commit.1",
                    "pre-commit: validate пропущен — sdd integrate уже прогнал validate --fix на этом дереве",
                )
            )
        else:
            print(
                tr(
                    "core.hooks._judge_commit.2",
                    "pre-commit: маркер проигнорирован: {outside} вне списка файлов интегратора",
                    outside=outside,
                )
            )
    # пропущенный validate населения не строит и о слиянии не спрашивает; разбор графа тогда судит весь граф
    pop = None
    if not skip_validate:
        try:
            pop = commit_population(pairs, top)
        except GIT_NO_ANSWER as exc:
            print(
                refusal_line(
                    Refusal(
                        MERGE_UNKNOWN,
                        tr(
                            "core.hooks._judge_commit.3",
                            "идёт ли слияние, не узнано: {git_failure}",
                            git_failure=git_failure(exc),
                        ),
                    )
                )
            )
            return MERGE_UNKNOWN
        if validate(fix=False, staged=True, pop=pop) != 0:
            print(
                tr(
                    "core.hooks._judge_commit.4",
                    "\nSDD validate не прошёл — коммит отклонён (sdd validate --fix для индексов).",
                )
            )
            return "validate-failed"
    try:
        from ..graph.ingest import ingest

        # население то же, что судил validate: коммит с триггером полного validate судит и весь граф
        if ingest(dry_run=True, quiet=True, scope=pop) != 0:
            print(
                tr(
                    "core.hooks._judge_commit.5",
                    "Графовый парсинг не прошёл (sdd graph ingest --dry-run) — коммит отклонён.",
                )
            )
            return "graph-ingest-failed"
    except ImportError:
        pass
    if template_drift_blocks(staged):
        return "template-drift"
    try:  # владелец строки реестра: в pre-commit автор — тот, кто коммитит (git config user.name)
        registry_rel = sdd.registry_doc().relative_to(sdd.REPO).as_posix()
        diff = git("diff", "--cached", "--unified=0", "--", registry_rel, check=False)
        author = git("config", "user.name", check=False).strip()
        for w in registry_owner_warnings(diff, author):
            print(f"[warn]  {w}")
    except Exception:
        pass
    return None


def template_drift_blocks(staged: list[str]) -> bool:
    """Файл процесса в индексе без пересобранного шаблона — отказ: иначе дрейф первым увидит CI.
    Действует только в репозитории платформы
    (есть SDD/AGENTS.TEMPLATE.md); коммит без источников шаблона — стоимость нулевая (пересечение по списку,
    без сборки). Источник и шаблон в индексе вместе — check всё равно запускается (пересобран ли до конца).
    Под суждением коммита обе стороны сверки — из дерева прогона: источники и собранный шаблон `sddcp/template`
    того, что уходит в коммит, а не шаблон пакета, который исполняет хук. Сбой самой проверки в платформе — отказ с
    причиной (fail-closed, как ADR-guard в staged); сбой чтения дерева индекса выходит наружу — его причину
    называет хук."""
    from . import template

    if not sdd.exists(sdd.ROOT / "AGENTS.TEMPLATE.md"):
        return False
    sources = [f for f in staged if template.is_template_source(f)]
    if not sources:
        return False
    try:
        if template.check(committed=sdd.REPO / "sddcp" / "template") == 0:
            return False
    except sdd.IndexReadError:
        raise
    except Exception as exc:
        print(
            tr(
                "core.hooks.template_drift_blocks.1",
                "pre-commit: проверка шаблона не выполнена ({value1}: {exc}) — коммит отклонён",
                value1=type(exc).__name__,
                exc=exc,
            )
        )
        return True
    print(
        tr(
            "core.hooks.template_drift_blocks.2",
            "pre-commit: шаблон отстал от файлов процесса в индексе ({value1}) — sdd template sync && git add "
            "sddcp/template, затем повторите коммит",
            value1=", ".join(sources),
        )
    )
    return True


def exempt_reason(
    message: str, context: str | None = None, commit: str = "HEAD", base: str | None = None
) -> str | None:
    """Чем сообщение освобождает кодовый коммит от трейлеров (None — ничем); один ответчик для `commit-msg` и `commit-range`.
    `spec: none` отдельной строкой — всегда. Тема `Revert ` — только настоящим revert:
    строка, начинающаяся с `This reverts commit <sha>`, и изменение, обратное изменению названного коммита (`revert_matches`,
    patch-id) — строка с sha любого предка при новом коде освобождала бы, как тема. Тема `Merge ` сама ничего не
    доказывает: merge-коммит проверяется своими файлами (`merge_own_files`) — у чистого merge их нет, evil merge требует
    трейлеров. `fixup!`/`squash!` — только в `commit-msg` (локальная ветка до rebase): проект сливает без squash, в
    main они попадают как есть. `context=None` — текст без фактов git (правило темы в тестах `CheckMessage`); хуки контекст
    передают всегда."""
    if SPEC_NONE_RE.search(message):
        return "spec: none"
    if context is None:
        m = EXEMPT_SUBJECT_RE.search(message)
        return tr("core.hooks.exempt_reason.1", "тема {value1}", value1=m.group(1).strip()) if m else None
    if REVERT_SUBJECT_RE.search(message):
        reverted = revert_matches(message, context, commit, base)
        return f"revert {reverted[:8]}" if reverted else None
    if LOCAL_SUBJECT_RE.search(message):
        return tr("core.hooks.exempt_reason.2", "fixup/squash до rebase") if context == "commit-msg" else None
    return None


def revert_matches(message: str, context: str, commit: str = "HEAD", base: str | None = None) -> str | None:
    """sha коммита, который это изменение действительно откатывает, иначе None. Строка
    `This reverts commit <sha>` — только с начала строки; patch-id (`git patch-id --stable`) обратного диффа названного
    коммита равен patch-id собственного изменения — `commit^..commit` в `commit-range`, индекс против HEAD в `commit-msg`.
    Названный sha не предок (revert, переписанный rebase; в клоне CI старого sha нет) — в `commit-range` освобождает коммит
    `base..commit^` с тем же обратным patch-id."""
    m = REVERTS_LINE_RE.search(message)
    if not m:
        return None
    own = _patch_id("--cached") if context.startswith("commit-msg") else _patch_id(f"{commit}^", commit)
    if not own:
        return None
    named = m.group(1)
    if _is_ancestor(named, commit) and _patch_id(named, f"{named}^") == own:
        return named
    if context == "commit-range" and base:
        for sha in git("rev-list", "--no-merges", f"{base}..{commit}^").split():
            if _patch_id(sha, f"{sha}^") == own:
                return sha
    return None


def _patch_id(*diff: str) -> str:
    """patch-id (`--stable`) диффа `git diff -U0 <diff…>`; пустой или нечитаемый дифф — пустая строка."""
    out = subprocess.run(["git", "diff", "-U0", *diff], capture_output=True, timeout=60).stdout
    if not out.strip():
        return ""
    pid = subprocess.run(["git", "patch-id", "--stable"], input=out, capture_output=True, timeout=60).stdout
    return pid.decode("utf-8", errors="replace").split(" ")[0].strip() if pid else ""


def merge_own_files(sha: str) -> list[str]:
    """Собственные файлы merge-коммита — где результат отличается от автоматического слияния родителей: evil merge, merge
    через `commit-tree`, разрешённый конфликт, удаление, смена режима. У чистого merge — пусто, в том числе когда стороны правили
    разные куски одного файла (`git diff-tree --cc` такой файл называет). Два родителя —
    `git show --remerge-diff` (git ≥ 2.36); octopus remerge-diff пропускает без файлов — там `git diff-tree -r --cc`,
    консервативно. Один помощник для `commit-range`, `commit-msg` и сброса gate4."""
    if len(git("rev-list", "--parents", "-n", "1", sha).split()) > 3:
        out = git("diff-tree", "-r", "--cc", "--name-only", "--no-commit-id", sha)
    else:
        out = git("show", "--remerge-diff", "--no-relative", "--name-only", "--format=", sha)
    return [f.strip() for f in out.splitlines() if f.strip()]


def merge_revision(cwd=None) -> str | None:
    """SHA временной (недостижимой) ревизии, история которой покрывает ОБЕ стороны идущего слияния: коммит с родителями
    HEAD и ВСЕМИ головами `MERGE_HEAD`. Слияния нет → None: вне слияния ревизия НЕ расширяется, иначе проверка начнёт
    засчитывать прогоны из чужих веток.

    Один ответчик на оба места, где нужен этот приём: `_staged_merge_own_files` (свои файлы merge-коммита в `commit-msg`)
    и `validate.evidence_freshness` (свежесть прогона во время обратного мержа). Второй реализации «как узнать обе
    стороны» не заводится: ревизия только с ПЕРВОЙ головой (octopus) теряет вторую сторону.

    Ошибка построения (нет прав на объектную базу, неразрешённые конфликты в индексе — `write-tree` падает на них)
    выходит НАРУЖУ: «не смогли посмотреть обе стороны» не должно стать неотличимо от «вторая сторона ничего не дала».
    `--git-path` отвечает путём относительно рабочего каталога git-процесса, поэтому при явном `cwd` он разрешается
    от него же: иначе помощник молча ответил бы «слияния нет» там, где оно идёт."""
    path = git("rev-parse", "--git-path", "MERGE_HEAD", check=False, cwd=cwd).strip()
    if not path:
        return None
    merge_head = Path(path)
    if not merge_head.is_absolute() and cwd is not None:
        merge_head = Path(cwd) / merge_head
    if not merge_head.is_file():
        return None
    heads = merge_head.read_text(encoding="utf-8").split()
    tree = git("write-tree", cwd=cwd).strip()
    parents = [arg for sha in ["HEAD", *heads] for arg in ("-p", sha)]
    return git(
        "commit-tree",
        tree,
        *parents,
        "-m",
        doc_text("core.hooks.merge_revision.1", "sdd: обе стороны слияния"),
        cwd=cwd,
    ).strip()


def _staged_merge_own_files() -> list[str]:
    """Свои файлы будущего merge-коммита в `commit-msg`: индекс записывается во временный недостижимый коммит с родителями
    HEAD и MERGE_HEAD, дальше тот же `merge_own_files`, что у `commit-range`, — один ответ локально и в CI.
    Саму ревизию строит `merge_revision` — тот же ответчик, что у свежести evidence."""
    return merge_own_files(merge_revision())


def stale_base_hint(base: str) -> str | None:
    """Локальная база старше merge-base HEAD со ссылками default-ветки: нарушения на коммитах main, влитого в MR, могут быть
    ложными — `[hooks]` и диапазон взяты от старой базы. База, совпавшая с
    merge-base хоть одной ссылки (`refs/remotes/*/<default>`, `refs/heads/<default>`), свежая. В CI база —
    `CI_MERGE_REQUEST_DIFF_BASE_SHA`, строки нет."""
    if os.environ.get("CI_MERGE_REQUEST_DIFF_BASE_SHA"):
        return None
    base_sha = git("rev-parse", "--verify", "--quiet", f"{base}^{{commit}}", check=False).strip()
    default = default_branch()
    refs = git(
        "for-each-ref", "--format=%(refname)", f"refs/remotes/*/{default}", f"refs/heads/{default}", check=False
    ).split()
    merge_bases = {ref: git("merge-base", "HEAD", ref, check=False).strip() for ref in refs}
    if not base_sha or base_sha in merge_bases.values():
        return None
    for ref, mb in merge_bases.items():
        if mb and _is_ancestor(base_sha, mb):
            name = ref.removeprefix("refs/remotes/").removeprefix("refs/heads/")
            return tr(
                "core.hooks.stale_base_hint.1",
                "commit-range: база {value1} старше merge-base с {name} ({value3}) — база устарела: git fetch и "
                "повторите с новой базой",
                value1=base_sha[:7],
                name=name,
                value3=mb[:7],
            )
    return None


def _is_ancestor(sha: str, commit: str) -> bool:
    if subprocess.run(["git", "cat-file", "-e", f"{sha}^{{commit}}"], capture_output=True, timeout=60).returncode != 0:
        return False
    return (
        subprocess.run(["git", "merge-base", "--is-ancestor", sha, commit], capture_output=True, timeout=60).returncode
        == 0
    )


def _merge_in_progress(check: bool = False) -> bool:
    """Идёт ли слияние: есть файл MERGE_HEAD. `check` — сбой git выходит наружу `GitError`, а не ответом «слияния
    нет»: тому, кто по ответу судит шире, неизвестное не должно сужать. Таймаут (`subprocess.TimeoutExpired`) выходит
    наружу при любом `check`."""
    path = git("rev-parse", "--git-path", "MERGE_HEAD", check=check).strip()
    return bool(path) and Path(path).is_file()


def config_at(rev: str) -> dict:
    """sdd.toml проекта в ревизии `rev` тем же разбором, что `config()`. Путь — CONFIG_FILE
    от корня git: проект бывает в подкаталоге репозитория. Файла в ревизии нет — {} (умолчания без конфигурации);
    CONFIG_FILE вне репозитория — GitError: проверка падает, а не смягчает правила."""
    top = Path(git("rev-parse", "--show-toplevel").strip()).resolve()
    try:
        rel = sdd.CONFIG_FILE.resolve().relative_to(top).as_posix()
    except ValueError:
        raise GitError(
            tr(
                "core.hooks.config_at.1",
                "sdd.toml проекта ({CONFIG_FILE}) вне репозитория {top} — правила [hooks] базы не прочитать",
                CONFIG_FILE=sdd.CONFIG_FILE,
                top=top,
            )
        ) from None
    if subprocess.run(["git", "cat-file", "-e", f"{rev}:{rel}"], capture_output=True, timeout=60).returncode != 0:
        return {}
    return sdd.parse_config_text(git("show", f"{rev}:{rel}"))


def check_message(
    message: str,
    files: list[str],
    prefixes: tuple[str, ...],
    need_lease: bool,
    context: str | None = None,
    commit: str = "HEAD",
    base: str | None = None,
    status_src: sdd.DocSource | None = None,
) -> str | None:
    """None — ок; иначе причина нарушения. «Код» = есть файл вне `prefixes`/allowlist корня (`is_docs_or_config`);
    docs-only коммит трейлеров не требует; освобождение сообщением — `exempt_reason` (контекст хука, проверяемый коммит, база)."""
    if all(is_docs_or_config(p, prefixes) for p in files):
        return None
    if exempt_reason(message, context, commit, base):
        return None
    m = SPEC_REF_RE.search(message)
    if not m:
        return Refusal(
            "spec-trailer-required",
            tr(
                "core.hooks.check_message.1",
                "коммит кода должен ссылаться на спеку трейлером `spec: <type>-<slug>` (опт-аут: `spec: none`)",
            ),
        )
    ref = m.group(1).lower()
    if not (sdd.SPECS_DIR / ref).is_dir():
        return Refusal(
            "spec-not-found",
            tr("core.hooks.check_message.2", "спека specs/{ref} не существует (создайте: sdd new ...)", ref=ref),
        )
    if need_lease and not LEASE_RE.search(message):
        return Refusal(
            "lease-trailer-required",
            tr(
                "core.hooks.check_message.3",
                "коммит кода должен нести трейлер `Lease: <uuid>` ([hooks] require_lease = true)",
            ),
        )
    # Факты лизы снимаются ОДИН раз и служат двум правилам: живости и виду лизы в диагнозе статуса
    # — различение вида лизы не стоит лишних обращений к координации, и второй вызов `live_lease`
    # сделал бы это ложью. Вне LIVENESS_CONTEXTS координацию не
    # спрашиваем вовсе: в диапазоне лиза к моменту CI законно освобождена, а при `context is None`
    # фактов git нет по построению.
    facts = lease_facts(message) if need_lease and context in LIVENESS_CONTEXTS else (None, "", None)
    if need_lease:
        problem = lease_liveness_problem(message, context, facts)
        if problem:
            return problem
    return code_before_gate_problem(ref, context, (facts[0] or {}).get("target"), status_src)


LIVENESS_CONTEXTS = ("commit-msg", "commit-msg-merge")
"""Пути, на которых живость лизы спрашивается у координации.

Ровно два, и каждое — осознанно. `commit-msg` — обычный локальный коммит. `commit-msg-merge` — тот же
локальный путь, когда идёт merge: там проверяются СОБСТВЕННЫЕ файлы merge-коммита, а evil merge
со своим кодом трейлер несёт, поэтому пропустить его нельзя.

Чего в наборе НЕТ и почему: `commit-range` — к моменту CI лизы задач законно освобождены (`release(done)`
идёт до merge), и та же проверка в джобе отвергала бы КАЖДЫЙ законный MR; `context is None` — это «текст
без фактов git» (`exempt_reason`), так зовут чисто текстовые проверки, и
обращение к координации оттуда ходило бы в сеть из модульных тестов."""


class CoordUnavailable(str):
    """Причина, по которой координация не ответила хуку, — строка плюс признаки исчерпания.

    Подкласс `str`, а не новое поле тройки фактов: тройку `(строка, holder, причина)` читают несколько
    вызывающих, и проверка истинности `if unavailable:` у них не меняется. `saturated` — отказ соединения по
    исчерпанию мест (`coord.store.is_saturation`), `retries` — сколько повторов сделано, `waited_s` — сколько
    секунд ушло на всю проверку лизы."""

    saturated: bool
    retries: int
    waited_s: float

    def __new__(cls, text: str, saturated: bool = False, retries: int = 0, waited_s: float = 0.0):
        obj = super().__new__(cls, text)
        obj.saturated, obj.retries, obj.waited_s = saturated, retries, waited_s
        return obj


SATURATION_WAITS_S = (0.25, 0.5, 1.0)
"""Паузы перед повторами проверки лизы, когда у координации нет свободного соединения: место освобождается за
доли секунды, а коммит не должен ждать дольше пары секунд."""
SATURATION_BUDGET_S = 2.0
"""Предел ожидания повторов по часам: повтор не начинается, если с ним проверка лизы вышла бы за этот предел."""
_sleep = time.sleep  # подменяются в тестах: повторы судятся по часам, а не по настоящему сну
_clock = time.monotonic


def lease_facts(message: str) -> tuple[dict | None, str, str | None]:
    """ОДНО обращение к координации за фактами лизы из трейлера: (строка, holder чекаута, причина-недоступности).

    Отдельно от решения, потому что одной строки хватает ДВУМ правилам — живости и виду лизы в диагнозе
    статуса, — а обращение обязано остаться одним: различение вида лизы не должно стоить лишних
    обращений к координации, и два вызова `live_lease` нарушили бы это.

    Трейлера нет — `(None, "", None)`: это ответственность `check_message`, не живости. Недоступная
    координация возвращается ПРИЧИНОЙ (`CoordUnavailable`), а не исключением и не пустой строкой: решение о
    том, предупредить или промолчать, принимает вызывающий, а «недоступна» обязано быть отличимо от «лизы нет».

    Повтор — только когда у координации нет свободного соединения: паузы `SATURATION_WAITS_S`, пока ожидание
    укладывается в `SATURATION_BUDGET_S` по часам. Любой другой отказ отвечает с первой попытки: повтор там
    только задержал бы коммит, а при свободном соединении попытка ровно одна."""
    m = LEASE_RE.search(message or "")
    if not m:
        return None, "", None
    from ..coord.store import is_saturation

    start = _clock()
    retries = 0
    while True:
        svc = None
        try:
            from ..coord.service import CoordService

            svc = CoordService.from_env()
            return svc.live_lease(m.group(1).lower()), (getattr(svc, "holder", "") or ""), None
        except Exception as exc:
            saturated = is_saturation(exc)
            pause = SATURATION_WAITS_S[retries] if saturated and retries < len(SATURATION_WAITS_S) else None
            if pause is not None and _clock() - start + pause <= SATURATION_BUDGET_S:
                _sleep(pause)
                retries += 1
                continue
            return (
                None,
                "",
                CoordUnavailable(
                    str(sdd.redact_dsn(exc)) or exc.__class__.__name__,
                    saturated=saturated,
                    retries=retries,
                    waited_s=round(_clock() - start, 2),
                ),
            )
        finally:
            # Соединение принадлежит проверке, а не процессу хука: хук после проверки ещё работает, и место,
            # не отданное здесь, держалось бы до его выхода. Закрытие — на каждом пути: ответ, отказ, повтор.
            if svc is not None:
                try:
                    svc.store.close()
                except Exception:
                    pass


def lease_liveness_problem(
    message: str, context: str | None = None, facts: tuple[dict | None, str, str | None] | None = None
) -> Refusal | None:
    """Лиза из трейлера `Lease:` ЖИВА, принадлежит этому чекауту и относится К ЭТОЙ спеке — единственный
    ответчик (включая сверку спеки).

    Одной проверки трейлера по форме мало, форма не доказывает ничего:
    прошла бы и освобождённая лиза, и строка `deadbeef-…`, которую координация никогда не выдавала.
    Поэтому решение о коммите принимается там, где его принимают, — в `commit-msg`, и у вопроса один
    ответчик, а не копия в каждом пути (копии расходятся, и расхождение видно только в бою).

    Сравнение holder'а идёт с ЛОКАЛЬНЫМ holder'ом чекаута (`CoordService.holder` = `.sdd/agent` + сессия),
    а не с именем автора коммита: имена живут в разных пространствах, и строками их сопоставить нельзя.
    Граница названа прямо: проверка удостоверяет «лиза принадлежит ЭТОМУ ЧЕКАУТУ», а
    не «автор коммита — владелец лизы». Коммит, сделанный из того же дерева другим именем
    (`git -c user.name=<кто>`, так ставятся гейты), проверку живости пройдёт — и это не дыра: гейт-коммиты
    несут `spec: none`, а `exempt_reason` отвечает ПЕРВЫМ, то есть до лизы дело не доходит вовсе.

    Координация недоступна — ПРЕДУПРЕЖДЕНИЕ и `None`: хук не вправе останавливать работу из-за
    состояния хранилища. Молчать тоже нельзя, иначе «проверено» неотличимо от «не спрашивали».

    `facts` — уже снятые `lease_facts`. Вызывающий, которому нужен ещё и ВИД лизы, снимает факты один раз
    и передаёт их сюда; умолчание `None` означает «сними сам», поэтому вызов без `facts` остаётся допустимым."""
    if context not in LIVENESS_CONTEXTS:
        return None
    m = LEASE_RE.search(message or "")
    if not m:
        return None  # трейлера нет — это ответственность `check_message`, не живости
    lease_id = m.group(1).lower()
    row, holder, unavailable = lease_facts(message) if facts is None else facts
    if unavailable and getattr(unavailable, "saturated", False):
        print(
            tr(
                "core.hooks.lease_liveness_problem.1",
                "[warn] живость лизы {value1} НЕ проверена: нет свободного соединения у координации (повторов {retries} "
                "за {waited_s:g} с) — коммит создаётся без проверки лизы: взаимное исключение в этот момент не "
                "гарантировано",
                value1=lease_id[:8],
                retries=unavailable.retries,
                waited_s=unavailable.waited_s,
            ),
            file=sys.stderr,
        )
        return None
    if unavailable:
        print(
            tr(
                "core.hooks.lease_liveness_problem.2",
                "[warn] живость лизы {value1} НЕ проверена: координация недоступна ({unavailable}) — коммит создаётся",
                value1=lease_id[:8],
                unavailable=unavailable,
            ),
            file=sys.stderr,
        )
        return None
    if row is None:
        return Refusal(
            "lease-not-live",
            tr(
                "core.hooks.lease_liveness_problem.3",
                "лиза {lease_id} не жива: живой записи с этим id в координации нет (освобождена, истекла "
                "или никогда не выдавалась). Трейлер формой верен, но работа идёт не под лизой — возьмите "
                "цель заново (`sdd coord claim <цель>`) и поставьте её id, либо объявите шаг вне задачи "
                "трейлером `spec: none`",
                lease_id=lease_id,
            ),
        )
    lease_holder = row.get("holder") or ""
    if lease_holder != holder:
        return Refusal(
            "lease-of-another-holder",
            tr(
                "core.hooks.lease_liveness_problem.4",
                "лиза {lease_id} принадлежит '{lease_holder}', а коммит делается из чекаута '{holder}' — "
                "под чужой лизой работать нельзя: возьмите свою цель или попросите держателя освободить "
                "эту (`sdd coord release`). Проверьте каталог (`git rev-parse --show-toplevel`) "
                "и держателя текущей сессии (`sdd coord status`, поле holder)",
                lease_id=lease_id,
                lease_holder=lease_holder,
                holder=holder,
            ),
        )
    # Лиза относится к спеке из трейлера. Без этой сверки «лиза есть» означает лишь «какая-то лиза жива»:
    # держатель и живость сходятся и у лизы ЧУЖОЙ спеки, а цель приходит в той же строке, что holder.
    # Цель вида `resource:` спеки не называет (`spec_id_of_target` → None) — такую лизу правило не судит:
    # законность кода под ресурсной лизой этим правилом не определяется, а ложный отказ дороже пропуска.
    target = row.get("target") or ""
    lease_spec, _kind = lease_spec_and_kind(target)
    m_spec = SPEC_REF_RE.search(message or "")
    ref = m_spec.group(1).lower() if m_spec else ""
    if ref and lease_spec and lease_spec != ref:
        return Refusal(
            "lease-of-another-spec",
            tr(
                "core.hooks.lease_liveness_problem.5",
                "лиза {lease_id} взята на `{target}` — это спека {lease_spec}, а коммит ссылается на "
                "{ref}: «лиза есть» значит лишь «какая-то лиза жива». Возьмите цель этой спеки (`sdd "
                "coord ready` → `sdd coord claim <цель>`) либо поправьте трейлер `spec:`",
                lease_id=lease_id,
                target=target,
                lease_spec=lease_spec,
                ref=ref,
            ),
        )
    return None


STATUS_CONTEXTS = LIVENESS_CONTEXTS + ("commit-range",)
"""Пути, на которых у модели спрашивают СТАТУС спеки из трейлера.

Набор НЕ тот же, что у живости, и расхождение осознанное: `commit-range` здесь ЕСТЬ, потому что статус
спеки к моменту CI никуда не девается — в отличие от лизы, которая к этому моменту законно освобождена.
`context is None` нет по той же причине, что и у живости: это «текст без фактов git», так зовут
текстовые проверки, и чтение документа оттуда ходило бы в файловую систему."""


def status_source(context: str | None) -> sdd.DocSource:
    """Откуда читается статус спеки на этом пути.

    Диапазон читает ГОЛОВУ (`base..HEAD` судит `commit_range`), а не ревизию каждого коммита: по статусу
    самого коммита правило красило бы законные случаи двух классов — спека,
    правленная внутри своего же кодового MR (в коммите `in-review`, в слиянии `approved`), и
    quick-спека, созданная и гейтнутая одной ветвью (в базе документа нет вовсе). В голове
    у обоих классов статус уже одобрен.

    Локальный путь читает РАБОЧЕЕ ДЕРЕВО, а не индекс: человек правит статус спеки, а коммитит код, и
    документ в индекс не попадает вовсе. Одна проверка читает документы из выбранного источника
    через интерфейс `DocSource`. Для ревизии используется `RevisionSource`."""
    return sdd.RevisionSource("HEAD") if context == "commit-range" else sdd.WORKTREE


def lease_spec_and_kind(target: str) -> tuple[str | None, str]:
    """(спека цели лизы | None, вид цели): `slug`, `task`, `spec`, `resource` или `""` — вид не опознан.

    Про `task:`/`spec:` отвечает `spec_id_of_target` координации — второго читателя этих форм не
    появляется. Про `slug:` он отвечает `None`, а спека там ЕСТЬ: `sdd new` берёт цель `slug:<id спеки>`
    (newspec.py:38), и тем же чтением её освобождает `release_merged_slug_leases` ниже в этом модуле."""
    target = (target or "").strip()
    if target.startswith("slug:"):
        return (target[len("slug:") :] or None), "slug"
    kind = target.partition(":")[0]
    if kind not in ("task", "spec", "resource"):
        return None, ""
    from ..coord.service import spec_id_of_target

    return spec_id_of_target(target), kind


def lease_kind_remark(target: str | None) -> str:
    """Чем ВИД лизы меняет диагноз «код при не гейтнутой спеке» — или пустая строка, если вид не опознан.

    Одна и та же пара «код плюс не поставленный gate2» означает разное, и разное надо чинить. Под
    СЛАГОВОЙ лизой работа идёт под целью, которую `sdd new` выдаёт под ДОКУМЕНТЫ спеки, — задачной лизы
    нет вовсе. Под ЗАДАЧНОЙ не могла быть выдана сама лиза: `ready()` исключает спеки с причиной
    `not_approved`, то есть либо цель взята до гейта, либо статус откатился после неё. Это и есть
    «различается поведением»: при одном и том же статусе ответ ДРУГОЙ."""
    _spec, kind = lease_spec_and_kind(target or "")
    if kind == "slug":
        return tr(
            "core.hooks.lease_kind_remark.1",
            "лиза `{target}` — СЛАГОВАЯ: её выдаёт `sdd new` под документы спеки, а у работы по задаче лиза вида "
            "`task:<спека>#T-NN`",
            target=target,
        )
    if kind == "task":
        return tr(
            "core.hooks.lease_kind_remark.2",
            "лиза `{target}` — ЗАДАЧНАЯ, а задачи выдаются только у гейтнутых спек: значит цель взята до гейта либо "
            "статус откатился после неё",
            target=target,
        )
    if kind == "spec":
        return tr(
            "core.hooks.lease_kind_remark.3",
            "лиза `{target}` — на quick-спеку целиком, но gate2 на её документ ставится так же",
            target=target,
        )
    return ""


def ever_gated(rel: str, rev: str = "HEAD") -> bool:
    """Был ли документ КОГДА-ЛИБО гейтнут в истории, достижимой из `rev`.

    Различает два состояния, которые по одному текущему статусу НЕОТЛИЧИМЫ: «gate2 ещё не ставили» и
    «гейт был, а документ законно возвращён». Второе ПРЕДПИСАНО правилами: правка
    одобренного документа требует вернуть `status: in-review`, а код после gate4 делает гейт
    недействительным, и правило велит владельцу вернуть `in-review`, ревьюеру — поставить гейт ЗАНОВО
    ПОСЛЕ кода (`gates.py`, «одобрение сбрасывается новыми коммитами»).

    Типичный случай: в голове документ `in-review`, а в диапазоне есть кодовые коммиты с трейлером его
    спеки; лестница документа — in-review → approved → done → in-review. Без этого различения правило
    красило бы законный MR, который этот гейт и разматывает, и так же — многие обычные кодовые MR.

    Статус каждой ревизии читает `gates.doc_status_at` (тот же `gates.blob` плюс `sdd.status_of`), а не
    греп по диффу. `git log -G'status: approved'` обошёлся бы ОДНИМ вызовом и был бы неверен: строка
    `status: approved` встречается в ТЕЛЕ документов — спека может цитировать её в требовании, — и
    правило приняло бы цитату за гейт. Цена платится только там, где правило уже собралось ругаться: при
    гейтнутом статусе до этого вопроса не доходят вовсе."""
    from . import gates

    shas = [s for s in git("log", "--format=%H", rev, "--", rel, check=False).split() if s]
    return any(gates.doc_status_at(s, rel) in gates.GATE_STATUSES for s in shas)


def code_before_gate_problem(
    spec_ref: str, context: str | None, lease_target: str | None = None, status_src: sdd.DocSource | None = None
) -> Refusal | None:
    """Код при спеке, которой ещё не поставили gate2 — ОДИН ответчик, ДВА уровня по контексту.

    Локально (`commit-msg`) — ПРЕДУПРЕЖДЕНИЕ и `None`; в диапазоне (`commit-range`, его на каждом MR
    исполняет существующая джоба) — ОТКАЗ. Это не половинчатость, а разные вопросы. Локальный жёсткий
    запрет сломал бы законный порядок «красный тест до фикса в той же ветке», поэтому локально правило только
    предупреждает. Диапазон судит не отдельный коммит, а ветку целиком, и читает статус в её ГОЛОВЕ — то
    есть к моменту решения «вливать ли» гейт либо лежит в этой же ветке, либо его нет вовсе.

    Предупреждение САМОДОСТАТОЧНО: называет правило, найденный статус и следующий шаг и не ссылается на
    сборку проекта. Причина не стилистическая: CI проекта может не запускаться, то есть этот хук —
    ЕДИНСТВЕННАЯ проверка правила.

    Статус не прочитан (документа нет в этой ревизии, нет строки `status:`) — молчим: у вопроса
    «поставлен ли gate2» ответа нет, а отказ на НЕответе превратил бы отсутствие документа в правило о
    коде. За структуру документов спеки отвечает `validate`, и это названная граница, а не упущение."""
    if context not in STATUS_CONTEXTS:
        return None
    from . import gates  # gates импортирует hooks: импорт отложенный, как в `gate_commit_problem`

    rel = sdd.rel_to_repo(sdd.main_doc(sdd.SPECS_DIR / spec_ref))
    status = sdd.status_of((status_src or status_source(context)).read(rel) or "") or ""
    if not status or status in gates.GATE_STATUSES:
        return None
    if status == "dropped":
        # Для брошенной спеки предписанный шаг другой: гейта у неё не будет вовсе, поэтому «ревьюер ставит approved»
        # было бы неисполнимой инструкцией. Этот вход получает слабый уровень на ОБОИХ путях.
        parts = [
            tr(
                "core.hooks.code_before_gate_problem.1",
                "код при спеке {spec_ref}: её статус `dropped` — спека брошена, и гейта у неё не будет",
                spec_ref=spec_ref,
            ),
            lease_kind_remark(lease_target),
            tr(
                "core.hooks.code_before_gate_problem.2",
                "шаг: сошлитесь на спеку, которая её замещает, либо объявите шаг вне задачи трейлером `spec: none`",
            ),
        ]
    elif ever_gated(rel):
        # Гейт БЫЛ и документ законно возвращён — отказа здесь нет ни на одном уровне, потому что отказ
        # противоречил бы предписанному порядку разматывания (см. `ever_gated`).
        parts = [
            tr(
                "core.hooks.code_before_gate_problem.3",
                "код при спеке {spec_ref}: гейт у неё БЫЛ, а документ сейчас в `{status}` — значит его вернули законно "
                "(правка одобренного документа или код после gate4)",
                spec_ref=spec_ref,
                status=status,
            ),
            lease_kind_remark(lease_target),
            tr(
                "core.hooks.code_before_gate_problem.4",
                "шаг: пере-гейт обязан лечь в эту же ветку — ревьюер ставит `status: approved` заново после "
                "кода; отказа нет именно потому, что этот порядок и предписан",
            ),
        ]
    else:
        parts = [
            tr(
                "core.hooks.code_before_gate_problem.5",
                "код при спеке {spec_ref}: её статус `{status}`, gate2 ей не ставили ни разу",
                spec_ref=spec_ref,
                status=status,
            ),
            tr(
                "core.hooks.code_before_gate_problem.6",
                "правило «сначала гейт, потом код»: требования спеки принимает ревьюер, и до этого объём работы "
                "ещё может измениться",
            ),
            lease_kind_remark(lease_target),
        ]
        if context == "commit-range":
            parts.append(
                tr(
                    "core.hooks.code_before_gate_problem.7",
                    "шаг: гейт на требования {spec_ref} должен лежать в этой же ветке (ревьюер ставит `status: "
                    "approved`) — либо объявите шаг вне задачи трейлером `spec: none`",
                    spec_ref=spec_ref,
                )
            )
            return Refusal("code-before-gate2", "; ".join(p for p in parts if p))
        parts.append(
            tr(
                "core.hooks.code_before_gate_problem.8",
                "шаг: попросите gate2 на требования спеки — либо, если это шаг вне задачи (красный тест до фикса, правка "
                "инструментов), объявите его трейлером `spec: none`. Это предупреждение, а не отказ: коммит создаётся",
            )
        )
    print("[warn] " + "; ".join(p for p in parts if p), file=sys.stderr)
    return None


GATE_SUBJECT_RE = re.compile(r"^(gate[0-9+]*|registry|approve|review)\b[^\n]*:", re.IGNORECASE)
"""Тема гейт-коммита. Признак — несущая часть правила: `^gate[0-9]:` — самое естественное чтение — оставил бы без
защиты конституцию, архитектуру, реестр и двойные гейты. Допустимые формы: `gateN:`, `gate1:`, `gate2+gate3:`,
`gate registry:` (пробел вместо двоеточия после `gate`) и `review …:` режима approvals. СЛОВЕСНАЯ граница (`\\b`)
обязательна: без неё признак ловит `gates.py: …` и `gateway: …`. Темы слияний начинаются словом `Merge` и под признак
не попадают."""


def gate_commit_problem(message: str, files: list[str]) -> Refusal | None:
    """Гейт-коммит, меняющий что-то кроме строки `status:` гейтуемых документов.

    Живёт ЗДЕСЬ, а не в `check_message`, по двум причинам. Та выходит первой же строкой на docs-only
    коммите, а гейт-коммит именно docs-only — встроенная проверка молчала бы по построению. И та же
    `check_message` зовётся из `commit_range` для CI, где гейт-коммиты уже судит `sdd gates check`:
    дублировать судью в двух слоях значит получить две истины об одном.

    Только режим `mr`. В `approvals` законный гейт несёт запись `SDD/approvals/<target>.md` и
    перестроенные индексы ПО ПОСТРОЕНИЮ — их пишет сам `sdd approve` (дописывание записи плюс
    `write_indexes()` в том же вызове), — а шаблон даёт новому проекту именно `approvals`. Правило без
    проверки режима отказывало бы каждому гейту в режиме по умолчанию.

    Об «только статус» отвечает `gates.only_status_between`, тот же ответчик, что у записи гейта:
    он подставляет в оба текста одинаковую строку статуса и сравнивает. Блоб индекса читается тем же
    `gates.blob` с пустой ревизией (`git cat-file blob :<path>`), поэтому второго читателя блобов тоже не
    появляется. Импорт отложенный: `gates` импортирует `hooks`, и обратный импорт на уровне модуля был бы
    циклом."""
    subject = (message or "").lstrip().split("\n", 1)[0]
    if not GATE_SUBJECT_RE.match(subject) or sdd.gates_mode() != "mr":
        return None
    from . import gates

    for f in files:
        if not gates.GATE_DOC_RE.match(f):
            return Refusal(
                "gate-commit-foreign-path",
                tr(
                    "core.hooks.gate_commit_problem.1",
                    "гейт-коммит несёт путь, который не является гейтуемым документом: {f} — уберите его "
                    "из индекса (`git restore --staged {f}`) и закоммитьте гейт отдельно; гейт меняет "
                    "только строку `status:`",
                    f=f,
                ),
            )
        before, after = gates.blob("HEAD", f), gates.blob("", f)
        old, new = sdd.status_of(before), sdd.status_of(after)
        if new is None or new == old:
            return Refusal(
                "gate-commit-without-status-change",
                tr(
                    "core.hooks.gate_commit_problem.2",
                    "тема говорит о гейте, но статус {f} не менялся (сейчас `{value2}`): правка строки "
                    "`status:` в ТЕЛЕ документа сменой статуса не является",
                    f=f,
                    value2=new or "—",
                ),
            )
        if not gates.only_status_between(before, after):
            return Refusal(
                "gate-commit-not-status-only",
                tr(
                    "core.hooks.gate_commit_problem.3",
                    "гейт-коммит меняет в {f} не только строку `status:` ({value2} → {new}) — содержание "
                    "документа правит его owner отдельным коммитом, ревьюер не правит",
                    f=f,
                    value2=old or "—",
                    new=new,
                ),
            )
    return None


def commit_msg(path: str) -> int:
    message = Path(path).read_text(encoding="utf-8", errors="replace")
    if _merge_in_progress():  # merge-коммит: только его собственные файлы, как в commit-range
        files, context = _staged_merge_own_files(), "commit-msg-merge"
    else:
        files = [x.strip() for x in git("diff", "--cached", "--name-only", check=False).splitlines() if x.strip()]
        context = "commit-msg"
    # Проверка гейт-коммита идёт ПЕРВОЙ и отдельным ответчиком: `check_message` на docs-only коммите
    # выходит первой же строкой, а гейт-коммит именно docs-only. Путь отказа один — тот же
    # `trace_refusal` и та же печать ниже, поэтому второй ветки вывода не появляется.
    problem = gate_commit_problem(message, files) or check_message(
        message, files, exempt_prefixes(), require_lease(), context=context
    )
    if problem:
        # след пишется ПОСЛЕ того, как причина сформирована, и перед возвратом: поведение проверки от
        # записи не меняется, а неудача записи гасится внутри писателя
        trace_refusal(context, rule_of(problem))
        print(f"commit-msg: {problem}")
        return 1
    return 0


def commit_range(base: str) -> int:
    """Серверная проверка для CI (MR): каждый коммит с кодом в диапазоне base..HEAD."""
    base = (
        base
        or os.environ.get("CI_MERGE_REQUEST_DIFF_BASE_SHA")
        or f"origin/{os.environ.get('CI_MERGE_REQUEST_TARGET_BRANCH_NAME') or 'main'}"
    )
    ensure_range(base, "HEAD")
    cfg = config_at(base)  # правила [hooks] базы, а не головы MR: правка sdd.toml в диапазоне не освобождает свой код
    prefixes, need_lease = exempt_prefixes(cfg), require_lease(cfg)
    shas = [s for s in git("rev-list", "--no-merges", f"{base}..HEAD").split() if s]
    merges = [s for s in git("rev-list", "--merges", f"{base}..HEAD").split() if s]
    if not shas:
        print(
            tr(
                "core.hooks.commit_range.1",
                "[warn] commit-range: диапазон {value1}..HEAD пуст — проверять нечего",
                value1=base[:12],
            )
        )
    # Источник статуса спек поднимается ОДИН раз на весь диапазон: кеш путей живёт ВНУТРИ экземпляра
    # `RevisionSource`, поэтому экземпляр на каждый коммит означал бы `git show` на каждый
    # кодовый коммит вместо одного на спеку. Ревизия — ГОЛОВА диапазона, та же, что судит `commit_range`.
    status_src = sdd.RevisionSource("HEAD")
    bad: list[str] = []
    for sha in merges:  # код, внесённый самим merge-коммитом (evil merge, commit-tree), — как у кодового коммита
        own = merge_own_files(sha)
        if own:
            problem = check_message(
                git("log", "-1", "--format=%B", sha),
                own,
                prefixes,
                need_lease,
                context="commit-range",
                commit=sha,
                base=base,
                status_src=status_src,
            )
            if problem:
                bad.append(
                    tr(
                        "core.hooks.commit_range.2",
                        "{value1}: merge-коммит со своими файлами ({value2}{value3}): {problem}",
                        value1=sha[:8],
                        value2=", ".join(own[:3]),
                        value3=" …" if len(own) > 3 else "",
                        problem=problem,
                    )
                )
    for sha in shas:
        message = git("log", "-1", "--format=%B", sha)
        files = [f for f in git("show", "--name-only", "--pretty=format:", sha).splitlines() if f.strip()]
        problem = check_message(
            message, files, prefixes, need_lease, context="commit-range", commit=sha, base=base, status_src=status_src
        )
        if problem:
            bad.append(f"{sha[:8]}: {problem}")
        bad.extend(
            tr(
                "core.hooks.commit_range.3",
                "{value1}: {p}: ADR неизменяем ({value3}) — уточнение: sdd adr amend; новое решение: supersede",
                value1=sha[:8],
                p=p,
                value3="; ".join(v),
            )
            for p, v in adr_violations_in_commit(sha)
        )
        try:  # владелец строки реестра: автор коммита известен из git (%an) — предупреждение, не нарушение
            registry_rel = sdd.registry_doc().relative_to(sdd.REPO).as_posix()
            diff = git("show", "--format=%an", "--unified=0", sha, "--", registry_rel, check=False)
            author = diff.splitlines()[0].strip() if diff.strip() else ""
            for w in registry_owner_warnings(diff, author):
                print(f"[warn]  {sha[:8]}: {w}")
        except Exception:
            pass
    for b in bad:
        print(f"[ERROR] {b}")
    hint = stale_base_hint(base) if bad else None
    if hint:
        print(f"[warn] {hint}")
    print(
        tr(
            "core.hooks.commit_range.4",
            "commit-range {value1}..HEAD: коммитов {len}, нарушений {len_2}",
            value1=base[:12],
            len=len(shas),
            len_2=len(bad),
        )
    )
    return 1 if bad else 0


def registry_rows_by_sign(diff: str) -> tuple[list[str], list[str]]:
    """ID ресурсов из ДОБАВЛЕННЫХ и из УДАЛЁННЫХ строк таблицы реестра — отдельными списками.

    Единственный разбор диффа реестра: `registry_rows_changed` сводит обе половины в один список, а
    `registry_owner_warnings` по разнице различает СОЗДАНИЕ строки и ПРАВКУ существующей.
    Второго разбора не заводится: иначе два читателя
    одного диффа однажды разойдутся в том, что считать строкой таблицы."""
    added: list[str] = []
    removed: list[str] = []
    for line in diff.splitlines():
        if line[:1] not in ("+", "-") or line[:3] in ("+++", "---"):
            continue
        row = line[1:].strip()
        if not row.startswith("|") or sdd.is_unfilled(row):
            continue
        cells = sdd.table_cells(row) or []  # единственный разборщик строк таблиц
        if not cells or not sdd.is_resource_id(cells[0]):
            continue
        bucket = added if line[:1] == "+" else removed
        if cells[0] not in bucket:
            bucket.append(cells[0])
    return added, removed


def registry_rows_changed(diff: str) -> list[str]:
    """ID ресурсов из добавленных/удалённых строк таблицы реестра в unified diff (`+`/`-`, не заголовки `+++`/`---`)."""
    added, removed = registry_rows_by_sign(diff)
    ids = list(added)
    for rid in removed:
        if rid not in ids:
            ids.append(rid)
    return ids


def registry_owner_warnings(diff: str, author: str) -> list[str]:
    """Warn о правке и о создании строки реестра не её владельцем. Автор берётся из git —
    в `commit-range` это `%an` коммита, в `pre-commit` — `git config user.name`; без git-контекста проверки нет."""
    from .approve import normalize_person

    if not author:
        return []
    registry = sdd.resource_registry()
    who = normalize_person(author)
    added, removed = registry_rows_by_sign(diff)
    out: list[str] = []
    for rid in registry_rows_changed(diff):
        owner = normalize_person(registry.get(rid, {}).get("owner", ""))
        if not owner or who == owner or who.startswith(owner + "-"):
            continue
        # Создание строки и правка существующей — РАЗНЫЕ действия, и шапка реестра говорит о них
        # по-разному: создать строку для ресурса с чужим владельцем обязан автор спеки
        # («New resource → add a registry row first» в AGENTS.md), а слово «правит» верно только о правке.
        # Различитель в диффе один: у правленой строки есть парная `-` по тому же ресурсу.
        if rid in removed:
            out.append(
                tr(
                    "core.hooks.registry_owner_warnings.1",
                    "строку ресурса {rid} правит не её владелец ({owner}): автор {value3}",
                    rid=rid,
                    owner=registry[rid]["owner"],
                    value3=author.strip(),
                )
            )
        else:
            out.append(
                tr(
                    "core.hooks.registry_owner_warnings.2",
                    "строку ресурса {rid} создаёт не её владелец ({owner}): автор {value3} — это законно, и названный "
                    "владелец подтверждает согласие гейтом реестра",
                    rid=rid,
                    owner=registry[rid]["owner"],
                    value3=author.strip(),
                )
            )
    return out


def adr_violations_in_commit(sha: str) -> list[tuple[str, list[str]]]:
    """ADR, которые коммит меняет вне append-only правила: [(путь, [нарушения])] относительно
    первого родителя; корневой коммит и новые ADR — свободны; удаление ADR — нарушение. Ошибки git — GitError (fail-closed)."""
    from .adr import adr_change_violations

    adr_rel = sdd.ADR_DIR.relative_to(sdd.REPO).as_posix()
    if git("rev-list", "--parents", "-n", "1", sha).split()[1:] == []:
        return []
    out: list[tuple[str, list[str]]] = []
    for line in git("diff", "--name-status", "--no-renames", f"{sha}^", sha, "--", adr_rel).splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        status, path = parts[0].strip(), parts[-1].strip()
        if status.startswith("A") or Path(path).name in ("INDEX.md", "TEMPLATE.md") or not path.endswith(".md"):
            continue
        if status.startswith("D"):
            out.append(
                (
                    path,
                    [
                        tr(
                            "core.hooks.adr_violations_in_commit.1",
                            "ADR удалён — решение помечается Superseded, файл остаётся",
                        )
                    ],
                )
            )
            continue
        bad = adr_change_violations(git("show", f"{sha}^:{path}"), git("show", f"{sha}:{path}"))
        if bad:
            out.append((path, bad))
    return out


def post_commit() -> int:
    """journal.md здесь не пишется: строки коммитов дописывает интегратор на main
    (`sdd task done` / `sdd approve gate4` / `sdd task journal`) в свой docs-коммит — второй коммит агенту не нужен."""
    try:
        files = [f for f in git("show", "--name-only", "--pretty=format:", "HEAD").splitlines() if f.strip()]
    except Exception:
        return 0
    release_slug_leases(files)  # коммит новой спеки — docs-only, без трейлера spec:
    return 0


def on_default_branch(cwd: str | None = None) -> bool:
    """HEAD стоит на default-ветке — той, что называет `default_branch()` (`origin/HEAD`, без него `main`/`master`).

    Не литерал имён main/master: он врал бы в обе стороны — False на
    default-ветке `trunk` (отказ ingest «HEAD не на default-ветке ('trunk')» стоя на ней, уборка slug-лиз в хуке
    не шла бы никогда) и True на `main`, которая default-веткой не является. Оторванный HEAD и пустой ответ git —
    False.

    Имя ветки читается СИМВОЛИЧЕСКОЙ ССЫЛКОЙ HEAD (`symbolic-ref --quiet --short`), а не `rev-parse --abbrev-ref`: на
    ветке без единого коммита (`git init -b main`, шаг 0 README) тот отвечает `HEAD` с ошибкой, и голая default-ветка
    читалась бы оторванным HEAD — ingest отказал бы «HEAD не на default-ветке», стоя на ней. У оторванного HEAD
    символической ссылки нет: ответ пустой, то есть False."""
    head = git("symbolic-ref", "--quiet", "--short", "HEAD", check=False, cwd=cwd).strip()
    return bool(head) and head == default_branch(cwd)


def release_merged_slug_leases(svc, dry_run: bool = False) -> list[str]:
    """Отбор без условия ветки: slug-lease спек, чьи каталоги есть в дереве чекаута,
    снимаются (при `dry_run` — только называются); ответ — id спек. Исключения координации НЕ глотаются: пост-merge
    половина (`taskcmd._finish`) пишет их в `slug_release_error`, а хук-обёртка `release_slug_leases` — best-effort.
    Лиза, которую сервис не снял (истекла или снята между list и release), — пропуск, не ошибка."""
    released: list[str] = []
    for lease in svc.list(prefix="slug:"):
        sid = lease["target"][len("slug:") :]
        if not (sdd.SPECS_DIR / sid).is_dir():
            continue  # спеки нет в дереве main — черновик в работе: резерв держит slug от второго агента
        if not dry_run:
            out = svc.release(lease["lease_id"], "done", note="spec merged into main", force=True, by="integrator")
            if isinstance(out, dict) and out.get("ok") is False:
                continue
        released.append(sid)
    return released


def release_slug_leases(files: list[str] | None = None) -> None:
    """Спека попала в main (коммит или merge интегратором, в т.ч. fast-forward через post-merge) → резерв `slug:<id>`
    больше не нужен: снимаются slug-lease всех спек, чьи каталоги есть на main (best-effort, любой holder). Серверное
    влитие снимает их пост-merge половиной (`taskcmd._finish`) тем же отбором."""
    # Предупреждение (`warn=True`) нужно: по критерию из докстринга `coord_dsn` «не снята лиза» — это смена ИСХОДА, и здесь
    # исход именно такой: при неразрешённом DSN slug-лизы влитых спек
    # остаются висеть, а следующий агент получит «slug занят» без подсказки, что уборка не
    # состоялась. Шаг идёт только на default-ветке, то есть предупреждение не попадает в коммиты
    # задачных веток: `on_default_branch()` вычисляется первым.
    # With a remote, integrate verifies the shared branch before releasing reservations.
    if not on_default_branch() or git("remote").strip() or not sdd.coord_dsn(warn=True):
        return  # резерв slug живёт до merge в main: второй агент не создаст ту же спеку в своём worktree
    svc = None
    try:
        from ..coord.service import CoordService

        svc = CoordService.from_env()
        for sid in release_merged_slug_leases(svc):
            print(tr("core.hooks.release_slug_leases.1", "slug-lease освобождена: slug:{sid}", sid=sid))
    except Exception:
        pass  # локальный хук — best-effort: коммит или merge уже сделан
    finally:
        if svc is not None:  # соединение уборки — её, а не процесса хука
            try:
                svc.store.close()
            except Exception:
                pass


def post_merge() -> int:
    """post-merge (в т.ч. fast-forward, когда post-commit не срабатывает): slug-lease спек, попавших в main."""
    try:
        release_slug_leases()
    except Exception:
        pass
    return 0


GIT_HOOKS = ("pre-commit", "commit-msg", "post-commit", "post-merge")


def hook_refusal(which: str) -> str:
    """'' — хук может работать; иначе — причина отказа с починкой. Без SDD-корня проверять нечем, и молча пропустить
    коммит значило бы закрыть глаза: названы путь поиска и `sdd init`. Для четырёх git-хуков `core.hooksPath`
    обязан указывать на `githooks` (`prereq.hooks_path_problem`): иначе хук запущен в обход настройки проекта,
    и следующий коммит пройдёт без проверки. `commit-range` — джоб CI, а не git-хук."""
    if not (sdd.ROOT / "AGENTS.md").exists():
        return tr(
            "core.hooks.hook_refusal.1",
            "SDD-корень не найден: искали SDD/AGENTS.md вверх от {value1} (или по SDD_ROOT) — проверка не выполнена. "
            "Создайте проект: sdd init, или задайте SDD_ROOT",
            value1=Path.cwd().as_posix(),
        )
    if which in GIT_HOOKS:
        return prereq.hooks_path_problem(sdd.REPO)
    return ""


def run(args) -> int:
    sdd.setup_stdout()
    refusal = prereq.problem() or hook_refusal(args.which)  # предпосылки — до любой проверки
    if refusal:
        print(f"[ERROR] hook {args.which}: {refusal}")
        return 1
    try:
        if args.which == "pre-commit":
            return pre_commit()
        if args.which == "commit-msg":
            if not args.file:
                print(tr("core.hooks.run.1", "hook commit-msg: не передан путь к сообщению коммита"))
                return 1
            return commit_msg(args.file)
        if args.which == "commit-range":
            return commit_range(args.file or "")
        if args.which == "post-merge":
            return post_merge()
        return post_commit()
    except (GitMissing, GitError) as exc:
        # git, отказавший на самой возможности (версию не удалось сверить заранее), называется тем же
        # сообщением о пороге, а не текстом git про неизвестный аргумент. Только отказ на ОПЦИИ: иной сбой
        # того же вызова (битый sha, нет объекта) — не устаревший git, и его текст остаётся как есть.
        if re.search(r"(?i)(unrecognized|unknown)[^\n]*--remerge-diff", str(exc)):
            found = ".".join(str(x) for x in prereq.git_version() or ()) or tr(
                "core.hooks.run.2", "версия не определена"
            )
            print(f"[ERROR] {prereq.git_feature_problem(found)}")
        else:
            print(f"[ERROR] {exc}")
        return 1


def register(sub) -> None:
    p = sub.add_parser(
        "hook",
        help=tr(
            "core.hooks.register.1",
            "git-хуки: pre-commit | commit-msg <file> | post-commit | commit-range <base> (CI)",
        ),
    )
    p.add_argument("which", choices=["pre-commit", "commit-msg", "post-commit", "post-merge", "commit-range"])
    p.add_argument(
        "file",
        nargs="?",
        help=tr("core.hooks.register.2", "commit-msg: файл сообщения; commit-range: базовый коммит/ветка"),
    )
    p.set_defaults(func=run)
