"""`sdd graph ingest|enable|disable|status|gc|snapshot` — подкоманды графа знаний."""
from __future__ import annotations

import json

from ..core import common as sdd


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
            print(f"[ERROR] графы не тронуты: {reason}"); return 1
        print(f"[ERROR] граф не настроен ({reason}) — {sdd.GRAPH_HINT}"); return 1
    from falkordb import FalkorDB
    prefixes = [p.strip() for p in args.prefix.split(",") if p.strip()]
    if not prefixes:
        print("[ERROR] --prefix a,b"); return 1
    masked = [p for p in prefixes if any(ch in p for ch in "%_")]
    if masked:
        print(f"[ERROR] префикс с маской %/_ ({', '.join(masked)}) не принимается — только буквальное начало имени"); return 1
    loose = [p for p in prefixes if not p.endswith("-")]
    if loose and not args.yes and not args.dry_run:
        print(f"[ERROR] префикс без завершающего '-' ({', '.join(loose)}) зацепит соседние графы; подтвердите --yes"); return 1
    host, port, password = contour
    db = FalkorDB(host=host, port=port, password=password)
    victims = [g for g in db.list_graphs() if any(g.startswith(p) for p in prefixes)]
    for g in victims:
        if not args.dry_run:
            db.select_graph(g).delete()
    print(json.dumps({"ok": True, "dry_run": args.dry_run, "deleted": victims}, ensure_ascii=False, indent=2))
    return 0


def register(sub) -> None:
    p = sub.add_parser("graph", help="граф знаний: ingest | enable | disable | status | gc | snapshot")
    s = p.add_subparsers(dest="graph_cmd", required=True)
    i = s.add_parser("ingest", help="пересобрать граф из файлов SDD")
    i.add_argument("--dry-run", action="store_true", help="парсинг и сводка без БД")
    i.add_argument("--host"); i.add_argument("--port", type=int); i.add_argument("--graph")
    i.set_defaults(func=cmd_ingest)
    en = s.add_parser("enable", help="включить запись графа из этой копии (метка .sdd/graph-enabled)")
    en.set_defaults(func=cmd_enable)
    dis = s.add_parser("disable", help="выключить запись графа из этой копии")
    dis.set_defaults(func=cmd_disable)
    st = s.add_parser("status", help="свежесть графа и счётчики")
    st.set_defaults(func=cmd_status)
    gc = s.add_parser("gc", help="удалить графы по префиксу (e2e-, conformance-, ci-local-)")
    gc.add_argument("--prefix", required=True); gc.add_argument("--dry-run", action="store_true")
    gc.add_argument("--yes", action="store_true", help="префикс без завершающего '-'")
    gc.set_defaults(func=cmd_gc)
    sn = s.add_parser("snapshot", help="самодостаточный HTML-снапшот графа")
    sn.add_argument("--out", default=str(sdd.REPO / "docs" / "graph-snapshot.html"))
    sn.set_defaults(func=cmd_snapshot)
