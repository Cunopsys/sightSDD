"""Предпосылки окружения: условия, без которых процесс SDD работает молча неправильно, а не падает.

Модуль не зависит ни от чего, кроме стандартной библиотеки. Его зовут `validate`, вход `sdd hook` и `init`: будь
проверка в `hooks`, `init` и `validate` зависели бы от хуков, а хуки уже зависят от `validate` — цикл в реестре.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

from ..i18n import tr

HOOKS_DIR = "githooks"
HOOKS_PATH_FIX = f"git config core.hooksPath {HOOKS_DIR}"

# Минимум git привязан к ВОЗМОЖНОСТИ, которую продукт зовёт, а не к памяти: самая новая из них —
# `git show --remerge-diff` (собственные файлы merge-коммита в `commit-msg` и `commit-range`), она появилась
# в git 2.36. Тест сверяет это число со всеми опциями git, которые продукт передаёт.
GIT_MIN = (2, 36)
GIT_FEATURE = "git show --remerge-diff"
# Минимум Python этого кода. Равен `requires-python` в pyproject.toml, и тест держит это равенство.
PY_MIN_FALLBACK = (3, 11)
DIST_NAME = "sdd-control-plane"  # имя дистрибутива пакета (`[project].name`); тест держит равенство


def py_min() -> tuple[int, int]:
    """Минимум Python: `Requires-Python` установленного дистрибутива `DIST_NAME`, но не ниже `PY_MIN_FALLBACK`.

    Дистрибутив ищется по имени, а не перебором всех установленных: перебор медленен, а проверка идёт на каждом хуке. Нижняя
    граница — минимум самого этого кода: устаревшая установка или чужая копия с более старым `Requires-Python`
    не может опустить порог ниже того, что этот код требует. Метаданных нет (вендоренный `sddcp`) — минимум кода."""
    try:
        from importlib.metadata import metadata

        spec = metadata(DIST_NAME).get("Requires-Python")
    except Exception:
        spec = None
    m = re.search(r">=\s*(\d+)\.(\d+)", spec or "")
    return max((int(m.group(1)), int(m.group(2))), PY_MIN_FALLBACK) if m else PY_MIN_FALLBACK


def _python_version() -> tuple[int, ...]:
    return tuple(sys.version_info[:3])


def _git_version_text() -> str:
    """Вывод `git --version`; '' — git не найден или не ответил."""
    try:
        return subprocess.run(
            ["git", "--version"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def git_version() -> tuple[int, ...] | None:
    """Версия git числами (`git version 2.40.1` → (2, 40, 1)); None — git не найден или ответ не разобран."""
    m = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", _git_version_text())
    return tuple(int(x) for x in m.groups() if x is not None) if m else None


def _shown(version) -> str:
    return ".".join(str(x) for x in version)


def git_feature_problem(found: str) -> str:
    """Одно сообщение о старом git — и для проверки версии, и для отказа git на самой возможности."""
    return tr(
        "core.prereq.git_feature_problem.1",
        "git ≥ {value1} требуется для `{GIT_FEATURE}` (хуки commit-msg и commit-range), у вас {found}: обновите git",
        value1=_shown(GIT_MIN),
        GIT_FEATURE=GIT_FEATURE,
        found=found,
    )


def problem() -> str:
    """'' — предпосылки запуска выполнены; иначе ОДНО сообщение: что требуется, для чего и что у вас.

    Зовут вход `sdd hook` (до любой проверки) и `sdd init`. Отказ — текстом с именем порога, без трассировки:
    упавший на `--remerge-diff` хук выглядел бы поломкой продукта, а не устаревшим git. Без git ответ ''
    — его отсутствие называет тот, кто git зовёт (вход хука отвечает «git не найден»)."""
    py, need_py = _python_version(), py_min()
    if py[:2] < need_py:
        return tr(
            "core.prereq.problem.1",
            "Python ≥ {value1} требуется (requires-python пакета), у вас {value2}: запустите sdd интерпретатором не "
            "ниже {value3}",
            value1=_shown(need_py),
            value2=_shown(py),
            value3=_shown(need_py),
        )
    git = git_version()
    if git is not None and git[:2] < GIT_MIN:
        return git_feature_problem(_shown(git))
    return ""


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30
    )


def hooks_path_problem(repo: Path) -> str:
    """'' — хуки SDD включены: `core.hooksPath` указывает на каталог `<repo>/githooks`. Иначе — одна строка с
    состоянием и командой починки.

    Три состояния названы порознь, потому что третье git считает нормой:
    - не задан — git ищет хуки в `.git/hooks`, а хуков SDD там нет;
    - указывает на другой существующий каталог — запускаются не хуки SDD;
    - указывает на несуществующий каталог — git молча не запускает НИ ОДНОГО хука: это `--no-verify` на каждом
      коммите, и об этом не говорит никто.
    Относительное значение git считает от корня рабочего дерева (`rev-parse --show-toplevel`), а не от проекта
    SDD: проект может жить в подкаталоге репозитория, и тогда команда починки называет путь от корня
    (`git config core.hooksPath proj/githooks`). Значение читается так, как его видит git в этом процессе:
    `-c core.hooksPath=…` из командной строки приходит сюда через окружение.

    Вне рабочего дерева git и без git ответ '' — хуков там нет вовсе, и настраивать нечего: дерево до `git init`,
    распакованный архив. Отсутствие самого git — забота проверки git, а не этой."""
    try:
        top = _git(repo, "rev-parse", "--show-toplevel")
    except FileNotFoundError:
        return ""
    except (OSError, subprocess.SubprocessError) as exc:
        return tr(
            "core.prereq.hooks_path_problem.1",
            "git не ответил на rev-parse ({exc}) — включены ли хуки SDD, неизвестно: {HOOKS_PATH_FIX}",
            exc=exc,
            HOOKS_PATH_FIX=HOOKS_PATH_FIX,
        )
    if top.returncode != 0:
        if "not a git repository" in top.stderr:
            return ""
        return tr(
            "core.prereq.hooks_path_problem.2",
            "git отказал на rev-parse ({value1}) — включены ли хуки SDD, неизвестно",
            value1=top.stderr.strip()[:200],
        )
    toplevel = Path(top.stdout.strip())
    expected = (Path(repo) / HOOKS_DIR).resolve()
    try:
        shown = Path(os.path.relpath(expected, toplevel.resolve())).as_posix()
    except ValueError:  # другой диск в Windows — относительного пути нет
        shown = expected.as_posix()
    fix = f"git config core.hooksPath {shown}"
    got = _git(repo, "config", "--get", "core.hooksPath")
    value = got.stdout.strip()
    if got.returncode == 1 or (got.returncode == 0 and not value):
        return tr(
            "core.prereq.hooks_path_problem.3",
            "core.hooksPath не задан — git не запускает хуков SDD из {shown}/: {fix}",
            shown=shown,
            fix=fix,
        )
    if got.returncode != 0:
        return tr(
            "core.prereq.hooks_path_problem.4",
            "core.hooksPath не прочитан ({value1}): {fix}",
            value1=got.stderr.strip()[:200],
            fix=fix,
        )
    target = Path(value).expanduser()
    if not target.is_absolute():
        target = toplevel / target
    if not target.is_dir():
        return tr(
            "core.prereq.hooks_path_problem.5",
            "core.hooksPath = «{value}», а каталога {value2} нет — git молча не запускает ни одного хука: {fix}",
            value=value,
            value2=target.as_posix(),
            fix=fix,
        )
    if target.resolve() != expected:
        return tr(
            "core.prereq.hooks_path_problem.6",
            "core.hooksPath = «{value}», а не {shown} — хуки SDD не запускаются: {fix}",
            value=value,
            shown=shown,
            fix=fix,
        )
    return ""
