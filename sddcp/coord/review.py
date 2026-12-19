"""Допуск к одному новому claim B. Вызовы хранилища идут под блокировкой проекта, в транзакции операции."""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import subprocess
import uuid

from ..core import common as sdd
from ..core import hooks
from .store import _now

ACTIONS = ("show", "require", "accept", "return", "grant", "revoke", "disable")
TASK = re.compile(r"task:([a-z0-9][a-z0-9-]*)#(T-[0-9]+)")
SHA = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")


def refusal(target, reason):
    return {"ok": False, "target": target, "reason": "review_" + reason}


def pair(target, after):
    a, b = TASK.fullmatch(after), TASK.fullmatch(target)
    return bool(a and b and a[1] == b[1] and a[2] != b[2])


def dependency(target, after, revision):
    """Проверяется сама связь в ревизии ревьюера, без обращения к графу или сети."""
    if not pair(target, after):
        return False
    spec, b = target[5:].split("#")
    a = after.split("#")[1]
    path = f"{sdd.rel_to_repo(sdd.SPECS_DIR)}/{spec}/tasks.md"
    tasks = sdd.parse_tasks_text(sdd.RevisionSource(revision).read(path) or "")
    return sum(t["id"] == a for t in tasks) == 1 and [a in t["deps"] for t in tasks if t["id"] == b] == [True]


def reviewed_lease(sha):
    """Только трейлер проверенного коммита, без поиска по предкам и тексту сообщения."""
    try:
        value = (
            hooks.git(
                "--no-replace-objects",
                "show",
                "-s",
                "--format=%H%n%(trailers:key=Lease,valueonly)",
                sha,
                cwd=str(sdd.REPO),
            )
            .strip()
            .splitlines()
        )
        if len(value) == 2 and value[0] == sha and str(uuid.UUID(value[1])) == value[1]:
            return value[1]
    except (hooks.GitError, hooks.GitMissing, OSError, ValueError):
        pass
    return None


def checkout(sha, branch):
    """Одно ограниченное по времени чтение под lock. Не использовать настройки, скрывающие незнакомые файлы."""
    try:
        proc = subprocess.run(
            [
                "git",
                "--no-optional-locks",
                "status",
                "--porcelain=v2",
                "--branch",
                "--untracked-files=normal",
                "--ignore-submodules=none",
            ],
            cwd=sdd.REPO,
            capture_output=True,
            timeout=3,
        )
        lines = proc.stdout.decode("utf-8").splitlines()
        return (
            proc.returncode == 0
            and not proc.stderr
            and branch != "(detached)"
            and lines[:2] == [f"# branch.oid {sha}", f"# branch.head {branch}"]
            and all(line.startswith("# ") for line in lines[2:])
        )
    except (subprocess.TimeoutExpired, OSError, UnicodeError):
        return False


def decode(raw, project, target):
    """Пустая строка и битые данные никогда не означают, что контроль выключен."""
    try:
        state = json.loads(raw)
        if not isinstance(state, dict) or state["project"] != project or state["target"] != target:
            return None
        if not pair(target, state["after"]) or state["state"] not in (*ACTIONS[1:], "used"):
            return None
        if type(state["cursor"]) is not int or state["cursor"] <= 0:
            return None
        if not all(isinstance(state[k], str) and state[k].strip() for k in ("reviewer", "executor", "branch")):
            return None
        if state["reviewer"] == state["executor"] or dt.datetime.fromisoformat(state["until"]).tzinfo is None:
            return None
        if state["state"] in ("accept", "grant", "used"):
            if not SHA.fullmatch(state["sha"]) or str(uuid.UUID(state["lease_id"])) != state["lease_id"]:
                return None
        return state
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return None


def read(conn, project, target):
    row = conn.execute(
        "SELECT value FROM coord_project_state WHERE project = %s AND key = %s", (project, "review:" + target)
    ).fetchone()
    if row is None:
        return {"project": project, "target": target, "state": "off", "cursor": 0}
    return decode(row["value"], project, target)


def save(store, state, actor):
    project, target = state["project"], state["target"]
    payload = state.copy()
    payload["previous_cursor"] = payload.pop("cursor")
    cursor = store._event(project, "chain_review", target, actor, payload)
    updated = {**state, "cursor": cursor}
    store.conn.execute(
        "INSERT INTO coord_project_state (project,key,value) VALUES (%s,%s,%s) "
        "ON CONFLICT (project,key) DO UPDATE SET value=EXCLUDED.value,updated_at=clock_timestamp()",
        (project, "review:" + target, json.dumps(updated)),
    )
    return {"ok": True, **updated}


def current_completion(conn, state):
    # Даже если completed пережил новый claim, старое решение больше не годится.
    row = conn.execute(
        "SELECT e.kind,e.holder,e.payload FROM events e JOIN completed c "
        "ON c.project=e.project AND c.target=e.target AND c.holder=%s "
        "WHERE e.project=%s AND e.target=%s AND e.kind IN ('claimed','released','expired') "
        "ORDER BY e.cursor DESC LIMIT 1",
        (state["executor"], state["project"], state["after"]),
    ).fetchone()
    return bool(
        row
        and row["kind"] == "released"
        and row["holder"] == state["executor"]
        and row["payload"].get("outcome") == "done"
        and row["payload"].get("lease_id") == state["lease_id"]
    )


def transition(store, project, target, actor, action, cursor, after, executor, branch, ttl_s, sha, note):
    conn = store.conn
    old = read(conn, project, target)
    if old is None:
        return refusal(target, "corrupt")
    if action == "show":
        return {"ok": True, **old, "expired": "until" in old and _now(conn) >= dt.datetime.fromisoformat(old["until"])}
    if os.environ.get("SDD_COORD_NO_LOCK"):
        return refusal(target, "lock_required")
    if type(cursor) is not int or cursor != old["cursor"]:
        return refusal(target, "stale")
    active = old["state"] not in ("off", "disable")
    if action == "require":
        if (
            active
            or executor == actor
            or not pair(target, after)
            or not executor.strip()
            or not branch.strip()
            or type(ttl_s) is not int
            or ttl_s <= 0
        ):
            return refusal(target, "scope")
        spec = "spec:" + target[5:].split("#")[0]
        if conn.execute(
            "SELECT 1 FROM leases WHERE project=%s AND target IN (%s,%s) AND expires_at>clock_timestamp()",
            (project, target, spec),
        ).fetchone():
            return refusal(target, "live")
        try:
            until = (_now(conn) + dt.timedelta(seconds=ttl_s)).isoformat()
        except OverflowError:
            return refusal(target, "scope")
        state = {
            "project": project,
            "target": target,
            "cursor": cursor,
            "after": after,
            "reviewer": actor,
            "executor": executor,
            "branch": branch,
            "sha": None,
            "lease_id": None,
            "until": until,
        }
    else:
        if not active or actor != old["reviewer"]:
            return refusal(target, "reviewer")
        state = old.copy()
        state.pop("started_lease", None)
        if action in ("accept", "return", "grant"):
            if not SHA.fullmatch(sha):
                return refusal(target, "sha")
            if action == "grant" and (old["state"] != "accept" or sha != old["sha"]):
                return refusal(target, "accept_required")
            if action == "accept":
                lease = reviewed_lease(sha)
                if not lease or not dependency(target, state["after"], sha):
                    return refusal(target, "commit")
                state["lease_id"] = lease
            if action == "return":
                state["lease_id"] = None
            state["sha"] = sha
            if action != "return":
                if not current_completion(conn, state):
                    return refusal(target, "completion")
                if _now(conn) >= dt.datetime.fromisoformat(state["until"]):
                    return refusal(target, "expired")
        elif action not in ("revoke", "disable"):
            return refusal(target, "action")
    return save(store, {**state, "state": action, "note": note}, actor)


def admission(conn, project, target, holder, verify):
    """Пара (отказ, расходуемое разрешение). Ни отказ, ни конфликт ресурсов не расходуют допуск."""
    if target.startswith("spec:"):
        prefix = "review:task:" + target[5:] + "#"
        for row in conn.execute(
            "SELECT key,value FROM coord_project_state WHERE project=%s AND starts_with(key,%s)", (project, prefix)
        ).fetchall():
            rule = decode(row["value"], project, row["key"][7:])
            if not rule or rule["state"] != "disable":
                return refusal(target, "task_required"), None
    if not target.startswith("task:"):
        return None, None
    state = read(conn, project, target)
    if state is None:
        return refusal(target, "corrupt"), None
    if state["state"] in ("off", "disable"):
        return None, None
    if os.environ.get("SDD_COORD_NO_LOCK"):
        return refusal(target, "lock_required"), None
    if conn.execute("SELECT 1 FROM leases WHERE project=%s AND target=%s FOR UPDATE", (project, target)).fetchone():
        # Строка не исчезнет до ON CONFLICT. Пустой словарь отличает продление под контролем от обычного.
        return None, {}
    if state["executor"] != holder:
        return refusal(target, "executor"), None
    if state["state"] != "grant":
        return refusal(
            target,
            {
                "require": "required",
                "accept": "grant_required",
                "return": "returned",
                "revoke": "revoked",
                "used": "used",
            }[state["state"]],
        ), None
    if not current_completion(conn, state):
        return refusal(target, "completion"), None
    if not verify or not verify(state["sha"], state["branch"]):
        return refusal(target, "checkout"), None
    if _now(conn) >= dt.datetime.fromisoformat(state["until"]):
        return refusal(target, "expired"), None
    return None, state
