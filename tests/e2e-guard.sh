#!/usr/bin/env bash
# Предохранитель e2e: прогон идёт только в контуры стенда —
# координация (Postgres) и граф (FalkorDB). Файл `source`-ится из tests/e2e.sh после подстановки умолчаний и
# годится для запуска отдельным процессом: решение — код возврата, а не разбор вывода.
#
# Разрешённые контуры — ТОЧНЫЙ список, не шаблон: шаблон по имени сервиса `…-coord-db:5432` совпадает и с
# контейнером командной базы, у которого то же имя сервиса, и прогоны CI шли бы по командной базе молча.
# Новый стенд — строка в E2E_STAND_HOSTS / E2E_GRAPH_HOSTS, не правка case.
#
# Контур вне списка — отказ rc 2 везде, кроме одного осознанного случая:
#   в пайплайне (переменная CI задана) — отказ всегда, и SDD_E2E_ALLOW_SERVER там не действует: DSN джоба задаётся
#     export'ом в script, и любое «разрешение» в CI не остановило бы ничего — уберут export, прогон пойдёт в тот
#     контур, который доехал;
#   локально — отказ и при явно заданной переменной окружения: унаследованные из профиля SDD_COORD_DSN / FALKOR_PORT
#     и есть «явное задание», и предупреждение вместо отказа пускало бы такой унаследованный прогон
#     в серверный контур. Осознанный прогон против сервера — только SDD_E2E_ALLOW_SERVER=1:
#     переменную с таким именем не наследуют из рецепта.
E2E_STAND_HOSTS="127.0.0.1:5432 localhost:5432 e2e-db:5432"
E2E_GRAPH_HOSTS="127.0.0.1:6379 localhost:6379 e2e-graph:6379"
# Проба контура координации различает три состояния и называет каждое: «строка задана» — `coord_dsn()` не None
# (переменная окружения или [coord] dsn sdd.toml), тот же ответчик, что у координации; контур — `coord_contour()` этой
# строки. Значение строки не печатается: в нём пароль. Вывод пробы держится целиком: упавшая проба называет свою
# причину, а не читается как «не настроено».
E2E_PROBE_OUT=$(python -c "from sddcp.core import common as c; d = c.coord_dsn(); addr = c.coord_contour(d) if d else None; print('E2E_PROBE', 'none' if d is None else 'addr:' + addr if addr else '-')" 2>&1)
E2E_PROBE_RC=$?
E2E_PROBE=$(printf '%s\n' "$E2E_PROBE_OUT" | sed -n 's/^E2E_PROBE //p' | tail -1)
case "$E2E_PROBE_RC:$E2E_PROBE" in
  0:none) E2E_CONTOUR="?";;
  0:-) E2E_CONTOUR="строка задана, контура в ней нет";;
  0:addr:?*) E2E_CONTOUR="${E2E_PROBE#addr:}";;
  *) E2E_CONTOUR="проба упала";;
esac
E2E_GRAPH="${FALKOR_HOST:-127.0.0.1}:${FALKOR_PORT:-6379}"
# e2e.sh считает явность ДО подстановки умолчаний; отдельным процессом — по наличию переменных
if [ -z "${E2E_DSN_EXPLICIT:-}" ]; then
  if [ -n "${SDD_COORD_DSN:-}" ]; then E2E_DSN_EXPLICIT=1; else E2E_DSN_EXPLICIT=0; fi
fi
if [ -z "${E2E_GRAPH_EXPLICIT:-}" ]; then
  if [ -n "${FALKOR_HOST:-}${FALKOR_PORT:-}" ]; then E2E_GRAPH_EXPLICIT=1; else E2E_GRAPH_EXPLICIT=0; fi
fi
echo "  [contour] координация: $E2E_CONTOUR"
echo "  [graph] граф: $E2E_GRAPH"
e2e_in_list(){   # <контур> <список>
  for h in $2; do [ "$1" = "$h" ] && return 0; done
  return 1
}
e2e_guard(){   # <что> <контур> <список> <явно 0|1> <переменные> — решение: 0 пропуск, 2 отказ (печать причины)
  e2e_in_list "$2" "$3" && return 0
  if [ -n "${CI:-}" ]; then
    echo "e2e в пайплайне не запускается против $2 ($1): контур вне списка стенда ($3) — $5; SDD_E2E_ALLOW_SERVER в пайплайне не действует" >&2
    return 2
  fi
  if [ "${SDD_E2E_ALLOW_SERVER:-}" = 1 ]; then
    echo "  внимание: e2e идёт против $2 ($1) — SDD_E2E_ALLOW_SERVER=1, ответственность запускающего"
    return 0
  fi
  if [ "$4" = 1 ]; then
    echo "e2e не запускается против $2 ($1): контур задан переменной окружения ($5) и вне списка стенда ($3) — снимите $5 (профиль, setx) или осознанно SDD_E2E_ALLOW_SERVER=1" >&2
  else
    echo "e2e не запускается против серверного контура ($1): задайте $5 стенда (сейчас $2 из sdd.toml)" >&2
  fi
  return 2
}
case "$E2E_PROBE_RC:$E2E_PROBE" in
  0:none) ;;   # строки нет: до контура дело не дойдёт — откажет coord init
  0:-) echo "e2e не запускается: строка подключения координации задана (SDD_COORD_DSN или [coord] dsn sdd.toml), но контур host:port из неё не читается — что это стенд, не проверить; запишите user@ в строке подключения" >&2; exit 2;;
  0:addr:?*) e2e_guard "координация" "$E2E_CONTOUR" "$E2E_STAND_HOSTS" "$E2E_DSN_EXPLICIT" "SDD_COORD_DSN" || exit 2;;
  *) echo "e2e не запускается: проба контура координации упала (код $E2E_PROBE_RC) — её вывод:" >&2
     printf '%s\n' "$E2E_PROBE_OUT" | sed 's/^/    | /' >&2; exit 2;;
esac
e2e_guard "граф" "$E2E_GRAPH" "$E2E_GRAPH_HOSTS" "$E2E_GRAPH_EXPLICIT" "FALKOR_HOST/FALKOR_PORT" || exit 2
