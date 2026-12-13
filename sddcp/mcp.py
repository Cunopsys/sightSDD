"""`sdd mcp graph|coord` — запуск MCP-серверов (stdio) для .mcp.json."""

from __future__ import annotations

from .i18n import tr


def run(args) -> int:
    if args.server == "graph":
        from .graph.mcp import serve
    else:
        from .coord.mcp import serve
    return serve()


def register(sub) -> None:
    p = sub.add_parser("mcp", help=tr("mcp.register.1", "MCP-сервер: graph | coord (stdio)"))
    p.add_argument("server", choices=["graph", "coord"])
    p.set_defaults(func=run)
