"""Optional read-only coordination evidence. A live observation is not a Git snapshot."""

from __future__ import annotations

import hashlib
import os
import re
from datetime import UTC, datetime

from . import common as sdd
from .trace import _STAMP


def _actor(value):
    """Stable pseudonyms for matching executor and reviewer without disclosing workstation paths."""
    if not isinstance(value, str) or not value:
        return None
    return "actor-" + hashlib.sha256(value.encode()).hexdigest()[:12]


def _pages(service, out, gaps, limit=200, pages=50):
    high = service.store.stats(service.project)["last_cursor"]
    out.update(through=high, read_through=0)
    cursor = 0
    for _ in range(pages):
        if cursor >= high:
            return
        batch = service.changes(cursor, limit)
        out.setdefault("oldest_cursor", batch.get("oldest_cursor"))
        if batch.get("resync"):
            gaps.append("events_resync")
        start = cursor
        for event in batch["events"]:
            seq = event["cursor"]
            if seq <= cursor:
                continue
            if seq > high:
                break
            cursor = seq
            out["read_through"] = seq
            yield event
        if start == cursor:
            break
    if cursor < high:
        gaps.append("events_incomplete")


def _stamp(value):
    m = _STAMP.match(value) if isinstance(value, str) else None
    return m[1] if m else None


def _remark(event, p, report, history, gaps):
    rid = p.get("id")
    spec = report["spec"]
    if p.get("spec") != spec or not isinstance(rid, str) or not re.fullmatch(re.escape(spec) + r"#\d+", rid):
        gaps.append("event_scope")
        return None
    if p.get("req") and p["req"] not in [r["id"] for r in report["requirements"]]:
        return None
    state = p.get("state")
    if state not in ("open", "accepted", "rejected"):
        gaps.append("event_scope")
        return None
    sha = _stamp(p.get("text" if state == "open" else "why"))
    if not sha or sha not in history.parents:
        gaps.append("remark_revision")
    return dict(
        id=rid,
        req=p.get("req") or None,
        state=state,
        sha=sha,
        reachable=sha in history.parents,
        cursor=event["cursor"],
        by=_actor(p.get("by" if state == "open" else "resolved_by")),
    )


def _review(state, report, history, targets, gaps):
    from ..coord.review import ACTIONS, pair, reviewed_lease

    target, after = state.get("target"), state.get("after")
    if not isinstance(target, str) or not isinstance(after, str) or not pair(target, after):
        gaps.append("event_scope")
        return None
    if target not in targets and after not in targets:
        return None
    a, b = after.split("#")[1], target.split("#")[1]
    declared = any(
        (t["id"] == a and b in t["dependents"]) or (t["id"] == b and a in t["deps"]) for t in report["tasks"]
    )
    if not declared:
        gaps.append("event_scope")
        return None
    action = state.get("state")
    if action not in (*ACTIONS, "used") or action == "show" or state.get("project") != report["project"]:
        gaps.append("event_scope")
        return None
    sha = state.get("sha")
    if sha is not None and (not isinstance(sha, str) or not re.fullmatch(r"[a-f0-9]{40}(?:[a-f0-9]{24})?", sha)):
        gaps.append("event_scope")
        return None
    reviewer, executor = _actor(state.get("reviewer")), _actor(state.get("executor"))
    if not reviewer or not executor or reviewer == executor:
        gaps.append("event_scope")
        return None
    verified = sha in history.parents
    if action in ("accept", "grant") and sha != report["commit"]:
        gaps.append("recheck_decision")
    if action in ("accept", "grant", "used"):
        verified = bool(verified and state.get("lease_id") and reviewed_lease(sha) == state["lease_id"])
        if not verified:
            gaps.append("review_revision")
    return dict(
        state=action,
        sha=sha,
        cursor=state["cursor"],
        after=after,
        target=target,
        reviewer=reviewer,
        executor=executor,
        sha_matches=bool(verified and sha == report["commit"]),
    )


def observe(service, report, history, out, gaps):
    from ..coord.service import fold_remarks, orphan_resolves

    spec = report["spec"]
    targets = {"task:" + spec + "#" + t["id"] for t in report["tasks"]}
    candidates = targets | {"task:" + spec + "#" + dep for t in report["tasks"] for dep in t["dependents"] + t["deps"]}
    previous = {}
    leases = {}
    out["task_activity"] = []
    remarks = []
    for event in _pages(service, out, gaps):
        kind, target = event.get("kind"), event.get("target")
        p = event.get("payload")
        if not isinstance(p, dict):
            continue
        if kind in ("claimed", "released", "expired") and target in candidates:
            leases[target] = event
            out["task_activity"].append(
                dict(
                    cursor=event["cursor"],
                    target=target,
                    kind=kind,
                    actor=_actor(event.get("holder")),
                    done=kind == "released" and p.get("outcome") == "done",
                )
            )
        if kind == "remark" and target == "spec:" + spec:
            item = _remark(event, p, report, history, gaps)
            if item:
                remarks.append(event)
                out["remarks"].append(item)
        elif kind == "chain_review" and isinstance(target, str) and target.startswith("task:" + spec + "#"):
            if p.get("target") != target:
                gaps.append("event_scope")
                continue
            row = _review({**p, "cursor": event["cursor"]}, report, history, targets, gaps)
            if row:
                if p.get("previous_cursor") != previous.get(target, 0):
                    gaps.append("events_incomplete")
                previous[target] = event["cursor"]
                candidates.add(target)
                out["reviews"].append(row)
    if orphan_resolves(remarks):
        gaps.append("orphan_remark")
    folded = fold_remarks(remarks)
    for row in out["remarks"]:
        row["latest_recorded"] = folded.get(row["id"], {}).get("cursor") == row["cursor"]
    completed = None
    for target in sorted(candidates):
        saved = service.review(target, action="show")
        if not saved.get("ok"):
            gaps.append("events_incomplete")
            continue
        if saved.get("state") == "off":
            continue
        row = _review(saved, report, history, targets, gaps)
        if row:
            if row["cursor"] != previous.get(target):
                gaps.append("events_incomplete")
            row["expired"] = saved.get("expired") is True
            if row["state"] in ("accept", "grant"):
                if completed is None:
                    completed = {(r["target"], r["holder"]) for r in service.store.completed(service.project)}
                last = leases.get(row["after"], {})
                row["completion_observed"] = bool(
                    (row["after"], saved["executor"]) in completed
                    and last.get("kind") == "released"
                    and last["holder"] == saved["executor"]
                    and last["payload"].get("outcome") == "done"
                    and last["payload"].get("lease_id") == saved.get("lease_id")
                )
                if not row["completion_observed"] or row["expired"]:
                    gaps.append("recheck_decision")
            out["rules"].append(row)


def coordination(report, history):
    out = {"observed_at": datetime.now(UTC).isoformat(), "remarks": [], "reviews": [], "rules": []}
    report["coordination"] = out
    gaps = report["gaps"]
    # Reaching the final cursor cannot prove that older pairs have not both expired.
    gaps.append("retention_unknown")
    dsn = os.environ.get("SDD_COORD_DSN")
    if not dsn:
        gaps.append("events_unavailable")
        return
    try:
        project = sdd.configured_project_name()
        if not project or project != report["project"]:
            gaps.append("event_scope")
            return
        from ..coord.service import CoordService
        from ..coord.store import open_store

        store = open_store(dsn)
        try:
            observe(CoordService(store, project, "trace-reader"), report, history, out, gaps)
            report["sources"].append("coordination")
        finally:
            store.close()
    except Exception:
        # Optional backend errors may include a connection string or machine identity.
        gaps.append("events_unavailable")
