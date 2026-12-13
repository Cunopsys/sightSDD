"""`sdd coord …` — контракт координации из терминала (те же операции, что MCP-тулы)."""
from __future__ import annotations

import argparse
import time

from ..core.common import redact_dsn
from .store import SATURATION_HINT, ClientError, SchemaError, dumps, is_saturation, schema_hint


def _svc(args):
    from .service import CoordService
    return CoordService.from_env(getattr(args, "dsn", None), getattr(args, "holder", None),
                                 getattr(args, "project", None))


LONG_RUN_S_DEFAULT = 1800
CODE_TARGET_PREFIXES = ("task:", "spec:")


def long_run_s() -> tuple[int, str | None]:
    """Порог длинного прогона: `SDD_LONG_RUN_S` → `[coord] long_run_s` → 1800 с.
    Не число секунд — порог по умолчанию и текст предупреждения о конфигурации."""
    import os

    from ..core import common as sdd
    raw = os.environ.get("SDD_LONG_RUN_S") or sdd.config().get("coord", {}).get("long_run_s")
    if raw in (None, ""):
        return LONG_RUN_S_DEFAULT, None
    try:
        value = int(str(raw).strip())
    except ValueError:
        value = 0
    if value <= 0:
        return LONG_RUN_S_DEFAULT, f"long_run_s «{raw}» не число секунд — порог {LONG_RUN_S_DEFAULT} с"
    return value, None


def claim_hints(svc, target: str, ttl_arg: int | None, out: dict) -> dict:
    """claim `task:`/`spec:` с `ok: true` → `ttl_s` (эффективный TTL), `hint` с `sdd coord keepalive` и `warning`, если TTL
    короче порога длинного прогона. Ответ сервиса не меняется — поля добавляет слой CLI и
    MCP (контракт C21 держит сервис без `hint`). TTL не определить — `default_ttl()`, подсказка всё равно.

    «Не меняется» относится и к `warning`: предупреждения СКЛАДЫВАЮТСЯ, пришедшее первым. Утверждение
    проверяется сверкой МНОЖЕСТВ ключей ответа сервиса и итогового,
    а не перечислением полей поимённо: перечисление пропустило бы следующий ключ, который заведёт сервис
    (так было бы с `warning`: у слоя есть своё предупреждение)."""
    if not isinstance(out, dict) or out.get("ok") is not True or not str(target).startswith(CODE_TARGET_PREFIXES):
        return out
    ttl = ttl_arg
    if not ttl:
        try:
            ttl = int(svc.ttl_for(target))
        except Exception:
            from .service import default_ttl
            ttl = default_ttl()
    threshold, config_warning = long_run_s()
    res = {**out, "ttl_s": ttl,
           "hint": (f"длинная работа (полный unit + e2e ≈ {threshold // 60} мин): sdd coord keepalive "
                    f"{out.get('lease_id')} в фоне; без него лиза истечёт в {out.get('expires_at')}")}
    # Пришедшее от сервиса идёт ПЕРВЫМ и остаётся целиком: оно о координации с соседом. Список не начинается
    # со своих предупреждений и не присваивается, затирая чужое: на профиле dev TTL-предупреждение
    # есть почти всегда, и пересечение ПО ЗАВИСИМОСТЯМ (`store.py:126`) иначе не доходило бы до агента НИКОГДА:
    # перекрытие было бы видно только в `blocked_by`, то есть глазами.
    warnings = [w for w in (out.get("warning"), config_warning) if w]
    if ttl < threshold:
        warnings.append(f"TTL {ttl} с короче полного прогона ({threshold} с): запустите keepalive до unit и e2e")
    if warnings:
        res["warning"] = "; ".join(warnings)
    return res


def lost_hint(lease_id: str, out: dict) -> dict:
    """release → `lost`: как зафиксировать уже сделанную работу. Цель лизы через
    координацию не ищется: `status()`, `changes()` и `list()` пишут (реап истёкших, settlement), а подсказка не должна
    ничего записывать; цель видна локально в трейлере `spec:` коммитов с этим `Lease:`."""
    if not isinstance(out, dict) or out.get("reason") != "lost":
        return out
    return {**out, "hint": (
        f"лиза {lease_id} истекла. Работа сделана и закоммичена под этим Lease: — возьмите цель <target> новой лизой "
        f"(sdd coord claim <target>) и сразу sdd coord release <новая лиза> --outcome done --note "
        f"«работа сделана под lost-лизой {lease_id} …; коммиты …». Работа не закончена — re-claim, "
        f"следующий коммит несёт новый Lease:. Цель <target> — трейлер spec: коммитов этой лизы: "
        f"git log --all --grep 'Lease: {lease_id}' --format=%B")}


INIT_WAIT_INTERVAL_S = 1.0


def init_schema_waiting(dsn: str, wait_s: float = 0.0, clock=time.monotonic, sleep=time.sleep,
                        interval: float = INIT_WAIT_INTERVAL_S) -> tuple[dict, int]:
    """`sdd coord init` с повтором до срока → (ответ, код возврата). Без срока — РОВНО одна попытка.

    Повторяются ТОЛЬКО отказы «базы ещё нет». Два вида исключены по существу, и это не перестраховка:
    `SchemaError` означает несовместимую схему, `ValueError` — неподдерживаемый DSN, в том числе ПУСТУЮ
    строку от нераскрытой переменной (`coord_dsn()` отдаёт None, вызывающий подставляет `""`). Ни то,
    ни другое от ожидания не исправится, а повтор превратил бы внятный отказ в минуту молчания — ровно
    то, на чём спотыкается первый день.

    Срок НАЗЫВАЕТСЯ в отказе вместе с числом попыток: «недоступна» без этого не отличить от «подождали
    и не дождались», а человеку нужно знать, увеличивать ли срок. `clock`/`sleep` — параметры, потому
    что иначе проверка повтора стоила бы настоящих секунд; та же идиома, что у heartbeat."""
    from .store import open_store
    deadline = clock() + max(0.0, wait_s)
    attempts = 0
    while True:
        attempts += 1
        try:
            store = open_store(dsn, check=False)
            out = {**store.init_schema(), "schema": "applied"}
            store.close()
            if attempts > 1:
                out["attempts"] = attempts
            return out, 0
        except SchemaError as exc:
            return {"error": redact_dsn(exc), "mode": "schema_mismatch",
                    "hint": schema_hint(exc, "мигрируйте БД вручную (см. текст) и повторите sdd coord init")}, 2
        except ValueError as exc:
            return {"error": f"координация недоступна: {redact_dsn(exc)}", "mode": "advisory"}, 2
        except Exception as exc:
            left = deadline - clock()
            if left <= 0:
                err = f"координация недоступна: {redact_dsn(exc)}"
                if wait_s > 0:
                    err += f" — срок ожидания {wait_s:g} с истёк, попыток {attempts}"
                return {"error": err, "mode": "advisory",
                        "waited_s": wait_s if wait_s > 0 else 0, "attempts": attempts}, 2
            sleep(min(interval, left))


def _unavailable(exc: Exception) -> dict:
    """Ответ на сбой координации: исчерпание мест — свой исход `saturated` (координация жива, повтор через
    несколько секунд), всё прочее — `advisory`. Код возврата у обоих один — 2."""
    if is_saturation(exc):
        return {"error": f"мест в координации нет: {redact_dsn(exc)}", "mode": "saturated", "hint": SATURATION_HINT}
    return {"error": f"координация недоступна: {redact_dsn(exc)}", "mode": "advisory"}


def _keepalive_command(args) -> int:
    """`sdd coord keepalive`: одно короткое соединение с проверкой схемы — окна лиз, затем соединение на круг
    продления без проверки схемы; общий сервис команды не строится — иначе держались бы два соединения."""
    from .service import CoordService
    from .store import PostgresStore
    try:
        first = _svc(args)
        try:
            windows = [args.ttl or first.lease_window(lid) for lid in args.lease_ids]
            dsn, project, holder = first.store.dsn, first.project, first.holder
        finally:
            _close(first)
        return keepalive(None, args.lease_ids, args.ttl or None, args.interval, args.rounds,
                         factory=lambda: CoordService(PostgresStore(dsn), project, holder), windows=windows)
    except SchemaError as exc:
        print(dumps({"error": redact_dsn(exc), "mode": "schema_mismatch", "hint": schema_hint(exc)}))
        return 2
    except (ClientError, ValueError) as exc:
        print(dumps({"error": redact_dsn(exc), "mode": "client_error"}))
        return 2
    except Exception as exc:
        print(dumps(_unavailable(exc)))
        return 2


def run(args) -> int:
    from ..core import common as _sdd
    dsn = getattr(args, "dsn", None)
    if args.coord_cmd == "run":      # команда идёт и без координации: heartbeat сам решает, продлевать ли
        if dsn or coord_configured():                    # без контура — одна строка heartbeat, не две
            _announce(_sdd, dsn)
        return run_command(args)
    _announce(_sdd, dsn)             # stderr: stdout координационных команд — JSON; контур — по --dsn, если он дан
    if args.coord_cmd == "init":
        from ..core import common as sdd
        out, rc = init_schema_waiting(getattr(args, "dsn", None) or sdd.coord_dsn() or "",
                                      float(getattr(args, "wait", 0.0) or 0.0))
        print(dumps(out))
        return rc
    if args.coord_cmd == "abandon-completed" and not (args.by or "").strip():
        # отказ клиента ДО соединения: без имени человека операции нет, и ответ «координация недоступна»
        # подменил бы причину
        print(dumps({"error": "abandon-completed требует --by <имя человека>", "mode": "client_error"}))
        return 2
    if args.coord_cmd == "keepalive":
        return _keepalive_command(args)
    try:
        svc = _svc(args)
    except ClientError as exc:
        print(dumps({"error": redact_dsn(exc), "mode": "client_error"}))
        return 2
    except SchemaError as exc:
        print(dumps({"error": redact_dsn(exc), "mode": "schema_mismatch", "hint": schema_hint(exc)}))
        return 2
    except Exception as exc:
        print(dumps(_unavailable(exc)))
        return 2
    c = args.coord_cmd
    try:
        if c == "status":
            out = svc.status()
        elif c == "ready":
            out = svc.ready(args.cls or None, args.spec or None, args.limit, args.footprint or None, not args.no_explain,
                            args.explain_limit)
        elif c == "claim":
            res = [r.strip() for r in args.resources.split(",") if r.strip()] or None
            out = claim_hints(svc, args.target, args.ttl or None,
                              svc.claim(args.target, args.ttl or None, args.intent or None, res, args.key or None))
            if isinstance(out, dict) and out.get("warning"):
                import sys
                print(f"[warn] {out['warning']}", file=sys.stderr)
        elif c == "renew":
            out = svc.renew(args.lease_id, args.ttl or None, args.key or None)
        elif c == "release":
            out = lost_hint(args.lease_id, svc.release(args.lease_id, args.outcome, args.note or None, force=args.force,
                                                      by=args.by or None, idempotency_key=args.key or None))
        elif c == "list":
            out = {"leases": svc.list(args.lholder or None, args.prefix or None)}
        elif c == "changes":
            out = svc.changes(args.cursor, args.limit)
        elif c == "allocate":
            out = svc.allocate(args.kind, args.key or None, args.floor)
        elif c == "gc":
            out = svc.gc(args.days, args.all, args.stale_minutes)
        elif c == "abandon-completed":
            out = svc.abandon_completed(args.target, args.by, args.note or None, args.key or None)
        elif c == "purge":
            prefixes = [p.strip() for p in args.prefix.split(",") if p.strip()]
            if not prefixes:
                raise ClientError("purge: укажите --prefix a,b")
            loose = [p for p in prefixes if not p.endswith("-")]
            if loose and not args.yes and not args.dry_run:
                raise ClientError(f"purge: префикс без разделителя '-' ({', '.join(loose)}) зацепит соседние проекты; подтвердите --yes")
            out = svc.store.purge_projects(prefixes, args.dry_run)
        else:
            from .service import check_emit, with_marks
            payload = with_marks({"summary": args.summary,
                                  "resources": [r.strip() for r in args.resources.split(",") if r.strip()]},
                                 args.tool, args.influenced)
            check_emit(args.kind, args.target or None, payload)   # remark публикуется только `sdd remark`:
            out = svc.emit(args.kind, args.target or None, payload, args.key or None)   # payload не собрать здесь
    except SchemaError as exc:
        print(dumps({"error": redact_dsn(exc), "mode": "schema_mismatch", "hint": schema_hint(exc)}))
        return 2
    except (ClientError, ValueError) as exc:
        print(dumps({"error": redact_dsn(exc), "mode": "client_error"}))
        return 2
    except Exception as exc:
        print(dumps(_unavailable(exc)))
        return 2
    print(dumps(out))
    return 2 if isinstance(out, dict) and out.get("ok") is False else 0


def stop_verdict(svc, lid: str, out: dict) -> tuple[dict, bool]:
    """Чем закончилась лиза: штатным освобождением или потерей.

    Один вызов читателя на ОСТАНОВКУ — не на круг продления: в таблице лиз строки нет НИ при
    `release`, НИ при истечении, поэтому `renew` в обоих случаях отвечает `lost`, и различает их только
    событие `released` по этому `lease_id`.

    «Своим holder'ом» = `from_holder or released_by`, и обе половины нужны:
    * `from_holder` кладётся ТОЛЬКО при `force` — так интегратор закрывает лизу агента пост-merge,
      эмитентом события стоит `ci/…`, а владельцем остаётся агент; сверка по эмитенту объявила бы этот
      законный случай сменой holder'а, то есть вернула бы ту же ложную тревогу под другим именем;
    * при обычном самоосвобождении `from_holder` в payload нет вовсе, и владелец — именно эмитент,
      поэтому реализация «только по `from_holder`» сломала бы обычный путь.
    """
    ask = getattr(svc, "release_fact", None)          # старый двойник службы без читателя — не отказ
    try:
        fact = ask(lid) if callable(ask) else None
    except Exception:
        # Недоступная координация не вправе съедать САМУ строку остановки: без неё наружу шла бы только
        # советная ошибка `cli.run`, а строк `keepalive: stopped` не было бы вовсе. Строка не должна зависеть от
        # обращения к событиям, и fail-open сохраняет эту гарантию: вердикт неизвестен, поэтому печатается
        # обычная строка с `lost`, а не выдумывается `released`.
        return {"lease_id": lid, "keepalive": "stopped", **out}, False
    owner = (fact or {}).get("from_holder") or (fact or {}).get("released_by")
    if fact and owner and owner == getattr(svc, "holder", None):
        # Снявший назван в строке: вердикт `released` покрывает ТРИ случая —
        # своё освобождение, закрытие интегратором пост-merge и принудительное снятие чужими руками
        # (`release --force --by <человек>`). В payload они неотличимы: у обоих принудительных
        # `outcome` = `handed_off`, а `from_holder` — holder самой лизы, поэтому правило «считать штатными
        # только завершающие outcome» объявило бы закрытие интегратором тревогой, а это штатный исход.
        # Вердикт остаётся, а строка называет освободителя: читатель видит, что лизу отпустил не он,
        # и может переклеймить.
        line = {"lease_id": lid, "keepalive": "stopped", "reason": "released",
                "outcome": fact.get("outcome"), "released_by": fact.get("released_by"),
                "from_holder": fact.get("from_holder"), "ok": False}
        return line, True
    return {"lease_id": lid, "keepalive": "stopped", **out}, False


def _connection_failure(exc: BaseException) -> bool:
    """Сбой соединения на круге продления — исчерпание мест, обрыв, тайм-аут: лиза продлится на следующем круге."""
    if isinstance(exc, (ConnectionError, TimeoutError)):
        return True
    try:
        import psycopg
        return isinstance(exc, (psycopg.OperationalError, psycopg.InterfaceError))
    except ImportError:
        return False


def keepalive(svc, lease_ids: list[str], ttl: int | None, interval: int, rounds: int, factory=None,
              windows: list[int] | None = None) -> int:
    """Фоновое продление lease'ов каждые interval с (по умолчанию ttl/3) до Ctrl-C, `lost` или rounds раундов.

    Строка остановки печатается ПОСЛЕ того, как вердикт известен: печатать «lost» в круге и уточнять
    потом значило бы оставить в выводе обе причины, а читателю лога — выбирать между ними.

    `factory` — соединение на круг: круг открывает сервис фабрикой, продлевает живые лизы и закрывает его до сна;
    вердикты остановки — одно короткое соединение после цикла. Окна лиз тогда приходят числами (`windows`): спросить их
    у закрытого сервиса значило бы молча открыть соединение на весь прогон. Сбой соединения на круге (в том числе
    исчерпание мест) — строка `отложено` на лизу и попытка на следующем круге; выход — только на `lost`/`unknown`.
    """
    from .service import default_ttl
    # Окно каждой лизы спрашивается у ОБЩЕГО ответчика, и интервал считается от ТОГО ЖЕ окна.
    # Продление и интервал идут от окна самой лизы, а не от `default_ttl()`: иначе на лизе `claim --ttl 3600`
    # окно схлопнулось бы до 900 с, а интервал вышел бы 300 с вместо 1200 — две величины об одной лизе
    # разошлись бы втрое. Явный `ttl` главнее и для интервала: он может укорачивать намеренно.
    # Шаг по САМОЙ КОРОТКОЙ из лиз — иначе длинная лиза задавала бы интервал, в который короткая успевала бы истечь.
    if windows is None:
        windows = [ttl or svc.lease_window(lid) for lid in lease_ids]
    if not interval:   # при окне < 15 с интервал всё равно короче окна
        interval = max(1, (min(windows) if windows else default_ttl()) // 3)
    alive = list(lease_ids)
    stopped: list[tuple[str, dict]] = []
    n = 0

    def report() -> bool:
        """Печать строк остановки и ответ «все остановки штатные» — один вызов читателя на лизу."""
        graceful = True
        verdicts, opened = svc, None
        if factory is not None and stopped:
            try:
                opened = verdicts = factory()
            except Exception:
                verdicts = None                       # нет соединения: вердикт неизвестен, строка обычная, с `lost`
        try:
            for lid, out in stopped:
                line, ok = stop_verdict(verdicts, lid, out)
                print(dumps(line), flush=True)
                graceful = graceful and ok
        finally:
            if opened is not None:
                _close(opened)
        return graceful

    def renew_round(round_svc, done: list | None = None) -> None:
        for lid in list(alive):
            out = round_svc.renew(lid, ttl)
            if done is not None:
                done.append(lid)
            if not out.get("ok"):
                stopped.append((lid, out))            # вердикт — после цикла: событий в круге не спрашиваем
                alive.remove(lid)
            else:
                print(dumps({"lease_id": lid, "renewed_until": out.get("expires_at")}), flush=True)

    try:
        while alive and (rounds <= 0 or n < rounds):
            if factory is None:
                renew_round(svc)
            else:
                round_svc, done = None, []
                try:
                    round_svc = factory()
                    renew_round(round_svc, done)
                except Exception as exc:
                    if not _connection_failure(exc):
                        raise
                    for lid in alive:
                        if lid not in done:
                            print(dumps({"lease_id": lid, "renew": "отложено", "reason": redact_dsn(exc)}), flush=True)
                finally:
                    if round_svc is not None:
                        _close(round_svc)
            n += 1
            if alive and (rounds <= 0 or n < rounds):
                time.sleep(interval)
    except KeyboardInterrupt:
        graceful = report()
        print(dumps({"keepalive": "interrupted", "alive": alive}))
        return 3 if alive else (0 if graceful else 2)
    graceful = report()
    return 0 if (alive or graceful) else 2


# --- heartbeat: живые лизы task:/spec: holder'а продлеваются, пока идёт долгая команда

HEARTBEAT_MAX_S = 14400
HEARTBEAT_CEIL_S = 7 * 24 * 3600      # явный --max-s больше недели — опечатка, а не план
MIN_INTERVAL_S = 1.0                  # реже нельзя: иначе холостой цикл renew; тесты подменяют
STOP_JOIN_S = 3.0                     # зависший renew не держит выход команды на интервал
HEARTBEAT_ACTIVE_ENV = "SDD_HEARTBEAT_ACTIVE"   # у дочерних: второй heartbeat на те же лизы не запускается
RUN_EXAMPLE = "sdd coord run -- python -m sddcp test e2e"


def _s(value: float) -> str:
    return f"{value:g}"


def _warn(err, text: str) -> None:
    print(f"[warn] {text}", file=err, flush=True)


def _close(svc) -> None:
    close = getattr(getattr(svc, "store", None), "close", None)
    if callable(close):
        try:
            close()
        except Exception:
            pass


def _announce(sdd, dsn: str | None) -> None:
    """Сообщить в stderr, к какому контуру подключается команда.
    Явный `--dsn` определяет подключение даже при неполной конфигурации в окружении."""
    import sys
    if not dsn:
        sdd.announce_contour()
        return
    contour = sdd.coord_contour(dsn)
    if contour:
        print(f"[contour] координация: {contour}", file=sys.stderr)


def _heartbeat_svc(dsn: str | None, holder: str | None, project: str | None, check: bool = True):
    """Свой сервис heartbeat — отдельное соединение, не общее с командой (conformance идёт в том же процессе).
    `check=False` — соединение круга: DSN, holder и проект уже известны, схема проверена при выборе лиз."""
    from .service import CoordService
    if not check:
        from .store import PostgresStore
        return CoordService(PostgresStore(dsn), project, holder)
    return CoordService.from_env(dsn, holder, project)


def coord_configured(dsn: str | None = None) -> bool:
    """Задан ли контур — без подключения и без печати: предикат над `common.coord_dsn()`.

    На вопрос «задан ли контур» отвечает единственный ответчик — `common.coord_dsn()`; своего разбора
    здесь нет нарочно: копия разбора (регексп переменных окружения, нераскрытая `${VAR}` как «не задано»)
    развела бы ответы при первой правке одного из двух: на один вопрос должен отвечать один.

    Молчание — свойство ответчика, а не повод для копии: он говорит вслух только по просьбе
    вызывающего (`warn=True`), а двум вызовам этого предиката
    координация необязательна, поэтому они спрашивают молча."""
    from ..core import common as sdd
    return bool(dsn or sdd.coord_dsn())


def _seconds(raw, source: str) -> float:
    """Конечное число секунд больше 0, иначе ValueError: `nan` и `inf` прошли бы проверку `<= 0` и уронили бы
    старт после запуска команды."""
    import math
    try:
        value = float(str(raw).strip())
    except ValueError:
        value = math.nan
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{source}=«{raw}»: нужно конечное число секунд больше 0")
    return value


def heartbeat_max_s(explicit: float | None, err) -> float:
    """Жёсткий максимум heartbeat: `--max-s` — как есть, но не больше недели; иначе 14400 с, которые `SDD_HEARTBEAT_MAX_S`
    (без неё — `[coord] heartbeat_max_s`) только уменьшают: больше 14400 — обрезка строкой [warn]. Не конечное число или
    ≤ 0 — ValueError."""
    import os

    from ..core import common as sdd
    if explicit is not None:
        value = _seconds(explicit, "--max-s")
        if value > HEARTBEAT_CEIL_S:
            raise ValueError(f"--max-s {_s(value)}: больше {HEARTBEAT_CEIL_S} с (неделя) — опечатка?")
        return value
    env = os.environ.get("SDD_HEARTBEAT_MAX_S")
    source, raw = (("SDD_HEARTBEAT_MAX_S", env) if env not in (None, "")
                   else ("[coord] heartbeat_max_s", sdd.config().get("coord", {}).get("heartbeat_max_s")))
    if raw in (None, ""):
        return HEARTBEAT_MAX_S
    value = _seconds(raw, source)
    if value > HEARTBEAT_MAX_S:
        _warn(err, f"heartbeat: {source}={raw} больше {HEARTBEAT_MAX_S} с — максимум {HEARTBEAT_MAX_S} с "
                   f"(поднять — только --max-s)")
        return HEARTBEAT_MAX_S
    return value


def _remaining_s(lease: dict, now: float) -> float:
    import datetime as dt
    try:
        return dt.datetime.fromisoformat(str(lease.get("expires_at"))).timestamp() - now
    except (TypeError, ValueError):
        return 0.0


def _leases_of_other_holders(svc, now: float | None = None) -> list[tuple[str, str]]:
    """Живые `task:`/`spec:` лизы ЧУЖИХ holder'ов — `(holder, target)`; ошибка чтения молчит и даёт пустой список.

    Нужна одному вызывающему: когда у heartbeat нет своих лиз, «продлевать нечего» может значить и «работы нет»,
    и «идентичность разошлась». Отличить их можно только посмотрев, держит ли
    кто-то другой живые лизы. Отдельного соединения не заводит: `svc.list()` без holder'а уже возвращает всех —
    на этом же основан разбор `--lease` ниже.
    """
    now = time.time() if now is None else now
    try:
        rows = svc.list()
    except Exception:
        return []
    return [(str(x.get("holder") or "?"), str(x["target"])) for x in rows
            if str(x.get("target", "")).startswith(CODE_TARGET_PREFIXES)
            and x.get("holder") not in (None, svc.holder) and _remaining_s(x, now) > 0]


def select_heartbeat_leases(svc, lease_ids=(), ttl: float | None = None, now: float | None = None) -> list[dict]:
    """Лизы heartbeat. Без `--lease` — живые `task:`/`spec:` текущего holder'а (`svc.list(holder)`). С `--lease` — только
    названные: чужая живая лиза или `resource:`/`slug:` — ClientError; той, что нет среди живых (истекла до старта или не было),
    heartbeat не отказывает — первый renew ответит `lost`, и лиза снимется строкой [warn] с lost_hint.
    TTL каждой — ОКНО самой лизы у общего ответчика (`svc.lease_window`):
    `store.renew` ставит `now + ttl`, поэтому один TTL на все укоротил бы лизу `claim --ttl 3600`; `ttl` — явное
    переопределение для всех. Профиль класса плюс остаток срока не годится: убывает вместе с остатком."""
    now = time.time() if now is None else now
    if lease_ids:
        live = {x["lease_id"]: x for x in svc.list()}          # все holder'ы: чужую живую отличить от истёкшей своей
        bad = [lid for lid in lease_ids if lid in live and (live[lid].get("holder") not in (None, svc.holder)
                                                               or not str(live[lid]["target"]).startswith(CODE_TARGET_PREFIXES))]
        if bad:
            raise ClientError(f"--lease {', '.join(bad)}: чужая лиза или resource:/slug: — heartbeat их не продлевает")
        chosen = [live.get(lid) or {"lease_id": lid, "target": "нет среди живых", "expires_at": None}
                  for lid in dict.fromkeys(lease_ids)]
    else:
        own = [x for x in svc.list(holder=svc.holder) if x.get("holder") in (None, svc.holder)]
        chosen = [x for x in own if str(x["target"]).startswith(CODE_TARGET_PREFIXES) and _remaining_s(x, now) > 0]
    out = []
    for lease in chosen:
        # Окно — у общего ответчика, по УЖЕ прочитанной строке: лишнего SELECT отбор не делает.
        # Профиль КЛАССА плюс остаток срока убывал бы вместе с остатком, и на лизе
        # `claim --ttl 3600` при профиле 900 продление-пустышка схлопывало бы срок до 900.
        lease_ttl = ttl if ttl else svc.lease_window(lease=lease)
        out.append({"lease_id": lease["lease_id"], "target": lease["target"], "ttl": lease_ttl})
    return out


class Heartbeat:
    """Фоновый поток продления: `renew` каждой лизы её TTL сразу и затем каждые `interval` с — до
    `stop()`, истечения `max_s` от старта или пустого списка. `lost` снимает лизу одной строкой [warn] с `lost_hint`,
    остальные продлеваются; исключение `renew` — одна строка [warn] на серию сбоев, поток пробует дальше до максимума.
    Строки — только в stderr: stdout команды не трогается."""

    def __init__(self, svc, leases: list[dict], max_s: float, interval: float, err=None, clock=time.monotonic,
                 factory=None):
        """`factory` — соединение на круг: каждый круг открывает сервис фабрикой и закрывает его до сна, между
        кругами соединения нет. Без фабрики все круги идут через `svc`."""
        import threading
        self.svc, self.leases, self.max_s, self.interval = svc, list(leases), max_s, interval
        self.err, self.clock, self.factory = err, clock, factory
        self.renewed, self.reason, self.started = 0, None, None
        self._stop, self._lock = threading.Event(), threading.Lock()
        self._thread, self._failing = None, False
        self._round_svc = None                       # сервис текущего круга: его соединение отменяет _send_cancel

    def _stream(self):
        import sys
        return self.err or sys.stderr

    def start(self) -> Heartbeat:
        import datetime as dt
        import threading
        self.started = self.clock()
        until = (dt.datetime.now() + dt.timedelta(seconds=self.max_s)).strftime("%H:%M:%S")
        names = ", ".join(f"{x['target']}={_s(x['ttl'])} с" for x in self.leases)
        print(f"heartbeat: {len(self.leases)} лиз ({names}), renew каждые {_s(self.interval)} с, максимум до {until}",
              file=self._stream(), flush=True)
        self._thread = threading.Thread(target=self._loop, name="sdd-heartbeat", daemon=True)
        self._thread.start()
        return self

    def _finish(self, reason: str) -> bool:
        with self._lock:
            if self.reason is None:
                self.reason = reason
                return True
            return False

    def _loop(self) -> None:
        try:
            while not self._stop.is_set():
                if self.clock() - self.started >= self.max_s:
                    if self._finish("истёк максимум"):
                        _warn(self._stream(), f"heartbeat: истёк максимум {_s(self.max_s)} с — лизы больше не продлеваются")
                    return
                self._round()
                if not self.leases:
                    self._finish("лиз не осталось")
                    return
                left = self.max_s - (self.clock() - self.started)
                if self._stop.wait(max(0.0, min(self.interval, left))):
                    return
        finally:
            if getattr(self, "_close_on_exit", False):   # stop() не дождался renew: соединение закрывает поток, который им пользовался
                _close(self.svc)

    def _renew_failed(self, exc: Exception) -> None:
        if not self._failing:
            _warn(self._stream(), f"heartbeat: renew не удался ({redact_dsn(exc)}) — пробую дальше до максимума")
        self._failing = True

    def _round(self) -> None:
        if self.factory is None:
            self._renew_all(self.svc)
            return
        try:                                         # открытие — в той же охраняемой области, что renew
            svc = self.factory()
        except Exception as exc:                     # исчерпание и недоступность — та же строка [warn], следующий круг
            self._renew_failed(exc)
            return
        with self._lock:
            self._round_svc = svc
        try:
            self._renew_all(svc)
        finally:
            with self._lock:
                self._round_svc = None
            _close(svc)

    def _renew_all(self, svc) -> None:
        for lease in list(self.leases):
            if self._stop.is_set():
                return
            try:
                out = svc.renew(lease["lease_id"], lease["ttl"])
            except Exception as exc:
                self._renew_failed(exc)
                continue
            self._failing = False
            if isinstance(out, dict) and out.get("ok"):
                self.renewed += 1
                continue
            self.leases.remove(lease)
            reason = out.get("reason") if isinstance(out, dict) else out
            hint = (lost_hint(lease["lease_id"], out).get("hint") or out.get("hint")) if isinstance(out, dict) else None
            _warn(self._stream(), f"heartbeat: лиза {lease['lease_id']} ({lease['target']}) — {reason}, больше не "
                                  f"продлевается" + (f". {hint}" if hint else ""))

    def _send_cancel(self) -> None:
        """Отмена renew в полёте — в своём daemon-потоке, основной её не ждёт: `cancel_safe` ждёт ответа сервера до `timeout`
        (в psycopg 3.3 по умолчанию 30 с), и через «чёрную дыру» выход висел бы на ней целиком."""
        if self.factory is not None:
            with self._lock:
                target = self._round_svc               # соединение круга, если круг идёт; иначе отменять нечего
        else:
            target = self.svc
        conn = getattr(getattr(target, "store", None), "conn", None)
        try:
            if callable(getattr(conn, "cancel_safe", None)):
                conn.cancel_safe(timeout=STOP_JOIN_S)
            elif callable(getattr(conn, "cancel", None)):
                conn.cancel()
        except Exception:
            pass

    def stop(self, reason: str = "команда завершилась") -> None:
        """Остановка: renew в полёте дожидаемся не дольше STOP_JOIN_S — после возврата новых renew нет. Зависший renew (сеть
        молча пропала) выход не держит: отмена запроса уходит в отдельном daemon-потоке и не ждётся, основной
        поток ждёт выхода heartbeat ещё не дольше STOP_JOIN_S — всего до 2×STOP_JOIN_S; соединение закрывает сам поток на
        выходе — `close` из основного потока на соединении, занятом renew, — неопределённое поведение libpq."""
        import threading
        self._finish(reason)
        self._stop.set()
        hung = False
        if self._thread is not None:
            self._thread.join(timeout=STOP_JOIN_S)
            hung = self._thread.is_alive()
        if hung:
            self._close_on_exit = True
            threading.Thread(target=self._send_cancel, name="sdd-heartbeat-cancel", daemon=True).start()
            self._thread.join(timeout=STOP_JOIN_S)   # после отмены поток выходит из renew и закрывает соединение сам
            if not self._thread.is_alive():
                _close(self.svc)                     # поток уже вышел: повторный close безопасен
            _warn(self._stream(), f"heartbeat: renew не завершился за {_s(STOP_JOIN_S)} с — отмена запроса отправлена, "
                                  f"соединение закроет поток на выходе; выход без ожидания отмены")
        else:
            _close(self.svc)
        print(f"heartbeat: renew {self.renewed} раз, остановлен: {self.reason}", file=self._stream(), flush=True)


def prepare_heartbeat(mode: str, *, dsn: str | None = None, holder: str | None = None, project: str | None = None,
                      ttl: float | None = None, interval: float | None = None, lease_ids=(), max_s: float | None = None,
                      err=None) -> Heartbeat | None:
    """Heartbeat до запуска команды; `mode` — "run" (`sdd coord run`) или "test" (`sdd test`). None — продления не будет:
    heartbeat уже идёт у внешней команды (SDD_HEARTBEAT_ACTIVE) — у run строка [info], у test ни строки; контур не настроен —
    у run [warn], у test ни строки; настроен, но недоступен — [warn]; живых лиз нет — [info].
    Отказы — ValueError (ClientError): чужая живая или resource:/slug: `--lease`; `--interval` не конечный, реже
    MIN_INTERVAL_S или больше половины min(ttl); TTL короче двух MIN_INTERVAL_S; максимум не конечный, ≤ 0, явный больше
    недели или короче интервала. Режим test превращает отказ в [warn] (run_under_heartbeat)."""
    import os
    import sys
    err = err or sys.stderr
    if os.environ.get(HEARTBEAT_ACTIVE_ENV):
        if mode == "run":
            print(f"[info] heartbeat: уже идёт у внешней команды ({HEARTBEAT_ACTIVE_ENV}) — второй не запускается",
                  file=err, flush=True)
        return None
    if not coord_configured(dsn):
        if mode == "run":
            _warn(err, "heartbeat: координация не настроена — команда без продления")
        return None
    if interval is not None:
        if _seconds(interval, "--interval") < MIN_INTERVAL_S:
            raise ValueError(f"--interval {_s(interval)}: меньше {_s(MIN_INTERVAL_S)} с — холостой цикл renew")
    limit = heartbeat_max_s(max_s, err)          # до подключения: отказ по вводу не ждёт connect_timeout
    try:
        svc = _heartbeat_svc(dsn, holder, project)
    except Exception as exc:
        _warn(err, f"heartbeat: координация недоступна ({redact_dsn(exc)}) — команда без продления")
        return None
    try:
        leases = select_heartbeat_leases(svc, lease_ids, ttl)
        if not leases:
            # «Своих лиз нет» — два разных случая: работы нет и идентичность разошлась. Второй оставил бы
            # прогон без продления НИЧЕГО, пока лиза истекает. Спрашиваем чужие живые лизы до закрытия
            # соединения и говорим вслух.
            foreign = _leases_of_other_holders(svc)
            _close(svc)
            print(f"[info] heartbeat: живых лиз task:/spec: у {svc.holder} нет — команда без продления", file=err, flush=True)
            if foreign:
                who = ", ".join(sorted({h for h, _ in foreign}))
                _warn(err, f"heartbeat: под именем {svc.holder} продлевать нечего, но живых лиз task:/spec: у других "
                           f"holder'ов — {len(foreign)} ({who}). Если это ваша работа из другого дерева, идентичность "
                           f"разошлась: задайте SDD_AGENT или сверьте файл имени агента")
            return None
        min_ttl = min(x["ttl"] for x in leases)
        if min_ttl < 2 * MIN_INTERVAL_S:
            raise ValueError(f"TTL {_s(min_ttl)} с короче {_s(2 * MIN_INTERVAL_S)} с — продлевать нельзя")
        step = interval if interval is not None else max(MIN_INTERVAL_S, min_ttl / 3)
        if step > min_ttl / 2:                   # период = интервал + раунд: при интервале ≈ TTL лиза теряется
            raise ValueError(f"интервал {_s(step)} с больше половины TTL {_s(min_ttl)} с — лиза истечёт между renew")
        if limit < step:
            raise ValueError(f"максимум {_s(limit)} с короче интервала {_s(step)} с — продлевать нечего")
    except ValueError:
        _close(svc)
        raise
    except Exception as exc:
        _close(svc)
        _warn(err, f"heartbeat: координация недоступна ({redact_dsn(exc)}) — команда без продления")
        return None
    # Соединение выбора лиз закрывается здесь: на время команды heartbeat держит соединение только на круг продления.
    round_dsn = getattr(getattr(svc, "store", None), "dsn", None) or dsn
    round_holder, round_project = getattr(svc, "holder", holder), getattr(svc, "project", project)
    _close(svc)
    return Heartbeat(None, leases, limit, step, err,
                     factory=lambda: _heartbeat_svc(round_dsn, round_holder, round_project, False))


def _start(hb: Heartbeat | None, err) -> Heartbeat | None:
    """Старт потока; сбой старта — [warn] и дальше без продления: команда к этому моменту уже может идти."""
    if hb is None:
        return None
    try:
        return hb.start()
    except Exception as exc:
        _close(hb.svc)
        _warn(err, f"heartbeat: не запущен ({redact_dsn(exc)}) — команда без продления")
        return None


def run_under_heartbeat(fn, mode: str = "test", err=None, **kwargs) -> int:
    """`fn()` под heartbeat. В режиме test отказ подготовки не блокирует прогон — [warn] и прогон без
    продления, rc `fn`; в режиме run — [ERROR] и rc 2 до `fn`. Пока идёт `fn`, в окружении процесса стоит
    SDD_HEARTBEAT_ACTIVE: дочерние `sdd coord run` и `sdd test` второй heartbeat не запускают."""
    import os
    import sys
    stream = err or sys.stderr
    try:
        hb = prepare_heartbeat(mode, err=err, **kwargs)
    except ValueError as exc:
        if mode != "test":
            print(f"[ERROR] heartbeat: {redact_dsn(exc)}", file=stream)
            return 2
        _warn(stream, f"heartbeat: не запущен ({redact_dsn(exc)}) — прогон без продления")
        hb = None
    hb = _start(hb, stream)
    if hb:
        os.environ[HEARTBEAT_ACTIVE_ENV] = "1"
    try:
        return fn()
    finally:
        if hb:
            os.environ.pop(HEARTBEAT_ACTIVE_ENV, None)
            hb.stop()


def run_command(args, err=None) -> int:
    """`sdd coord run [...] -- <cmd…>`: `cmd` дочерним процессом с тем же окружением под heartbeat; rc — rc `cmd`.
    Без «--» — rc 2 с примером; отказ подготовки — rc 2 до запуска; `cmd` не запускается — rc 127, heartbeat не стартует.
    Дочерней при heartbeat — SDD_HEARTBEAT_ACTIVE=1 (вложенный `coord run`/`sdd test` не дублирует продление)."""
    import os
    import signal
    import subprocess
    import sys
    err = err or sys.stderr
    cmd = list(getattr(args, "command", None) or [])
    if len(cmd) < 2 or cmd[0] != "--":
        print(f"[ERROR] sdd coord run: команда — после «--», например: {RUN_EXAMPLE}", file=err)
        return 2
    cmd = cmd[1:]
    try:
        hb = prepare_heartbeat("run", dsn=getattr(args, "dsn", None), holder=getattr(args, "holder", None),
                               project=getattr(args, "project", None), ttl=args.ttl or None, interval=args.interval or None,
                               lease_ids=tuple(args.lease or ()), max_s=args.max_s, err=err)
    except ValueError as exc:
        print(f"[ERROR] heartbeat: {redact_dsn(exc)}", file=err)
        return 2
    env = dict(os.environ, **{HEARTBEAT_ACTIVE_ENV: "1"}) if hb else None
    try:
        proc = subprocess.Popen(cmd, env=env)
    except OSError as exc:
        if hb:
            _close(hb.svc)
        print(f"[ERROR] sdd coord run: команда не запущена — {exc}", file=err)
        return 127
    hb = _start(hb, err)
    forwarded = False
    try:
        while True:
            try:
                return proc.wait()
            except KeyboardInterrupt:
                if os.name != "nt" and not forwarded:   # в терминале SIGINT уже у группы; без терминала — передаём сами
                    proc.send_signal(signal.SIGINT)
                    forwarded = True
    finally:
        if hb:
            hb.stop()


def register(sub) -> None:
    p = sub.add_parser("coord", help="координация: ready | claim | renew | release | keepalive | run | list | changes | allocate | emit | status | init | gc | purge | abandon-completed")
    p.add_argument("--dsn"); p.add_argument("--holder"); p.add_argument("--project")
    s = p.add_subparsers(dest="coord_cmd", required=True)
    i = s.add_parser("init", help="применить схему БД (единственная команда с DDL; обязательна после обновления пакета)")
    i.add_argument("--wait", type=float, default=0.0, metavar="СЕКУНД",
                   help="повторять, пока база не ответит, но не дольше этого срока (первый день: "
                        "`docker compose up -d` возвращает управление раньше, чем Postgres принимает "
                        "соединения). Без флага — одна попытка")
    x = s.add_parser("run", help="команда под heartbeat: renew живых лиз task:/spec: holder'а, пока она идёт (максимум 4 ч): "
                                 "sdd coord run -- <cmd>")
    x.add_argument("--ttl", type=int, default=0, help="TTL renew для всех лиз (по умолчанию у каждой свой)")
    x.add_argument("--interval", type=float, default=0, help="секунд между renew (по умолчанию min(ttl)/3)")
    x.add_argument("--lease", action="append", default=[], help="продлевать только эту лизу (можно повторить)")
    x.add_argument("--max-s", dest="max_s", type=float, default=None,
                   help="жёсткий максимум, с (по умолчанию 14400; SDD_HEARTBEAT_MAX_S и [coord] heartbeat_max_s только уменьшают)")
    x.add_argument("command", nargs=argparse.REMAINDER, help="-- <команда и её аргументы>")
    x = s.add_parser("keepalive", help="продлевать lease'ы каждые ttl/3 до Ctrl-C или lost (для длинных задач)")
    x.add_argument("lease_ids", nargs="+"); x.add_argument("--ttl", type=int, default=0)
    x.add_argument("--interval", type=int, default=0, help="секунд между renew (по умолчанию ttl/3)")
    x.add_argument("--rounds", type=int, default=0, help="число раундов (0 — бесконечно)")
    x = s.add_parser("purge", help="удалить данные проектов по префиксу имени (e2e-, conformance-, ci-local-)")
    x.add_argument("--prefix", required=True); x.add_argument("--dry-run", action="store_true")
    x.add_argument("--yes", action="store_true", help="префикс без завершающего '-'")
    x = s.add_parser("gc", help="janitor: реап просроченных лиз, события старше N дней (события целей с записью "
                                "или лизой и открытых замечаний хранятся), ключи, заявки очереди, брошенные "
                                "умершим воркером; записи завершённого по возрасту не снимаются")
    x.add_argument("--days", type=int, default=None,
                   help="горизонт событий в сутках; без ключа — [coord] events_retention_days, иначе 30")
    x.add_argument("--all", action="store_true", help="все проекты")
    x.add_argument("--stale-minutes", dest="stale_minutes", type=int, default=60,
                   help="заявка в tested без движения дольше этого срока считается брошенной и возвращается "
                        "в enqueued на повторный прогон (attempts +1)")
    s.add_parser("status")
    x = s.add_parser("abandon-completed", help="снять запись completed цели от имени человека (нужен --by): по "
                                               "возрасту записи завершённого не снимаются")
    x.add_argument("target"); x.add_argument("--by", default="", help="имя человека, принимающего решение")
    x.add_argument("--note", default=""); x.add_argument("--key", default="")
    x = s.add_parser("ready"); x.add_argument("--class", dest="cls", default=""); x.add_argument("--spec", default=""); x.add_argument("--explain-limit", dest="explain_limit", type=int, default=50)
    x.add_argument("--limit", type=int, default=10)
    x.add_argument("--footprint", default="", choices=["", "dependents", "direct", "none"])
    x.add_argument("--no-explain", action="store_true", help="не возвращать excluded[]")
    x = s.add_parser("claim"); x.add_argument("target"); x.add_argument("--ttl", type=int, default=0)
    x.add_argument("--intent", default=""); x.add_argument("--key", default="")
    x.add_argument("--resources", default="", help="kind:name через запятую (иначе из файлов)")
    x = s.add_parser("renew"); x.add_argument("lease_id"); x.add_argument("--ttl", type=int, default=0); x.add_argument("--key", default="")
    x = s.add_parser("release"); x.add_argument("lease_id"); x.add_argument("--outcome", default="done"); x.add_argument("--key", default="")
    x.add_argument("--note", default="")
    x.add_argument("--force", action="store_true", help="снять чужой lease от имени человека (нужен --by)")
    x.add_argument("--by", default="", help="имя человека, принимающего решение о передаче")
    x = s.add_parser("list"); x.add_argument("--holder", dest="lholder", default=""); x.add_argument("--prefix", default="")
    x = s.add_parser("changes"); x.add_argument("--cursor", type=int, default=0); x.add_argument("--limit", type=int, default=200)
    x = s.add_parser("allocate"); x.add_argument("--kind", default="spec"); x.add_argument("--key", default="")
    x.add_argument("--floor", type=int, default=0, help="результат строго больше floor")
    x = s.add_parser("emit"); x.add_argument("kind"); x.add_argument("--target", default=""); x.add_argument("--key", default="")
    x.add_argument("--summary", default=""); x.add_argument("--resources", default="")
    # пометка вызова graph-инструмента: знаменатель метрики «польза графа»
    x.add_argument("--tool", default="", help="вызванный graph-инструмент: impact | why | trace")
    x.add_argument("--influenced", action="store_true", help="вызов повлиял на решение (только с --tool)")
    p.set_defaults(func=run)
