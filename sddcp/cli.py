"""`sdd` — единая точка входа: процесс, граф, координация, MCP-серверы, хуки, тесты.

    sdd init <name> [--lang ru|en]       новый проект из чистого шаблона
    sdd template sync|check              шаблон из файлов платформы (только в репозитории платформы)
    sdd task done <spec-id>#T-NN         отметка [x] на main (интегратор)
    sdd validate [--fix]                 sdd graph ingest|enable|disable|status|gc|snapshot|impact|why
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
import os
import sys
from pathlib import Path

from . import __version__, i18n
from .i18n import tr

HELP_EN = """`sdd` — project workflow, graph, coordination, MCP servers, hooks and tests.

    sdd init <name> [--lang ru|en]       create a project from a clean template
    sdd template sync|check              rebuild or verify the template in the platform repository
    sdd task done <spec-id>#T-NN         mark a task [x] on main (integrator)
    sdd validate [--fix]                 sdd graph ingest|enable|disable|status|gc|snapshot|impact|why
    sdd new <type> <slug> [--owner]      sdd coord ready|claim|renew|release|list|changes|allocate|emit|status|init
                                         sdd coord run -- <cmd>  (renew the holder's leases while the command runs)
    sdd queue enqueue <spec> --head <sha> --base <sha>   request a merge by ID and SHA
    sdd queue status <id>                check a merge request in the queue
    sdd approve <target> [gate] --by     sdd mcp graph|coord
    sdd adr amend <stem> --spec <id>     add a dated clarification to an ADR and record a decision
    sdd hook pre-commit|commit-msg|post-commit
    sdd test conformance|e2e             sdd version

The core (validate/new/approve/hook) uses the standard library only. Run `python -m sddcp …`
with Python 3.11+. For graph/coord/mcp, install the extras with pip install .[graph,coord].
"""


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="sdd",
        description=HELP_EN if i18n.languages().display == "en" else __doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    from .core import (
        adr,
        approve,
        gates,
        hooks,
        init,
        metrics,
        newspec,
        remark,
        taskcmd,
        template,
        trace,
        tracelog,
        validate,
    )

    taskcmd.register(sub)
    trace.register(sub)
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
    p = sub.add_parser(
        "version",
        help=tr("cli.build_parser.1", "версия, положение пакета, ревизия платформы, отставание и пин проекта"),
    )
    p.add_argument("--json", action="store_true", help=tr("cli.build_parser.2", "то же объектом"))
    p.add_argument(
        "--pin",
        action="store_true",
        help=tr(
            "cli.build_parser.3",
            "записать текущую ревизию внешнего чекаута в [platform] rev sdd.toml",
        ),
    )
    p.set_defaults(func=version_cmd)
    return ap


def _placement_text() -> dict[str, str]:
    return {
        "external": tr(
            "cli.module.1",
            "внешний чекаут",
        ),
        "project": tr(
            "cli.module.2",
            "репозиторий проекта: свой чекаут платформы или вендоренный sddcp/",
        ),
        "none": tr("cli.module.3", "не git"),
    }


def _pin_text(state: dict) -> str:
    pin = state.get("pin")
    if not pin:
        return tr("cli._pin_text.1", "пин: не задан ([platform] rev)")
    if not state.get("pin_valid"):
        return tr("cli._pin_text.2", "пин: {pin} — не распознан (sha из 7–40 hex)", pin=pin)
    if state.get("placement") != "external":
        return tr(
            "cli._pin_text.3",
            "пин: {pin} — не сверяется ({value2})",
            pin=pin,
            value2=_placement_text()[state["placement"]],
        )
    rel, dist = state.get("pin_relation"), state.get("pin_distance")
    detail = {
        "equal": tr(
            "cli._pin_text.4",
            "совпадает с ревизией",
        ),
        "behind": tr(
            "cli._pin_text.5",
            "ревизия отстаёт на {dist} коммит(ов)",
            dist=dist,
        ),
        "ahead": tr("cli._pin_text.6", "ревизия впереди на {dist} коммит(ов)", dist=dist),
        "diverged": tr(
            "cli._pin_text.7",
            "расхождение {dist} коммит(ов): {value2} своих, {value3} пина",
            dist=dist,
            value2=state.get("pin_ahead"),
            value3=state.get("pin_behind"),
        ),
        "unknown": tr("cli._pin_text.8", "неизвестен чекауту — git fetch"),
    }.get(rel, tr("cli._pin_text.9", "не сверен"))
    return tr("cli._pin_text.10", "пин: {pin} — {detail}", pin=pin, detail=detail)


def _write_pin(sdd, state: dict) -> int:
    """`sdd version --pin`: только внешний чистый чекаут; иначе rc 2 с причиной."""
    reason = (
        tr(
            "cli._write_pin.1",
            "пакет в репозитории проекта (свой чекаут платформы или вендоренный sddcp/) — пин неприменим",
        )
        if state.get("placement") == "project"
        else tr(
            "cli._write_pin.2",
            "ревизия платформы неизвестна (пакет не в git)",
        )
        if state.get("placement") != "external" or not state.get("rev")
        else tr("cli._write_pin.3", "незакоммиченные правки под пакетом — ревизия не описывает код")
        if state.get("dirty")
        else tr(
            "cli._write_pin.4",
            "sdd.toml проекта не найден ({CONFIG_FILE})",
            CONFIG_FILE=sdd.CONFIG_FILE,
        )
        if not sdd.CONFIG_FILE.exists()
        else None
    )
    if reason:
        print(f"[ERROR] sdd version --pin: {reason}")
        return 2
    try:
        sdd.set_platform_pin(sdd.CONFIG_FILE, state["rev"])
    except (OSError, ValueError) as exc:
        print(
            tr(
                "cli._write_pin.5",
                "[ERROR] sdd version --pin: {CONFIG_FILE} не изменён — {exc}",
                CONFIG_FILE=sdd.CONFIG_FILE,
                exc=exc,
            )
        )
        return 2
    print(
        tr(
            "cli._write_pin.6",
            "OK. [platform] rev = {rev} записан в {CONFIG_FILE}",
            rev=state["rev"],
            CONFIG_FILE=sdd.CONFIG_FILE,
        )
    )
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
    except Exception as exc:  # битый sdd.toml (BOM и т. п.): версия печатается без traceback
        if getattr(args, "json", False) and not getattr(args, "pin", False):
            print(
                json.dumps({"version": __version__, "package": str(pkg), "check_error": str(exc)}, ensure_ascii=False)
            )
        else:
            print(f"sdd {__version__} ({pkg})")
            print(
                tr(
                    "cli.version_cmd.1",
                    "[warn] платформа: проверка не выполнена — sdd.toml не разобран? ({exc})",
                    exc=exc,
                )
            )
        return 2 if getattr(args, "pin", False) else 0
    if getattr(args, "pin", False):
        return _write_pin(sdd, state)
    disabled = os.environ.get("SDD_PLATFORM_CHECK") == "0"
    if getattr(args, "json", False):
        print(
            json.dumps(
                {"version": __version__, "package": str(pkg), **state, "check_disabled": disabled}, ensure_ascii=False
            )
        )
        return 0
    print(f"sdd {__version__} ({pkg})")
    where = _placement_text()[state["placement"]] + (
        f" ({state['toplevel']})" if state["placement"] == "external" else ""
    )
    print(tr("cli.version_cmd.2", "положение: {where}", where=where))
    if state["placement"] == "external":
        print(
            tr(
                "cli.version_cmd.3",
                "ревизия: {value1}",
                value1=(state["rev"] or "")[:7],
            )
            + (
                tr(
                    "cli.version_cmd.4",
                    " (незакоммиченные правки под пакетом)",
                )
                if state.get("dirty")
                else ""
            )
        )
        if state.get("upstream"):
            lag = (
                tr(
                    "cli.version_cmd.5",
                    "{behind} коммит(ов)",
                    behind=state["behind"],
                )
                if state.get("behind") is not None
                else tr(
                    "cli.version_cmd.6",
                    "не считается в CI",
                )
            )
            print(
                tr(
                    "cli.version_cmd.7",
                    "upstream: {value1}, отставание: {lag} (по локальным ссылкам, без fetch)",
                    value1=state["upstream"].replace("refs/remotes/", ""),
                    lag=lag,
                )
            )
        else:
            print(tr("cli.version_cmd.8", "upstream: удалённых ссылок нет — отставание не считается"))
    print(_pin_text(state))
    for problem in state.get("config_problems") or []:
        print(tr("cli.version_cmd.9", "настройка: {problem}", problem=problem))
    if state.get("timed_out"):
        print(
            tr(
                "cli.version_cmd.10",
                "git чекаута не ответил за {PLATFORM_GIT_BUDGET_S:g} с — состояние неполное",
                PLATFORM_GIT_BUDGET_S=sdd.PLATFORM_GIT_BUDGET_S,
            )
        )
    if disabled:
        print(tr("cli.version_cmd.11", "проверка платформы перед командами выключена (SDD_PLATFORM_CHECK=0)"))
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
        print(tr("cli.platform_guard.1", "[warn] платформа: проверка не выполнена ({exc})", exc=exc), file=err)
        return None
    for line in lines:
        print(tr("cli.platform_guard.2", "[warn] платформа: {line}", line=line), file=err)
    if (
        state.get("enforce")
        and state.get("placement") == "external"
        and getattr(args, "cmd", None) == "hook"
        and getattr(args, "which", None) in ("pre-commit", "commit-msg")
        and state.get("pin_relation") != "equal"
    ):
        reason = lines[0] if lines else tr("cli.platform_guard.3", "пин [platform] rev не задан")
        print(
            tr(
                "cli.platform_guard.4",
                "[ERROR] платформа: [platform] enforce = true — хук {which} не запущен: {reason}",
                which=args.which,
                reason=reason,
            ),
            file=err,
        )
        return 1
    return None


def command_languages(argv: list[str], personal: str | None) -> i18n.Languages:
    """Выбираем язык до формирования справки. Для init важен только каталог назначения."""
    from .core import common as sdd

    target = None
    requested = None
    if argv[:1] == ["init"]:
        preview = argparse.ArgumentParser(add_help=False, exit_on_error=False)
        preview.add_argument("name", nargs="?")
        for flag in ("--owner", "--target", "--lang"):
            preview.add_argument(flag)
        try:
            args, _ = preview.parse_known_args(argv[1:])
        except argparse.ArgumentError:
            return i18n.select(existing=False, personal=personal)  # полную ошибку выдаст основной парсер
        if not (args.target or args.name):
            return i18n.select(existing=False, requested=args.lang, personal=personal)
        target = Path(args.target or args.name).resolve()
        requested = args.lang
    if target is not None:
        return sdd.project_languages(target, requested=requested, personal=personal)
    return sdd.project_languages(personal=personal)


def main(argv: list[str] | None = None) -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    argv = sys.argv[1:] if argv is None else argv
    personal = os.environ.get("SDD_LANG")
    try:
        selected = command_languages(argv, personal)
    except (ValueError, OSError) as exc:
        # У проверки индекса и диапазона свой источник правил. Рабочий TOML может
        # задавать язык подсказок, но его ошибка не меняет вердикт о другой версии.
        revision_check = argv[:2] in (["hook", "pre-commit"], ["hook", "commit-range"], ["gates", "check"])
        version_report = argv[:1] == ["version"] and "--pin" not in argv and exc.__cause__ is not None
        graph_ref = argv[:2] in (["graph", "impact"], ["graph", "why"]) and any(
            x == "--ref" or x.startswith("--ref=") for x in argv[2:]
        )
        if not revision_check and not version_report and not graph_ref and argv[:1] != ["trace"]:
            print(f"[ERROR] {exc}", file=sys.stderr)
            return 2
        selected = i18n.select(existing=True, personal=personal)
    with i18n.using(selected):
        if personal is not None and personal not in i18n.LANGUAGES:
            warning = tr(
                "language.personal", "SDD_LANG должен быть ru или en. Выбран {language}.", language=selected.display
            )
            print(f"[warn] {warning}", file=sys.stderr)
        return _dispatch(argv)


def _dispatch(argv: list[str]) -> int:
    args = build_parser().parse_args(argv)
    refused = platform_guard(args)
    if refused is not None:
        return refused
    try:
        return int(args.func(args) or 0)
    except ImportError as exc:
        print(
            tr(
                "cli._dispatch.1",
                "[ERROR] не хватает зависимости: {exc}\n"
                "        pip install '.[graph,coord]'  (ядро sdd работает без них)",
                exc=exc,
            )
        )
        return 2


if __name__ == "__main__":
    sys.exit(main())
