"""Read the documented part of a requirement's history at a fixed Git revision."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from collections import Counter
from functools import cache
from itertools import zip_longest

from ..i18n import tr
from . import common as sdd
from .hooks import GitError, GitMissing, git
from .validate import approval_records_text, cat_file_batch, drift_of_record, gate_commit_record


class TraceError(ValueError):
    """Stable reason for an invalid query or unreadable snapshot."""


def resolve(ref: str) -> str:
    if not ref or ref.startswith("-") or any(ord(char) < 32 for char in ref):
        raise TraceError("invalid_ref")
    # rev-parse returns success even for an ambiguous branch/tag name. Keep stderr.
    resolved = subprocess.run(
        ["git", "-c", "core.warnAmbiguousRefs=true", "rev-parse", "--verify", f"{ref}^{{commit}}"],
        cwd=sdd.REPO,
        capture_output=True,
        timeout=60,
    )
    sha = resolved.stdout.decode("ascii", "replace").strip()
    if resolved.returncode or resolved.stderr or not re.fullmatch(r"[a-f0-9]{40}(?:[a-f0-9]{24})?", sha):
        raise TraceError("invalid_ref")
    return sha


def identity(target: str) -> tuple[str, str]:
    spec, _, key = target.partition("#")
    if not sdd.parse_spec_id(spec) or not re.fullmatch(r"(?:REQ|NFR|T)-[0-9]+", key):
        raise TraceError("invalid_target")
    return spec, key


class History:
    """One history walk, shared by all records. No commit messages in the response."""

    def __init__(self, commit: str, spec: str, shared: History | None = None):
        self.commit = commit
        self.parents = {}
        self.changes = []
        # Only share immutable lookups during this query. Reachability belongs to each snapshot.
        self.resolved = shared.resolved if shared else {}
        self.verify_pairs = shared.verify_pairs if shared else cache(_verified_pairs)
        self.differences = {}
        self.sides = {}
        self.cwd = str(sdd.REPO)
        self.shallow = git("rev-parse", "--is-shallow-repository", cwd=self.cwd).strip() == "true"
        fmt = "--format=%H%x00%T%x00%P%x00%(trailers:key=spec,valueonly,separator=%x2c)"
        fields = git("log", "-z", fmt, commit, "--", cwd=self.cwd).split("\0")
        if fields[-1] or len(fields) % 4 != 1 or fields[0] != commit:
            raise TraceError("git_history")
        self.tree = fields[1]
        for i in range(0, len(fields) - 1, 4):
            sha, _, parents, trailers = fields[i : i + 4]
            self.parents[sha] = parents.split()
            if trailers.strip() == spec:
                self.changes.append({"commit": sha, "scope": "spec", "source": "git:spec"})

    def lookup(self, short: str | None) -> str | None:
        if not short or not re.fullmatch(r"[0-9a-f]{7,64}", short):
            return None
        if short not in self.resolved:
            try:
                self.resolved[short] = resolve(short)
            except TraceError:
                self.resolved[short] = ""
        sha = self.resolved[short]
        return sha if sha.startswith(short) and sha in self.parents else None

    def merged_changes(self, parents):
        """Only commits introduced by the second parent that explicitly name this spec."""
        if len(parents) != 2 or self.shallow:
            return []
        key = tuple(parents)
        if key not in self.sides:
            side = set(git("rev-list", f"{parents[0]}..{parents[1]}", cwd=self.cwd).split())
            self.sides[key] = [r["commit"] for r in self.changes if r["commit"] in side]
        return self.sides[key]

    def difference(self, sha: str | None, tip: str, journal: str) -> str:
        if sha is None:
            return "unknown"
        if sha == tip:
            return "exact"
        key = (sha, tip, journal)
        if key not in self.differences:
            self.differences[key] = _difference(_diff_paths(sha, tip), sha, tip, journal)
        return self.differences[key]


def _diff_paths(sha, tip):
    return git(
        "diff", "--no-renames", "--ignore-submodules=none", "--name-only", "-z", sha, tip, "--", cwd=str(sdd.REPO)
    ).split("\0")[:-1]


def _difference(paths, sha, tip, journal):
    if sha == tip:
        return "exact"
    if not paths:
        return "same_tree"
    return "journal_only" if paths == [journal] else "changed"


def _project(config):
    try:
        project = sdd.parse_config_text(config).get("project", {}).get("name")
    except (ValueError, AttributeError):
        return None
    return project if isinstance(project, str) else None


def _documents(commit: str, spec: str):
    directory = f"{sdd.sdd_prefix()}specs/{spec}/"
    main = "spec.md" if spec.startswith("quick-") else "requirements.md"
    paths = [directory + name for name in (main, "tasks.md", "journal.md", "plan.md")]
    approval_path = f"{sdd.sdd_prefix()}approvals/{spec}.md"
    keys = [f"{commit}:{path}" for path in [*paths, "sdd.toml", approval_path]]
    data = cat_file_batch(keys, str(sdd.REPO))
    if not all(key in data for key in keys):
        raise TraceError("unreadable_tree")
    doc, tasks, journal, plan, config, approvals = (data[key] or "" for key in keys)
    fm = sdd.parse_front_matter(doc) or {}
    if not doc or fm.get("id", spec) != spec:
        raise TraceError("unknown_spec")
    project = _project(config)
    plan_fm = fm if main == "spec.md" else sdd.parse_front_matter(plan) or {}
    try:
        local = sdd.parse_config_text(config).get("gates", {}).get("mode", "approvals") == "approvals"
    except (AttributeError, ValueError):
        local = False
    return paths, doc, tasks, journal, fm, plan_fm, project, approvals if local else ""


def _index(paths, doc, text, gaps):
    requirements = {}
    for number, line in enumerate(sdd.quoted_mask(doc).splitlines(), 1):
        cells = sdd.table_cells(line)
        if not cells or len(cells) < 2 or not sdd.REQ_ROW_RE.fullmatch(cells[0]):
            continue
        name = cells[0]
        if name in requirements:
            raise TraceError("ambiguous_requirement")
        requirements[name] = {"id": name, "text": cells[1], "source": paths[0], "line": number}
    findings = []
    masked = sdd.quoted_mask(text)
    tasks = sdd.parse_tasks_text(masked, findings=findings)
    if findings:
        gaps.append("task_markup")
    if len({t["id"] for t in tasks}) != len(tasks):
        raise TraceError("ambiguous_task")
    return requirements, tasks


def _links(key, paths, index, plan, gaps):
    requirements, tasks = index
    task_query = key.startswith("T-")
    if not task_query and key not in requirements:
        raise TraceError("unknown_requirement")
    selected = [t for t in tasks if (key == t["id"] if task_query else key in t["reqs"])]
    if not selected:
        if task_query:
            raise TraceError("unknown_task")
        gaps.append("no_linked_task")
    ids = {t["id"] for t in tasks}
    for task in selected:
        task["source"] = paths[1]
        task["dependents"] = [t["id"] for t in tasks if task["id"] in t["deps"]]
        if not task["resources"]:
            task["resources"] = sdd.list_tokens(plan.get("resources"))
            task["resources_source"] = paths[0] if paths[0].endswith("/spec.md") else paths[3]
        else:
            task["resources_source"] = paths[1]
        if not task["resources"]:
            gaps.append("no_resources")
        if set(task["deps"]) - ids:
            gaps.append("missing_dependency")
    keys = selected[0]["reqs"] if task_query else [key]
    if not keys or set(keys) - requirements.keys():
        gaps.append("missing_requirement")
    return [requirements[k] for k in keys if k in requirements], selected


_INTEGRATE = re.compile(
    "^"
    + sdd.journal_head_pattern("integrate")
    + r"\s*integrate (?P<branch>\S+) → (?P<base>\S+): (?P<tasks>T-\d+(?:, T-\d+)*) \(merge (?P<sha>[a-f0-9]{7,64})\)\s*$"
)


def _integrations(journal, path, history, spec, tasks, gaps):
    integrations = []
    for number, line in enumerate(sdd.quoted_mask(journal).splitlines(), 1):
        match = _INTEGRATE.fullmatch(line)
        if not match:
            continue
        marked = match["tasks"].split(", ")
        if not any(t["id"] in marked for t in tasks):
            continue
        sha = history.lookup(match["sha"])
        parents = history.parents.get(sha, [])
        branch = match["branch"]
        matched = [t["id"] for t in tasks if t["id"] in marked]
        named = len(matched) == 1 and branch == f"spec/{spec}/{matched[0]}"
        linked = history.merged_changes(parents)
        if not named or not linked:
            gaps.append("unverified_merge")
        if any(not t["done"] and t["id"] in marked for t in tasks):
            gaps.append("integration_mark_conflict")
        integrations.append(
            {
                "source": path,
                "line": number,
                "who": match["who"],
                "branch": branch,
                "destination": match["base"],
                "tasks": marked,
                "matched_tasks": matched,
                "recorded": match["sha"],
                "commit": sha,
                "parents": parents,
                "merge_in_history": len(parents) == 2,
                "named_task_branch": named,
                "spec_commits": linked,
            }
        )
    if not integrations:
        gaps.append("no_integration_record")
    return integrations


def _evidence(journal, path, history, integrations, gaps):
    rows = []
    for index, record in sdd.evidence_records(journal):
        short = record["sha"]
        sha = history.lookup(short)
        if not sha:
            gaps.append("unresolved_evidence_commit")
        row = {k: record[k] for k in ("suite", "result", "who", "ts")}
        row.update(
            source=path,
            line=index + 1,
            recorded=short,
            sha=sha,
            scope="spec",
            relation="spec",
            difference=history.difference(sha, history.commit, path),
        )
        if sha:
            for item in integrations:
                if item["spec_commits"] and item["named_task_branch"]:
                    tip = item["parents"][1]
                    row.setdefault("merge_tips", {})[tip] = history.difference(sha, tip, path)
        rows.append(row)
    if not rows:
        gaps.append("no_evidence")
    gaps.append("no_explicit_test_link")
    return rows


_REMARK = re.compile(
    "^"
    + sdd.journal_head_pattern("remark")
    + r"\s*(?P<id>[a-z0-9-]+#\d+) (?P<state>accepted|rejected) \((?:автор|author) [^,\n]+, "
    r"(?P<doc>requirements|plan|tasks|spec)(?: (?P<req>(?:REQ|NFR|AIQ)-\d+))?\): (?P<body>.*)$"
)


_OID = r"[0-9a-f]{40}(?:[0-9a-f]{24})?"
_STAMP = re.compile(r"^trace\[sha=(" + _OID + r")\](?:\s|$)")
_SCOPE = re.compile(
    r"^\w[\w-]*\s+(?:\d+/\d+|ok|OK)\s+trace\[task=(?P<task>T-\d+) req=(?P<req>(?:REQ|NFR)-\d+) "
    r"test=(?P<test>[A-Za-z0-9_][A-Za-z0-9_:./-]{0,255})"
    r"(?: extent=(?P<extent>full|partial))?"
    r"(?: kind=(?P<kind>single|group))?"
    r"(?: needs=(?P<needs>[a-z0-9-]+#T-\d+)@(?P<needed_sha>" + _OID + r"))?\](?:\s|$)"
)


def _pairs(index, plan):
    requirements, tasks = index
    ids = {task["id"] for task in tasks}
    return {
        (task["id"], req)
        for task in tasks
        if (task["resources"] or sdd.list_tokens(plan.get("resources")))
        and set(task["reqs"]) <= requirements.keys()
        and set(task["deps"]) <= ids
        for req in task["reqs"]
    }


def batch_pairs(spec, sha):
    """Проверяем локальные пары в коммите прогона без обхода истории для каждой строки."""
    paths, doc, text, _, fm, plan, project, _ = _documents(sha, spec)
    errors = []
    index = _index(paths, doc, text, errors)
    return _pairs(index, plan) if project and fm.get("uid") and not errors else set()


def _verified_pairs(sha, spec, project, uid):
    try:
        paths, doc, text, _, fm, plan, other, _ = _documents(sha, spec)
        errors = []
        index = _index(paths, doc, text, errors)
        if not errors and project == other and uid == fm.get("uid"):
            return _pairs(index, plan)
    except TraceError:
        pass
    return set()


def _scope_tests(rows, journal, history, spec, project, uid, pairs, selected, gaps):
    """Проверяем пару на обеих ревизиях до отбора по цели. Чужие связи не участвуют в покрытии."""
    series_keys = {}
    for row, (_, record) in zip(rows, sdd.evidence_records(journal), strict=True):
        detail = record["detail"]
        if "trace[" not in detail:
            continue
        row.update(scope="unresolved", relation="unresolved")
        label = _SCOPE.match(detail)
        sha = row["sha"]
        if (
            not label
            or not sdd.EVIDENCE_RUN_RE.match(detail)
            or detail.count("trace[") != 1
            or record["suite"] == "review"
            or not sha
            or not project
            or not uid
        ):
            gaps.append("unverified_label")
            continue
        pair = label["task"], label["req"]
        if pair not in pairs:
            gaps.append("unverified_label")
            continue
        if sha != history.commit and pair not in history.verify_pairs(sha, spec, project, uid):
            gaps.append("unverified_label")
            continue
        # Вторая цель может включить в сводку проверку, не меняя публичные поля evidence первой цели.
        series_keys[row["line"]] = (
            *pair,
            label["test"],
            record["suite"],
            label["extent"] or "unknown",
            label["kind"] or "unknown",
        )
        if pair not in selected:
            row.update(relation="other", other_task=pair[0], other_req=pair[1])
            continue
        row.update({k: v for k, v in label.groupdict().items() if v is not None}, scope="test", relation="direct")
        row.setdefault("extent", "unknown")
        row.setdefault("kind", "unknown")
    if any(row["relation"] == "direct" for row in rows):
        gaps.remove("no_explicit_test_link")
    return series_keys


def _local_approval(text, key, doc, status, spec, gaps):
    if not text or status not in ("approved", "done"):
        return None
    gate = "gate4" if status == "done" else "gate2"
    # Повреждённая шапка не должна отдавать хеш предыдущему согласовавшему.
    blocks = re.split(r"(?m)(?=^##\s)", text)
    block = next((b for b in reversed(blocks) if re.match(rf"^##\s+{gate}\b", b)), None)
    if not block:
        return None
    records = approval_records_text(block)
    hashes = [
        line for line in block.splitlines() if line.strip().startswith("sha256 ") and line.strip().endswith(" " + key)
    ]
    if (
        len(records) != 1
        or len(hashes) != 1
        or not records[0]["by"].strip()
        or sdd.PLACEHOLDER_RE.search(records[0]["by"])
        or key not in records[0]["hashes"]
        or drift_of_record(records[0], key, doc)
    ):
        gaps.append("approval_mismatch")
        return None
    record = records[0]
    return dict(gate=gate, by=record["by"], at=record["at"], source=f"{sdd.sdd_prefix()}approvals/{spec}.md")


def _journal_decisions(journal, path, spec, requirements, gaps, history):
    """Read the recorded outcome, never infer an open event or permission from it."""
    rows = []
    counts = Counter()
    for number, line in enumerate(sdd.quoted_mask(journal).splitlines(), 1):
        m = _REMARK.fullmatch(line)
        if not m or not m["id"].startswith(spec + "#"):
            continue
        counts[m["id"]] += 1
        if m["req"] and m["req"] not in {r["id"] for r in requirements}:
            continue
        body, _, reason = m["body"].partition(" — ")
        opened = _STAMP.match(body)
        closed = _STAMP.match(reason) if m["body"].count(" — ") == 1 else None
        original = history.lookup(opened[1]) if opened else None
        fix = history.lookup(closed[1]) if closed and m["state"] == "accepted" else None
        if not original or (m["state"] == "accepted" and not fix):
            gaps.append("remark_revision")
        rows.append(
            {
                "original_sha": original,
                "fix_sha": fix,
                "id": m["id"],
                "state": m["state"],
                "doc": m["doc"],
                "req": m["req"],
                "by": m["who"].strip(),
                "source": path,
                "line": number,
                "ts": m["ts"] + " " + m["time"],
            }
        )
    if any(counts[r["id"]] > 1 for r in rows):
        gaps.append("duplicate_remark")
    return rows


def _latest_runs(rows):
    latest = dict.fromkeys(("full", "partial", "unknown"))
    for row in rows:
        if row["relation"] == "direct":
            latest[row["extent"]] = row
    return latest


def _outcome(result):
    if result in ("ok", "OK"):
        return "passed"
    try:
        passed, total = map(int, result.split("/"))
    except ValueError:
        # В том числе числа за пределами допустимой длины.
        return "unknown"
    if passed < total:
        return "incomplete"
    return "passed" if passed == total and total > 0 else "unknown"


def _incomplete_results(rows, source, target, also, pairs, series_keys, commit):
    """Каждая строка одного снимка относится ровно к одной группе в сводке."""
    counts = dict.fromkeys(("direct", "spec", "other", "unresolved"), 0)
    summary = dict(targets=[target], source=source, snapshot_sha=commit, counts=counts, rows=[])
    linked = None
    if also is not None:
        spec, key = identity(target)
        other_spec, second = identity(also)
        pair = (key, second) if key.startswith("T-") else (second, key)
        if spec == other_spec and pair in pairs:
            linked = second
            summary["targets"].append(also)
        else:
            summary["unavailable_target"] = also

    series = {}
    for row in rows:
        relation = row["relation"]
        if relation == "other" and linked in (row["other_task"], row["other_req"]):
            relation = "direct"
        line = row["line"]
        outcome = _outcome(row["result"])
        if outcome == "incomplete":
            counts[relation] += 1
            summary["rows"].append(dict(line=line, sha=row["sha"], relation=relation))
        if relation != "direct":
            continue
        key = series_keys[line]
        if outcome == "incomplete":
            if key not in series:
                task, req, test, suite, extent, kind = key
                series[key] = dict(task=task, req=req, test=test, suite=suite, extent=extent, kind=kind, lines=[])
            series[key]["lines"].append(line)
        if key in series:
            series[key]["latest"] = dict(line=line, sha=row["sha"], result=row["result"], outcome=outcome)

    latest_counts = dict(passed=0, incomplete=0, unknown=0)
    for item in series.values():
        latest_counts[item["latest"]["outcome"]] += 1
    summary.update(series_count=len(series), series=list(series.values()), latest_counts=latest_counts)
    return summary


def _latest_failures(rows):
    """Последний неполный прогон по каждой паре набора и объёма в порядке от новых к старым."""
    failures = {}
    latest = {}
    for row in reversed(rows):
        if row["relation"] != "direct":
            continue
        group = (row["suite"], row["extent"])
        if group in failures:
            continue
        key = (row["task"], row["req"], row["test"], row["kind"], *group)
        later = latest.get(key)
        latest.setdefault(key, row)
        if _outcome(row["result"]) != "incomplete":
            continue
        if later:
            link = {k: later[k] for k in ("source", "line", "sha", "result", "extent")}
            row = dict(row, recheck=link)
        failures[group] = row
    return list(failures.values())


def _evidence_delta(previous, current):
    """Match direct records as a multiset. The journal line and applicability can change."""
    fields = ("task", "req", "test", "sha", "suite", "result", "extent", "kind", "who", "ts", "needs", "needed_sha")

    def index(rows):
        by_key = {}
        for row in rows:
            if row["relation"] == "direct":
                key = tuple(row.get(k) for k in fields)
                by_key.setdefault(key, []).append(row)
        return by_key

    old, new = index(previous), index(current)
    delta = {"transitions": [], "added": [], "removed": []}
    for key in old | new:
        for left, right in zip_longest(old.get(key, ()), new.get(key, ())):
            before = left and left["difference"]
            after = right and right["difference"]
            if before == after:
                continue
            group = "added" if left is None else "removed" if right is None else "transitions"
            delta[group].append(
                {
                    "key": dict(zip(fields, key, strict=True)),
                    "before": before,
                    "after": after,
                    "previous_line": left and left["line"],
                    "line": right and right["line"],
                }
            )
    return delta


def _snapshot(spec, key, commit, shared=None, also=None):
    target = spec + "#" + key
    paths, doc, text, journal, fm, plan, project, approvals = _documents(commit, spec)
    gaps = []
    index = _index(paths, doc, text, gaps)
    requirements, tasks = _links(key, paths, index, plan, gaps)
    history = History(commit, spec, shared)
    origins = sdd.list_tokens(fm.get("origin"))
    for missing, reason in [
        (not origins, "no_origin"),
        (not project, "unknown_project"),
        (not fm.get("uid"), "unknown_uid"),
        (history.shallow, "shallow_history"),
        (not history.changes, "no_spec_commits"),
        (not journal, "no_journal"),
    ]:
        if missing:
            gaps.append(reason)
    integrations = _integrations(journal, paths[2], history, spec, tasks, gaps)
    evidence = _evidence(journal, paths[2], history, integrations, gaps)
    selected = {(t["id"], r["id"]) for t in tasks for r in requirements if r["id"] in t["reqs"]}
    pairs = set() if "task_markup" in gaps else _pairs(index, plan)
    series_keys = _scope_tests(evidence, journal, history, spec, project, fm.get("uid"), pairs, selected, gaps)
    status = fm.get("status")
    transition = (
        gate_commit_record(paths[0].removeprefix(sdd.sdd_prefix()), commit)
        if status in ("approved", "done") and not history.shallow
        else None
    )
    if transition and transition["gate"] != ("gate4" if status == "done" else "gate2"):
        transition = None
    if transition:
        transition = {k: transition[k] for k in ("gate", "by", "commit", "at")}
    if status == "done" and not transition:
        gaps.append("no_gate4_transition")
    return dict(
        target=target,
        project=project,
        spec=spec,
        uid=fm.get("uid"),
        commit=commit,
        tree=history.tree,
        source=paths[0],
        status=status,
        status_transition=transition,
        local_approval=_local_approval(approvals, paths[0].removeprefix(sdd.sdd_prefix()), doc, status, spec, gaps),
        remarks=_journal_decisions(journal, paths[2], spec, requirements, gaps, history),
        origins=origins,
        requirements=requirements,
        tasks=tasks,
        changes=history.changes,
        evidence=evidence,
        latest_runs=_latest_runs(evidence),
        latest_failures=_latest_failures(evidence),
        incomplete_results=_incomplete_results(evidence, paths[2], target, also, pairs, series_keys, commit),
        integrations=integrations,
        gaps=list(dict.fromkeys(gaps)),
        sources=["git"],
    ), history


def _comparison(current, history, old_commit, also=None):
    """Keep earlier facts and explain applicability, without issuing a new decision."""
    spec, key = identity(current["target"])
    try:
        old, before = _snapshot(spec, key, old_commit, history, also)
    except TraceError as exc:
        current["gaps"].append("comparison_incomplete")
        return {
            "commit": old_commit,
            "tree": git("rev-parse", "--verify", old_commit + "^{tree}", cwd=str(sdd.REPO)).strip(),
            "error": str(exc),
        }
    out = {"commit": old_commit, "tree": old["tree"]}
    if not _same_project(current, old) or not old["uid"] or old["uid"] != current["uid"]:
        current["gaps"].append("comparison_identity")
        return {**out, "error": "comparison_identity"}
    head = current["commit"]
    if head == old_commit:
        relation = "same"
    elif old_commit in history.parents:
        relation = "descendant"
    elif head in before.parents:
        relation = "ancestor"
    elif history.shallow or before.shallow:
        relation = "unknown"
    else:
        relation = "diverged"
    files = _diff_paths(old_commit, head)
    delta = _difference(files, old_commit, head, current["source"].rsplit("/", 1)[0] + "/journal.md")
    # No test-input manifest. A change outside the journal cannot be safely scoped down.
    revisit = delta in ("changed", "unknown")
    impacted = set()
    previous_links = []
    if "related" in current and _same_project(current, current["related"]):
        prior = {"commit": current["related"]["commit"]}
        _explicit_links(old, prior)
        previous_links = prior["explicit_links"]
    for snapshot in (current, old):
        for task in snapshot["tasks"]:
            impacted.add(spec + "#" + task["id"])
            impacted.update(spec + "#" + tid for tid in task["dependents"])
    return {
        **out,
        "relation": relation,
        "previous_links": previous_links,
        "difference": delta,
        "files": files,
        "evidence_delta": _evidence_delta(old["evidence"], current["evidence"]),
        "previous": {
            k: old[k]
            for k in (
                "tasks",
                "requirements",
                "evidence",
                "latest_runs",
                "latest_failures",
                "incomplete_results",
                "remarks",
                "integrations",
                "status_transition",
                "local_approval",
                "gaps",
            )
        },
        "recheck_tasks": sorted(impacted) if revisit else [],
        "test_scope": "recheck" if revisit else "unchanged_content",
        "sha_changed": old_commit != head,
        "recheck_decisions": (
            [r["id"] for r in old["remarks"]] + ([old["status_transition"]["gate"]] if old["status_transition"] else [])
        )
        if old_commit != head
        else [],
    }


def _same_project(a, b):
    return bool(a["project"] and a["project"] == b["project"])


def _related(current, commit):
    """Report each direct registry edge once, independently of task dependencies."""
    spec = current["spec"]
    prefix = sdd.sdd_prefix() + "specs/"
    root = prefix + spec + "/"
    main = root + ("spec.md" if spec.startswith("quick-") else "requirements.md")
    path = root + "tasks.md"
    registry_path = prefix + "resources.md"
    keys = [commit + ":" + p for p in ["sdd.toml", registry_path, main, path]]
    raw = cat_file_batch(keys, str(sdd.REPO))
    config, table, document, text = (raw.get(k) or "" for k in keys)
    out = {
        "commit": commit,
        "tree": git("rev-parse", "--verify", commit + "^{tree}", cwd=str(sdd.REPO)).strip(),
        "project": _project(config),
        "resource_links": [],
        "dependencies": [],
    }
    if not _same_project(current, out):
        current["gaps"].append("related_project")
        return out
    if len(raw) != len(keys):
        current["gaps"].append("related_incomplete")
    table = sdd.quoted_mask(table)
    registry, problems = sdd.read_registry(table, registry_path)
    counts = Counter(r["cells"][0] for r in sdd.table_rows(table, registry_path)[0] if r["cells"])
    resources = {r for t in current["tasks"] for r in t["resources"]}
    edges = set()
    incomplete = (
        not registry or bool(problems) or not resources.issubset(registry) or any(counts[r] != 1 for r in registry)
    )
    for src, item in registry.items():
        for dst in item["depends_on"]:
            if src not in resources and dst not in resources:
                continue
            if counts[src] != 1 or counts[dst] != 1 or dst not in registry:
                incomplete = True
            else:
                edges.add((src, dst))
    if incomplete or any(counts[r] != 1 for r in resources):
        current["gaps"].append("related_registry")
    out["resource_links"] = [{"from": src, "to": dst, "source": registry_path} for src, dst in sorted(edges)]
    if not document:
        return out
    fm = sdd.parse_front_matter(document) or {}
    if fm.get("id", spec) != spec or not current["uid"] or fm.get("uid") != current["uid"]:
        current["gaps"].append("related_identity")
        return out
    findings = []
    tasks = sdd.parse_tasks_text(sdd.quoted_mask(text), findings=findings)
    if not tasks or findings or len(tasks) != len({t["id"] for t in tasks}):
        current["gaps"].append("related_incomplete")
        return out
    ids = {t["id"] for t in tasks}
    selected = {t["id"] for t in current["tasks"]}
    edges = set()
    for other in tasks:
        for dep in other["deps"]:
            if dep in selected:
                if dep not in ids:
                    current["gaps"].append("related_incomplete")
                else:
                    edges.add((other["id"], dep, commit))
    for task in current["tasks"]:
        for dep in task["deps"]:
            if dep in ids and "missing_dependency" not in current["gaps"]:
                edges.add((task["id"], dep, current["commit"]))
            else:
                current["gaps"].append("related_incomplete")
    out["dependencies"] = [
        {"from": spec + "#" + a, "to": spec + "#" + b, "commit": rev, "source": path} for a, b, rev in sorted(edges)
    ]
    current["gaps"] = list(dict.fromkeys(current["gaps"]))
    return out


def _explicit_links(current, related):
    """Search only committed journals in the selected tree for a reference to a selected task."""
    linked = []
    commit = related["commit"]
    prefix = sdd.sdd_prefix() + "specs/"
    cwd = str(sdd.REPO)
    keys = {current["spec"] + "#" + t["id"] for t in current["tasks"]}
    forward = {r["needs"] for r in current["evidence"] if "needs" in r}
    paths = git("ls-tree", "-r", "-z", "--name-only", commit, "--", prefix, cwd=cwd).split("\0")
    names = [
        p
        for p in paths
        if p.endswith("/journal.md")
        and p.count("/") == prefix.count("/") + 1
        and sdd.parse_spec_id(p[len(prefix) :].split("/")[0])
    ]
    raw = cat_file_batch([commit + ":" + p for p in names], cwd)
    if len(raw) != len(names):
        current["gaps"].append("related_incomplete")
    targets = set(forward)
    for path in names:
        text = raw.get(commit + ":" + path) or ""
        if " needs=" + current["spec"] + "#" not in text:
            continue
        for _, entry in sdd.evidence_records(text):
            label = _SCOPE.match(entry["detail"])
            if label and label["needs"] in keys:
                targets.add(path.split("/")[-2] + "#" + label["task"])
    for target in sorted(targets):
        if target in keys:
            current["gaps"].append("unverified_dependency")
            continue
        try:
            src, task = identity(target)
            other, _ = _snapshot(src, task, commit)
        except TraceError:
            current["gaps"].append("unverified_dependency")
            continue
        if (
            not _same_project(current, other)
            or not other["uid"]
            or not current["uid"]
            or (src == current["spec"]) != (other["uid"] == current["uid"])
        ):
            current["gaps"].append("related_identity")
            continue
        found = False
        for dependent, upstream in ((current, other), (other, current)):
            for event in dependent["evidence"]:
                needs = event.get("needs")
                if not needs or needs not in {upstream["spec"] + "#" + t["id"] for t in upstream["tasks"]}:
                    continue
                matches = [
                    e
                    for e in upstream["evidence"]
                    if e.get("task") == needs.split("#")[1] and e["sha"] == event["needed_sha"]
                ]
                if not matches:
                    current["gaps"].append("unverified_dependency")
                    continue
                found = True
                source = dependent["spec"] + "#" + event["task"]
                linked.append(
                    {
                        "from": source,
                        "to": needs,
                        "commit": event["sha"],
                        "needed_sha": event["needed_sha"],
                        "source": event["source"],
                        "line": event["line"],
                        "recorded_in": dependent["commit"],
                        "tests": [
                            {
                                "requirement": upstream["spec"] + "#" + e["req"],
                                "test": e["test"],
                                "result": e["result"],
                                "difference": e["difference"],
                                "line": e["line"],
                                "source": e["source"],
                            }
                            for e in matches
                        ],
                    }
                )
        if found:
            related.setdefault("linked_tasks", []).append(
                {k: other[k] for k in ("spec", "uid", "tasks", "requirements", "evidence", "gaps")}
            )
        else:
            current["gaps"].append("unverified_dependency")
    related["explicit_links"] = linked


def trace(
    target: str,
    ref: str = "HEAD",
    related_ref: str | None = None,
    compare: str | None = None,
    events: bool = False,
    also: str | None = None,
) -> dict:
    spec, key = identity(target)
    if os.environ.get("GIT_REPLACE_REF_BASE") or git(
        "for-each-ref", "--format=%(refname)", "refs/replace/", cwd=str(sdd.REPO)
    ):
        raise TraceError("replacement_refs")
    refs = {name: resolve(name) for name in dict.fromkeys((ref, related_ref, compare)) if name is not None}
    current, history = _snapshot(spec, key, refs[ref], also=also)
    if "unavailable_target" in current["incomplete_results"]:
        raise TraceError("unlinked_target")
    if related_ref is not None:
        current["related"] = _related(current, refs[related_ref])
        if _same_project(current, current["related"]):
            _explicit_links(current, current["related"])
    elif any("needs" in row for row in current["evidence"]):
        current["gaps"].append("select_related")
    if compare is not None:
        current["comparison"] = _comparison(current, history, refs[compare], also)
        if current["comparison"].get("recheck_tasks"):
            tasks = set(current["comparison"]["recheck_tasks"])
            for link in current.get("related", {}).get("explicit_links", []) + current["comparison"]["previous_links"]:
                if link["to"] in tasks:
                    tasks.add(link["from"])
            current["comparison"]["recheck_tasks"] = sorted(tasks)
    if events:
        from .trace_events import coordination

        coordination(current, history)
        if current.get("comparison", {}).get("sha_changed"):
            current["comparison"]["recheck_decisions"].extend(
                "review@" + str(r["cursor"])
                for r in current["coordination"]["reviews"]
                if r.get("sha") == current["comparison"]["commit"] and r["state"] in ("grant", "accept")
            )
    current["gaps"] = list(dict.fromkeys(current["gaps"]))
    return current


def query(target, ref="HEAD", related_ref=None, compare=None, events=False, also=None):
    try:
        return trace(target, ref, related_ref, compare, events, also)
    except (TraceError, GitError, GitMissing, subprocess.TimeoutExpired, OSError) as exc:
        return {"error": str(exc) if isinstance(exc, TraceError) else "git_error"}


def explain(code: str) -> str:
    return {
        "replacement_refs": tr(
            "trace.reason.replacement_refs", "обнаружена подмена объектов Git, требуется клон без replace"
        ),
        "unlinked_target": tr("trace.unlinked_target", "нужны связанные задача и требование одной спецификации"),
        "comparison_incomplete": tr("trace.comparison_incomplete", "объект недоступен в прежнем дереве"),
        "comparison_identity": tr("trace.comparison_identity", "не подтверждено совпадение проекта или UID"),
        "related_project": tr("trace.related_project", "проект связанного дерева не совпадает или неизвестен"),
        "related_identity": tr("trace.related_identity", "не подтверждена идентичность связанной спецификации"),
        "related_incomplete": tr("trace.related_incomplete", "неполные документы связанного дерева"),
        "related_registry": tr("trace.related_registry", "реестр ресурсов связанного дерева недоступен или неполон"),
        "duplicate_remark": tr("trace.duplicate_remark", "у замечания несколько записей решения"),
        "same": tr("trace.same", "та же ревизия"),
        "descendant": tr("trace.descendant", "текущая ревизия продолжает прежнюю"),
        "ancestor": tr("trace.ancestor", "текущая ревизия предшествует прежней"),
        "diverged": tr("trace.diverged", "истории разошлись"),
        "unverified_dependency": tr("trace.unverified_dependency", "не подтверждена связь задач на указанном SHA"),
        "unverified_label": tr("trace.unverified_label", "метка проверки не подтверждена"),
        "select_related": tr("trace.select_related", "для проверки зависимости укажите --related-ref"),
        "remark_revision": tr("trace.remark_revision", "для замечания не хватает подтверждённой ревизии"),
        "events_incomplete": tr("trace.events_incomplete", "неполная лента событий"),
        "events_resync": tr("trace.events_resync", "устарел курсор наблюдения"),
        "events_unavailable": tr("trace.events_unavailable", "источник событий недоступен"),
        "event_scope": tr("trace.event_scope", "не подтверждена область события"),
        "retention_unknown": tr("trace.retention_unknown", "срок хранения ограничивает полноту истории"),
        "review_revision": tr("trace.review_revision", "нет подтверждения ревизии и аренды для решения"),
        "orphan_remark": tr("trace.orphan_remark", "потеряно открытие замечания"),
        "recheck_decision": tr("trace.recheck_decision", "проверьте решение для выбранной ревизии"),
        "invalid_ref": tr("trace.reason.invalid_ref", "неизвестная или недопустимая ревизия"),
        "invalid_target": tr("trace.reason.invalid_target", "укажите спецификацию и номер требования или задачи"),
        "unknown_requirement": tr("trace.reason.unknown_requirement", "требование не найдено"),
        "unknown_task": tr("trace.reason.unknown_task", "задача не найдена"),
        "unknown_spec": tr("trace.reason.unknown_spec", "спецификация не найдена"),
        "ambiguous_requirement": tr("trace.reason.ambiguous_requirement", "повтор номера требования"),
        "ambiguous_task": tr("trace.reason.ambiguous_task", "повтор номера задачи"),
        "no_explicit_test_link": tr("trace.reason.no_explicit_test_link", "нет явной связи с конкретным тестом"),
        "no_integration_record": tr("trace.reason.no_integration_record", "нет записи интегратора"),
        "unverified_merge": tr("trace.reason.unverified_merge", "связь слияния со спецификацией не подтверждена"),
        "integration_mark_conflict": tr(
            "trace.reason.integration_mark_conflict", "отметка задачи расходится с журналом"
        ),
        "approval_mismatch": tr("trace.approval_mismatch", "запись согласования не подтверждает текущий документ"),
        "unresolved_evidence_commit": tr("trace.reason.unresolved_evidence_commit", "ревизия прогона не установлена"),
        "no_evidence": tr("trace.reason.no_evidence", "нет записей проверок"),
        "unknown_project": tr("trace.reason.unknown_project", "проект не указан"),
        "unknown_uid": tr("trace.reason.unknown_uid", "нет UID спецификации"),
        "shallow_history": tr("trace.reason.shallow_history", "неполная история Git"),
        "no_spec_commits": tr("trace.reason.no_spec_commits", "нет коммитов с трейлером спецификации"),
        "no_journal": tr("trace.reason.no_journal", "нет журнала"),
        "no_gate4_transition": tr("trace.reason.no_gate4_transition", "переход Gate 4 не найден"),
        "no_origin": tr("trace.reason.no_origin", "нет источника спецификации"),
        "missing_requirement": tr("trace.reason.missing_requirement", "нет связанного требования"),
        "missing_dependency": tr("trace.reason.missing_dependency", "не найдена зависимая задача"),
        "no_resources": tr("trace.reason.no_resources", "ресурсы не указаны"),
        "no_linked_task": tr("trace.reason.no_linked_task", "нет связанной задачи"),
        "task_markup": tr("trace.reason.task_markup", "неполная разметка задач"),
        "git_error": tr("trace.reason.git_error", "ошибка чтения Git"),
        "unreadable_tree": tr("trace.reason.unreadable_tree", "не удалось прочитать дерево"),
        "git_history": tr("trace.reason.git_history", "не удалось прочитать историю"),
        "exact": tr("trace.reason.exact", "тот же коммит"),
        "journal_only": tr("trace.reason.journal_only", "изменён только журнал"),
        "changed": tr("trace.reason.changed", "деревья различаются"),
        "same_tree": tr("trace.reason.same_tree", "содержимое совпадает"),
        "unknown": tr("trace.reason.unknown", "неизвестно"),
    }.get(code, code)


def render(report: dict) -> str:
    lines = [
        f"{report['target']}  @{report['commit']}",
        f"{report['project'] or '?'}  {report['status'] or '?'}  {report['source']}",
    ]

    def section(name, values):
        lines.append(name + "  " + (", ".join(values) or "—"))

    section(tr("trace.origins", "Источники"), report["origins"])
    for req in report["requirements"]:
        lines.append(f"{req['id']}  {req['text']}")
    for task in report["tasks"]:
        mark = "x" if task["done"] else " "
        lines.append(f"[{mark}] {task['id']}  {task['text']}")
        section(tr("trace.resources", "  Ресурсы"), task["resources"])
        section(tr("trace.deps", "  Зависит от"), task["deps"])
        section(tr("trace.dependents", "  Зависимые задачи"), task["dependents"])
    extents = {
        "full": tr("trace.full", "Полный"),
        "partial": tr("trace.partial", "Частичный"),
        "unknown": tr("trace.extent_unknown", "Объём неизвестен"),
    }

    kinds = {
        "single": tr("trace.kind_single", "одиночная проверка"),
        "group": tr("trace.kind_group", "группа проверок"),
        "unknown": tr("trace.kind_unknown", "вид не указан"),
    }

    def run_line(label, row):
        kind = "" if row["kind"] == "unknown" else " · " + kinds[row["kind"]]
        return (
            f"  {label}  {row['suite']} · {row['test']}  {row['result']} @{row['sha'][:10]}  "
            f"{row['task']} → {row['req']}  #{row['line']}{kind}"
        )

    def show_incomplete(summary):
        commit = summary["snapshot_sha"]
        targets = " + ".join(summary["targets"])
        refs = {group: [] for group in summary["counts"]}
        for row in summary["rows"]:
            refs[row["relation"]].append(f"#{row['line']}")

        def group_text(group):
            count = summary["counts"][group]
            return f"{count} ({', '.join(refs[group])})" if count else "0"

        counts = tr(
            "trace.incomplete_counts",
            "Неполные результаты по журналу: прямые {direct}, общие {spec}, другие связи {other}, непроверенные {unresolved}",
            direct=group_text("direct"),
            spec=group_text("spec"),
            other=group_text("other"),
            unresolved=group_text("unresolved"),
        )
        lines.append(f"{counts}  [{targets} @{commit[:10]}]")
        totals = summary["latest_counts"]
        lines.append(
            tr(
                "trace.series_counts",
                "Только {targets} · Серий с неполными результатами — {count} · неполных строк других связей {other}",
                targets=targets,
                count=summary["series_count"],
                other=summary["counts"]["other"],
            )
        )
        if summary["series"]:
            lines.append(
                tr(
                    "trace.series_outcomes",
                    "Последний результат успешен у {passed}, неполный у {incomplete}, неизвестен у {unknown}",
                    passed=totals["passed"],
                    incomplete=totals["incomplete"],
                    unknown=totals["unknown"],
                )
            )
            # Числовой результат остаётся в журнале и последних прогонах. Здесь даём исход и ссылку.
            outcomes = {
                "passed": tr("trace.series_passed", "успешен"),
                "incomplete": tr("trace.series_incomplete", "неполный"),
                "unknown": tr("trace.series_unknown", "неизвестен"),
            }
            for item in summary["series"]:
                last = item["latest"]
                lines.append(
                    tr(
                        "trace.series_row",
                        "  {task} → {req}  {suite} · {test}  {extent} · {kind}  неполные {refs}  последний результат {result} #{line}  снимок @{snapshot} · проверка @{sha}",
                        task=item["task"],
                        req=item["req"],
                        suite=item["suite"],
                        test=item["test"],
                        extent=extents[item["extent"]],
                        kind=kinds[item["kind"]],
                        snapshot=commit[:10],
                        refs=", ".join(f"#{n}" for n in item["lines"]),
                        result=outcomes[last["outcome"]],
                        line=last["line"],
                        sha=last["sha"][:10],
                    )
                )
        if missing := summary.get("unavailable_target"):
            lines.append(
                tr("trace.unavailable_target", "  В этом снимке нет подтверждённой связи с {target}", target=missing)
            )

    show_incomplete(report["incomplete_results"])
    if previous := report.get("comparison", {}).get("previous"):
        show_incomplete(previous["incomplete_results"])

    if any(report["latest_runs"].values()):
        lines.append(
            tr(
                "trace.runs",
                "Последние прямые проверки по журналу {source}. Частичный прогон не снимает прежние отказы.",
                source=report["evidence"][0]["source"],
            )
        )
        for extent, label in extents.items():
            row = report["latest_runs"][extent]
            if row:
                lines.append(run_line(label, row))
            elif extent != "unknown":
                lines.append(f"  {label}  —")
        earlier = [row for row in report["latest_failures"] if row != report["latest_runs"][row["extent"]]]
        if earlier:
            lines.append(tr("trace.earlier_failures", "Другие неполные результаты в истории по наборам и объёму"))
            for row in earlier:
                lines.append(run_line(extents[row["extent"]], row))
                if later := row.get("recheck"):
                    label = tr("trace.test_recheck", "Повтор")
                    link = f"    {label} #{later['line']}"
                    if later["line"] != report["latest_runs"][later["extent"]]["line"]:
                        link += f"  {later['result']} @{later['sha'][:10]}"
                    lines.append(link)
    groups = (
        ("transitions", tr("trace.transitions", "Переходы")),
        ("added", tr("trace.added", "Добавлено")),
        ("removed", tr("trace.removed", "Выбыло")),
    )
    if delta := report.get("comparison", {}).get("evidence_delta"):
        reference = report["comparison"]["commit"][:10]
        lines.append(
            f"  @{reference} → @{report['commit'][:10]}  "
            + " · ".join(f"{label} {len(delta[group])}" for group, label in groups)
        )
    section(tr("trace.changes", "Коммиты спецификации"), [r["commit"][:10] for r in report["changes"]])
    lines.append(tr("trace.evidence", "Журнал спецификации. Запись сама по себе не подтверждает запуск теста."))

    def priority(entry):
        if entry["relation"] != "direct":
            return {"unresolved": 2, "spec": 3, "other": 4}[entry["relation"]]
        passed, _, total = entry["result"].partition("/")
        return int(not total or passed == total)

    for entry in sorted(report["evidence"], key=priority):
        sha = entry["sha"] or "?"
        lines.append(
            f"  {entry['suite']} {entry['result']} @{sha[:10]}  {explain(entry['difference'])}  {entry['who']}  {entry['source']}:{entry['line']}"
        )
        if entry["relation"] == "other":
            lines.append(
                tr("trace.other", "    Другая связь {task} → {req}", task=entry["other_task"], req=entry["other_req"])
            )
        elif entry["relation"] == "unresolved":
            lines.append(tr("trace.scope_unknown", "    Область записи не установлена для этого запроса"))
        if entry.get("test"):
            lines.append(f"    {entry['task']}  {entry['req']}  {entry['test']}  {kinds[entry['kind']]}")
        for tip, delta in entry.get("merge_tips", {}).items():
            lines.append(f"    → @{tip[:10]}  {explain(delta)}")
    for item in report["integrations"]:
        label = tr("trace.integration", "Запись интегратора")
        lines.append(
            f"{label}  {item['branch']} → {item['destination']}  @{item['recorded']}  {item['source']}:{item['line']}"
        )
        if item["merge_in_history"]:
            section(tr("trace.parents", "  Родители слияния в Git"), [sha[:10] for sha in item["parents"]])
            section(
                tr("trace.linked", "  Коммиты спецификации со второй ветки"), [sha[:10] for sha in item["spec_commits"]]
            )
    transition = report["status_transition"]
    if transition:
        lines.append(
            tr(
                "trace.author",
                "Автор коммита {gate} @{sha} · {who}",
                gate=transition["gate"],
                sha=transition["commit"][:10],
                who=transition["by"],
            )
        )
    if approval := report.get("local_approval"):
        lines.append(
            tr(
                "trace.approver",
                "Согласование {gate} · {who} · {source}",
                gate=approval["gate"],
                who=approval["by"],
                source=approval["source"],
            )
        )
    for item in report["remarks"]:
        label = tr("trace.remark", "Решение по замечанию")
        lines.append(f"{label}  {item['id']}  {item['state']}  {item['by']}  {item['source']}:{item['line']}")
        if item.get("original_sha") or item.get("fix_sha"):
            lines.append(f"    @{item.get('original_sha') or '?'} → @{item.get('fix_sha') or '?'}")
    if related := report.get("related"):
        for link in related.get("explicit_links", []):
            lines.append(f"{link['from']} @{link['commit'][:10]} → {link['to']} @{link['needed_sha'][:10]}")
            for test in link["tests"]:
                lines.append(f"    {test['requirement']}  {test['test']}  {test['result']}")
        lines.append(tr("trace.other_tree", "Связанное дерево") + "  @" + related["commit"][:10])
        section(
            tr("trace.dependencies", "Связи задач"),
            [link["from"] + " → " + link["to"] + " @" + link["commit"][:10] for link in related["dependencies"]],
        )
        section(
            tr("trace.resource_links", "Связи ресурсов"),
            [link["from"] + " → " + link["to"] for link in related["resource_links"]],
        )
    if comparison := report.get("comparison"):
        lines.append(tr("trace.before", "Прежняя ревизия") + "  @" + comparison["commit"][:10])
        if "error" not in comparison:
            lines.append(explain(comparison["difference"]) + "  " + explain(comparison["relation"]))
            delta = comparison["evidence_delta"]
            for group, label in groups:
                for item in delta[group]:
                    key = item["key"]
                    before = f"{explain(item['before'])} (#{item['previous_line']})" if item["before"] else "—"
                    after = f"{explain(item['after'])} (#{item['line']})" if item["after"] else "—"
                    lines.append(
                        f"  {label}  {key['task']} {key['req']} {key['test']} @{key['sha'][:10]}  "
                        f"{key['suite']} {key['result']}  {before} → {after}"
                    )
            section(tr("trace.changed_files", "Изменённые файлы"), comparison["files"])
            section(tr("trace.recheck", "Перепроверить"), comparison["recheck_tasks"])
            section(tr("trace.earlier_decisions", "Прежние решения"), comparison["recheck_decisions"])
            if comparison["sha_changed"]:
                lines.append(tr("trace.no_transfer", "Решения по прежнему SHA не переносятся."))
    if observation := report.get("coordination"):
        lines.append(tr("trace.observed", "Наблюдение координации") + "  " + observation["observed_at"])
        for event in observation["remarks"] + observation["reviews"]:
            lines.append(
                f"  #{event['cursor']}  {event.get('id') or event.get('target')}  {event['state']}  @{event.get('sha') or '?'}"
            )
        for rule in observation["rules"]:
            lines.append(
                f"  {rule['target']}  {rule['state']}  "
                + tr("trace.expired", "срок истёк")
                + "  "
                + str(rule["expired"])
            )
        lines.append(tr("trace.observation_only", "Отчёт не выдаёт разрешение на старт."))
    section(tr("trace.gaps", "Ограничения"), [explain(gap) for gap in report["gaps"]])
    return "\n".join(lines)


def command(args) -> int:
    answer = query(args.target, args.ref, args.related_ref, args.compare, args.events, args.also)
    if "error" in answer:
        reason = answer["error"]
        if args.json:
            print(json.dumps({"error": reason}))
        else:
            print(tr("trace.error", "Ошибка трассировки") + "  " + explain(reason), file=sys.stderr)
        return 2
    print(json.dumps(answer, ensure_ascii=False, indent=2) if args.json else render(answer))
    return 0


def register(sub) -> None:
    parser = sub.add_parser("trace", help=tr("trace.help", "показать связи требования или задачи в ревизии Git"))
    parser.add_argument("target", help=tr("trace.target", "полный ключ, например feat-math#REQ-01 или feat-math#T-01"))
    parser.add_argument("--ref", default="HEAD", help=tr("trace.ref", "ревизия Git, по умолчанию HEAD"))
    parser.add_argument("--json", action="store_true", help=tr("trace.json", "вывести отчёт в JSON"))
    parser.add_argument("--also", help=tr("trace.also", "добавить связанную цель только в сводку неполных результатов"))
    parser.add_argument("--related-ref", help=tr("trace.related", "найти связи в другом дереве Git"))
    parser.add_argument("--compare", help=tr("trace.compare", "сравнить с прежней ревизией"))
    parser.add_argument(
        "--events", action="store_true", help=tr("trace.events", "добавить наблюдения сервиса координации")
    )
    parser.set_defaults(func=command)
