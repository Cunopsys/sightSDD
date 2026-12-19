"""`sdd test conformance` — тесты контракта COORDINATION (C1–C58), обязательны для любого бэкенда.

Работают в изолированном проекте `conformance-<uuid>`. C6/C11/C13/C14 — чистая функция
compute_ready на синтетической модели; C9 — деградация при недоступном DSN; C10 — lease-дисциплина;
C12 — параллельные писатели changes(); C15 — переподключение после обрыва.
В конце тестовые проекты вычищаются.
"""

from __future__ import annotations

import concurrent.futures as cf
import json
import os
import re
import threading
import time
import uuid

from ..core import common as sdd
from ..i18n import languages, tr, using
from .service import TRACE_TS_RE, CoordService, check_emit, compute_ready
from .store import ClientError, open_store

results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))


def _in_thread(fn):
    """Потоки тестовых клиентов должны видеть тот же язык проекта и сообщений."""
    selected = languages()

    def run(*args):
        with using(selected):
            return fn(*args)

    return run


def make(dsn: str, project: str, holder: str) -> CoordService:
    return CoordService(open_store(dsn), project, holder)


def spec(sid, res, tasks, stype="feat", status="approved"):
    return {
        "id": sid,
        "type": stype,
        "class": "dev" if stype != "quick" else "quick",
        "status": status,
        "plan_status": "approved",
        "resources": res,
        "tasks": [
            {"id": t, "done": d, "priority": p, "text": t, "reqs": [], "deps": deps, "resources": []}
            for t, p, deps, d in tasks
        ],
    }


REGISTRY = {
    "cmp:x": {"depends_on": [], "status": "active"},
    "cmp:y": {"depends_on": ["cmp:x"], "status": "active"},
    "cmp:z": {"depends_on": [], "status": "active"},
}


def c1(dsn, project):
    @_in_thread
    def attempt(i):
        s = make(dsn, project, f"h{i}")
        try:
            return s.claim("task:conf#T-01", 60, resources=[])
        finally:
            s.store.close()

    with cf.ThreadPoolExecutor(max_workers=25) as ex:
        outs = list(ex.map(attempt, range(50)))
    wins = sum(1 for o in outs if o.get("ok"))
    check(
        tr(
            "coord.conformance.c1.1",
            "C1 50 параллельных claim → ровно один успех",
        ),
        wins == 1,
        tr(
            "coord.conformance.c1.2",
            "успехов: {wins}",
            wins=wins,
        ),
    )


def _lease_rows(store, project: str, target: str) -> int:
    """Строки таблицы leases по цели — с истёкшими: ответ сервиса их не показывает, а реап/gc удаляет."""
    with store.conn.transaction():
        return store.conn.execute(
            "SELECT count(*) AS n FROM leases WHERE project = %s AND target = %s", (project, target)
        ).fetchone()["n"]


def _expired(svc, target: str) -> int:
    return len([e for e in svc.changes(0, 1000)["events"] if e["kind"] == "expired" and e["target"] == target])


def c2(dsn, project):
    """Перехват истёкшей цели: `claim` удаляет строку только захватываемой цели и
    публикует её `expired` один раз; истёкшая lease другой цели проекта остаётся строкой до `gc`."""
    a, b = make(dsn, project, "alice"), make(dsn, project, "bob")
    first = a.claim("task:conf#T-02", 1, resources=[])
    a.claim("task:conf#T-02b", 1, resources=[])
    time.sleep(1.5)
    second = b.claim("task:conf#T-02", 60, resources=[])
    renew = a.renew(first.get("lease_id", ""))
    own, other = _expired(b, "task:conf#T-02"), _expired(b, "task:conf#T-02b")
    other_row = _lease_rows(b.store, project, "task:conf#T-02b")
    b.gc()
    other_after_gc, own_after_gc = _expired(b, "task:conf#T-02b"), _expired(b, "task:conf#T-02")
    check(
        tr(
            "coord.conformance.c2.1",
            "C2 истёкший lease перехватывается; renew первого → lost; claim реапит только свою цель (одно expired), "
            "чужая истёкшая строка ждёт gc",
        ),
        bool(first.get("ok"))
        and bool(second.get("ok"))
        and renew.get("reason") == "lost"
        and own == 1
        and other == 0
        and other_row == 1
        and other_after_gc == 1
        and own_after_gc == 1,
        f"renew={renew.get('reason')} expired_own={own} expired_other={other} other_row={other_row} "
        f"after_gc other={other_after_gc} own={own_after_gc}",
    )
    a.store.close()
    b.store.close()


def c3(dsn, project):
    """Крэш без release: по TTL lease не видна в ответах, но чтения её не удаляют —
    строку и событие `expired` даёт `gc`, ровно одно."""
    a = make(dsn, project, "crasher")
    a.claim("task:conf#T-03", 1, resources=[])
    a.store.close()
    time.sleep(1.5)
    b = make(dsn, project, "observer")
    gone = "task:conf#T-03" not in [x["target"] for x in b.list()]
    before_gc = _expired(b, "task:conf#T-03")
    row_before_gc = _lease_rows(b.store, project, "task:conf#T-03")
    b.gc()
    after_gc = _expired(b, "task:conf#T-03")
    check(
        tr("coord.conformance.c3.1", "C3 крэш без release → lease не видна по TTL; expired — после gc, ровно одно"),
        gone and before_gc == 0 and row_before_gc == 1 and after_gc == 1,
        f"gone={gone} expired_before_gc={before_gc} row_before_gc={row_before_gc} expired_after_gc={after_gc}",
    )
    b.store.close()


def c4(dsn, project):
    @_in_thread
    def alloc(i):
        s = make(dsn, project, f"a{i}")
        try:
            return s.allocate("spec")
        finally:
            s.store.close()

    with cf.ThreadPoolExecutor(max_workers=25) as ex:
        outs = list(ex.map(alloc, range(200)))
    seqs = sorted(o["seq"] for o in outs)
    s = make(dsn, project, "floor")
    floored = s.allocate("spec", floor=1000)["seq"]
    after = s.allocate("spec")["seq"]
    s.store.close()
    check(
        tr(
            "coord.conformance.c4.1",
            "C4 200 параллельных allocate → уникальные id, строго возрастающий seq; floor=1000 → seq > 1000, далее "
            "монотонно",
        ),
        len({o["id"] for o in outs}) == 200 and seqs == list(range(1, 201)) and floored == 1001 and after == 1002,
        f"seq={seqs[0]}..{seqs[-1]} floored={floored} after={after}",
    )


def c5(dsn, project):
    s = make(dsn, project, "cursor")
    for i in range(5):
        s.emit("decision", f"ADR-{i}", {"i": i})
    cursor, seen, decisions, pages, monotonic = 0, [], 0, 0, True
    while True:
        page = s.changes(cursor, limit=50)
        pages += 1
        if not page["events"]:
            break
        seen += [e["cursor"] for e in page["events"]]
        decisions += sum(1 for e in page["events"] if e["kind"] == "decision")
        monotonic = monotonic and page["next_cursor"] > cursor
        cursor = page["next_cursor"]
    check(
        tr("coord.conformance.c5.1", "C5 курсор монотонен, постраничное чтение без потерь"),
        monotonic and seen == sorted(seen) and len(set(seen)) == len(seen) and decisions == 5,
        tr("coord.conformance.c5.2", "страниц={pages} событий={len}", pages=pages, len=len(seen)),
    )
    s.store.close()


def c6():
    model = {
        "registry": REGISTRY,
        "specs": [
            spec("feat-a", ["cmp:x"], [("T-01", "P0", [], False)]),
            spec("feat-b", ["cmp:y"], [("T-01", "P0", [], False), ("T-02", "P1", ["T-01"], False)]),
            spec("feat-c", ["cmp:z"], [("T-01", "P2", [], False)]),
        ],
    }
    free = [c["target"] for c in compute_ready(model, [], holder="me")[0]]
    busy = [
        c["target"]
        for c in compute_ready(
            model, [{"target": "task:feat-a#T-01", "holder": "alice", "resources": ["cmp:x"]}], holder="me"
        )[0]
    ]
    check(
        tr(
            "coord.conformance.c6.1",
            "C6 ready(): deps фильтруются; A держит cmp:x → B (cmp:y ← x) исключена, C свободна",
        ),
        free == ["task:feat-a#T-01", "task:feat-b#T-01", "task:feat-c#T-01"] and busy == ["task:feat-c#T-01"],
        f"free={free} busy={busy}",
    )


def c7(dsn, project):
    a, b = make(dsn, project, "svcA"), make(dsn, project, "svcB")
    outs = [a.claim("task:conf#T-07", 60, resources=[]), b.claim("task:conf#T-07", 60, resources=[])]
    check(
        tr("coord.conformance.c7.1", "C7 два экземпляра сервиса над одним бэкендом → один успех"),
        sum(1 for o in outs if o.get("ok")) == 1,
    )
    a.store.close()
    b.store.close()


def c8(dsn, project):
    s = make(dsn, project, "idem")
    key = f"{project}-k-{uuid.uuid4()}"
    r1 = s.claim("task:conf#T-08", 60, resources=[], idempotency_key=key)
    r2 = s.claim("task:conf#T-08", 60, resources=[], idempotency_key=key)
    check(
        tr(
            "coord.conformance.c8.1",
            "C8 повтор claim с тем же idempotency_key → тот же lease_id",
        ),
        r1.get("ok") and r1.get("lease_id") == r2.get("lease_id"),
    )
    s.store.close()


def c9():
    try:
        CoordService.from_env(dsn="postgresql://nobody:x@127.0.0.1:1/none")
        check(tr("coord.conformance.c9.1", "C9 недоступный store → явная ошибка клиенту (advisory-режим)"), False)
    except Exception as exc:
        check(
            tr("coord.conformance.c9.2", "C9 недоступный store → явная ошибка клиенту (advisory-режим)"),
            True,
            type(exc).__name__,
        )


def c10(dsn, project):
    a, b = make(dsn, project, "alice"), make(dsn, project, "bob")
    lease = a.claim("task:conf#T-10", 3, resources=[])["lease_id"]
    time.sleep(1.5)
    kept = a.renew(lease, 3)
    time.sleep(1.5)
    blocked = b.claim("task:conf#T-10", 60, resources=[])
    time.sleep(3.5)
    taken = b.claim("task:conf#T-10", 60, resources=[])
    lost = a.renew(lease, 3)
    check(
        tr("coord.conformance.c10.1", "C10 renew удерживает задачу; без renew её забирают, а держатель получает lost"),
        kept.get("ok") and blocked.get("ok") is False and taken.get("ok") and lost.get("reason") == "lost",
        f"kept={kept.get('ok')} blocked={blocked.get('ok')} taken={taken.get('ok')} lost={lost}",
    )
    a.store.close()
    b.store.close()


def c11():
    """release(done) до merge: цель исключена, пока файл не покажет [x]."""
    model = {"registry": REGISTRY, "specs": [spec("feat-a", ["cmp:x"], [("T-01", "P0", [], False)])]}
    before = [c["target"] for c in compute_ready(model, [], holder="bob", completed={"task:feat-a#T-01"})[0]]
    model_done = {"registry": REGISTRY, "specs": [spec("feat-a", ["cmp:x"], [("T-01", "P0", [], True)])]}
    after = [c["target"] for c in compute_ready(model_done, [], holder="bob", completed={"task:feat-a#T-01"})[0]]
    check(
        tr("coord.conformance.c11.1", "C11 completed до [x] исключает цель; после [x] в файле цель закрыта штатно"),
        before == [] and after == [],
        f"before={before} after={after}",
    )


def c12(dsn, project):
    """Параллельные писатели: событие, вставленное раньше, но закоммиченное позже, не теряется."""
    import psycopg

    a = make(dsn, project, "w1")
    raw = psycopg.connect(dsn, autocommit=False)
    raw.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (project,))  # держим lock → писатели ждут
    started = threading.Event()

    @_in_thread
    def late_writer():
        started.set()
        a.emit("decision", "ADR-late", {})  # блокируется на advisory lock, коммитится после

    t = threading.Thread(target=late_writer)
    t.start()
    started.wait()
    time.sleep(0.5)
    b = make(dsn, project, "reader")
    raw.execute(
        "INSERT INTO events (project, kind, target, holder, payload) VALUES (%s,'decision','ADR-early',NULL,'{}')",
        (project,),
    )
    raw.commit()  # lock отпущен → late_writer вставляет и коммитит
    t.join(10)
    cur = b.changes(0, 1000)
    early = next((e["cursor"] for e in cur["events"] if e["target"] == "ADR-early"), None)
    late = next((e["cursor"] for e in cur["events"] if e["target"] == "ADR-late"), None)
    ordered = early is not None and late is not None and late > early
    tail = b.changes(early, 1000)["events"] if early else []
    check(
        tr(
            "coord.conformance.c12.1",
            "C12 параллельные писатели: курсор = порядок коммитов, событие после курсора не теряется",
        ),
        ordered and any(e["target"] == "ADR-late" for e in tail),
        f"early={early} late={late}",
    )
    raw.close()
    a.store.close()
    b.store.close()


def c13():
    """claim resource:cmp:x блокирует задачи, зависящие от cmp:x."""
    model = {
        "registry": REGISTRY,
        "specs": [
            spec("feat-b", ["cmp:y"], [("T-01", "P0", [], False)]),
            spec("feat-c", ["cmp:z"], [("T-01", "P0", [], False)]),
        ],
    }
    out = [
        c["target"]
        for c in compute_ready(
            model, [{"target": "resource:cmp:x", "holder": "ops", "resources": ["cmp:x"]}], holder="me"
        )[0]
    ]
    check(
        tr(
            "coord.conformance.c13.1",
            "C13 lease на resource:cmp:x исключает задачи на зависимых ресурсах",
        ),
        out == ["task:feat-c#T-01"],
        str(out),
    )


def c14():
    """approved quick-спека → кандидат spec:<id>; под lease — нет."""
    model = {"registry": REGISTRY, "specs": [spec("quick-q", ["cmp:z"], [], stype="quick")]}
    free = [c["target"] for c in compute_ready(model, [], holder="me")[0]]
    held = [
        c["target"]
        for c in compute_ready(model, [{"target": "spec:quick-q", "holder": "x", "resources": ["cmp:z"]}], holder="me")[
            0
        ]
    ]
    check(
        tr(
            "coord.conformance.c14.1",
            "C14 quick-спека — кандидат spec:<id>; под lease исключена",
        ),
        free == ["spec:quick-q"] and held == [],
        f"{free} {held}",
    )


def c15(dsn, project):
    """Обрыв соединения → следующий вызов переподключается и работает."""
    import psycopg

    s = make(dsn, project, "recon")
    pid = s.store.conn.execute("SELECT pg_backend_pid() AS p").fetchone()["p"]
    s.store.conn.commit()
    with psycopg.connect(dsn, autocommit=True) as killer:
        killer.execute("SELECT pg_terminate_backend(%s)", (pid,))
    time.sleep(0.3)
    try:
        out = s.claim("task:conf#T-15", 60, resources=[])
        ok = bool(out.get("ok")) and s.store.reconnects >= 1
        detail = f"reconnects={s.store.reconnects}"
    except Exception as exc:  # первый вызов после kill может упасть на broken conn — допустимо один раз
        out = s.claim("task:conf#T-15", 60, resources=[])
        ok = bool(out.get("ok")) and s.store.reconnects >= 1
        detail = f"first call raised {type(exc).__name__}; reconnects={s.store.reconnects}"
    check(tr("coord.conformance.c15.1", "C15 после pg_terminate_backend store переподключается"), ok, detail)
    s.store.close()


def c16(dsn, project):
    """Один holder в двух процессах (MCP + CLI одного чекаута): renew/release взаимозаменяемы."""
    a, b = make(dsn, project, "same/holder"), make(dsn, project, "same/holder")
    lease = a.claim("task:conf#T-16", 60, resources=[])["lease_id"]
    renewed = b.renew(lease, 60)
    released = b.release(lease, "done")
    check(
        tr(
            "coord.conformance.c16.1",
            "C16 один holder из разных процессов: renew/release через любой",
        ),
        renewed.get("ok") and released.get("ok"),
        f"{renewed} {released}",
    )
    a.store.close()
    b.store.close()


def c17(dsn, project):
    """Передача чужого lease человеком: release --force --by → handed_off с from_holder; без by — ошибка."""
    a, h = make(dsn, project, "agent-x"), make(dsn, project, "human/tech-lead")
    lease = a.claim("task:conf#T-17", 60, resources=[])["lease_id"]
    plain = h.release(lease, "done")
    try:
        h.release(lease, "handed_off", force=True)
        noby = False
    except Exception:
        noby = True
    forced = h.release(lease, "handed_off", force=True, by="tech-lead")
    ev = [e for e in h.changes(0, 1000)["events"] if e["target"] == "task:conf#T-17" and e["kind"] == "released"]
    ok = (
        plain.get("reason") == "unknown"
        and "hint" in plain
        and noby
        and forced.get("ok")
        and forced.get("outcome") == "handed_off"
        and ev
        and ev[-1]["payload"].get("from_holder") == "agent-x"
        and ev[-1]["payload"].get("by") == "tech-lead"
    )
    check(
        tr(
            "coord.conformance.c17.1",
            "C17 release --force --by снимает чужой lease как handed_off; без by — отказ; чужой без force — unknown+hint",
        ),
        ok,
        f"plain={plain.get('reason')} forced={forced.get('outcome')}",
    )
    a.store.close()
    h.store.close()


def c18():
    """excluded[] объясняет исключение: blocked_by с holder'ом, deps_open, claimed."""
    model = {
        "registry": REGISTRY,
        "specs": [
            spec("feat-a", ["cmp:x"], [("T-01", "P0", [], False)]),
            spec("feat-b", ["cmp:y"], [("T-01", "P0", [], False), ("T-02", "P1", ["T-01"], False)]),
        ],
    }
    leases = [{"target": "task:feat-a#T-01", "holder": "alice", "resources": ["cmp:x"]}]
    cands, excl, _ = compute_ready(model, leases, holder="me")
    by = {e["target"]: e for e in excl}
    ok = (
        cands == []
        and by["task:feat-a#T-01"]["reason"] == "claimed"
        and by["task:feat-b#T-01"]["reason"] == "blocked_by"
        and by["task:feat-b#T-01"]["blocked_by"][0]["holder"] == "alice"
        and by["task:feat-b#T-02"]["reason"] == "deps_open"
        and by["task:feat-b#T-02"]["deps_open"] == ["T-01"]
    )
    check(
        "C18 excluded[]: claimed / blocked_by(holder, overlap) / deps_open",
        ok,
        str({k: v["reason"] for k, v in by.items()}),
    )


def c19():
    """footprint=direct не блокирует задачу на зависимом ресурсе; none — только claim самих целей."""
    model = {"registry": REGISTRY, "specs": [spec("feat-b", ["cmp:y"], [("T-01", "P0", [], False)])]}
    leases = [{"target": "task:feat-a#T-01", "holder": "alice", "resources": ["cmp:x"]}]
    dep = [c["target"] for c in compute_ready(model, leases, holder="me", mode="dependents")[0]]
    direct = [c["target"] for c in compute_ready(model, leases, holder="me", mode="direct")[0]]
    leases_same = [{"target": "task:feat-z#T-01", "holder": "alice", "resources": ["cmp:y"]}]
    none = [c["target"] for c in compute_ready(model, leases_same, holder="me", mode="none")[0]]
    check(
        tr(
            "coord.conformance.c19.1",
            "C19 режимы footprint: dependents блокирует, direct — нет, none игнорирует пересечения",
        ),
        dep == [] and direct == ["task:feat-b#T-01"] and none == ["task:feat-b#T-01"],
        f"{dep} {direct} {none}",
    )


def c20(dsn, project):
    """Без remote completed снимается только чужим holder'ом, видящим [x]; свой файл автора не считается."""
    from .service import file_done  # noqa: F401

    a, b = make(dsn, project, "author"), make(dsn, project, "other")
    lease = a.claim("task:conf#T-20", 60, resources=[])["lease_id"]
    a.release(lease, "done")
    pend = {c["target"] for c in a.store.completed(project)}
    # эмуляция _snapshot: автор видит [x] в своём файле — запись НЕ снимается
    model_author = {"registry": REGISTRY, "specs": [spec("conf", [], [("T-20", "P0", [], True)])]}
    a_settled = [
        c["target"]
        for c in a.store.completed(project)
        if c["holder"] != a.holder and file_done(model_author, c["target"])
    ]
    # другой holder видит [x] (после merge) — снимается
    b_settled = [
        c["target"]
        for c in b.store.completed(project)
        if c["holder"] != b.holder and file_done(model_author, c["target"])
    ]
    check(
        tr(
            "coord.conformance.c20.1",
            "C20 без remote: автор со своим [x] не снимает запись, другой holder с [x] — снимает",
        ),
        "task:conf#T-20" in pend and a_settled == [] and b_settled == ["task:conf#T-20"],
        f"pend={sorted(pend)} a={a_settled} b={b_settled}",
    )
    a.store.close()
    b.store.close()


def c21(dsn, project):
    """release истёкшего lease → lost (не unknown); после перезахвата другим → lost, completed не пишется."""
    a, b = make(dsn, project, "alice"), make(dsn, project, "bob")
    lease = a.claim("task:conf#T-21", 1, resources=[])["lease_id"]
    time.sleep(1.5)
    expired = a.release(lease, "done")
    lease_b = b.claim("task:conf#T-21", 60, resources=[])["lease_id"]
    stale = a.release(lease, "done")
    comp = [c["target"] for c in a.store.completed(project) if c["target"] == "task:conf#T-21"]
    ok = (
        expired.get("reason") == "lost"
        and "hint" not in expired
        and stale.get("reason") == "lost"
        and comp == []
        and b.release(lease_b, "abandoned").get("ok")
    )
    check(
        tr("coord.conformance.c21.1", "C21 release истёкшего/перезахваченного lease → lost, completed не пишется"),
        ok,
        f"expired={expired.get('reason')} stale={stale.get('reason')} completed={comp}",
    )
    a.store.close()
    b.store.close()


def c22(dsn, project):
    """Версия схемы: несовпадение → SchemaError с инструкцией; init идемпотентен и восстанавливает версию."""
    import psycopg

    from .store import SCHEMA_VERSION, SchemaError, open_store

    with psycopg.connect(dsn, autocommit=True) as c:
        c.execute("UPDATE coord_meta SET value = '3' WHERE key = 'schema_version'")
    mismatch = False
    try:
        try:
            open_store(dsn).close()
        except SchemaError as exc:
            mismatch = "sdd coord init" in str(exc)
    finally:
        s = open_store(dsn, check=False)
        info = s.init_schema()
        s.close()
    again = open_store(dsn)
    ver = again.schema_version()
    st = again.stats(project)
    again.close()
    check(
        tr(
            "coord.conformance.c22.1",
            "C22 schema_version: v3 → ошибка «sdd coord init»; init восстанавливает v{SCHEMA_VERSION}; "
            "stats.schema_version из БД",
            SCHEMA_VERSION=SCHEMA_VERSION,
        ),
        mismatch
        and info["schema_version"] == SCHEMA_VERSION
        and ver == SCHEMA_VERSION
        and st.get("schema_version") == SCHEMA_VERSION,
        f"mismatch={mismatch} init={info} ver={ver} stats={st.get('schema_version')}",
    )


def c23(dsn, project):
    """Идемпотентность release/emit: повтор с ключом → исходный ответ; тот же ключ другой операцией → ClientError."""
    from .store import ClientError

    a = make(dsn, project, "alice")
    lease = a.claim("task:conf#T-23", 60, resources=[])["lease_id"]
    r1 = a.release(lease, "done", idempotency_key=f"{project}-rel")
    r2 = a.release(lease, "done", idempotency_key=f"{project}-rel")
    plain = a.release(lease, "done")
    e1 = a.emit("decision", "ADR-x", {"summary": "s"}, idempotency_key=f"{project}-emit")
    e2 = a.emit("decision", "ADR-x", {"summary": "s"}, idempotency_key=f"{project}-emit")
    try:
        a.emit("decision", "ADR-y", {}, idempotency_key=f"{project}-rel")
        clash = False
    except ClientError:
        clash = True
    check(
        tr(
            "coord.conformance.c23.1",
            "C23 идемпотентность release/emit: повтор → тот же ответ, без ключа → lost, чужая операция с ключом → "
            "client_error",
        ),
        r1.get("ok") and r1 == r2 and plain.get("reason") == "lost" and e1 == e2 and clash,
        f"r1={r1} r2={r2} plain={plain.get('reason')} e1={e1} e2={e2} clash={clash}",
    )
    a.store.close()


def c24(dsn, project):
    """graph_query: regex-слой отвергает LOAD CSV / CALL {} / INDEX; RO_QUERY сервера отвергает запись (если граф доступен)."""
    from ..graph.mcp import GraphUnavailable, query_rejection

    rejected = all(
        query_rejection(qs)
        for qs in (
            "LOAD CSV FROM 'file:///x' AS r RETURN r",
            "CALL { MATCH (n) RETURN n } RETURN 1",
            "CREATE INDEX FOR (n:Task) ON (n.id)",
            "MATCH (n) FOREACH (x IN [1] | SET n.a = 1)",
        )
    )
    allowed = query_rejection("MATCH (n:Task) RETURN n.id LIMIT 5") is None
    import os

    required = bool(os.environ.get("FALKOR_HOST"))  # в CI с графом skip недопустим
    server_ok, server = False, tr("coord.conformance.c24.1", "skip (FalkorDB недоступна)")
    probe = None
    try:
        from falkordb import FalkorDB

        host, port, password = sdd.stand_graph_contour()  # стенд или FALKOR_*, не [graph] toml: проба пишет в граф
        db = FalkorDB(host=host, port=port, password=password)
        db.connection.ping()  # пароль — на случай requirepass
        probe = db.select_graph(f"{project}-graph")  # RO_QUERY на несуществующем графе — другая ошибка
        probe.query("CREATE (n:ConformanceProbe {id: 'p'})")
        probe.ro_query("CREATE (n:ConformanceProbe) RETURN n", timeout=5000)
        server = tr("coord.conformance.c24.2", "FAIL: RO_QUERY выполнил CREATE")
    except Exception as exc:
        unavailable = (
            isinstance(exc, (GraphUnavailable, ImportError, OSError))
            or type(exc).__module__.startswith("redis")
            and type(exc).__name__ in ("ConnectionError", "TimeoutError")
        )
        if unavailable:
            server_ok = not required
            server = (
                tr("coord.conformance.c24.3", "FAIL: FALKOR_HOST задан, но граф недоступен") if required else server
            )
        else:
            txt = str(exc).lower()
            server_ok = "read-only queries" in txt or "ro_query" in txt
            server = (
                tr(
                    "coord.conformance.c24.4",
                    "отказ сервера: {value1}",
                    value1=str(exc)[:80],
                )
                if server_ok
                else tr(
                    "coord.conformance.c24.5",
                    "FAIL: неожиданная ошибка {value1}",
                    value1=str(exc)[:80],
                )
            )
    finally_ok = True
    try:
        if probe is not None:
            probe.delete()
    except Exception:
        finally_ok = False
    check(
        tr(
            "coord.conformance.c24.6",
            "C24 graph_query: LOAD CSV / CALL {} / INDEX / FOREACH отклонены; RO_QUERY отвергает CREATE (текст read-only)",
        ),
        rejected and allowed and server_ok and finally_ok,
        f"regex={rejected} allowed={allowed} server={server}",
    )


def c25():
    """ready(): свои цели — held_by_me, не excluded; explain_limit ограничивает excluded."""
    model = {
        "registry": REGISTRY,
        "specs": [
            spec(
                "s",
                ["cmp:x"],
                [("T-01", "P0", [], False), ("T-02", "P1", ["T-01"], False), ("T-03", "P2", ["T-01"], False)],
            )
        ],
    }
    leases = [{"target": "task:s#T-01", "holder": "me", "resources": ["cmp:x"]}]
    cands, excl, mine = compute_ready(model, leases, holder="me", explain_limit=1)
    _, excl_all, _ = compute_ready(model, leases, holder="me")
    check(
        tr("coord.conformance.c25.1", "C25 held_by_me отдельно от excluded; explain_limit режет excluded"),
        [m["target"] for m in mine] == ["task:s#T-01"]
        and all(e["target"] != "task:s#T-01" for e in excl_all)
        and len(excl) == 1
        and len(excl_all) == 2,
        f"mine={[m['target'] for m in mine]} excl={len(excl)} excl_all={len(excl_all)}",
    )


def c26(dsn, project):
    """Форма схемы: сломанный PK completed → SchemaError при open_store и при init (версия не штампуется)."""
    import psycopg

    from .store import SchemaError, open_store

    with psycopg.connect(dsn, autocommit=True) as c:
        c.execute("ALTER TABLE completed DROP CONSTRAINT completed_pkey")
    open_fail = wrong_fail = False
    healed: list = []
    try:
        try:
            open_store(dsn).close()
        except SchemaError:
            open_fail = True
        s = open_store(dsn, check=False)
        healed = s.init_schema().get("healed", [])
        s.close()  # самолечение
        with psycopg.connect(dsn, autocommit=True) as c:
            c.execute("ALTER TABLE completed DROP CONSTRAINT completed_pkey")
            c.execute("ALTER TABLE completed ADD PRIMARY KEY (target)")  # чужой PK
        s = open_store(dsn, check=False)
        try:
            s.init_schema()
        except SchemaError:
            wrong_fail = True
        finally:
            s.close()
    finally:
        with psycopg.connect(dsn, autocommit=True) as c:
            c.execute("ALTER TABLE completed DROP CONSTRAINT IF EXISTS completed_pkey")
            c.execute("ALTER TABLE completed ADD PRIMARY KEY (project, target)")
    restored = open_store(dsn)
    restored.close()
    check(
        tr(
            "coord.conformance.c26.1",
            "C26 форма схемы: без PK → SchemaError в open_store, init восстанавливает PK; чужой PK → SchemaError в init",
        ),
        open_fail and healed == ["completed"] and wrong_fail,
        f"open={open_fail} healed={healed} wrong={wrong_fail}",
    )


def c27(dsn, project):
    """gc --all реапит просроченный lease чужого проекта (событие expired) и changes отдаёт oldest_cursor."""
    other = f"{project}-other"
    b = make(dsn, other, "bob")
    b.claim("task:conf#T-27", 1, resources=[])
    time.sleep(1.5)
    a = make(dsn, project, "alice")
    out = a.store.gc(None, 30)  # все проекты изолированной схемы (сортированные lock'и, без deadlock)
    ch = b.changes(0)
    kinds = [e["kind"] for e in ch["events"]]
    check(
        tr(
            "coord.conformance.c27.1",
            "C27 gc --all: реап просроченного lease другого проекта (expired), oldest_cursor в changes",
        ),
        out.get("leases_expired", 0) >= 1
        and other in out.get("projects", [])
        and "expired" in kinds
        and isinstance(ch.get("oldest_cursor"), int)
        and ch["oldest_cursor"] > 0,
        f"gc={ {k: out[k] for k in ('leases_expired', 'projects')} } kinds={kinds} oldest={ch.get('oldest_cursor')}",
    )
    a.store.close()
    b.store.close()


def c28(dsn, project):
    """Кросс-проектный release/renew с ключом → client_error (lock только проекта lease'а, без deadlock)."""
    from .store import ClientError

    a = make(dsn, project, "alice")
    lease = a.claim("task:conf#T-28", 60, resources=[])["lease_id"]
    other = make(dsn, f"{project}-other", "alice")
    try:
        other.release(lease, "done", idempotency_key=f"{project}-x28")
        crossed = False
    except ClientError:
        crossed = True
    try:
        other.renew(lease, 60, idempotency_key=f"{project}-x28r")
        crossed_renew = False
    except ClientError:
        crossed_renew = True
    own = a.release(lease, "done")
    check(
        tr(
            "coord.conformance.c28.1",
            "C28 кросс-проектный release/renew → client_error; свой release ок",
        ),
        crossed and crossed_renew and own.get("ok"),
        f"release={crossed} renew={crossed_renew} own={own.get('ok')}",
    )
    a.store.close()
    other.store.close()


def c29(dsn, project):
    """done_lease_ids: lease_id всех released{done} по цели — только из событий (re-claim → оба id, abandoned не входит);
    без событий список пуст, а has_release по completed остаётся true — горизонт retention."""
    import psycopg

    a = make(dsn, project, "alice")
    t = "task:conf#T-29"
    l1 = a.claim(t, 60, resources=[])["lease_id"]
    a.release(l1, "done")
    l2 = a.claim(t, 60, resources=[])["lease_id"]
    a.release(l2, "done")  # re-claim после lost/истечения
    b = make(dsn, project, "bob")  # чужой abandoned: не done — не засчитывается,
    l3 = b.claim(t, 60, resources=[])["lease_id"]
    b.release(l3, "abandoned")
    b.store.close()  # и чужую completed не снимает (C31)
    t2 = "task:conf#T-29-ab"  # свой abandon ПОСЛЕ done — на отдельной
    l4 = a.claim(t2, 60, resources=[])["lease_id"]
    a.release(l4, "done")  # цели, чтобы не трогать completed основной
    l5 = a.claim(t2, 60, resources=[])["lease_id"]
    own_ab = a.release(l5, "abandoned")
    abandon_keeps = own_ab.get("completed_cleared") is True and a.done_lease_ids(t2) == [l4]  # abandon ≠ undo
    ids = a.done_lease_ids(t)
    both = sorted(ids) == sorted([l1, l2]) and l3 not in ids
    none = a.done_lease_ids("task:conf#T-29-none") == [] and not a.has_release("task:conf#T-29-none")
    with psycopg.connect(dsn, autocommit=True) as c:  # аномалия: события цели сняты при живой записи
        c.execute("DELETE FROM events WHERE project = %s AND target = %s", (project, t))
    after = a.done_lease_ids(t)
    has = a.has_release(t)
    check(
        tr(
            "coord.conformance.c29.1",
            "C29 done_lease_ids: два release(done) → оба lease_id (abandoned не входит); свой abandoned после done "
            "снимает completed, но done-события остаются (abandon ≠ undo); без событий → пусто при has_release=true",
        ),
        both and none and abandon_keeps and after == [] and has,
        f"ids={ids} l3_excluded={l3 not in ids} abandon_keeps={abandon_keeps} none={none} after={after} has={has}",
    )
    a.store.close()


def c30(dsn, project):
    """БД новее кода: coord_meta = SCHEMA_VERSION+1 → open_store → SchemaError(newer) «обновите
    пакет» без совета «выполните sdd coord init»; init_schema → SchemaError без DDL, версия в БД не понижена."""
    import psycopg

    from .store import SCHEMA_VERSION, SchemaError, open_store, schema_hint

    with psycopg.connect(dsn, autocommit=True) as c:
        c.execute("UPDATE coord_meta SET value = %s WHERE key = 'schema_version'", (str(SCHEMA_VERSION + 1),))
    open_exc = init_exc = None
    ver = None
    try:
        try:
            open_store(dsn).close()
        except SchemaError as exc:
            open_exc = exc
        s = open_store(dsn, check=False)
        try:
            s.init_schema()
        except SchemaError as exc:
            init_exc = exc
        ver = s.schema_version()
        s.close()  # после отказа init версия должна остаться SCHEMA_VERSION+1
    finally:
        with psycopg.connect(dsn, autocommit=True) as c:
            c.execute("UPDATE coord_meta SET value = %s WHERE key = 'schema_version'", (str(SCHEMA_VERSION),))
    restored = open_store(dsn)
    restored.close()
    text = str(open_exc or "")
    upgrade = tr("coord.conformance.c30.1", "обновите пакет")
    open_ok = (
        open_exc is not None
        and open_exc.newer
        and upgrade in text
        and tr("coord.conformance.c30.2", "выполните `sdd coord init`") not in text
    )
    hint = schema_hint(open_exc) if open_exc else ""
    init_ok = init_exc is not None and init_exc.newer and ver == SCHEMA_VERSION + 1
    check(
        tr(
            "coord.conformance.c30.3",
            "C30 БД новее кода: open_store → SchemaError(newer) «обновите пакет» без совета init; init → SchemaError, "
            "версия не понижена",
        ),
        open_ok and init_ok and upgrade in hint and "sdd coord init" not in hint,
        f"open_newer={getattr(open_exc, 'newer', None)} init_newer={getattr(init_exc, 'newer', None)} ver={ver} hint_ok={upgrade in hint}",
    )


def c31(dsn, project):
    """Цепочка holder'а: чистая часть — compute_chain отдаёт цель тому, кто завершил её deps
    до merge, и никому другому (у него deps_open); фильтры claimed/completed_pending/blocked_by; compute_ready не тронут.
    Live-часть — release(abandoned) своим holder'ом снимает свою completed (completed_cleared), чужую — нет."""
    from .service import compute_chain

    t01, t02 = "task:feat-c#T-01", "task:feat-c#T-02"
    model = {
        "registry": REGISTRY,
        "specs": [
            spec(
                "feat-c",
                ["cmp:x"],
                [("T-01", "P0", [], False), ("T-02", "P0", ["T-01"], False), ("T-03", "P1", ["T-01", "T-02"], False)],
            ),
            spec("feat-d", ["cmp:z"], [("T-01", "P0", [], True), ("T-02", "P0", ["T-01"], False)]),
        ],
    }
    by_alice = {t01: "alice"}
    alice = [c["target"] for c in compute_chain(model, [], "alice", by_alice)]
    bob = [c["target"] for c in compute_chain(model, [], "bob", by_alice)]
    bob_ready = compute_ready(model, [], holder="bob", completed={t01})
    bob_open = [e["target"] for e in bob_ready[1] if e["reason"] == "deps_open"]
    unchanged = [c["target"] for c in bob_ready[0]] == ["task:feat-d#T-02"]  # обычный кандидат без цепочки
    chain_on = compute_chain(model, [], "alice", by_alice)[0]["chain_on"] if alice else None
    mixed = [c["target"] for c in compute_chain(model, [], "alice", {t01: "alice", t02: "alice"})]  # T-03: обе deps мои
    pending = [
        c["target"] for c in compute_chain(model, [], "alice", {t01: "alice", t02: "alice"}) if c["target"] == t02
    ]
    claimed = [
        c["target"]
        for c in compute_chain(model, [{"target": t02, "holder": "bob", "resources": ["cmp:x"]}], "alice", by_alice)
    ]
    blocked = [
        c["target"]
        for c in compute_chain(
            model, [{"target": "task:o#T-01", "holder": "bob", "resources": ["cmp:x"]}], "alice", by_alice
        )
    ]
    big = {
        "registry": REGISTRY,
        "specs": [
            spec(f"s{i}", ["cmp:x"], [("T-01", "P0", [], False), ("T-02", "P0", ["T-01"], False)]) for i in range(100)
        ],
    }
    big_by = {f"task:s{i}#T-01": "alice" for i in range(100)}
    t0 = time.perf_counter()
    compute_ready(big, [], holder="alice", completed=set(big_by), limit=1000)
    compute_chain(big, [], "alice", big_by, limit=1000)
    dt = time.perf_counter() - t0
    pure = (
        alice == [t02]
        and chain_on == [t01]
        and bob == []
        and t02 in bob_open
        and unchanged
        and mixed == ["task:feat-c#T-03"]
        and pending == []
        and claimed == []
        and blocked == []
        and dt < 0.5
    )
    a = make(dsn, project, "alice")
    b = make(dsn, project, "bob")
    tgt = "task:conf#T-31"
    a.release(a.claim(tgt, 60, resources=[])["lease_id"], "done")
    own = a.release(a.claim(tgt, 60, resources=[])["lease_id"], "abandoned")
    gone = tgt not in {c["target"] for c in a.store.snapshot(project)[1]}
    a.release(a.claim(tgt, 60, resources=[])["lease_id"], "done")
    other = b.release(b.claim(tgt, 60, resources=[])["lease_id"], "failed")
    kept = {c["target"]: c["holder"] for c in a.store.snapshot(project)[1]}.get(tgt) == "alice"
    ev = [
        e["payload"].get("completed_cleared")
        for e in a.changes(0, 500)["events"]
        if e["kind"] == "released" and e["target"] == tgt
    ]
    live = (
        own.get("completed_cleared") is True
        and gone
        and other.get("completed_cleared") is False
        and kept
        and ev == [False, True, False, False]
    )
    check(
        tr(
            "coord.conformance.c31.1",
            "C31 цепочка holder'а: chain_ready только автору completed (другим deps_open), фильтры claimed/blocked_by, "
            "compute_ready без изменений, < 500 мс на 200 задач; release(abandoned) снимает свою completed, чужую — нет",
        ),
        pure and live,
        f"alice={alice} bob={bob} bob_open={bob_open} mixed={mixed} claimed={claimed} blocked={blocked} "
        f"dt={dt:.3f} own={own.get('completed_cleared')} gone={gone} other={other.get('completed_cleared')} kept={kept} ev={ev}",
    )
    a.store.close()
    b.store.close()


def c32(dsn, project):
    """Событие merged: check_emit принимает merged только с target branch:<name>; emit(merged)
    виден в changes() с payload; targets_for_leases отдаёт цели только по released{done} (abandoned не входит),
    невалидные/чужие id пропускает."""
    from .service import check_emit
    from .store import ClientError

    a = make(dsn, project, "integrator")
    bad = []
    for kind, target in (("merged", None), ("merged", "task:x#T-01"), ("mergedd", "branch:b")):
        try:
            check_emit(kind, target)
            bad.append((kind, target))
        except ClientError:
            pass
    ok_check = bad == []
    try:
        check_emit("merged", "branch:spec/x/T-01")
        check_emit("decision", None)
        ok_check = ok_check and True
    except ClientError:
        ok_check = False
    l1 = a.claim("task:conf#T-32a", 60, resources=[])["lease_id"]
    a.release(l1, "done")
    l2 = a.claim("task:conf#T-32b", 60, resources=[])["lease_id"]
    a.release(l2, "abandoned")
    found = a.targets_for_leases([l1, l2, "not-a-uuid", "00000000-0000-0000-0000-000000000000"])
    payload = {
        "branch": "spec/x/T-01",
        "merge_commit": "abc1234",
        "commits": ["abc1234"],
        "targets": ["task:conf#T-32a"],
        "leases": [l1],
        "skipped": [],
    }
    cur = a.emit("merged", "branch:spec/x/T-01", payload, idempotency_key=f"{project}-merged-abc1234")
    again = a.emit("merged", "branch:spec/x/T-01", payload, idempotency_key=f"{project}-merged-abc1234")
    ev = [e for e in a.changes(0, 1000)["events"] if e["kind"] == "merged"]
    seen = (
        len(ev) == 1
        and ev[0]["target"] == "branch:spec/x/T-01"
        and ev[0]["payload"]["targets"] == ["task:conf#T-32a"]
        and ev[0]["payload"]["merge_commit"] == "abc1234"
        and cur.get("cursor") == again.get("cursor")
    )
    check(
        tr(
            "coord.conformance.c32.1",
            "C32 merged: check_emit требует branch:<name>; emit(merged) виден в changes() с payload, идемпотентен; "
            "targets_for_leases — только released(done), мусор пропущен",
        ),
        ok_check and found == {l1: "task:conf#T-32a"} and seen,
        f"check={ok_check} bad={bad} found={found} events={len(ev)} idem={cur.get('cursor') == again.get('cursor')}",
    )
    a.store.close()


def c33(dsn, project):
    """Граница доверия emit: lifecycle-виды отвергает САМ store (не только whitelist клиентов) —
    поддельный released{done} не попадает в done_lease_ids/сверку; клиентские виды (`decision`) store принимает."""
    from .store import ClientError

    a = make(dsn, project, "alice")
    fake = {"outcome": "done", "lease_id": "00000000-0000-0000-0000-00000000c330"}
    rejected = []
    for kind in ("claimed", "released", "expired", "allocated"):
        try:
            a.store.emit(project, kind, "task:conf#T-33", "alice", fake)
            rejected.append(kind)
        except ClientError:
            pass
    ok = a.store.emit(project, "decision", "ADR-c33", "alice", {"summary": "x"})
    ids = a.done_lease_ids("task:conf#T-33")
    check(
        tr(
            "coord.conformance.c33.1",
            "C33 граница доверия emit: lifecycle-kinds → client_error у store, поддельный released(done) не виден "
            "сверке; decision — ок",
        ),
        rejected == [] and ok.get("ok") and ids == [],
        f"accepted={rejected} decision={ok.get('ok')} ids={ids}",
    )
    a.store.close()


def c34(dsn, project):
    """read_state() — читающий снимок для `sdd sync`: не трогает
    completed чужого holder'а (в отличие от ready(), который убирает осевшие записи) и не считает своей
    истёкшую lease, даже если её ещё никто не реапнул — фильтр живёт в запросе, а не в порядке вызовов."""
    a = make(dsn, project, "alice")
    b = make(dsn, project, "bob")
    la = a.claim("task:conf#T-34a", 60, resources=[])["lease_id"]
    a.release(la, "done")  # запись completed alice ждёт merge
    b.claim("task:conf#T-34b", 1, resources=[])  # TTL 1 с; реапа между вызовами не будет
    state_before = b.read_state()
    kept = "task:conf#T-34a" in [c["target"] for c in state_before["completed"]]  # чужая запись на месте
    own = [x["target"] for x in state_before["leases"] if x["holder"] == "bob"]
    time.sleep(1.4)  # lease bob'а истекла, но никто не реапил
    state_after = b.read_state()
    b.gc()  # реап — только gc
    still_in_db = ["task:conf#T-34b"] if _lease_rows(b.store, project, "task:conf#T-34b") else []
    expired_hidden = all(x["target"] != "task:conf#T-34b" for x in state_after["leases"])
    completed_kept = "task:conf#T-34a" in [c["target"] for c in state_after["completed"]]
    by = state_after["completed_by"].get("task:conf#T-34a")
    check(
        tr(
            "coord.conformance.c34.1",
            "C34 read_state: чтение не снимает completed чужого holder'а и не отдаёт истёкшую lease (фильтр в запросе, а "
            "не побочный эффект реапа); completed_by называет владельца",
        ),
        kept and "task:conf#T-34b" in own and expired_hidden and completed_kept and by == "alice",
        f"kept={kept} own={own} hidden={expired_hidden} reaped_later={'task:conf#T-34b' not in still_in_db} by={by}",
    )
    a.store.close()
    b.store.close()


def c35(dsn, project):
    """Канал замечаний: kind `remark` проходит check_emit только полной записью;
    номер выдаёт allocate (два подряд — разные id, одновременный add не склеивает замечания); событие
    видно второму агенту в changes(); свёртка даёт open → accepted, повторный resolve не переписывает
    решение; пустой ответ объясняет себя (since_cursor/orphan_resolves, без булева флага)."""
    from .service import check_emit, fold_remarks
    from .store import ClientError

    a = make(dsn, project, "reviewer")
    b = make(dsn, project, "author")
    rid1, rid2 = a.next_remark_id("feat-c35"), a.next_remark_id("feat-c35")
    uniq = rid1 != rid2 and rid1.endswith("#1") and rid2.endswith("#2")
    base = {
        "id": rid1,
        "spec": "feat-c35",
        "doc": "plan",
        "req": "REQ-04",
        "text": "условие недостижимо",
        "by": "reviewer",
        "to": "author",
        "state": "open",
        "at": "2026-09-01 12:00",
    }
    bad = []
    for payload, why in (
        (dict(base, doc="readme"), "doc"),
        (dict(base, state="maybe"), "state"),
        (dict(base, text=" "), "text"),
        (dict(base, to=""), "to"),
        (
            dict(base, state="rejected"),
            tr(
                "coord.conformance.c35.2",
                "rejected без why",
            ),
        ),
        (
            dict(base, id="other#1"),
            tr(
                "coord.conformance.c35.3",
                "чужой id",
            ),
        ),
    ):
        try:
            check_emit("remark", "spec:feat-c35", payload)
            bad.append(why)
        except ClientError:
            pass
    a.emit("remark", "spec:feat-c35", base, idempotency_key=f"{project}-{rid1}-open")
    a.emit(
        "remark",
        "spec:feat-c35",
        dict(base, id=rid2, req="NFR-02", text="второе замечание"),
        idempotency_key=f"{project}-{rid2}-open",
    )
    seen = [e for e in b.changes(0, 1000)["events"] if e["kind"] == "remark"]  # видно ДРУГОМУ агенту
    state = b.remarks(spec="feat-c35")
    open_ids = sorted(r["id"] for r in state["remarks"] if r["state"] == "open")
    b.emit("remark", "spec:feat-c35", dict(base, state="accepted", why=""), idempotency_key=f"{project}-{rid1}-done")
    b.emit(
        "remark",
        "spec:feat-c35",
        dict(base, state="rejected", why="повторное решение"),
        idempotency_key=f"{project}-{rid1}-again",
    )
    after = {r["id"]: r["state"] for r in b.remarks(spec="feat-c35")["remarks"]}
    folded = fold_remarks([])  # пустая свёртка не падает
    explains = "since_cursor" in state and "orphan_resolves" in state and "truncated" not in state
    check(
        tr(
            "coord.conformance.c35.6",
            "C35 remark: полная запись обязательна (doc/state/text/to/why/id), номер от allocate уникален, событие видно "
            "другому агенту, свёртка open → accepted и не переписывается повторным resolve, ответ объясняет себя "
            "(since_cursor/orphan_resolves) и булева признака полноты НЕ несёт",
        ),
        bad == []
        and uniq
        and len(seen) == 2
        and open_ids == [rid1, rid2]
        and after.get(rid1) == "accepted"
        and after.get(rid2) == "open"
        and folded == {}
        and explains,
        f"bad={bad} ids=({rid1},{rid2}) events={len(seen)} open={open_ids} after={after} explains={explains}",
    )
    a.store.close()
    b.store.close()


def c36(dsn, project):
    """Запись `completed` цели `spec:` снимается фактом гейта —
    публикацией `spec_status done` от доверенного источника (`source: ci` или другой holder), в той же транзакции;
    контроль — `approved` запись не снимает; тот же holder без `source: ci` не снимает (правило источника —
    иначе автор обходил бы C20 через `emit`); повтор с тем же ключом идемпотентности — сохранённый ответ,
    второго события нет, снятие не повторяется."""
    author, ci = make(dsn, project, "local/x/agent/author"), make(dsn, project, "ci/1")
    t = "spec:conf-c36"
    lease = author.claim(t, 60, resources=[])["lease_id"]
    author.release(lease, "done")
    pend0 = {c["target"] for c in author.store.completed(project)}
    r_appr = ci.emit("spec_status", t, {"status": "approved", "source": "ci"})
    pend1 = {c["target"] for c in author.store.completed(project)}  # approved — на месте
    r_self = author.emit("spec_status", t, {"status": "done", "source": "human"})
    pend2 = {c["target"] for c in author.store.completed(project)}  # тот же holder — на месте
    key = f"spec_status:{'a' * 12}:conf-c36"
    n_before = len([e for e in ci.changes(0, 1000)["events"] if e["kind"] == "spec_status"])
    r_done = ci.emit("spec_status", t, {"status": "done", "source": "ci"}, idempotency_key=key)
    pend3 = {c["target"] for c in author.store.completed(project)}  # ci done — снята
    r_again = ci.emit("spec_status", t, {"status": "done", "source": "ci"}, idempotency_key=key)
    n_after = len([e for e in ci.changes(0, 1000)["events"] if e["kind"] == "spec_status"])
    ev = [
        e
        for e in ci.changes(0, 1000)["events"]
        if e["kind"] == "spec_status" and e.get("cursor") == r_done.get("cursor")
    ]
    in_event = bool(ev) and ev[0].get("payload", {}).get("completed_cleared") is True
    check(
        tr(
            "coord.conformance.c36.1",
            "C36 completed: spec_status done снимает completed цели spec: в той же транзакции (source: ci / другой "
            "holder); approved не снимает; тот же holder не снимает (правило источника); повтор с тем же ключом — "
            "сохранённый ответ без второго события",
        ),
        t in pend0
        and t in pend1
        and r_appr.get("completed_cleared") is False
        and t in pend2
        and r_self.get("completed_cleared") is False
        and t not in pend3
        and r_done.get("completed_cleared") is True
        and in_event
        and r_again == r_done
        and n_after - n_before == 1,
        f"pend0={sorted(pend0)} pend1={sorted(pend1)} pend2={sorted(pend2)} pend3={sorted(pend3)} "
        f"appr={r_appr} self={r_self} done={r_done} again={r_again} events={n_before}->{n_after} in_event={in_event}",
    )
    author.store.close()
    ci.store.close()


def c37(dsn, project):
    """Запись `completed` цели `task:` снимает `settle_completed` (пост-merge половина
    интеграции после `[x]` в `main`) — ровно названных целей; повтор с тем же ключом — сохранённый ответ, чужая
    неотмеченная цель остаётся."""
    a, ci = make(dsn, project, "local/x/agent/author"), make(dsn, project, "ci/2")
    t1, t2 = "task:conf-c37#T-01", "task:conf-c37#T-02"
    for t in (t1, t2):
        a.release(a.claim(t, 60, resources=[])["lease_id"], "done")
    pend0 = {c["target"] for c in a.store.completed(project)}
    key = f"settle:merged:{'b' * 40}"
    r1 = ci.settle_completed([t1], idempotency_key=key)
    pend1 = {c["target"] for c in a.store.completed(project)}
    r2 = ci.settle_completed([t1, t2], idempotency_key=key)  # тот же ключ — ответ первого, T-02 на месте
    pend2 = {c["target"] for c in a.store.completed(project)}
    r3 = ci.settle_completed([], idempotency_key=f"{key}-empty")
    check(
        tr(
            "coord.conformance.c37.1",
            "C37 completed: settle_completed снимает completed ровно названных task-целей ([x] пост-merge); повтор с тем "
            "же ключом — сохранённый ответ, неназванная цель остаётся; пустой список — ничего",
        ),
        {t1, t2} <= pend0
        and r1.get("cleared") == [t1]
        and t1 not in pend1
        and t2 in pend1
        and r2 == r1
        and t2 in pend2
        and r3.get("cleared") == [],
        f"pend0={sorted(pend0)} r1={r1} pend1={sorted(pend1)} r2={r2} pend2={sorted(pend2)} r3={r3}",
    )
    a.store.close()
    ci.store.close()


STAND_DSN = "postgresql://sdd:sdd@127.0.0.1:5432/sdd_coord"  # умолчание ТЕСТОВ, не конфигурации


def stand_dsn() -> tuple[str, str]:
    """(DSN стенда для тестов, откуда он): литерал `STAND_DSN`, а у проекта с ключом `[stand]` sdd.toml — тот же
    литерал с ЕГО портом (`coord_port`): стенд созданного проекта стоит на своих портах. Меняется только порт;
    `[coord] dsn` не читается."""
    port = sdd.stand_key_port("COORD_PORT")
    if port is None:
        return STAND_DSN, tr("coord.conformance.stand_dsn.1", "по умолчанию тестов")
    return re.sub(r"(@127\.0\.0\.1:)\d+(/)", rf"\g<1>{port}\g<2>", STAND_DSN), tr(
        "coord.conformance.stand_dsn.2", "из ключа [stand] sdd.toml"
    )


def c38(dsn, project):
    """Чтения не пишут: на истёкшей lease и истёкшем ключе
    идемпотентности `list`, `changes`, `status`, `ready`, `read_state`, `store.snapshot`, `store.stats`, `store.completed`,
    `has_release`, `done_lease_ids` и `store.targets_for_leases` не меняют ни строк lease'ов, ни ключей, ни событий; истёкшая
    lease в ответах не видна, `active_leases` — 0; `gc` — одно `expired`, повторный `gc` — ничего. У reference-бэкенда механизм
    проверяется прямо: запись внутри `store._read()` — отказ `ReadOnlySqlTransaction`. Свой проект — счёт не смешивается."""
    p = f"{project}-reads"
    a, b = make(dsn, p, "alice"), make(dsn, p, "observer")
    lease = a.claim("task:conf#T-38", 1, resources=[])["lease_id"]
    a.emit("decision", "ADR-c38", {"summary": "ключ идемпотентности, который истечёт"}, idempotency_key="c38-key")
    with a.store.conn.transaction():
        a.store.conn.execute(
            "UPDATE idempotency SET expires_at = clock_timestamp() - interval '1 day' WHERE project = %s AND key = %s",
            (p, "c38-key"),
        )
    a.store.close()
    time.sleep(1.5)

    def state():
        with b.store.conn.transaction():
            rows = b.store.conn.execute("SELECT count(*) AS n FROM leases WHERE project = %s", (p,)).fetchone()["n"]
            keys = b.store.conn.execute("SELECT count(*) AS n FROM idempotency WHERE project = %s", (p,)).fetchone()[
                "n"
            ]
            kinds = {
                r["kind"]: r["n"]
                for r in b.store.conn.execute(
                    "SELECT kind, count(*) AS n FROM events WHERE project = %s GROUP BY kind", (p,)
                ).fetchall()
            }
        return rows, keys, kinds

    before = state()
    seen, active, name = [], None, ""
    reads = (
        ("list", lambda: b.list()),
        ("changes", lambda: b.changes(0, 1000)),
        ("status", lambda: b.status()),
        ("ready", lambda: b.ready()),
        ("read_state", lambda: b.read_state()),
        ("snapshot", lambda: b.store.snapshot(p)),
        ("stats", lambda: b.store.stats(p)),
        ("completed", lambda: b.store.completed(p)),
        ("has_release", lambda: b.has_release("task:conf#T-38")),
        ("done_lease_ids", lambda: b.done_lease_ids("task:conf#T-38")),
        ("targets_for_leases", lambda: b.store.targets_for_leases(p, [lease])),
    )
    for name, read in reads:
        out = read()
        if name == "list":
            seen = [x["target"] for x in out]
        if name == "stats":
            active = out.get("active_leases")
        if state() != before:
            break
    after = state()
    refused = None  # другой бэкенд без _read — механизм не его забота
    if hasattr(b.store, "_read"):
        try:
            with b.store._read():
                b.store.conn.execute("DELETE FROM leases WHERE project = %s", (p,))
            refused = tr("coord.conformance.c38.2", "записал")
        except Exception as exc:
            refused = type(exc).__name__
    first_gc, second_gc = b.gc(), b.gc()
    after_gc = state()
    ok = (
        before == after
        and "task:conf#T-38" not in seen
        and active == 0
        and refused in (None, "ReadOnlySqlTransaction")
        and after_gc[0] == 0
        and after_gc[1] == 0
        and after_gc[2].get("expired", 0) == before[2].get("expired", 0) + 1
        and first_gc.get("leases_expired") == 1
        and second_gc.get("leases_expired") == 0
    )
    check(
        tr(
            "coord.conformance.c38.3",
            "C38 чтения не пишут: 11 чтений на истёкшей lease и истёкшем ключе — строки, ключи и события без изменений, "
            "lease не видна, active_leases 0; запись внутри _read() — отказ; gc — одно expired, повторный gc — 0",
        ),
        ok,
        tr(
            "coord.conformance.c38.4",
            "before={before} after={after} (последнее чтение: {name}) seen={seen} active={active} _read={refused} "
            "gc={value7}/{value8} after_gc={after_gc}",
            before=before,
            after=after,
            name=name,
            seen=seen,
            active=active,
            refused=refused,
            value7=first_gc.get("leases_expired"),
            value8=second_gc.get("leases_expired"),
            after_gc=after_gc,
        ),
    )
    b.store.close()


def c39(dsn, project):
    """renew и release истёкшей, ещё не перехваченной lease: и
    holder, и чужой получают `lost` — срок проверяется раньше holder'а, как у release; строка не удаляется и `expired` не
    публикуется до gc; gc даёт одно `expired`."""
    p = f"{project}-renew"
    a, b = make(dsn, p, "alice"), make(dsn, p, "bob")
    lease = a.claim("task:conf#T-39", 1, resources=[])["lease_id"]
    time.sleep(1.5)
    own, other, other_release = a.renew(lease), b.renew(lease), b.release(lease, "done")
    rows, expired = _lease_rows(b.store, p, "task:conf#T-39"), _expired(b, "task:conf#T-39")
    b.gc()
    rows_after, expired_after = _lease_rows(b.store, p, "task:conf#T-39"), _expired(b, "task:conf#T-39")
    check(
        tr(
            "coord.conformance.c39.1",
            "C39 renew истёкшей неперехваченной lease: holder и чужой — lost, release чужого — lost; строка ждёт gc, "
            "expired — от gc",
        ),
        own.get("reason") == "lost"
        and other.get("reason") == "lost"
        and other_release.get("reason") == "lost"
        and rows == 1
        and expired == 0
        and rows_after == 0
        and expired_after == 1,
        f"renew holder={own} renew other={other} release other={other_release} rows={rows}→{rows_after} "
        f"expired={expired}→{expired_after}",
    )
    a.store.close()
    b.store.close()


def c40(dsn, project):
    """Идемпотентность без реапа: ключ с истёкшим сроком перезаписывается
    новой мутацией — одно новое событие; повтор уже с живым ключом — тот же ответ без события."""
    p = f"{project}-idem"
    a = make(dsn, p, "alice")
    first = a.emit("decision", "ADR-c40", {"summary": "1"}, idempotency_key="c40-key")
    with a.store.conn.transaction():
        a.store.conn.execute(
            "UPDATE idempotency SET expires_at = clock_timestamp() - interval '1 day' WHERE project = %s AND key = %s",
            (p, "c40-key"),
        )
    second = a.emit("decision", "ADR-c40", {"summary": "2"}, idempotency_key="c40-key")
    third = a.emit("decision", "ADR-c40", {"summary": "3"}, idempotency_key="c40-key")
    events = [e for e in a.changes(0, 1000)["events"] if e["kind"] == "decision" and e["target"] == "ADR-c40"]
    check(
        tr(
            "coord.conformance.c40.1",
            "C40 истёкший ключ идемпотентности перезаписывается: одно новое событие, повтор с живым ключом — тот же ответ",
        ),
        first.get("cursor") != second.get("cursor")
        and second.get("cursor") == third.get("cursor")
        and len(events) == 2,
        f"cursors={first.get('cursor')}/{second.get('cursor')}/{third.get('cursor')} events={len(events)}",
    )
    a.store.close()


def c41(dsn, project):
    """Сериализация переходов заявки: `mr_transition` берёт
    `_lock(project)`, поэтому из N воркеров, одновременно уводящих одну заявку из `enqueued` в `tested`,
    выигрывает ровно один. Без lock'а обе транзакции прочитали бы `enqueued` (READ COMMITTED) и обе
    обновили бы строку: проигравший пошёл бы вливать своё дерево, узнав о проигрыше только после влития.

    Ключ идемпотентности НЕ задаётся: с общим ключом второй вызов получил бы сохранённый ответ первого и
    тест зеленел бы независимо от lock'а — проверялась бы идемпотентность, а не гонка."""
    p = f"{project}-mrlock"
    a = make(dsn, p, "starter")
    a.mr_enqueue("conf-spec", "base-sha-c41", "head-sha-c41", mr_id="q-c41")

    @_in_thread
    def attempt(i):
        s = make(dsn, p, f"worker{i}")
        try:
            return s.mr_transition("q-c41", "tested", gate_result={"ok": True})
        finally:
            s.store.close()

    with cf.ThreadPoolExecutor(max_workers=10) as ex:
        outs = list(ex.map(attempt, range(10)))
    wins = sum(1 for o in outs if o.get("ok"))
    reasons = {o.get("reason") for o in outs if not o.get("ok")}
    state = a.mr_get("q-c41")["state"]
    check(
        tr(
            "coord.conformance.c41.1",
            "C41 10 параллельных переходов одной заявки enqueued→tested → ровно один успех, остальным bad_edge",
        ),
        wins == 1 and state == "tested" and reasons <= {"bad_edge"},
        tr(
            "coord.conformance.c41.2",
            "успехов: {wins} state={state} причины={sorted}",
            wins=wins,
            state=state,
            sorted=sorted(r for r in reasons if r),
        ),
    )
    a.store.close()


def c42(dsn, project):
    """Очередь — FIFO по времени постановки: `mr_list` отдаёт заявки `ORDER BY created_at`.

    Порядки разведены намеренно. Физический порядок строк на свежей таблице совпадает с порядком вставки,
    и при вставке в порядке времени seq scan вернул бы ровно то же, что сортировка: случай сверял бы два
    совпадающих порядка и не отличил бы «убрать ORDER BY» от «оставить». Развести со временем одни id
    мало — это ловит только сортировку по id.

    Поэтому строки вставляются a, b, c (физический порядок = порядок вставки), а `created_at`
    проставляется ОДНИМ UPDATE с CASE, так что FIFO — это b, c, a. Перезапись идёт seq scan'ом, то есть
    физический порядок остаётся a, b, c: «убрать ORDER BY» отличимо от «оставить»."""
    p = f"{project}-mrfifo"
    a = make(dsn, p, "queuer")
    for mr_id in ("q-c42-a", "q-c42-b", "q-c42-c"):
        a.mr_enqueue("conf-spec", "base-c42", f"head-{mr_id}", mr_id=mr_id)
    with a.store.conn.transaction():
        a.store.conn.execute(
            "UPDATE merge_requests SET created_at = clock_timestamp() - CASE id "
            "WHEN 'q-c42-b' THEN interval '3 minutes' WHEN 'q-c42-c' THEN interval '2 minutes' "
            "ELSE interval '1 minute' END WHERE project = %s",
            (p,),
        )
    got = [r["id"] for r in a.store.mr_list(p)]
    want = ["q-c42-b", "q-c42-c", "q-c42-a"]
    check(
        tr("coord.conformance.c42.1", "C42 очередь отдаётся FIFO по created_at, а не по порядку вставки или id"),
        got == want,
        tr("coord.conformance.c42.2", "ожидалось {want}, получено {got}", want=want, got=got),
    )
    a.store.close()


def c43(dsn, project):
    """Заявка, брошенная умершим воркером, возвращается janitor'ом.

    `gc` реапит истёкшие lease'ы, снимает старые события и ключи и возвращает в очередь брошенные заявки
    `merge_requests`: без этого заявка, чей воркер умер между `tested` и `merged`, осталась бы
    нетерминальной навсегда, а `mr_enqueue` по тому же id отвечает `exists` — перепоставить её нельзя.
    Проверяется три вещи сразу, и каждая нужна:
    просроченная возвращается в `enqueued` с `attempts +1`; СВЕЖАЯ в `tested` не трогается (без этого
    условия правило «возвращать всё подряд» тоже было бы зелёным); проект, у которого нет ни истёкших
    lease'ов, ни старых событий, всё равно попадает в обход janitor'а: список проектов для обхода берётся и
    из `merge_requests`, иначе такой проект в обход не попал бы."""
    p = f"{project}-mrgc"
    a = make(dsn, p, "janitor")
    for mr_id in ("q-c43-stale", "q-c43-fresh"):
        a.mr_enqueue("conf-spec", "base-c43", f"head-{mr_id}", mr_id=mr_id)
        a.mr_transition(mr_id, "tested", gate_result={"ok": True})
    with a.store.conn.transaction():
        a.store.conn.execute(
            "UPDATE merge_requests SET updated_at = clock_timestamp() - interval '3 hours' "
            "WHERE project = %s AND id = %s",
            (p, "q-c43-stale"),
        )
    before = a.mr_get("q-c43-stale")["attempts"]
    out = a.gc(all_projects=True, stale_minutes=60)  # all_projects: проект виден janitor'у только через merge_requests
    stale, fresh = a.mr_get("q-c43-stale"), a.mr_get("q-c43-fresh")
    kinds = [e["kind"] for e in a.mr_events("q-c43-stale")]
    check(
        tr(
            "coord.conformance.c43.1",
            "C43 брошенная заявка (tested без движения) возвращается в enqueued с attempts +1; свежая не трогается",
        ),
        stale["state"] == "enqueued"
        and stale["attempts"] == before + 1
        and fresh["state"] == "tested"
        and out.get("mrs_reclaimed") == 1
        and kinds[-1] == "mr_enqueued",
        tr(
            "coord.conformance.c43.2",
            "stale={state} attempts={before}→{attempts} fresh={state_2} reclaimed={value5} события={kinds}",
            state=stale["state"],
            before=before,
            attempts=stale["attempts"],
            state_2=fresh["state"],
            value5=out.get("mrs_reclaimed"),
            kinds=kinds,
        ),
    )
    a.store.close()


def c44(dsn, project):
    """Вид события `refusal`: форма на границе, повторы гасит ключ.

    Три утверждения, и третье — контроль обратного знака: без него «неверная форма отвергается» было
    бы зелено и у реализации, отвергающей ВСЁ. Верная форма проходит и попадает в поток; цель без
    `rule:` и payload без `command` отвергаются `ClientError`; повторная публикация с тем же ключом
    идемпотентности второго события НЕ создаёт — именно это делает цену предсказуемой у исключений
    `ready`, которые повторяются на каждом опросе.
    """
    p = f"{project}-refusal"
    s = make(dsn, p, "refuser")
    key = "refusal:refuser:spec-trailer-required:abc1234"
    payload = {"command": "commit-msg", "sha": "abc1234", "ts": "2026-10-09T15:53:10Z", "count": 1}
    check_emit("refusal", "rule:spec-trailer-required", payload)  # верная форма: не бросает
    for _ in range(2):
        s.emit("refusal", "rule:spec-trailer-required", payload, idempotency_key=key)
    events = [e for e in s.changes(0, limit=200)["events"] if e["kind"] == "refusal"]
    refused = 0
    # Неверные формы: цель без `rule:`, payload без `command`, payload без `ts` и payload с `count: 0`.
    # Последние две отвергаются тоже: без `ts` происхождение события не восстановить, без
    # `count` схлопывание занижает число отказов молча.
    bad_forms = (
        ("spec-trailer-required", payload),
        ("rule:deps_open", {"sha": "x"}),
        ("rule:deps_open", {k: v for k, v in payload.items() if k != "ts"}),
        ("rule:deps_open", {**payload, "count": 0}),
    )
    for target, bad_payload in bad_forms:
        try:
            check_emit("refusal", target, bad_payload)
        except ClientError:
            refused += 1
    check(
        tr(
            "coord.conformance.c44.1",
            "C44 вид refusal: форма проверяется на границе, повторы гасит ключ идемпотентности",
        ),
        len(events) == 1
        and refused == len(bad_forms)
        and events[0]["target"] == "rule:spec-trailer-required"
        and (events[0]["payload"] or {}).get("command") == "commit-msg"
        and (events[0]["payload"] or {}).get("ts") == "2026-10-09T15:53:10Z"
        and (events[0]["payload"] or {}).get("count") == 1,
        tr(
            "coord.conformance.c44.2",
            "событий refusal={len} (ожидалось 1), отвергнутых форм={refused}/{len_2}, payload={value4}",
            len=len(events),
            refused=refused,
            len_2=len(bad_forms),
            value4=events[0]["payload"] if events else None,
        ),
    )
    s.store.close()


def c45(dsn, project):
    """Слив локального следа против НАСТОЯЩЕГО хранилища.

    Зачем отдельно от unit: там `emit` подменён, то есть проверено «что и сколько раз сервис ЗОВЁТ», а не
    «что в ленте появилось». Эта дыра закрывается только здесь — на
    стенде, где лента настоящая, форму проверяет граница, а ключ идемпотентности живёт в store.

    Четыре утверждения, и третье с четвёртым — контроли обратного знака: без них «слив работает» было бы
    зелено и у реализации, публикующей каждую строку отдельным событием (тогда `count` не нужен), и у
    реализации, не двигающей указатель (тогда второй слив удвоил бы ленту).
    """
    import tempfile

    from ..core import tracelog

    p_name = f"{project}-drain"
    s = make(dsn, p_name, "drainer")
    with tempfile.TemporaryDirectory(prefix="sdd-c45-") as tmp:
        prev = os.environ.get(tracelog.TRACE_DIR_ENV)
        prev_dsn = os.environ.get("SDD_COORD_DSN")
        os.environ[tracelog.TRACE_DIR_ENV] = tmp
        # DSN в окружении — не формальность: слив публикует ТОЛЬКО при заданной DSN и спрашивает
        # об этом общий ответчик `sdd.coord_dsn()`, а конформанс идёт с ЯВНОЙ строкой подключения (аргумент
        # или стенд по умолчанию), то есть в окружении её может не быть вовсе. Без этой строки шаг краснел
        # бы с «слито 0» и выглядел дефектом слива, хотя проверял бы отсутствие переменной.
        os.environ["SDD_COORD_DSN"] = dsn
        try:
            tracelog.write("refusal", "commit-msg", "spec-trailer-required", sha="abc1234", holder="drainer")
            tracelog.write("refusal", "commit-msg", "spec-trailer-required", sha="abc1234", holder="drainer")
            tracelog.write("exclusion", "coord ready", "deps_open", sha="abc1234", holder="drainer")
            first = s.drain_trace_outbox()
            again = s.drain_trace_outbox()
        finally:
            for key, before in ((tracelog.TRACE_DIR_ENV, prev), ("SDD_COORD_DSN", prev_dsn)):
                if before is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = before
    events = [e for e in s.changes(0, limit=200)["events"] if e["kind"] == "refusal"]
    by_rule = {e["target"]: (e["payload"] or {}) for e in events}
    collapsed = by_rule.get("rule:spec-trailer-required", {})
    single = by_rule.get("rule:deps_open", {})
    ok = (
        first == 2
        and again == 0
        and len(events) == 2
        and collapsed.get("count") == 2
        and single.get("count") == 1
        and TRACE_TS_RE.match(str(collapsed.get("ts") or "")) is not None
    )
    check(
        tr("coord.conformance.c45.1", "C45 слив следа в настоящую ленту: схлопывание, count, ts и неповторяемость"),
        ok,
        tr(
            "coord.conformance.c45.2",
            "слито {first} (ожидалось 2), повторно {again} (ожидалось 0), событий {len}, count схлопнутой пары "
            "{value4} (ожидалось 2), одиночной {value5} (ожидалось 1), ts {value6!r}",
            first=first,
            again=again,
            len=len(events),
            value4=collapsed.get("count"),
            value5=single.get("count"),
            value6=collapsed.get("ts"),
        ),
    )
    s.store.close()


def c46(dsn, project):
    """Исходы `claim`: отказ по ПРЯМОМУ пересечению следа, выдача с предупреждением по зависимостям.

    Против НАСТОЯЩЕГО хранилища, потому что здесь проверяется не вердикт, а то, что его исполняет ТА ЖЕ
    транзакция, которая вставляет лизу: вердикт держат модульные тесты (чистая `store.overlap_problem`), а
    атомарность и запись — только живая БД. Это ровно та граница, которую модульный набор назвать может, а
    закрыть — нет.

    Пять утверждений, и три из них контроли обратного знака: цель на ресурсе ВНЕ графа зависимостей обязана
    пройти (иначе «отказ» означал бы «отказ всем»), отвергнутая цель обязана ОТСУТСТВОВАТЬ в списке лиз
    (иначе отказ был бы только словами в ответе), а совещательная половина обязана лизу создать.
    """
    p_name = f"{project}-overlap"
    a = make(dsn, p_name, "holder-a")
    b = make(dsn, p_name, "holder-b")
    try:
        first = a.store.claim(
            p_name,
            "task:conf#T-20",
            "holder-a",
            60,
            None,
            ["cmp:x"],
            footprint={"expanded": ["cmp:x", "cmp:y"], "source": "derived"},
        )
        direct = b.store.claim(
            p_name,
            "task:conf#T-21",
            "holder-b",
            60,
            None,
            ["cmp:x"],
            footprint={"expanded": ["cmp:x", "cmp:y"], "source": "derived"},
        )
        dep = b.store.claim(
            p_name,
            "task:conf#T-22",
            "holder-b",
            60,
            None,
            ["cmp:y"],
            footprint={"expanded": ["cmp:y", "cmp:x"], "source": "derived"},
        )
        free = b.store.claim(
            p_name,
            "task:conf#T-23",
            "holder-b",
            60,
            None,
            ["cmp:z"],
            footprint={"expanded": ["cmp:z"], "source": "declared"},
        )
        targets = {x["target"] for x in a.store.list(p_name)}
        blocker = (direct.get("blocked_by") or [{}])[0]
        ok = (
            first.get("ok") is True
            and direct.get("ok") is False
            and blocker.get("holder") == "holder-a"
            and blocker.get("overlap") == ["cmp:x"]
            and "task:conf#T-21" not in targets
            and dep.get("ok") is True
            and "cmp:x" in str(dep.get("warning") or "")
            and "task:conf#T-22" in targets
            and free.get("ok") is True
            and not free.get("warning")
            and "task:conf#T-23" in targets
            and first.get("footprint_source") == "derived"
            and free.get("footprint_source") == "declared"
        )
        check(
            tr(
                "coord.conformance.c46.1",
                "C46 пересечение следа решается в транзакции claim: прямое — отказ с данными, по зависимостям — лиза с "
                "предупреждением",
            ),
            ok,
            tr(
                "coord.conformance.c46.2",
                "первая {value1}, прямое {value2} blocked_by={value3}, по зависимостям {value4} "
                "warning={value5!r}, несвязанная {value6}, лизы {sorted}",
                value1=first.get("ok"),
                value2=direct.get("ok"),
                value3=direct.get("blocked_by"),
                value4=dep.get("ok"),
                value5=str(dep.get("warning"))[:60],
                value6=free.get("ok"),
                sorted=sorted(targets),
            ),
        )
    finally:
        a.store.close()
        b.store.close()


def c47(dsn, project):
    """Цепочка пере-claim: `prev_lease_id` в ответе и в payload события `claimed`.

    Работа шла под лизой, лиза ИСТЕКЛА, цель взята заново — и без цепочки `release(done)` новой лизы не
    сходится с `Lease:` коммитов, то есть задача не отмечается никогда. Истечение здесь настоящее (ttl 1 с и
    пауза), потому что предмет — поведение БД на истёкшей строке, а не арифметика в коде.

    Контроль обратного знака: ЧУЖАЯ истёкшая лиза предшественником не становится — иначе цепочка связала бы
    чужую работу со своим release.
    """
    p_name = f"{project}-chain"
    a = make(dsn, p_name, "holder-a")
    b = make(dsn, p_name, "holder-b")
    try:
        first = a.store.claim(p_name, "task:conf#T-30", "holder-a", 1, None, [])
        other = a.store.claim(p_name, "task:conf#T-31", "holder-a", 1, None, [])
        target = "task:conf#T-32"
        expired = a.store.claim(p_name, target, a.holder, 1)
        foreign_target = "task:conf#T-33"
        a.store.claim(p_name, foreign_target, a.holder, 1)
        time.sleep(1.5)
        again = a.store.claim(p_name, "task:conf#T-30", "holder-a", 60, None, [])
        foreign = b.store.claim(p_name, "task:conf#T-31", "holder-b", 60, None, [])
        a.store.gc(p_name)
        isolated = a.store.claim(project, target, a.holder, 60)
        a.store.release(isolated["lease_id"], a.holder, "abandoned", project=project)
        after_gc = a.store.claim(p_name, target, a.holder, 60)
        late = a.release(expired["lease_id"], "done")
        a.release(after_gc["lease_id"], "done")
        chain = a.lease_chain(target)
        taken = b.store.claim(p_name, foreign_target, b.holder, 60)
        b.release(taken["lease_id"], "abandoned")
        returned = a.store.claim(p_name, foreign_target, a.holder, 60)
        events = [
            e
            for e in a.store.changes(p_name, 0, limit=200)["events"]
            if e["kind"] == "claimed" and e["target"] == "task:conf#T-30"
        ]
        payloads = [e["payload"] or {} for e in events]
        chained = [x for x in payloads if x.get("prev_lease_id")]
        ok = (
            again.get("prev_lease_id") == first.get("lease_id")
            and len(chained) == 1
            and chained[0]["prev_lease_id"] == first.get("lease_id")
            and foreign.get("prev_lease_id") is None
            and late.get("reason") == "lost"
            and after_gc.get("prev_lease_id") == expired["lease_id"]
            and chain.get(after_gc["lease_id"]) == expired["lease_id"]
            and all(x.get("ok") and "prev_lease_id" not in x for x in (isolated, taken, returned))
            and other.get("ok") is True
        )
        check(
            tr(
                "coord.conformance.c47.1",
                "C47 пере-claim той же цели тем же holder'ом записывает prev_lease_id; чужая истёкшая лиза "
                "предшественником не становится",
            ),
            ok,
            tr(
                "coord.conformance.c47.2",
                "ответ prev={value1}, первая {value2}, событий claimed с prev {len}, чужой prev={value4}",
                value1=again.get("prev_lease_id"),
                value2=first.get("lease_id"),
                len=len(chained),
                value4=foreign.get("prev_lease_id"),
            ),
        )
    finally:
        a.store.close()
        b.store.close()


def c48(dsn, project):
    """Освобождённая лиза отличается от истёкшей — на НАСТОЯЩЕМ хранилище.

    В таблице лиз строки нет в обоих случаях (`release` её удаляет, истечение снимает реап), поэтому
    различие живёт только в событии `released`, и читатель ключуется по `lease_id`. Проверяются ТРИ
    случая, а не один: без них «различает» неотличимо от «всегда released» и от «всегда lost».

    Третий случай — тот, на котором ошибается напрашивающаяся реализация: лизу снял ДРУГОЙ holder
    (`force` от имени человека — так интегратор закрывает лизу агента пост-merge), эмитентом события
    стоит он, а владельцем остаётся агент, и назвать владельца может только `payload.from_holder`.
    Истечение проверяется паузой, а не арифметикой: предмет — поведение БД на истёкшей строке.
    """
    p_name = f"{project}-relfact"
    a = make(dsn, p_name, "holder-a")
    b = make(dsn, p_name, "holder-b")
    try:
        own = a.store.claim(p_name, "task:conf#T-40", "holder-a", 60, None, [])
        a.store.release(own["lease_id"], "holder-a", "done", None, False, None, None, p_name)
        gone = a.store.claim(p_name, "task:conf#T-41", "holder-a", 1, None, [])
        taken = a.store.claim(p_name, "task:conf#T-42", "holder-a", 60, None, [])
        b.store.release(taken["lease_id"], "holder-b", "done", None, True, "человек", None, p_name)
        time.sleep(1.5)  # T-41 истекает; событие released по ней не появится
        a.store.claim(p_name, "task:conf#T-41", "holder-a", 60, None, [])  # реап снимает истёкшую строку
        f_own = a.store.release_fact(p_name, own["lease_id"])
        f_gone = a.store.release_fact(p_name, gone["lease_id"])
        f_taken = a.store.release_fact(p_name, taken["lease_id"])
        ok = (
            f_own is not None
            and f_own.get("released_by") == "holder-a"
            and not f_own.get("from_holder")
            and f_gone is None
            and f_taken is not None
            and f_taken.get("from_holder") == "holder-a"
            and f_taken.get("released_by") == "holder-b"
        )
        check(
            tr(
                "coord.conformance.c48.2",
                "C48 читатель по lease_id различает освобождение и истечение; при force владельца называет from_holder, "
                "а не эмитент",
            ),
            ok,
            tr(
                "coord.conformance.c48.3",
                "своя={f_own}, истёкшая={f_gone}, снятая чужим={f_taken}",
                f_own=f_own,
                f_gone=f_gone,
                f_taken=f_taken,
            ),
        )
    finally:
        a.store.close()
        b.store.close()


def c49(dsn, project):
    """Разрыв продлений виден читателю на настоящем хранилище, оба знака.

    Три состояния одной живой лизы, и все три — от часов БД, а не от арифметики в тесте:
    свежая (только что взята) → признака нет; разрыв больше порога `ttl/3` → признак есть;
    только что продлена → признака снова нет. Порог здесь настоящий: ttl 10 с даёт 3,33 с, пауза 5,5 с
    заведомо больше его и заведомо меньше самого ttl, то есть лиза в этот момент ЖИВА и читателем видна.

    Запас до истечения выбран в секундах, а не в долях ttl, и это не осторожность, а расчёт: между
    паузой и чтением машина добавляет к паузе свою задержку, а шаг делает ДВА запроса к БД, и ни то, ни
    другое с ttl не растёт. При ttl в несколько секунд и той же доле паузы на эти запросы под нагрузкой
    оставалось бы около секунды — шаг проходил бы, но ложный красный был бы вопросом загрузки, а не
    предмета. При ttl 10 с от конца паузы до истечения лизы остаётся четыре с половиной секунды за вычетом
    задержки машины.

    Модульный набор проверяет арифметику правила на поданных строках; здесь проверяется то, чего он
    увидеть не может: что `expires_at - renewed_at`, записанные ОДНИМ оператором сервера, и есть ttl
    последнего продления.
    """
    p_name = f"{project}-renewgap"
    a = make(dsn, p_name, "holder-a")
    target = "task:conf#T-40"

    def row():
        found = [r for r in a.list() if r["target"] == target]
        return found[0] if found else None

    try:
        lease = a.store.claim(p_name, target, "holder-a", 10, None, [])
        fresh = row()
        time.sleep(5.5)
        stalled = row()
        a.renew(lease["lease_id"], 10)
        renewed = row()
        # Возрасты сравниваются с ЯВНОЙ проверкой на None, а не через `or`-умолчание: `renew_age_s`
        # законно бывает РОВНО 0.0 (продлили только что), ноль ложен, и `(age or 99) < 3.3` давало бы False
        # на верном состоянии: шаг краснел бы со строкой «после renew: stalled=False age=0.0» при всех трёх
        # верных состояниях — красный от идиомы, а не от предмета.
        # `None` («поля нет, участник старый») и `0.0` («только что продлили») — разные факты.
        s_age, r_age = stalled.get("renew_age_s"), renewed.get("renew_age_s")
        ok = (
            fresh is not None
            and stalled is not None
            and renewed is not None
            and fresh.get("renewed_at")
            and fresh.get("renew_stalled") is False
            and stalled.get("renew_stalled") is True
            and s_age is not None
            and s_age >= 3.4
            and renewed.get("renew_stalled") is False
            and r_age is not None
            and r_age < 3.3
        )
        check(
            tr(
                "coord.conformance.c49.1",
                "C49 читатель видит разрыв продлений на живой лизе и молчит о свежей и о только что продлённой (порог из "
                "ttl самой лизы)",
            ),
            ok,
            tr(
                "coord.conformance.c49.2",
                "свежая: stalled={value1} age={value2}; после паузы: stalled={value3} age={value4}; после renew: "
                "stalled={value5} age={value6}",
                value1=None if not fresh else fresh.get("renew_stalled"),
                value2=None if not fresh else fresh.get("renew_age_s"),
                value3=None if not stalled else stalled.get("renew_stalled"),
                value4=None if not stalled else stalled.get("renew_age_s"),
                value5=None if not renewed else renewed.get("renew_stalled"),
                value6=None if not renewed else renewed.get("renew_age_s"),
            ),
        )
    finally:
        a.store.close()


def c50():
    """`excluded` объясняет и отсев ГЕЙТОМ, а принятую спеку не объясняет; число найденных приходит до
    обрезки.

    Шаг чистый, как C25: `compute_ready` не ходит ни в хранилище, ни в git. Он стоит в конформансе потому,
    что `excluded` и его причины — величина КОНТРАКТА (§2, §5.3), которую читают ДРУГИЕ участники, а не
    только тесты платформы: перечень причин открытый, и участник, которому обещали четыре, пятую посчитал
    бы ошибкой инструмента.

    Обе половины в одном шаге, иначе он не отличает починку от поломки: негейтнутые спеки объясняются
    (своей причиной каждая), а `done`-спека не даёт НИ ОДНОЙ строки — объяснять принятые значило бы
    вытеснить полезные исключения из окна `explain_limit`.

    Третья половина — про обрезку: `explain_limit=1` режет список, а `explain_limit=None` НЕ режет, и
    именно поэтому граница `ready()` может назвать число найденных рядом с показанными.
    """
    plan_draft = spec("plan-draft", ["cmp:z"], [("T-01", "P0", [], False)])
    plan_draft["plan_status"] = "draft"
    model = {
        "registry": REGISTRY,
        "specs": [
            spec("gated", ["cmp:x"], [("T-01", "P0", [], False)]),
            spec(
                "req-in-review", ["cmp:y"], [("T-01", "P0", [], False), ("T-02", "P1", [], False)], status="in-review"
            ),
            spec("accepted", ["cmp:z"], [("T-01", "P0", [], False)], status="done"),
            plan_draft,
        ],
    }
    cands, excl, _ = compute_ready(model, [], holder="me")
    by: dict[str, set] = {}
    for e in excl:
        by.setdefault(e["spec"], set()).add(e["reason"])
    _, few, _ = compute_ready(model, [], holder="me", explain_limit=1)
    _, whole, _ = compute_ready(model, [], holder="me", explain_limit=None)
    check(
        tr(
            "coord.conformance.c50.1",
            "C50 excluded объясняет отсев гейтом двумя причинами, принятую спеку не объясняет, explain_limit=None не "
            "режет",
        ),
        by.get("req-in-review") == {"not_approved"}
        and by.get("plan-draft") == {"plan_not_approved"}
        and "accepted" not in by
        and "gated" not in by
        and [c["target"] for c in cands] == ["task:gated#T-01"]
        and len(few) == 1
        and len(whole) == 3,
        f"by={ ({k: sorted(v) for k, v in by.items()}) } cands={[c['target'] for c in cands]} "
        f"few={len(few)} whole={len(whole)}",
    )


def c51(dsn, project):
    """Ключ идемпотентности называет ПОПЫТКУ перехода, а не заявку.

    C41 проверяет сериализацию и ключ НЕ задаёт вовсе — иначе он мерил бы кэш вместо lock'а. Здесь
    проверяется то, что делает воркер: ключ строит `worker.attempt_key`, и он несёт заход (`attempts`
    строки) и личность сервиса. Без личности десять воркеров одного захода адресуют кэш одним ключом, и
    девять получают записанный первым ответ `tested ok` — отказ приходит из кэша ЧУЖИМ УСПЕХОМ, а не от
    машины состояний, и проигравший идёт вливать по вердикту победителя.

    Вторая половина — `expected_state`, и она проверяется там, где ребро ЗАКОННО: строка в `tested`,
    переход `merged` разрешён, но вызывающий решал по `enqueued` — отказ `state_moved`, а не применение.
    Контроль того же знака рядом: тот же переход без `expected_state` проходит, то есть отказ дало
    предусловие вызывающего, а не машина рёбер.
    """
    from . import worker

    p = f"{project}-mrattempt"
    a = make(dsn, p, "local/h/u/starter/s0")
    a.mr_enqueue("conf-spec", "base-c51", "head-c51", mr_id="q-c51")
    row = a.mr_get("q-c51")
    holders = [f"local/h/u/worker{i}/s{i}" for i in range(10)]

    @_in_thread
    def attempt(holder):
        s = make(dsn, p, holder)
        try:
            # ключ берётся у НАСТОЯЩЕГО сервиса воркера, а не собирается здесь из holder'а:
            # собранная копия мерила бы копию
            key = worker.attempt_key(s, "q-c51", "tested", row)
            return key, s.mr_transition(
                "q-c51", "tested", gate_result={"ok": True}, expected_state="enqueued", idempotency_key=key
            )
        finally:
            s.store.close()

    with cf.ThreadPoolExecutor(max_workers=10) as ex:
        pairs = list(ex.map(attempt, holders))
    keys = {k for k, _ in pairs}
    outs = [o for _, o in pairs]
    wins = sum(1 for o in outs if o.get("ok"))
    reasons = {o.get("reason") for o in outs if not o.get("ok")}
    check(
        tr(
            "coord.conformance.c51.1",
            "C51 ключ попытки различает воркеров одного захода: 10 параллельных переходов → один успех, остальным свой "
            "отказ состоянием, а не чужой ответ из кэша",
        ),
        len(keys) == 10 and wins == 1 and reasons == {"state_moved"} and a.mr_get("q-c51")["state"] == "tested",
        tr(
            "coord.conformance.c51.2",
            "ключей {len}/10 успехов {wins} причины={sorted} state={state}",
            len=len(keys),
            wins=wins,
            sorted=sorted(r for r in reasons if r),
            state=a.mr_get("q-c51")["state"],
        ),
    )
    # предусловие судится ОТДЕЛЬНО от ребра: `tested → merged` законно, и без expected_state пройдёт
    moved = a.mr_transition("q-c51", "merged", expected_state="enqueued", idempotency_key="c51-merged-stale")
    after = a.mr_get("q-c51")["state"]
    control = a.mr_transition("q-c51", "merged", idempotency_key="c51-merged-control")
    check(
        tr(
            "coord.conformance.c51.3",
            "C51б expected_state отказывает `state_moved` на ЗАКОННОМ ребре, если строка ушла; без него тот же переход "
            "проходит",
        ),
        moved.get("ok") is False
        and moved.get("reason") == "state_moved"
        and after == "tested"
        and control.get("ok") is True,
        tr(
            "coord.conformance.c51.4",
            "отказ={value1} state после отказа={after} контроль={value3}",
            value1=moved.get("reason"),
            after=after,
            value3=control.get("ok"),
        ),
    )
    a.store.close()


def _events_of(store, project: str) -> list[dict]:
    """События проекта по курсору — прямо из таблицы: проверяется, ЧТО сборщик оставил, а не что отдаёт лента."""
    with store.conn.transaction():
        return store.conn.execute(
            "SELECT cursor, kind, target, payload->>'id' AS rid FROM events WHERE project = %s ORDER BY cursor",
            (project,),
        ).fetchall()


def _age_events(dsn: str, project: str, where: str, params: tuple, days: int = 400) -> None:
    """Состарить события проекта: сборщик судит `ts`, а ждать 400 суток тест не может."""
    import psycopg

    with psycopg.connect(dsn, autocommit=True) as c:
        c.execute(
            f"UPDATE events SET ts = ts - make_interval(days => %s) WHERE project = %s AND ({where})",
            (days, project, *params),
        )


def _text_inverted(n: int) -> int:
    """Число, которое со `n` упорядочено строкой обратно порядку чисел: меньше `n`, но строкой больше (несколько
    девяток), а если `n` начинается теми же девятками — больше `n`, но строкой меньше (следующая степень десяти).
    Горизонт, сравниваемый строками, на такой паре ошибается при любой нумерации курсоров."""
    s = str(n)
    for k in range(len(s) - 1, 0, -1):
        if not s.startswith("9" * k):
            return int("9" * k)
    return 10 ** len(s)


def c52(dsn, project):
    """Сборщик по закону хранения: события целей с записью `completed` или строкой `leases` и события открытых
    замечаний хранятся при любом возрасте; закрытое замечание старше горизонта снимается целиком (`add` и все
    `resolve`), закрытое с `resolve` моложе горизонта остаётся; прочее старое снимается, молодое остаётся. Реап
    идёт раньше удаления: события истёкшей лизы теряют защиту в том же проходе. Горизонт ленты (`oldest_cursor`)
    — наибольший удалённый курсор плюс один, а не наименьший сохранённый: курсор в разрыве между хранимым старым
    событием и горизонтом получает `resync`, курсор над горизонтом — нет; горизонт при снятии прежде защищённых
    НИЗКИХ курсоров не опускается (GREATEST). Свёртка замечаний видит открытое замечание ниже горизонта, её
    `since_cursor` — тот же горизонт. Обход с 0 по ленте, где хранимых ниже горизонта больше страницы: `sdd sync`
    без ложного `resync`, метрика дочитывает всё.

    Входы выбраны так, чтобы каждое правило отличалось от ближайшей ошибки: событие в несколько суток (горизонт
    в сутках, а не в часах) остаётся; замечание, закрытое отказом, и замечание с двумя `resolve` снимаются целиком;
    наибольший удалённый курсор — не замечание, а старое событие цели, поэтому горизонт судит оба удаления; тот же
    номер замечания, открытого и закрытого в ДРУГОМ проекте, открытое замечание этого проекта не закрывает; проход
    по всем проектам снимает старые события и у проекта без лиз и заявок. Горизонт сравнивается числами: на
    отдельном проекте прежнее значение подобрано так, что строкой оно упорядочено с удалённым курсором обратно.
    Проект с событиями без строки горизонта отдаёт `oldest_cursor` — свой наименьший курсор."""
    import psycopg

    from ..core.metrics import coordination_events
    from ..core.taskcmd import drain

    p, p_twin, p_solo = f"{project}-c52", f"{project}-c52-twin", f"{project}-c52-solo"
    p_num = f"{project}-c52-num"
    a = make(dsn, p, "alice")
    t_rec, t_lease, t_exp, t_free, t_young, t_mid, t_late = (f"task:conf#T-52{x}" for x in "rlxfymz")
    lease = a.claim(t_rec, 60, resources=[])["lease_id"]
    a.release(lease, "done")  # запись completed
    live = a.claim(t_lease, 3600, resources=[])["lease_id"]  # живая лиза
    a.claim(t_exp, 1, resources=[])  # истечёт до прохода
    lease = a.claim(t_free, 60, resources=[])["lease_id"]
    a.release(lease, "abandoned")  # ни записи, ни лизы
    lease = a.claim(t_young, 60, resources=[])["lease_id"]
    a.release(lease, "abandoned")  # молодая
    lease = a.claim(t_mid, 60, resources=[])["lease_id"]
    a.release(lease, "abandoned")  # несколько суток
    spec_id = "feat-c52"
    r_open, r_closed, r_fresh, r_rej = (a.next_remark_id(spec_id) for _ in range(4))

    def remark(rid, state, svc=None, key="", **extra):
        payload = {
            "id": rid,
            "spec": spec_id,
            "doc": "plan",
            "req": "REQ-02",
            "text": "замечание",
            "by": "alice",
            "to": "bob",
            "state": state,
            "at": "2026-09-01 12:00",
            **extra,
        }
        (svc or a).emit("remark", f"spec:{spec_id}", payload, idempotency_key=f"{p}-{rid}-{state}{key}")

    remark(r_open, "open")
    remark(r_closed, "open")
    remark(r_closed, "accepted", why="")
    remark(r_closed, "accepted", key="-2", why="")
    remark(r_fresh, "open")
    remark(r_rej, "open")
    remark(r_rej, "rejected", why="не по требованию")
    twin = make(dsn, p_twin, "alice")  # тот же номер в другом проекте, открыт и закрыт позже
    remark(r_open, "open", svc=twin, key="-twin")
    remark(r_open, "accepted", svc=twin, key="-twin", why="")
    lease = a.claim(t_late, 60, resources=[])["lease_id"]
    a.release(lease, "abandoned")  # выше всех замечаний
    time.sleep(1.5)  # лиза t_exp истекла
    _age_events(dsn, p, "target = ANY(%s)", ([t_rec, t_lease, t_exp, t_free, t_late],))
    _age_events(dsn, p, "target = %s", (t_mid,), days=5)
    _age_events(dsn, p, "kind = 'remark' AND payload->>'id' = ANY(%s)", ([r_open, r_closed, r_fresh, r_rej],))
    _age_events(dsn, p_twin, "kind = 'remark'", ())
    remark(r_fresh, "accepted", why="")  # resolve моложе горизонта
    before = _events_of(a.store, p)

    def cursors(rows, pred):
        return [r["cursor"] for r in rows if pred(r)]

    def of_remark(rid):
        return cursors(before, lambda r: r["kind"] == "remark" and r["rid"] == rid)

    gone_expected = (
        cursors(before, lambda r: r["target"] in (t_free, t_exp, t_late)) + of_remark(r_closed) + of_remark(r_rej)
    )
    kept_old = cursors(before, lambda r: r["target"] in (t_rec, t_lease)) + of_remark(r_open) + of_remark(r_fresh)
    young = cursors(before, lambda r: r["target"] in (t_young, t_mid))
    a.store.gc(p, 30)
    present = {r["cursor"] for r in _events_of(a.store, p)}
    stored = set(kept_old) <= present and set(young) <= present
    removed = not (set(gone_expected) & present)
    mid_kept = set(cursors(before, lambda r: r["target"] == t_mid)) <= present
    closed_whole = len(of_remark(r_closed)) == 3 and not (set(of_remark(r_closed)) & present)
    rej_gone = not (set(of_remark(r_rej)) & present)
    twin_kept = set(of_remark(r_open)) <= present
    horizon = a.changes(0, 1000)["oldest_cursor"]
    top = max(gone_expected)
    late_top = top == max(cursors(before, lambda r: r["target"] == t_late))  # наибольший удалённый — не замечание
    horizon_ok = horizon == top + 1 and min(present) < horizon - 1 and late_top
    gap = min(kept_old)
    resync_ok = "resync" in a.changes(gap, 5) and "resync" not in a.changes(horizon, 5)
    rm = a.remarks(spec=spec_id)
    states = {r["id"]: r["state"] for r in rm["remarks"]}
    fold_ok = (
        states.get(r_open) == "open"
        and r_closed not in states
        and r_rej not in states
        and states.get(r_fresh) == "accepted"
        and rm["since_cursor"] == horizon
        and rm["orphan_resolves"] == []
    )
    low = cursors(before, lambda r: r["target"] == t_lease)  # ниже горизонта
    a.release(live, "abandoned")  # защита снята
    a.store.gc(p, 30)
    present2 = {r["cursor"] for r in _events_of(a.store, p)}
    horizon2 = a.changes(0, 1000)["oldest_cursor"]
    greatest_ok = not (set(low) & present2) and max(low) < horizon - 1 and horizon2 == horizon
    below = sorted(c for c in present2 if c < horizon2)
    got, page = drain(a, 0, 2)
    evs, why, trunc = coordination_events(limit=2, svc=a)
    walk_ok = (
        len(below) > 2
        and "resync" not in page
        and len(got) == len(present2)
        and why == ""
        and trunc == ""
        and len(evs) == len(present2)
    )
    twin_min = min(r["cursor"] for r in _events_of(twin.store, p_twin))
    fallback_ok = twin.changes(0, 1000)["oldest_cursor"] == twin_min  # строки горизонта у него нет
    num = make(dsn, p_num, "alice")
    lease = num.claim("task:conf#T-52n", 60, resources=[])["lease_id"]
    num.release(lease, "abandoned")
    _age_events(dsn, p_num, "true", ())
    num_top = max(r["cursor"] for r in _events_of(num.store, p_num))
    prior = _text_inverted(num_top)
    with psycopg.connect(dsn, autocommit=True) as c:
        c.execute(
            "INSERT INTO coord_project_state (project, key, value) VALUES (%s, 'events_horizon', %s)",
            (p_num, str(prior)),
        )
    num.store.gc(p_num, 30)
    numeric_ok = num.changes(0, 5)["oldest_cursor"] == max(num_top, prior) + 1 and (str(prior) > str(num_top)) == (
        prior < num_top
    )
    solo = make(dsn, p_solo, "alice")  # только старые события: ни лиз, ни заявок
    lease = solo.claim("task:conf#T-52s", 60, resources=[])["lease_id"]
    solo.release(lease, "abandoned")
    _age_events(dsn, p_solo, "true", ())
    every = a.store.gc(None, 30)
    solo_ok = p_solo in every.get("projects", []) and not _events_of(solo.store, p_solo)
    check(
        tr(
            "coord.conformance.c52.2",
            "C52 сборщик хранит события целей с записью или лизой и открытых замечаний при любом возрасте, закрытое "
            "замечание снимает целиком; горизонт ленты — от удалённого курсора, при снятии прежде защищённых низких "
            "курсоров не опускается; обход с 0 под горизонтом — без ложного resync",
        ),
        stored
        and removed
        and mid_kept
        and closed_whole
        and rej_gone
        and twin_kept
        and horizon_ok
        and resync_ok
        and fold_ok
        and greatest_ok
        and walk_ok
        and solo_ok
        and fallback_ok
        and numeric_ok,
        f"stored={stored} removed={removed} mid_kept={mid_kept} closed_whole={closed_whole} rej_gone={rej_gone} "
        f"twin_kept={twin_kept} horizon={horizon} top={top} late_top={late_top} gap={gap} resync_ok={resync_ok} "
        f"fold={states} since={rm['since_cursor']} orphans={rm['orphan_resolves']} low={low} "
        f"horizon2={horizon2} below={len(below)} sync_resync={'resync' in page} got={len(got)} "
        f"metrics={len(evs)}/{why!r}/{trunc!r} present={len(present2)} solo_ok={solo_ok} "
        f"fallback_ok={fallback_ok} numeric_ok={numeric_ok} num_top={num_top} prior={prior}",
    )
    a.store.close()
    twin.store.close()
    solo.store.close()
    num.store.close()


def c53(dsn, project):
    """Запись `completed` невлитой цели в 400 суток сборщик не снимает — возраст не факт; снимает факт (пост-merge
    половина по отметке). `status` и `stats` называют возраст старшей записи целым числом секунд — рядом лежит
    свежая запись, поэтому «старшей», а не любой; записей нет — null, а не 0."""
    import psycopg

    p = f"{project}-c53"
    a = make(dsn, p, "alice")
    t, t_new = "task:conf#T-53", "task:conf#T-53-new"
    for x in (t, t_new):
        lease = a.claim(x, 60, resources=[])["lease_id"]
        a.release(lease, "done")
    with psycopg.connect(dsn, autocommit=True) as c:
        c.execute("UPDATE completed SET at = at - interval '400 days' WHERE project = %s AND target = %s", (p, t))
    out = a.store.gc(p, 30)
    kept = t in [r["target"] for r in a.store.completed(p)]
    age = a.store.stats(p).get("completed_oldest_s")
    observer = make(dsn, p, "observer")
    seen = observer.status().get("completed_oldest_s")
    observer.store.close()
    age_ok = type(age) is int and age >= 400 * 86400 and type(seen) is int and seen >= 400 * 86400
    try:
        json.dumps({"age": age, "seen": seen})
        serial = True
    except TypeError:
        serial = False
    a.settle_completed([t, t_new], idempotency_key=f"{p}-settle")
    gone = not {t, t_new} & {r["target"] for r in a.store.completed(p)}
    empty = a.store.stats(p).get("completed_oldest_s", tr("coord.conformance.c53.1", "нет ключа"))
    check(
        tr(
            "coord.conformance.c53.2",
            "C53 запись completed невлитой цели сборщик не снимает по возрасту, факт снимает; status называет возраст "
            "старшей записи целым числом, без записей — null",
        ),
        kept and out.get("completed_deleted") == 0 and age_ok and serial and gone and empty is None,
        f"kept={kept} completed_deleted={out.get('completed_deleted')} age={age!r} status={seen!r} "
        f"serial={serial} gone={gone} empty={empty!r}",
    )
    a.store.close()


def c54(dsn, project):
    """Суточный проход сборщика (`gc(daily=True)`) — режим шага `sdd integrate`. Упавший проход — в снятии записей
    по отметкам или в теле сборщика — откатывается целиком: записи и события на месте, метки нет. Первый проход
    снимает записи ровно целей `settle_targets` и старые события и ставит метку; второй в те же сутки пропущен —
    `ran: false` с числом записей и возрастом старшей, метка та же. Ручной `gc` идёт и при свежей метке и её не
    трогает. Метка в 23 часа — пропуск, в 24,5 — снова проход. Два одновременных вызова дают один проход: замок
    проекта берётся до чтения метки. Ответы сериализуются в JSON.

    Снятие записей идёт раньше тела: старые события снятой цели уходят тем же проходом, а у цели с записью — на
    месте; защиту даёт строка `completed`, а не событие `released{done}` (оно есть у обеих). Запись в 400 суток
    суточный проход не снимает: возраст не факт. Та же цель в другом проекте — не цель этого прохода. Живой ключ
    идемпотентности проекта проход не снимает — только просроченные."""
    import psycopg

    p, p_other = f"{project}-c54", f"{project}-c54-other"
    a = make(dsn, p, "alice")
    t_marked, t_kept, t_free, t_free2 = (f"task:conf#T-54{x}" for x in "mkfg")
    for t in (t_marked, t_kept):
        lease = a.claim(t, 60, resources=[])["lease_id"]
        a.release(lease, "done")
    lease = a.claim(t_free, 60, resources=[])["lease_id"]
    a.release(lease, "abandoned", idempotency_key=f"{p}-free")
    _age_events(dsn, p, "target = ANY(%s)", ([t_free, t_marked, t_kept],))
    with psycopg.connect(dsn, autocommit=True) as c:
        c.execute("UPDATE completed SET at = at - interval '400 days' WHERE project = %s AND target = %s", (p, t_kept))
    other = make(dsn, p_other, "alice")
    lease = other.claim(t_marked, 60, resources=[])["lease_id"]
    other.release(lease, "done")

    def mark():
        with psycopg.connect(dsn, autocommit=True) as c:
            row = c.execute(
                "SELECT updated_at FROM coord_project_state WHERE project = %s AND key = 'gc_last_run'", (p,)
            ).fetchone()
        return row[0] if row else None

    def age_mark(minutes):
        with psycopg.connect(dsn, autocommit=True) as c:
            c.execute(
                "UPDATE coord_project_state SET updated_at = updated_at - make_interval(mins => %s) "
                "WHERE project = %s AND key = 'gc_last_run'",
                (minutes, p),
            )

    def idem_rows():
        with psycopg.connect(dsn, autocommit=True) as c:
            return c.execute(
                "SELECT count(*) FROM idempotency WHERE project = %s AND key = %s", (p, f"{p}-free")
            ).fetchone()[0]

    def records():
        return sorted(r["target"] for r in a.store.completed(p))

    failed = {}
    for table in ("completed", "events"):  # снятие по отметкам, затем тело сборщика
        fn = f"c54_fail_{table}"
        with psycopg.connect(dsn, autocommit=True) as c:
            c.execute(
                f"CREATE FUNCTION {fn}() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN "
                f"IF OLD.project = '{p}' THEN RAISE EXCEPTION 'проход упал'; END IF; RETURN OLD; END $$"
            )
            c.execute(f"CREATE TRIGGER {fn} BEFORE DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION {fn}()")
        try:
            n_before = len(_events_of(a.store, p))
            try:
                a.gc(30, daily=True, settle_targets=[t_marked])
                raised = False
            except Exception:
                raised = True
            failed[table] = (
                raised
                and mark() is None
                and records() == sorted([t_marked, t_kept])
                and len(_events_of(a.store, p)) == n_before
            )
        finally:
            with psycopg.connect(dsn, autocommit=True) as c:
                c.execute(f"DROP TRIGGER IF EXISTS {fn} ON {table}")
                c.execute(f"DROP FUNCTION IF EXISTS {fn}()")
    ev_before = _events_of(a.store, p)
    idem_before = idem_rows()
    first = a.gc(30, daily=True, settle_targets=[t_marked])
    m1 = mark()
    after_first = {r["cursor"] for r in _events_of(a.store, p)}
    marked_ev = [r["cursor"] for r in ev_before if r["target"] == t_marked]
    kept_ev = [r["cursor"] for r in ev_before if r["target"] == t_kept]
    settle_first = bool(marked_ev) and not (set(marked_ev) & after_first) and set(kept_ev) <= after_first
    old_record_kept = t_kept in records()
    other_kept = t_marked in [r["target"] for r in other.store.completed(p_other)]
    idem_kept = idem_before == 1 and idem_rows() == 1
    second = a.gc(30, daily=True, settle_targets=[t_kept])
    passed = (
        first.get("ran") is True
        and first.get("settled") == [t_marked]
        and first.get("completed_deleted") == 1
        and first.get("events_deleted", 0) >= 1
        and m1 is not None
    )
    skipped = (
        second.get("ran") is False
        and records() == [t_kept]
        and mark() == m1
        and second.get("completed_pending") == 1
        and type(second.get("completed_oldest_s")) is int
    )
    lease = a.claim(t_free2, 60, resources=[])["lease_id"]
    a.release(lease, "abandoned")
    _age_events(dsn, p, "target = %s", (t_free2,))
    manual = a.gc(30)
    manual_ok = manual.get("events_deleted", 0) >= 1 and mark() == m1 and "ran" not in manual
    age_mark(23 * 60)
    young = a.gc(30, daily=True)
    age_mark(90)  # 24,5 часа: старше суток, моложе 25 часов
    old = a.gc(30, daily=True)
    boundary = young.get("ran") is False and old.get("ran") is True
    age_mark(25 * 60)
    raw = psycopg.connect(dsn, autocommit=False)
    raw.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (p,))  # держим замок → оба вызова ждут
    outs = []

    @_in_thread
    def call(i):
        s = make(dsn, p, f"gc-{i}")
        try:
            outs.append(s.gc(30, daily=True))
        finally:
            s.store.close()

    threads = [threading.Thread(target=call, args=(i,)) for i in range(2)]
    for th in threads:
        th.start()
    time.sleep(0.5)
    raw.commit()
    raw.close()
    for th in threads:
        th.join(15)
    one = sorted(bool(o.get("ran")) for o in outs) == [False, True]
    try:
        json.dumps([first, second, manual, young, old, *outs])
        serial = True
    except TypeError:
        serial = False
    check(
        tr(
            "coord.conformance.c54.2",
            "C54 суточный проход сборщика: второй в те же сутки пропущен, два параллельных — один проход, упавший — без "
            "метки; метка старше суток — снова проход, ручной gc метку не трогает, снимаются только переданные цели",
        ),
        all(failed.values())
        and len(failed) == 2
        and passed
        and skipped
        and manual_ok
        and boundary
        and one
        and serial
        and settle_first
        and old_record_kept
        and other_kept
        and idem_kept,
        f"failed={failed} first={first} second={second} manual={manual.get('events_deleted')} "
        f"mark_kept={mark() is not None} young={young.get('ran')} old={old.get('ran')} "
        f"parallel={[o.get('ran') for o in outs]} serial={serial} settle_first={settle_first} "
        f"old_record_kept={old_record_kept} other_kept={other_kept} idem_kept={idem_kept}",
    )
    a.store.close()
    other.store.close()


def c55(dsn, project):
    """Снятие записи `completed` человеком: чужая запись снимается с `by` — событие `released` с `outcome: abandoned`,
    `by`, `from_holder` и `completed_cleared: true`, без `lease_id`, и `done_lease_ids` его не берёт; без `by` —
    отказ клиента, запись на месте; записи нет — `cleared: false`, события нет. Отказ без `by` судится и у самого
    бэкенда (пустой `by` и из одних пробелов): операция — метод бэкенда контракта, и сервис, отказывающий раньше,
    не единственный путь к ней — без этого бэкенд, который снимает запись без имени человека, проходил бы случай.
    Снимается запись ровно названной цели — соседняя запись проекта на месте; `note` доходит до события; повтор с
    тем же ключом идемпотентности отдаёт сохранённый ответ без второго события."""
    from .store import ClientError

    p = f"{project}-c55"
    a, h = make(dsn, p, "alice"), make(dsn, p, "human-session")
    t, t_near = "task:conf#T-55", "task:conf#T-55-near"
    lease_near = a.claim(t_near, 60, resources=[])["lease_id"]
    a.release(lease_near, "done")
    lease = a.claim(t, 60, resources=[])["lease_id"]
    a.release(lease, "done")
    try:
        h.abandon_completed(t, by="")
        refused = False
    except ClientError:
        refused = True

    def backend_refuses(by):
        try:
            h.store.abandon_completed(p, t, h.holder, by)
        except ClientError:
            return True
        return False

    store_refused = backend_refuses("") and backend_refuses("  ")
    kept = t in [r["target"] for r in h.store.completed(p)]
    before = len(_events_of(h.store, p))
    out = h.abandon_completed(t, by="человек", note="работа брошена", idempotency_key=f"{p}-abandon")
    left = [r["target"] for r in h.store.completed(p)]
    gone, near_kept = t not in left, t_near in left
    ev = [e for e in h.changes(0, 1000)["events"] if e["kind"] == "released" and e["target"] == t]
    last = ev[-1]["payload"] if ev else {}
    shaped = (
        last.get("outcome") == "abandoned"
        and last.get("by") == "человек"
        and last.get("from_holder") == a.holder
        and last.get("note") == "работа брошена"
        and last.get("completed_cleared") is True
        and "lease_id" not in last
        and ev[-1]["holder"] == h.holder
    )
    still_done = h.done_lease_ids(t) == [lease]
    after_one = len(_events_of(h.store, p))
    again = h.abandon_completed(t, by="человек", note="работа брошена", idempotency_key=f"{p}-abandon")
    repeat_ok = again == out and len(_events_of(h.store, p)) == after_one
    none = h.abandon_completed("task:conf#T-55-none", by="человек")
    after_none = len(_events_of(h.store, p))
    check(
        tr(
            "coord.conformance.c55.8",
            "C55 снятие записи completed человеком: чужая снята с by, событие в ленте; без by отказ; нет записи — "
            "cleared false без события",
        ),
        refused
        and store_refused
        and kept
        and out.get("cleared") is True
        and gone
        and near_kept
        and shaped
        and still_done
        and after_one == before + 1
        and repeat_ok
        and none.get("cleared") is False
        and after_none == after_one,
        f"refused={refused} store_refused={store_refused} kept={kept} out={out} gone={gone} near_kept={near_kept} "
        f"event={last} done_ids={h.done_lease_ids(t)} repeat_ok={repeat_ok} again={again} "
        f"events {before}->{after_one}->{after_none} none={none}",
    )
    a.store.close()
    h.store.close()


RELEASE_FACT_ORDER_ON_TABLE = (
    "SELECT payload->>'outcome' AS outcome, payload->>'from_holder' AS from_holder, holder, cursor "
    "FROM events WHERE project = %s AND kind = 'released' AND payload->>'lease_id' = %s "
    "ORDER BY cursor DESC LIMIT 1"
)


def _events_scan(conn, sql: str, params) -> tuple[list[str], int]:
    """Узлы плана по `events` (тип и индекс) и сколько строк `events` они прочли: найденные плюс снятые фильтром."""
    plan = conn.execute("EXPLAIN (ANALYZE, FORMAT JSON) " + sql, params).fetchone()
    root = (plan["QUERY PLAN"] if isinstance(plan, dict) else plan[0])[0]["Plan"]
    nodes, read, stack = [], 0, [root]
    while stack:
        node = stack.pop()
        stack.extend(node.get("Plans", []))
        if node.get("Relation Name") == "events":
            nodes.append(f"{node['Node Type']}/{node.get('Index Name', '-')}")
            read += int(node.get("Actual Rows", 0)) + int(node.get("Rows Removed by Filter", 0))
    return nodes, read


def c57(dsn, project):
    """Читатель `release_fact` идёт по частичному индексу лизы, а не обратным проходом по ключу курсора. Объём кейс
    наливает сам: на десятках строк планировщик выбрал бы что угодно. Контроль среды — тот же отбор с порядком и
    пределом прямо по таблице (`… ORDER BY cursor DESC LIMIT 1`) на том же объёме выбирает `events_pkey` и читает
    почти всю таблицу; запрос метода — нет: ни одного узла по `events_pkey`, прочитано строк `events` не больше найденных.
    План берётся у ТОГО ЖЕ текста и параметров, что исполняет метод (запрос пишется обёрткой соединения)."""
    import psycopg

    p = f"{project}-c57"
    a = make(dsn, p, "alice")
    lease = a.claim("task:conf#T-57", 60, resources=[])["lease_id"]
    a.release(lease, "done")  # самая старая лиза
    with psycopg.connect(dsn, autocommit=True) as c:
        c.execute(
            "INSERT INTO events (project, kind, target, holder, payload) "
            "SELECT %s, 'released', 'task:conf#T-57-' || i, 'h', "
            "jsonb_build_object('lease_id', md5(i::text), 'outcome', 'done') FROM generate_series(1, 40000) AS i",
            (p,),
        )
        c.execute("ANALYZE events")

    class Recorder:
        def __init__(self, conn):
            self._conn, self.calls = conn, []

        def execute(self, sql, params=None, *args, **kw):
            self.calls.append((sql, params))
            return self._conn.execute(sql, params, *args, **kw)

        def __getattr__(self, name):
            return getattr(self._conn, name)

    rec = Recorder(a.store.conn)
    a.store.conn = rec
    try:
        fact = a.store.release_fact(p, lease)
    finally:
        a.store.conn = rec._conn
    sql, params = next((s, q) for s, q in reversed(rec.calls) if "events" in s)
    with a.store.conn.transaction():
        method_nodes, method_read = _events_scan(a.store.conn, sql, params)
        before_nodes, before_read = _events_scan(a.store.conn, RELEASE_FACT_ORDER_ON_TABLE, (p, lease))
    reproduced = any(n.endswith("/events_pkey") for n in before_nodes) and before_read > 1000
    fixed = not any(n.endswith("/events_pkey") or n.startswith("Seq Scan") for n in method_nodes) and method_read <= 10
    check(
        tr(
            "coord.conformance.c57.1",
            "C57 release_fact идёт по частичному индексу лизы, а не обратным проходом по ключу курсора: на объёме, где "
            "запрос с порядком прямо по таблице читает почти всю таблицу, запрос метода читает строки одной лизы",
        ),
        bool(fact) and fact.get("outcome") == "done" and reproduced and fixed,
        f"fact={fact} method={method_nodes} read={method_read} before={before_nodes} read={before_read}",
    )
    a.store.close()


def c56(dsn, project):
    """Переход на схему 7 засевает горизонт ленты прежним значением: на базе 6 с уже снятыми событиями после
    `init` курсор ниже прежнего `min(cursor)` получает `resync`, курсор на нём — нет; остаток отката ниже
    настоящего горизонта заменяется `min(cursor) − 1`; проект без событий строки не получает и горизонт у него 0;
    повторный `init` на базе 7 не меняет ничего — ни горизонта, поднятого сборщиком после перехода, ни метки
    суточного прохода. Идёт ПОСЛЕДНИМ: подделывает версию 6 в общей схеме прогона."""
    import psycopg

    p, empty = f"{project}-c56", f"{project}-c56-empty"
    a = make(dsn, p, "alice")
    for i in range(4):
        lease = a.claim(f"task:conf#T-56-{i}", 60, resources=[])["lease_id"]
        a.release(lease, "abandoned")
    rows = [r["cursor"] for r in _events_of(a.store, p)]
    a.store.close()
    cut = rows[len(rows) // 2]

    def horizon_rows(c):
        return dict(
            c.execute(
                "SELECT project, value FROM coord_project_state WHERE project IN (%s, %s) AND key = 'events_horizon'",
                (p, empty),
            ).fetchall()
        )

    with psycopg.connect(dsn, autocommit=True) as c:
        c.execute("DELETE FROM events WHERE project = %s AND cursor < %s", (p, cut))  # снято до перехода
        new_min = c.execute("SELECT min(cursor) FROM events WHERE project = %s", (p,)).fetchone()[0]
        c.execute("DELETE FROM coord_project_state WHERE project IN (%s, %s)", (p, empty))
        c.execute(
            "INSERT INTO coord_project_state (project, key, value) VALUES (%s, 'events_horizon', %s), "
            "(%s, 'events_horizon', '100')",
            (p, str(new_min - 3), empty),
        )  # остаток отката
        c.execute("UPDATE coord_meta SET value = '6' WHERE key = 'schema_version'")
    s = open_store(dsn, check=False)
    first = s.init_schema()
    s.close()
    with psycopg.connect(dsn, autocommit=True) as c:
        seeded = horizon_rows(c)
    b = make(dsn, p, "bob")
    below, at = b.changes(new_min - 2, 5), b.changes(new_min - 1, 5)
    e = make(dsn, empty, "bob")
    empty_oldest = e.changes(0, 5)["oldest_cursor"]
    e.store.close()

    def state_rows(c):
        return sorted(
            c.execute("SELECT project, key, value FROM coord_project_state WHERE project = %s", (p,)).fetchall()
        )

    with psycopg.connect(dsn, autocommit=True) as c:  # после перехода сборщик поднял горизонт и поставил метку
        c.execute(
            "UPDATE coord_project_state SET value = (value::bigint + 5)::text "
            "WHERE project = %s AND key = 'events_horizon'",
            (p,),
        )
        c.execute(
            "INSERT INTO coord_project_state (project, key, value) VALUES (%s, 'gc_last_run', clock_timestamp()::text)",
            (p,),
        )
        lived = state_rows(c)
    s = open_store(dsn, check=False)
    s.init_schema()
    s.close()
    with psycopg.connect(dsn, autocommit=True) as c:
        again = state_rows(c)
    reinit_ok = (
        again == lived
        and len(lived) == 2
        and dict((k, v) for _, k, v in lived).get("events_horizon") == str(new_min + 4)
    )
    version = b.store.schema_version()
    b.store.close()
    check(
        tr(
            "coord.conformance.c56.1",
            "C56 переход на схему 7 засевает горизонт ленты прежним значением: resync ниже прежнего min(cursor), остаток "
            "отката заменён, у проекта без событий горизонт 0, повторный init не меняет ничего",
        ),
        seeded.get(p) == str(new_min - 1)
        and empty not in seeded
        and "resync" in below
        and "resync" not in at
        and empty_oldest == 0
        and reinit_ok
        and version == 7
        and first.get("schema_version") == 7,
        f"new_min={new_min} seeded={seeded} below={'resync' in below} at={'resync' in at} "
        f"empty_oldest={empty_oldest} reinit_ok={reinit_ok} lived={lived} again={again} version={version}",
    )


def c58(dsn, project):
    """Два подключения, настоящие лизы и GC. Подменяем только Git, у него отдельная сквозная проверка."""
    from unittest.mock import patch

    from . import review

    project += "-review"
    a, b = "task:feat-demo#T-01", "task:feat-demo#T-02"
    author, reviewer = make(dsn, project, "alice"), make(dsn, project, "bob")
    sha = "a" * 40
    store = reviewer.store

    def change(action, cursor, actor="bob"):
        return store.review(project, b, actor, action, cursor, a, "alice", "next", 3600, sha, "")

    def start(key=None):
        return author.store.claim(
            project,
            b,
            "alice",
            60,
            idempotency_key=key,
            footprint={"review_checkout": lambda s, r: (s, r) == (sha, "next")},
        )

    try:
        version = change("require", 0)["cursor"]
        first = author.claim(a, 60, resources=[])["lease_id"]
        author.release(first, "done")
        denied = [start(), author.claim("spec:feat-demo", 60, resources=[]), change("accept", version, "alice")]
        version = change("return", version)["cursor"]
        denied.extend([start(), change("grant", version)])
        with (
            patch.object(review, "dependency", return_value=True),
            patch.object(review, "reviewed_lease", return_value=first),
        ):
            version = change("accept", version)["cursor"]
        denied.append(start())
        granted = change("grant", version)["cursor"]
        denied.append(change("grant", version))
        denied.append(author.store.claim(project, b, "alice", 60))
        with patch.dict(os.environ, {"SDD_COORD_NO_LOCK": "1"}):
            denied.append(start())
        with store.conn.transaction():
            store.conn.execute("UPDATE events SET ts=clock_timestamp()-interval '2 days' WHERE project=%s", (project,))
        store.gc(project, 1)
        preserved = change("show", 0)["cursor"] == granted and not author.list()
        started = start("start")
        version = change("show", 0)["cursor"]
        revoked = change("revoke", version)["cursor"]
        same = start()["lease_id"] == started["lease_id"]
        author.release(started["lease_id"], "abandoned")
        replay = start("start") == started and not author.list()
        denied.append(start())
        off = change("disable", revoked)["cursor"]
        version = change("require", off)["cursor"]
        denied.extend([change("grant", granted), start()])
        with (
            patch.object(review, "dependency", return_value=True),
            patch.object(review, "reviewed_lease", return_value=first),
        ):
            version = change("accept", version)["cursor"]
        change("grant", version)
        current = author.claim(a, 60, resources=[])["lease_id"]
        denied.append(start())
        author.release(current, "done")
        denied.append(start())
        with (
            patch.object(review, "dependency", return_value=True),
            patch.object(review, "reviewed_lease", return_value=current),
        ):
            version = change("accept", change("show", 0)["cursor"])["cursor"]
        change("grant", version)
        with store.conn.transaction():
            store.conn.execute(
                "UPDATE coord_project_state SET value=(value::jsonb || jsonb_build_object('until',clock_timestamp()-interval '1 second'))::text "
                "WHERE project=%s AND key=%s",
                (project, "review:" + b),
            )
        expired = start()
        denied.append(expired)
        preserved = preserved and expired.get("reason") == "review_expired"
        with store.conn.transaction():
            store.conn.execute(
                "UPDATE coord_project_state SET value='{' WHERE project=%s AND key=%s", (project, "review:" + b)
            )
        denied.append(start())
        check(
            tr(
                "coord.conformance.c58",
                "C58 независимое ревью и один старт B, сохранение при GC, повтор и смена лизы A",
            ),
            preserved and same and replay and not author.list() and all(v.get("ok") is False for v in denied),
            f"preserved={preserved} same={same} replay={replay} denied={denied}",
        )
    finally:
        author.store.close()
        reviewer.store.close()


def run(dsn: str | None = None) -> int:
    """Контракт гоняется по СТЕНДУ: аргумент → SDD_COORD_DSN → SDD_CONFORMANCE_DSN → стенд.
    `[coord] dsn` здесь не читается — иначе в проекте с командной координацией конформанс с его
    `gc --all` и схемами пошёл бы в командную базу. Стенд — порт ключа `[stand]` проекта, без ключа литерал
    (`stand_dsn`), и адрес печатается тот, по которому прогон идёт."""
    sdd.setup_stdout()
    base_dsn = dsn or os.environ.get("SDD_COORD_DSN") or os.environ.get("SDD_CONFORMANCE_DSN")
    if not base_dsn:
        try:
            base_dsn, source = stand_dsn()
        except ValueError as exc:  # ключ стенда испорчен — отказ с его именем, а не литерал молча
            print(tr("coord.conformance.run.1", "стенд: {exc}", exc=exc))
            return 2
        print(
            tr(
                "coord.conformance.run.2",
                "стенд: SDD_CONFORMANCE_DSN не задан — {value1} {source}",
                value1=sdd.coord_contour(base_dsn),
                source=source,
            )
        )
    project = f"conformance-{uuid.uuid4().hex[:8]}"
    schema = project.replace("-", "_")
    import psycopg

    from .store import with_search_path

    try:
        with psycopg.connect(base_dsn, autocommit=True, connect_timeout=5) as c:
            c.execute(f"CREATE SCHEMA {schema}")
    except Exception as exc:
        print(
            tr(
                "coord.conformance.run.3",
                "не удалось создать изолированную схему {schema}: {value2}",
                schema=schema,
                value2=sdd.redact_dsn(exc),
            )
        )
        return 2
    dsn = with_search_path(base_dsn, schema)  # все тесты — только в своей схеме; общий стенд не трогается
    s = open_store(dsn, check=False)
    s.init_schema()
    s.close()
    print(tr("coord.conformance.run.4", "проект: {project}  схема: {schema}", project=project, schema=schema))
    steps = [
        lambda: c1(dsn, project),
        lambda: c2(dsn, project),
        lambda: c3(dsn, project),
        lambda: c4(dsn, project),
        lambda: c5(dsn, project),
        c6,
        lambda: c7(dsn, project),
        lambda: c8(dsn, project),
        c9,
        lambda: c10(dsn, project),
        c11,
        lambda: c12(dsn, project),
        c13,
        c14,
        lambda: c15(dsn, project),
        lambda: c16(dsn, project),
        lambda: c17(dsn, project),
        c18,
        c19,
        lambda: c20(dsn, project),
        lambda: c21(dsn, project),
        lambda: c22(dsn, project),
        lambda: c23(dsn, project),
        lambda: c24(dsn, project),
        c25,
        lambda: c26(dsn, project),
        lambda: c27(dsn, project),
        lambda: c28(dsn, project),
        lambda: c29(dsn, project),
        lambda: c30(dsn, project),
        lambda: c31(dsn, project),
        lambda: c32(dsn, project),
        lambda: c33(dsn, project),
        lambda: c34(dsn, project),
        lambda: c35(dsn, project),
        lambda: c36(dsn, project),
        lambda: c37(dsn, project),
        lambda: c38(dsn, project),
        lambda: c39(dsn, project),
        lambda: c40(dsn, project),
        lambda: c41(dsn, project),
        lambda: c42(dsn, project),
        lambda: c43(dsn, project),
        lambda: c44(dsn, project),
        lambda: c45(dsn, project),
        lambda: c46(dsn, project),
        lambda: c47(dsn, project),
        lambda: c48(dsn, project),
        lambda: c49(dsn, project),
        c50,
        lambda: c51(dsn, project),
    ]
    # дальше — номер кейса рядом с ним, а не позиция в списке: номер в отчёте об исключении обязан быть
    # номером кейса, и между кейсами бывают свободные номера. C56 — последним: он подделывает версию схемы.
    numbered = list(enumerate(steps, 1)) + [
        (52, lambda: c52(dsn, project)),
        (53, lambda: c53(dsn, project)),
        (54, lambda: c54(dsn, project)),
        (55, lambda: c55(dsn, project)),
        (57, lambda: c57(dsn, project)),
        (58, lambda: c58(dsn, project)),
        (56, lambda: c56(dsn, project)),
    ]
    for i, step in numbered:
        try:
            step()
        except Exception as exc:
            check(tr("coord.conformance.run.5", "C{i} (исключение)", i=i), False, f"{type(exc).__name__}: {exc}")
    try:
        with psycopg.connect(base_dsn, autocommit=True, connect_timeout=5) as c:
            c.execute(f"DROP SCHEMA {schema} CASCADE")
    except Exception as exc:
        print(tr("coord.conformance.run.6", "[warn] cleanup схемы {schema}: {exc}", schema=schema, exc=exc))
    failed = [r for r in results if not r[1]]
    print(
        tr("coord.conformance.run.7", "\n{value1}/{len} пройдено", value1=len(results) - len(failed), len=len(results))
    )
    return 1 if failed else 0
