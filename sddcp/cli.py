"""`sdd` — единая точка входа: процесс, граф, координация, MCP-серверы, хуки, тесты.

    sdd init <name> [--target DIR]       новый проект из чистого шаблона
    sdd template sync|check              шаблон из файлов платформы (только в репозитории платформы)
    sdd task done <spec-id>#T-NN         отметка [x] на main (интегратор)
    sdd validate [--fix]                 sdd graph ingest|enable|disable|status|gc|snapshot
    sdd new <type> <slug> [--owner]      sdd coord ready|claim|renew|release|list|changes|allocate|emit|status|init
                                         sdd coord run -- <cmd>  (лизы holder'а продлеваются, пока идёт команда)
    sdd queue enqueue <spec> --head <sha> --base <sha>   заявка на влитие: id и SHA вместо «готов к влитию»
    sdd queue status <id>                состояние заявки
    sdd approve <target> [gate] --by     sdd mcp graph|coord
    sdd adr amend <stem> --spec <id>     датированное уточнение ADR + событие decision
    sdd hook pre-commit|commit-msg|post-commit
    sdd test conformance|e2e             sdd version

Ядро (validate/new/approve/hook) — только stdlib: `python -m sddcp …` работает везде,
где есть Python 3.11+. graph/coord/mcp требуют extras: pip install .[graph,coord].
"""
from __future__ import annotations

import argparse
import sys

from . import __version__


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="sdd", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    from .core import adr, approve, gates, hooks, init, metrics, newspec, remark, taskcmd, template, tracelog, validate
    taskcmd.register(sub)
    metrics.register(sub)
    remark.register(sub)
    adr.register(sub)
    init.register(sub)
    template.register(sub)
    validate.register(sub)
    newspec.register(sub)
    approve.register(sub)
    hooks.register(sub)
    gates.register(sub)
    tracelog.register(sub)
    from .graph import cli as graph_cli
    graph_cli.register(sub)
    from .coord import cli as coord_cli
    coord_cli.register(sub)
    from .coord import queue_cli
    queue_cli.register(sub)
    from . import mcp as mcp_cli
    mcp_cli.register(sub)
    from . import tests as tests_cli
    tests_cli.register(sub)
    p = sub.add_parser("version", help="версия, положение пакета, ревизия платформы, отставание и пин проекта")
    p.add_argument("--json", action="store_true", help="то же объектом")
    p.add_argument("--pin", action="store_true", help="записать текущую ревизию внешнего чекаута в [platform] rev sdd.toml")
    p.set_defaults(func=version_cmd)
    return ap


PLACEMENT_TEXT = {"external": "внешний чекаут", "project": "репозиторий проекта: свой чекаут платформы или вендоренный sddcp/",
                  "none": "не git"}


def _pin_text(state: dict) -> str:
    pin = state.get("pin")
    if not pin:
        return "пин: не задан ([platform] rev)"
    if not state.get("pin_valid"):
        return f"пин: {pin} — не распознан (sha из 7–40 hex)"
    if state.get("placement") != "external":
        return f"пин: {pin} — не сверяется ({PLACEMENT_TEXT[state['placement']]})"
    rel, dist = state.get("pin_relation"), state.get("pin_distance")
    detail = {"equal": "совпадает с ревизией", "behind": f"ревизия отстаёт на {dist} коммит(ов)",
              "ahead": f"ревизия впереди на {dist} коммит(ов)",
              "diverged": f"расхождение {dist} коммит(ов): {state.get('pin_ahead')} своих, {state.get('pin_behind')} пина",
              "unknown": "неизвестен чекауту — git fetch"}.get(rel, "не сверен")
    return f"пин: {pin} — {detail}"


def _write_pin(sdd, state: dict) -> int:
    """`sdd version --pin`: только внешний чистый чекаут; иначе rc 2 с причиной."""
    reason = ("пакет в репозитории проекта (свой чекаут платформы или вендоренный sddcp/) — пин неприменим"
              if state.get("placement") == "project"
              else "ревизия платформы неизвестна (пакет не в git)" if state.get("placement") != "external" or not state.get("rev")
              else "незакоммиченные правки под пакетом — ревизия не описывает код" if state.get("dirty")
              else f"sdd.toml проекта не найден ({sdd.CONFIG_FILE})" if not sdd.CONFIG_FILE.exists() else None)
    if reason:
        print(f"[ERROR] sdd version --pin: {reason}")
        return 2
    try:
        sdd.set_platform_pin(sdd.CONFIG_FILE, state["rev"])
    except (OSError, ValueError) as exc:
        print(f"[ERROR] sdd version --pin: {sdd.CONFIG_FILE} не изменён — {exc}")
        return 2
    print(f"OK. [platform] rev = {state['rev']} записан в {sdd.CONFIG_FILE}")
    return 0


def version_cmd(args) -> int:
    """`sdd version [--json] [--pin]`: версия, путь пакета, положение; для внешнего чекаута — ревизия,
    правки, upstream и отставание по локальным ссылкам, пин и сверка. Предупреждений не печатает — показывает то же полностью."""
    import json
    import os
    from pathlib import Path

    from .core import common as sdd
    pkg = Path(__file__).resolve().parent
    try:
        state = sdd.platform_state()
    except Exception as exc:                          # битый sdd.toml (BOM и т. п.): версия печатается без traceback
        if getattr(args, "json", False) and not getattr(args, "pin", False):
            print(json.dumps({"version": __version__, "package": str(pkg), "check_error": str(exc)}, ensure_ascii=False))
        else:
            print(f"sdd {__version__} ({pkg})")
            print(f"[warn] платформа: проверка не выполнена — sdd.toml не разобран? ({exc})")
        return 2 if getattr(args, "pin", False) else 0
    if getattr(args, "pin", False):
        return _write_pin(sdd, state)
    disabled = os.environ.get("SDD_PLATFORM_CHECK") == "0"
    if getattr(args, "json", False):
        print(json.dumps({"version": __version__, "package": str(pkg), **state, "check_disabled": disabled}, ensure_ascii=False))
        return 0
    print(f"sdd {__version__} ({pkg})")
    where = PLACEMENT_TEXT[state["placement"]] + (f" ({state['toplevel']})" if state["placement"] == "external" else "")
    print(f"положение: {where}")
    if state["placement"] == "external":
        print(f"ревизия: {(state['rev'] or '')[:7]}" + (" (незакоммиченные правки под пакетом)" if state.get("dirty") else ""))
        if state.get("upstream"):
            lag = f"{state['behind']} коммит(ов)" if state.get("behind") is not None else "не считается в CI"
            print(f"upstream: {state['upstream'].replace('refs/remotes/', '')}, отставание: {lag} (по локальным ссылкам, без fetch)")
        else:
            print("upstream: удалённых ссылок нет — отставание не считается")
    print(_pin_text(state))
    for problem in state.get("config_problems") or []:
        print(f"настройка: {problem}")
    if state.get("timed_out"):
        print(f"git чекаута не ответил за {sdd.PLATFORM_GIT_BUDGET_S:g} с — состояние неполное")
    if disabled:
        print("проверка платформы перед командами выключена (SDD_PLATFORM_CHECK=0)")
    return 0


def platform_guard(args, err=None) -> int | None:
    """Перед командой: строки `[warn] платформа: …` в stderr — только для внешнего чекаута; stdout не
    трогается. `[platform] enforce = true` и внешний чекаут: `sdd hook pre-commit|commit-msg` при расхождении с пином — rc 1 до
    хука. `SDD_PLATFORM_CHECK=0` и `sdd version` — без проверки. Сбой самой проверки — одна строка, команда идёт."""
    import os
    err = err or sys.stderr
    if os.environ.get("SDD_PLATFORM_CHECK") == "0" or getattr(args, "cmd", None) == "version":
        return None
    try:
        from .core import common as sdd
        state = sdd.platform_state()
        lines = sdd.platform_warnings(state)
    except Exception as exc:
        print(f"[warn] платформа: проверка не выполнена ({exc})", file=err)
        return None
    for line in lines:
        print(f"[warn] платформа: {line}", file=err)
    if (state.get("enforce") and state.get("placement") == "external" and getattr(args, "cmd", None) == "hook"
            and getattr(args, "which", None) in ("pre-commit", "commit-msg") and state.get("pin_relation") != "equal"):
        reason = lines[0] if lines else "пин [platform] rev не задан"
        print(f"[ERROR] платформа: [platform] enforce = true — хук {args.which} не запущен: {reason}", file=err)
        return 1
    return None


def main(argv: list[str] | None = None) -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    args = build_parser().parse_args(argv)
    refused = platform_guard(args)
    if refused is not None:
        return refused
    try:
        return int(args.func(args) or 0)
    except ImportError as exc:
        print(f"[ERROR] не хватает зависимости: {exc}\n"
              f"        pip install '.[graph,coord]'  (ядро sdd работает без них)")
        return 2


if __name__ == "__main__":
    sys.exit(main())
