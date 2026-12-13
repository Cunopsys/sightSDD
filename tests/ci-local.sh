#!/usr/bin/env bash
# Джобы .gitlab-ci.yml в Linux-контейнере ($PYTHON_IMAGE) против compose-стенда — проверка CI до пуша в GitLab.
# Использование: bash tests/ci-local.sh [-v] [job …]     (по умолчанию все, кроме spec-status/coord-gc/graph-sync)
# Требует: docker, `docker compose up -d` (сеть <project>_default, контейнеры <project>-coord-db / -graph-db).
set -u
cd "$(dirname "$0")/.." || exit 1
export MSYS_NO_PATHCONV=1
exec python -m sddcp.ci_local "$@"
