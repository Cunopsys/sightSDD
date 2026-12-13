"""Воркер очереди влития: rebase на базу заявки → прогон гейтов → fast-forward.

Почему не `sdd integrate`: та команда — ритуал интегратора. Она требует, чтобы HEAD была default-веткой,
а дерево чистым, делает merge-коммит, затем `validate --fix`, `task done` по трейлерам `Lease:`, строки
журнала, docs-коммит и событие `merged`. Воркеру нужен другой шаг и другие отказы: перебазировать голову
заявки на актуальную базу, прогнать гейты и довести ветку fast-forward'ом. Переиспользуется то, что
действительно общее: `hooks.ensure_range` и `gates.*`.

Вердикт гейта хранится ДАННЫМИ, а не кодом возврата: `gates.check` печатает и отдаёт int, а очередь
кладёт `gate_result` в заявку. Разбирать его потом из текста лога нельзя: вердикт из текста — уже не данные;
поэтому счётчики и список нарушений собираются здесь теми же ответчиками, что у
`check`, и ни один из них не дублируется.

Три шага разделены намеренно: база от именованного ref `<remote>/main` после fetch,
перештамповка строк evidence после rebase и полная проверка перехода «готово к влитию» — лиза
жива, голова совпадает, гейт зелёный. У каждого шага отдельное условие успеха.
"""

from __future__ import annotations

import os
import subprocess

from ..core.hooks import (
    GitError,
    GitMissing,
    default_branch,
    fetch_default,
    range_base,
    remote_base_sha,
)
from ..i18n import Languages, doc_text, languages, tr, using

CONFLICT = "conflict"
GATES_RED = "gates_red"
NOT_FF = "base_moved"
GIT_BROKEN = "git_error"
NO_REMOTE_BASE = "no_remote_base"
REMOTE_AHEAD = "remote_ahead"
EVIDENCE_LOST = "evidence_not_in_history"
EVIDENCE_CODE_CHANGED = "evidence_code_changed"
EVIDENCE_WITHOUT_FINGERPRINT = "evidence_without_fingerprint"
TRANSFER_REFUSALS = {
    "code_changed": EVIDENCE_CODE_CHANGED,
    "no_fingerprint": EVIDENCE_WITHOUT_FINGERPRINT,
    "fingerprint_error": GIT_BROKEN,
}
"""Отказ переноса штампа (`kind` ответа `amend_evidence_sha`) → код ответа воркера. Строки прогона нет вовсе — не
отказ переноса, а `EVIDENCE_LOST`: различать их обязан код, а не текст."""


def restamp_evidence(spec: str, cwd: str | None = None) -> dict:
    """Перештамповать строки прогонов на новую голову после rebase.

    Тем же ответчиком, что `sdd task evidence --amend-sha` — `taskcmd.amend_evidence_sha`: второй
    реализации правила «строка прогона называет коммит, на котором гонялось» быть не должно.

    Две вещи, которые здесь легко сделать неправильно:
    1. `amend_evidence_sha` только ПИШЕТ journal.md и ничего не коммитит. Влить после него, не
       закоммитив журнал, значит влить дерево без нового штампа — `sdd dod` покраснеет уже на main,
       ровно тот отказ, который перештамповка и предотвращает. Поэтому правка коммитится здесь же.
    2. Свежесть спрашивается у рабочего дерева (`evidence_freshness` без src), а не у ревизии:
       `RevisionSource` читает документы через `git show <rev>:<path>` и вернул бы журнал ДО правки,
       то есть ответ про вчерашнее дерево (плюс тот же вызов упирается в MAX_PATH на длинных путях).

    Коммит журнала — docs-only, трейлеров не требует (`hooks.check_message`), и «последним кодовым»
    стать не может: `last_code_commit` считает кодом только пути вне doc_prefixes."""
    from ..core import common as sdd_common
    from ..core.approve import evidence_required
    from ..core.taskcmd import amend_evidence_sha
    from ..core.validate import evidence_freshness

    suites = evidence_required(spec) or ["unit"]
    out = amend_evidence_sha(spec)
    if "error" in out:
        # Перенос отказан: код спеки после прогона другой, строку не с чем сверить или отпечаток не снят — заявка не
        # вливается, и причина названа своим кодом. Строки прогона нет вовсе — это не «прогон потерялся при
        # rebase», и путать их нельзя.
        reason = TRANSFER_REFUSALS.get(out.get("kind", ""), EVIDENCE_LOST)
        return {"ok": False, "reason": reason, "detail": out["error"], "amended": False}
    if out.get("amended"):
        add = _git("add", "--", f"{sdd_common.sdd_prefix()}specs/{spec}/journal.md", cwd=cwd)
        if add.returncode != 0:
            return {"ok": False, "reason": GIT_BROKEN, "detail": (add.stderr or add.stdout).strip()[:300]}
        # обычный коммит, с хуками: docs-only трейлеров не требует (hooks.check_message), а обходить
        # проверки ради удобства воркера нельзя — влитие и так спорный момент, чтобы ещё и без хуков
        msg = doc_text(
            "coord.worker.restamp_evidence.1",
            "docs({spec}): evidence — перештамповка строк прогонов после rebase очередью",
            spec=spec,
        )
        com = _git("commit", "-m", msg, cwd=cwd)
        if com.returncode != 0:
            return {"ok": False, "reason": GIT_BROKEN, "detail": (com.stderr or com.stdout).strip()[:300]}
    res = evidence_freshness(sdd_common.SPECS_DIR / spec, tuple(suites))
    if res["kind"] != "ok":
        return {
            "ok": False,
            "reason": EVIDENCE_LOST,
            "detail": res["message"][:300],
            "kind": res["kind"],
            "amended": bool(out.get("amended")),
        }
    return {"ok": True, "amended": bool(out.get("amended")), "line": out.get("line", "")}


def current_base(cwd: str | None = None, fetch: bool = True) -> str:
    """База диапазона: SHA именованного ref `<remote>/<default>` ПОСЛЕ fetch.

    Не локальная `main` (в агентском чекауте она отстаёт, и диапазон врёт) и не `FETCH_HEAD` (он общий
    на репозиторий: параллельный fetch другого воркера подменил бы базу под ногами). `fetch=False` —
    для вызовов, где сеть уже сделана шагом выше."""
    if fetch:
        fetch_default(cwd=cwd)
    return remote_base_sha(cwd=cwd)


def gate_result(base: str, head: str) -> dict:
    """Вердикт гейта как данные: счётчики диапазона и список нарушений.

    Те же ответчики, что у `gates.check` (`commits`, `parse_status_changes`, `final_status_changes`,
    `violations`), — второй реализации правил приёмки здесь нет и быть не должно."""
    from ..core import gates

    # default-ветка могла уйти вперёд между fetch и прогоном: база — общий предок, и она ВОЗВРАЩАЕТСЯ
    # наружу, чтобы `process` записал в заявку ту базу, против которой реально шли проверки.
    # Подменять `base` до `rebase_onto` нельзя: перебазировать надо на настоящую голову remote.
    base, requested = range_base(base, head)
    cs = gates.commits(base, head)
    changes = gates.parse_status_changes(base, head)
    final = gates.final_status_changes(base, head)
    bad = gates.violations(changes, final, base=base, cs=cs, head=head)
    gate_commits = [c for c in changes if c.new in gates.GATE_STATUSES]
    return {
        "ok": not bad,
        "commits": len(cs),
        "status_changes": len(changes),
        "documents": len(final),
        "gates": len(gate_commits),
        "base": base,
        "requested_base": requested,  # None — подмены не было; иначе названа запрошенная база
        "violations": bad[:20],
    }  # хвост длинного списка режется: причина нужна, а не том


def _git(*args: str, cwd: str | None = None) -> subprocess.CompletedProcess:
    """git без check: воркеру нужен код возврата и текст, а не исключение на каждый конфликт.

    Код возврата обязан СУДИТЬ вызывающий, и это не стилистическое пожелание: `stdout` пустой при
    неудаче ничем не отличается от пустого ответа удачной команды, поэтому чтение одного `stdout`
    превращает сбой в правдоподобный результат: чтение `rev-parse` одним `stdout` приняло бы сбой за
    «голова пустая» — то есть за успех.
    Головы читаются через `read_head`, где проверка одна на всех."""
    # Текст отказа дочернего хука Git может стать общей причиной отклонения заявки.
    return subprocess.run(
        ["git", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=600,
        cwd=cwd,
        env={**os.environ, "SDD_LANG": languages().project},
    )


def read_head(cwd: str | None = None, rev: str = "HEAD") -> dict:
    """Прочитать sha и судить код возврата: ответ — либо `{ok, head}`, либо отказ с причиной.

    Пустая голова не бывает законным ответом: `rev-parse HEAD` в репозитории с коммитами всегда печатает
    sha, поэтому пустота означает ровно «команда не выполнилась». Отказ НЕ несёт поля `head`: называть
    голову, которую не прочитал, — та же ложь, что `ok` с пустой строкой, только тише."""
    p = _git("rev-parse", rev, cwd=cwd)
    sha = p.stdout.strip()
    if p.returncode != 0 or not sha:
        return {
            "ok": False,
            "reason": GIT_BROKEN,
            "detail": f"rev-parse {rev}: rc {p.returncode}, "
            f"{(p.stderr or p.stdout).strip()[:200] or tr('coord.worker.read_head.empty', 'пустой вывод без ошибки')}",
        }
    return {"ok": True, "head": sha}


def rebase_onto(base: str, head_sha: str, cwd: str | None = None) -> dict:
    """Перебазировать голову заявки на базу. Конфликт воркер не «чинит»: он останавливает заявку и
    зовёт интегратора, а дерево возвращает в исходное состояние (`rebase --abort`).

    Работа идёт в отсоединённой голове: ветка заявки не переписывается под ногами у автора, пока
    воркер только проверяет."""
    co = _git("checkout", "--detach", head_sha, cwd=cwd)
    if co.returncode != 0:
        return {"ok": False, "reason": GIT_BROKEN, "detail": (co.stderr or co.stdout).strip()[:300]}
    reb = _git("rebase", base, cwd=cwd)
    if reb.returncode != 0:
        files = [
            f.strip() for f in _git("diff", "--name-only", "--diff-filter=U", cwd=cwd).stdout.splitlines() if f.strip()
        ]
        _git("rebase", "--abort", cwd=cwd)
        return {"ok": False, "reason": CONFLICT, "files": files, "detail": (reb.stderr or reb.stdout).strip()[:300]}
    got = read_head(cwd)
    if not got["ok"]:
        return got  # голова после rebase не прочитана: что перебазировано — неизвестно
    return {"ok": True, "head": got["head"], "rebased": got["head"] != head_sha}


def fast_forward(branch: str, new_head: str, cwd: str | None = None) -> dict:
    """Влитие без merge-коммита: `merge --ff-only`. Если ff невозможен, база ушла вперёд с момента
    прогона — заявку надо перепрогнать, а не «дожать» merge-коммитом: иначе влитое дерево окажется
    не тем, на котором были зелёные гейты."""
    co = _git("checkout", branch, cwd=cwd)
    if co.returncode != 0:
        return {"ok": False, "reason": GIT_BROKEN, "detail": (co.stderr or co.stdout).strip()[:300]}
    mg = _git("merge", "--ff-only", new_head, cwd=cwd)
    if mg.returncode != 0:
        return {"ok": False, "reason": NOT_FF, "detail": (mg.stderr or mg.stdout).strip()[:300]}
    # влитие состоялось, но доложить его нечем, если голову не прочитали: отказ, а не `ok` с пустой
    # строкой — заявка с пустым `merged` sha не отвечает на вопрос «что именно уехало в main»
    return read_head(cwd)


LEASE_DEAD = "lease_dead"
HEAD_MOVED = "head_moved"
NO_SOURCE_BRANCH = "no_source_branch"


def ready_to_merge(
    svc, mr: dict, source_branch: str | None = None, gate: dict | None = None, cwd: str | None = None
) -> dict:
    """Проверка перехода «готово к влитию» состоянием, а не текстом.

    Три условия, каждое со своей причиной отказа: лиза жива, голова ветки совпадает с `head_sha`
    заявки, гейт зелёный. Порядок важен для внятности отказа — сначала то, что делает заявку
    беспредметной (мёртвая лиза), потом расхождение головы, потом вердикт гейта.

    `source_branch` — параметр, а не поле заявки: ветку в строке не храним, и выдумывать её из `spec`
    нельзя (ветки зовутся по-разному: `spec/<id>-impl`, `/impl`, `-rev1`). Ветка не названа — этот
    вопрос не задаётся; проверка головы остаётся за `expected_head` в переходе `merged`, где её
    делает бэкенд под lock'ом."""
    lease_id = mr.get("lease_id")
    if lease_id and not svc.lease_alive(lease_id):
        return {
            "ok": False,
            "reason": LEASE_DEAD,
            "detail": tr(
                "coord.worker.ready_to_merge.1",
                "лиза {value1} не жива — работа за заявкой никем не держится",
                value1=str(lease_id)[:8],
            ),
        }
    if source_branch:
        # rc≠0 здесь означает «ветки нет», и это ОТДЕЛЬНЫЙ отказ, а не молчаливый пропуск
        # проверки головы: иначе «ветка не та» и «ветки нет» слились бы в «совпало», и
        # заявка уходила бы вливать голову, которую никто не подтвердил
        p = _git("rev-parse", "--verify", "--quiet", f"{source_branch}^{{commit}}", cwd=cwd)
        tip = p.stdout.strip()
        if p.returncode != 0 or not tip:
            return {
                "ok": False,
                "reason": NO_SOURCE_BRANCH,
                "detail": tr(
                    "coord.worker.ready_to_merge.2",
                    "ветка {source_branch} не читается: rc {returncode} — подтвердить голову заявки нечем",
                    source_branch=source_branch,
                    returncode=p.returncode,
                ),
            }
        if tip != mr["head_sha"]:
            return {
                "ok": False,
                "reason": HEAD_MOVED,
                "detail": tr(
                    "coord.worker.ready_to_merge.3",
                    "ветка {source_branch}: {value2}, в заявке {value3} — проверяли не то дерево, которое вливаем",
                    source_branch=source_branch,
                    value2=tip[:8],
                    value3=mr["head_sha"][:8],
                ),
            }
    if gate is not None and not gate.get("ok"):
        return {"ok": False, "reason": GATES_RED, "detail": "; ".join(gate.get("violations", [])[:3])}
    return {"ok": True}


def attempt_key(svc, mr_id: str, state: str, mr: dict) -> str:
    """Имя ПОПЫТКИ перехода, а не заявки.

    Хранилище кеширует ответ на операцию по ключу идемпотентности (`store._idem`).
    Ключ вида `mr:<id>:tested` позволил бы второму воркеру получить чужой успех проверки,
    а при повторе после reclaim хранилище вернуло бы старый ответ вместо нового перехода.
    Ключ различает попытки по трём признакам:

    * `mr_id` и `state` — какая заявка и куда;
    * `attempts` строки — какой это заход; счётчик растёт на ребре обратно в `enqueued`, поэтому повтор
      после reclaim получает другой ключ и делает настоящий переход;
    * `holder` сервиса — КТО пытается. Без него два воркера одного захода неотличимы, и кэш отдаёт
      проигравшему чужой успех: в этом и состоит дефект, а не в том, что переход зовут дважды.

    `svc.holder` спрашивается без `getattr`-умолчания намеренно: сервис без личности сложил бы попытки
    двух воркеров в один ключ — ровно тот отказ, который здесь лечится, только молча.

    Что остаётся от идемпотентности: повтор того же шага тем же воркером в пределах того же захода
    получает свой прежний ответ, и второго перехода не будет. Перезапуск джоба в СВЕЖЕМ чекауте — другая
    сессия, то есть другой holder и другая попытка; второго перехода не будет и там, но отказ придёт от
    машины состояний (`state_moved`/`bad_edge`), а не из кэша — громко, а не чужим успехом.
    """
    return f"mr:{mr_id}:{state}:{mr['attempts']}:{svc.holder}"


def current_point(cwd: str | None = None) -> dict:
    """Где дерево СТОЯЛО до прохода: имя ветки или sha отсоединённой головы.

    Спрашивается один раз, в начале, потому что вернуть дерево можно только туда, где оно было.
    `rebase --abort` для этого не годится: он чинит ПРЕРВАННЫЙ rebase, а здесь rebase завершился
    успешно, и возвращать надо отсоединённую голову и коммит перештамповки."""
    p = _git("symbolic-ref", "--short", "--quiet", "HEAD", cwd=cwd)
    branch = p.stdout.strip()
    if p.returncode == 0 and branch:
        return {"ok": True, "point": branch, "detached": False}
    got = read_head(cwd)
    if not got["ok"]:
        return got
    return {"ok": True, "point": got["head"], "detached": True}


def restore_tree(start: dict, expect_head: str, cwd: str | None = None) -> dict:
    """Вернуть дерево очереди туда, где оно стояло до прохода: ни сиротского коммита, ни detached.

    Разрушительный шаг (`checkout --force`) защищён ДОКАЗАТЕЛЬСТВОМ собственности: сначала читается
    HEAD, и если она не та, что оставил этот проход, дерево держит кто-то другой — ответ `not_ours`, и
    не делается ничего. Без этой проверки один неудачный проход очереди ронял бы чужую работу, а в
    модульном наборе — рабочее дерево, в котором набор запустили. `not_ours` бывает и штатно: отказ
    `base_moved` приходит после того, как `fast_forward` уже перешёл на ветку влития, то есть дерево
    не в detached и возвращать нечего.

    Неудача возврата не подменяет причину отказа: она возвращается данными и кладётся в ответ прохода
    ключом `restored`, а `reason` остаётся тем, из-за чего проход отказал."""
    if not start.get("ok") or not expect_head:
        return {"ok": False, "reason": "no_start_point"}
    try:
        got = read_head(cwd)
        if not got["ok"]:
            return got
        if got["head"] != expect_head:
            return {"ok": False, "reason": "not_ours", "head": got["head"], "expected": expect_head}
        co = _git("checkout", "--force", start["point"], cwd=cwd)
        if co.returncode != 0:
            return {"ok": False, "reason": GIT_BROKEN, "detail": (co.stderr or co.stdout).strip()[:300]}
    except OSError as exc:  # git недоступен: отказ прохода важнее неудачи возврата
        return {"ok": False, "reason": GIT_BROKEN, "detail": str(exc)[:200]}
    return {"ok": True, "point": start["point"]}


def _reject(
    svc, mr_id: str, reason: str, detail: str = "", gate: dict | None = None, *, mr: dict, seen_state: str
) -> dict:
    """Отказ — состояние с причиной, а не сообщение интегратору. Ключ идемпотентности свой у каждого
    перехода: все переходы идут одной операцией `mr_transition`, и общий ключ вернул бы сохранённый
    ответ первого перехода вместо применения второго (C8/C23).

    `mr` и `seen_state` — строка заявки и состояние, которое воркер ВИДЕЛ к этому моменту: `rejected`
    достижим и из `enqueued`, и из `tested`, поэтому предусловие называется явно, а не угадывается."""
    out = svc.mr_transition(
        mr_id,
        "rejected",
        gate_result=gate,
        reason=f"{reason}: {detail}"[:300],
        idempotency_key=attempt_key(svc, mr_id, "rejected", mr),
        expected_state=seen_state,
    )
    return {"ok": False, "reason": reason, "detail": detail, "transition": out}


def process(
    svc, mr_id: str, branch: str | None = None, cwd: str | None = None, source_branch: str | None = None
) -> dict:
    """Один проход очереди по одной заявке: rebase → гейты → fast-forward.

    Красный гейт и конфликт останавливают заявку в состоянии `rejected` с причиной — интегратор
    подключается только к ним. Зелёный путь не требует ни одного сообщения."""
    # Причины отказов и результат гейта сохраняются вместе с заявкой и видны всей команде.
    project = languages().project
    with using(Languages(project, project)):
        return _process(svc, mr_id, branch, cwd, source_branch)


def _process(svc, mr_id, branch, cwd, source_branch):
    mr = svc.mr_get(mr_id)
    if mr is None:
        return {"ok": False, "reason": "unknown", "id": mr_id}
    if mr["state"] != "enqueued":
        return {"ok": False, "reason": "bad_state", "state": mr["state"], "id": mr_id}
    # состояние, которое воркер ВИДЕЛ: уходит в `expected_state` каждого перехода, чтобы отказ при
    # чужом переходе назывался `state_moved`, а не применялся к строке, которой воркер уже не видел
    seen = mr["state"]
    # лиза спрашивается ДО любой git-операции — она не зависит от дерева: иначе мёртвая лиза, замеченная после
    # rebase и КОММИТА перештамповки, оставила бы в дереве сиротский коммит и отсоединённую голову.
    # Повторная проверка перед влитием
    # остаётся на месте: лиза может истечь за время прогона.
    lease_id = mr.get("lease_id")
    if lease_id and not svc.lease_alive(lease_id):
        return _reject(
            svc,
            mr_id,
            LEASE_DEAD,
            tr(
                "coord.worker.process.1",
                "лиза {value1} не жива — работа за заявкой никем не держится",
                value1=str(lease_id)[:8],
            ),
            mr=mr,
            seen_state=seen,
        )
    # куда возвращать дерево, если проход откажет: спрашивается ПОСЛЕ лизы, потому что
    # вопрос о лизе дерева не касается
    start = current_point(cwd)
    # база — именованный ref <remote>/<default> после fetch, а НЕ base_sha, записанный при постановке:
    # за время ожидания в очереди remote почти наверняка ушёл вперёд, и проверять надо против него
    base = current_base(cwd)
    if not base:
        return _reject(
            svc,
            mr_id,
            NO_REMOTE_BASE,
            tr("coord.worker.process.2", "ссылки remote-ветки нет — базу диапазона взять неоткуда"),
            mr=mr,
            seen_state=seen,
        )

    def refuse(reason: str, detail: str = "", gate: dict | None = None, head_now: str = "") -> dict:
        """Отказ ПОСЛЕ успешного rebase: сначала вернуть дерево, потом записать причину.

        Неудача возврата причину не подменяет — она лежит в ответе отдельным ключом `restored`."""
        restored = restore_tree(start, head_now, cwd)
        out = _reject(svc, mr_id, reason, detail, gate, mr=mr, seen_state=seen)
        out["restored"] = restored
        return out

    left_at = ""  # голова, которую проход оставил в дереве: ею же он и опознаётся
    try:
        reb = rebase_onto(base, mr["head_sha"], cwd)
        if not reb["ok"]:
            return _reject(svc, mr_id, reb["reason"], reb.get("detail", ""), mr=mr, seen_state=seen)
        left_at = reb["head"]
        # пустой rebase не даёт ни перештамповки, ни коммита. Голова не двигалась, значит `@sha`
        # строк прогона верен, а перенос штампа на вершину ветки превратил бы строку, назвавшую КОДОВЫЙ
        # коммит, в строку про докс-коммит, на котором ничего не гонялось.
        # непустой rebase ломает @sha — перештамповать, пока дерево ещё не влито
        stamp = restamp_evidence(mr["spec"], cwd) if reb["rebased"] else {"ok": True, "amended": False}
        if not stamp["ok"]:
            return refuse(stamp["reason"], stamp.get("detail", ""), head_now=left_at)
        # перештамповка добавляет коммит: голова после неё ДРУГАЯ. Гонять гейты и вливать надо её,
        # иначе влитое дерево окажется без нового штампа — ровно тот отказ, который перештамповка предотвращает
        head = reb["head"]
        if stamp.get("amended"):
            got = read_head(cwd)  # не прочитали голову после штампа — гейтовать нечего
            if not got["ok"]:
                return refuse(got["reason"], got.get("detail", ""), head_now=left_at)
            head = left_at = got["head"]
        gate = gate_result(base, head)
    except (GitError, GitMissing) as exc:
        if left_at:  # дерево уже тронуто: отказ по исключению тоже возвращает его
            return refuse(GIT_BROKEN, str(exc)[:300], head_now=left_at)
        return _reject(svc, mr_id, GIT_BROKEN, str(exc)[:300], mr=mr, seen_state=seen)
    # заявка обязана называть базу, против которой ШЛИ проверки, а не ту, что была при постановке — и не ту,
    # что взяли из remote: если default-ветка ушла вперёд, гейты считались от общего предка (gate["base"])
    # `tested_sha` — голова, на которой гейты ФАКТИЧЕСКИ шли (после rebase и перештамповки), а не
    # предъявленная при постановке: `head_sha` остаётся предъявленной, и её смысл не меняется
    tested = svc.mr_transition(
        mr_id,
        "tested",
        gate_result=gate,
        base_sha=gate.get("base") or base,
        idempotency_key=attempt_key(svc, mr_id, "tested", mr),
        expected_state=seen,
        tested_sha=head,
    )
    # Отказ ЭТОГО перехода означает, что заявку увёл другой воркер, пока мы гоняли гейты.
    # Возврат обязан проверяться здесь: иначе проигравший идёт дальше по СВОЕМУ локальному вердикту,
    # доходит до fast_forward() и узнаёт о проигрыше только на `merged` — то есть уже ПОСЛЕ влития.
    # Состояние не переписываем (`_reject` здесь неуместен): заявка принадлежит победителю, наше дело —
    # выйти с его причиной, а не навязать свою.
    if not tested.get("ok"):
        # отказ перехода — тоже отказ ПОСЛЕ перештамповки, и дерево возвращается здесь же;
        # состояние не переписываем (`_reject` неуместен): заявка принадлежит победителю
        return {
            "ok": False,
            "reason": tested.get("reason", "transition_refused"),
            "id": mr_id,
            "state": tested.get("state"),
            "transition": tested,
            "restored": restore_tree(start, left_at, cwd),
        }
    seen = "tested"  # переход применён: дальше предусловием становится он, а не `enqueued`
    if not gate["ok"]:
        return refuse(GATES_RED, "; ".join(gate["violations"][:3]), gate, head_now=left_at)
    # remote мог уйти вперёд ПОКА шли гейты — влить проверенное дерево против новой базы нельзя,
    # его никто не проверял. Отказ с причиной, а не «дожать»: заявка вернётся на повторный прогон.
    after = current_base(cwd)  # один ответ на оба вопроса: сравнение и текст причины
    if after != base:
        return refuse(
            REMOTE_AHEAD,
            tr(
                "coord.worker.process.3",
                "{value1} → {value2} за время прогона",
                value1=base[:8],
                value2=after[:8],
            ),
            gate,
            head_now=left_at,
        )
    # последний рубеж перед влитием — состояние, а не текст. Лиза могла истечь посреди прогона,
    # а голова ветки — уйти вперёд с момента постановки; узнать об этом надо ДО влития, а не после.
    ready = ready_to_merge(svc, mr, source_branch, gate, cwd)
    if not ready["ok"]:
        return refuse(ready["reason"], ready.get("detail", ""), gate, head_now=left_at)
    # влить надо голову ПОСЛЕ перештамповки, а не ту, что дал rebase: иначе коммит с новым штампом
    # остаётся за бортом, и `sdd dod` краснеет уже на main — тот самый отказ, который ловит перештамповка
    ff = fast_forward(branch or default_branch(cwd=cwd), head, cwd)
    if not ff["ok"]:
        return refuse(ff["reason"], ff.get("detail", ""), gate, head_now=left_at)
    # `merged_sha` — ответ самого влития (`fast_forward` читает голову после merge --ff-only), а не та
    # голова, которую мы собирались влить: если они разойдутся, строка обязана называть влитое
    out = svc.mr_transition(
        mr_id,
        "merged",
        gate_result=gate,
        expected_head=mr["head_sha"],
        idempotency_key=attempt_key(svc, mr_id, "merged", mr),
        expected_state=seen,
        merged_sha=ff["head"],
    )
    if not out.get("ok"):
        # заявка изменилась под воркером (гонка двух воркеров): влитие уже сделано, но
        # состояние принадлежит тому, кто успел — отказ возвращается как есть, без переписывания
        return {
            "ok": False,
            "reason": out.get("reason", "transition_refused"),
            "transition": out,
            "merged_head": ff["head"],
        }
    return {"ok": True, "id": mr_id, "head": ff["head"], "rebased": reb["rebased"], "gate": gate}
