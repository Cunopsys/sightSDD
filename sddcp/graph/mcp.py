"""MCP-сервер графа знаний `sdd-graph` (запуск: `sdd mcp graph`, stdio).

Read-only слой: целевые запросы (impact/why/history/trace/orphans/lessons/graph_status)
и escape hatch graph_query. Каждый результат несёт `source` — файл-первоисточник.
"""

from __future__ import annotations

import functools
import re

from ..core import common as sdd
from ..i18n import tr
from ..i18n.mcp import Tools
from .ingest import EMPTY_FINGERPRINT, SCHEMA_VERSION

try:  # mcp >= 2.0
    from mcp.server import MCPServer as _Server
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP as _Server

mcp = Tools(_Server, "sdd-graph")
_graph = None


class GraphUnavailable(Exception):
    pass


def graph():
    global _graph
    if _graph is None:
        from falkordb import FalkorDB

        contour = sdd.graph_contour(for_write=False)  # чтение метки не требует
        if contour is None:
            raise GraphUnavailable(
                tr(
                    "graph.mcp.graph.1",
                    "граф не настроен ({value1}): {GRAPH_HINT}",
                    value1=sdd.graph_unconfigured_reason(),
                    GRAPH_HINT=sdd.graph_hint(),
                )
            )
        host, port, password = contour
        try:
            db = FalkorDB(host=host, port=port, password=password)
            db.connection.ping()
            _graph = db.select_graph(sdd.project_name())
        except Exception as exc:
            raise GraphUnavailable(
                tr(
                    "graph.mcp.graph.2",
                    "FalkorDB недоступна ({host}:{port}): {exc}. docker compose up -d; затем sdd graph ingest",
                    host=host,
                    port=port,
                    exc=exc,
                )
            ) from exc
    return _graph


def invalidate_names() -> None:
    """Объявить кеш имён свойств недействительным перед вызовом инструмента.

    Клиент FalkorDB держит имена списком по индексу и обновляет его ТОЛЬКО по `IndexError`
    (`falkordb/graph_schema.py`, `get_property`). Пересборка графа перенумеровывает ключи; если их
    столько же или меньше, исключения не случается — и индекс отдаёт имя соседа. Ответ при этом
    выглядит нормальным: ошибки нет, поля на месте, неверны только соответствия.

    Сброс, а не пересоздание объекта: пересоздание — это TCP, AUTH и `ping` на каждый вызов, а сброс
    стоит пустых списков, после которых клиент дочитает имена ЛЕНИВО, по первому промаху индекса, и
    только те процедуры, которые ему реально понадобятся.

    Инвалидация живёт ЗДЕСЬ, а не заплатой в `site-packages`: заплата не переживает переустановку
    пакета и не видна ни одному другому проекту. На механизм версии схемы опираться нельзя —
    он недостижим: `schema.version` хранится, но ни одна команда его не передаёт, поэтому сервер не
    может ответить `version mismatch`.

    Обращение прямое, без `getattr`-подстраховки: если вендоренный клиент сменит форму, ошибка обязана
    вылезти сразу, а не превратиться в молчаливый отказ от инвалидации — то есть в возврат дефекта.
    """
    if _graph is not None:
        _graph.schema.clear()


def guarded(fn):
    @functools.wraps(fn)
    def wrapper(*a, **kw):
        if fn.__name__ in {"impact", "why"}:
            ref = kw.pop("ref", None)
            worktree = kw.pop("worktree", False)
            if ref is not None or worktree:
                from .snapshot import query

                key = a[0] if a else kw["resource_id" if fn.__name__ == "impact" else "node_id"]
                return query(fn.__name__, key, ref, worktree)
        _trace_graph_call(fn.__name__)
        invalidate_names()  # перед КАЖДЫМ инструментом: через эту обёртку проходят все
        if fn.__name__ in {"impact", "why", "trace"}:
            return _covered_answer(fn, *a, **kw)
        try:
            out = fn(*a, **kw)
        except GraphUnavailable as exc:
            return {"error": str(exc)}
        return {**out, **freshness(out)} if isinstance(out, dict) else out

    return wrapper


def _trace_graph_call(tool: str) -> None:
    """Запись «вызов graph-инструмента» в локальный след.

    Место одно — общая обёртка `guarded`, через которую проходит КАЖДЫЙ инструмент; отдельная строка в
    теле каждого из трёх разошлась бы при добавлении четвёртого. Набор имён читается у метрики
    (`core.metrics.GATE_TOOLS`), своего объявления здесь не появляется: знаменатель метрики и писатель
    следа обязаны считать одни и те же вызовы, иначе число было бы ни о чём.

    Координация НЕ спрашивается: чтение графа её не требует, и требовать ради учёта нельзя — автопубликация
    события на каждый вызов не допускается.

    У записи вида `graph_call` правила НЕТ: вызов — не отказ. Обязательное поле `rule` несёт имя
    инструмента, потому что это единственный осмысленный различитель, а пустое обязательное поле
    запрещено. Читатель группирует по нему и получает счёт вызовов по инструментам.

    Запись идёт ДО вызова, а не после: иначе упавший или зависший вызов не попал бы в знаменатель, и
    метрика считала бы только удачные обращения.
    """
    from ..core import metrics, tracelog

    if tool in metrics.GATE_TOOLS:
        tracelog.write("graph_call", f"graph {tool}", tool)


def freshness(out: dict) -> dict:
    """Поля свежести к ответу инструмента: `stale`, `ingested_at` и при устаревании — `note`.

    Инструмент обязан **сообщать** о свежести, а не отвечать старым графом молча. Считается на каждый вызов:
    кеш означал бы уверенный ответ по снимку, который сам устарел, — ровно тот дефект, который поля свежести
    и должны исключать. Ошибки запроса и собственную оценку `graph_status` оставляем как есть.
    Отсутствие результата — тоже ответ графа, его помечает `_not_found`.
    """
    if "stale" in out or "error" in out:
        return {}
    return _freshness(_metadata(), _fingerprint())


def _metadata() -> dict | None:
    try:
        rows = q("MATCH (m:Meta {id: '_meta'}) RETURN m")
        return rows[0][0] if len(rows) == 1 and isinstance(rows[0][0], dict) else {}
    except Exception:
        return None


def _fingerprint() -> str | None:
    try:
        if (sdd.ROOT / "AGENTS.md").exists():
            return sdd.fingerprint(sdd.ROOT)
    except OSError:
        pass
    return None


def _freshness(meta: dict | None, fingerprint: str | None) -> dict:
    if meta is None:
        return {"stale": "unknown", "note": tr("graph.mcp.freshness.1", "не удалось прочитать метаданные графа")}
    if not meta:
        return {
            "stale": "unknown",
            "note": tr("graph.mcp.freshness.2", "нет метаданных снимка графа — sdd graph ingest"),
        }
    fresh = {"ingested_at": meta.get("ingested_at")}
    if fingerprint:
        fresh["stale"] = fingerprint != meta.get("fingerprint")
        if fresh["stale"]:
            fresh["note"] = tr(
                "graph.mcp.freshness.3", "граф старше файлов SDD — ответ может не совпадать с main: sdd graph ingest"
            )
    else:
        fresh["stale"] = "unknown"
    return fresh


def _limitation(meta: dict | None, requested: str | None) -> str | None:
    """Проверка возможного совпадения. На заведомо ином графе второй обход файлов не нужен."""
    if not meta:
        return "metadata_unavailable"
    if meta.get("building"):
        return "building"
    if not requested:
        return "files_unavailable"
    if requested == EMPTY_FINGERPRINT:
        return "empty_fingerprint"
    if meta.get("fingerprint") != requested:
        return "fingerprint_mismatch"
    if (
        not re.fullmatch(r"[a-f0-9]{32}", str(meta.get("build_id")))
        or not meta.get("ingested_at")
        or meta.get("building") is not False
        or meta.get("schema_version") != SCHEMA_VERSION
    ):
        return "unverified_build"
    if (sdd.REPO / ".git").exists():
        unresolved = sdd._git_out(["ls-files", "-u", "--", "."], cwd=sdd.ROOT)
        if unresolved is None:
            return "git_unavailable"
        if unresolved:
            return "git_conflict"
    return "files_changed" if requested != _fingerprint() else None


def _local_head() -> str | None:
    """HEAD проекта для подсказки. Вне репозитория не подхватываем Git родителя."""
    if not (sdd.REPO / ".git").exists():
        return None
    sha = (sdd._git_out(["rev-parse", "--verify", "HEAD^{commit}"], cwd=sdd.REPO) or "").strip()
    return sha if re.fullmatch(r"[a-f0-9]{40}(?:[a-f0-9]{24})?", sha) else None


def _covered_answer(fn, *args, **kwargs) -> dict:
    """Сверяем одну сборку по обе стороны серии запросов, включая пустой ответ."""
    requested = _fingerprint()
    before = _metadata()
    try:
        answer = fn(*args, **kwargs)
    except GraphUnavailable as exc:
        answer, meta, reason = {"error": str(exc)}, None, "graph_unavailable"
    except Exception:
        # При замене графа часть строк или имён свойств может уже принадлежать другой схеме.
        answer = {"error": tr("graph.mcp.query_failed", "Не удалось прочитать ответ графа целиком.")}
        meta, reason = None, "query_failed"
    else:
        meta = _metadata()
        if before != meta:
            meta, reason = None, "build_changed"
        else:
            reason = _limitation(meta, requested)
    fresh = _freshness(meta, requested)
    if reason:
        unknown = tr(
            "graph.mcp.unknown",
            "Связи рабочей копии неизвестны ({reason}). Проверьте файлы или соберите отдельный граф.",
            reason=reason,
        )
        if reason in {"files_changed", "building", "git_conflict", "git_unavailable", "empty_fingerprint"}:
            fresh["stale"] = "unknown"
        if fresh["stale"] is not False:
            fresh["note"] = unknown
        head = _local_head()
        if reason == "fingerprint_mismatch":

            def short(value):
                return value[:12] if isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) else "?"

            guidance = tr(
                "graph.mismatch_hint",
                "Отпечатки различаются. Рабочая копия {local}, граф {graph}. Пустой ответ не исключает связей. Сверьте изменения в Git.",
                local=short(requested),
                graph=short(meta.get("fingerprint")),
            )
        else:
            guidance = tr("graph.check_files", "Сверьте файлы рабочей копии.")
        fresh["hint"] = (
            guidance
            + " "
            + tr(
                "graph.trace_hint",
                "Для проверки задачи или требования в коммите выполните "
                "sdd trace <spec>#<id> --ref {sha}. Локальный HEAD не определяет версию графа.",
                sha=head or "<SHA>",
            )
        )
        if "error" in answer and reason not in {"graph_unavailable", "query_failed"}:
            answer["error"] = (
                tr(
                    "graph.mcp.snapshot_only",
                    "Связи рабочей копии неизвестны. Только в снимке — {message}",
                    message=answer["error"],
                )
                if reason == "unverified_build"
                else unknown
            )
    coverage = {
        "source": getattr(_graph, "name", None) or sdd.project_name(),
        "requested_fingerprint": requested,
        "read_fingerprint": (meta or {}).get("fingerprint"),
        "build_id": (meta or {}).get("build_id"),
        "complete": reason is None,
        "reason": reason,
    }
    if reason:
        coverage["local_head"] = head
    return {**answer, **fresh, "coverage": coverage}


def _not_found(message: str, **details) -> dict:
    """Запрос выполнен успешно, но искомого узла или связи в снимке нет."""
    return {"error": message, **details}


def to_py(v):
    props = getattr(v, "properties", None)
    if props is not None:
        return dict(props)
    return [to_py(x) for x in v] if isinstance(v, list) else v


def graph_down_classes() -> tuple[type[BaseException], ...]:
    """Классы, означающие «графа не стало»: redis-ошибки обрыва и таймаута плюс `OSError`.

    Ловить по ВСТРОЕННЫМ классам нельзя:
    `issubclass(redis.exceptions.ConnectionError, OSError)` → False,
    `issubclass(redis.exceptions.TimeoutError, OSError)` → False (mro: … → RedisError → Exception),
    тогда как встроенный `TimeoutError` — ПОДКЛАСС `OSError`. Поэтому `except OSError` честно ловит
    встроенный таймаут и молча пропускает тот, который здесь и случается: такая правка выглядела бы верной,
    но обрыв не ловила бы. Без redis в окружении остаётся `OSError`.
    """
    try:
        from redis.exceptions import ConnectionError as RedisConnectionError
        from redis.exceptions import TimeoutError as RedisTimeoutError
    except Exception:
        return (OSError,)
    return (RedisConnectionError, RedisTimeoutError, OSError)


def _down(exc: BaseException) -> GraphUnavailable:
    return GraphUnavailable(
        tr(
            "graph.mcp._down.1",
            "FalkorDB недоступна ({value1}: {exc}). docker compose up -d; затем sdd graph ingest",
            value1=type(exc).__name__,
            exc=exc,
        )
    )


def q(query: str, params: dict | None = None) -> list[list]:
    g = graph()  # ВНЕ try: свои ошибки graph() переводит сам, а `sdd.graph_contour()` стоит
    # вне его try — PermissionError на закрытом `sdd.toml` это OSError, и внутри
    # нашего try он выдавался бы за «FalkorDB недоступна»
    try:  # обрыв ПОСЛЕ кэша: graph() отдаёт кэш и своих ошибок уже не ловит
        res = g.query(query, params or {})
    except graph_down_classes() as exc:
        raise _down(exc) from exc
    return [[to_py(v) for v in row] for row in res.result_set]


@mcp.tool()
@guarded
@mcp.describe(
    lambda: tr(
        "graph.mcp.impact.description",
        """Impact-анализ ресурса (kind:name из реестра ресурсов, `specs/resources.md` — гейт `registry`): транзитивно
    зависящие ресурсы, спеки и открытые задачи, использующие его (USES), ADR (CONCERNS).
    Запускать до плана и перед claim задач, трогающих ресурс. Для локального чтения укажите ref (коммит, HEAD) или worktree=true.""",
    )
)
def impact(resource_id: str, *, ref: str | None = None, worktree: bool = False) -> dict:
    root = q("MATCH (r:Resource {id: $id}) RETURN r", {"id": resource_id})
    if not root:
        known = [r[0] for r in q("MATCH (r:Resource) RETURN r.id ORDER BY r.id")]
        return _not_found(
            tr("graph.mcp.impact.1", "ресурс '{resource_id}' не найден", resource_id=resource_id), known_resources=known
        )
    dependents = [
        r[0]
        for r in q("MATCH (d:Resource)-[:DEPENDS_ON*1..]->(:Resource {id: $id}) RETURN DISTINCT d", {"id": resource_id})
    ]
    ids = [resource_id] + [d["id"] for d in dependents]
    # Ноль шагов HAS_TASK — ресурс плана, один — ресурс конкретной задачи, в том числе завершённой.
    specs = [
        r[0] | {"uses": r[1]}
        for r in q(
            "MATCH (s:Spec)-[:HAS_TASK*0..1]->()-[:USES]->(x:Resource) WHERE x.id IN $ids "
            "RETURN s, collect(DISTINCT x.id)",
            {"ids": ids},
        )
    ]
    tasks = [
        r[0] | {"spec": r[1]}
        for r in q(
            "MATCH (s:Spec)-[:HAS_TASK]->(t:Task)-[:USES]->(x:Resource) WHERE x.id IN $ids "
            "AND t.state_hint = 'open' RETURN DISTINCT t, s.id",
            {"ids": ids},
        )
    ]
    adrs = [
        r[0] for r in q("MATCH (a:ADR)-[:CONCERNS]->(x:Resource) WHERE x.id IN $ids RETURN DISTINCT a", {"ids": ids})
    ]
    return {
        "resource": root[0][0],
        "transitive_dependents": dependents,
        "specs_using": specs,
        "open_tasks": tasks,
        "related_adrs": adrs,
    }


@mcp.tool()
@guarded
@mcp.describe(
    lambda: tr(
        "graph.mcp.why.description",
        """Почему так устроено: для спеки (<type>-<slug>) — ADR и происхождение (origin);
    для ресурса (kind:name) — через спеки, которые его используют, и ADR о нём. Для локального чтения укажите ref (коммит, HEAD) или worktree=true.""",
    )
)
def why(node_id: str, *, ref: str | None = None, worktree: bool = False) -> dict:
    spec_ids = [node_id]
    if node_id.startswith("ADR-"):  # цепочка ADR → ресурсы → спеки: id ADR среди спек не ищется
        adr = q("MATCH (a:ADR {id: $id}) RETURN a", {"id": node_id})
        if not adr:
            return _not_found(tr("graph.mcp.why.1", "ADR '{node_id}' не найден", node_id=node_id))
        return {
            "adr": adr[0][0],
            "resources": [
                r[0] for r in q("MATCH (:ADR {id: $id})-[:CONCERNS]->(x:Resource) RETURN DISTINCT x", {"id": node_id})
            ],
            "related_specs": [
                r[0] for r in q("MATCH (:ADR {id: $id})-[:RELATES_TO]->(s:Spec) RETURN DISTINCT s", {"id": node_id})
            ],
            "specs_using_resources": [
                r[0]
                for r in q(
                    "MATCH (s:Spec)-[:HAS_TASK*0..1]->()-[:USES]->(:Resource)<-[:CONCERNS]-(:ADR {id: $id}) RETURN DISTINCT s",
                    {"id": node_id},
                )
            ],
        }
    resource_adrs: list | None = None
    if ":" in node_id:
        spec_ids = [
            r[0]
            for r in q(
                "MATCH (s:Spec)-[:HAS_TASK*0..1]->()-[:USES]->(:Resource {id: $id}) RETURN DISTINCT s.id",
                {"id": node_id},
            )
        ]
        # Прямые ADR о ресурсе спрашиваются ВСЕГДА, а не только когда ресурс никому не нужен: `CONCERNS` и
        # `RELATES_TO` — разные рёбра, и ADR внутри цепочки (`RELATES_TO`→Spec) первого не заменяет. Запрос внутри
        # `if not spec_ids` терял бы решение о ресурсе ровно в частом случае — когда ресурс кем-то используется.
        resource_adrs = [r[0] for r in q("MATCH (a:ADR)-[:CONCERNS]->(:Resource {id: $id}) RETURN a", {"id": node_id})]
        if not spec_ids:
            return (
                {"chains": [], "adrs_concerning_resource": resource_adrs}
                if resource_adrs
                else _not_found(
                    tr(
                        "graph.mcp.why.2",
                        "ни одна спека не использует '{node_id}' (или ресурс не существует)",
                        node_id=node_id,
                    )
                )
            )
    chains = []
    for sid in spec_ids:
        row = q("MATCH (s:Spec {id: $id}) RETURN s", {"id": sid})
        if not row:
            return _not_found(tr("graph.mcp.why.3", "спека '{sid}' не найдена", sid=sid))
        chains.append(
            {
                "spec": row[0][0],
                "origins": [r[0] for r in q("MATCH (:Spec {id: $id})-[:ORIGINATES_FROM]->(o) RETURN o", {"id": sid})],
                "adrs": [r[0] for r in q("MATCH (a:ADR)-[:RELATES_TO]->(:Spec {id: $id}) RETURN a", {"id": sid})],
            }
        )
    if resource_adrs is None:  # спека, а не ресурс: ключа о прямых ADR в ответе быть не должно
        return {"chains": chains}
    return {"chains": chains, "adrs_concerning_resource": resource_adrs}  # пустой список — не ошибка


@mcp.tool()
@guarded
@mcp.describe(
    lambda: tr(
        "graph.mcp.history.description",
        """История решений по теме: ADR с подстрокой topic в заголовке/решении,
    цепочки SUPERSEDES (что чем отменено) и ресурсы, которых они касаются.""",
    )
)
def history(topic: str) -> dict:
    matched = [
        r[0]
        for r in q(
            "MATCH (a:ADR) WHERE toLower(a.title) CONTAINS toLower($t) OR toLower(a.decision) CONTAINS toLower($t) "
            "RETURN a ORDER BY a.id",
            {"t": topic},
        )
    ]
    for adr in matched:
        i = {"id": adr["id"]}
        adr["supersedes"] = [r[0] for r in q("MATCH (:ADR {id: $id})-[:SUPERSEDES]->(p:ADR) RETURN p.id", i)]
        adr["superseded_by"] = [r[0] for r in q("MATCH (n:ADR)-[:SUPERSEDES]->(:ADR {id: $id}) RETURN n.id", i)]
        adr["concerns"] = [r[0] for r in q("MATCH (:ADR {id: $id})-[:CONCERNS]->(x:Resource) RETURN x.id", i)]
    return {"topic": topic, "adrs": matched}


@mcp.tool()
@guarded
@mcp.describe(
    lambda: tr(
        "graph.mcp.trace.description",
        """Обратная трассировка от элемента ядра (KPI-NN, PS-NN, …), чартера или инцидента:
    какие спеки на него ссылаются и сколько в них требований.""",
    )
)
def trace(core_id: str) -> dict:
    node = q("MATCH (n {id: $id}) RETURN n, labels(n)", {"id": core_id})
    if not node:
        return _not_found(tr("graph.mcp.trace.1", "узел '{core_id}' не найден", core_id=core_id))
    specs = [
        r[0] | {"requirements": r[1]}
        for r in q(
            "MATCH (s:Spec)-[:ORIGINATES_FROM]->(n {id: $id}) OPTIONAL MATCH (s)-[:CONTAINS]->(req:Requirement) "
            "RETURN s, count(req)",
            {"id": core_id},
        )
    ]
    return {"target": node[0][0], "labels": node[0][1], "specs": specs}


@mcp.tool()
@mcp.describe(
    lambda: tr(
        "trace.mcp",
        "Прочитать связи требования или задачи по полному ключу и ревизии Git, сопоставить два дерева. Параметр also добавляет связанную цель только в сводку неполных результатов.",
    )
)
def requirement_trace(
    target: str,
    ref: str = "HEAD",
    related_ref: str | None = None,
    compare: str | None = None,
    events: bool = False,
    also: str | None = None,
) -> dict:
    # Local Git is authoritative. The graph freshness wrapper checks a different tree.
    from ..core.trace import query

    return query(target, ref, related_ref, compare, events, also)


@mcp.tool()
@guarded
@mcp.describe(
    lambda: tr(
        "graph.mcp.orphans.description",
        """Провисшее: спеки только с deprecated-origin; спеки на deprecated-ресурсах;
    активные KPI/персоны без спек; approved-спеки без resources.""",
    )
)
def orphans() -> dict:
    live = "['draft','in-review','approved']"
    return {
        "specs_with_only_deprecated_origins": [
            r[0]
            for r in q(
                f"MATCH (s:Spec)-[:ORIGINATES_FROM]->(o) WHERE s.status IN {live} WITH s, collect(o.status) AS st "
                "WHERE all(x IN st WHERE x = 'deprecated') RETURN s"
            )
        ],
        "specs_using_deprecated_resources": [
            r[0] | {"deprecated_resources": r[1]}
            for r in q(
                f"MATCH (s:Spec)-[:USES]->(c:Resource {{status: 'deprecated'}}) WHERE s.status IN {live} "
                "RETURN s, collect(c.id)"
            )
        ],
        "uncovered_core_items": [
            r[0] | {"kind": r[1][0]}
            for r in q(
                "MATCH (n) WHERE (n:KPI OR n:Persona) AND n.status = 'active' AND NOT (:Spec)-[:ORIGINATES_FROM]->(n) "
                "RETURN n, labels(n)"
            )
        ],
        "approved_specs_without_resources": [
            r[0]
            for r in q(
                "MATCH (s:Spec) WHERE s.status = 'approved' AND s.type <> 'quick' AND NOT (s)-[:USES]->(:Resource) RETURN s"
            )
        ],
    }


@mcp.tool()
@guarded
@mcp.describe(
    lambda: tr(
        "graph.mcp.lessons.description",
        """Уроки проекта (memory/lessons.md) по подстроке в заголовке/ключевых словах/тексте;
    пустой query — все. С привязкой к спекам/ресурсам.""",
    )
)
def lessons(query: str) -> dict:
    matched = [
        r[0]
        for r in q(
            "MATCH (l:Lesson) WHERE $t = '' OR toLower(l.title) CONTAINS toLower($t) OR toLower(l.keywords) CONTAINS toLower($t) "
            "OR toLower(l.text) CONTAINS toLower($t) RETURN l ORDER BY l.date DESC",
            {"t": query},
        )
    ]
    for lesson in matched:
        lesson["related"] = [
            r[0] for r in q("MATCH (:Lesson {id: $id})-[:RELATES_TO]->(x) RETURN x.id", {"id": lesson["id"]})
        ]
        lesson["text"] = lesson.get("text", "")[:600]
    return {"query": query, "lessons": matched}


@mcp.tool()
@guarded
@mcp.describe(
    lambda: tr(
        "graph.mcp.graph_status.description",
        """Свежесть графа относительно файлов SDD (отпечаток), версия схемы, счётчики.
    stale=true → сначала `sdd graph ingest`.""",
    )
)
def graph_status() -> dict:
    meta = q("MATCH (m:Meta {id: '_meta'}) RETURN m")
    if not meta:
        return {"error": tr("graph.mcp.graph_status.1", "граф пуст — sdd graph ingest")}
    m = meta[0][0]
    status = {
        "ingested_at": m.get("ingested_at"),
        "schema_version": m.get("schema_version"),
        "root": m.get("root"),
        "building": bool(m.get("building", False)),
        "nodes_by_label": {r[0][0]: r[1] for r in q("MATCH (n) WHERE NOT n:Meta RETURN labels(n), count(n)")},
    }
    if (sdd.ROOT / "AGENTS.md").exists():
        status["stale"] = sdd.fingerprint(sdd.ROOT) != m.get("fingerprint")
        if status["stale"]:
            status["note"] = tr("graph.mcp.graph_status.2", "файлы SDD изменились после сборки — sdd graph ingest")
    else:
        status["stale"] = "unknown"
    return status


# Regex-слой ловит только то, чего RO_QUERY сервера не отвергает сам (LOAD CSV, CALL {}, INDEX, FOREACH);
# мутации (CREATE/MERGE/SET/DELETE/…) отвергает сервер. Строковые литералы вырезаются до матча.
MUTATING = re.compile(r"\b(LOAD|CSV|FOREACH|INDEX)\b|\bCALL\s*\{", re.IGNORECASE)
LITERAL_RE = re.compile(r"'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"")
QUERY_TIMEOUT_MS = 5000
QUERY_MAX_ROWS = 200
SAFE_CALLS = {"db.labels", "db.propertykeys", "db.relationshiptypes", "db.indexes"}
CALL_NAME_RE = re.compile(r"\bCALL\s+([A-Za-z0-9_.]+)", re.IGNORECASE)


def strip_literals(cypher: str) -> str:
    return LITERAL_RE.sub("''", cypher)


def query_rejection(cypher: str) -> str | None:
    code = strip_literals(cypher)
    if MUTATING.search(code):
        return tr(
            "graph.mcp.query_rejection.1",
            "только read-only запросы (MATCH/RETURN); LOAD CSV, FOREACH, INDEX, CALL {} не поддерживаются",
        )
    named = CALL_NAME_RE.findall(code)
    if len(re.findall(r"\bCALL\b", code, re.IGNORECASE)) != len(named):
        return tr("graph.mcp.query_rejection.2", "CALL без имени процедуры не поддерживается")
    bad = [n for n in named if n.lower() not in SAFE_CALLS]
    return (
        tr(
            "graph.mcp.query_rejection.3",
            "CALL {value1} не в белом списке ({value2})",
            value1=bad[0],
            value2=", ".join(sorted(SAFE_CALLS)),
        )
        if bad
        else None
    )


@mcp.tool()
@guarded
@mcp.describe(
    lambda: tr(
        "graph.mcp.graph_query.description",
        """Произвольный read-only Cypher (escape hatch): выполняется через GRAPH.RO_QUERY с таймаутом 5 с,
    результат обрезается до 200 строк (`truncated`). Мутации отклоняются. Схема: docs/graph-schema.md.""",
    )
)
def graph_query(cypher: str) -> dict:
    rejection = query_rejection(cypher)
    if rejection:
        return {"error": rejection}
    try:
        rows = ro_query(cypher)
    except GraphUnavailable:
        raise
    except Exception as exc:
        return {"error": str(exc)}
    return {"rows": rows[:QUERY_MAX_ROWS], "truncated": len(rows) > QUERY_MAX_ROWS, "limit": QUERY_MAX_ROWS}


def ro_query(cypher: str, params: dict | None = None) -> list[list]:
    """Второй слой защиты: сервер отвергает запись в read-only режиме, таймаут ограничивает стоимость."""
    g = graph()  # вне try — по той же причине, что и в q()
    try:  # перевод нужен и здесь: это единственный вызов ro_query (graph_query)
        res = g.ro_query(cypher, params or {}, timeout=QUERY_TIMEOUT_MS)
    except graph_down_classes() as exc:
        raise _down(exc) from exc
    return [[to_py(v) for v in row] for row in res.result_set]


def serve() -> int:
    mcp.server().run()
    return 0
