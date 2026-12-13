"""`sdd queue …` — очередь влития: заявка с id и SHA вместо «готов к влитию» в переписке.

`enqueue` переводит намерение агента в запись координации, у которой есть id, база, голова и состояние;
`status` и `report` её показывают. `work` — один проход воркера по одной
заявке (rebase → гейты → fast-forward): все правила влития живут в `worker.process`, здесь только
разбор аргументов и обработка ошибок.

Поверхность ошибок — та же, что у `sdd coord`: схема не та (`schema_mismatch`), ошибка вызывающего
(`client_error`), координация недоступна (`advisory`); всё это rc 2, ответ — JSON в stdout.
"""

from __future__ import annotations

from ..core.common import redact_dsn
from ..core.hooks import GitError, GitMissing
from ..i18n import tr
from .store import ClientError, SchemaError, dumps, schema_hint


def _foreign_cwd(cwd: str, sdd) -> str:
    """Текст отказа, если `--cwd` не равен корню процесса; пустая строка — корень свой.

    Сравниваются РАЗРЕШЁННЫЕ пути с нормализацией регистра: на Windows один и тот же корень приходит
    и как `C:\\…`, и как `c:\\…`, и отказ по регистру был бы отказом на верном состоянии. `--cwd` не
    задан — вопрос не задаётся: воркер работает в корне процесса, и это и есть разрешённый случай."""
    if not cwd:
        return ""
    import os
    from pathlib import Path

    root, want = Path(sdd.REPO).resolve(), Path(cwd).resolve()
    if os.path.normcase(str(want)) == os.path.normcase(str(root)):
        return ""
    return tr(
        "coord.queue_cli._foreign_cwd.1",
        "--cwd {want} не равен корню процесса {root}: обе половины перештамповки обязаны работать с одним деревом, "
        "иначе строка прогона правится в одном, а коммитится в другом. Запустите `sdd queue work` из нужного дерева.",
        want=want,
        root=root,
    )


def _svc(args):
    from .service import CoordService

    return CoordService.from_env(
        getattr(args, "dsn", None), getattr(args, "holder", None), getattr(args, "project", None)
    )


def run(args) -> int:
    from ..core import common as sdd

    sdd.setup_stdout()
    try:
        svc = _svc(args)
    except SchemaError as exc:
        print(dumps({"error": redact_dsn(exc), "mode": "schema_mismatch", "hint": schema_hint(exc)}))
        return 2
    except Exception as exc:
        print(
            dumps(
                {
                    "error": tr(
                        "coord.queue_cli.run.1",
                        "координация недоступна: {redact_dsn}",
                        redact_dsn=redact_dsn(exc),
                    ),
                    "mode": "advisory",
                }
            )
        )
        return 2
    try:
        if args.queue_cmd == "enqueue":
            out = svc.mr_enqueue(args.spec, args.base, args.head, args.lease or None, args.id or None, args.key or None)
        elif args.queue_cmd == "report":
            out = svc.mr_report(args.id)
        elif args.queue_cmd == "list":
            # Без этой команды очередь не вызываема из пайплайна: джоб `coord-queue` не может узнать,
            # какие заявки ждут прохода (настоящий прогон идёт post-merge, а не локально).
            # Своего правила здесь нет: порядок FIFO и ограничение держит `mr_list` бэкенда
            out = svc.mr_list(args.state or None, args.limit)
        elif args.queue_cmd == "work":
            # Перештамповка состоит из двух половин — `journal.md` правит общий ответчик
            # `taskcmd.amend_evidence_sha` (у него cwd нет и не нужен, им же пользуется
            # `sdd task evidence --amend-sha`), а коммит делает воркер с `cwd`. При чужом корне
            # половины уходят в РАЗНЫЕ деревья: запись в дерево процесса, коммит — в чужое. Отказ
            # стоит одной проверки, поддержка — правки общего ответчика; выбран отказ.
            foreign = _foreign_cwd(args.cwd, sdd)
            if foreign:
                print(dumps({"error": foreign, "mode": "client_error"}))
                return 2
            from .worker import process

            # Параметры после id задаём по именам, чтобы добавление параметра в process
            # не сдвинуло значения остальных аргументов.
            out = process(
                svc, args.id, branch=args.branch or None, cwd=args.cwd or None, source_branch=args.source_branch or None
            )
        else:  # status
            out = svc.mr_get(args.id) or {"ok": False, "reason": "unknown", "id": args.id}
    except SchemaError as exc:
        print(dumps({"error": redact_dsn(exc), "mode": "schema_mismatch", "hint": schema_hint(exc)}))
        return 2
    except (ClientError, ValueError) as exc:
        print(dumps({"error": redact_dsn(exc), "mode": "client_error"}))
        return 2
    except (GitError, GitMissing) as exc:
        # отказ git — это не «координация недоступна»: перепутать их значит послать агента чинить
        # базу, когда сломан репозиторий (`work` — единственная команда очереди, трогающая git)
        print(dumps({"error": f"git: {redact_dsn(exc)}", "mode": "git_error"}))
        return 2
    except Exception as exc:
        print(
            dumps(
                {
                    "error": tr(
                        "coord.queue_cli.run.2",
                        "координация недоступна: {redact_dsn}",
                        redact_dsn=redact_dsn(exc),
                    ),
                    "mode": "advisory",
                }
            )
        )
        return 2
    print(dumps(out))
    return 2 if isinstance(out, dict) and out.get("ok") is False else 0


def register(sub) -> None:
    p = sub.add_parser(
        "queue",
        help=tr("coord.queue_cli.register.1", "очередь влития: enqueue | status (заявка с id и SHA вместо переписки)"),
    )
    p.add_argument("--dsn")
    p.add_argument("--holder")
    p.add_argument("--project")
    s = p.add_subparsers(dest="queue_cmd", required=True)
    x = s.add_parser(
        "enqueue",
        help=tr(
            "coord.queue_cli.register.2",
            "поставить заявку на влитие: sdd queue enqueue <spec> --head <sha> --base <sha>",
        ),
    )
    x.add_argument("spec", help=tr("coord.queue_cli.register.3", "id спеки, чья ветка идёт на влитие"))
    x.add_argument(
        "--head", required=True, help=tr("coord.queue_cli.register.4", "SHA головы ветки, на котором шли проверки")
    )
    # база задаётся явно, а не берётся из локальной `main`: та может отстать от `<remote>/main`,
    # и проверки пошли бы против устаревшей базы
    x.add_argument(
        "--base", required=True, help=tr("coord.queue_cli.register.5", "SHA базы, против которой шли проверки")
    )
    x.add_argument(
        "--lease",
        default="",
        help=tr("coord.queue_cli.register.6", "lease_id работы над спекой (проверяется на живость)"),
    )
    x.add_argument(
        "--id", default="", help=tr("coord.queue_cli.register.7", "номер заявки (по умолчанию выдаёт координация)")
    )
    x.add_argument("--key", default="", help=tr("coord.queue_cli.register.8", "ключ идемпотентности"))
    x = s.add_parser("status", help=tr("coord.queue_cli.register.9", "состояние заявки: sdd queue status <id>"))
    x.add_argument("id", help=tr("coord.queue_cli.register.10", "номер заявки, например q-17"))
    x = s.add_parser(
        "report",
        help=tr(
            "coord.queue_cli.register.11", "отчёт по заявке: кто поставил, на каком SHA шли проверки, гейт, возвраты"
        ),
    )
    x.add_argument("id", help=tr("coord.queue_cli.register.12", "номер заявки, например q-17"))
    x = s.add_parser(
        "list",
        help=tr("coord.queue_cli.register.13", "заявки очереди: все или одного состояния, FIFO по времени постановки"),
    )
    x.add_argument(
        "--state",
        default="",
        choices=["", "enqueued", "tested", "merged", "rejected"],
        help=tr("coord.queue_cli.register.14", "оставить только это состояние; без аргумента — все"),
    )
    x.add_argument(
        "--limit",
        type=int,
        default=50,
        help=tr("coord.queue_cli.register.15", "сколько заявок отдать (по умолчанию 50)"),
    )
    x = s.add_parser(
        "work",
        help=tr("coord.queue_cli.register.16", "прогнать заявку: rebase → гейты → fast-forward (идемпотентно по id)"),
    )
    x.add_argument("id", help=tr("coord.queue_cli.register.17", "номер заявки, например q-17"))
    x.add_argument(
        "--branch",
        default="",
        help=tr("coord.queue_cli.register.18", "ветка влития (по умолчанию default-ветка репозитория)"),
    )
    x.add_argument(
        "--source-branch",
        default="",
        help=tr("coord.queue_cli.register.19", "ветка заявки: её голова сверяется с head_sha заявки перед влитием"),
    )
    x.add_argument(
        "--cwd",
        default="",
        help=tr(
            "coord.queue_cli.register.20",
            "рабочее дерево git-операций; допустим только корень самого процесса — перештамповка строк "
            "прогона идёт общим ответчиком без cwd, и чужой корень развёл бы её половины по разным "
            "деревьям",
        ),
    )
    p.set_defaults(func=run)
