"""`sdd graph ingest|enable|disable|status|gc|snapshot|impact|why` — подкоманды графа знаний."""

from __future__ import annotations

import json

from ..core import common as sdd
from ..i18n import tr


def cmd_ingest(args) -> int:
    from .ingest import ingest

    return ingest(dry_run=args.dry_run, host=args.host, port=args.port, name=args.graph)


def cmd_enable(args) -> int:
    """Включить запись графа из этой копии: метка `.sdd/graph-enabled` с корнем копии и именем машины."""
    import sys

    line, warning = sdd.enable_graph()
    if warning:
        print(warning, file=sys.stderr)
    print(line)
    return 0


def cmd_disable(args) -> int:
    """Выключить запись графа из этой копии: снять метку."""
    print(sdd.disable_graph())
    return 0


def cmd_status(args) -> int:
    from .mcp import graph_status

    print(json.dumps(graph_status(), ensure_ascii=False, indent=2, default=str))
    return 0


def cmd_snapshot(args) -> int:
    from .snapshot import snapshot

    return snapshot(args.out)


def cmd_gc(args) -> int:
    """Удалить графы по префиксу имени в контуре `graph_contour()` — сторона записи, и с `--dry-run` тоже."""
    contour = sdd.graph_contour()
    if contour is None:
        kind, reason = sdd.graph_refusal() or ("адрес", sdd.graph_unconfigured_reason())
        if kind == "метка":
            print(tr("graph.cli.cmd_gc.3", "[ERROR] графы не тронуты: {reason}", reason=reason))
            return 1
        print(
            tr(
                "graph.cli.cmd_gc.4",
                "[ERROR] граф не настроен ({reason}) — {GRAPH_HINT}",
                reason=reason,
                GRAPH_HINT=sdd.graph_hint(),
            )
        )
        return 1
    from falkordb import FalkorDB

    prefixes = [p.strip() for p in args.prefix.split(",") if p.strip()]
    if not prefixes:
        print("[ERROR] --prefix a,b")
        return 1
    masked = [p for p in prefixes if any(ch in p for ch in "%_")]
    if masked:
        print(
            tr(
                "graph.cli.cmd_gc.5",
                "[ERROR] префикс с маской %/_ ({value1}) не принимается — только буквальное начало имени",
                value1=", ".join(masked),
            )
        )
        return 1
    loose = [p for p in prefixes if not p.endswith("-")]
    if loose and not args.yes and not args.dry_run:
        print(
            tr(
                "graph.cli.cmd_gc.6",
                "[ERROR] префикс без завершающего '-' ({value1}) зацепит соседние графы; подтвердите --yes",
                value1=", ".join(loose),
            )
        )
        return 1
    host, port, password = contour
    db = FalkorDB(host=host, port=port, password=password)
    victims = [g for g in db.list_graphs() if any(g.startswith(p) for p in prefixes)]
    for g in victims:
        if not args.dry_run:
            db.select_graph(g).delete()
    print(json.dumps({"ok": True, "dry_run": args.dry_run, "deleted": victims}, ensure_ascii=False, indent=2))
    return 0


def cmd_query(args) -> int:
    from .snapshot import query

    answer = query(args.graph_cmd, args.node, args.ref, args.worktree)
    print(json.dumps(answer, ensure_ascii=False, indent=2))
    return 1 if "error" in answer else 0


def register(sub) -> None:
    p = sub.add_parser(
        "graph",
        help=tr(
            "graph.cli.register.1", "граф знаний: ingest | enable | disable | status | gc | snapshot | impact | why"
        ),
    )
    s = p.add_subparsers(dest="graph_cmd", required=True)
    for tool in ("impact", "why"):
        query = s.add_parser(tool, help=tr("graph.cli.query", "связи по коммиту или рабочей копии"))
        query.add_argument("node", metavar="ID")
        source = query.add_mutually_exclusive_group(required=True)
        source.add_argument("--ref", metavar="REV", help=tr("graph.cli.ref", "коммит, ветка, тег или HEAD"))
        source.add_argument(
            "--worktree", action="store_true", help=tr("graph.cli.worktree", "файлы на диске с локальными изменениями")
        )
        query.set_defaults(func=cmd_query)
    i = s.add_parser("ingest", help=tr("graph.cli.register.2", "пересобрать граф из файлов SDD"))
    i.add_argument("--dry-run", action="store_true", help=tr("graph.cli.register.3", "парсинг и сводка без БД"))
    i.add_argument("--host")
    i.add_argument("--port", type=int)
    i.add_argument("--graph")
    i.set_defaults(func=cmd_ingest)
    en = s.add_parser(
        "enable", help=tr("graph.cli.register.4", "включить запись графа из этой копии (метка .sdd/graph-enabled)")
    )
    en.set_defaults(func=cmd_enable)
    dis = s.add_parser("disable", help=tr("graph.cli.register.5", "выключить запись графа из этой копии"))
    dis.set_defaults(func=cmd_disable)
    st = s.add_parser("status", help=tr("graph.cli.register.6", "свежесть графа и счётчики"))
    st.set_defaults(func=cmd_status)
    gc = s.add_parser(
        "gc", help=tr("graph.cli.register.7", "удалить графы по префиксу (e2e-, conformance-, ci-local-)")
    )
    gc.add_argument("--prefix", required=True)
    gc.add_argument("--dry-run", action="store_true")
    gc.add_argument("--yes", action="store_true", help=tr("graph.cli.register.8", "префикс без завершающего '-'"))
    gc.set_defaults(func=cmd_gc)
    sn = s.add_parser("snapshot", help=tr("graph.cli.register.9", "самодостаточный HTML-снапшот графа"))
    sn.add_argument("--out", default=str(sdd.REPO / "docs" / "graph-snapshot.html"))
    sn.set_defaults(func=cmd_snapshot)
