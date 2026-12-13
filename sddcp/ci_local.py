"""`python -m sddcp.ci_local [job…]` / `sdd test ci-local` — джобы `.gitlab-ci.yml` в Linux-контейнере.

Эмуляция раннера для проверки CI до первого пуша в GitLab: минимальный разбор yaml (variables, default/
.with-git before_script, script/extends/variables джобов), клон репозитория с полной историей во временный
каталог (LF, без autocrlf), запуск каждого джоба в `$PYTHON_IMAGE` (`docker run`) в сети compose-стенда с
Postgres/FalkorDB стенда по именам контейнеров и изолированным `SDD_PROJECT`. Джобы выбираются явно (по
умолчанию все, кроме `spec-status`/`coord-gc`/`graph-sync`/`sdd-integrate`).

Из `rules` эмулируется ровно одно — `exists`, потому что от него зависит, СОЗДАСТ ли GitLab джоб на этом
дереве вообще: джоб, у которого КАЖДОЕ правило несёт `exists:` и ни один его шаблон не совпал среди файлов
клона, не запускается, печатает `[SKIP] <джоб>: rules: exists не совпало в клоне (<шаблоны>)` и называется
в итоговой строке поимённо (`…; SKIP: <джобы>`) — в счёт зелёных и красных он не входит и код выхода не
меняет, но и молча итог зелёным не делает. Шаблон понимается, как у GitLab: `*` не пересекает `/`, `**/` —
ноль и больше каталогов; совпадение ищется среди ФАЙЛОВ клона (`Path.glob` от его корня, без `.git/`), а не
сравнением строки с шаблоном. Правило без `exists` (или набор, где такое правило есть хоть одно) — джоб
запускается: судить его эмулятор не берётся, и лишний прогон дешевле молчаливого пропуска. Условия `if:` и
`changes:`, merged results и артефакты не эмулируются.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

from .core import common as sdd
from .core import hooks
from .i18n import LANGUAGES, tr

DEFAULT_SKIP = {
    "spec-status",
    "coord-gc",
    "graph-sync",
    "sdd-integrate",
}  # sdd-integrate: push от бота в main — только в GitLab
STAND = (
    sdd.config().get("project", {}).get("name") or sdd.project_name()
)  # имя стенда из sdd.toml, не из SDD_PROJECT env
NETWORK = os.environ.get("SDD_CI_NETWORK", f"{STAND}_default")
PIP_VOLUME = os.environ.get("SDD_CI_PIP_VOLUME", f"{STAND}-ci-pip")


def parse_ci(text: str) -> dict:
    """Минимальный разбор .gitlab-ci.yml: верхнеуровневые ключи → {variables, before_script, script, extends, rules}.

    `rules` — список правил джоба, у каждого `{"exists": [шаблоны] | None}`: `None` значит «`exists` у правила
    нет или он записан формой, которую разбор не читает», и такое правило джоб не пропускает. `rules:` читается
    только на уровне джоба (отступ 2): правила `include:` лежат глубже и джобом не являются."""
    top: dict[str, dict] = {}
    cur = None
    sub = None
    rule_key = None  # ключ правила, под которым идут строки блочного списка (`exists:` без значения)
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip())
        if indent == 0 and line.endswith(":"):
            cur = line[:-1].strip()
            top[cur] = {"variables": {}, "before_script": [], "script": [], "extends": None, "rules": []}
            sub = None
            continue
        if cur is None:
            continue
        s = line.strip()
        if cur == "variables" and indent == 2 and ":" in s:  # верхнеуровневый блок variables
            k, v = s.split(":", 1)
            top[cur]["variables"][k.strip()] = _yaml_scalar(v.strip())
            continue
        if indent == 2:
            if s in ("variables:", "before_script:", "script:", "rules:"):
                sub = s[:-1]
            elif s.startswith("extends:"):
                top[cur]["extends"] = s.split(":", 1)[1].strip().strip("\"'")
                sub = None
            else:
                sub = None
            rule_key = None
            continue
        if sub == "variables" and indent == 4 and ":" in s:
            k, v = s.split(":", 1)
            top[cur]["variables"][k.strip()] = _yaml_scalar(v.strip())
        elif sub in ("before_script", "script") and indent == 4 and s.startswith("- "):
            top[cur][sub].append(_yaml_scalar(s[2:].strip()))
        elif sub == "rules":
            rule_key = _rule_line(top[cur]["rules"], indent, s, rule_key)
    for job in top.values():  # `exists:` без единого шаблона судить не по чему — правило как без `exists`
        for rule in job["rules"]:
            if not rule["exists"]:
                rule["exists"] = None
    return top


def _rule_line(rules: list[dict], indent: int, s: str, rule_key: str | None) -> str | None:
    """Одна строка блока `rules:`; возвращает ключ, под которым могут идти элементы блочного списка.

    Правило — элемент списка на отступе 4 (`- if: …` или `- exists: […]`), его прочие ключи — на отступе 6,
    элементы блочного списка `exists:` — глубже. Форма, которую разбор не узнал внутри `exists` (например,
    `paths:` вложенным ключом), делает правило НЕСУДИМЫМ (`None`), а не пустым: пропуск по непрочитанному
    правилу был бы молчаливым."""
    if indent == 4 and s.startswith("- "):
        rules.append({"exists": None})
        s, rule_key = s[2:].strip(), None
    elif not rules:
        return None
    rule = rules[-1]
    if indent > 6 and rule_key == "exists":
        if s.startswith("- ") and rule["exists"] is not None:
            rule["exists"].append(_yaml_scalar(s[2:].strip()))
        else:
            rule["exists"] = None
        return rule_key
    if ":" not in s:
        return None
    key, val = (part.strip() for part in s.split(":", 1))
    if key != "exists":
        return key
    val = re.sub(r"\s+#.*$", "", val)
    if not val:
        rule["exists"] = []
    elif val.startswith("[") and val.endswith("]"):
        rule["exists"] = [_yaml_scalar(x) for x in val[1:-1].split(",") if x.strip()]
    elif val.startswith(("{", "[")):
        rule["exists"] = None
    else:
        rule["exists"] = [_yaml_scalar(val)]
    return key


def exists_matches(pattern: str, clone: Path) -> bool:
    """Есть ли среди ФАЙЛОВ клона путь под шаблоном `exists` — как у GitLab: `*` не пересекает `/`, `**/` —
    ноль и больше каталогов. Ищется `Path.glob` от корня клона (каталог `.git/` не в счёт), а не сравнением
    строки с шаблоном: строка не знает, какие файлы в дереве есть. Шаблон, который `glob` не принял, —
    «совпало»: судить по нему эмулятор не берётся, и джоб идёт."""
    pat = pattern.strip().lstrip("/")
    if not pat:
        return False
    opts = {"case_sensitive": True} if sys.version_info >= (3, 12) else {}  # GitLab различает регистр
    try:
        for hit in clone.glob(pat, **opts):
            rel = hit.relative_to(clone)
            if rel.parts and rel.parts[0] == ".git":
                continue
            if hit.is_file():
                return True
    except (ValueError, NotImplementedError, OSError):
        return True
    return False


def exists_skip(rules: list[dict], clone: Path) -> list[str] | None:
    """Шаблоны, из-за которых GitLab НЕ создаст джоб на этом клоне, или `None` — джоб запускается.

    Пропуск — только когда правила есть, у КАЖДОГО из них `exists` с шаблонами, и ни один шаблон не совпал:
    GitLab создаёт джоб, если сработало хоть одно правило, а правило с несовпавшим `exists` не срабатывает ни
    при каком `if:`. Правило без `exists` эмулятор не судит (его `if:` не вычисляется) — джоб идёт."""
    if not rules or any(rule["exists"] is None for rule in rules):
        return None
    patterns = list(dict.fromkeys(p for rule in rules for p in rule["exists"]))
    if any(exists_matches(p, clone) for p in patterns):
        return None
    return patterns


def _yaml_scalar(v: str) -> str:
    v = v.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in ('"', "'"):
        return v[1:-1]
    return re.sub(r"\s+#.*$", "", v)


def job_plan(ci: dict, name: str) -> dict:
    job = ci[name]
    base = ci.get(job["extends"]) if job["extends"] else None
    before = base["before_script"] if base and base["before_script"] else ci.get("default", {}).get("before_script", [])
    variables = {
        **ci.get("variables", {}).get("variables", {}),
        **(base["variables"] if base else {}),
        **job["variables"],
    }
    rules = job["rules"] or (base["rules"] if base else [])  # `extends` отдаёт правила, если у джоба своих нет
    return {"name": name, "before_script": before, "script": job["script"], "variables": variables, "rules": rules}


def job_names(ci: dict) -> list[str]:
    return [
        k
        for k, v in ci.items()
        if v["script"] and not k.startswith(".") and k not in ("default", "variables", "stages")
    ]


def prepare_clone(repo: Path, work: Path) -> dict[str, str]:
    """Клон с LF. Ветки remote видны в исходном репозитории и могут отсутствовать в клоне."""
    subprocess.run(["git", "-c", "core.autocrlf=false", "clone", "-q", "--no-local", str(repo), str(work)], check=True)
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=work, capture_output=True, text=True, check=True
    ).stdout.strip()
    target = hooks.default_branch(cwd=str(repo))
    ref = hooks.remote_default_ref(cwd=str(repo)) or f"refs/heads/{target}"
    base = hooks.git("merge-base", ref, head, cwd=str(repo), check=False).strip()
    subprocess.run(["git", "branch", "-q", "--track", target, f"origin/{target}"], cwd=work, capture_output=True)
    return {
        "CI_COMMIT_SHA": head,
        "CI_MERGE_REQUEST_DIFF_BASE_SHA": base,
        "CI_COMMIT_BEFORE_SHA": base,
        "CI_PIPELINE_SOURCE": "merge_request_event",
        "CI_MERGE_REQUEST_TARGET_BRANCH_NAME": target,
        "CI_PIPELINE_ID": "local",
        "CI_PROJECT_DIR": "/work",
        "GIT_DEPTH": "0",
        "CI": "true",
        "GITLAB_CI": "true",
    }


def run_job(plan: dict, work: Path, env: dict[str, str], image: str) -> tuple[int, float, str]:
    script = "\n".join(["set -e"] + plan["before_script"] + plan["script"])
    cmd = [
        "docker",
        "run",
        "--rm",
        "--network",
        NETWORK,
        "-v",
        f"{work.as_posix()}:/work",
        "-v",
        f"{PIP_VOLUME}:/root/.cache/pip",
        "-w",
        "/work",
        "-e",
        "PIP_CACHE_DIR=/root/.cache/pip",
    ]
    for k, v in env.items():
        cmd += ["-e", f"{k}={v}"]
    cmd += [image, "sh", "-c", script]
    t0 = time.time()
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return proc.returncode, time.time() - t0, (proc.stdout + proc.stderr)


def cleanup_project(project: str) -> None:
    """Вычистить изолированный проект стенда: координация (Postgres) и граф (FalkorDB)."""
    try:
        import psycopg

        # Координация здесь НУЖНА (`warn=True`): без неё чистка проекта стенда не делается вовсе, и шаг
        # обязан сказать об этом, а не промолчать.
        dsn = sdd.coord_dsn(warn=True)
        if dsn:
            with psycopg.connect(dsn, autocommit=True, connect_timeout=5) as c:
                for table, col in (
                    ("events", "project"),
                    ("leases", "project"),
                    ("completed", "project"),
                    ("coord_seq", "namespace"),
                    ("idempotency", "project"),
                ):
                    c.execute(f"DELETE FROM {table} WHERE {col} LIKE %s", (project + "%",))
    except Exception as exc:
        print(tr("ci_local.cleanup_project.1", "[warn] очистка координации: {exc}", exc=exc))
    try:
        from falkordb import FalkorDB

        host, port, password = sdd.stand_graph_contour()  # граф стенда, не [graph] toml
        db = FalkorDB(host=host, port=port, password=password)
        for name in db.list_graphs():
            if name.startswith(project):
                db.select_graph(name).delete()
    except Exception as exc:
        print(tr("ci_local.cleanup_project.2", "[warn] очистка графа: {exc}", exc=exc))


def main(argv: list[str] | None = None) -> int:
    sdd.setup_stdout()
    args = list(argv if argv is not None else sys.argv[1:])
    verbose = "-v" in args
    args = [a for a in args if a != "-v"]
    if shutil.which("docker") is None:
        print(tr("ci_local.main.1", "docker не найден — ci-local требует Docker (compose-стенд)"))
        return 2
    dirty = subprocess.run(
        ["git", "status", "--porcelain"], cwd=sdd.REPO, capture_output=True, text=True
    ).stdout.strip()
    if dirty:
        print(
            tr(
                "ci_local.main.2",
                "[warn] рабочее дерево не чистое ({len} файлов): ci-local проверяет ЗАКОММИЧЕННОЕ состояние (клон HEAD)",
                len=len(dirty.splitlines()),
            )
        )
    with tempfile.TemporaryDirectory(prefix="sdd-ci-local-") as tmp:
        work = Path(tmp) / "repo"
        return run_clone(work, prepare_clone(sdd.REPO, work), args, verbose)


def _gates_skipped(output: str) -> bool:
    return bool(re.search(r"(?m)^gates (?:check|emit): \[gates\] mode = approvals(?:\s|$)", output))


def run_clone(work: Path, ci_env: dict[str, str], args: list[str], verbose: bool) -> int:
    print(tr("ci_local.run_clone.1", "ci-local: коммит {CI_COMMIT_SHA}", CI_COMMIT_SHA=ci_env["CI_COMMIT_SHA"]))
    try:
        ci = parse_ci((work / ".gitlab-ci.yml").read_text(encoding="utf-8"))
    except (OSError, UnicodeError):
        print(tr("ci_local.run_clone.2", "не удалось прочитать .gitlab-ci.yml из клона в UTF-8"))
        return 2
    names = args or [n for n in job_names(ci) if n not in DEFAULT_SKIP]
    unknown = [n for n in names if n not in ci]
    if unknown:
        print(
            tr(
                "ci_local.run_clone.3",
                "неизвестные джобы: {value1}; доступны: {value2}",
                value1=", ".join(unknown),
                value2=", ".join(job_names(ci)),
            )
        )
        return 2
    image = ci.get("variables", {}).get("variables", {}).get("PYTHON_IMAGE", "python:3.12-slim")
    project = f"ci-local-{uuid.uuid4().hex[:8]}"
    coord_host, graph_host = f"{STAND}-coord-db", f"{STAND}-graph-db"
    coord_dsn = os.environ.get("SDD_CI_COORD_DSN", f"postgresql://sdd:sdd@{coord_host}:5432/sdd_coord")
    stand = {
        "SDD_COORD_DSN": coord_dsn,
        "SDD_CONFORMANCE_DSN": coord_dsn,  # services: не поднимаются — conformance идёт в Postgres стенда (своя схема)
        "FALKOR_HOST": os.environ.get("SDD_CI_FALKOR_HOST", graph_host),
        "FALKOR_PORT": "6379",
        "SDD_PROJECT": project,
        "SDD_GATES_MODE": os.environ.get("SDD_GATES_MODE", ""),
        "PYTHONIOENCODING": "utf-8",
    }
    if os.environ.get("SDD_LANG") in LANGUAGES:
        stand["SDD_LANG"] = os.environ["SDD_LANG"]
    print(
        tr(
            "ci_local.run_clone.4",
            "ci-local: образ {image}, сеть {NETWORK}, проект {project}, клон {work}",
            image=image,
            NETWORK=NETWORK,
            project=project,
            work=work,
        )
    )
    results = []
    skipped: list[str] = []
    rows: list[tuple[str, str, str]] = []
    started = False
    try:
        for name in names:
            plan = job_plan(ci, name)
            patterns = exists_skip(plan["rules"], work)
            if patterns is not None:
                skipped.append(name)
                rows.append((name, "SKIP", "—"))
                print(
                    tr(
                        "ci_local.run_clone.5",
                        "[SKIP] {name}: rules: exists не совпало в клоне ({value2})",
                        name=name,
                        value2=", ".join(patterns),
                    )
                )
                continue
            script = "\n".join(plan["before_script"] + plan["script"])
            if re.search(r"\$\{?CI_(MERGE_REQUEST_DIFF_BASE_SHA|COMMIT_BEFORE_SHA)\b", script):
                base = ci_env["CI_MERGE_REQUEST_DIFF_BASE_SHA"]
                target = ci_env["CI_MERGE_REQUEST_TARGET_BRANCH_NAME"]
                if not base or base == ci_env["CI_COMMIT_SHA"]:
                    status = "NOOP" if base else "FAIL"
                    reason = (
                        tr(
                            "ci_local.run_clone.6",
                            "пустой диапазон",
                        )
                        if base
                        else tr(
                            "ci_local.run_clone.7",
                            "не удалось определить общую базу",
                        )
                    )
                    print(
                        tr(
                            "ci_local.run_clone.8",
                            "[{status}] {name}: {reason} с веткой {target}",
                            status=status,
                            name=name,
                            reason=reason,
                            target=target,
                        )
                    )
                    results.append((name, 0 if base else 1, 0.0, bool(base)))
                    rows.append((name, status, "—"))
                    continue
            env = {**plan["variables"], **ci_env, **stand}
            env = {k: v for k, v in env.items() if k not in ("PIP_CACHE_DIR",)}
            started = True
            rc, dt, out = run_job(plan, work, env, image)
            noop = rc == 0 and _gates_skipped(out)
            results.append((name, rc, dt, noop))
            rows.append(
                (
                    name,
                    "NOOP" if noop else "PASS" if rc == 0 else "FAIL",
                    tr("ci_local.run_clone.11", "{dt:.0f} с", dt=dt),
                )
            )
            print(
                tr(
                    "ci_local.run_clone.12",
                    "[{value1}] {name} ({dt:.0f} с)",
                    value1="NOOP" if noop else "PASS" if rc == 0 else "FAIL",
                    name=name,
                    dt=dt,
                )
            )
            if noop:
                print(
                    tr(
                        "ci_local.run_clone.13",
                        "    [warn] джоб выполнился как no-op (в GitLab его rules требуют переменную, например "
                        "SDD_GATES_MODE=mr) — не считается зелёным",
                    )
                )
            if rc != 0 or verbose:
                print("\n".join("    " + ln for ln in out.strip().splitlines()[-40:]))
    finally:
        if started:
            cleanup_project(project)
    print(tr("ci_local.run_clone.14", "\n| job | статус | время |\n|---|---|---|"))
    for name, status, took in rows:
        print(f"| {name} | {status} | {took} |")
    failed = [n for n, rc, _, _ in results if rc != 0]
    print("\n" + summary_line(results, skipped))
    return 1 if failed else 0


def summary_line(results: list[tuple[str, int, float, bool]], skipped: list[str]) -> str:
    """Итоговая строка: зелёные из ЗАПУЩЕННЫХ, затем FAIL, no-op и SKIP поимённо.

    Пропущенный по `exists` джоб в счёт не входит ни зелёным, ни красным, но назван: иначе прогон, где
    пропущено всё, выглядел бы зелёным без единого исполненного джоба."""
    failed = [n for n, rc, _, _ in results if rc != 0]
    noops = [n for n, _, _, noop in results if noop]
    return (
        tr(
            "ci_local.summary_line.1",
            "{value1}/{len} джобов зелёные",
            value1=len(results) - len(failed) - len(noops),
            len=len(results),
        )
        + (f"; FAIL: {', '.join(failed)}" if failed else "")
        + (f"; no-op: {', '.join(noops)}" if noops else "")
        + (f"; SKIP: {', '.join(skipped)}" if skipped else "")
    )


if __name__ == "__main__":
    sys.exit(main())
