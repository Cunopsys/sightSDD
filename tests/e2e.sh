#!/usr/bin/env bash
# E2E (Windows Git Bash / Linux): копия репозитория → гейты → два holder'а → ready/claim/release →
# истечение lease во время работы → кросс-клоновый резерв slug → git-хуки → графовые тулы.
# Требует: docker compose up -d (Postgres + FalkorDB), python -m sddcp.
# Правило фикстур: фикстура e2e — то, что e2e создал сам. Демо-спеки feat-e2e-alpha /
# infra-e2e-beta, их задачи, ресурсы (cmp:e2e-root, cmp:e2e-leaf, env:e2e-host), owner и ветки создаёт make_demo_specs
# в копии; живой документ репозитория в ожидание не попадает — merge любой задачи любой живой спеки не меняет ни одного
# expect, и прогон краснеет от дефекта, а не от чужой работы над деревом.
# Живые спеки в копии остаются: их читают validate, gate_stale, граф и sync. SDD_E2E_MUTATE_MAIN=1 — мутация состояния
# main (все задачи всех живых спек копии отмечаются [x] до прогона): прогон обязан остаться зелёным — ожидания
# зависят только от демо-спек.
set -u
# Переменные пайплайна, которые описывают ЕГО git — ветку, коммиты, MR, номер, каталог, — сценарию чужие: его
# проекты — свои репозитории со своей `main`, а код sddcp читает эти переменные как правду о текущем репозитории
# (граф пишется только «с default-ветки», база диапазона берётся из MR). Унаследованные, они делали проект сценария
# веткой пайплайна: в пайплайне на ветке, отличной от default, ingest отказывал писать граф. Снятие — первые
# команды сценария: до них не исполняется ничего, и код продукта (им бывает уже страж контура) их не увидит.
# Снимается каждое имя CI_*, которое код sddcp называет строковым литералом; блок и всё, что после него, держит
# юнит-тест набора продукта (поставляется отдельно): в блоке — только `unset` имён, ниже имя из этого списка — только
# префиксом одной команды (`ИМЯ=… команда`), а не на весь сценарий. `CI` остаётся: это признак окружения, его
# судят сторож контура и выключатель утверждений времени.
# >>> снятие переменных пайплайна
unset CI_COMMIT_BEFORE_SHA CI_COMMIT_BRANCH CI_COMMIT_SHA CI_DEFAULT_BRANCH
unset CI_MERGE_REQUEST_DIFF_BASE_SHA CI_MERGE_REQUEST_TARGET_BRANCH_NAME CI_MERGE_REQUEST_TARGET_BRANCH_SHA
unset CI_PIPELINE_ID CI_PIPELINE_SOURCE CI_PROJECT_DIR
# <<< конец снятия переменных пайплайна
# Журнал шага: вывод заглушённых команд уходит сюда, а не в /dev/null, и печатается `expect`
# РОВНО при падении утверждения. Зелёный прогон от этого не шумит, красный — называет
# причину, а не следствие. Объявлен ПЕРВЫМ, до любого чтения: под `set -u` чтение необъявленного
# `$STEP_LOG` обрывает подоболочку `unbound variable`, и пропадает то, что она вычисляла, — имя
# держателя каталога прогона, страж живого соседа, отказ «заполнение копии не состоялось».
STEP_LOG="${TMPDIR:-/tmp}/sdd-e2e-step-$$.log"
: > "$STEP_LOG"
# Копия работает в РОДНОМ режиме своего sdd.toml (`[gates] mode`; копия несёт отслеживаемый sdd.toml дерева-источника): `mr` —
# запись гейта коммитом, `approvals` — файлом в approvals/. Сам сценарий режим на весь прогон не ставит:
# `approvals` надевает обёртка `in_approvals` (подоболочка) в шагах, чей предмет — сам `sdd approve` / каталог
# approvals/, а шаг «mr gates» ставит `mr` на себя (`export` в начале шага, `unset SDD_GATES_MODE` в конце — дальше
# режим снова из sdd.toml копии). Снаружи режим задаёт переменная окружения `SDD_GATES_MODE`;
# `mr` на дереве, собранном под `approvals`, — отказ до первого шага (`unsupported_mode`).
SRC="$(cd "$(dirname "$0")/.." && pwd)"
# Подписи шагов и ожидаемые причины отказов следуют за экраном, журнал — за проектом.
read -r E2E_PROJECT_LANG E2E_LANG < <(python -c 'import os
from sddcp.cli import command_languages
selection = command_languages([], os.getenv("SDD_LANG"))
import sys
sys.stdout.buffer.write(f"{selection.project} {selection.display}\n".encode("ascii"))' 2>>"$STEP_LOG") || { echo "  FAIL: sddcp language selection" >&2; exit 1; }
export SDD_LANG="$E2E_LANG"
e2e_term(){   # <переменная> <ru> <en> [язык]
  if [ "${4:-$E2E_LANG}" = en ]; then printf -v "$1" '%s' "$3"; else printf -v "$1" '%s' "$2"; fi
}
e2e_term E2E_SELF 'самоодобрение' self-approval
e2e_term E2E_OWNER 'совпадает с owner' 'matches document owner'
e2e_term E2E_PLACEHOLDERS 'незаполненные плейсхолдеры' 'unfilled placeholders'
e2e_term E2E_APPROVALS 'нет записи gate2 в approvals/' 'without a gate2 record in approvals/'
e2e_term E2E_SLUG 'уже зарезервирован' 'is reserved by'
e2e_term E2E_REF 'должен ссылаться на спеку' 'must reference a specification'
e2e_term E2E_TRAILER 'должен нести трейлер' 'requires a `Lease: <uuid>` trailer'
e2e_term E2E_DECISION 'decision опубликовано' 'Published decision event'
e2e_term E2E_ADR 'ADR неизменяем' 'ADRs are immutable'
e2e_term E2E_OPS 'статус done, но шаги side_effect_prod без одобрения' 'status done but side_effect_prod steps lack approval'
e2e_term E2E_WARNINGS 'Предупреждений:' Warnings:
e2e_term E2E_NO_STEP 'side_effect_prod без одобрения' 'side_effect_prod steps lack approval'
e2e_term E2E_SKIP 'пропущен (существует):' 'skipped existing file'
e2e_term E2E_REPLACED 'перезаписан:' replaced
e2e_term E2E_VIOLATIONS 'нарушений ' 'violations '
e2e_term E2E_TRAILERS 'агентские трейлеры Lease:/Session:' 'agent trailers Lease:/Session:'
e2e_term E2E_ONLY 'должен менять только строку status:' 'may change only the status: line'
e2e_term E2E_BASE 'не найдена в репозитории' 'missing from repository'
e2e_term E2E_REVERSE 'обратный диапазон' 'reversed range'
e2e_term E2E_GATE_OWNER 'совпадает с owner' 'matches owner'
e2e_term E2E_DRIFT 'изменён после гейт-коммита' 'changed after gate commit'
e2e_term E2E_INVALID 'корректного гейт-коммита нет' 'no valid gate commit'
e2e_term E2E_NO_DOD 'DoD не пройден' 'DoD failed'
e2e_term E2E_ACCEPTANCE 'приёмка не пройдена' 'acceptance failed'
e2e_term E2E_BYPASS 'обход:' bypass:
e2e_term E2E_NOOP 'проверка по git пропущена' 'Git check skipped'
e2e_term E2E_RELEASE 'нет события released(done)' 'No released(done) event'
e2e_term E2E_LEASE 'lease-трейлер не найден' 'Missing lease trailer'
e2e_term E2E_JLEASE 'lease-трейлер не найден' 'Missing lease trailer' "$E2E_PROJECT_LANG"
E2E_MISSING_REQ="REQ-999"
e2e_term E2E_REQ 'не найден в' "Cannot find $E2E_MISSING_REQ in"
e2e_term E2E_CLOSED 'уже закрыто' 'already closed'
e2e_term E2E_WHY 'требует --why' 'requires --why'
e2e_term E2E_CHANGED 'изменён' changed
e2e_term E2E_DUPRES 'дубль ресурса' 'duplicate resource'
e2e_term E2E_DUPFM 'дублирующийся ключ front matter' 'duplicate front matter key'
e2e_term E2E_INDEX 'устарел — индекс пересоберёт sdd-integrate' 'is stale — sdd-integrate will rebuild the index'
e2e_term E2E_STALE 'устарел' 'is stale'
e2e_term E2E_HAND 'правлен руками' 'edited by hand'
e2e_term E2E_GATE4 'gate4 не ставится' 'cannot grant gate4'
e2e_term E2E_GATE2 'изменён после одобрения (gate2)' 'changed after approval (gate2)'
e2e_term E2E_NO_RUN 'нет записи о прогоне' 'lacks a run record'
e2e_term E2E_RECORD 'gate2 записан' 'gate2 recorded'
e2e_term E2E_REAPPROVE 'потребуется пере-approve' 'reapproval required'
e2e_term E2E_MAIN 'документ в main изменился' 'document on main has since changed'
e2e_term E2E_UNCHECKED 'не отмечено' unchecked
e2e_term E2E_FAILED 'условие не выполнено' 'condition failed'
e2e_term E2E_JFAILED 'условие не выполнено' 'condition failed' "$E2E_PROJECT_LANG"
e2e_term E2E_EMPTY 'ни один пункт не разобран' 'no items parsed'
e2e_term E2E_CLASS 'у класса' 'class criteria'
e2e_term E2E_WILDCARD 'префикс с маской' 'Prefix contains a wildcard'
e2e_term E2E_MASK 'маску %/_' 'wildcard %/_'
e2e_term E2E_YES 'подтвердите --yes' 'Confirm with --yes'
e2e_term E2E_PASSED 'пройдено' passed
e2e_term E2E_INGEST 'авто-ingest не удался' 'auto-ingest failed'
e2e_term E2E_FALKOR 'FalkorDB недоступна' 'FalkorDB unavailable'
e2e_term E2E_COPY 'от другой копии' 'belongs to another checkout'
e2e_term E2E_WRITES 'запись графа в этой копии не включена' 'Graph writes are disabled in this checkout'
# Каталог копии уникален по запускающему: при общем умолчании на всю машину второй запуск сносил бы
# копию первого посреди прогона, и первый краснел бы, не имея ни одного сломанного шага. Общий путь
# остаётся доступен явным SDD_E2E_DIR. Метка RUNNING несёт PID и время: живого соседа
# прогон не трогает, а отказывается стартовать; свою метку снимает trap cleanup.
E2E_WHO=$(python -c "
import os, pathlib, re
s = pathlib.Path('.sdd/session')
who = s.read_text(encoding='utf-8').strip() if s.exists() else ''
who = re.sub(r'[^A-Za-z0-9_-]+', '-', who.split('/')[-1])[:24].strip('-')
print(who or f'pid{os.getpid()}')" 2>>"$STEP_LOG" || echo "pid$$")
# Каталог ПРОГОНА (holder и pid — две оболочки одного агента тоже не сталкиваются); копия лежит в нём
# подкаталогом: рабочие копии шагов создаются как `../wt-*` относительно копии, и при общем родителе
# один прогон сносил бы worktree другого.
E2E_RUN_DIR="${SDD_E2E_DIR:-${TMPDIR:-/tmp}/sightsdd-e2e-${E2E_WHO}-$$}"
SCR="$E2E_RUN_DIR/repo"
case "${E2E_LANG:-ru}" in ru) echo "  копия: $SCR";; en) echo "  copy: $SCR";; esac
E2E_MARK="$E2E_RUN_DIR/.e2e-running"
if [ -f "$E2E_MARK" ]; then
  M_PID=$(cut -d' ' -f1 "$E2E_MARK" 2>>"$STEP_LOG"); M_AT=$(cut -d' ' -f2- "$E2E_MARK" 2>>"$STEP_LOG")
  if [ -n "$M_PID" ] && kill -0 "$M_PID" 2>>"$STEP_LOG" && [ "$M_PID" != "$$" ]; then
    case "${E2E_LANG:-ru}" in ru) echo "в каталоге $E2E_RUN_DIR идёт прогон $M_PID от $M_AT: задайте SDD_E2E_DIR";; en) echo "Run $M_PID started at $M_AT is active in $E2E_RUN_DIR. Set SDD_E2E_DIR";; esac >&2
    exit 2
  fi
  case "${E2E_LANG:-ru}" in ru) echo "  метка прогона $M_PID от $M_AT устарела (процесса нет) — каталог свободен";; en) echo "  Stale run marker for $M_PID from $M_AT (process gone) — directory available";; esac
fi
# Граница копии — то, что знает git. `ls-files -z` даёт
# ОТСЛЕЖИВАЕМЫЕ файлы РАБОЧЕГО дерева: незакоммиченная правка в прогон попадает, а игнорируемое — нет.
# `git archive HEAD` здесь был бы НЕВЕРЕН: он копирует HEAD, и правка разработчика молча не
# проверялась бы. Неотслеживаемый файл в копию не попадает (прогон увидит его после `git add`), а
# игнорируемое не попадает нарочно: среди него `.env` с секретами и файлы `.sdd/*` (личность, курсор,
# сессия, след отказов) — с ними копия унаследовала бы состояние разработчика, и прогон шёл бы в чужом.
rm -rf "$E2E_RUN_DIR" && mkdir -p "$SCR" && (cd "$SRC" && git ls-files -z | tar -cf - --null -T -) | (cd "$SCR" && tar -xf -)
printf '%s %s\n' "$$" "$(date '+%Y-%m-%d %H:%M:%S')" > "$E2E_MARK"
# Счёт отказов предусловий — файл, а не переменная: отказ случается и внутри захвата `X=$( … )`, где
# поставленная переменная до итога не доживает. Путь абсолютный (шаги меняют каталог), файл пустой с начала прогона.
E2E_REFUSALS="$(cd "$E2E_RUN_DIR" && pwd)/refusals.txt"
: > "$E2E_REFUSALS" || { case "${E2E_LANG:-ru}" in ru) echo "файл счёта отказов не создан: $E2E_REFUSALS";; en) echo "Could not create refusal count file: $E2E_REFUSALS";; esac >&2; exit 1; }
cd "$SCR" || { echo "cannot cd to $SCR"; exit 1; }
export SDD_PROJECT="e2e-$(python -c "import uuid;print(uuid.uuid4().hex[:8])")" PYTHONIOENCODING=utf-8

# Копия играет ПЕРЕНИМАЮЩЕГО, значит и заполнение заполняет она. Плейсхолдер `{{OWNER}}` в поставляемых
# домовых документах — инструкция человеку, а не дефект: пока он не заполнен, `sdd approve registry`
# законно отказывает («незаполненные плейсхолдеры»), и шаги про реестр падали бы у перенимающего по
# ВЕРНОЙ причине.
# Заполняются РОВНО документы, которые заполняет человек; шаблоны остаются с плейсхолдерами, потому что
# из них `sdd new` создаёт спеки и их заполнение сломало бы предмет других шагов.
for f in SDD/AGENTS.md SDD/specs/architecture.md SDD/specs/constitution.md SDD/specs/resources.md; do
  [ -f "$f" ] && sed -i "s/{{OWNER}}/e2e-install-owner/g" "$f"
done
E2E_LEFT=$(grep -rl "{{OWNER}}" SDD/AGENTS.md SDD/specs/architecture.md SDD/specs/constitution.md \
  SDD/specs/resources.md 2>>"$STEP_LOG" | wc -l)
[ "$E2E_LEFT" = 0 ] || { case "${E2E_LANG:-ru}" in ru) echo "заполнение копии не состоялось: файлов с {{OWNER}} осталось $E2E_LEFT";; en) echo "Could not fill in copy: $E2E_LEFT files still contain {{OWNER}}";; esac >&2; exit 1; }
# Прогон идёт в СТЕНД, а не в контур команды. Умолчание живёт здесь, а не в обёртке
# `sdd test e2e`: файл запускают и напрямую (`bash tests/e2e.sh`), а копия наследует `sdd.toml`
# проекта — у команды с общим сервером там серверный DSN, и coord init, лизы двух холдеров, gc и очистка по
# префиксу ушли бы в командную базу. SDD_E2E_DSN_DEFAULT=0 отключает умолчание (тогда работает предохранитель).
E2E_STAND_DSN="postgresql://sdd:sdd@127.0.0.1:5432/sdd_coord"
E2E_DSN_EXPLICIT=1
if [ -z "${SDD_COORD_DSN:-}" ]; then
  E2E_DSN_EXPLICIT=0
  if [ "${SDD_E2E_DSN_DEFAULT:-1}" = 1 ]; then
    export SDD_COORD_DSN="${SDD_COORD_DSN:-$E2E_STAND_DSN}"
    case "${E2E_LANG:-ru}" in ru) echo "  стенд: SDD_COORD_DSN не задан — 127.0.0.1:5432 по умолчанию тестов";; en) echo "  test environment: SDD_COORD_DSN unset, using test default 127.0.0.1:5432";; esac
  fi
fi
# Явность графа считается ДО подстановки умолчаний — тем же правилом, что и DSN (FALKOR_HOST/FALKOR_PORT из профиля
# оболочки — явное задание: вне списка стенда отказ велит снять их; прогон против сервера — только осознанно,
# SDD_E2E_ALLOW_SERVER=1, а в CI — отказ всегда)
if [ -n "${FALKOR_HOST:-}${FALKOR_PORT:-}" ]; then E2E_GRAPH_EXPLICIT=1; else E2E_GRAPH_EXPLICIT=0; fi
export FALKOR_HOST="${FALKOR_HOST:-127.0.0.1}" FALKOR_PORT="${FALKOR_PORT:-6379}"
# Предохранитель контуров — отдельный файл: точный список стендов E2E_STAND_HOSTS вместо
# шаблона по суффиксу имени (такой шаблон совпал бы и с живым контейнером сервера), в CI контур вне списка —
# отказ rc 2 даже при явном DSN.
. "$SRC/tests/e2e-guard.sh"
# Пароль принадлежит контуру: стенд без requirepass отвечает на AUTH ошибкой, поэтому пароль сервера из окружения
# сессии (.env) стендовому графу не передаётся
case " $E2E_GRAPH_HOSTS " in *" $E2E_GRAPH "*) unset FALKOR_PASSWORD;; esac
cleanup(){ python - "$SDD_PROJECT" <<'PY'
import sys
from sddcp.core import common as sdd
from sddcp.coord.store import open_store
# Остатки снимает ОДИН ответчик — домашний `purge_projects`, а не свой список таблиц: своя копия правила
# разошлась бы с домом и по составу таблиц, и по сравнению (шаблон `LIKE` с маской — механизм, который
# дом сознательно отвергает). Домашний сравнивает строкой (`left(col, n) = prefix`), запрещает маски
# `%`/`_` и берёт каждую таблицу проекта, включая `merge_requests`.
open_store(sdd.coord_dsn(), check=False).purge_projects([sys.argv[1]])
try:
    from falkordb import FalkorDB
    host, port, password = sdd.stand_graph_contour(); db = FalkorDB(host=host, port=port, password=password)
    for g in db.list_graphs():
        if g.startswith(sys.argv[1]):
            db.select_graph(g).delete()
except Exception as exc:
    print("graph cleanup:", exc)
PY
}
# Решение об удалении каталога — ОТДЕЛЬНАЯ названная функция по коду прогона, а не ветвь внутри
# ловушки: так решение можно проверить вызовом с любым кодом, не завершая настоящий прогон, — ловушка
# EXIT срабатывает только на его выходе.
# Красный прогон каталог ОСТАВЛЯЕТ: разбирать иначе нечем, и это часть правила, а не оговорка.
run_dir_keep(){ [ "${1:-0}" -ne 0 ]; }
e2e_exit(){
  e2e_rc=$?                                  # первым делом: дальше любой вызов перезапишет $?
  rm -f "${E2E_MARK:-}" 2>>"$STEP_LOG"
  cleanup
  if run_dir_keep "$e2e_rc"; then
    case "${E2E_LANG:-ru}" in ru) echo "  каталог прогона оставлен для разбора (код $e2e_rc): $E2E_RUN_DIR";; en) echo "  Run directory kept for inspection (exit $e2e_rc): $E2E_RUN_DIR";; esac
  else
    cd "$SRC" 2>>"$STEP_LOG" || cd /          # из удаляемого каталога надо выйти: на Windows он «занят»
    if rm -rf "$E2E_RUN_DIR" 2>>"$STEP_LOG"; then
      case "${E2E_LANG:-ru}" in ru) echo "  каталог прогона удалён (код 0)";; en) echo "  Run directory removed (exit 0)";; esac
    else
      case "${E2E_LANG:-ru}" in ru) echo "  каталог прогона удалить не удалось (занят?): $E2E_RUN_DIR";; en) echo "  Could not remove run directory (busy?): $E2E_RUN_DIR";; esac
    fi
  fi
}
trap e2e_exit EXIT
# Обрыв прогона сигналом (отказ, не попавший в счёт, или отмена извне) обязан дойти до ловушки выхода КРАСНЫМ:
# без своего обработчика ловушка видит код последней команды — ноль у `kill` — и сносит каталог прогона.
trap 'exit 143' TERM
A="local/e2e/alice/claude/1"; B="local/e2e/bob/claude/2"
step(){ if [ "${E2E_LANG:-ru}" = en ]; then set -- "${2:-${E2E_NEXT_LABEL:-$1}}"; fi; unset E2E_NEXT_LABEL; echo; echo "=== $1"; E2E_STEP="$1"; : > "$STEP_LOG"; }
sdd(){ python -m sddcp "$@"; }
jq(){ python -c "import json,sys; d=json.load(sys.stdin); $1"; }
# Заявка с НАЗВАННОЙ причиной отказа: ответ координатора печатается целиком, когда лиза не выдана.
# Ответ, отданный в `jq` на месте, оставил бы переменную пустой, и красное говорило бы лишь «лиза не
# выдана» — ни держателя, ни пересечения, то есть причиной оказывалось бы стенное время.
claim_lease(){   # <holder> <target> [ttl] → печатает lease_id; пусто при отказе
  _cl_out=$(sdd coord --holder "$1" claim "$2" --ttl "${3:-900}")
  _cl_id=$(printf '%s' "$_cl_out" | jq "print(d.get('lease_id',''))")
  if [ -z "$_cl_id" ]; then
    refuse "ЗАЯВКА ОТКАЗАНА ($2), ответ координатора целиком:" "CLAIM REJECTED ($2), full coordinator response:"
    printf '%s\n' "$_cl_out" | sed 's/^/    | /' >&2
  fi
  printf '%s' "$_cl_id"; }
# Отказ судится документированным кодом и названной причиной из вывода той же команды: упавшая команда (traceback,
# недоступная координация) отдаёт тот же код, что законный отказ, и отличается только причиной.
refused_with(){   # <код> <документированный код> <вывод> <причина…>: причины — фиксированные подстроки вывода
  [ "$1" = "$2" ] || return 1
  _rw_out="$3"; shift 3
  [ $# -gt 0 ] || return 1
  for _rw_why in "$@"; do printf '%s' "$_rw_out" | grep -qF -- "$_rw_why" || return 1; done; }
# Ответы координатора, чья пустота — законное «нет»: код вызова доживает до утверждения, упавший вызов — не «пусто».
chain_ready_of(){   # <holder> <спека> → цели chain_ready одной строкой; код не 0 — вызов не удался
  _cr_out=$(sdd coord --holder "$1" ready --spec "$2" 2>>"$STEP_LOG") || return 1
  printf '%s' "$_cr_out" | jq "print(' '.join(c['target'] for c in d['chain_ready']))" 2>>"$STEP_LOG"; }
slug_leases_of(){   # <holder> <префикс> → число лиз; код не 0 — вызов не удался
  _sl_out=$(sdd coord --holder "$1" list --prefix "$2" 2>>"$STEP_LOG") || return 1
  printf '%s' "$_sl_out" | jq "print(len(d['leases']))" 2>>"$STEP_LOG"; }
# Счёт утверждений времени — переменные, а не файл: `budget_report` и `measure` зовут на верхнем уровне, никогда
# внутри `$( … )`, где поставленная переменная до итога не дожила бы.
E2E_TIME_ASSERTED=0; E2E_TIME_OFF=0; E2E_TIME_REPORTS=0
fail=0
expect(){
  if [ "${E2E_LANG:-ru}" = en ]; then set -- "${3:-${E2E_NEXT_LABEL:-$1}}" "$2"; fi
  unset E2E_NEXT_LABEL
  if eval "$2"; then echo "  ok: $1"; else
    echo "  FAIL: $1"
    if [ -s "$STEP_LOG" ]; then
      case "${E2E_LANG:-ru}" in ru) echo "    причина (последние строки шага):";; en) echo "    cause (last lines of step):";; esac
      tail -5 "$STEP_LOG" | sed "s/^/    | /"
    fi
    fail=1
  fi
}
# Отказ предусловия — отказ прогона: печать неудачи предусловия сама ничего не красит, и без счёта
# прогон с несделанным шагом зеленел бы. Один ответчик: строка отказа и хвост журнала шага — в поток ошибок (вызов
# внутри `X=$( … )` не забирает их в значение), одна строка на вызов — в файл счёта: заголовок шага и строка
# отказа; хвост причины — в соседний файл по номеру записи. Счёт — по вызовам, а не по словам вывода: чужая
# строка со словами «не прошёл» в него не попадает, отказ другими словами — попадает. Не сумев дописать, ответчик
# обрывает прогон: отказ, не попавший в счёт, был бы молчаливым.
E2E_STEP="(до первого шага)"
if [ "${E2E_LANG:-ru}" = en ]; then E2E_STEP="(before first step)"; fi
refuse(){   # <строка отказа>
  if [ "${E2E_LANG:-ru}" = en ] && [ "$#" -gt 1 ]; then set -- "$2"; fi
  _rf_line=$(printf '%s' "$1" | tr '\n' ' ')
  case "${E2E_LANG:-ru}" in ru) echo "  отказ предусловия [$E2E_STEP]: $_rf_line";; en) echo "  precondition failure [$E2E_STEP]: $_rf_line";; esac >&2
  if [ -s "$STEP_LOG" ]; then
    case "${E2E_LANG:-ru}" in ru) echo "    причина (последние строки шага):";; en) echo "    cause (last lines of step):";; esac >&2
    tail -5 "$STEP_LOG" | sed "s/^/    | /" >&2
  fi
  if printf '[%s]: %s\n' "$E2E_STEP" "$_rf_line" >>"$E2E_REFUSALS" 2>>"$STEP_LOG"; then
    tail -5 "$STEP_LOG" >"$E2E_REFUSALS.$(grep -c '' "$E2E_REFUSALS")" 2>>"$STEP_LOG"
  else
    case "${E2E_LANG:-ru}" in ru) echo "  FAIL: отказ предусловия не записан в счёт ($E2E_REFUSALS) — прогон оборван";; en) echo "  FAIL: could not record precondition failure in $E2E_REFUSALS — run aborted";; esac >&2; kill -TERM $$ 2>/dev/null; exit 1
  fi
}
# Итог прогона: число отказов предусловий печатается всегда, каждый отказ — строкой `FAIL` с шагом, где он
# случился, и отказ красит итог тем же путём, что `FAIL` утверждения. Файл счёта, которого нет или который не
# читается, — отказ, а не ноль.
# Утверждения времени называются числами: «снято» — не «уложилось», и читатель итога обязан это видеть.
e2e_verdict(){
  echo
  _ev_why=""; [ "${E2E_TIME_OFF:-0}" -eq 0 ] || _ev_why=" ($(budgets_off_why))"
  local _ev_label=""; if [ "${E2E_LANG:-ru}" = en ]; then _ev_label="precondition failure"; fi
  case "${E2E_LANG:-ru}" in
    en) echo "timing assertions: executed ${E2E_TIME_ASSERTED:-0}, disabled ${E2E_TIME_OFF:-0}$_ev_why, reports without verdict ${E2E_TIME_REPORTS:-0}";;
    *)
      echo "утверждений времени: исполнено ${E2E_TIME_ASSERTED:-0}, снято ${E2E_TIME_OFF:-0}$_ev_why, докладов без вердикта ${E2E_TIME_REPORTS:-0}"
      ;;
  esac
  if [ -r "$E2E_REFUSALS" ] && _ev_list=$(cat "$E2E_REFUSALS" 2>>"$STEP_LOG"); then
    _ev_n=$(printf '%s' "$_ev_list" | grep -c '')
    case "${E2E_LANG:-ru}" in ru) echo "отказов предусловий $_ev_n";; en) echo "precondition failures $_ev_n";; esac
    [ "$_ev_n" -eq 0 ] || { printf '%s\n' "$_ev_list" | sed "s/^/  FAIL: ${_ev_label:-отказ предусловия} /"; fail=1; }
  else
    case "${E2E_LANG:-ru}" in ru) echo "отказов предусловий ? — файл счёта не прочитан: $E2E_REFUSALS";; en) echo "precondition failures ? — could not read count file: $E2E_REFUSALS";; esac
    case "${E2E_LANG:-ru}" in ru) echo "  FAIL: отказ предусловия [итог]: файл счёта отказов не прочитан — счёт неизвестен";; en) echo "  FAIL: precondition failure [summary]: count file unreadable — count unknown";; esac; fail=1
  fi
  [ $fail -eq 0 ] && echo "E2E PASSED" || { echo "E2E FAILED"; exit 1; }
}
in_approvals(){ ( export SDD_GATES_MODE=approvals; "$@" ); }   # предмет шага — approvals: только эта команда
# --- бюджеты времени: один ответчик, медиана N прогонов, популяция в строке.
# Автоматически утверждения выключаются ТОЛЬКО внутри пайплайна (переменная CI); локально нужен явный
# SDD_E2E_BUDGETS=0 — иначе на машине, где контур CI поднят постоянно, ни один порог не утверждался бы никогда.
budgets_on(){ [ "${SDD_E2E_BUDGETS:-1}" = 1 ] && [ -z "${CI:-}" ]; }
# Причина снятых утверждений, названная один раз для строки «пропущено» и для итога: `${CI:-…}` отдаёт само значение
# `CI`, когда оно задано, и строка читалась бы «CI=truetrue».
budgets_off_why(){ if [ -n "${CI:-}" ]; then echo "CI=$CI"; else echo "SDD_E2E_BUDGETS=0"; fi; }
median(){ python -c "import sys; v=sorted(float(x) for x in sys.argv[1:]); print(f'{v[len(v)//2]:.3f}')" "$@"; }
# Ответ `sync` исполнился целиком: код из ожидаемых, в ответе нет ключа `coord` (половина координации не исполнилась —
# код при этом 0, предупреждение только в stderr) и нет ключа `error`. Пустой или не-JSON ответ — неисполнение.
sync_ran(){   # <код> <ответ> <ожидаемый код…>
  _sr_rc="$1"; _sr_out="$2"; shift 2
  case " $* " in *" $_sr_rc "*) ;; *) return 1;; esac
  printf '%s' "$_sr_out" | python -c "import json, sys; d = json.load(sys.stdin); sys.exit(0 if isinstance(d, dict) and 'coord' not in d and 'error' not in d else 1)" 2>>"$STEP_LOG"; }
# Предмет оговорки — НАГРУЗКА, а не наличие контура: там, где контур CI поднят рядом, его контейнеры
# живут постоянно, и строка по их наличию печаталась бы на КАЖДОМ прогоне, а на неё списывали бы красные
# числа без доказательства. Различающее состояние: контур поднят, джоб нет — предикат наличия дал бы
# ненулевое, этот даёт ноль. Точка перед звездой несущая: `runner-*-concurrent-*` в `grep -E` читается как
# «runne» и «r» ноль-или-более раз и не совпадает с именем контейнера НИКОГДА.
runner_jobs(){ docker ps --format '{{.Names}}' 2>>"$STEP_LOG" | grep -cE 'runner-.*-concurrent-.*-(build|postgres|falkordb)'; }
ci_contour_note(){   # наличие контура — предупреждение, а не пропуск
  [ -n "${E2E_CI_NOTED:-}" ] && return 0
  E2E_CI_NOTED=1
  if ! docker ps --format '{{.Names}}' >>"$STEP_LOG" 2>&1; then
    case "${E2E_LANG:-ru}" in ru) echo "  нагрузку измерить не удалось: docker не ответил — это НЕ «контур погашен»";; en) echo "  Could not measure load: Docker did not respond. CI status unknown";; esac; return 0
  fi
  e2e_jobs=$(runner_jobs)
  if [ "${e2e_jobs:-0}" -gt 0 ]; then
    case "${E2E_LANG:-ru}" in ru) echo "  рядом поднят контур CI: джоб раннера в работе $e2e_jobs — цифра может быть завышена";; en) echo "  CI running alongside tests: $e2e_jobs active runner jobs — measurements may be inflated";; esac
  else
    case "${E2E_LANG:-ru}" in ru) echo "  контур погашен: джоб раннера в работе 0";; en) echo "  CI idle: 0 active runner jobs";; esac
  fi; }
budget_report(){   # <имя> <медиана> <прогонов> <бюджет> <популяция> [причина доклада]
  # Число замера судится первым: пустая проба или не число — замер не состоялся, а не «пропущено» и не «уложился».
  case "$2" in ''|*[!0-9.]*|*.*.*) case "${E2E_LANG:-ru}" in ru) echo "  FAIL: бюджет времени: $1 — число «$2» не число: замер не состоялся";; en) echo "  FAIL: time budget: $1 — invalid number “$2”, no measurement";; esac; fail=1; return 1;; esac
  # Порог назван НЕ величиной, а величиной на фиксированном наборе, и рядом сказано, что
  # секунды зависят от хоста: без этого число не сравнимо со следующим замером.
  case "${E2E_LANG:-ru}" in ru) echo "  бюджет времени: $1 — медиана $3 прогонов $2 с (бюджет < $4 с, популяция: $5) — бюджет назван на фиксированном наборе, секунды зависят от хоста";; en) echo "  time budget: $1 — median over $3 runs: $2 s (budget < $4 s, population: $5). Budget applies to a fixed set, timings depend on the host";; esac
  ci_contour_note
  # ТРЕТИЙ путь — ДОКЛАД: для замера, чьё население не фиксировано, вердикт не утверждается, и это
  # сказано ВСЛУХ вместе с причиной и решением. Два других пути — утверждение и «бюджеты выключены»;
  # причина второго — пайплайн или выключатель, то есть техническая, а не неизмеримость населения.
  # Беззвучного исчезновения утверждения здесь
  # нет: читатель вывода обязан отличать «уложился» от «не проверяли», поэтому строка доклада говорит
  # все четыре вещи — величину (выше), отказ от вердикта, причину и решение, которым это введено.
  if [ $# -ge 6 ]; then
    if [ -z "$6" ]; then
      # Причину требует МЕХАНИЗМ, а не дисциплина. Без неё «доклад» стал бы способом беззвучно
      # снять любой порог, поэтому ответчик ОТКАЗЫВАЕТ названной строкой и роняет прогон.
      case "${E2E_LANG:-ru}" in ru) echo "  FAIL: бюджет времени: $1 — доклад затребован БЕЗ ПРИЧИНЫ: вердикт снимается только с названной причиной";; en) echo "  FAIL: time budget: $1 — report requested WITHOUT A REASON. Skipping a verdict requires a reason";; esac
      fail=1
      return 1
    fi
    case "${E2E_LANG:-ru}" in ru) echo "  бюджет времени: $1 — ВЕРДИКТ НЕ УТВЕРЖДАЕТСЯ, причина: $6; решение: бюджет на нефиксированном населении — доклад, а не вердикт";; en) echo "  time budget: $1 — NO VERDICT, reason: $6. A variable population permits reporting only";; esac
    E2E_TIME_REPORTS=$(( ${E2E_TIME_REPORTS:-0} + 1 ))
    return 0
  fi
  if budgets_on; then
    E2E_TIME_ASSERTED=$(( ${E2E_TIME_ASSERTED:-0} + 1 ))
    expect "бюджет времени: $1 уложился в $4 с" "python -c \"import sys; sys.exit(0 if $2 < $4 else 1)\"" "time budget: $1 finished within $4 s"
  else
    case "${E2E_LANG:-ru}" in ru) echo "  пропущено: бюджеты выключены ($(budgets_off_why)) — цифра напечатана выше";; en) echo "  skipped: budgets disabled ($(budgets_off_why)) — measurement shown above";; esac
    E2E_TIME_OFF=$(( ${E2E_TIME_OFF:-0} + 1 ))
  fi; }
measure(){   # <имя> <бюджет> <прогонов> <популяция> -- <команда…>: сама гоняет команду и берёт медиану
  m_name="$1"; m_lim="$2"; m_runs="${3:-${SDD_E2E_BUDGET_RUNS:-3}}"; m_pop="$4"; shift 4; [ "${1:-}" = "--" ] && shift
  case " $* " in *" sync "*|*" syncA "*|*" syncB "*|*" syncC "*) m_sync=1;; *) m_sync=0;; esac
  m_vals=""
  for m_i in $(seq 1 "$m_runs"); do
    m_t0=$(python -c "import time; print(time.time())")
    m_out=$("$@" 2>>"$STEP_LOG"); m_rc=$?
    m_dt=$(python -c "import time; print(f'{time.time() - $m_t0:.3f}')")
    printf '%s\n' "$m_out" >>"$STEP_LOG"
    # Замер судит исполнение того, что меряет: упавшая команда быстра, и её время — не число о работе. Ответ `sync` с
    # кодом 0, но без половины координации, — тоже не исполнившийся прогон.
    if [ "$m_sync" = 1 ]; then
      if ! sync_ran "$m_rc" "$m_out" 0 3; then
        case "${E2E_LANG:-ru}" in ru) echo "  FAIL: замер «$m_name» не состоялся: прогон $m_i — sync не исполнился целиком (код $m_rc, ключ coord/error или пустой ответ)";; en) echo "  FAIL: measurement “$m_name” failed: run $m_i — incomplete sync (exit $m_rc, coord/error key or empty response)";; esac; fail=1; return 1
      fi
    elif [ "$m_rc" -ne 0 ]; then
      case "${E2E_LANG:-ru}" in ru) echo "  FAIL: замер «$m_name» не состоялся: прогон $m_i — код $m_rc";; en) echo "  FAIL: measurement “$m_name” failed: run $m_i — exit $m_rc";; esac; fail=1; return 1
    fi
    m_vals="$m_vals $m_dt"
  done
  m_med=$(median $m_vals)
  budget_report "$m_name" "$m_med" "$m_runs" "$m_lim" "$m_pop"; }
gates_mode(){ python -c "from sddcp.core import common as c; print(c.gates_mode())"; }
gate_status(){ [ "$1" = gate4 ] && echo done || echo approved; }
gate_doc(){   # <target> <gate> → документ гейта
  case "$1" in
    registry) echo SDD/specs/resources.md;;
    prd) echo SDD/prd/core.md;;
    gate1) echo SDD/specs/architecture.md;;
    *) if [ "$2" = gate3 ]; then echo "SDD/specs/$1/plan.md"
       elif [ -f "SDD/specs/$1/requirements.md" ]; then echo "SDD/specs/$1/requirements.md"
       else echo "SDD/specs/$1/spec.md"; fi;;
  esac; }
# PRD — фикстура сценария, как демо-спеки. На дереве без `SDD/prd/core.md` (так поставляется: под `SDD/prd/` только
# шаблоны и подсказки) шаг гейта PRD кладёт свой PRD из шаблона без плейсхолдеров: владелец — не ревьюер и не его
# префикс (иначе `approve` законно отказал бы как самоодобрению), `created:` — дата. Существующий `core.md` — PRD
# проекта — не подменяется; черновик с плейсхолдерами — сведение «не одобряем» тем же предикатом,
# которым судит сам `approve`: предмет сценария — механизм гейта, а не документ перенимающего.
E2E_PRD_OWNER="e2e-prd-owner"
# → 0: гейт PRD ставится; 1: не одобряем (сведение напечатано); 2: отказ (через помощника)
prd_fixture(){
  if [ ! -f SDD/prd/core.md ]; then
    sed -e "s/{{OWNER}}/$E2E_PRD_OWNER/g" -e "s/{{DATE}}/$(date +%Y-%m-%d)/g" -e 's/{{[A-Za-z0-9_]*}}/e2e-fixture/g' \
      SDD/prd/core-TEMPLATE.md >SDD/prd/core.md 2>>"$STEP_LOG" || { rm -f SDD/prd/core.md; refuse "фикстура PRD не положена: шаблона SDD/prd/core-TEMPLATE.md нет" "Could not install PRD fixture: missing template SDD/prd/core-TEMPLATE.md"; return 2; }
  fi
  _pf_why=$(python -c "from sddcp.core import common as c, validate as v; print('; '.join(v.unfilled_findings(c.read_text(c.PRD_CORE))))" 2>>"$STEP_LOG") || { case "${E2E_LANG:-ru}" in ru) refuse "PRD не прочитан: $(tail -1 "$STEP_LOG")";; en) refuse "Could not read PRD: $(tail -1 "$STEP_LOG")";; esac; return 2; }
  [ -z "$_pf_why" ] && return 0
  case "${E2E_LANG:-ru}" in ru) echo "  PRD дерева не одобряем: $_pf_why — гейт PRD в копии не ставится";; en) echo "  Skipping PRD approval in the copy: $_pf_why";; esac; return 1
}
# <target> [gate] [ревьюер] [rerecord] — ОДИН ответчик: гейт ставится так, как требует режим КОПИИ
# «унаследован одобренным» — сведение только тогда, когда это правда в закоммиченном дереве
# пере-запись гейта: содержимое и возврат in-review — коммитом автора
# `sdd approve` ставит статус и пишет запись В РАБОЧЕМ ДЕРЕВЕ, но сам их не коммитит: в режиме mr это
# делает гейт-коммит выше, а здесь — этот шаг. Без него документ оставался бы `in-review` в
# ЗАКОММИЧЕННОМ дереве, и всё, что судит гейтнутость спеки (заявка задач, chain_ready, integrate,
# commit-range), падало бы по верной причине. Шаг доводит состояние сам.
# ПРОВЕРКА, а не предположение: статус читается из ЗАКОММИЧЕННОГО дерева. Без неё «довёл» осталось
# бы словом, и следующий шаг снова падал бы по причине, названной не здесь.
e2e_gate(){
  t="$1"; g="${2:-}"; who="${3:-e2e-reviewer}"; force="${4:-}"
  if [ "$(gates_mode)" = mr ]; then
    case "$t" in prd|gate1)
      if git show "HEAD:$(gate_doc "$t" "")" 2>>"$STEP_LOG" | grep -q '^status: approved'; then
        case "${E2E_LANG:-ru}" in ru) echo "  (mr: $t унаследован одобренным — запись гейта в init-коммите)";; en) echo "  (mr: $t inherited approval — gate recorded in initial commit)";; esac; return 0; fi
      case "${E2E_LANG:-ru}" in ru) refuse "e2e_gate: в режиме mr $t не унаследован одобренным — $(gate_doc "$t" "") в HEAD не approved";; en) refuse "e2e_gate: in mr mode $t lacks inherited approval — $(gate_doc "$t" "") at HEAD must be approved";; esac; return 1;;
    esac
    d=$(gate_doc "$t" "$g"); [ -f "$d" ] || { refuse "e2e_gate: нет документа $d" "e2e_gate: missing document $d"; return 1; }
    want=$(gate_status "$g"); cur=$(awk "/^status:/{print \$2; exit}" "$d")
    if [ "$cur" = "$want" ] && [ -z "$force" ] && git diff --quiet -- "$d"; then
      case "${E2E_LANG:-ru}" in ru) echo "  (mr: $t уже $want — запись гейта в истории)";; en) echo "  (mr: $t already $want — gate recorded in history)";; esac; return 0; fi
    if [ "$cur" = "$want" ]; then
      sed -i "0,/^status: .*/s//status: in-review/" "$d"; git add -- "$d" >>"$STEP_LOG" 2>&1
      git commit -q --no-verify -m "$t: содержимое, статус in-review

spec: none" -- "$d" >>"$STEP_LOG" 2>&1
    fi
    sed -i "0,/^status: .*/s//status: $want/" "$d"
    git add -- "$d" >>"$STEP_LOG" 2>&1
    git -c user.name="$who" -c user.email="$who@test" commit -q -m "gate ${g:-registry}: $t $want

spec: none" -- "$d" >>"$STEP_LOG" 2>&1 || { refuse "e2e_gate: коммит гейта $t $g не прошёл" "e2e_gate: gate commit for $t $g failed"; return 1; }
  else
    if [ "$t" = prd ]; then prd_fixture; case $? in 1) return 0;; 2) return 1;; esac; fi
    case "$t" in prd|gate1|registry) in_approvals sdd approve "$t" --by "$who" >>"$STEP_LOG" 2>&1;;
                 *) in_approvals sdd approve "$t" "$g" --by "$who" >>"$STEP_LOG" 2>&1;; esac || {
      refuse "e2e_gate: approve $t $g не прошёл" "e2e_gate: approve $t $g failed"; return 1; }
    d=$(gate_doc "$t" "$g"); want=$(gate_status "$g")
    git add -- SDD/approvals "$d" >>"$STEP_LOG" 2>&1
    git -c user.name="$who" -c user.email="$who@test" commit -q -m "approvals: запись гейта ${g:-$t}

spec: none" >>"$STEP_LOG" 2>&1
    if ! git show "HEAD:$d" 2>>"$STEP_LOG" | grep -q "^status: $want"; then
      refuse "e2e_gate: статус $want не попал в закоммиченное дерево: $d" "e2e_gate: status $want missing from committed tree: $d"; return 1; fi
  fi; }
# Записи ранних гейтов для шага, чей предмет — `sdd approve` в режиме approvals. В копии mr e2e_gate ставит гейты
# статус-коммитами, и записей в SDD/approvals/ у спеки нет, а approve в режиме approvals судит порядок гейтов по
# записям: без них gate4 отказал бы по порядку раньше, чем дошёл бы до предмета шага. Помощник дописывает записи
# гейтов, стоящих в списке класса раньше <gate>, тем же `approve`; список и сделанные записи спрашиваются у
# платформы. В копии approvals записи уже поставил e2e_gate, и помощник ничего не пишет. Запись, с которой документ
# гейта разошёлся после правки, approve тоже не считает пройденной, поэтому помощник ставит заново и её — по той же
# сверке `validate.record_state`: иначе отказ по несвежести встал бы перед предметом шага.
earlier_gate_records(){   # <спека> <gate>; записи ставит reviewer — не владелец ни одной демо-спеки
  egr_spec="$1"; egr_gate="$2"
  egr_missing=$(python - "$egr_spec" "$egr_gate" 2>>"$STEP_LOG" <<'PY'
import sys
from sddcp.core import approve, common as c, validate
spec, gate = sys.argv[1], sys.argv[2]
gates, shown = approve.profile_gates(spec)
if gates is None:
    sys.exit(shown)
if gate not in gates:
    import os
    sys.exit(f"{shown}: {gate} missing from gates list" if os.getenv("SDD_LANG") == "en" else f"{shown}: гейта {gate} нет в списке gates")
record = c.APPROVALS_DIR / f"{spec}.md"
have = {r.get("gate") for r in validate.approval_records(record)}
spec_dir = c.SPECS_DIR / spec


def stale(g):
    doc = spec_dir / "plan.md" if g == "gate3" else c.main_doc(spec_dir)
    return c.exists(doc) and validate.record_state(record, g, validate.rel(doc), c.read_text(doc)) is not None


sys.stdout.write(" ".join(g for g in gates[:gates.index(gate)] if g not in have or stale(g)))
PY
  ) || { case "${E2E_LANG:-ru}" in ru) refuse "earlier_gate_records: гейты $egr_spec до $egr_gate не прочитаны: $(tail -1 "$STEP_LOG")";; en) refuse "earlier_gate_records: could not read gates for $egr_spec before $egr_gate: $(tail -1 "$STEP_LOG")";; esac; return 1; }
  for egr_g in $egr_missing; do
    in_approvals sdd approve "$egr_spec" "$egr_g" --by reviewer >>"$STEP_LOG" 2>&1 || {
      case "${E2E_LANG:-ru}" in ru) refuse "earlier_gate_records: запись $egr_g у $egr_spec не поставлена: $(tail -1 "$STEP_LOG")";; en) refuse "earlier_gate_records: could not record $egr_g for $egr_spec: $(tail -1 "$STEP_LOG")";; esac; return 1; }
  done; }

# Режим `mr` на дереве, собранном под `approvals` (`sdd.toml` копии говорит approvals, `mr` задан переменной), —
# неподдерживаемое сочетание: такой прогон копит десятки падений по чужой причине. Отказ — до первого шага.
unsupported_mode(){
  [ "$(gates_mode)" = mr ] && [ "$(python -c "from sddcp.core import common as c; print(str(c.config().get('gates', {}).get('mode') or 'approvals').lower())")" != mr ]; }
if unsupported_mode; then refuse "неподдерживаемое сочетание: дерево собрано под approvals, режим mr задан переменной" "unsupported configuration: tree built for approvals but environment selects mr"; e2e_verdict; fi
sdd coord init | tail -1

# Уборка на СТАРТЕ, а не ещё одна попытка на выходе: ловушка выхода чистит за прогоном, но процессу,
# убитому без неё (`kill -9`), она помочь не может ПО ПОСТРОЕНИЮ — его остатки снимает первый прогон, для
# которого они старше порога. По умолчанию это 24 часа, чтобы оставить запас для активных прогонов.
# Возраст проекта определяет сама база (`stale_projects`), возраст каталога вычисляется по его
# `mtime`. У этих двух проверок разные источники времени.
E2E_STALE_HOURS="${SDD_E2E_STALE_HOURS:-24}"
sweep_stale(){ python - "$1" "$2" <<'PY'
import os, sys
from sddcp.core import common as sdd
from sddcp.coord.store import open_store
prefix, hours = sys.argv[1], int(sys.argv[2])
try:
    s = open_store(sdd.coord_dsn(), check=False)
    stale = s.stale_projects(prefix, hours)
    if not stale:
        print(f"  Startup cleanup: no projects '{prefix}*' older than {hours} h" if os.getenv("SDD_LANG") == "en" else f"  уборка на старте: проектов '{prefix}*' старше {hours} ч нет")
    else:
        out = s.purge_projects(stale)
        # isinstance(True, int) в Python ИСТИННО, поэтому флаг ok попал бы в сумму и завысил число на
        # единицу. Считаем только таблицы.
        rows = sum(v for k, v in out.items() if isinstance(v, int) and not isinstance(v, bool))
        print(f"  Startup cleanup: {len(stale)} projects older than {hours} h, removed {rows} rows" if os.getenv("SDD_LANG") == "en" else f"  уборка на старте: проектов {len(stale)} старше {hours} ч, снято строк {rows}")
except Exception as exc:
    print(f"  Startup cleanup failed: {sdd.redact_dsn(exc)}" if os.getenv("SDD_LANG") == "en" else f"  уборка на старте не выполнена: {sdd.redact_dsn(exc)}")
PY
}
sweep_stale "e2e-" "$E2E_STALE_HOURS"
# ВТОРАЯ ШКАЛА того же правила: каталоги остатков. Их возраст берёт часы ХОСТА по `mtime` —
# штамп базы и часы хоста это две разные шкалы, и на их расхождении порог однажды снесёт живое.
# Без этой функции правило двух шкал осталось бы оговоркой в прозе: строки чистились бы, каталоги — нет.
#
# Граница безопасности здесь — ИМЯ и БАЗА, а не осторожность вызывающего. База берётся тем же
# выражением `${TMPDIR:-/tmp}`, каким собран путь по умолчанию (`E2E_RUN_DIR`), а НЕ как `dirname
# $E2E_RUN_DIR`: при переопределённом `SDD_E2E_DIR` (в пайплайне это `.e2e-run` в каталоге проекта джоба)
# второй вариант расширил бы `rm -rf` на каталог проекта. Имя сужает до `sightsdd-e2e-*`.
#
# Защит у каталога ЧЕТЫРЕ, и ни одна не сводится к порогу — это важно сказать в шапке, потому что
# убеждение «порога достаточно» ведёт к дефекту неположительного порога: (1) неположительный порог
# ОТВЕРГАЕТСЯ, как и у шкалы базы; (2) свой каталог исключён по ТОЖДЕСТВУ пути, а не по написанию
# строки, и выключение этой защиты называется строкой; (3) живой чужой прогон исключён своей меткой
# `.e2e-running` плюс `kill -0` — порог его НЕ отделяет, прогон, идущий дольше порога, под порог
# подходит; (4) и только затем возраст по `mtime`.
sweep_stale_dirs(){   # <порог в часах>
  local base="${TMPDIR:-/tmp}" hours="$1" n=0 live=0 d mine="" pid
  # Порог должен быть положительным, иначе под очистку попадут и свежие каталоги.
  # Например, `-mmin +0` может выбрать каталог, созданный несколько минут назад.
  # Для проектов в БД действует такое же ограничение. Функция `stale_projects`
  # из sddcp/coord/store.py вызывает исключение ClientError при `hours <= 0`.
  # Каталоги требуют отдельной проверки. Подстановка
  # `${SDD_E2E_STALE_HOURS:-24}` заменяет пустое значение на 24, но пропускает 0 и -1.
  case "$hours" in ''|*[!0-9]*)
      case "${E2E_LANG:-ru}" in ru) echo "  уборка каталогов НЕ ВЫПОЛНЕНА: порог '$hours' не целое положительное число — уборка без порога снесла бы каталог идущего прогона";; en) echo "  Directory cleanup SKIPPED: threshold '$hours' must be a positive integer to protect active runs";; esac
      return 0;; esac
  if [ "$hours" -le 0 ]; then
      case "${E2E_LANG:-ru}" in ru) echo "  уборка каталогов НЕ ВЫПОЛНЕНА: порог $hours ч не положителен — уборка без порога снесла бы каталог идущего прогона";; en) echo "  Directory cleanup SKIPPED: threshold $hours h must be positive to protect active runs";; esac
      return 0; fi
  # Свой каталог исключается по ТОЖДЕСТВУ пути, а не по написанию строки: bash на Windows
  # переводит `TMPDIR` в свою форму (`C:/<профиль>/.../Temp` → `/tmp`), а `SDD_E2E_DIR`
  # остаётся как задан (`C:/...`). Поэтому глоб даёт `/tmp/…`, строковое сравнение не совпадает, и
  # уборка снесла бы каталог идущего прогона; `pwd -P` приводит обе стороны к одной форме.
  if [ -n "${E2E_RUN_DIR:-}" ] && [ -d "${E2E_RUN_DIR:-}" ]; then mine=$(cd "$E2E_RUN_DIR" && pwd -P); fi
  # ВЫКЛЮЧЕНИЕ этой защиты называется, а не происходит молча: `mine` пусто, когда каталог прогона ещё
  # не создан или `cd` не удался, и тогда свой каталог держит ОДИН порог. Две защиты, одна из которых
  # умеет исчезнуть без слова, в докладе неотличимы от двух работающих.
  if [ -n "${E2E_RUN_DIR:-}" ] && [ -z "$mine" ]; then
      case "${E2E_LANG:-ru}" in ru) echo "  уборка каталогов: свой каталог '$E2E_RUN_DIR' не прочитан — исключение по тождеству пути НЕ действует, остаётся только порог";; en) echo "  Directory cleanup: could not read current directory '$E2E_RUN_DIR'. Path identity exemption unavailable, only the age threshold applies";; esac
  fi
  for d in "$base"/sightsdd-e2e-*; do
    if [ ! -d "$d" ]; then continue; fi
    if [ -n "$mine" ] && [ "$(cd "$d" && pwd -P)" = "$mine" ]; then continue; fi
    # ЖИВОЙ чужой прогон исключается своей меткой, а не только порогом: метку с PID пишет каждый
    # прогон (`printf … > "$E2E_MARK"`) ДО этого шага, и `kill -0` отвечает о процессе, а не о возрасте каталога.
    # Порог один живого соседа не отделяет: прогон, идущий дольше порога, под него подходит.
    pid=$(cut -d' ' -f1 "$d/.e2e-running" 2>>"$STEP_LOG")
    if [ -n "$pid" ] && kill -0 "$pid" 2>>"$STEP_LOG"; then live=$((live + 1)); continue; fi
    if [ -z "$(find "$d" -maxdepth 0 -mmin "+$((hours * 60))" 2>>"$STEP_LOG")" ]; then continue; fi
    if rm -rf "$d"; then n=$((n + 1)); fi
  done
  # Ноль УТВЕРЖДАЕТСЯ, а не молчит: молчание неотличимо от «не выполнялось». Живые названы отдельным
  # числом — иначе «снято 0» не отличить от «нечего было снимать».
  case "${E2E_LANG:-ru}" in ru) echo "  уборка на старте: каталогов остатков старше $hours ч снято $n, живых прогонов оставлено $live";; en) echo "  Startup cleanup: removed $n leftover directories older than $hours h, preserved $live active runs";; esac; }
sweep_stale_dirs "$E2E_STALE_HOURS"

make_demo_specs(){   # демо-спеки и их ресурсы — в копии, до первого ready(); статус approved получают гейтами ниже
  local uid_a uid_b uid_c today
  uid_a=$(python -c "from sddcp.core import common as c; print(c.uuid7())"); uid_b=$(python -c "from sddcp.core import common as c; print(c.uuid7())")
  uid_c=$(python -c "from sddcp.core import common as c; print(c.uuid7())")
  today=$(date +%Y-%m-%d)
  printf '%s\n' "| cmp:e2e-root | tests/e2e (демо) | корень зависимостей демо-спеки alpha | — | e2e | active |" \
                "| cmp:e2e-leaf | tests/e2e (демо) | зависит от корня: транзитивный footprint | cmp:e2e-root | e2e | active |" \
                "| cmp:e2e-side | tests/e2e (демо) | отдельный лист: параллельная пара без пересечения следа | — | e2e | active |" \
                "| env:e2e-spare | tests/e2e (демо) | свободный ресурс для шагов про holder, а не про след | — | e2e | active |" \
                "| env:e2e-host | tests/e2e (демо) | ресурс демо-спеки beta | — | e2e | active |" \
                "| cmp:e2e-foreign | tests/e2e (демо) | ресурс демо-спеки foreign: только её задачи, чтобы след не пересекался ни с чем | — | e2e | active |" >> SDD/specs/resources.md
  mkdir -p SDD/specs/feat-e2e-alpha SDD/specs/infra-e2e-beta SDD/specs/feat-conf-foreign
  cat > SDD/specs/feat-e2e-alpha/requirements.md <<EOF
---
schema_version: 1
id: feat-e2e-alpha
uid: $uid_a
seq: 9001
type: feat
status: in-review
origin: none
owner: e2e-alpha-owner
created: $today
---

# Requirements: демо-спека e2e (alpha)

## Problem

Синтетическая спека прогона e2e: девять задач с корнем зависимостей cmp:e2e-root. Создаётся самим прогоном.

## Functional Requirements

| ID | Требование | Приоритет | US |
|----|-----------|-----------|-----|
| REQ-01 | корень зависимостей и первый лист | P0 | — |
| REQ-02 | остальные листья | P0 | — |
EOF
  cat > SDD/specs/feat-e2e-alpha/plan.md <<EOF
---
id: feat-e2e-alpha
doc: plan
status: in-review
owner: e2e-alpha-owner
resources: [cmp:e2e-root, cmp:e2e-leaf]
---

# Plan: демо-спека e2e (alpha)

## Approach

Ветка на задачу; T-01 держит корень cmp:e2e-root, остальные задачи — лист cmp:e2e-leaf, зависящий от корня.
EOF
  {
    printf '%s\n' "# Tasks: демо-спека e2e (alpha)" "" \
      "- [ ] T-01 [P0] корень зависимостей → REQ-01 (deps: —) (resources: cmp:e2e-root)" \
      "- [ ] T-02 [P0] первый лист → REQ-01 (deps: —) (resources: cmp:e2e-leaf) [P]"
    # T-04 — на СВОЁМ ресурсе: параллельная пара — лист T-03 и сторона T-04 — должна иметь
    # непересекающийся след, иначе второй claim — прямое пересечение и законный отказ
    # T-09 тоже на отдельном ресурсе: сценарий `sdd sync` берёт её holder'ом A, пока B держит лист
    # T-08, и на одном ресурсе это прямое пересечение, то есть
    # законный отказ — а предмет сценария не след, а приём merge интегратора читателем
    for i in 3 5 6 7 8; do printf '%s\n' "- [ ] T-0$i [P1] лист $i → REQ-02 (deps: T-01, T-02) (resources: cmp:e2e-leaf)"; done
    printf '%s\n' "- [ ] T-09 [P1] отдельный лист (sync) → REQ-02 (deps: T-01, T-02) (resources: cmp:e2e-side)"
    printf '%s\n' "- [ ] T-77 [P1] адресность замечаний в sync → REQ-02 (deps: T-01, T-02) (resources: cmp:e2e-side)"
    printf '%s\n' "- [ ] T-04 [P1] отдельный лист → REQ-02 (deps: T-01, T-02) (resources: cmp:e2e-side)"
  } > SDD/specs/feat-e2e-alpha/tasks.md
  cat > SDD/specs/infra-e2e-beta/requirements.md <<EOF
---
schema_version: 1
id: infra-e2e-beta
uid: $uid_b
seq: 9002
type: infra
status: in-review
origin: none
owner: e2e-beta-owner
created: $today
---

# Infrastructure: демо-спека e2e (beta)

## Goal

Синтетическая спека прогона e2e: T-01/T-02 без deps, T-03 зависит от обеих (цепочка holder'а). Создаётся самим прогоном.

## Requirements

| ID | Требование | Приоритет |
|----|-----------|-----------|
| REQ-01 | три задачи с цепочкой зависимостей | P0 |
EOF
  cat > SDD/specs/infra-e2e-beta/plan.md <<EOF
---
id: infra-e2e-beta
doc: plan
status: in-review
owner: e2e-beta-owner
resources: [env:e2e-host]
---

# Infra Plan: демо-спека e2e (beta)

## Approach

Три задачи на одном ресурсе env:e2e-host, T-03 — цепочкой от T-01 и T-02, и четвёртая на свободном env:e2e-spare — для шагов про holder, а не про след.
EOF
  printf '%s\n' "# Tasks: демо-спека e2e (beta)" "" \
    "- [ ] T-01 [P0] шаг один → REQ-01 (deps: —) (resources: env:e2e-host)" \
    "- [ ] T-02 [P0] шаг два → REQ-01 (deps: —) (resources: env:e2e-host)" \
    "- [ ] T-03 [P0] шаг три → REQ-01 (deps: T-01, T-02) (resources: env:e2e-host)" \
    "- [ ] T-04 [P0] шаг на свободном ресурсе → REQ-01 (deps: —) (resources: env:e2e-spare)" > SDD/specs/infra-e2e-beta/tasks.md
  # Третья демо-спека — НАСТОЯЩАЯ: шаг «чужая закрытая задача не делает merged_mine» берёт лизы на её
  # задачи, а заявку на цель спеки, которой нет, координатор законно отвергает («спеки нет ни в
  # <remote>/<default>, ни в этом чекауте») — лиза не выдалась бы, и пара заявок ничего не различала бы. Спека
  # создаётся ЗДЕСЬ, вместе с остальными демо-спеками, чтобы попасть и в дерево, и в remote: только в
  # дереве её было бы недостаточно — неявную заявку отверг бы страж расхождения «дерево знает, remote
  # нет». Свой ресурс `cmp:e2e-foreign` и только её задачи на нём: след не пересекается ни с одним
  # другим шагом, поэтому заявки здесь не зависят от того, что живёт в соседних.
  cat > SDD/specs/feat-conf-foreign/requirements.md <<EOF
---
schema_version: 1
id: feat-conf-foreign
uid: $uid_c
seq: 9003
type: feat
status: in-review
origin: none
owner: e2e-foreign-owner
created: $today
---

# Requirements: демо-спека e2e (foreign)

## Problem

Синтетическая спека прогона e2e: СУЩЕСТВУЮЩАЯ спека, задачи которой закрывает другой держатель. Нужна
шагу про merged_mine, где предмет — чья задача закрыта, а не чей след.

## Functional Requirements

| ID | Требование | Приоритет | US |
|----|-----------|-----------|-----|
| REQ-01 | задачи, закрываемые разными держателями | P0 | — |
EOF
  cat > SDD/specs/feat-conf-foreign/plan.md <<EOF
---
id: feat-conf-foreign
doc: plan
status: in-review
owner: e2e-foreign-owner
resources: [cmp:e2e-foreign]
---

# Plan: демо-спека e2e (foreign)

## Approach

Шесть задач на одном своём ресурсе; заявки идут последовательно с release между ними, поэтому пересечения
нет ни внутри спеки, ни с другими демо-спеками.
EOF
  { printf '%s\n' "# Tasks: демо-спека e2e (foreign)" ""
    for i in 1 2 3 4 5 6; do
      printf '%s\n' "- [ ] T-0$i [P0] задача $i → REQ-01 (deps: —) (resources: cmp:e2e-foreign)"
    done
  } > SDD/specs/feat-conf-foreign/tasks.md
  sdd validate --fix >>"$STEP_LOG" 2>&1
  sed -i "0,/^status: .*/s//status: in-review/" SDD/specs/resources.md
}
# История копии создаётся ДО первого validate: в родном режиме запись гейта — коммит, и демо-спеки получают
# гейт status-only коммитом ревьюера (e2e_gate). init-коммит автора e2e — запись о статусах унаследованных
# документов; owner ни одного из них не `e2e`, поэтому гейты демо-спек остаются честными.
git init -q -b main && git config core.hooksPath githooks && git config merge.ours.driver true && git config user.email e2e@test && git config user.name e2e
git add -A >>"$STEP_LOG" && git commit -q -m "init

spec: none" >>"$STEP_LOG" 2>&1; rcinit=$?
# Метка записи графа для каталога прогона (.sdd/graph-enabled): копия — tar отслеживаемых файлов и метки не несёт.
sdd graph enable >>"$STEP_LOG" 2>&1 || refuse "sdd graph enable в каталоге прогона не прошёл" "sdd graph enable failed in the run directory"
# Граница истории приёмки копии — её собственный init-коммит: всё унаследованное лежит в нём и судиться не
# должно, судятся гейты, поставленные после. Сценарий ставит границу САМ, при любом sdd.toml источника: ключ
# есть — строка заменяется по ключу (значение источника в истории копии не существует, а второй ключ — ошибка
# TOML); ключа нет (поставляемый sdd.toml перенимающего его не несёт) — строка добавляется в секцию [gates];
# нет и секции — секция дописывается. Правка уходит коммитом демо-спек ниже.
GATES_BOUNDARY=$(git rev-parse HEAD)
if grep -q '^legacy_until *=' sdd.toml; then
  sed -i "s/^legacy_until *=.*/legacy_until = \"$GATES_BOUNDARY\"/" sdd.toml
elif grep -q '^\[gates\]' sdd.toml; then
  sed -i "/^\[gates\]/a legacy_until = \"$GATES_BOUNDARY\"" sdd.toml
else
  printf '\n[gates]\nlegacy_until = "%s"\n' "$GATES_BOUNDARY" >> sdd.toml
fi
LEGACY=$(sed -n 's/^legacy_until = "\([0-9a-f]*\)".*/\1/p' sdd.toml)
expect "копия: граница — init-коммит" "[ -n '$LEGACY' ] && [ '$LEGACY' = '$GATES_BOUNDARY' ] && [ \"\$(grep -c '^legacy_until' sdd.toml)\" = 1 ]" "copy: boundary at the initial commit"
if [ "${SDD_E2E_MUTATE_MAIN:-}" = 1 ]; then   # мутация состояния main: живые спеки-бывшие-фикстуры закрыты целиком
  for f in SDD/specs/*/tasks.md; do sed -i 's/^- \[ \] /- [x] /' "$f"; done   # все живые спеки копии (демо ещё не созданы)
  case "${E2E_LANG:-ru}" in ru) echo "  SDD_E2E_MUTATE_MAIN=1: все задачи всех живых спек копии отмечены [x] — ожидания e2e меняться не должны";; en) echo "  SDD_E2E_MUTATE_MAIN=1: all tasks of existing specifications checked [x] in the copy — e2e expectations must stay unchanged";; esac
fi
make_demo_specs
git add -A >>"$STEP_LOG" 2>&1 && git commit -q -m "демо-спеки e2e и строки реестра

spec: none" >>"$STEP_LOG" 2>&1 || case "${E2E_LANG:-ru}" in ru) refuse "коммит демо-спек не прошёл: $(git status --short | head -3 | tr '\n' ' ')";; en) refuse "demo specification commit failed: $(git status --short | head -3 | tr '\n' ' ')";; esac
expect "гейт реестра после добавления демо-ресурсов поставлен по режиму копии" "e2e_gate registry '' reviewer" "registry gate granted in the copy’s mode after adding demo resources"
# Копия получает НАСТОЯЩИЙ bare-remote, и это не удобство, а предусловие координации: footprint заявки
# считается от `<remote>/<default>` после fetch, а без ссылки `claim` обязан ОТКАЗАТЬ с причиной. Вызовы
# claim ниже идут без `--resources`, то есть попадают именно в этот путь, и копия без remote (`git init`
# без clone) получила бы отказ на каждом из них. Ослаблять контракт до
# «тихо посчитать по дереву» нельзя — это вернуло бы пустой footprint там, где его нечем проверить.
# Создаётся ПОСЛЕ коммита демо-спек: иначе `origin/main` не содержал бы спек, по которым считается footprint.
E2E_REMOTE="$E2E_RUN_DIR/e2e-remote.git"
rm -rf "$E2E_REMOTE"; git clone -q --bare . "$E2E_REMOTE" >>"$STEP_LOG" 2>&1
git remote add origin "$E2E_REMOTE" >>"$STEP_LOG" 2>&1; git fetch -q origin
expect "у копии e2e есть <remote>/<default> — предусловие footprint заявки" "git rev-parse --verify -q origin/main >>"$STEP_LOG"" "e2e copy has <remote>/<default> for the claim footprint"
VD=$(sdd validate 2>&1 | tail -1)
expect "демо-спеки и их ресурсы созданы прогоном, validate чист" "sdd validate >>"$STEP_LOG" 2>&1 && [ -f SDD/specs/feat-e2e-alpha/tasks.md ] && [ -f SDD/specs/infra-e2e-beta/tasks.md ]" "run created demo specifications and resources, validate clean"
step "гейты демо-спек по режиму копии (e2e_gate): prd, gate1, gate2+gate3 обеих спек" "demo gates in the copy’s mode (e2e_gate): prd, gate1, gate2+gate3 for both specifications"
expect "гейт prd поставлен по режиму копии" "e2e_gate prd" "prd gate granted in the copy’s mode"
expect "гейт gate1 поставлен по режиму копии" "e2e_gate gate1" "gate1 granted in the copy’s mode"
for s in feat-e2e-alpha infra-e2e-beta; do
  expect "гейт gate2 $s поставлен по режиму копии" "e2e_gate $s gate2" "gate2 for $s granted in the copy’s mode"; expect "гейт gate3 $s поставлен по режиму копии" "e2e_gate $s gate3" "gate3 for $s granted in the copy’s mode"
done
sdd validate | tail -1

# Отказ судится кодом 1 И названной причиной: режим mr отказывает approve тем же кодом, и без причины самоодобрение
# от «гейт в этом режиме не ведётся» не отличить.
OUTSA=$(in_approvals sdd approve feat-e2e-alpha gate2 --by e2e-alpha-owner 2>&1); rc=$?; printf '%s\n' "$OUTSA" >>"$STEP_LOG"
expect "approve: --by = owner (e2e-alpha-owner) отклонён" "refused_with $rc 1 \"\$OUTSA\" '${E2E_SELF}' \"${E2E_OWNER} 'e2e-alpha-owner'\"" "approve: --by = owner (e2e-alpha-owner) rejected"
OUTSA=$(in_approvals sdd approve feat-e2e-alpha gate2 --by e2e-alpha-owner-delegated 2>&1); rc=$?; printf '%s\n' "$OUTSA" >>"$STEP_LOG"
expect "approve: --by owner-delegated тоже самоодобрение → отклонён" "refused_with $rc 1 \"\$OUTSA\" '${E2E_SELF}' \"${E2E_OWNER} 'e2e-alpha-owner'\"" "approve: --by owner-delegated also rejected as self-approval"
in_approvals sdd approve feat-e2e-alpha gate2 --by e2e-alpha-owner --self >>"$STEP_LOG" 2>&1; rc=$?
expect "approve --self: принят и помечен self-approved" "[ $rc -eq 0 ] && grep -q 'self-approved' SDD/approvals/feat-e2e-alpha.md" "approve --self accepted and marked self-approved"
OUTSA=$(in_approvals sdd approve feat-e2e-alpha gate3 --by e2e-alpha-owner 2>&1); rc=$?; printf '%s\n' "$OUTSA" >>"$STEP_LOG"
expect "approve gate3: owner берётся из главного документа → отказ" "refused_with $rc 1 \"\$OUTSA\" '${E2E_SELF}' \"${E2E_OWNER} 'e2e-alpha-owner'\"" "approve gate3: rejected using the owner from the main document"
sdd new quick ph-probe --owner e2e --no-coord >>"$STEP_LOG" 2>&1; sdd validate --fix >>"$STEP_LOG"
OUTPH=$(in_approvals sdd approve quick-ph-probe gate2 --by reviewer 2>&1); rc=$?; printf '%s\n' "$OUTPH" >>"$STEP_LOG"
expect "approve документа с плейсхолдерами {{X}} → отказ" "refused_with $rc 1 \"\$OUTPH\" '${E2E_PLACEHOLDERS}' && ! [ -f SDD/approvals/quick-ph-probe.md ]" "approve rejected document with {{X}} placeholders"
rm -rf SDD/specs/quick-ph-probe; sdd validate --fix >>"$STEP_LOG"
sdd new quick fence-probe --owner e2e --no-coord >>"$STEP_LOG" 2>&1
python - <<'PY'
import re
from pathlib import Path   # единственный плейсхолдер остаётся внутри fenced-блока — это пример кода, а не заготовка
p = Path("SDD/specs/quick-fence-probe/spec.md")
t = re.sub(r"\{\{[A-Z0-9_]+\}\}", "x", p.read_text(encoding="utf-8"))
t = t.replace("## DONE", "```\nsdd new quick {{slug}}\n```\n\n## DONE", 1)
p.write_text(t, encoding="utf-8", newline="\n")
PY
sdd validate --fix >>"$STEP_LOG" 2>&1; sdd validate >>"$STEP_LOG" 2>&1; rcfv=$?
in_approvals sdd approve quick-fence-probe gate2 --by reviewer >>"$STEP_LOG" 2>&1; rc=$?
expect "плейсхолдер в fenced-блоке: validate чист и gate2 проходит — один ответчик у гейта и валидатора" "[ $rcfv -eq 0 ] && [ $rc -eq 0 ] && [ -f SDD/approvals/quick-fence-probe.md ]" "placeholder in fenced block: validate and gate2 pass using the same check"
# Хук судит то, что уходит в коммит, а не рабочее дерево. Одобренная спека — в индексе, а запись её gate2 лежит в
# approvals/ неотслеживаемой: `commit -a` берёт только отслеживаемое, и в коммите гейт без записи. Каталог спеки
# добавлен в индекс, чтобы отказ был о записи, а не о строке INDEX.md без документа; отказ обязан назвать эту запись,
# HEAD — остаться на месте. Затем HEAD и индекс возвращаются к состоянию до пробы: принятый по ошибке коммит уже
# красит шаг, а следующие шаги судят своё, а не остаток пробы.
IDX_HEAD=$(git rev-parse HEAD); IDX_TREE=$(git write-tree)
git add -- SDD/specs/quick-fence-probe >>"$STEP_LOG" 2>&1
IDX_OUT=$(SDD_GATES_MODE=approvals git commit -qam "quick-fence-probe: gate2 без записи approvals

spec: none" 2>&1); rc=$?
printf '%s\n' "$IDX_OUT" >>"$STEP_LOG"
expect "копия: pre-commit судит индекс — коммит -am без записи approvals отклонён" "[ $rc -eq 1 ] && [ \"\$(git rev-parse HEAD)\" = '$IDX_HEAD' ] && printf '%s' \"\$IDX_OUT\" | grep -qF '${E2E_APPROVALS}quick-fence-probe.md'" "copy: pre-commit checks the index and rejects commit -am without an approvals record"
git reset -q --soft "$IDX_HEAD" >>"$STEP_LOG" 2>&1; git read-tree "$IDX_TREE" >>"$STEP_LOG" 2>&1
rm -rf SDD/specs/quick-fence-probe SDD/approvals/quick-fence-probe.md; sdd validate --fix >>"$STEP_LOG"

# Кандидаты ready() двух демо-спек — выборкой `--spec`, по вызову на спеку. Полное дерево копии несёт настоящий
# корпус репозитория, и ответ без `--spec` — это корпус: `--limit N` берёт из него первые N целей по сортировке,
# и попадут ли в них демо-цели, решает число открытых задач корпуса. Население выборки — задачи самой
# демо-спеки, лимит 50 больше него. Ответ без списка кандидатов — отказ предусловия: шаг B ждёт от alpha
# пустого списка, и пустота сбоя иначе читалась бы как верный ответ.
demo_ready(){   # $1 — holder; цели кандидатов alpha и beta одной строкой
  local s got all=""
  for s in feat-e2e-alpha infra-e2e-beta; do
    if got=$(sdd coord --holder "$1" ready --spec "$s" --limit 50 | jq "print(' '.join(c['target'] for c in d['candidates']))"); then
      all="$all$got "
    else
      refuse "ready --spec $s для $1 не вернул списка кандидатов" "ready --spec $s for $1 returned no candidate list"
    fi
  done
  printf '%s' "$all" | tr -d '\r'
}

step "A: ready()"
R=$(demo_ready $A); echo "  $R"
N=$(echo "$R" | tr ' ' '
' | grep -c -E "feat-e2e-alpha|infra-e2e-beta")
# Пять, а не четыре: alpha даёт T-01 (корень) и T-02 (лист), бета — T-01, T-02 (env:e2e-host) и
# T-04 на свободном env:e2e-spare, заведённую для шагов про holder, а не про след.
expect "5 кандидатов двух демо-спек" "[ $N -eq 5 ]" "5 candidates from two demo specifications"

step "A: claim e2e-alpha#T-01 (cmp:e2e-root — корень зависимостей)" "A: claim e2e-alpha#T-01 (cmp:e2e-root — dependency root)"
LEASE_A=$(claim_lease $A task:feat-e2e-alpha#T-01 900)
expect "lease выдан" "[ -n '$LEASE_A' ]" "lease granted"

step "B: ready() — задачи, транзитивно зависящие от cmp:e2e-root, исчезают" "B: ready() hides tasks that transitively depend on cmp:e2e-root"
R=$(demo_ready $B); echo "  $R"
expect "e2e-alpha-задач нет" "echo '$R' | grep -q infra-e2e-beta && ! echo '$R' | grep -q e2e-alpha" "no e2e-alpha tasks"
expect "infra-задачи есть" "echo '$R' | grep -q infra-e2e-beta" "infra tasks available"

step "B: claim той же задачи → ok:false" "B: claiming the same task returns ok:false"
R=$(sdd coord --holder $B claim task:feat-e2e-alpha#T-01 | jq "print(d.get('ok'), d.get('held_by'))"); echo "  $R"
expect "held_by alice" "echo '$R' | grep -q 'False.*alice'"

step "B: claim e2e-beta#T-01; list показывает обоих" "B: claim e2e-beta#T-01, list shows both"
LEASE_B=$(claim_lease $B task:infra-e2e-beta#T-01 900)
LIST_AB=$(sdd coord --holder $A list 2>>"$STEP_LOG"); rcl=$?
printf '%s' "$LIST_AB" | jq "print('  ' + str([(l['target'], l['holder'].split('/')[2]) for l in d['leases']]))"
BOTH=$(printf '%s' "$LIST_AB" | jq "t = {(l['target'], l['holder'].split('/')[2]) for l in d['leases']}; print(int({('task:feat-e2e-alpha#T-01', 'alice'), ('task:infra-e2e-beta#T-01', 'bob')} <= t))")
expect "заявка B выдана: lease_id — uuid" "printf '%s' '$LEASE_B' | grep -qE '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$'" "B granted a lease with UUID lease_id"
expect "list: код 0, видны оба держателя (alice на alpha#T-01, bob на beta#T-01)" "[ $rcl -eq 0 ] && [ '$BOTH' = 1 ]" "list: exit 0, both holders visible (alice on alpha#T-01, bob on beta#T-01)"

step "A: release(done) до merge → B НЕ видит e2e-alpha#T-01 (completed_pending), но видит T-02" "A: release(done) before merge hides e2e-alpha#T-01 from B (completed_pending), T-02 remains visible"
sdd coord --holder $A release "$LEASE_A" --outcome done | jq "print('  released:', d.get('ok'))"
R=$(demo_ready $B); echo "  $R"
P=$(sdd coord --holder $B ready --spec feat-e2e-alpha | jq "print(' '.join(d['completed_pending']))"); echo "  completed_pending: $P"
expect "e2e-alpha#T-01 не вернулась до [x] в файле" "echo '$R' | grep -q 'e2e-alpha#T-02' && ! echo '$R' | grep -q 'e2e-alpha#T-01'" "e2e-alpha#T-01 stays hidden until marked [x] in the file"
expect "e2e-alpha#T-01 в completed_pending" "echo '$P' | grep -q 'e2e-alpha#T-01'" "e2e-alpha#T-01 in completed_pending"
expect "e2e-alpha#T-02 доступна" "echo '$R' | grep -q 'e2e-alpha#T-02'" "e2e-alpha#T-02 available"

step "НЕГАТИВНЫЙ: A работает дольше TTL без renew → B забирает → A получает lost" "NEGATIVE: A works past TTL without renew, B claims the task, A gets lost"
LEASE_A2=$(claim_lease $A task:feat-e2e-alpha#T-02 5)
e2e_term E2E_INFO "renew вовремя:" "renew before expiry:"
sleep 2; sdd coord --holder $A renew "$LEASE_A2" --ttl 5 | jq "print('  $E2E_INFO', d.get('ok'))"
sleep 1; R=$(sdd coord --holder $B claim task:feat-e2e-alpha#T-02 | jq "print(d.get('ok'))"); case "${E2E_LANG:-ru}" in ru) echo "  B пока не может: $R";; en) echo "  B still blocked: $R";; esac
expect "под lease A задача не отдаётся" "[ '$R' = 'False' ]" "A’s lease prevents other claims"
sleep 6   # A «завис»: не продлевает (TTL 5 с — с запасом к медленным машинам)
OUT_BT02=$(sdd coord --holder $B claim task:feat-e2e-alpha#T-02 --ttl 60)
R=$(printf '%s' "$OUT_BT02" | jq "print(d.get('ok'))"); case "${E2E_LANG:-ru}" in ru) echo "  B после истечения: $R";; en) echo "  B after expiry: $R";; esac
LEASE_B_T02=$(printf '%s' "$OUT_BT02" | jq "print(d.get('lease_id',''))")
expect "B забрал задачу" "[ '$R' = 'True' ]" "B claimed the task"
R=$(sdd coord --holder $A renew "$LEASE_A2" | jq "print(d.get('reason'))"); echo "  A renew → $R"
expect "A получил lost и обязан остановиться" "[ '$R' = 'lost' ]" "A received lost and must stop"
e2e_term E2E_INFO "события:" "events:"
sdd coord --holder $B changes --cursor 0 | jq "print('  $E2E_INFO', [e['kind'] for e in d['events']])"
# Лизу, взятую этим шагом, снимает ОН ЖЕ. Без этого она жила бы весь TTL (60 с), и заявка на `T-03`,
# делящая с ней `cmp:e2e-leaf`, зависела бы от стенного времени между шагами: пока TTL не истёк,
# `T-03` законно отказывалась бы по пересечению с ЖИВОЙ лизой, и за ней падали бы зависимые шаги.
# Ждать истечения лизы как ПРЕДУСЛОВИЯ нельзя: шаг не вправе зависеть от лизы, выданной до его окна;
# истечение как ПРЕДМЕТ («A получил lost» выше) остаётся.
RELB=$(sdd coord --holder $B release "$LEASE_B_T02" --outcome abandoned | jq "print(d.get('ok'))")
expect "лиза шага снята им же — зависимые шаги не ждут её истечения" "[ '$RELB' = 'True' ]" "step released its own lease so dependent steps need no expiry wait"

step "keepalive: фоновое продление держит lease дольше TTL" "keepalive: background renewal extends the lease beyond TTL"
# Цель со СВОБОДНЫМ следом: исход заявки alpha#T-03 на `cmp:e2e-leaf` зависел бы от того, какие лизы
# на нём ещё живы, а пересечение с живой лизой — законный отказ. Предмет шага —
# продление лизы, а не след, поэтому берётся задача на свободном `env:e2e-spare`.
LK=$(claim_lease $A task:infra-e2e-beta#T-04 5)
(sdd coord --holder $A keepalive "$LK" --ttl 5 --interval 2 --rounds 4 >>"$STEP_LOG" 2>&1 &) ; sleep 7
R=$(sdd coord --holder $B claim task:infra-e2e-beta#T-04 | jq "print(d.get('ok'))")
expect "keepalive: через 7 с при TTL 5 задача всё ещё за A" "[ '$R' = 'False' ]" "keepalive: A still holds the task after 7 s with TTL 5"
sleep 3; sdd coord --holder $A release "$LK" --outcome abandoned >>"$STEP_LOG" 2>&1

step "holder ДЕРЕВА стабилен между процессами и рестартами (.sdd/session), без SDD_HOLDER" "worktree holder stable across processes and restarts (.sdd/session), without SDD_HOLDER"
# Имя задаётся ЯВНО: равенство H1==H3 обязано держаться на контракте — записанное имя дерева СТАРШЕ
# сессионного SDD_AGENT. Если бы первый вызов без SDD_AGENT записывал в файл заглушку `agent`, а второй
# читал её мимо SDD_AGENT, равенство держалось бы на побочном эффекте, и шаг закреплял бы баг, а не контракт.
#
# Шаг не читается как «один holder на РЕПОЗИТОРИЙ»: имя принадлежит рабочему ДЕРЕВУ, репозиторий даёт лишь
# умолчание. Здесь дерево ровно одно и своё имя у него есть, поэтому «holder репозитория» и «holder
# дерева» совпадают численно — и шаг проверяет ровно то, что и должен: (1) holder ДЕРЕВА не пляшет между
# процессами, (2) записанное имя дерева СТАРШЕ сессионного SDD_AGENT.
#
# Чего шаг НЕ проверяет и не может по построению: два РАЗНЫХ имени в двух worktree одного репозитория —
# для этого нужен второй worktree со своим именем, а шаг идёт в одном дереве; делать вид, что этот вход
# воспроизводится здесь, нельзя.
mkdir -p .sdd && printf 'e2e-agent' > .sdd/agent
H1=$(env -u SDD_HOLDER python -m sddcp coord status | jq "print(d['holder'])")
H2=$(env -u SDD_HOLDER python -m sddcp coord status | jq "print(d['holder'])")
expect "два процесса → один holder дерева" "[ '$H1' = '$H2' ] && [ -n '$H1' ]" "two processes share one worktree holder"
H3=$(env -u SDD_HOLDER SDD_AGENT=claude-code python -m sddcp coord status | jq "print(d['holder'])")
expect "MCP-сервер (SDD_AGENT=claude-code) и CLI без SDD_AGENT — один holder дерева: имя ДЕРЕВА старше SDD_AGENT" "[ '$H1' = '$H3' ]" "MCP server (SDD_AGENT=claude-code) and CLI without SDD_AGENT share a holder: worktree name takes precedence over SDD_AGENT"
_SP_OUT=$(env -u SDD_HOLDER python -m sddcp coord claim task:infra-e2e-beta#T-04 --ttl 60)
L=$(printf '%s' "$_SP_OUT" | jq "print(d.get('lease_id',''))")
# Предмет шага — опознание держателя, а не заявка, поэтому помощник здесь не годится;
# печать ответа при отказе всё равно обязательна: без неё отказ не назвал бы ни держателя, ни пересечения.
[ -n "$L" ] || { refuse "ЗАЯВКА ОТКАЗАНА (task:infra-e2e-beta#T-04), ответ координатора целиком:" "CLAIM REJECTED (task:infra-e2e-beta#T-04), full coordinator response:"; printf '%s\n' "$_SP_OUT" | sed 's/^/    | /' >&2; }
R=$(env -u SDD_HOLDER python -m sddcp coord renew "$L" | jq "print(d.get('ok'))")
expect "«рестарт» процесса: renew своего lease ok" "[ '$R' = 'True' ]" "process restart: renew succeeds for its own lease"
env -u SDD_HOLDER python -m sddcp coord release "$L" --outcome abandoned >>"$STEP_LOG"

step "кросс-клоновый slug: A резервирует, B в другом клоне пытается создать ту же спеку" "cross-clone slug: A reserves it, B tries to create the same specification in another clone"
sdd coord --holder $A claim slug:feat-new-thing --ttl 600 --intent "sdd new by alice" | jq "print('  reserved:', d.get('ok'))"
OUTN=$(SDD_HOLDER=$B sdd new feat new-thing --owner bob 2>&1); rc=$?; printf '%s\n' "$OUTN" >>"$STEP_LOG"
expect "new отклонён (exit 1)" "refused_with $rc 1 \"\$OUTN\" \"slug 'feat-new-thing' ${E2E_SLUG}\"" "new rejected (exit 1)"

# Трейлер `spec:` в коммитах ниже называет спеку ЛИЗЫ `$LEASE_B` (`task:infra-e2e-beta#T-01`), а не
# `feat-e2e-alpha`, и это НЕ косметика: коммит кода отвергается, если лиза взята на другую спеку, — иначе
# «лиза есть» означало бы лишь «какая-то лиза жива». Пара намеренная на уровне holder'а: коммиты идут под
# `SDD_HOLDER=$B`, поэтому трейлер несёт ЖИВУЮ лизу B; `$LEASE_A` к этому шагу уже освобождена
# (`release --outcome done` выше), и под ней коммит отказался бы «лиза не жива». Совпадение спек даёт
# трейлер, а не лиза:
# поднять TTL лизы B на `feat-e2e-alpha#T-02` значило бы продлить её до шагов, где A берёт соседние задачи и
# ожидает НЕ быть заблокированным, то есть починка одной проверки сломала бы другую.
step "git-хуки: commit-msg требует spec:, post-commit journal НЕ пишет (его дописывает task done)" "Git hooks: commit-msg requires spec:, task done writes the journal, post-commit leaves it unchanged"
expect "init-коммит (spec: none) принят" "[ ${rcinit:-1} -eq 0 ] && [ -n \"$(git log --format=%H -1 2>>"$STEP_LOG")\" ]" "initial commit (spec: none) accepted"
mkdir -p src && echo "print('x')" > src/x.py && git add src/x.py
OUTC=$(git commit -q -m "feat: x" 2>&1); rc=$?; printf '%s\n' "$OUTC" >>"$STEP_LOG"
expect "коммит кода без spec: отклонён" "refused_with $rc 1 \"\$OUTC\" '${E2E_REF}'" "code commit without spec: rejected"
SDD_HOLDER=$B git commit -q -m "feat: x

spec: infra-e2e-beta
Lease: $LEASE_B" >>"$STEP_LOG" 2>&1; rc=$?
expect "коммит со spec: принят" "[ $rc -eq 0 ]" "commit with spec: accepted"
expect "post-commit не пишет journal (строки — от task done)" "[ $rc -eq 0 ] && [ \"\$(git log -1 --format=%s)\" = 'feat: x' ] && ! grep -qs 'feat: x' SDD/specs/infra-e2e-beta/journal.md" "post-commit leaves the journal for task done"
BASE=$(git rev-list --max-parents=0 HEAD)
sdd hook commit-range "$BASE" | tail -1; rc=${PIPESTATUS[0]}
expect "commit-range (CI-проверка) без нарушений" "[ $rc -eq 0 ]" "commit-range (CI check) passes"
CI_MERGE_REQUEST_DIFF_BASE_SHA="$BASE" sdd hook commit-range >>"$STEP_LOG"; rc=$?
expect "commit-range без аргумента берёт базу из переменной базы MR пайплайна" "[ $rc -eq 0 ]" "commit-range without arguments uses the pipeline’s MR base variable"
step "require_lease = true (значение проекта, не подкрутка теста): Lease: обязателен для кода, docs-only и spec: none — нет" "require_lease = true (project setting): Lease: required for code, optional for docs-only and spec: none"
expect "флаг включён в sdd.toml самим проектом" "grep -q '^require_lease = true' sdd.toml" "project enables the flag in sdd.toml"
# Каталог берётся ИЗ КОНФИГА ПРОЕКТА тем же ответчиком, которым его читает хук: освобождение задаёт
# `[hooks] doc_prefixes`, и у проекта без этого ключа освобождён только SDD-корень. Литерал `docs/` был бы
# значением одной установки, и у проекта без него шаг падал бы законно. Подкручивать конфиг нельзя:
# принцип этого же шага — «значение проекта, не подкрутка теста».
DOCP=$(python -c "from sddcp.core import hooks; p=hooks.doc_prefixes(); print(p[0] if p else '')")
expect "проект объявил хотя бы один освобождённый каталог (hooks.doc_prefixes)" "[ -n '$DOCP' ]" "project declares at least one exempt directory (hooks.doc_prefixes)"
mkdir -p "${DOCP}e2e" && echo "# e2e note" > "${DOCP}e2e/note.md" && git add "${DOCP}e2e/note.md"
git commit -q -m "docs-only без трейлеров" >>"$STEP_LOG" 2>&1; rc=$?
expect "docs-only коммит в освобождённый '$DOCP' без spec: и Lease: принят" "[ $rc -eq 0 ]" "docs-only commit to exempt '$DOCP' accepted without spec: or Lease:"
mkdir -p tests && echo "def test_x(): pass" > tests/test_x.py && git add tests/test_x.py
OUTC=$(git commit -q -m "tests-only без трейлеров" 2>&1); rc=$?; printf '%s\n' "$OUTC" >>"$STEP_LOG"
expect "коммит только в tests/ без spec: отклонён — tests/ это код" "refused_with $rc 1 \"\$OUTC\" '${E2E_REF}'" "tests-only commit without spec: rejected — tests/ counts as code"
SDD_HOLDER=$B git commit -q -m "test: x

spec: infra-e2e-beta
Lease: $LEASE_B" >>"$STEP_LOG" 2>&1; rc=$?
expect "тот же коммит в tests/ со spec: и Lease: принят" "[ $rc -eq 0 ]" "same tests/ commit with spec: and Lease: accepted"
echo "print('y')" > src/y.py && git add src/y.py
OUTC=$(git commit -q -m "feat: y без lease

spec: feat-e2e-alpha" 2>&1); rc=$?; printf '%s\n' "$OUTC" >>"$STEP_LOG"
expect "код со spec:, но без Lease: — commit-msg отклоняет" "refused_with $rc 1 \"\$OUTC\" '${E2E_TRAILER}'" "commit-msg rejects code with spec: but no Lease:"
SDD_HOLDER=$B git commit -q -m "feat: y

spec: infra-e2e-beta
Lease: $LEASE_B" >>"$STEP_LOG" 2>&1; rc=$?
expect "тот же коммит с Lease: принят" "[ $rc -eq 0 ]" "same commit with Lease: accepted"
echo "print('z')" > src/z.py && git add src/z.py
git commit -q -m "feat: z вне задачи

spec: none" >>"$STEP_LOG" 2>&1; rc=$?
expect "код с опт-аутом spec: none принят без Lease: (шаг вне задачи)" "[ $rc -eq 0 ]" "code with spec: none accepted without Lease: (outside a task)"
echo "print('w')" > src/w.py && git add src/w.py
git commit -q --no-verify -m "feat: w мимо хука

spec: feat-e2e-alpha" >>"$STEP_LOG" 2>&1
N=$(sdd hook commit-range "$BASE" | grep -c "Lease:")
expect "commit-range (CI): --no-verify не спасает, ровно одно нарушение на диапазон" "[ \"$N\" -eq 1 ]" "commit-range (CI): --no-verify still yields exactly one violation in range"
git reset -q --hard HEAD~1
sed -i 's/^require_lease = true/require_lease = false/' sdd.toml
git add -A >>"$STEP_LOG" && git commit -q -m "ослабляем правило

spec: none" >>"$STEP_LOG" 2>&1
echo "print('v')" > src/v.py && git add src/v.py
git commit -q -m "feat: v при выключенном флаге

spec: feat-e2e-alpha" >>"$STEP_LOG" 2>&1; rc=$?
expect "require_lease = false снимает требование Lease: (совместимость проектов)" "[ $rc -eq 0 ]" "require_lease = false makes Lease: optional for compatibility"
sed -i 's/^require_lease = false/require_lease = true/' sdd.toml
git add -A >>"$STEP_LOG" && git commit -q -m "правило обратно

spec: none" >>"$STEP_LOG" 2>&1

step "ADR append-only: sdd adr amend → «Уточнения» + decision; правка Decision → validate / pre-commit / commit-range" "append-only ADR: sdd adr amend adds Clarifications and decision. Editing Decision triggers validate, pre-commit and commit-range"
# Фикстура СВОЯ (правило шапки этого файла): решение создаётся прогоном из шаблона, а не берётся из
# дерева платформы — у перенимающего каталог решений пуст, и шаг на имени чужого решения падал бы.
ADR_ID=20260830-e2e-demo-decision
ADR=SDD/adr/$ADR_ID.md
sed -e "s/{{YYYYMMDD}}/20260830/g" -e "s/{{SLUG}}/e2e-demo-decision/g" -e "s/{{DATE}}/2026-08-30/g" \
    -e "s/{{AUTHOR}}/e2e-alpha-owner/g" -e "s/Proposed | Accepted | Superseded/Accepted/" \
    -e "s/{{[A-Z0-9_]*}}/x/g" SDD/adr/TEMPLATE.md > "$ADR"
sdd validate --fix >>"$STEP_LOG" 2>&1
git add -A >>"$STEP_LOG" && git commit -q -m "решение e2e из шаблона

spec: none" >>"$STEP_LOG" 2>&1
sdd adr amend $ADR_ID --spec feat-e2e-alpha --title "e2e уточнение" --text "текст уточнения" | grep -q "${E2E_DECISION}"; rc=$?
expect "adr amend: раздел «Уточнения» записан, событие decision в changes()" "[ $rc -eq 0 ] && grep -q '### .*feat-e2e-alpha: e2e уточнение' $ADR && sdd coord changes --limit 1000 | grep -q "ADR-$ADR_ID"" "adr amend: Clarifications section recorded, decision event in changes()"
git add -A >>"$STEP_LOG" && git commit -q -m "adr amend (e2e)" >>"$STEP_LOG" 2>&1; rc=$?
expect "коммит с уточнением проходит pre-commit (append-only соблюдён)" "[ $rc -eq 0 ]" "clarification passes pre-commit (append-only)"
sed -i 's/^## Decision$/## Decision\n\nправка решения задним числом/' $ADR
sdd validate 2>&1 | grep -q "${E2E_ADR}"; rc=$?
expect "validate: правка Decision существующего ADR → ошибка с рецептом amend/supersede" "[ $rc -eq 0 ]" "validate rejects edits to Decision in an existing ADR and suggests amend/supersede"
OUTC=$(git commit -q -am "edit decision" 2>&1); rc=$?; printf '%s\n' "$OUTC" >>"$STEP_LOG"
expect "pre-commit отклоняет коммит с правкой Decision (сверка по индексу)" "refused_with $rc 1 \"\$OUTC\" '${E2E_ADR}'" "pre-commit rejects a Decision edit in the index"
git commit -q --no-verify -am "edit decision (no-verify)" >>"$STEP_LOG" 2>&1
sdd hook commit-range "$BASE" 2>&1 | grep -q "${E2E_ADR}"; rc=$?
expect "commit-range (CI) ловит правку Decision в диапазоне" "[ $rc -eq 0 ]" "commit-range (CI) catches a Decision edit in the range"
git reset -q --hard HEAD~1
OUTVM=$(SDD_GATES_MODE=mr sdd validate 2>&1); rcvm=$?
printf '%s\n' "$OUTVM" | tail -1
OUTAM=$(SDD_GATES_MODE=mr sdd approve prd --by x 2>&1); rc=$?
printf '%s\n' "$OUTVM" "$OUTAM" >>"$STEP_LOG"
expect "gates mode=mr: approve отклонён, validate без approvals" "refused_with $rc 1 \"\$OUTAM\" 'mode = mr' && [ $rcvm -eq 0 ]" "gates mode=mr: approve rejected, validate runs without approvals"

step "шаблоны: sdd new всех типов → validate без ошибок и без предупреждений о deps/REQ; ops done без APPROVED → ошибка" "templates: sdd new for every type, validate clean with no deps/REQ warnings. ops done without APPROVED fails"
for ty in quick feat ai fix refactor infra arch analysis ops; do sdd new $ty e2e-tpl --owner e2e >>"$STEP_LOG" 2>&1 || refuse "new $ty failed"; done
sdd validate --fix >>"$STEP_LOG"; sdd validate > "$SCR/sdd-tpl.log" 2>&1; rc=$?
expect "sdd new всех типов: validate без ошибок" "[ $rc -eq 0 ]" "sdd new for every type: validate clean"
expect "sdd new всех типов: нет предупреждений про deps/REQ новых спек" "[ $rc -eq 0 ] && grep -q '^OK\. ' \"$SCR/sdd-tpl.log\" && ! grep 'e2e-tpl' \"$SCR/sdd-tpl.log\" | grep -q 'deps\|REQ'" "sdd new for every type: no deps/REQ warnings on new specifications"
sed -i 's/^status: .*/status: done/' SDD/specs/ops-e2e-tpl/requirements.md
sdd validate 2>&1 | grep -q "ops-e2e-tpl: ${E2E_OPS}"; rc=$?
expect "ops done без APPROVED в journal → ошибка validate" "[ $rc -eq 0 ]" "ops done without APPROVED in the journal fails validate"
printf 'APPROVED 2 by e2e-oncall 2026-08-30T10:00:00\n' >> SDD/specs/ops-e2e-tpl/journal.md
OUTV=$(sdd validate 2>&1); rcv=$?; printf '%s\n' "$OUTV" >>"$STEP_LOG"
expect "ops done с APPROVED 2 → проверка шагов пройдена" "[ $rcv -le 1 ] && echo \"\$OUTV\" | grep -q '${E2E_WARNINGS} [0-9]' && ! echo \"\$OUTV\" | grep -q '${E2E_NO_STEP}'" "ops done with APPROVED 2 passes step checks"
sed -i 's/^status: .*/status: draft/' SDD/specs/ops-e2e-tpl/requirements.md
# Одобрение судится исполнением: владелец шаблонной спеки и ревьюер — разные люди (иначе approve отказывает как
# самоодобрению, и отказ уходит в журнал шага молча), код approve и записанный в документе статус читаются до
# возврата HEAD. Гейт-коммит идёт мимо хука: pre-commit судит индекс, а в нём от шаблонной спеки только документ
# гейта и запись — validate отказал бы «отсутствует plan.md / tasks.md».
TPL_HEAD=$(git rev-parse HEAD); TPL_TREE=$(git write-tree)
for ty in feat ai; do
  sed -i -E 's/\{\{[A-Z0-9_]+\}\}/x/g; /\| adr\/x/d' SDD/specs/$ty-e2e-tpl/*.md
  for g in gate2 gate3; do
    in_approvals sdd approve $ty-e2e-tpl $g --by reviewer >>"$STEP_LOG" 2>&1; rca=$?
    d=$(gate_doc $ty-e2e-tpl $g); want=$(gate_status $g)
    git add -- "$d" "SDD/approvals/$ty-e2e-tpl.md" >>"$STEP_LOG" 2>&1
    git -c user.name=reviewer -c user.email=reviewer@test commit -q --no-verify -m "approvals: $ty-e2e-tpl $g

spec: none" >>"$STEP_LOG" 2>&1
    expect "шаблон $ty, $g: approve — код 0, status: $want в закоммиченном документе" "[ $rca -eq 0 ] && git show HEAD:$d | grep -q '^status: $want'" "template $ty, $g: approve exits 0, status: $want in committed document"
  done
done
sdd validate --fix >>"$STEP_LOG"; sdd validate > "$SCR/sdd-tpl2.log" 2>&1; rc=$?
expect "шаблоны feat/ai с заполненными плейсхолдерами: approve gate2+gate3 → validate без ошибок" "[ $rc -eq 0 ]" "feat/ai templates with placeholders filled: validate clean after approve gate2+gate3"
[ $rc -eq 0 ] || grep ERROR "$SCR/sdd-tpl2.log" | head -3
git reset -q --soft "$TPL_HEAD" >>"$STEP_LOG" 2>&1; git read-tree "$TPL_TREE" >>"$STEP_LOG" 2>&1
rm -rf SDD/specs/*-e2e-tpl SDD/approvals/*-e2e-tpl.md; sdd validate --fix >>"$STEP_LOG"

step "hooks: прозаическое «spec:» не трейлер; корневой main.py — код; init --force не перезаписывает" "hooks: spec: in prose is ignored, root main.py counts as code, init --force preserves files"
echo "print('m')" > main.py && git add main.py
OUTC=$(git commit -q -m "root main.py: see spec: feat-e2e-alpha in body" 2>&1); rc=$?; printf '%s\n' "$OUTC" >>"$STEP_LOG"
expect "hooks: «spec:» посреди строки не считается трейлером, main.py в корне — код → отклонён" "refused_with $rc 1 \"\$OUTC\" '${E2E_REF}'" "hooks: root main.py counts as code and is rejected with a mid-line spec: instead of a trailer"
SDD_HOLDER=$B git commit -q -m "root main.py

spec: infra-e2e-beta
Lease: $LEASE_B" >>"$STEP_LOG" 2>&1; rc=$?
expect "hooks: корневой main.py с обоими трейлерами принят" "[ $rc -eq 0 ]" "hooks: root main.py with both trailers accepted"
echo "# note" > NOTES.md && git add NOTES.md && git commit -q -m "notes" >>"$STEP_LOG" 2>&1; rc=$?
expect "hooks: корневой *.md по allowlist без spec: принят" "[ $rc -eq 0 ]" "hooks: root *.md on the allowlist accepted without spec:"
INIT_DIR="${SCR}-init"; rm -rf "$INIT_DIR"
sdd init e2e-init --owner e2e-owner --target "$INIT_DIR" --no-vendor >>"$STEP_LOG"; rc=$?
expect "init: новый проект создан" "[ $rc -eq 0 ] && [ -f \"$INIT_DIR/AGENTS.md\" ]" "init created a new project"
echo "custom" > "$INIT_DIR/AGENTS.md"
sdd init e2e-init --owner e2e-owner --target "$INIT_DIR" --no-vendor --force | grep -q "${E2E_SKIP} AGENTS.md"; rc=$?
grep -qx custom "$INIT_DIR/AGENTS.md"; kept=$?
expect "init --force: существующий AGENTS.md пропущен и перечислен" "[ $rc -eq 0 ] && [ $kept -eq 0 ]" "init --force skipped and listed existing AGENTS.md"
sdd init e2e-init --owner e2e-owner --target "$INIT_DIR" --no-vendor --overwrite | grep -q "${E2E_REPLACED} AGENTS.md"; rc=$?
grep -qx custom "$INIT_DIR/AGENTS.md"; kept=$?
expect "init --overwrite: AGENTS.md перезаписан со списком" "[ $rc -eq 0 ] && [ -s \"$INIT_DIR/AGENTS.md\" ] && [ $kept -ne 0 ]" "init --overwrite replaced and listed AGENTS.md"
# Путь внедрения в чужой репозиторий: init --force оставляет файлы пользователя как были. Сверяются БАЙТЫ,
# а не содержимое: шаг .mcp.json с newline="\n" нормализовал бы CRLF, а безусловный шаг pyproject удалил бы файл.
printf '[project]\nname = "user-own"\n' > "$INIT_DIR/pyproject.toml"
printf '{\r\n  "mcpServers": {}\r\n}\r\n' > "$INIT_DIR/.mcp.json"
before_py=$(sha256sum < "$INIT_DIR/pyproject.toml"); before_mcp=$(sha256sum < "$INIT_DIR/.mcp.json")
sdd init e2e-init --owner e2e-owner --target "$INIT_DIR" --no-vendor --force >>"$STEP_LOG"; rc=$?
after_py=$(sha256sum < "$INIT_DIR/pyproject.toml"); after_mcp=$(sha256sum < "$INIT_DIR/.mcp.json")
expect "init --force: пользовательские pyproject и .mcp.json не тронуты побайтно" \
  "[ $rc -eq 0 ] && [ \"$before_py\" = \"$after_py\" ] && [ \"$before_mcp\" = \"$after_mcp\" ]" "init --force preserved user pyproject and .mcp.json byte for byte"
python -c "import sys, pathlib; from sddcp.ci_local import parse_ci; ci = parse_ci(pathlib.Path(sys.argv[1]).read_text(encoding='utf-8')); sys.exit(0 if 'sdd-unit' in ci and 'tests/unit/*.py' in pathlib.Path(sys.argv[1]).read_text(encoding='utf-8') else 1)" "$INIT_DIR/.gitlab-ci.yml"; rc=$?
expect "init: шаблонный CI содержит sdd-unit только с rules.exists tests/unit" "[ $rc -eq 0 ] && [ ! -d \"$INIT_DIR/tests/unit\" ]" "init: CI template includes sdd-unit only with rules.exists tests/unit"
# Расхождение в созданном проекте. Своё окружение, без подключения к координации и графу стенда.
python - "$INIT_DIR" >>"$STEP_LOG" 2>&1 <<'PYDRIFT'
import hashlib, os, subprocess, sys
from pathlib import Path

root = Path(sys.argv[1]).resolve()
env = {k: v for k, v in os.environ.items() if not k.startswith(("SDD_", "FALKOR_", "COORD_", "CI_", "GIT_"))}
env.update(PYTHONPATH=str(Path.cwd()), GIT_CEILING_DIRECTORIES=str(root.parent))

def cli(*args):
    p = subprocess.run([sys.executable, "-m", "sddcp", *args], cwd=root, env=env,
                       capture_output=True, encoding="utf-8")
    print(*args, p.returncode, p.stdout, p.stderr)
    p.check_returncode()
    return p.stdout

def accept(name, seq, check, link=""):
    spec = root / "SDD/specs" / name
    spec.mkdir()
    doc = spec / "spec.md"
    replacement = f"replaces_done: [{link}]\n" if link else ""
    doc.write_text(f"""---
schema_version: 1
id: {name}
uid: 01a00000-0000-7000-8000-0000000000{seq:02d}
seq: {seq}
type: quick
status: in-review
owner: alice
origin: none
resources: []
created: 2026-01-01
{replacement}---

# Policy

## DONE

- [x] policy <!-- check: {check} -->
""", encoding="utf-8")
    (spec / "journal.md").write_text("# Journal\n", encoding="utf-8")
    for gate in ("gate2", "gate4"):
        cli("approve", name, gate, "--by", "bob")
    return doc

policy = root / "policy.md"
policy.write_text("draft", encoding="utf-8")
doc = accept("quick-original", 1, "grep:policy.md:draft")
snapshot = {p: p.read_bytes() for p in (doc, doc.with_name("journal.md"), root / "SDD/approvals/quick-original.md")}
link = "quick-original@" + hashlib.sha256(doc.read_text(encoding="utf-8").encode()).hexdigest() + "/1"
policy.write_text("final", encoding="utf-8")
out = cli("validate")
if not any("[warn]" in row and link in row and "grep:policy.md:draft" in row for row in out.splitlines()):
    raise SystemExit("drift missing" if os.getenv("SDD_LANG") == "en" else "расхождение не обнаружено")
accept("quick-replacement", 2, "absent:policy.md:draft", link)
rows = [row for row in cli("validate").splitlines() if link in row]
if len(rows) != 1 or "[info]" not in rows[0] or "quick-replacement" not in rows[0]:
    raise SystemExit("replacement unconfirmed" if os.getenv("SDD_LANG") == "en" else "замена не подтверждена")
if any(p.read_bytes() != old for p, old in snapshot.items()):
    raise SystemExit("previous acceptance records changed" if os.getenv("SDD_LANG") == "en" else "изменились материалы прежней приёмки")
PYDRIFT
expect "init: после Gate 4 расхождение видно до приёмки явной замены" "[ $? -eq 0 ]" "init: drift visible after Gate 4 until explicit replacement accepted"

rm -rf "$INIT_DIR"

step "mr gates: статус approved ставит не-автор отдельным коммитом (sdd gates check)" "mr gates: a reviewer other than the author sets approved in a separate commit (sdd gates check)"
export SDD_GATES_MODE=mr
GBASE=$(git rev-parse HEAD)
REQ=SDD/specs/infra-e2e-beta/requirements.md
sed -i 's/^status: .*/status: in-review/' $REQ && sdd validate --fix >>"$STEP_LOG"; git commit -q -am "in-review

spec: none" >>"$STEP_LOG" 2>&1 || refuse "commit in-review не прошёл" "commit in-review failed"
sed -i 's/^status: .*/status: approved/' $REQ && git add "$REQ" >>"$STEP_LOG" 2>&1 || refuse "e2e: git add $REQ не прошёл" "e2e: git add $REQ failed"; git commit -q -m "gate2: approved (self)

spec: none
Lease: $LEASE_B" >>"$STEP_LOG" 2>&1 || refuse "commit self-approve не прошёл" "commit self-approve failed"
OUTG=$(sdd gates check --base "$GBASE" 2>&1); rc=$?; printf '%s\n' "$OUTG" >>"$STEP_LOG"; printf '%s\n' "$OUTG" | tail -1
expect "mr gates: автор=owner + Lease: → нарушение" "refused_with $rc 1 \"\$OUTG\" '${E2E_VIOLATIONS}' '${E2E_TRAILERS}'" "mr gates: author=owner + Lease: rejected"
git reset -q --hard "$GBASE"
sed -i 's/^status: .*/status: in-review/' $REQ && sdd validate --fix >>"$STEP_LOG"; git commit -q -am "in-review

spec: none" >>"$STEP_LOG" 2>&1 || refuse "commit in-review не прошёл" "commit in-review failed"
sed -i 's/^status: .*/status: approved/' $REQ && echo "- extra" >> $REQ && git add "$REQ" >>"$STEP_LOG" 2>&1 || refuse "e2e: git add $REQ не прошёл" "e2e: git add $REQ failed"; git -c user.name=reviewer -c user.email=reviewer@test commit -q --no-verify -m "gate2: approved + content

spec: none" >>"$STEP_LOG" 2>&1 || refuse "commit status+content не прошёл" "commit status+content failed"
OUTG=$(sdd gates check --base "$GBASE" 2>&1); rc=$?; printf '%s\n' "$OUTG" >>"$STEP_LOG"; printf '%s\n' "$OUTG" | tail -1
expect "mr gates: статус вместе с содержимым → нарушение" "refused_with $rc 1 \"\$OUTG\" '${E2E_VIOLATIONS}' '${E2E_ONLY}'" "mr gates: combined status and content change rejected"
git reset -q --hard "$GBASE"
sed -i 's/^status: .*/status: in-review/' $REQ && sdd validate --fix >>"$STEP_LOG"; git commit -q -am "in-review

spec: none" >>"$STEP_LOG" 2>&1 || refuse "commit in-review не прошёл" "commit in-review failed"
sed -i 's/^status: .*/status: approved/' $REQ && git add "$REQ" >>"$STEP_LOG" 2>&1 || refuse "e2e: git add $REQ не прошёл" "e2e: git add $REQ failed"; git -c user.name=reviewer -c user.email=reviewer@test commit -q -m "gate2: approved

spec: none" >>"$STEP_LOG" 2>&1 || refuse "commit reviewer не прошёл" "commit reviewer failed"
sdd gates check --base "$GBASE" | tail -1; rc=${PIPESTATUS[0]}
expect "mr gates: ревьюер, только status: → ок (2 смены, 1 гейт)" "[ $rc -eq 0 ] && [ $(git rev-list --count $GBASE..HEAD) -eq 2 ]" "mr gates: reviewer changing only status: accepted (2 transitions, 1 gate)"
sdd gates emit --base "$GBASE" | grep -q "spec_status spec:infra-e2e-beta → approved"; rc=$?
expect "mr gates: emit публикует spec_status" "[ $rc -eq 0 ]" "mr gates: emit publishes spec_status"
sdd validate | tail -1; rc=${PIPESTATUS[0]}
expect "mr gates: validate без approvals принимает approved" "[ $rc -eq 0 ]" "mr gates: validate accepts approved without approvals"
git reset -q --hard "$GBASE"
OUTG=$(sdd gates check --base does-not-exist-ref 2>&1); rc=$?; printf '%s\n' "$OUTG" >>"$STEP_LOG"
expect "mr gates: несуществующая база → exit 1 (fail-closed)" "refused_with $rc 1 \"\$OUTG\" '${E2E_BASE}'" "mr gates: missing base exits 1 (fail-closed)"
OUTG=$(sdd gates check --base HEAD --head "$(git rev-list --max-parents=0 HEAD)" 2>&1); rc=$?; printf '%s\n' "$OUTG" >>"$STEP_LOG"
expect "mr gates: обратный диапазон → exit 1" "refused_with $rc 1 \"\$OUTG\" '${E2E_REVERSE}'" "mr gates: reversed range exits 1"
sed -i 's/^status: .*/status: in-review/' $REQ && sdd validate --fix >>"$STEP_LOG"; git commit -q -am "in-review

spec: none" >>"$STEP_LOG" 2>&1 || refuse "commit in-review не прошёл" "commit in-review failed"
# owner — из документа, не литералом: смена owner: в спеке не должна красить main
OWNER=$(awk '/^owner:/{sub(/^owner: */, ""); print; exit}' $REQ); [ -n "$OWNER" ] || { case "${E2E_LANG:-ru}" in ru) echo "  FAIL: owner не прочитан из $REQ";; en) echo "  FAIL: could not read owner from $REQ";; esac; fail=1; }
sed -i 's/^status: .*/status: approved/' $REQ && git add "$REQ" >>"$STEP_LOG" 2>&1 || refuse "e2e: git add $REQ не прошёл" "e2e: git add $REQ failed"; git -c user.name="$OWNER" -c user.email="$OWNER@test" commit -q -m "gate2: approved (owner)

spec: none" >>"$STEP_LOG" 2>&1 || refuse "commit owner не прошёл" "commit owner failed"
sdd gates check --base "$GBASE" | grep -q "${E2E_GATE_OWNER} '$(echo "$OWNER" | tr "[:upper:]" "[:lower:]")'"; rc=$?
expect "mr gates: автор = owner из документа ($OWNER, без Lease:) → нарушение именно по owner" "[ $rc -eq 0 ]" "mr gates: author matches document owner ($OWNER, no Lease:), rejected specifically for owner conflict"
git reset -q --hard "$GBASE"
sed -i 's/^owner: .*/owner: Ivan Petrov/; s/^status: .*/status: in-review/' $REQ && sdd validate --fix >>"$STEP_LOG"; git commit -q -am "owner with space, in-review

spec: none" >>"$STEP_LOG" 2>&1 || refuse "commit owner-space не прошёл" "commit owner-space failed"
# владелец берётся из документа в БАЗЕ диапазона, поэтому смена
# owner: — часть базы, а не диапазона: иначе проверялся бы владелец, которого база и не знала
GBASE2=$(git rev-parse HEAD)
OWNER2=$(awk '/^owner:/{sub(/^owner: */, ""); print; exit}' $REQ)   # тот же приём: один способ в шаге
sed -i 's/^status: .*/status: approved/' $REQ && git add "$REQ" >>"$STEP_LOG" 2>&1 || refuse "e2e: git add $REQ не прошёл" "e2e: git add $REQ failed"; git -c user.name="$OWNER2" -c user.email=ivan@test commit -q -m "gate2: approved (owner with space)

spec: none" >>"$STEP_LOG" 2>&1 || refuse "commit ivan не прошёл" "commit ivan failed"
sdd gates check --base "$GBASE2" | grep -q "${E2E_GATE_OWNER} '$(echo "$OWNER2" | tr "[:upper:]" "[:lower:]")'"; rc=$?
expect "mr gates: owner с пробелом распознан (Ivan Petrov = автор) → нарушение owner" "[ $rc -eq 0 ]" "mr gates: owner containing a space recognized (Ivan Petrov = author), ownership violation"
git reset -q --hard "$GBASE"
git checkout -q -b evil-src && sed -i 's/^status: .*/status: in-review/' $REQ && echo "- note" >> $REQ && sdd validate --fix >>"$STEP_LOG"; git commit -q -am "branch work: content + in-review

spec: none" >>"$STEP_LOG" 2>&1 || refuse "commit branch не прошёл" "commit branch failed"
git checkout -q - && git merge -q --no-commit --no-ff evil-src >>"$STEP_LOG" 2>&1
sed -i 's/^status: .*/status: approved/' $REQ && sdd validate --fix >>"$STEP_LOG"; git add -A >>"$STEP_LOG"
OUTEV=$(git -c user.name=reviewer -c user.email=reviewer@test commit -q -m "Merge evil-src

spec: none" 2>&1); rcev=$?; printf '%s\n' "$OUTEV" >>"$STEP_LOG"
expect "mr gates: evil merge отклонён первой линией — pre-commit видит дрейф от гейт-коммита (статус в HEAD тот же, текст уехал)" "refused_with $rcev 1 \"\$OUTEV\" '${E2E_DRIFT}'" "mr gates: pre-commit rejects evil merge through drift from gate commit (same status at HEAD, changed content)"
git -c user.name=reviewer -c user.email=reviewer@test commit -q --no-verify -m "Merge evil-src

spec: none" >>"$STEP_LOG" 2>&1 || refuse "evil merge --no-verify не прошёл" "evil merge --no-verify failed"   # хук обойдён — ровно тот случай, ради которого есть вторая линия
sdd gates check --base "$GBASE" | grep -q "${E2E_INVALID}"; rc=$?
expect "mr gates: содержимое + статус через merge-коммит (evil merge) → нарушение второго слоя" "[ $rc -eq 0 ]" "mr gates: content and status via merge commit (evil merge) caught by second check"
git reset -q --hard "$GBASE"; git branch -q -D evil-src >>"$STEP_LOG" 2>&1
# реестр ресурсов — свой гейт `registry`: популяция gates check включает specs/resources.md,
# иначе владелец реестра одобрял бы собственную строку, а джоб sdd-gates молчал бы. owner — из документа, не литералом.
REG=SDD/specs/resources.md
ROWNER=$(awk '/^owner:/{sub(/^owner: */, ""); print; exit}' $REG); [ -n "$ROWNER" ] || { case "${E2E_LANG:-ru}" in ru) echo "  FAIL: owner не прочитан из $REG";; en) echo "  FAIL: could not read owner from $REG";; esac; fail=1; }
sed -i 's/^status: .*/status: in-review/' $REG && sdd validate --fix >>"$STEP_LOG"; git commit -q -am "реестр: in-review

spec: none" >>"$STEP_LOG" 2>&1 || refuse "commit реестр in-review не прошёл" "commit registry in-review failed"
sed -i 's/^status: .*/status: approved/' $REG && git add "$REG" >>"$STEP_LOG" 2>&1 || refuse "e2e: git add $REG не прошёл" "e2e: git add $REG failed"; git -c user.name="$ROWNER" -c user.email="$ROWNER@test" commit -q -m "gate registry: approved (owner)

spec: none" >>"$STEP_LOG" 2>&1 || refuse "commit реестр owner не прошёл" "commit registry owner failed"
sdd gates check --base "$GBASE" | grep -q "${E2E_GATE_OWNER} '$(echo "$ROWNER" | tr "[:upper:]" "[:lower:]")'"; rc=$?
expect "mr gates: реестр approved владельцем → нарушение, а не «гейтов 0»" "[ $rc -eq 0 ]" "mr gates: registry approved by owner triggers a violation"
git reset -q --hard "$GBASE"
sed -i 's/^status: .*/status: in-review/' $REG && sdd validate --fix >>"$STEP_LOG"; git commit -q -am "реестр: in-review

spec: none" >>"$STEP_LOG" 2>&1 || refuse "commit реестр in-review 2 не прошёл" "commit registry in-review 2 failed"
sed -i 's/^status: .*/status: approved/' $REG && git add "$REG" >>"$STEP_LOG" 2>&1 || refuse "e2e: git add $REG не прошёл" "e2e: git add $REG failed"; git -c user.name=reviewer -c user.email=reviewer@test commit -q -m "gate registry: approved

spec: none" >>"$STEP_LOG" 2>&1 || refuse "commit реестр ревьюером не прошёл" "commit registry reviewer failed"
sdd gates check --base "$GBASE" | tail -1; rc=${PIPESTATUS[0]}
expect "mr gates: реестр approved ревьюером → ок" "[ $rc -eq 0 ]" "mr gates: registry approved by reviewer passes"
sdd gates emit --base "$GBASE" | grep -q "spec_status spec:registry → approved"; rc=$?
expect "mr gates: emit по реестру — цель registry (не resources)" "[ $rc -eq 0 ]" "mr gates: emit uses registry as the registry target"
git reset -q --hard "$GBASE"
# приёмка gate4 командой: в режиме mr sdd approve отказывает, и без этой проверки
# статус done со снятой отметкой DoD проходил бы единственную серверную защиту молча. Секцию DONE демо-спеке добавляет
# сам шаг: у синтетической alpha её нет, а без неё проверять приёмку не на чем.
DOC=SDD/specs/feat-e2e-alpha/requirements.md
printf '\n## DONE (pass/fail критерии)\n\n- [ ] приёмка проверена прогоном\n' >> $DOC
sed -i 's/^status: .*/status: in-review/' $DOC
git commit -q --no-verify -am "alpha: секция DONE, in-review

spec: none" >>"$STEP_LOG" 2>&1 || refuse "commit alpha in-review не прошёл" "commit alpha in-review failed"
sed -i 's/^status: .*/status: approved/' $DOC
git -c user.name=reviewer -c user.email=reviewer@test commit -q --no-verify -am "gate2: approved

spec: none" >>"$STEP_LOG" 2>&1 || refuse "commit gate2 alpha не прошёл" "commit gate2 alpha failed"
sed -i 's/^status: .*/status: done/' $DOC
# Первая линия — хук. Граница истории копии — её init-коммит, поэтому свежий gate4 после неё судится, и коммит
# через хук обязан отказать: DoD не отмечен.
OUTPRE=$(git -c user.name=reviewer -c user.email=reviewer@test commit -q -am "gate4: done

spec: none" 2>&1); rc_pre=$?; printf '%s\n' "$OUTPRE" >>"$STEP_LOG"
expect "копия: pre-commit отказывает на свежем done без DoD" "[ $rc_pre -ne 0 ] && refused_with $rc_pre 1 \"\$OUTPRE\" '${E2E_ACCEPTANCE}'" "copy: pre-commit rejects new done without DoD"
# Вторая линия — тот же коммит мимо хука: его ловят серверная проверка и validate по рабочему дереву.
git -c user.name=reviewer -c user.email=reviewer@test commit -q --no-verify -am "gate4: done

spec: none" >>"$STEP_LOG" 2>&1 || refuse "commit gate4 alpha не прошёл" "commit gate4 alpha failed"
sdd gates check --base "$GBASE" 2>&1 | grep -q "${E2E_NO_DOD}"; rc=$?
expect "mr gates: done с неотмеченным DoD → нарушение приёмки, а не «нарушений 0»" "[ $rc -eq 0 ]" "mr gates: done with unchecked DoD triggers an acceptance violation"
VOUT=$(sdd validate 2>&1); rc_val=$?
echo "$VOUT" >>"$STEP_LOG"
echo "$VOUT" | grep -q "${E2E_ACCEPTANCE}"; named=$?
expect "копия: validate отказывает на свежем done без DoD" "[ $rc_val -eq 1 ] && [ $named -eq 0 ]" "copy: validate rejects new done without DoD"
git reset -q --hard HEAD~1
sed -i 's/^status: .*/status: done/' $DOC
git -c user.name=reviewer -c user.email=reviewer@test commit -q --no-verify -am "gate4: done

spec: none
Gate-Bypass: no-dod
Gate-Bypass: no-evidence" >>"$STEP_LOG" 2>&1 || refuse "commit gate4 с обходом не прошёл" "commit gate4 with bypass failed"
OUT=$(sdd gates check --base "$GBASE" 2>&1); rc=$?
expect "mr gates: обход Gate-Bypass (обе причины) принят и напечатан строками" "[ $rc -eq 0 ] && echo \"$OUT\" | grep -q '${E2E_BYPASS} no-dod' && echo \"$OUT\" | grep -q '${E2E_BYPASS} no-evidence'" "mr gates: Gate-Bypass accepted and shown for both reasons"
git reset -q --hard "$GBASE"
SDD_GATES_MODE=approvals sdd gates emit --base "$GBASE" | grep -q "${E2E_NOOP}"; rc=$?
expect "gates emit в режиме approvals — no-op (spec_status публикует sdd approve)" "[ $rc -eq 0 ]" "gates emit in approvals mode does nothing (sdd approve publishes spec_status)"
unset SDD_GATES_MODE   # шаг mr gates закончен — обратно в режим копии

step "две СОСЕДНИЕ задачи одной спеки в двух worktree → merge → [x] ставит интегратор (sdd task done) по сверке Lease: ↔ release(done)" "two adjacent tasks in separate worktrees of one specification: integrator marks [x] after merge using sdd task done to match Lease: with release(done)"
git add -A >>"$STEP_LOG" && git commit -q -m "journal (phase 5)" 2>&1 | grep -v "^warning" | tail -1
rm -rf ../wt-a ../wt-b; git worktree prune
git worktree add -q ../wt-a -b spec/feat-e2e-alpha/T-03 && git worktree add -q ../wt-b -b spec/feat-e2e-alpha/T-04 || refuse "worktree add failed"
# честный протокол: claim ДО коммита, трейлер Lease: в коммите кода, release(done) после
# Ответ координатора берётся ЦЕЛИКОМ и печатается при отказе: из одного `lease_id` утверждение упало бы
# словами «лиза не выдана», не называя ни держателя, ни пересечения, — и причину красного пришлось бы
# угадывать по стенному времени, а не читать в напечатанном ответе.
OUT_LT3=$(sdd coord --holder $A claim task:feat-e2e-alpha#T-03 --ttl 120)
LT3=$(printf '%s' "$OUT_LT3" | jq "print(d.get('lease_id',''))")
OUT_LT4=$(sdd coord --holder $B claim task:feat-e2e-alpha#T-04 --ttl 120)
LT4=$(printf '%s' "$OUT_LT4" | jq "print(d.get('lease_id',''))")
if [ -z "$LT3" ] || [ -z "$LT4" ]; then
  refuse "ПРЕДУСЛОВИЕ НЕ ВЫПОЛНЕНО: заявка отказана, ответ координатора целиком:" "PRECONDITION FAILED: claim rejected, full coordinator response:"
  printf '%s\n' "$OUT_LT3" "$OUT_LT4" | sed 's/^/    | /' >&2
fi
expect "lease'ы на T-03 (alice) и T-04 (bob) выданы" "[ -n '$LT3' ] && [ -n '$LT4' ]" "leases granted for T-03 (alice) and T-04 (bob)"
# Обратный знак к той же паре: суженный след РАЗРЕШАЕТ параллельность (выше), а заявка на ТОТ ЖЕ
# ресурс её запрещает — прямое пересечение заявленных ресурсов.
# Без этой половины харнесс доказывал бы только «замок защёлкивается», но не «ключ подходит».
SAME=$(sdd coord --holder $B claim task:feat-e2e-alpha#T-05 --ttl 60 | jq "print(d.get('ok'), (d.get('blocked_by') or [{}])[0].get('overlap'))")
expect "вторая заявка на ТОТ ЖЕ ресурс (cmp:e2e-leaf) отказана с blocked_by" "echo '$SAME' | grep -q 'False' && echo '$SAME' | grep -q 'cmp:e2e-leaf'" "second claim on the same resource (cmp:e2e-leaf) rejected with blocked_by"
case "${E2E_LANG:-ru}" in ru) echo "  отказ по пересечению: $SAME";; en) echo "  rejection due to overlap: $SAME";; esac
( cd ../wt-a && mkdir -p src && echo a > src/a.py && git add -A >>"$STEP_LOG" && SDD_HOLDER=$A git commit -q -m "T-03 code

spec: feat-e2e-alpha
Lease: $LT3" 2>&1 | grep -v "^warning" | tail -2 )
( cd ../wt-b && mkdir -p src && echo b > src/b.py && git add -A >>"$STEP_LOG" && SDD_HOLDER=$B git commit -q -m "T-04 code

spec: feat-e2e-alpha
Lease: $LT4" 2>&1 | grep -v "^warning" | tail -2 )
git merge -q --no-edit spec/feat-e2e-alpha/T-03 2>&1 | grep -v "^warning" | tail -2; m1=${PIPESTATUS[0]}
git merge -q --no-edit spec/feat-e2e-alpha/T-04 2>&1 | grep -v "^warning" | tail -2; m2=${PIPESTATUS[0]}
expect "оба merge без конфликтов" "[ $m1 -eq 0 ] && [ $m2 -eq 0 ]" "both branches merged without conflicts"
OUTT3=$(sdd task done feat-e2e-alpha#T-03 --check 2>&1); rc=$?; printf '%s\n' "$OUTT3" >>"$STEP_LOG"
expect "task done без release(done) в координации → отказ (--check, tasks.md не тронут)" "refused_with $rc 1 \"\$OUTT3\" '${E2E_RELEASE}' && ! grep -q '^- \[x\] T-03 ' SDD/specs/feat-e2e-alpha/tasks.md" "task done rejects missing release(done) in coordination (--check leaves tasks.md unchanged)"
sdd coord --holder $A release "$LT3" --outcome done >>"$STEP_LOG"; sdd coord --holder $B release "$LT4" --outcome done >>"$STEP_LOG"
sdd task done feat-e2e-alpha#T-03 | tail -1; sdd task done feat-e2e-alpha#T-04 | tail -1
expect "task done по сверке Lease: коммита с release(done) → [x] T-03/T-04" "grep -q '^- \[x\] T-03 ' SDD/specs/feat-e2e-alpha/tasks.md && grep -q '^- \[x\] T-04 ' SDD/specs/feat-e2e-alpha/tasks.md" "task done matches commit Lease: with release(done) and marks T-03/T-04 [x]"
# негативный ритуал: код закоммичен без Lease:, затем claim → release(done) за секунды → отказ.
# При require_lease = true такой коммит рождается только через --no-verify — сверка task done ловит его и там.
mkdir -p src && echo c > src/c.py && git add -A >>"$STEP_LOG" && git commit -q --no-verify -m "T-05 code (без lease)

spec: feat-e2e-alpha" 2>&1 | grep -v "^warning" | tail -1
LT5=$(claim_lease $A task:feat-e2e-alpha#T-05 60); sdd coord --holder $A release "$LT5" --outcome done >>"$STEP_LOG"
OUT5=$(sdd task done feat-e2e-alpha#T-05 2>&1); rc=$?
expect "ритуал claim→release без Lease: в коммите → отказ «lease-трейлер не найден»" "[ $rc -eq 1 ] && echo \"\$OUT5\" | grep -q '${E2E_LEASE}' && echo \"\$OUT5\" | grep -q \"$LT5\"" "claim and release without Lease: in commit rejected for missing lease trailer"
sdd task done feat-e2e-alpha#T-05 --force | tail -1; rc=$?
expect "task done --force: отметка + строка в journal (lease-трейлер не найден)" "grep -q 'task done --force T-05: ${E2E_JLEASE}' SDD/specs/feat-e2e-alpha/journal.md" "task done --force: checked off and recorded missing lease trailer in journal"
sdd task done feat-e2e-alpha#T-05 --undo >>"$STEP_LOG" 2>&1; rcu=$?
expect "tasks.md: ровно два [x] и без дублей" "[ $rcu -eq 0 ] && [ \$(grep -c '^- \[x\] ' SDD/specs/feat-e2e-alpha/tasks.md) -eq 2 ] && [ \$(grep -c '^- \[x\] T-0[34] ' SDD/specs/feat-e2e-alpha/tasks.md) -eq 2 ] && [ \$(grep -c '^- \[.\] T-03 ' SDD/specs/feat-e2e-alpha/tasks.md) -eq 1 ] && [ -z \"\$(grep -oE '^- \[.\] T-[0-9]+' SDD/specs/feat-e2e-alpha/tasks.md | sed 's/.*T-/T-/' | sort | uniq -d)\" ]" "tasks.md: exactly two [x] marks, no duplicates"
GL=$(git log --oneline 2>>"$STEP_LOG"); rcgl=$?
expect "journal: строки обоих коммитов дописаны task done (в ветках journal-коммитов не было)" "[ $rcgl -eq 0 ] && grep -c 'T-0[34] code' SDD/specs/feat-e2e-alpha/journal.md | grep -q 2 && echo \"\$GL\" | grep -q 'T-04 code' && ! echo \"\$GL\" | grep -q 'journal T-0'" "journal: task done appended both commit records, branches had no journal commits"
sdd validate | tail -1
expect "validate чист после интеграции" "sdd validate >>"$STEP_LOG" 2>&1" "validate clean after integration"
git worktree remove --force ../wt-a >>"$STEP_LOG" 2>&1; git worktree remove --force ../wt-b >>"$STEP_LOG" 2>&1

step "цепочка holder'а: alice завершает T-01/T-02 до merge → T-03 (deps T-01, T-02) в её chain_ready, у bob — deps_open; ветка от своей ветки; интегратор мержит цепочку" "holder chain: alice completes T-01/T-02 before merge, T-03 enters her chain_ready and remains deps_open for bob. Integrator merges stacked branches"
sdd coord --holder $B release "$LEASE_B" --outcome abandoned >>"$STEP_LOG" 2>&1      # bob отдаёт infra#T-01, если lease ещё жив
git add -A >>"$STEP_LOG"; git commit -q -m "before chain" >>"$STEP_LOG" 2>&1
rm -rf ../wt-e ../wt-f; git worktree prune
git worktree add -q ../wt-e -b spec/infra-e2e-beta/T-01 || refuse "worktree add failed"
LC1=$(claim_lease $A task:infra-e2e-beta#T-01 120)
( cd ../wt-e && mkdir -p deploy && echo one > deploy/one.yml && git add -A >>"$STEP_LOG" && SDD_HOLDER=$A git commit -q -m "T-01 code

spec: infra-e2e-beta
Lease: $LC1" 2>&1 | grep -v "^warning" | tail -2 )
sdd coord --holder $A release "$LC1" --outcome done >>"$STEP_LOG"
LC2=$(claim_lease $A task:infra-e2e-beta#T-02 120)
( cd ../wt-e && echo two > deploy/two.md && git add -A >>"$STEP_LOG" && SDD_HOLDER=$A git commit -q -m "T-02 code

spec: infra-e2e-beta
Lease: $LC2" 2>&1 | grep -v "^warning" | tail -2 )
sdd coord --holder $A release "$LC2" --outcome done >>"$STEP_LOG"
expect "alice: T-01 и T-02 завершены до merge (completed, не [x])" "[ -n '$LC1' ] && [ -n '$LC2' ] && grep -q '^- \[ \] T-01 ' SDD/specs/infra-e2e-beta/tasks.md && grep -q '^- \[ \] T-02 ' SDD/specs/infra-e2e-beta/tasks.md && ! grep -q '^- \[x\] T-0[12] ' SDD/specs/infra-e2e-beta/tasks.md" "alice: T-01 and T-02 completed before merge (completed, unchecked)"
CH=$(sdd coord --holder $A ready --spec infra-e2e-beta | jq "print(' '.join(c['target'] for c in d['chain_ready']))")
CHON=$(sdd coord --holder $A ready --spec infra-e2e-beta | jq "print(' '.join(d['chain_ready'][0]['chain_on']) if d['chain_ready'] else '')")
BB=$(sdd coord --holder $B ready --spec infra-e2e-beta | jq "print(' '.join(e['target'] for e in d['excluded'] if e['reason'] == 'deps_open'))")
BC=$(chain_ready_of $B infra-e2e-beta); rcbc=$?
expect "alice: T-03 в chain_ready (chain_on = T-01 T-02), в candidates её нет" "[ '$CH' = 'task:infra-e2e-beta#T-03' ] && [ '$CHON' = 'task:infra-e2e-beta#T-01 task:infra-e2e-beta#T-02' ]" "alice: T-03 in chain_ready (chain_on = T-01 T-02), absent from candidates"
expect "bob: T-03 остаётся deps_open, chain_ready пуст" "echo '$BB' | grep -q 'infra-e2e-beta#T-03' && [ $rcbc -eq 0 ] && [ -z '$BC' ]" "bob: T-03 still deps_open, chain_ready empty"
ST=$(sdd coord --holder $A status | jq "print(d.get('chain_ready'), d.get('ready_now'))")
expect "status: chain_ready=1, ready_now=True" "[ '$ST' = '1 True' ]"
# закрытие цепочки самим holder'ом: claim T-02 → release(abandoned) снимает свою completed → T-03 уходит из chain_ready
LX=$(claim_lease $A task:infra-e2e-beta#T-02 60)
OUTX=$(sdd coord --holder $A release "$LX" --outcome abandoned)
CH2=$(chain_ready_of $A infra-e2e-beta); rcch2=$?
expect "release(abandoned) своей цели: completed_cleared=true, T-03 ушёл из chain_ready" "echo '$OUTX' | grep -q 'completed_cleared\": true' && [ $rcch2 -eq 0 ] && [ -z '$CH2' ]" "release(abandoned) on own target: completed_cleared=true, T-03 leaves chain_ready"
# чужой abandoned не снимает completed alice: bob берёт T-01 и бросает
LZ=$(claim_lease $B task:infra-e2e-beta#T-01 60)
OUTZ=$(sdd coord --holder $B release "$LZ" --outcome failed)
expect "release(failed) чужой цели: completed alice не тронута (completed_cleared=false)" "echo '$OUTZ' | grep -q 'completed_cleared\": false'" "release(failed) on another holder’s target preserves alice’s completed marker (completed_cleared=false)"
# возобновление: alice снова release(done) T-02 (коммит с прежним Lease: уже есть — done_lease_ids примет любой из release'ов)
LY=$(claim_lease $A task:infra-e2e-beta#T-02 60); sdd coord --holder $A release "$LY" --outcome done >>"$STEP_LOG"
CH3=$(sdd coord --holder $A ready --spec infra-e2e-beta | jq "print(' '.join(c['target'] for c in d['chain_ready']))")
expect "после повторного release(done) T-03 снова в chain_ready" "[ '$CH3' = 'task:infra-e2e-beta#T-03' ]" "repeating release(done) returns T-03 to chain_ready"
# продолжение цепочки: T-03 — ветка от СВОЕЙ ветки T-01 (в ней уже T-01 и T-02), Lease: своей задачи в коммите
LC3=$(claim_lease $A task:infra-e2e-beta#T-03 120)
expect "claim T-03 по цепочке → lease выдан" "[ -n '$LC3' ]" "chain claim T-03 granted"
git worktree add -q ../wt-f -b spec/infra-e2e-beta/T-03 spec/infra-e2e-beta/T-01 || refuse "worktree add failed"
( cd ../wt-f && echo three > deploy/three.md && git add -A >>"$STEP_LOG" && SDD_HOLDER=$A git commit -q -m "T-03 code

spec: infra-e2e-beta
Lease: $LC3" 2>&1 | grep -v "^warning" | tail -2 )
sdd coord --holder $A release "$LC3" --outcome done >>"$STEP_LOG"
git merge -q --no-edit spec/infra-e2e-beta/T-03 2>&1 | grep -v "^warning" | tail -2; m3=${PIPESTATUS[0]}
expect "merge ветки цепочки (задачи T-01 + T-02 + T-03) без конфликтов" "[ $m3 -eq 0 ]" "merged the branch for all three tasks without conflicts"
for t in T-01 T-02 T-03; do sdd task done infra-e2e-beta#$t | tail -1; done
expect "task done по сверке Lease: для всех трёх задач цепочки → [x]" "[ \$(grep -c '^- \[x\] T-0[123] ' SDD/specs/infra-e2e-beta/tasks.md) -eq 3 ]" "task done matched Lease: for all three tasks and marked [x]"
CH4=$(chain_ready_of $A infra-e2e-beta); rcch4=$?
expect "после [x] цепочка закрыта штатно: chain_ready пуст, зависимые от T-03 — обычные кандидаты" "[ $rcch4 -eq 0 ] && [ -z '$CH4' ]" "after [x] chain closed normally, chain_ready empty and dependents of T-03 ordinary candidates"
git worktree remove --force ../wt-e >>"$STEP_LOG" 2>&1; git worktree remove --force ../wt-f >>"$STEP_LOG" 2>&1

step "sdd integrate ставит отметку и обновляет журнал, после push интегратор отправляет merged" "sdd integrate marks the task and updates the journal, then the integrator emits merged after push"
git add -A >>"$STEP_LOG"; git commit -q -m "before integrate" >>"$STEP_LOG" 2>&1
rm -rf ../wt-g ../wt-h; git worktree prune
git worktree add -q ../wt-g -b spec/feat-e2e-alpha/T-06 || refuse "worktree add failed"
LI6=$(claim_lease $A task:feat-e2e-alpha#T-06 120)
( cd ../wt-g && mkdir -p src && echo six > src/six.py && git add -A >>"$STEP_LOG" && SDD_HOLDER=$A git commit -q -m "T-06 code

spec: feat-e2e-alpha
Lease: $LI6" 2>&1 | grep -v "^warning" | tail -2 )
sdd coord --holder $A release "$LI6" --outcome done >>"$STEP_LOG"
git worktree add -q ../wt-h -b spec/feat-e2e-alpha/T-07 || refuse "worktree add failed"
LI7=$(claim_lease $A task:feat-e2e-alpha#T-07 60)
( cd ../wt-h && mkdir -p src && echo seven > src/seven.py && git add -A >>"$STEP_LOG" && SDD_HOLDER=$A git commit -q -m "T-07 code

spec: feat-e2e-alpha
Lease: $LI7" 2>&1 | grep -v "^warning" | tail -2 )
# T-07 намеренно БЕЗ release(done): integrate её ветки должен дать skipped, а не отметку
# The fixture has a bare origin. Local marks must precede the push, shared events must follow it.
confirm_remote(){
  local sha
  printf '%s\n' "$2" >>"$STEP_LOG"
  [ "$1" -eq 3 ] || return 1
  sha=$(printf '%s\n' "$2" | jq "assert d['coord']=='awaiting_push' and d['event'] is None; print(d['merge_commit'])") || return 1
  [ "$(git remote get-url --push origin)" = "$E2E_REMOTE" ] || return 1
  git push -q origin main >>"$STEP_LOG" 2>&1 || return 1
  sdd integrate --post-merge "$sha"
}
integrate_remote(){
  local out
  out=$(sdd integrate "$@")
  confirm_remote "$?" "$out"
}
T0=$(python -c "import time; print(time.time())")
OUTI=$(sdd integrate spec/feat-e2e-alpha/T-06); rci=$?
OUTI=$(confirm_remote "$rci" "$OUTI"); rci=$?
DTI=$(python -c "import time; print(f'{time.time() - $T0:.3f}')")
expect "integrate T-06: rc=0, [x] по сверке Lease:, событие merged (cursor)" "[ $rci -eq 0 ] && grep -q '^- \[x\] T-06 ' SDD/specs/feat-e2e-alpha/tasks.md && echo \"\$OUTI\" | grep -q '\"cursor\"'" "integrate T-06: rc=0, [x] after matching Lease:, merged event (cursor)"
expect "integrate: итоговая строка в journal + строки коммитов (journal_sync), дерево чистое" "grep -q 'integrate spec/feat-e2e-alpha/T-06 → main: T-06' SDD/specs/feat-e2e-alpha/journal.md && grep -q 'T-06 code' SDD/specs/feat-e2e-alpha/journal.md && [ -z \"\$(git status --porcelain)\" ]" "integrate: final journal entry and commit records (journal_sync), clean tree"
DOCSC=$(git log --format=%H --grep="^integrate: spec/feat-e2e-alpha/T-06" -n 1)
DOCSB=$(git log -1 --format=%B "$DOCSC" 2>>"$STEP_LOG"); rcdb=$?
expect "docs-коммит интегратора принят commit-msg без spec:/Lease: (require_lease не мешает интеграции)" "[ -n \"$DOCSC\" ] && [ $rcdb -eq 0 ] && echo \"\$DOCSB\" | grep -q '^integrate: spec/feat-e2e-alpha/T-06' && ! echo \"\$DOCSB\" | grep -q 'Lease:'" "commit-msg accepted integrator’s docs commit without spec:/Lease: (require_lease allows integration)"
e2e_term E2E_INTEGRATE_0 "Один прогон, поскольку слияние не повторить. Замер включает слияние, push и подтверждение" "One run because the merge cannot be repeated. Timing includes merge, push and confirmation"
e2e_term E2E_INTEGRATE_1 "население замера — склонированный ЖИВОЙ корпус, и он растёт: время шага зависит от корпуса — числа спек и их содержимого, — поэтому порог на этом населении не измеримая величина" "The cloned live corpus grows. Timing depends on specification count and content, so a fixed threshold is inapplicable"
budget_report "sdd integrate T-06" "$DTI" 1 5 "$E2E_INTEGRATE_0" "$E2E_INTEGRATE_1"
OUTJ=$(integrate_remote spec/feat-e2e-alpha/T-07); rcj=$?
expect "integrate ветки без release(done): merge ок, lease в skipped (no_release), [x] не поставлен" "[ $rcj -eq 0 ] && echo \"\$OUTJ\" | grep -q 'no_release' && ! grep -q '^- \[x\] T-07 ' SDD/specs/feat-e2e-alpha/tasks.md" "integrate branch without release(done): merged, lease skipped (no_release), still unchecked"
OUTK=$(sdd integrate spec/feat-e2e-alpha/T-06 2>>"$STEP_LOG"); rck=$?; printf '%s\n' "$OUTK" >>"$STEP_LOG"
expect "повторный integrate той же ветки → already merged (rc=1)" "refused_with $rck 1 \"\$OUTK\" 'already merged'" "repeating integrate on the same branch gives already merged (rc=1)"
MEV=$(sdd coord --holder $A changes --cursor 0 --limit 500 | jq "print(sum(1 for e in d['events'] if e['kind'] == 'merged'))")
expect "changes(): оба события merged (задача T-06 и ветка T-07 с пустыми targets)" "[ '$MEV' = '2' ]" "changes(): both merged events (task T-06 and branch T-07 with empty targets)"
# A remote requires a verified pending event. Retry the original merge to recover its cursor.
C6=$(echo "$OUTI" | jq "print(d['event']['cursor'])")
OUTE=$(sdd integrate --emit-only spec/feat-e2e-alpha/T-06); rce=$?
expect "--emit-only без сохранённого события требует --post-merge" "[ $rce -eq 1 ] && echo \"\$OUTE\" | grep -q -- '--post-merge'" "--emit-only without a saved event requires --post-merge"
M6=$(echo "$OUTI" | jq "print(d['merge_commit'])")
OUT6=$(sdd integrate --post-merge "$M6"); rc6=$?
CE=$(echo "$OUT6" | jq "print(d['event']['cursor'])")
expect "повтор T-06 возвращает прежний cursor" "[ $rc6 -eq 0 ] && [ -n '$C6' ] && [ '$C6' = '$CE' ]" "retrying T-06 returns the original cursor"
MEV2=$(sdd coord --holder $A changes --cursor 0 --limit 500 | jq "print(sum(1 for e in d['events'] if e['kind'] == 'merged'))")
expect "повторы не создали дубль события" "[ '$MEV2' = '$MEV' ]" "retries emitted no duplicate"
# task done --check из подкаталога видит те же коммиты (PYTHONPATH — код этой копии, не соседний чекаут)
( cd sddcp && PYTHONPATH="$SCR" python -m sddcp task done feat-e2e-alpha#T-06 --check >>"$STEP_LOG" 2>&1 ); rcs=$?
expect "task done --check из подкаталога → OK (path-половина не зависит от cwd)" "[ $rcs -eq 0 ]" "task done --check from a subdirectory succeeds (path check independent of cwd)"
# чужая точка обзора: dry-run из worktree wt-h (ветка T-07, создана до merge T-06, HEAD отстаёт от main)
OUTFX=$( cd ../wt-h && PYTHONPATH="$SCR" python -m sddcp integrate spec/feat-e2e-alpha/T-06 --dry-run 2>>"$STEP_LOG" )
expect "dry-run с чужого чекаута: влитая ветка распознана как влитая (проверка против main, не HEAD)" "echo \"\$OUTFX\" | grep -q 'already merged'" "dry-run from another checkout recognizes merged branch by checking main"
rm -rf ../wt-x; git worktree add -q ../wt-x -b spec/feat-e2e-alpha/T-99 main || refuse "worktree add failed"
# Лиза здесь ЧУЖАЯ по отношению к дереву, но НАСТОЯЩАЯ: вымышленный id (например
# 99999999-9999-4999-8999-999999999999) не проходит commit-msg —
# живость спрашивается у координации. Берём живую лизу B и коммитим с её holder'ом: именно так эта
# история и выглядит в жизни — коммит сделал ДРУГОЙ агент в своём дереве. Трейлер `spec:` называет спеку
# ЭТОЙ лизы: предмет здесь — чужой ЧЕКАУТ, а не чужая спека, и `integrate` считает
# коммиты и лизы по трейлерам, с именем ветки их не сверяя, поэтому утверждение ниже не меняется.
LFX=$(claim_lease $B task:infra-e2e-beta#T-02 300)
( cd ../wt-x && echo nine > src/nine9.py && git add -A >>"$STEP_LOG" && SDD_HOLDER=$B git commit -q -m "T-99 code

spec: infra-e2e-beta
Lease: $LFX" 2>&1 | grep -v "^warning" | tail -1 )
# ветка T-99 создана от актуального main; чекаут wt-h на ветке T-07 отстаёт — с HEAD.. коммиты main выглядели бы коммитами ветки
OUTFY=$( cd ../wt-h && PYTHONPATH="$SCR" python -m sddcp integrate spec/feat-e2e-alpha/T-99 --dry-run 2>>"$STEP_LOG" )
NFY=$(echo "$OUTFY" | jq "print(len(d['commits']), len(d['leases']))")
expect "dry-run с чужого чекаута: коммиты ветки — только свои (1 коммит, 1 lease), чужих лиз main нет" "[ '$NFY' = '1 1' ]" "dry-run from another checkout counts only branch commits (1 commit, 1 lease), excluding leases from main"
git worktree remove --force ../wt-x >>"$STEP_LOG" 2>&1; git branch -q -D spec/feat-e2e-alpha/T-99 >>"$STEP_LOG" 2>&1
sdd coord --holder $B release "$LFX" --outcome abandoned >>"$STEP_LOG" 2>&1
sdd coord --holder $A release "$LI7" --outcome abandoned >>"$STEP_LOG" 2>&1
git worktree remove --force ../wt-g >>"$STEP_LOG" 2>&1; git worktree remove --force ../wt-h >>"$STEP_LOG" 2>&1

step "пост-merge половина: merge «кнопкой» → sdd integrate --post-merge — тот же результат, что у sdd integrate; повтор — «уже сделано»" "post-merge: sdd integrate --post-merge after merging in the UI gives the same result as sdd integrate. Repeating reports completion"
git add -A >>"$STEP_LOG"; git commit -q -m "before post-merge step" >>"$STEP_LOG" 2>&1
rm -rf ../wt-p; git worktree prune
git worktree add -q ../wt-p -b spec/feat-e2e-alpha/T-02 || refuse "worktree add failed"
LP2=$(claim_lease $A task:feat-e2e-alpha#T-02 120)
( cd ../wt-p && mkdir -p src && echo p2 > src/p2.py && git add -A >>"$STEP_LOG" && SDD_HOLDER=$A git commit -q -m "T-02 code

spec: feat-e2e-alpha
Lease: $LP2" 2>&1 | grep -v "^warning" | tail -1 )
sdd coord --holder $A release "$LP2" --outcome done >>"$STEP_LOG"
git merge -q --no-ff --no-edit spec/feat-e2e-alpha/T-02 2>&1 | grep -v "^warning" | tail -1   # «кнопка Merge»: merge без sdd integrate
MSHA=$(git rev-parse HEAD)
OUTP=$(integrate_remote --post-merge "$MSHA"); rcp=$?
expect "post-merge: [x] T-02 по Lease:, docs-коммит поверх merge-коммита, событие merged (cursor)" "[ $rcp -eq 0 ] && grep -q '^- \[x\] T-02 ' SDD/specs/feat-e2e-alpha/tasks.md && echo \"\$OUTP\" | grep -q '\"post_merge\": true' && echo \"\$OUTP\" | grep -q '\"cursor\"' && [ \"\$(git rev-parse HEAD^)\" = \"$MSHA\" ]" "post-merge: T-02 [x] matches Lease:, docs commit after merge commit, merged event (cursor)"
expect "post-merge: строка журнала той же формы, что у sdd integrate" "grep -q 'integrate spec/feat-e2e-alpha/T-02 → main: T-02' SDD/specs/feat-e2e-alpha/journal.md" "post-merge journal entry has the same format as sdd integrate"
HP=$(git rev-parse HEAD); OUTP2=$(sdd integrate --post-merge "$MSHA"); rcp2=$?
expect "post-merge повтор по тому же merge: rc 0, nothing «уже сделано», HEAD не сдвинулся" "[ $rcp2 -eq 0 ] && echo \"\$OUTP2\" | grep -q '\"nothing\"' && [ \"\$(git rev-parse HEAD)\" = \"$HP\" ]" "post-merge repeated on same merge: rc 0, nothing to do, HEAD unchanged"
MEVP=$(sdd coord --holder $A changes --cursor 0 --limit 500 | jq "print(sum(1 for e in d['events'] if e['kind'] == 'merged' and (e.get('payload') or {}).get('merge_commit') == '$MSHA'))")
expect "post-merge повтор: одно событие merged на этот merge (дедуп по ключу merged:<sha>)" "[ '$MEVP' = '1' ]" "post-merge repeated: one merged event per merge (deduplication by merged:<sha>)"
OUTP3=$(sdd integrate --post-merge "$(git rev-parse HEAD)" 2>>"$STEP_LOG"); rcp3=$?; printf '%s\n' "$OUTP3" >>"$STEP_LOG"
expect "post-merge на не-merge-коммите (docs-коммит бота/интегратора) → rc 2, ничего не сделано" "refused_with $rcp3 2 \"\$OUTP3\" '\"not_merge\": true' && [ \"\$(git rev-parse HEAD)\" = \"$HP\" ]" "post-merge on ordinary bot/integrator docs commit exits 2 and changes nothing"
git worktree remove --force ../wt-p >>"$STEP_LOG" 2>&1

step "sdd sync: агент забирает merge интегратора (merged_mine + курсор), повторный sync пуст, lease_lost по истечении TTL" "sdd sync: agent receives merge (merged_mine + cursor), repeat empty, lease_lost after TTL expiry"
git add -A >>"$STEP_LOG"; git commit -q -m "before sync step" >>"$STEP_LOG" 2>&1
rm -rf ../wt-s ../wt-t; git worktree prune
git worktree add -q ../wt-s -b spec/feat-e2e-alpha/T-08 || refuse "worktree add failed"
syncB(){ ( cd ../wt-s && SDD_HOLDER=$B PYTHONPATH="$SCR" python -m sddcp sync "$@" 2>>"$STEP_LOG" ); }
LS8=$(claim_lease $B task:feat-e2e-alpha#T-08 120)
OUT1=$(syncB --limit 5); rc1=$?
C1=$(echo "$OUT1" | jq "print(d['next_cursor'])")
expect "первый sync: rc=0, курсор читателя создан, first_run (хвост истории, а не вся стена)" "[ $rc1 -eq 0 ] && [ -f ../wt-s/.sdd/cursor ] && echo \"\$OUT1\" | grep -q '\"first_run\": true'" "first sync: rc=0, reader cursor created, first_run returns recent history"
# интегратор мержит СОСЕДНЮЮ задачу той же спеки: для B это чужая ветка, но своя спека
git worktree add -q ../wt-t -b spec/feat-e2e-alpha/T-09 || refuse "worktree add failed"
LS9=$(claim_lease $A task:feat-e2e-alpha#T-09 120)
( cd ../wt-t && mkdir -p src && echo nine > src/nine.py && git add -A >>"$STEP_LOG" && SDD_HOLDER=$A git commit -q -m "T-09 code

spec: feat-e2e-alpha
Lease: $LS9" 2>&1 | grep -v "^warning" | tail -1 )
sdd coord --holder $A release "$LS9" --outcome done >>"$STEP_LOG"
integrate_remote spec/feat-e2e-alpha/T-09 >>"$STEP_LOG" 2>&1 || refuse "Не удалось подтвердить spec/feat-e2e-alpha/T-09" "Could not confirm spec/feat-e2e-alpha/T-09"
OUT2=$(syncB --limit 20); rc2=$?
C2=$(echo "$OUT2" | jq "print(d['next_cursor'])")
expect "после integrate: merged_mine о моей спеке, ff-merge подтянул main в ветку, курсор сдвинулся, rc=0" "[ $rc2 -eq 0 ] && echo \"\$OUT2\" | grep -q 'merged_mine' && echo \"\$OUT2\" | grep -q '\"to\":' && python -c \"import sys; sys.exit(0 if $C2 > $C1 else 1)\"" "after integrate: merged_mine for my specification, fast-forward brought main into branch, cursor advanced, rc=0"
T0S=$(python -c "import time; print(time.time())")
OUT3=$(syncB --limit 20); rc3=$?
DTS=$(python -c "import time; print(f'{time.time() - $T0S:.3f}')")
N3=$(echo "$OUT3" | jq "print(len(d['events']), len(d['warnings']))")
expect "повторный sync: событий и предупреждений нет, мержить нечего, rc=0" "sync_ran $rc3 \"\$OUT3\" 0 && [ '$N3' = '0 0' ] && echo \"\$OUT3\" | grep -q '\"merged\": null'" "repeat sync: no events, warnings or merges pending, rc=0"
e2e_term E2E_SYNC_0 "sdd sync без новых событий" "sdd sync with no new events"
e2e_term E2E_SYNC_1 "пустая лента: события уже доставлены, мержить нечего" "empty stream: all events delivered, nothing to merge"
measure "$E2E_SYNC_0" 2 "${SDD_E2E_BUDGET_RUNS:-3}" "$E2E_SYNC_1" -- syncB --limit 20
# НЕГАТИВНЫЙ: агент «завис» дольше TTL — лиза истекла, цель исчезла из list()/ready(); ожидание берётся из ветки задачи
sdd coord --holder $B release "$LS8" --outcome abandoned >>"$STEP_LOG" 2>&1
sdd coord --holder $B claim task:feat-e2e-alpha#T-08 --ttl 5 >>"$STEP_LOG"
sleep 7
OUT4=$(syncB --limit 20); rc4=$?
expect "истёк TTL: lease_lost по ветке spec/…/T-08 и rc 3 — агент обязан остановиться" "[ $rc4 -eq 3 ] && echo \"\$OUT4\" | grep -q 'lease_lost'" "TTL expired: lease_lost on spec/…/T-08 and rc 3 — agent must stop"
LS8C=$(claim_lease $B task:feat-e2e-alpha#T-08 60)
sdd coord --holder $B release "$LS8C" --outcome done >>"$STEP_LOG"
OUT5=$(syncB --limit 20); rc5=$?
expect "после release(done) ветка ждёт merge, а не «потеряна»: lease_lost нет, rc=0" "sync_ran $rc5 \"\$OUT5\" 0 && ! echo \"\$OUT5\" | grep -q 'lease_lost'" "after release(done) branch awaits merge without lease_lost, rc=0"
# чужая закрытая задача в проектном completed не делает спеку моей,
# и та же ситуация со СВОЕЙ закрытой задачей сигнал даёт — пара «молчит / звучит» на одном сценарии
C="local/e2e/carol/claude/3"
syncC(){ ( cd ../wt-c && SDD_HOLDER=$C PYTHONPATH="$SCR" python -m sddcp sync --no-merge "$@" 2>>"$STEP_LOG" ); }
emit_merged(){   # <ветка> <цель> <ключ> → печатает cursor события merged; код — код публикации
  PYTHONPATH="$SCR" python - "$1" "$2" "$3" <<'PYE' 2>>"$STEP_LOG"
import sys
from sddcp.coord.service import CoordService
branch, target, key = sys.argv[1], sys.argv[2], sys.argv[3]
svc = CoordService.from_env(holder="local/e2e/alice/claude/1")
out = svc.emit("merged", "branch:" + branch,
               {"branch": branch, "targets": [target], "leases": [], "commits": [], "skipped": []},
               idempotency_key=key)
print(out["cursor"])
PYE
}
# Событие по своему cursor видно в ленте: changes от cursor-1 с лимитом 1 отдаёт именно его. Без этого пара
# «молчит / звучит» могла бы молчать оттого, что событие не опубликовано, а не оттого, что оно чужое.
merged_in_changes(){   # <cursor> <ветка> → 0, если changes по этому cursor отдаёт событие merged этой ветки
  sdd coord --holder "$A" changes --cursor "$(( $1 - 1 ))" --limit 1 2>>"$STEP_LOG" \
    | jq "e = (d.get('events') or [{}])[0]; sys.exit(0 if e.get('kind') == 'merged' and e.get('target') == 'branch:$2' else 1)"; }
git worktree add -q ../wt-c -b review/carol-probe || refuse "worktree add failed"   # ветка не spec/… — своих ожиданий нет
# Предусловия пары утверждены до отрицательной половины: заявки выданы, release принят, события опубликованы и видны
# в ленте, первый sync исполнился. Иначе молчание про чужую задачу ничего не доказывает.
LF=$(claim_lease $A task:feat-conf-foreign#T-01 60)
RLF=$(sdd coord --holder $A release "$LF" --outcome done 2>>"$STEP_LOG"); rcrlf=$?     # закрыла alice: запись в ПРОЕКТНОМ completed
MC2=$(emit_merged spec/feat-conf-foreign/T-02 task:feat-conf-foreign#T-02 "$SDD_PROJECT-m2"); rcm2=$?
OUTC0=$(syncC --limit 50); rcs0=$?                                                        # первый запуск: курсор карола
OUTF=$(claim_lease $A task:feat-conf-foreign#T-03 60)
ROUTF=$(sdd coord --holder $A release "$OUTF" --outcome done 2>>"$STEP_LOG"); rcroutf=$?
MC4=$(emit_merged spec/feat-conf-foreign/T-04 task:feat-conf-foreign#T-04 "$SDD_PROJECT-m4"); rcm4=$?
printf '%s\n' "$RLF" "$ROUTF" "$OUTC0" >>"$STEP_LOG"
expect "пара: заявки T-01 и T-03 выданы — lease_id вида uuid" "printf '%s' '$LF' | grep -qE '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$' && printf '%s' '$OUTF' | grep -qE '^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$'" "pair: T-01 and T-03 claims granted with UUID lease_id"
expect "пара: release(done) обеих заявок — код 0, ok" "[ $rcrlf -eq 0 ] && [ $rcroutf -eq 0 ] && printf '%s' \"\$RLF\" | grep -q '\"ok\": true' && printf '%s' \"\$ROUTF\" | grep -q '\"ok\": true'" "pair: release(done) on both claims returned 0 and ok"
expect "пара: merged T-02 и T-04 видны в changes, первый sync карола исполнился" "[ $rcm2 -eq 0 ] && [ $rcm4 -eq 0 ] && merged_in_changes '$MC2' spec/feat-conf-foreign/T-02 && merged_in_changes '$MC4' spec/feat-conf-foreign/T-04 && sync_ran $rcs0 \"\$OUTC0\" 0" "pair: changes shows merged T-02 and T-04, carol’s initial sync completed"
OUT6=$(syncC --limit 50); rc6=$?
expect "чужая закрытая задача той же спеки не делает merged_mine" "sync_ran $rc6 \"\$OUT6\" 0 && ! echo \"\$OUT6\" | grep -q 'merged_mine'" "another holder’s closed task in the same specification does not trigger merged_mine"
LM=$(claim_lease $C task:feat-conf-foreign#T-05 60)
sdd coord --holder $C release "$LM" --outcome done >>"$STEP_LOG"      # та же ситуация, но закрыл САМ carol
emit_merged spec/feat-conf-foreign/T-06 task:feat-conf-foreign#T-06 "$SDD_PROJECT-m6" >>"$STEP_LOG"
OUT7=$(syncC --limit 50); rc7=$?
expect "своя закрытая задача той же спеки merged_mine даёт — проверка чувствительности пары" "[ $rc7 -eq 0 ] && echo \"\$OUT7\" | grep -q 'merged_mine'" "own closed task in the same specification triggers merged_mine — sensitivity check"
# первый sync в проекте с историей короче --limit — всё доставлено, resync нет, rc 0
FRESH="$SDD_PROJECT-fresh"
for i in 1 2 3; do SDD_PROJECT=$FRESH sdd coord emit decision --target "ADR-fresh-$i" --summary probe >>"$STEP_LOG" 2>&1; done
rm -f ../wt-c/.sdd/cursor
OUT8=$( cd ../wt-c && SDD_PROJECT=$FRESH SDD_HOLDER=$C PYTHONPATH="$SCR" python -m sddcp sync --no-merge --limit 50 2>>"$STEP_LOG" ); rc8=$?
N8=$(echo "$OUT8" | jq "print(len(d['events']), d.get('first_run'))")
expect "первый sync в свежем проекте: события доставлены, resync нет, rc=0" "sync_ran $rc8 \"\$OUT8\" 0 && [ '$N8' = '3 True' ] && ! echo \"\$OUT8\" | grep -q 'resync'" "first sync in a new project: events delivered without resync, rc=0"
git worktree remove --force ../wt-c >>"$STEP_LOG" 2>&1
git worktree remove --force ../wt-s >>"$STEP_LOG" 2>&1; git worktree remove --force ../wt-t >>"$STEP_LOG" 2>&1

step "sdd remark между ДВУМЯ личностями: ревьюер → автор, сигнал живёт до resolve, повтор отклонён; бюджет свёртки" "sdd remark between two identities: reviewer to author, signal persists until resolve, duplicate rejected. Aggregation budget"
git add -A >>"$STEP_LOG"; git commit -q -m "before remark step" >>"$STEP_LOG" 2>&1
# Сценарий повторяет реальное ревью и выполним руками:
#   ревьюер:  SDD_HOLDER=…/e2e-reviewer/…; sdd remark add <spec> --doc requirements --req REQ-NN --text … --to e2e-author
#   автор:    sdd remark list --mine --open; sdd sync (сигнал); sdd sync ещё раз (сигнал ЕСТЬ — состояние, не окно)
#             sdd remark resolve <id> --accepted; sdd sync (сигнала нет); повторный resolve → отказ
# Личность замечания — тот же ответчик, что holder лизы: сегмент agent в SDD_HOLDER, адресат
# сверяется через same_person. git config user.name переключается отдельно — по нему sync решает, чья спека.
# Замечание самому себе канал не испытывает.
REVIEWER="local/e2e/rev/e2e-reviewer/7"; AUTHOR="local/e2e/auth/e2e-author/8"   # сегмент agent = личность замечания
remark(){ SDD_HOLDER="$1" PYTHONPATH="$SCR" python -m sddcp remark "${@:2}"; }
GITNAME=$(git config user.name)
SPEC=feat-e2e-alpha
REQ=$(grep -oE '\| REQ-[0-9]+' SDD/specs/$SPEC/requirements.md | head -1 | grep -oE 'REQ-[0-9]+')
git config user.name e2e-reviewer
OUTR=$(remark "$REVIEWER" add $SPEC --doc requirements --req "$REQ" --text "e2e: условие недостижимо" --to e2e-author 2>>"$STEP_LOG"); rcr=$?
RID=$(echo "$OUTR" | jq "print(d.get('id',''))")
expect "add ревьюера: id <spec>#<n>, open, by=e2e-reviewer, to=e2e-author — две разные личности" "[ $rcr -eq 0 ] && echo \"\$OUTR\" | grep -q '\"by\": \"e2e-reviewer\"' && echo \"\$OUTR\" | grep -q '\"to\": \"e2e-author\"' && echo '$RID' | grep -q '$SPEC#'" "reviewer add: id <spec>#<n>, open, by=e2e-reviewer, to=e2e-author — distinct identities"
OUTBAD=$(remark "$REVIEWER" add $SPEC --doc requirements --req "$E2E_MISSING_REQ" --text "e2e: нет такого требования" 2>>"$STEP_LOG"); rcb=$?
expect "add отказывает на несуществующий REQ-NN: замечание неадресуемо, события нет" "[ $rcb -eq 1 ] && echo \"\$OUTBAD\" | grep -q '${E2E_REQ}'" "add rejects missing REQ-NN without creating an event"
OUTBAD2=$(remark "$REVIEWER" add $SPEC --doc readme --text "e2e" 2>&1); rcb2=$?; printf '%s\n' "$OUTBAD2" >>"$STEP_LOG"
expect "add отказывает на документ вне закрытого набора" "refused_with $rcb2 2 \"\$OUTBAD2\" 'argument --doc' 'invalid choice' 'readme'" "add rejects documents outside the allowed set"
OUTLR=$(remark "$REVIEWER" list --spec $SPEC --mine --open 2>>"$STEP_LOG")
expect "у ревьюера list --mine пуст: замечание адресовано не ему" "[ \"\$(echo \"\$OUTLR\" | jq \"print(len(d['remarks']))\")\" = 0 ]" "reviewer list --mine empty for a remark addressed to the author"
# --- автор: другой git-пользователь
git config user.name e2e-author
OUTL=$(remark "$AUTHOR" list --spec $SPEC --mine --open 2>>"$STEP_LOG")
expect "у автора list --mine видит замечание; ответ несёт since_cursor и orphan_resolves" "echo \"\$OUTL\" | grep -q '$RID' && echo \"\$OUTL\" | grep -q 'since_cursor' && echo \"\$OUTL\" | grep -q 'orphan_resolves'" "author list --mine shows remark, response includes since_cursor and orphan_resolves"
OUTQ=$(remark "$AUTHOR" list --spec spec-without-remarks --open 2>>"$STEP_LOG")
expect "пустой ответ: since_cursor есть, orphan_resolves пуст, булева признака утраты нет" "[ \"\$(echo \"\$OUTQ\" | jq \"print(len(d['remarks']), len(d['orphan_resolves']), 'truncated' in d)\")\" = '0 0 False' ]" "empty response contains since_cursor, empty orphan_resolves and no Boolean loss flag"
OUTL2=$(remark "$AUTHOR" list --spec $SPEC --to someone-else --open 2>>"$STEP_LOG")
expect "list чужого адресата: пусто (замечание адресное, а не общая лента)" "[ \"\$(echo \"\$OUTL2\" | jq \"print(len(d['remarks']))\")\" = 0 ]" "list for another recipient empty, confirming targeted delivery"
rm -f ../wt-r/.sdd/cursor 2>>"$STEP_LOG"; rm -rf ../wt-r; git worktree prune
git worktree add -q ../wt-r -b spec/$SPEC/T-77 || refuse "worktree add failed"
syncA(){ ( cd ../wt-r && SDD_HOLDER=$AUTHOR PYTHONPATH="$SCR" python -m sddcp sync --no-merge "$@" 2>>"$STEP_LOG" ); }
R77=$(sdd coord --holder "$AUTHOR" claim "task:$SPEC#T-77" --ttl 120 2>>"$STEP_LOG"); rc77=$?
if [ "$rc77" -ne 0 ] || ! LR77=$(printf '%s' "$R77" | jq "
lease = d.get('lease_id') if isinstance(d, dict) and d.get('ok') is True else None
print(lease if isinstance(lease, str) and lease.strip() else '')" 2>>"$STEP_LOG") || [ -z "$LR77" ]; then
  printf '%s\n' "$R77" >>"$STEP_LOG"
  refuse "claim task:$SPEC#T-77: код $rc77, нужны код 0, ok=true и непустой lease_id" "claim task:$SPEC#T-77: exit $rc77, expected exit 0, ok=true and nonempty lease_id"
  e2e_verdict
fi
OUTS=$(syncA --limit 200); rcs=$?
expect "sync автора #1: remark_open с id и подсказкой resolve, rc 0 (сигнал информирующий)" "[ $rcs -eq 0 ] && echo \"\$OUTS\" | grep -q 'remark_open' && echo \"\$OUTS\" | grep -q '$RID'" "author sync #1: remark_open with ID and resolve hint, rc 0 (informational)"
OUTS1=$(syncA --limit 200); rcs1=$?
expect "sync автора #2 при сдвинутом курсоре: сигнал ЕСТЬ — состояние, а не окно" "[ $rcs1 -eq 0 ] && echo \"\$OUTS1\" | grep -q 'remark_open' && echo \"\$OUTS1\" | grep -q '$RID'" "author sync #2 after cursor advanced: persistent state keeps signal visible"
git config user.name e2e-reviewer
rm -f ../wt-r/.sdd/cursor
OUTSR=$(syncA --limit 200); rcsr=$?
# Второй канал: свёртка в sync глотает сбой, и молчание ответа могло бы быть сбоем, а не адресностью, —
# поэтому у автора замечание читается отдельным вызовом и оно там открыто.
OUTRL=$(remark "$AUTHOR" list --spec $SPEC --mine --open 2>>"$STEP_LOG"); rcrl=$?
expect "sync под именем ревьюера: сигнала нет — адресность держится на личности, не на чекауте" "sync_ran $rcsr \"\$OUTSR\" 0 && [ $rcrl -eq 0 ] && echo \"\$OUTRL\" | grep -q '$RID' && ! echo \"\$OUTSR\" | grep -q 'remark_open'" "sync as reviewer shows no signal — addressing follows identity across checkouts"
git config user.name e2e-author
# закрытие: строка в journal, сигнал снят, повтор отклонён
OUTRES=$(remark "$AUTHOR" resolve "$RID" --accepted 2>>"$STEP_LOG"); rcres=$?
expect "resolve --accepted автором: событие и строка в journal.md спеки" "[ $rcres -eq 0 ] && echo \"\$OUTRES\" | grep -q '\"state\": \"accepted\"' && grep -q '$RID accepted' SDD/specs/$SPEC/journal.md" "author resolve --accepted emits event and writes specification journal.md"
OUTRES2=$(remark "$AUTHOR" resolve "$RID" --rejected --why "передумал" 2>>"$STEP_LOG"); rcres2=$?
expect "повторный resolve отклонён с текущим состоянием (переход только из open)" "[ $rcres2 -eq 1 ] && echo \"\$OUTRES2\" | grep -q '${E2E_CLOSED}'" "repeat resolve rejected with current state (only open can transition)"
OUTRES3=$(remark "$AUTHOR" resolve "$SPEC#999" --rejected 2>>"$STEP_LOG"); rcres3=$?
expect "--rejected без --why отклонён: молчаливый отказ — не решение" "[ $rcres3 -eq 1 ] && echo \"\$OUTRES3\" | grep -q '${E2E_WHY}'" "--rejected requires --why to record a decision"
OUTS2=$(syncA --limit 200); rcs2=$?
OUTRC=$(remark "$AUTHOR" list --spec $SPEC 2>>"$STEP_LOG"); rcrc=$?                  # второй канал: замечание закрыто
RST=$(echo "$OUTRC" | jq "print(next((r['state'] for r in d['remarks'] if r['id'] == '$RID'), ''))")
expect "после resolve сигнала нет: состояние закрыто, курсор ни при чём" "sync_ran $rcs2 \"\$OUTS2\" 0 && [ $rcrc -eq 0 ] && [ '$RST' = accepted ] && ! echo \"\$OUTS2\" | grep -q 'remark_open'" "after resolve the closed state clears the signal independently of the cursor"
# Бюджет свёртки: вклад свёртки в sync на истории ЭТОГО прогона (популяция названа: события e2e-проекта),
# измеряется свёртка внутри процесса, не старт интерпретатора
NFRS=$(PYTHONPATH="$SCR" SDD_HOLDER="$AUTHOR" python - <<'PYS' 2>>"$STEP_LOG"
import time
from sddcp.coord.service import CoordService
svc = CoordService.from_env()
svc.remarks()                                        # прогрев соединения
t0 = time.time(); svc.remarks(); dt = time.time() - t0
n = len(svc.changes(0, 1000)["events"])
print(f"{dt:.3f} {n}")
PYS
); rcn=$?
DTS=$(echo "$NFRS" | cut -d' ' -f1); NEV=$(echo "$NFRS" | cut -d' ' -f2)
# Доклад по бюджету судит число замера, а упавшая проба числа не даёт: код и число утверждаются до доклада.
expect "проба свёртки в sync исполнилась: код 0, число замера есть" "[ $rcn -eq 0 ] && printf '%s' '$DTS' | grep -qE '^[0-9]+(\.[0-9]+)?$'" "sync aggregation probe returned 0 and a numeric measurement"
e2e_term E2E_HISTORY_0 "свёртка в sync на истории прогона" "sync aggregation over run history"
e2e_term E2E_HISTORY_1 "собственная история прогона, $NEV+ событий; замер внутри процесса, без старта интерпретатора" "run history, $NEV+ events. In-process measurement excludes interpreter startup"
budget_report "$E2E_HISTORY_0" "$DTS" 1 0.1 "$E2E_HISTORY_1"
# Бюджет: свёртка на 500 событиях
LOADP="$SDD_PROJECT-load"      # свой проект: бюджет — про 500 событий remark, а не про длину чужой истории
PYTHONPATH="$SCR" SDD_PROJECT="$LOADP" SDD_HOLDER="$REVIEWER" python - <<'PYR' >>"$STEP_LOG" 2>&1
from sddcp.coord.service import CoordService
svc = CoordService.from_env()
for n in range(1, 501):
    rid = f"e2e-load#{n}"
    svc.emit("remark", "spec:e2e-load", {"id": rid, "spec": "e2e-load", "doc": "plan", "req": "", "text": f"load {n}",
                                         "by": "rev", "to": "e2e-author", "state": "open"},
             idempotency_key=f"load-{rid}")
PYR
# Бюджет — про стоимость СВЁРТКИ, а не про старт интерпретатора: пустой CLI-вызов на проекте без единого
# замечания уже несёт старт python, импорт и коннект, то есть мерить бюджет запуском процесса значит
# мерить не ту популяцию. Свёртка меряется внутри процесса — ровно то, что делает и sdd sync.
NFR=$(PYTHONPATH="$SCR" SDD_PROJECT="$LOADP" SDD_HOLDER="$AUTHOR" python - <<'PYN' 2>>"$STEP_LOG"
import time
from sddcp.coord.service import CoordService
svc = CoordService.from_env()
svc.remarks(spec="e2e-load")                       # прогрев соединения: меряем свёртку, а не коннект
t0 = time.time(); state = svc.remarks(spec="e2e-load"); dt = time.time() - t0
print(f"{dt:.3f} {len(state['remarks'])}")
PYN
); rcr=$?
DTR=$(echo "$NFR" | cut -d' ' -f1); N500=$(echo "$NFR" | cut -d' ' -f2)
expect "свёртка 500 замечаний вернула все" "[ $rcr -eq 0 ] && [ '$N500' = '500' ] && printf '%s' '$DTR' | grep -qE '^[0-9]+(\.[0-9]+)?$'" "aggregation returned all 500 remarks"
e2e_term E2E_REMARKS_0 "свёртка 500 замечаний" "aggregating 500 remarks"
e2e_term E2E_REMARKS_1 "свой проект прогона, ровно 500 событий remark; стоимость свёртки, а не старта интерпретатора" "dedicated project with exactly 500 remark events. Measurement excludes interpreter startup"
budget_report "$E2E_REMARKS_0" "$DTR" 1 0.3 "$E2E_REMARKS_1"
T0H=$(python -c "import time; print(time.time())")
remark "$AUTHOR" list --spec $SPEC --open >>"$STEP_LOG" 2>&1; rch=$?
DTH=$(python -c "import time; print(f'{time.time() - $T0H:.2f}')")
case "${E2E_LANG:-ru}" in ru) echo "  наблюдение: полный CLI-вызов на истории прогона — $DTH с, код $rch (включая старт процесса, который стоит и на проекте БЕЗ замечаний; свёртка линейна по ВСЕЙ истории проекта, не по числу замечаний)";; en) echo "  observation: full CLI call over run history — $DTH s, exit $rch (including startup, also incurred in a project WITHOUT remarks. Aggregation scales with total project history)";; esac
# Порог щедрый намеренно: он ловит не регресс производительности (для этого есть бюджет выше на своей
# популяции), а СМЕНУ ПОРЯДКА ВЕЛИЧИНЫ — и обязан упасть раньше, чем канал станет непригоден. Число без
# проверки никто не читает: через год оно тихо станет 3 с, и момент пропустят.
expect "охранная граница: полный вызов на истории прогона не ушёл за 2 с (порядок величины, не бюджет)" "[ $rch -eq 0 ] && python -c \"import sys; sys.exit(0 if $DTH < 2 else 1)\"" "sanity bound: full invocation over run history within 2 s (order of magnitude only)"
sdd coord --holder $AUTHOR release "$LR77" --outcome abandoned >>"$STEP_LOG" 2>&1
git -C ../wt-r config user.name "$GITNAME" 2>>"$STEP_LOG"
git worktree remove --force ../wt-r >>"$STEP_LOG" 2>&1

step "реестр ресурсов: свой гейт registry, merge=union двух веток, дубли — ошибка validate" "resource registry: separate registry gate, merge=union for two branches, duplicates fail validate"
git add -A >>"$STEP_LOG"; git commit -q -m "before registry step" >>"$STEP_LOG" 2>&1
ARCH_BEFORE=$(python -c "from sddcp.core import common as c; print(c.sha256_of(c.ARCHITECTURE))")
# правка реестра в ветке: gate1 не трогается, но нужен свой approve registry
git checkout -q -b reg/one
printf '%s\n' "| cmp:reg-one | src/one.py | ресурс ветки one | — | e2e | active |" >> SDD/specs/resources.md
git add -A >>"$STEP_LOG" && git commit -q --no-verify -m "registry: cmp:reg-one

spec: none" 2>&1 | grep -v "^warning" | tail -1   # --no-verify: гейт registry ставит ревьюер после merge
git checkout -q main && git checkout -q -b reg/two
printf '%s\n' "| cmp:reg-two | src/two.py | ресурс ветки two | — | e2e | active |" >> SDD/specs/resources.md
git add -A >>"$STEP_LOG" && git commit -q --no-verify -m "registry: cmp:reg-two

spec: none" 2>&1 | grep -v "^warning" | tail -1
git checkout -q main
git merge -q --no-edit reg/one >>"$STEP_LOG" 2>&1; r1=$?
git merge -q --no-edit reg/two >>"$STEP_LOG" 2>&1; r2=$?
expect "две ветки правят реестр → merge=union без конфликта" "[ $r1 -eq 0 ] && [ $r2 -eq 0 ] && grep -q 'cmp:reg-one' SDD/specs/resources.md && grep -q 'cmp:reg-two' SDD/specs/resources.md" "two branches editing the registry merge without conflict via merge=union"
ARCH_AFTER=$(python -c "from sddcp.core import common as c; print(c.sha256_of(c.ARCHITECTURE))")
expect "правка реестра не изменила хеш architecture.md (GATE 1 не задет)" "[ '$ARCH_BEFORE' = '$ARCH_AFTER' ]" "registry edit preserved architecture.md hash (GATE 1 unaffected)"
VOUT=$(sdd validate 2>&1); rc=$?
expect "реестр изменён после гейта → ошибка validate указывает на реестр, не на gate1" "[ $rc -eq 1 ] && echo \"\$VOUT\" | grep -q 'specs/resources.md' && ! echo \"\$VOUT\" | grep -q 'specs/architecture.md: ${E2E_CHANGED}'" "validate flags the registry changed after its gate and leaves gate1 intact"
# owner — из ДОКУМЕНТА, не литералом: шаг про самоодобрение владельца реестра, и литерал делал бы его верным
# только там, где владелец реестра совпал с литералом. `$ROWNER` прочитан на
# верхнем уровне выше (строка с `REG=SDD/specs/resources.md`) и там же проверен на непустоту, то есть у
# перенимающего шаг проверяет ТО ЖЕ самое, а не пропускается. Тот же приём и та же причина, что у соседнего
# шага gates check выше.
OUTRA=$(in_approvals sdd approve registry --by "$ROWNER" 2>&1); rc=$?; printf '%s\n' "$OUTRA" >>"$STEP_LOG"
expect "approve registry владельцем реестра ($ROWNER) → отказ (самоодобрение)" "refused_with $rc 1 \"\$OUTRA\" '${E2E_SELF}'" "approve registry by owner ($ROWNER) rejected as self-approval"
in_approvals sdd approve registry --by reviewer >>"$STEP_LOG" 2>&1; rc=$?
expect "approve registry ревьюером → запись approvals/registry.md" "[ $rc -eq 0 ] && grep -q '## registry' SDD/approvals/registry.md" "approve registry by reviewer writes approvals/registry.md"
expect "гейт реестра перезаписан ревьюером по режиму копии" "e2e_gate registry '' reviewer rerecord" "reviewer renewed registry gate in the copy’s mode"   # запись гейта в родном режиме копии: правку реестра принимает ревьюер
expect "гейт реестра записан по режиму копии → validate чист" "sdd validate >>"$STEP_LOG" 2>&1" "registry gate recorded in the copy’s mode, validate clean"
# следы union: дубль строки и дубль ключа front matter — ошибки validate
printf '%s\n' "| cmp:reg-one | src/one.py | их версия строки | — | e2e | active |" >> SDD/specs/resources.md
sdd validate 2>&1 | grep -q "${E2E_DUPRES} cmp:reg-one"; rc=$?
expect "union продублировал строку kind:name → ошибка validate" "[ $rc -eq 0 ]" "validate catches duplicate kind:name row after union"
git checkout -q -- SDD/specs/resources.md
sed -i '3a status: in-review' SDD/specs/resources.md
sdd validate 2>&1 | grep -q "${E2E_DUPFM} 'status'"; rc=$?
expect "union продублировал ключ front matter → ошибка validate" "[ $rc -eq 0 ]" "validate catches duplicate front matter key after union"
git checkout -q -- SDD/specs/resources.md
git branch -q -D reg/one reg/two >>"$STEP_LOG" 2>&1
expect "после отката validate снова чист" "sdd validate >>"$STEP_LOG" 2>&1" "validate clean after rollback"

step "INDEX.md merge=ours: две ветки с новыми спеками мержатся без конфликта" "INDEX.md merge=ours: two branches adding specifications merge without conflict"
git add -A >>"$STEP_LOG"; git commit -q -m "journal" >>"$STEP_LOG" 2>&1
rm -rf ../wt-c ../wt-d; git worktree prune
git worktree add -q ../wt-c -b spec/idx-c && git worktree add -q ../wt-d -b spec/idx-d
( cd ../wt-c && sdd new quick idx-c --owner e2e --no-coord >>"$STEP_LOG" && sdd validate --fix >>"$STEP_LOG"; git add -A >>"$STEP_LOG" && git commit -q -m "spec idx-c" >>"$STEP_LOG" 2>&1 )
( cd ../wt-d && sdd new quick idx-d --owner e2e --no-coord >>"$STEP_LOG" && sdd validate --fix >>"$STEP_LOG"; git add -A >>"$STEP_LOG" && git commit -q -m "spec idx-d" >>"$STEP_LOG" 2>&1 )
git merge -q --no-edit spec/idx-c >>"$STEP_LOG" 2>&1; m1=$?
git merge -q --no-edit spec/idx-d >>"$STEP_LOG" 2>&1; m2=$?
expect "INDEX: оба merge без конфликта (merge=ours)" "[ $m1 -eq 0 ] && [ $m2 -eq 0 ]" "INDEX: both merges conflict-free (merge=ours)"
sdd validate --fix >>"$STEP_LOG" 2>&1; rcfx=$?; git add -A >>"$STEP_LOG"; git commit -q -m "index regen" >>"$STEP_LOG" 2>&1
expect "INDEX: после validate --fix содержит обе спеки" "[ $rcfx -eq 0 ] && grep -q quick-idx-c SDD/specs/INDEX.md && grep -q quick-idx-d SDD/specs/INDEX.md" "INDEX: validate --fix includes both specifications"
# сервер GitLab пользовательский драйвер merge=ours НЕ исполняет:
# два review-коммита статуса от одного main обязаны сливаться и без драйвера — потому что индекс они не трогают.
# Блок самодостаточен: устаревание индекса создаёт сам, на демо-спеках, и откатывает main за собой.
# блок идёт в родном режиме копии: в режиме mr pre-commit чист, а approvals-вид копии красен, и это не
# предмет блока — здесь проверяется поведение индекса, одинаковое в обоих режимах
GB=$(git rev-parse HEAD)
git checkout -q -B review/st-a "$GB" && sed -i 's/^status: .*/status: in-review/' SDD/specs/feat-e2e-alpha/requirements.md
git commit -q -am "review: feat-e2e-alpha in-review

spec: none" >>"$STEP_LOG" 2>&1; ca=$?
[ $ca -eq 0 ] || refuse "commit review alpha не прошёл" "commit review alpha failed"
git checkout -q -B review/st-b "$GB" && sed -i 's/^status: .*/status: in-review/' SDD/specs/infra-e2e-beta/requirements.md
git commit -q -am "review: infra-e2e-beta in-review

spec: none" >>"$STEP_LOG" 2>&1; cb=$?
[ $cb -eq 0 ] || refuse "commit review beta не прошёл" "commit review beta failed"
git checkout -q main
# предусловие шага — сами review-коммиты: без них слияние ниже проходит над пустыми ветками и ничего не доказывает.
# Каждая ветка ушла от общей базы ровно на один коммит, и он меняет одну строку статуса в requirements.md своей спеки.
ra=$(git rev-list --count "$GB"..review/st-a); rb=$(git rev-list --count "$GB"..review/st-b)
da=$(git diff --numstat "$GB" review/st-a); db=$(git diff --numstat "$GB" review/st-b)
pre_ok=0
[ $ca -eq 0 ] && [ $cb -eq 0 ] && [ "$ra" = 1 ] && [ "$rb" = 1 ] \
  && [ "$da" = "$(printf '1\t1\tSDD/specs/feat-e2e-alpha/requirements.md')" ] \
  && [ "$db" = "$(printf '1\t1\tSDD/specs/infra-e2e-beta/requirements.md')" ] && pre_ok=1
expect "INDEX: оба review-коммита статуса созданы — по одному коммиту на ветку, одна строка статуса в каждом" "[ $pre_ok -eq 1 ]" "INDEX: both review status commits created — one commit per branch, one status line each"
# эмуляция сервера — встроенный 3-way без пользовательских драйверов: драйвер-заглушка
# с отказом конфликтовал бы на любом двустороннем изменении INDEX.md, сервер — только на пересекающемся
EMPTY_TREE=$(git hash-object -t tree /dev/null)
GIT_MIN=2.41   # то же число, что требование README к git для поставляемых тестов (`--attr-source`)
git --attr-source="$EMPTY_TREE" version >>"$STEP_LOG" 2>&1; ras=$?
expect "INDEX: git поддерживает --attr-source (git не ниже $GIT_MIN для эмуляции merge сервера; rc 129 — старый git, не конфликт)" "[ $ras -eq 0 ]" "INDEX: Git supports --attr-source (Git ≥ $GIT_MIN for server merge simulation, rc 129 indicates outdated Git)"
git --attr-source="$EMPTY_TREE" merge -q --no-edit review/st-a >>"$STEP_LOG" 2>&1; n1=$?
git --attr-source="$EMPTY_TREE" merge -q --no-edit review/st-b >>"$STEP_LOG" 2>&1; n2=$?
expect "INDEX: два review-коммита статуса мержатся БЕЗ драйвера merge=ours (как на сервере)" "[ $pre_ok -eq 1 ] && [ $n1 -eq 0 ] && [ $n2 -eq 0 ]" "INDEX: two status review commits merge without merge=ours driver as on server"
VOUT=$(sdd validate 2>&1)
echo "$VOUT" | grep -q "^\[warn\].*INDEX.md ${E2E_INDEX}"; rcw=$?
echo "$VOUT" | grep -q "^\[ERROR\].*INDEX.md ${E2E_STALE}"; rce=$?
expect "INDEX: устаревший индекс — предупреждение, а не ошибка" "[ $rcw -eq 0 ] && [ $rce -ne 0 ]" "INDEX: stale index produces only a warning"
sed -i 's/^| feat-e2e-alpha .*$/| feat-e2e-alpha | 1 | feat | dev | выдумано | e2e | — | — |/' SDD/specs/INDEX.md
echo "| quick-never-existed | 9 | quick | ? | done | e2e | — | — |" >> SDD/specs/INDEX.md
sdd validate 2>&1 | grep -q "^\[ERROR\].*INDEX.md ${E2E_HAND}.*quick-never-existed"; rc=$?
expect "INDEX: строка про несуществующую спеку — ошибка (генератор таких не даёт)" "[ $rc -eq 0 ]" "INDEX: row for a missing specification triggers an error (never generated)"
git checkout -q -- SDD/specs/INDEX.md
git reset -q --hard "$GB"; git branch -q -D review/st-a review/st-b >>"$STEP_LOG" 2>&1
# journal quick-спеки (без tasks.md) дописывает approve gate4 — коммит "spec idx-c" трогал SDD/specs/quick-idx-c/
sed -i -E 's/\{\{[A-Z0-9_]+\}\}/x/g; s/^- \[ \]/- [x]/' SDD/specs/quick-idx-c/spec.md   # DoD отмечается автором до приёмки
in_approvals sdd approve quick-idx-c gate2 --by reviewer >>"$STEP_LOG" 2>&1; in_approvals sdd approve quick-idx-c gate4 --by reviewer 2>&1 | grep -q "journal:"; rc=$?   # owner=e2e: --by e2e было бы самоодобрением
expect "approve gate4 дописывает journal quick-спеки (journal_sync)" "[ $rc -eq 0 ] && grep -q 'spec idx-c' SDD/specs/quick-idx-c/journal.md" "approve gate4 updates quick specification journal (journal_sync)"
# GATE 4 = evidence: прогон требует условие DONE `evidence:<suite>` — для любого класса, профиль
# этого не решает. Секцию с условием alpha получает на время сценария и отдаёт ниже.
# Предмет шагов — evidence, а не порядок гейтов: записи gate2 и gate3 у alpha есть до первого gate4.
earlier_gate_records feat-e2e-alpha gate4
python - <<'PY'
from pathlib import Path
p = Path("SDD/specs/feat-e2e-alpha/requirements.md")
head, _, _ = p.read_text(encoding="utf-8").partition("## DONE")
p.write_text(head.rstrip("\n") + "\n\n## DONE (pass/fail критерии)\n\n"
             + "- [x] прогон e2e видел последний код спеки <!-- check: evidence:e2e -->\n", encoding="utf-8", newline="\n")
PY
# Секция DONE — правка одобренного документа сверх отметок: запись gate2 разошлась с ним, и gate4 её не поглощает.
G4N=$(grep -c '^## gate4' SDD/approvals/feat-e2e-alpha.md)
OUTST=$(in_approvals sdd approve feat-e2e-alpha gate4 --by reviewer 2>&1); rc=$?
expect "gate4 после правки сверх [x] — отказ по gate2 до любой записи" "refused_with $rc 1 \"\$OUTST\" '${E2E_GATE4}' '${E2E_GATE2}' && [ \"\$(grep -c '^## gate4' SDD/approvals/feat-e2e-alpha.md)\" = \"$G4N\" ] && ! grep -q '^status: done' SDD/specs/feat-e2e-alpha/requirements.md" "gate4 after edits beyond [x]: rejected at gate2 before any write"
in_approvals sdd approve feat-e2e-alpha gate2 --by reviewer >>"$STEP_LOG" 2>&1   # gate2 заново — над итоговым текстом
OUTEV=$(in_approvals sdd approve feat-e2e-alpha gate4 --by reviewer 2>&1); rc=$?
expect "gate4 спеки с условием evidence:e2e в DONE без записи о прогоне → отказ с подсказкой" "[ $rc -eq 1 ] && echo \"\$OUTEV\" | grep -q '${E2E_NO_RUN}' && echo \"\$OUTEV\" | grep -q 'sdd task evidence'" "gate4 with evidence:e2e in DONE and no run record rejected with instructions"
sdd task evidence feat-e2e-alpha "e2e 1/1 (e2e-проверка)" >>"$STEP_LOG" 2>&1; rc=$?
expect "sdd task evidence пишет строку прогона в journal" "[ $rc -eq 0 ] && grep -q '| evidence | e2e 1/1' SDD/specs/feat-e2e-alpha/journal.md" "sdd task evidence writes a run record to the journal"
in_approvals sdd approve feat-e2e-alpha gate4 --by reviewer >>"$STEP_LOG" 2>&1; rc=$?
expect "gate4 со свежей записью о прогоне → принят" "[ $rc -eq 0 ] && grep -q '^## gate4' SDD/approvals/feat-e2e-alpha.md" "gate4 accepts fresh run record"
in_approvals sdd approve quick-idx-d gate2 --by reviewer >>"$STEP_LOG" 2>&1; sed -i -E 's/\{\{[A-Z0-9_]+\}\}/x/g; s/^- \[ \]/- [x]/' SDD/specs/quick-idx-d/spec.md
in_approvals sdd approve quick-idx-d gate2 --by reviewer >>"$STEP_LOG" 2>&1; in_approvals sdd approve quick-idx-d gate4 --by reviewer >>"$STEP_LOG" 2>&1; rc=$?
expect "gate4 quick-спеки без условия evidence в DONE → принят (требуемость — условия DONE, не профиль)" "[ $rc -eq 0 ]" "gate4 accepts quick specification without evidence in DONE (required by DONE conditions only)"
# вернуть alpha к закоммиченному виду: статус (done+открытые задачи = ошибка validate, pre-commit ниже), запись gate4
# и временная секция DONE — дальше alpha остаётся «спекой без секции DONE» (шаг GATE 4 = DoD)
git checkout -q -- SDD/specs/feat-e2e-alpha/requirements.md >>"$STEP_LOG" 2>&1; rcco=$?
git checkout -q -- SDD/approvals/feat-e2e-alpha.md 2>>"$STEP_LOG" || true
expect "alpha после evidence-сценария снова без секции DONE" "[ $rcco -eq 0 ] && grep -q '^status: ' SDD/specs/feat-e2e-alpha/requirements.md && ! grep -q '^## DONE' SDD/specs/feat-e2e-alpha/requirements.md" "alpha again has no DONE section after evidence scenario"
sdd validate --fix >>"$STEP_LOG" 2>&1                     # INDEX.md перегенерировать после смены статуса
sdd validate >>"$STEP_LOG" 2>&1; rc=$?
expect "после evidence-сценария рабочее дерево валидно (статус возвращён, гейты сходятся)" "[ $rc -eq 0 ]" "working tree valid after evidence scenario (status restored, gates match)"
git worktree remove --force ../wt-c >>"$STEP_LOG" 2>&1; git worktree remove --force ../wt-d >>"$STEP_LOG" 2>&1

step "очередь влития: sdd queue enqueue → sdd queue work (rebase → гейты → fast-forward), повтор — bad_state" "merge queue: sdd queue enqueue then sdd queue work (rebase, gates, fast-forward), repeat returns bad_state"
# Единственный НЕтестовый вызов воркера — эта команда: без неё `worker.process` не звался бы ниоткуда,
# кроме тестов, и заявка вставала бы в очередь, которую некому разгрести.
# База диапазона берётся ИМЕННО от <remote>/<default> после fetch, поэтому воркеру нужен живой
# remote. Своего bare-клона шаг не поднимает: remote есть у копии с
# самого начала (координация без него отказывает), и шаг лишь ОБНОВЛЯЕТ `origin/main` до предочередного
# состояния. Это важно для проверки перештамповки ниже: `QBASE` обязан быть состоянием ДО прогона, иначе
# сравнение `QEVSHA != QBASE` перестанет что-либо различать. Remote в конце шага НЕ снимается — от него
# зависят все последующие claim.
git add -A >>"$STEP_LOG"; git commit -q -m "перед сценарием очереди" >>"$STEP_LOG" 2>&1
# База диапазона от remote'а проверяется через CLI здесь: без ref'а <remote>/<default> `resolve_base` берёт
# локальную ветку — это ФОЛБЭК, и он не предмет шага. Чекаут ОТСТАЁТ от remote'а по-настоящему: main
# уходит вперёд на сервер, локальная main остаётся позади, ветка растёт от НОВОГО origin/main.
# Свой bare-клон тут НЕ поднимается: remote существует с начала прогона (координация без него
# отказывает), и вторая фикстура дублировала бы его.
# Пробник идёт ДО обновления origin/main шагом очереди, поэтому `QBASE` ниже снимается ПОСЛЕ
# него и означает «состояние до прогона очереди» — ровно то, чего требует проверка `$QEVSHA != $QBASE`.
QRB_BR="spec/feat-e2e-alpha/T-RB"
QRB_OLD=$(git rev-parse main)
echo "remote-ahead" > src/remote_ahead.py; git add -A >>"$STEP_LOG"
# Лизы здесь НАСТОЯЩИЕ: вымышленный id не прошёл бы commit-msg — живость спрашивается у координации.
# «Чужой» коммит делается лизой B с её holder'ом, «свой» — лизой этого дерева: та же история, но та,
# которая может случиться в жизни. Трейлеры `spec:` называют спеку СВОИХ лиз: предмет шага —
# отставший чекаут и база от remote'а, а не пара лиза↔спека.
QRB_LF=$(claim_lease $B task:infra-e2e-beta#T-02 300)
SDD_HOLDER=$B git commit -q -m "чужой коммит, ушедший на сервер

spec: infra-e2e-beta
Lease: $QRB_LF" >>"$STEP_LOG" 2>&1
git push -q origin main >>"$STEP_LOG" 2>&1; git fetch -q origin
git checkout -q -b "$QRB_BR" origin/main
echo "own" > src/rb_own.py; git add -A >>"$STEP_LOG"
_SP_OUT=$(env -u SDD_HOLDER python -m sddcp coord claim task:infra-e2e-beta#T-04 --ttl 300)
QRB_LO=$(printf '%s' "$_SP_OUT" | jq "print(d.get('lease_id',''))")
# Предмет шага — опознание держателя, а не заявка, поэтому помощник здесь не годится;
# печать ответа при отказе всё равно обязательна: без неё отказ не назвал бы ни держателя, ни пересечения.
[ -n "$QRB_LO" ] || { refuse "ЗАЯВКА ОТКАЗАНА (task:infra-e2e-beta#T-04), ответ координатора целиком:" "CLAIM REJECTED (task:infra-e2e-beta#T-04), full coordinator response:"; printf '%s\n' "$_SP_OUT" | sed 's/^/    | /' >&2; }
git commit -q -m "T-RB свой коммит

spec: infra-e2e-beta
Lease: $QRB_LO" >>"$STEP_LOG" 2>&1
git checkout -q main; git reset -q --hard "$QRB_OLD"            # чекаут отстал: локальная main позади remote'а
QRB=$(PYTHONPATH="$SCR" python -m sddcp integrate "$QRB_BR" --dry-run 2>>"$STEP_LOG")
QRB_N=$(echo "$QRB" | jq "print(len(d['commits']), d.get('base_source'))")
expect "integrate --dry-run от настоящего remote: свой 1 коммит, база от <remote>/<default> (не от отставшей main)" \
       "[ '$QRB_N' = '1 remote' ]" "integrate --dry-run against real remote: 1 own commit, base from <remote>/<default> despite stale local main"
git checkout -q main; git reset -q --hard origin/main           # возвращаем чекаут на remote для шага очереди
git branch -q -D "$QRB_BR" >>"$STEP_LOG" 2>&1
# Шаг очереди: origin уже есть с начала прогона, поэтому remote здесь только ОБНОВЛЯЕТСЯ до
# предочередного состояния — после пробника выше оно включает его коммит. `QBASE` снимается ПОСЛЕ этого:
# снимок, сделанный раньше, означал бы «голова remote'а до чужого коммита», заявка ушла бы с базой, которой
# на сервере уже нет, а проверка перештамповки (`$QEVSHA` != `$QBASE`) сравнивала бы с посторонней точкой.
git push -q origin main >>"$STEP_LOG" 2>&1; git fetch -q origin
QBASE=$(git rev-parse origin/main)
# строка прогона ОБЯЗАНА быть набора `unit`: секции DONE с условием evidence у alpha сейчас нет, а
# restamp_evidence в таком случае спрашивает свежесть набора по умолчанию — `unit`. Строка «e2e …» дала бы
# отказ evidence_not_in_history, то есть красный шаг по причине, к очереди отношения не имеющей.
sdd task evidence feat-e2e-alpha "unit 1/1 (пробник очереди)" >>"$STEP_LOG" 2>&1
git checkout -q -b spec/queue-probe
git add -A >>"$STEP_LOG"; git commit -q -m "queue: строка прогона пробника

spec: none" >>"$STEP_LOG" 2>&1
QHEAD=$(git rev-parse HEAD)
git checkout -q main
QID=$(sdd queue enqueue feat-e2e-alpha --head "$QHEAD" --base "$QBASE" | jq "print(d.get('id',''))")
expect "queue enqueue: заявка получила id от координации" "[ -n '$QID' ]" "queue enqueue: coordination returned a request ID"
QOUT=$(sdd queue work "$QID" --branch main --source-branch spec/queue-probe)
QOK=$(echo "$QOUT" | jq "print(d.get('ok'))")
QWHEAD=$(echo "$QOUT" | jq "print(d.get('head',''))")
QMAIN=$(git rev-parse main)
expect "queue work: заявка влита fast-forward'ом, main = голова после перештамповки evidence" \
       "[ '$QOK' = 'True' ] && [ -n '$QWHEAD' ] && [ '$QMAIN' = '$QWHEAD' ]" "queue work: fast-forward merged request, main points to head after evidence restamp"
# Перештамповка проверяется РАЗЛИЧИМО. Проверка, которая требовала бы, чтобы строка называла влитую
# голову, падала бы: `amend_evidence_sha` ставит штамп ДО того, как воркер коммитит журнал, поэтому назвать
# коммит журнала она не может физически. Правило другое: названный коммит — проверенное дерево, он в
# истории, и последний кодовый ему предок (это же требует сам воркер через evidence_freshness). Чтобы
# проверка отличала «перештамповали» от «нет», сравниваем с ДОпрогонным штампом: он был @QBASE.
QEVSHA=$(grep '| evidence |' SDD/specs/feat-e2e-alpha/journal.md | tail -1 | grep -o '@[0-9a-f]\{7,40\}' | tail -1 | tr -d '@')
QANC=no; git merge-base --is-ancestor "$QEVSHA" main 2>>"$STEP_LOG" && QANC=yes
expect "queue work: строка прогона перештампована на проверенное дерево и лежит в истории main" \
       "[ -n '$QEVSHA' ] && [ '$QEVSHA' != '$QBASE' ] && [ '$QANC' = 'yes' ]" "queue work: run record restamped for verified tree and present in main history"
QSTATE=$(sdd queue status "$QID" | jq "print(d.get('state'))")
expect "queue status: заявка в merged" "[ '$QSTATE' = 'merged' ]" "queue status: request merged"
QR2=$(sdd queue work "$QID" --branch main 2>&1 | jq "print(d.get('reason'))")
expect "повторный work по влитой заявке: bad_state (влитое не вливается дважды)" "[ '$QR2' = 'bad_state' ]" "repeat work on merged request: bad_state prevents duplicate merges"
QR3=$(sdd queue work q-does-not-exist 2>&1 | jq "print(d.get('reason'))")
expect "work по несуществующей заявке: unknown, а не молчаливый успех" "[ '$QR3' = 'unknown' ]" "work on missing request returns unknown"
git branch -q -D spec/queue-probe >>"$STEP_LOG" 2>&1
# Отказ ПОСЛЕ перештамповки не оставляет следа. В модульном двойнике
# это недоказуемо — утверждение про СОСТОЯНИЕ ДЕРЕВА, а не про ответ: коммит перештамповки существует
# до обоих вердиктов, и без отката он остался бы в дереве, а дерево — в detached (на отказах lease_dead
# и gates_red). Отказ выбран такой, который наступает ПОСЛЕ коммита: голова ветки
# заявки уезжает после постановки, то есть head_moved в ready_to_merge. Чтобы перештамповка состоялась,
# rebase обязан быть НЕпустым (пустой её не вызывает) — для этого origin/main уходит вперёд уже
# ПОСЛЕ того, как снята голова заявки.
sdd task evidence feat-e2e-alpha "unit 1/1 (пробник отказа очереди)" >>"$STEP_LOG" 2>&1
git checkout -q -b spec/queue-refuse
git add -A >>"$STEP_LOG"; git commit -q -m "queue: строка прогона пробника отказа

spec: none" >>"$STEP_LOG" 2>&1
QRHEAD=$(git rev-parse HEAD)
git checkout -q main
echo "ahead-for-refuse" > src/queue_refuse_ahead.py; git add -A >>"$STEP_LOG"
git commit -q -m "remote уходит вперёд, чтобы rebase заявки был непустым

spec: none" >>"$STEP_LOG" 2>&1
git push -q origin main >>"$STEP_LOG" 2>&1; git fetch -q origin
QRBASE=$(git rev-parse origin/main)
QRID=$(sdd queue enqueue feat-e2e-alpha --head "$QRHEAD" --base "$QRBASE" | jq "print(d.get('id',''))")
git checkout -q spec/queue-refuse
echo "moved" > src/queue_refuse_moved.py; git add -A >>"$STEP_LOG"
git commit -q -m "ветка заявки ушла вперёд после постановки

spec: none" >>"$STEP_LOG" 2>&1
git checkout -q main
QRMAIN_BEFORE=$(git rev-parse main)
QREV_BEFORE=$(grep '| evidence |' SDD/specs/feat-e2e-alpha/journal.md | tail -1 | grep -o '@[0-9a-f]\{7,40\}' | tail -1 | tr -d '@')
QROUT=$(sdd queue work "$QRID" --branch main --source-branch spec/queue-refuse 2>&1 || true)
QRREASON=$(echo "$QROUT" | jq "print(d.get('reason'))")
QRRESTORED=$(echo "$QROUT" | jq "print((d.get('restored') or {}).get('ok'))")
QRPOINT=$(git symbolic-ref --short -q HEAD || echo DETACHED)
QRMAIN_AFTER=$(git rev-parse main)
QRST=$(git status --porcelain -- SDD/specs/feat-e2e-alpha 2>>"$STEP_LOG"); rcqd=$?
QREV_AFTER=$(grep '| evidence |' SDD/specs/feat-e2e-alpha/journal.md | tail -1 | grep -o '@[0-9a-f]\{7,40\}' | tail -1 | tr -d '@')
expect "queue work: отказ после перештамповки возвращает дерево — HEAD на main (не detached), main на месте, штамп прежний, спека чиста" \
       "[ '$QRREASON' = 'head_moved' ] && [ '$QRRESTORED' = 'True' ] && [ '$QRPOINT' = 'main' ] && [ '$QRMAIN_AFTER' = '$QRMAIN_BEFORE' ] && [ $rcqd -eq 0 ] && [ -z \"\$QRST\" ] && [ -n '$QREV_BEFORE' ] && [ '$QREV_AFTER' = '$QREV_BEFORE' ]" "queue work: rejection after restamp restores tree — HEAD attached to main, main unchanged, original stamp, specification clean"
QRSTATE=$(sdd queue status "$QRID" | jq "print(d.get('state'))")
expect "queue status: заявка после отказа в rejected, а не в tested" "[ '$QRSTATE' = 'rejected' ]" "queue status: request rejected after failure"
git branch -q -D spec/queue-refuse >>"$STEP_LOG" 2>&1
# origin НЕ снимается: он общий для всего прогона, и без него следующие claim отказали бы «нет ссылки
# <remote>/<default>» — то есть шаг очереди ломал бы координационные шаги после себя.

step "gate_stale: правка одобренного документа — сигнал до merge; ветка, несущая свой пере-approve, — молчит" "gate_stale: warn before merge for approved document edits, remain silent if branch carries reapproval"
git add -A >>"$STEP_LOG"; git commit -q -m "before gate_stale probe" >>"$STEP_LOG" 2>&1
git checkout -q -b spec/gate-stale-probe
python - <<'PY'
from pathlib import Path
p = Path("SDD/specs/infra-e2e-beta/requirements.md")
t = p.read_text(encoding="utf-8").replace("status: approved", "status: in-review")
p.write_text(t + "\nабзац, дописанный веткой после одобрения\n", encoding="utf-8", newline="\n")
PY
sdd validate --fix >>"$STEP_LOG" 2>&1; git add -A >>"$STEP_LOG"; git commit -q -m "edit approved doc

spec: none" >>"$STEP_LOG" 2>&1
git checkout -q main
OUTGS=$(sdd integrate spec/gate-stale-probe --dry-run 2>>"$STEP_LOG")
expect "integrate --dry-run: gate_stale по одобренному документу ДО merge" "echo \"\$OUTGS\" | grep -q 'gate_stale' && echo \"\$OUTGS\" | grep -q 'infra-e2e-beta/requirements.md'" "integrate --dry-run: gate_stale on approved document before merge"
# Код merge-base — ответ: 0 предок, 1 не предок, иное — ошибка; без захвата кода упавшая команда читалась бы как «не предок».
git merge-base --is-ancestor spec/gate-stale-probe HEAD 2>>"$STEP_LOG"; rcanc=$?
expect "--dry-run ничего не смержил (ветка ещё не предок HEAD)" "[ $rcanc -eq 1 ]" "--dry-run left branch unmerged (still outside HEAD history)"
integrate_remote spec/gate-stale-probe >>"$STEP_LOG" 2>&1; rc=$?
VGS=$(sdd validate 2>&1)
expect "после merge validate предупреждает о расхождении гейта" "[ $rc -eq 0 ] && echo \"\$VGS\" | grep -q '${E2E_RECORD}' && echo \"\$VGS\" | grep -q '${E2E_REAPPROVE}'" "validate warns about gate drift after merge"
in_approvals sdd approve infra-e2e-beta gate2 --by reviewer >>"$STEP_LOG" 2>&1; rc=$?
VGS2=$(sdd validate 2>&1); rcv2=$?
expect "после пере-approve предупреждение исчезает (drift закрыт)" "[ $rc -eq 0 ] && [ $rcv2 -le 1 ] && echo \"\$VGS2\" | grep -q '${E2E_WARNINGS} [0-9]' && ! echo \"\$VGS2\" | grep -q 'infra-e2e-beta/requirements.md: ${E2E_RECORD}'" "reapproval clears the drift warning"
sdd validate --fix >>"$STEP_LOG" 2>&1; git add -A >>"$STEP_LOG"; git commit -q -m "re-approve after gate_stale probe" >>"$STEP_LOG" 2>&1
# ветка пере-approve: документ и его новая запись гейта — в одном диффе → сигнала быть не должно
git checkout -q -b spec/gate-stale-reapprove
python - <<'PY'
from pathlib import Path
p = Path("SDD/specs/infra-e2e-beta/requirements.md")
t = p.read_text(encoding="utf-8").replace("status: approved", "status: in-review")
p.write_text(t + "\nправка ревьюера вместе с пере-approve\n", encoding="utf-8", newline="\n")
PY
sdd validate --fix >>"$STEP_LOG" 2>&1
in_approvals sdd approve infra-e2e-beta gate2 --by reviewer >>"$STEP_LOG" 2>&1
# Коммит-подпорка, а не предмет случая: в режиме mr pre-commit законно отвергает правку одобренного документа вместе
# с его пере-approve (статус в HEAD тот же, текст уехал от гейт-коммита — статус ставит отдельный коммит ревьюера), и
# ветка осталась бы без коммита, а утверждение ниже судило бы пустую ветку. Предмет — сравнение в integrate, поэтому
# пропуск хуков, как у подпорки ревьюера ниже, и отказ назван.
sdd validate --fix >>"$STEP_LOG" 2>&1; git add -A >>"$STEP_LOG"; git commit -q --no-verify -m "edit + re-approve in one branch

spec: none" >>"$STEP_LOG" 2>&1 || refuse "e2e: коммит ветки с пере-approve не прошёл" "e2e: could not commit branch reapproval"
git checkout -q main
# Запись ветки — в approvals/: её читает судья режима approvals. В режиме mr запись гейта — коммит, и судья mr файла
# записи не видит — он назвал бы gate_stale по одной правке документа, а случай «запись есть» остался бы несужденным.
OUTGS3=$(in_approvals sdd integrate spec/gate-stale-reapprove --dry-run 2>>"$STEP_LOG"); rcgs3=$?
expect "ветка несёт запись гейта для того же документа → gate_stale молчит (сравнение из одной ревизии)" "[ $rcgs3 -eq 0 ] && echo \"\$OUTGS3\" | grep -q '\"dry_run\": true' && ! echo \"\$OUTGS3\" | grep -q 'gate_stale'" "branch carries gate record for the same document, gate_stale silent (comparison at same revision)"
# запись гейта в ветке есть, но документ дописан ПОСЛЕ неё — правило не «молчать, если approvals в диффе»
git checkout -q spec/gate-stale-reapprove
python - <<'PY'
from pathlib import Path   # правка одобренного документа легальна только с возвратом в in-review
p = Path("SDD/specs/infra-e2e-beta/requirements.md")
t = p.read_text(encoding="utf-8").replace("status: approved", "status: in-review")
p.write_text(t + "\nабзац, дописанный ПОСЛЕ пере-approve\n", encoding="utf-8", newline="\n")
PY
sdd validate --fix >>"$STEP_LOG" 2>&1
git add -A >>"$STEP_LOG"; git commit -q -m "append after approve

spec: none" >>"$STEP_LOG" 2>&1
git checkout -q main
OUTGS4=$(in_approvals sdd integrate spec/gate-stale-reapprove --dry-run 2>>"$STEP_LOG")   # запись ветки — в approvals/
expect "запись ветки не совпадает с её же документом → gate_stale остаётся" "echo \"\$OUTGS4\" | grep -q 'gate_stale'" "branch record disagrees with branch document, gate_stale remains"
integrate_remote spec/gate-stale-reapprove >>"$STEP_LOG" 2>&1 || refuse "Не удалось подтвердить spec/gate-stale-reapprove" "Could not confirm spec/gate-stale-reapprove"
in_approvals sdd approve infra-e2e-beta gate2 --by reviewer >>"$STEP_LOG" 2>&1
sdd validate --fix >>"$STEP_LOG" 2>&1; git add -A >>"$STEP_LOG"; git commit -q -m "re-approve after append" >>"$STEP_LOG" 2>&1
# зеркальный случай: ветка несёт ТОЛЬКО запись гейта, а документ в main уехал после неё
git checkout -q -b review/stale-record
in_approvals sdd approve infra-e2e-beta gate2 --by reviewer2 >>"$STEP_LOG" 2>&1
# Коммит-подпорка, а не предмет случая: в режиме mr запись в approvals/ — посторонний для гейта путь, и
# правило commit-msg его законно отвергает. Обёртка `in_approvals` здесь НЕ годится: она надевает режим и на
# pre-commit, а `validate` по правилам approvals судит живое mr-дерево и даёт ошибки — коммит
# отказал бы молча, и ветка осталась бы пустой. Поэтому пропуск хуков, как у соседних подпорок, и отказ назван.
sdd validate --fix >>"$STEP_LOG" 2>&1; git add -A >>"$STEP_LOG"; git commit -q --no-verify -m "review: gate2 по своей копии документа

spec: none" >>"$STEP_LOG" 2>&1 || refuse "e2e: коммит записи ревьюера не прошёл" "e2e: could not commit reviewer’s record"
# Дифф берётся один раз и с кодом: два вызова дали бы «документа нет» и при упавшем первом, а пустая ветка тоже без документа.
DSR=$(git diff --name-only main...review/stale-record 2>>"$STEP_LOG"); rcdsr=$?
printf '%s\n' "$DSR" >>"$STEP_LOG"
expect "ветка ревью документ не трогает — в её диффе только approvals/INDEX" "[ $rcdsr -eq 0 ] && printf '%s\n' \"\$DSR\" | grep -q 'approvals/' && ! printf '%s\n' \"\$DSR\" | grep -q 'specs/infra-e2e-beta/requirements.md'" "review branch changed only approvals/INDEX, document untouched"
git checkout -q main
python - <<'PY'
from pathlib import Path   # другая ветка (уже влитая) правит тот же документ ПОСЛЕ записи ревьюера
p = Path("SDD/specs/infra-e2e-beta/requirements.md")
t = p.read_text(encoding="utf-8").replace("status: approved", "status: in-review")
p.write_text(t + "\nабзац другой ветки, уже влитой в main\n", encoding="utf-8", newline="\n")
PY
sdd validate --fix >>"$STEP_LOG" 2>&1; git add -A >>"$STEP_LOG"; git commit -q -m "документ уехал после записи ревьюера

spec: none" >>"$STEP_LOG" 2>&1
OUTGS5=$(in_approvals sdd integrate review/stale-record --dry-run 2>>"$STEP_LOG")   # запись ветки — в approvals/
expect "ревью-ветка, созданная ДО правки документа: gate_stale про уехавший документ (симметричная половина)" "echo \"\$OUTGS5\" | grep -q 'gate_stale' && echo \"\$OUTGS5\" | grep -q '${E2E_MAIN}'" "review branch created before document edit: gate_stale on changed document (reverse case)"
expect "предупреждение названо один раз, дубля между проходами нет" "[ \$(echo \"\$OUTGS5\" | grep -c '\"kind\": \"gate_stale\"') -eq 1 ]" "warning issued once across both passes"
integrate_remote review/stale-record >>"$STEP_LOG" 2>&1 || refuse "Не удалось подтвердить review/stale-record" "Could not confirm review/stale-record"
in_approvals sdd approve infra-e2e-beta gate2 --by reviewer >>"$STEP_LOG" 2>&1
sdd validate --fix >>"$STEP_LOG" 2>&1; git add -A >>"$STEP_LOG"; git commit -q -m "re-approve after stale-record" >>"$STEP_LOG" 2>&1
OUTGS6=$(sdd validate 2>&1); rcgs6=$?
expect "после пере-approve по актуальному документу расхождений нет" "[ $rcgs6 -le 1 ] && echo \"\$OUTGS6\" | grep -q '${E2E_WARNINGS} [0-9]' && ! echo \"\$OUTGS6\" | grep -q 'infra-e2e-beta/requirements.md: ${E2E_RECORD}'" "reapproval of current document clears drift"

step "GATE 4 = DoD: неотмеченный пункт и невыполненное условие останавливают приёмку, --no-dod оставляет след" "GATE 4 = DoD: unchecked items and failed conditions block acceptance, --no-dod leaves a record"
git add -A >>"$STEP_LOG"; git commit -q -m "before dod step" >>"$STEP_LOG" 2>&1
sdd new quick dod-probe --owner e2e --no-coord >>"$STEP_LOG" 2>&1
python - <<'PY'
from pathlib import Path
p = Path("SDD/specs/quick-dod-probe/spec.md")
t = p.read_text(encoding="utf-8")
head, _, _ = t.partition("## DONE")
body = head.replace("{{GOAL}}", "цель").replace("{{CONTEXT}}", "контекст")
for ph in ("{{REQUIREMENTS}}", "{{CONSTRAINTS}}", "{{ERRORS}}", "{{ERROR_HANDLING}}"):
    body = body.replace(ph, "текст")
import re
body = re.sub(r"\{\{[A-Z0-9_]+\}\}", "текст", body)
p.write_text(body + "## DONE (pass/fail критерии)\n\n"
             + "- [ ] пункт, который забыли отметить\n"
             + "- [x] спека на месте <!-- check: file:SDD/specs/quick-dod-probe/spec.md -->\n",
             encoding="utf-8", newline="\n")
PY
sdd validate --fix >>"$STEP_LOG" 2>&1; git add -A >>"$STEP_LOG"; git commit -q -m "quick-dod-probe

spec: none" >>"$STEP_LOG" 2>&1
in_approvals sdd approve quick-dod-probe gate2 --by reviewer >>"$STEP_LOG" 2>&1
OUTD1=$(in_approvals sdd approve quick-dod-probe gate4 --by reviewer 2>&1); rcd1=$?
expect "gate4 отказывает при неотмеченном пункте DONE и называет его" "[ $rcd1 -eq 1 ] && echo \"\$OUTD1\" | grep -q '${E2E_UNCHECKED}' && echo \"\$OUTD1\" | grep -q 'забыли отметить'" "gate4 rejects unchecked DONE item and identifies it"
expect "отказ ничего не записал: статус не done, записи gate4 нет" "grep -q '^status: ' SDD/specs/quick-dod-probe/spec.md && grep -q '^## gate2' SDD/approvals/quick-dod-probe.md && ! grep -q '^status: done' SDD/specs/quick-dod-probe/spec.md && ! grep -q 'gate4' SDD/approvals/quick-dod-probe.md" "rejection wrote nothing: status unchanged, no gate4 record"
sed -i 's/- \[ \] пункт, который забыли отметить/- [x] пункт, который забыли отметить/' SDD/specs/quick-dod-probe/spec.md
sdd validate --fix >>"$STEP_LOG" 2>&1; git add -A >>"$STEP_LOG"; git commit -q -m "dod: отметили пункт

spec: none" >>"$STEP_LOG" 2>&1
OUTD2=$(in_approvals sdd approve quick-dod-probe gate4 --by reviewer 2>&1); rcd2=$?
expect "после отметки gate4 проходит" "[ $rcd2 -eq 0 ] && grep -q '^status: done' SDD/specs/quick-dod-probe/spec.md" "gate4 passes once checked"
python - <<'PY'
from pathlib import Path   # отмеченный пункт, чьё условие не выполняется: галочка не заменяет проверку
p = Path("SDD/specs/quick-dod-probe/spec.md")
t = p.read_text(encoding="utf-8").replace("file:SDD/specs/quick-dod-probe/spec.md", "file:НЕТ-ТАКОГО-ФАЙЛА")
p.write_text(t.replace("status: done", "status: in-review"), encoding="utf-8", newline="\n")
PY
sdd validate --fix >>"$STEP_LOG" 2>&1; git add -A >>"$STEP_LOG"; git commit -q -m "dod: условие сломалось

spec: none" >>"$STEP_LOG" 2>&1
in_approvals sdd approve quick-dod-probe gate2 --by reviewer >>"$STEP_LOG" 2>&1
OUTD3=$(in_approvals sdd approve quick-dod-probe gate4 --by reviewer 2>&1); rcd3=$?
expect "отмеченный пункт с невыполненным условием → отказ (галочка не заменяет проверку)" "[ $rcd3 -eq 1 ] && echo \"\$OUTD3\" | grep -q '${E2E_FAILED}'" "checked item with failing condition rejected"
OUTD4=$(in_approvals sdd approve quick-dod-probe gate4 --by reviewer --no-dod 2>&1); rcd4=$?
expect "--no-dod обходит и помечает: no-dod в approvals, причина в journal" "[ $rcd4 -eq 0 ] && grep -q 'no-dod' SDD/approvals/quick-dod-probe.md && grep -q '${E2E_JFAILED}' SDD/specs/quick-dod-probe/journal.md" "--no-dod bypass marked no-dod in approvals with reason in journal"
OUTD5=$(sdd dod quick-dod-probe 2>>"$STEP_LOG")
expect "sdd dod: JSON с состояниями пунктов (ok/failed/manual)" "echo \"\$OUTD5\" | jq \"print(sorted({i['state'] for i in d['items']}))\" | grep -q failed" "sdd dod: JSON with item states (ok/failed/manual)"
VD=$(sdd validate 2>&1); rcvd=$?
expect "спека без секции DONE (feat-e2e-alpha) правилом не затронута" "[ $rcvd -le 1 ] && echo \"\$VD\" | grep -q '${E2E_WARNINGS} [0-9]' && ! echo \"\$VD\" | grep -q 'feat-e2e-alpha.*DONE'" "specification without DONE (feat-e2e-alpha) unaffected"
# форма записи критерия не делает правило «неприменимым»
python - <<'PY'
from pathlib import Path   # отступ перед маркером: гейт обязан видеть и эту форму записи
p = Path("SDD/specs/quick-dod-probe/spec.md")
t = p.read_text(encoding="utf-8")
head, _, _ = t.partition("## DONE")
p.write_text(head.replace("status: done", "status: in-review") + "## DONE (pass/fail критерии)\n"
             + "\n  - [ ] пункт с отступом\n", encoding="utf-8", newline="\n")
PY
sdd validate --fix >>"$STEP_LOG" 2>&1; git add -A >>"$STEP_LOG"; git commit -q -m "dod: пункт с отступом

spec: none" >>"$STEP_LOG" 2>&1
in_approvals sdd approve quick-dod-probe gate2 --by reviewer >>"$STEP_LOG" 2>&1
OUTD6=$(in_approvals sdd approve quick-dod-probe gate4 --by reviewer 2>&1); rcd6=$?
expect "пункт с отступом разобран: gate4 отказывает по неотмеченному, а не проходит как «правила нет»" "[ $rcd6 -eq 1 ] && echo \"\$OUTD6\" | grep -q '${E2E_UNCHECKED}'" "indented unchecked item parsed and rejected at gate4"
OUTD7=$(sdd dod quick-dod-probe 2>>"$STEP_LOG")
expect "sdd dod на форме с отступом: applicable=true" "echo \"\$OUTD7\" | grep -q '\"applicable\": true'" "sdd dod with indentation: applicable=true"
python - <<'PY'
from pathlib import Path   # заголовок есть, пунктов ноль — отдельное состояние, не «секции нет»
p = Path("SDD/specs/quick-dod-probe/spec.md")
t = p.read_text(encoding="utf-8")
head, _, _ = t.partition("## DONE")
p.write_text(head + "## DONE (pass/fail критерии)\n\n", encoding="utf-8", newline="\n")
PY
sdd validate --fix >>"$STEP_LOG" 2>&1; git add -A >>"$STEP_LOG"; git commit -q -m "dod: пустая секция

spec: none" >>"$STEP_LOG" 2>&1
in_approvals sdd approve quick-dod-probe gate2 --by reviewer >>"$STEP_LOG" 2>&1   # секция DONE переписана — gate2 заново
OUTD8=$(in_approvals sdd approve quick-dod-probe gate4 --by reviewer 2>&1); rcd8=$?
expect "пустая секция DONE: gate4 отказывает и называет причину (empty_section)" "[ $rcd8 -eq 1 ] && echo \"\$OUTD8\" | grep -q '${E2E_EMPTY}'" "empty DONE section: gate4 rejects with reason (empty_section)"
OUTD9=$(sdd dod feat-e2e-alpha 2>&1 >>"$STEP_LOG")
expect "спека без секции DONE: sdd dod честно называет класс и отсылает к definition-of-done.md" "echo \"\$OUTD9\" | grep -q '${E2E_CLASS}' && echo \"\$OUTD9\" | grep -q 'definition-of-done.md'" "specification without DONE: sdd dod names the class and points to definition-of-done.md"
rm -rf SDD/specs/quick-dod-probe SDD/approvals/quick-dod-probe.md; sdd validate --fix >>"$STEP_LOG" 2>&1
git add -A >>"$STEP_LOG"; git commit -q -m "cleanup dod probe" >>"$STEP_LOG" 2>&1

step "Интегратор снимает резерв имени после подтверждения основной ветки" "The integrator releases the slug after confirming the default branch"
SDD_HOLDER=$A sdd new feat slug-free --owner alice >>"$STEP_LOG" 2>&1
N0=$(slug_leases_of $A slug:feat-slug-free); rn0=$?
git checkout -q -b spec/feat-slug-free 2>>"$STEP_LOG"; sdd validate --fix >>"$STEP_LOG"; git add -A >>"$STEP_LOG"; SDD_HOLDER=$A git commit -q -m "spec feat-slug-free" >>"$STEP_LOG" 2>&1
N1=$(slug_leases_of $A slug:feat-slug-free); rn1=$?
git checkout -q main && git merge -q --no-ff --no-edit spec/feat-slug-free >>"$STEP_LOG" 2>&1
NLOCAL=$(slug_leases_of $A slug:feat-slug-free); rnlocal=$?
expect "локальное слияние сохраняет резерв" "[ $rnlocal -eq 0 ] && [ \"$NLOCAL\" -eq 1 ]" "local merge keeps the slug reserved"
integrate_remote --post-merge "$(git rev-parse HEAD)" >>"$STEP_LOG" 2>&1; rnmerge=$?
N2=$(slug_leases_of $A slug:feat-slug-free); rn2=$?
expect "slug-lease: была ($N0), в ветке осталась ($N1), после подтверждения main снята ($N2)" "[ $rnmerge -eq 0 ] && [ $rn0 -eq 0 ] && [ $rn1 -eq 0 ] && [ $rn2 -eq 0 ] && [ \"$N0\" -eq 1 ] && [ \"$N1\" -eq 1 ] && [ \"$N2\" -eq 0 ]" "slug lease: before ($N0), retained on branch ($N1), released after confirming main ($N2)"

step "очистка стенда: graph gc / coord purge по префиксу" "test environment cleanup: graph gc / coord purge by prefix"
sdd graph ingest --graph "${SDD_PROJECT}-gcprobe" >>"$STEP_LOG" 2>&1
sdd graph gc --prefix "${SDD_PROJECT}-gcprobe" --yes | grep -q gcprobe; rc=$?
expect "graph gc удалил граф по префиксу" "[ $rc -eq 0 ]" "graph gc deleted graph by prefix"
OUTGC=$(sdd graph gc --prefix "e2e_" --dry-run 2>&1); rc=$?; printf '%s\n' "$OUTGC" >>"$STEP_LOG"
expect "graph gc --prefix с маской %/_ → отказ" "refused_with $rc 1 \"\$OUTGC\" '${E2E_WILDCARD}'" "graph gc --prefix rejects %/_ wildcard"
# Цель РЕСУРСНАЯ, а не задачная, и это не косметика: `task:x#T-01` называет спеку `x`, которой в копии нет,
# и заявка на неё законно отвергается — лизы не возникает, а `purge`
# ниже докладывает ноль вместо одной. Граница «модель судит только свой проект» здесь НЕ спасает: строка
# переопределяет `SDD_PROJECT`, то есть проект заявки совпадает с объявленным именем и считается СВОИМ.
# `resource:` спеки не называет вовсе (`spec_id_of_target` → None), модель её не судит, а предмет шага —
# «в проекте есть лиза, purge по префиксу её удаляет» — сохраняется дословно.
SDD_PROJECT="${SDD_PROJECT}-purge" sdd coord --holder $A claim resource:cmp:x --ttl 60 >>"$STEP_LOG"
# Префикс оканчивается на `-`: без этого раньше маски срабатывает правило «префикс без разделителя» и шаг зеленел бы
# по чужой причине; с `-` отказывает именно проверка маски.
OUTPM=$(sdd coord purge --prefix "%-" 2>&1); rc=$?; printf '%s\n' "$OUTPM" >>"$STEP_LOG"
expect "coord purge --prefix % (маска) → отказ" "refused_with $rc 2 \"\$OUTPM\" 'client_error' '${E2E_MASK}'" "coord purge --prefix rejects % wildcard"
OUTPL=$(sdd coord purge --prefix "${SDD_PROJECT}-purge" 2>&1); rc=$?; printf '%s\n' "$OUTPL" >>"$STEP_LOG"
expect "coord purge: префикс без '-' без --yes → отказ" "refused_with $rc 2 \"\$OUTPL\" 'client_error' '${E2E_YES}'" "coord purge rejects prefix without '-' unless --yes is set"
sdd coord purge --prefix "${SDD_PROJECT}-purge" --yes | grep -q '"leases": 1'; rc=$?
expect "coord purge --yes удалил данные проекта по префиксу" "[ $rc -eq 0 ]" "coord purge --yes removed project data by prefix"

step "conformance в изолированной схеме: coord status во время прогона без schema_mismatch" "conformance in isolated schema: coord status runs without schema_mismatch"
(sdd test conformance > "$SCR/sdd-conf.log" 2>&1 &) ; sleep 6
# Версия схемы берётся ИЗ КОДА, а не литералом: сценарий про отсутствие schema_mismatch во время
# конформанса, а не про конкретное число. Литерал версии падал бы на каждом подъёме схемы —
# то есть ломался бы сценарий, к схеме отношения не имеющий, и ломался бы именно
# потому, что миграция сработала. Тот же приём, что у числа тестов ниже.
SCHEMA_V=$(python -c "from sddcp.coord.store import SCHEMA_VERSION; print(SCHEMA_VERSION)")
sdd coord status | grep -q "\"schema_version\": $SCHEMA_V"; rc=$?
expect "во время conformance общий стенд отвечает штатно (схема $SCHEMA_V)" "[ $rc -eq 0 ]" "shared test environment responds during conformance (schema $SCHEMA_V)"
for i in $(seq 1 40); do grep -q "${E2E_PASSED}" "$SCR/sdd-conf.log" 2>>"$STEP_LOG" && break; sleep 3; done
CONF=$(grep -E "^[0-9]+/[0-9]+ ${E2E_PASSED}" "$SCR/sdd-conf.log" | tail -1)   # число тестов не литералом: новый тест конформанса шаг не ломает
CONF_OK=$(echo "$CONF" | python -c "import re,sys; m=re.match(r'(\d+)/(\d+)', sys.stdin.read().strip() or 'x'); print(int(bool(m) and m.group(1)==m.group(2)))")
expect "conformance завершился зелёным ($CONF, без FAIL)" "[ \"$CONF_OK\" = 1 ] && ! grep -q '^\[FAIL\]' "$SCR/sdd-conf.log"" "conformance passed ($CONF, no FAIL)"

E2E_NEXT_LABEL="graph: ingest and tools"
step "граф: ingest + тулы"
# Предмет шага — сборка графа и его тулы: каждый инструмент судится кодом и содержимым своего ответа, а не печатью.
# Ответ с ключом `error` (пустой граф, неизвестный ресурс) даёт -1, поэтому отказ инструмента не читается как «ноль».
GIN=$(sdd graph ingest 2>&1); rcgi=$?
printf '%s\n' "$GIN" >>"$STEP_LOG"; printf '%s\n' "$GIN" | tail -1
GT=$(python - <<'PY' 2>>"$STEP_LOG"
import json
import sddcp.graph.mcp as m
s = m.graph_status(); i = m.impact("cmp:e2e-root"); w = m.why("feat-e2e-alpha")
ch = (w.get("chains") or [{}])[0]
print(json.dumps({"s_err": s.get("error"), "nodes": sum((s.get("nodes_by_label") or {}).values()),
                  "i_err": i.get("error"), "deps": len(i.get("transitive_dependents") or []),
                  "w_err": w.get("error"), "adrs": len(ch.get("adrs") or [])}, ensure_ascii=False))
PY
); rcgt=$?
echo "  $GT"
GNODES=$(printf '%s' "$GT" | jq "print(d['nodes'] if d['s_err'] is None else -1)" 2>>"$STEP_LOG")
GDEPS=$(printf '%s' "$GT" | jq "print(d['deps'] if d['i_err'] is None else -1)" 2>>"$STEP_LOG")
GADRS=$(printf '%s' "$GT" | jq "print(d['adrs'] if d['w_err'] is None else -1)" 2>>"$STEP_LOG")
expect "graph ingest: код 0" "[ $rcgi -eq 0 ]" "graph ingest: exit 0"
expect "graph_status: граф не пуст (узлов > 0)" "[ $rcgt -eq 0 ] && [ \"${GNODES:--1}\" -gt 0 ]" "graph_status: populated graph (nodes > 0)"
expect "impact cmp:e2e-root: зависимые есть" "[ $rcgt -eq 0 ] && [ \"${GDEPS:--1}\" -ge 1 ]" "impact cmp:e2e-root has dependents"
expect "why feat-e2e-alpha: цепочка с adrs ≥ 1 (решение e2e из шага ADR)" "[ $rcgt -eq 0 ] && [ \"${GADRS:--1}\" -ge 1 ]" "why feat-e2e-alpha: chain with adrs ≥ 1 (e2e decision from ADR step)"
python -c "import sddcp.graph.mcp as m, sys; q=\"MATCH (s:Spec) WHERE s.id CONTAINS 'merge' RETURN s.id\"; sys.exit(0 if m.query_rejection(q) is None and m.graph_query(q).get('rows') is not None and m.query_rejection(\"MATCH (n) SET n.x = 1 RETURN n\") is None and 'error' in m.graph_query(\"MATCH (n) SET n.x = 1 RETURN n\") else 1)"; rc=$?
expect "graph_query: литерал 'merge' проходит regex-слой; SET отвергает сервер (RO_QUERY)" "[ $rc -eq 0 ]" "graph_query: literal 'merge' passes regex check, server rejects SET (RO_QUERY)"
B2=$(sdd graph ingest 2>>"$STEP_LOG" | tail -1); sdd graph status 2>>"$STEP_LOG" | grep -q "\"building\": false"; rc=$?
expect "graph_status: building=false после пересборки" "[ $rc -eq 0 ]" "graph_status: building=false after rebuild"
earlier_gate_records infra-e2e-beta gate4   # предмет шага — warn графа: порядок гейтов соблюдён записями до него
# Причина отказа — та, что в имени шага: warn «авто-ingest не удался» печатается на ЛЮБОЙ отказ ingest (ветка не
# default, нет имени проекта), и без строки «FalkorDB недоступна (…:1)» шаг зеленел бы чужой причиной.
E2E_NEXT_LABEL="approve warns when FalkorDB is unavailable and omits rebuild success"
OUTF=$(FALKOR_PORT=1 in_approvals sdd approve infra-e2e-beta gate4 --by e2e 2>&1); echo "$OUTF" >>"$STEP_LOG"
expect "approve при недоступной FalkorDB печатает warn, а не «пересобран»" "echo \"\$OUTF\" | grep -q '\[warn\] ${E2E_INGEST:-авто-ingest не удался}' && echo \"\$OUTF\" | grep -q '${E2E_FALKOR:-FalkorDB недоступна} ([^)]*:1)'"

step "копии без метки не пишут граф: клон, worktree, архив, cp -r" "unmarked copies leave graph untouched: clone, worktree, archive, cp -r"
# Каталог прогона включён меткой записи графа; его копии метки не несут (клон, worktree, архив) или несут чужую
# (cp -r в другой путь), и ingest в них — отказ своей причиной, а граф проекта не меняется. Контроль первым:
# отметка последней пересборки графа проекта прочитана до копий.
M0=$(sdd graph status 2>>"$STEP_LOG" | jq "print(d.get('ingested_at') or '')")
[ -n "$M0" ] || refuse "отметка пересборки графа проекта до копий не прочитана" "Could not read project graph rebuild stamp before copying"
CP="$(cd .. && pwd)/copies-$$"
rm -rf "$CP" && mkdir -p "$CP/archive" || refuse "каталог копий не создан: $CP" "Could not create copies directory: $CP"
git clone -q . "$CP/clone" >>"$STEP_LOG" 2>&1 || refuse "клон каталога прогона не создан" "Could not clone run directory"
git worktree add -q --detach "$CP/wt" >>"$STEP_LOG" 2>&1 || refuse "worktree каталога прогона не создан" "Could not create worktree for run directory"
git archive HEAD | tar -x -C "$CP/archive" || refuse "архив каталога прогона не распакован" "Could not extract run directory archive"
cp -r . "$CP/cpr" || refuse "копия каталога прогона (cp -r) не создана" "Could not copy run directory with cp -r"
for kind in clone wt archive cpr; do
  if [ "$kind" = cpr ]; then want="${E2E_COPY}"; else want="${E2E_WRITES}"; fi
  OUTC=$(cd "$CP/$kind" && sdd graph ingest 2>&1); rcc=$?
  expect "копия $kind: ingest — отказ «$want»" "[ $rcc -eq 1 ] && echo \"\$OUTC\" | grep -q \"$want\"" "copy $kind: ingest rejected with “$want”"
done
M1=$(sdd graph status 2>>"$STEP_LOG" | jq "print(d.get('ingested_at') or '')")
expect "копии не тронули граф проекта: отметка пересборки прежняя" "[ -n \"$M1\" ] && [ \"$M0\" = \"$M1\" ]" "copies preserved project graph rebuild stamp"
git worktree remove --force "$CP/wt" >>"$STEP_LOG" 2>&1; rm -rf "$CP"

step "граф: кеш имён после пересборки — настоящая FalkorDB" "graph: name cache after rebuild with real FalkorDB"
# Модульная пара мерит НАСТОЯЩИЙ GraphSchema с подменённым транспортом; здесь тот же предмет против
# живого сервера: он один решает, перенумеровываются ли id ключей при пересборке. Пересборка —
# пробный граф, а НЕ `sdd graph ingest`: ingest перенумеровывает ключи не на каждой пересборке
# — поэтому проверка на нём не умела бы краснеть надёжно;
# путь настоящих инструментов после ingest держит соседний шаг «граф: ingest + тулы». Контроль идёт ПЕРВЫМ
# и обязателен: если долгоживущий объект прочитал то же, что свежий, значит сервер ключи НЕ перенумеровал
# и проверка ниже зелена ни от чего. Метки ASCII — вывод читается grep'ом, а не глазами.
python - > "$SCR/graph-cache.log" 2>&1 <<'PY'
import os
from falkordb import FalkorDB
import sddcp.graph.mcp as m

NAME = (os.environ.get("SDD_PROJECT") or "sdd") + "-cacheprobe"
ALPHA, REBUILT = ["alpha", "beta", "gamma"], ["gamma", "beta", "alpha"]


def connect():
    return FalkorDB(host=os.environ["FALKOR_HOST"], port=int(os.environ["FALKOR_PORT"]),
                    password=os.environ.get("FALKOR_PASSWORD") or None)


def build(db, order, values):
    # Значения привязаны к ПОЗИЦИИ, имена — к порядку ключей: при одинаковых значениях перепутанные
    # имена дали бы РАВНЫЕ словари, и контроль соврал бы «не воспроизведено» на верном сервере.
    g = db.select_graph(NAME)
    try:
        g.delete()
    except Exception:
        pass
    g = db.select_graph(NAME)
    g.query("CREATE (:Probe {%s})" % ", ".join("%s: '%s'" % (k, v) for k, v in zip(order, values)))


def read(g):
    return dict(g.query("MATCH (p:Probe) RETURN p").result_set[0][0].properties)


builder = connect()
build(builder, ALPHA, ["A1", "B1", "C1"])
long_lived = connect().select_graph(NAME)
read(long_lived)                                   # кеш имён прогрет, как у живого MCP-сервера
build(builder, REBUILT, ["A2", "B2", "C2"])        # пересборка ЧУЖИМ процессом

fresh = read(connect().select_graph(NAME))
direct = read(long_lived)
m._graph = long_lived


@m.guarded
def tool():
    return read(m.graph())


# У пробного графа нет узла Meta. Сверяем и свойства, и точный ответ о свежести.
from sddcp.cli import command_languages
from sddcp.i18n import using
selection = command_languages([], os.getenv("SDD_LANG"))
note = ("Graph snapshot metadata missing. Run sdd graph ingest" if selection.display == "en" else
        "нет метаданных снимка графа — sdd graph ingest")
expected = {**fresh, "stale": "unknown", "note": note}
with using(selection):
    through = tool()
print("CONTROL_REPRODUCED", direct != fresh)
print("THROUGH_MATCHES_FRESH", through == expected)
if selection.display == "en":
    print("  fresh:", fresh, "| direct read:", direct, "| via wrapper:", through)
else:
    print("  свежий:", fresh, "| прямое чтение:", direct, "| через обёртку:", through)
try:
    connect().select_graph(NAME).delete()
except Exception:
    pass
PY
grep -q "^CONTROL_REPRODUCED True" "$SCR/graph-cache.log"; rc=$?
expect "предмет воспроизведён на живом сервере: долгоживущий процесс читает ЧУЖИЕ имена" "[ $rc -eq 0 ]" "reproduced on live server: long-running process reads names from another graph"
grep -q "^THROUGH_MATCHES_FRESH True" "$SCR/graph-cache.log"; rc=$?
expect "через обёртку инструментов ответ совпадает со свежим процессом ПОЛЕ В ПОЛЕ" "[ $rc -eq 0 ]" "tool wrapper response matches fresh process field for field"
e2e_verdict
