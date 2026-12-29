"""`sdd graph snapshot [--out]` — самодостаточный HTML графа (без БД: данные из файлов SDD)."""

from __future__ import annotations

import datetime
import io
import json
import os
import re
import stat
import subprocess
from collections import defaultdict
from pathlib import Path

from ..core import common as sdd
from ..i18n import doc_text, languages, tr
from .ingest import EMPTY_FINGERPRINT, Model

PALETTE = {
    "Spec": "#177E63",
    "Requirement": "#5BA98F",
    "Task": "#6E9BC9",
    "ADR": "#B0611A",
    "Resource": "#3D6FA8",
    "KPI": "#8244A8",
    "Persona": "#A8447E",
    "NonGoal": "#71767B",
    "Principle": "#8A8F4A",
    "Constraint": "#4A8F8A",
    "Risk": "#B04A4A",
    "OpenQuestion": "#9A8F71",
    "Initiative": "#5B4AA8",
    "Lesson": "#C29224",
    "Incident": "#8C2F2F",
}

TEMPLATE = """<!doctype html>
<html lang="__LANG__"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
  body{margin:0;font-family:"Segoe UI",system-ui,sans-serif;background:#F6F7F4;color:#202A31}
  @media (prefers-color-scheme:dark){body{background:#131A20;color:#E3E9E5}#panel{background:#1A232B!important;border-color:#2C3944!important}}
  header{padding:14px 20px;font-size:14px;display:flex;gap:18px;flex-wrap:wrap;align-items:center}
  .chip{display:inline-flex;align-items:center;gap:5px;font-size:12px;cursor:pointer;user-select:none}.chip.off{opacity:.3}
  .dot{width:10px;height:10px;border-radius:50%}
  #cv{display:block;width:100vw;height:calc(100vh - 90px);cursor:grab}
  #panel{position:fixed;right:12px;top:56px;max-width:320px;background:#fff;border:1px solid #D8DED6;border-radius:8px;padding:10px 14px;font-size:12.5px;display:none;box-shadow:0 4px 14px rgba(0,0,0,.12)}
  #panel .mono{font-family:Consolas,monospace;font-size:11.5px;opacity:.75}
</style></head><body>
<header><b>__HEADING__</b><span>__SUMMARY__</span><span id="legend"></span></header>
<canvas id="cv"></canvas><div id="panel"></div>
<script>
const NODES=__NODES__,EDGES=__EDGES__,COLOR=__COLORS__;
const cv=document.getElementById('cv'),ctx=cv.getContext('2d');let W,H,dpr=window.devicePixelRatio||1;
function resize(){W=cv.clientWidth;H=cv.clientHeight;cv.width=W*dpr;cv.height=H*dpr;ctx.setTransform(dpr,0,0,dpr,0,0)}
window.addEventListener('resize',resize);resize();
const idx={};NODES.forEach((n,i)=>{idx[n.id]=i;n.x=W/2+Math.cos(i*2.399)*(80+i*3);n.y=H/2+Math.sin(i*2.399)*(60+i*2);n.vx=0;n.vy=0});
const links=EDGES.filter(e=>idx[e.from]!=null&&idx[e.to]!=null).map(e=>({s:idx[e.from],t:idx[e.to],rel:e.rel}));
const hidden=new Set();const lg=document.getElementById('legend');
[...new Set(NODES.map(n=>n.label))].forEach(l=>{const s=document.createElement('span');s.className='chip';
 const d=document.createElement('span');d.className='dot';d.style.background=COLOR[l]||'#888';s.appendChild(d);s.appendChild(document.createTextNode(l));
 s.onclick=()=>{hidden.has(l)?hidden.delete(l):hidden.add(l);s.classList.toggle('off')};lg.appendChild(s)});
let alpha=1;function step(){if(alpha<0.005)return;alpha*=0.985;
 for(const l of links){const a=NODES[l.s],b=NODES[l.t];const dx=b.x-a.x,dy=b.y-a.y,d=Math.hypot(dx,dy)||1,f=(d-110)/d*0.2*alpha;a.vx+=dx*f;a.vy+=dy*f;b.vx-=dx*f;b.vy-=dy*f}
 for(let i=0;i<NODES.length;i++)for(let j=i+1;j<NODES.length;j++){const a=NODES[i],b=NODES[j];const dx=b.x-a.x,dy=b.y-a.y;let d2=dx*dx+dy*dy;if(d2>36000)continue;d2=Math.max(d2,100);const f=1400/d2*alpha,d=Math.sqrt(d2);a.vx-=dx/d*f;a.vy-=dy/d*f;b.vx+=dx/d*f;b.vy+=dy/d*f}
 for(const n of NODES){n.vx+=(W/2-n.x)*0.0006*alpha;n.vy+=(H/2-n.y)*0.0006*alpha;if(n!==dragN){n.x+=n.vx;n.y+=n.vy}n.vx*=0.85;n.vy*=0.85}}
let scale=1,ox=0,oy=0;function draw(){step();ctx.clearRect(0,0,W,H);ctx.save();ctx.translate(ox,oy);ctx.scale(scale,scale);
 const dark=matchMedia('(prefers-color-scheme: dark)').matches;ctx.strokeStyle=dark?'rgba(200,215,205,.25)':'rgba(60,80,70,.22)';ctx.lineWidth=1/scale;
 for(const l of links){const a=NODES[l.s],b=NODES[l.t];if(hidden.has(a.label)||hidden.has(b.label))continue;ctx.beginPath();ctx.moveTo(a.x,a.y);ctx.lineTo(b.x,b.y);ctx.stroke()}
 for(const n of NODES){if(hidden.has(n.label))continue;const r=n.label==='Spec'||n.label==='Resource'?9:6;ctx.beginPath();ctx.arc(n.x,n.y,r,0,7);ctx.fillStyle=COLOR[n.label]||'#888';
  ctx.globalAlpha=n.status==='deprecated'||n.status==='dropped'?.35:1;ctx.fill();ctx.globalAlpha=1;
  if(scale>0.7){ctx.fillStyle=dark?'#E3E9E5':'#202A31';ctx.font='11px Segoe UI';ctx.fillText(n.id,n.x+r+3,n.y+3)}}
 ctx.restore();requestAnimationFrame(draw)}
let dragN=null,panning=false,px=0,py=0;
function pick(mx,my){const x=(mx-ox)/scale,y=(my-oy)/scale;return NODES.find(n=>!hidden.has(n.label)&&Math.hypot(n.x-x,n.y-y)<12)}
cv.onmousedown=e=>{const n=pick(e.offsetX,e.offsetY);if(n)dragN=n;else panning=true;px=e.offsetX;py=e.offsetY};
window.onmousemove=e=>{const r=cv.getBoundingClientRect(),mx=e.clientX-r.left,my=e.clientY-r.top;if(dragN){dragN.x=(mx-ox)/scale;dragN.y=(my-oy)/scale;alpha=Math.max(alpha,.3)}else if(panning){ox+=mx-px;oy+=my-py;px=mx;py=my}};
window.onmouseup=()=>{dragN=null;panning=false};
cv.onclick=e=>{const n=pick(e.offsetX,e.offsetY),p=document.getElementById('panel');if(!n){p.style.display='none';return}
 p.textContent='';const add=(tag,text,cls)=>{const el=document.createElement(tag);if(cls)el.className=cls;el.textContent=text;p.appendChild(el);return el};
 const br=()=>p.appendChild(document.createElement('br'));
 add('b',n.id);add('span',' ('+n.label+(n.status?' · '+n.status:'')+')','mono');br();
 if(n.title){add('span',n.title);br()}
 if(n.source){add('span',n.source,'mono');br()}
 for(const l of links){if(NODES[l.s]!==n&&NODES[l.t]!==n)continue;const o=NODES[l.s]===n?NODES[l.t]:NODES[l.s];add('div',l.rel+' '+(NODES[l.s]===n?'→':'←')+' '+o.id,'mono')}
 p.style.display='block'};
cv.onwheel=e=>{e.preventDefault();const k=e.deltaY<0?1.12:0.89;ox=e.offsetX-(e.offsetX-ox)*k;oy=e.offsetY-(e.offsetY-oy)*k;scale*=k};
draw();
</script></body></html>
"""


# Текст репозитория попадает в HTML двумя путями, и у каждого своё экранирование:
# данные в `<script>` — через JSON, где `<`, `>`, `&` и разделители строк U+2028/U+2029 записаны `\uXXXX`
# (валидный JSON и валидный литерал JS; браузер не видит `</script>` внутри данных); текст в DOM — только
# через `textContent`/`createElement`, конкатенации в `innerHTML` в шаблоне нет. Заголовок узла может нести
# `<>&"'`, а `json.dumps` не экранирует `<` и `/`, поэтому без замены `</script>` из заголовка
# закрыл бы блок кода.
_SCRIPT_ESCAPES = (("<", "\\u003c"), (">", "\\u003e"), ("&", "\\u0026"), (" ", "\\u2028"), (" ", "\\u2029"))


def script_json(obj) -> str:
    """JSON для вставки в `<script>`: символы, которые HTML-разбор читает раньше JS, записаны `\\uXXXX`.

    Замена идёт по готовому тексту `json.dumps`: вне строк этих символов в JSON нет, внутри строк экран
    `\\uXXXX` — та же строка для `JSON.parse` и для литерала JS, поэтому обратный разбор отдаёт исходный текст."""
    text = json.dumps(obj, ensure_ascii=False)
    for raw, escaped in _SCRIPT_ESCAPES:
        text = text.replace(raw, escaped)
    return text


def model_nodes_edges(model: Model, resolved) -> tuple[list[dict], list[dict]]:
    """Узлы и рёбра снапшота из модели — отдельно от сборки HTML, чтобы тест сверял их с тем, что уехало в страницу."""
    nodes = [
        {
            "id": p.get("id"),
            "label": label,
            "title": (p.get("title") or p.get("text") or p.get("name") or "")[:120],
            "status": p.get("status", ""),
            "source": p.get("source", ""),
        }
        for label, p in model.nodes.values()
    ]
    edges = [{"from": s, "rel": r, "to": d} for s, r, d in resolved]
    return nodes, edges


def render(nodes: list[dict], edges: list[dict], ingested: str | None = None) -> str:
    """HTML снапшота по уже собранным узлам и рёбрам. Один сборщик на команду и на тесты."""
    parts = {
        "LANG": languages().project,
        "TITLE": doc_text("graph.snapshot.title", "Граф знаний SDD — снапшот"),
        "HEADING": doc_text("graph.snapshot.heading", "Граф знаний SDD"),
        "SUMMARY": doc_text(
            "graph.snapshot.summary",
            "снапшот: {time} · узлов: {nodes} · рёбер: {edges}",
            time=ingested or datetime.datetime.now().isoformat(timespec="minutes"),
            nodes=len(nodes),
            edges=len(edges),
        ),
        "NODES": script_json(nodes),
        "EDGES": script_json(edges),
        "COLORS": script_json(PALETTE),
    }
    # Имена узлов могут содержать маркеры. Подставляем только в исходный шаблон.
    return re.sub(r"__([A-Z]+)__", lambda m: parts[m[1]], TEMPLATE)


def snapshot(out: str) -> int:
    model = Model(sdd.ROOT)
    resolved = model.build()
    nodes, edges = model_nodes_edges(model, resolved)
    html = render(nodes, edges)
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(html, encoding="utf-8")
    print(
        tr(
            "graph.snapshot.snapshot.1",
            "Снапшот: {out} ({len} узлов, {len_2} рёбер)",
            out=out,
            len=len(nodes),
            len_2=len(edges),
        )
    )
    return 0


# Local queries share the parser and the index hook's context-local file reader.
# They do not depend on FalkorDB, write a graph, or check out another branch.
def _git(*args, data=None):
    cmd = ["git", "--no-replace-objects", "-c", "core.warnAmbiguousRefs=true", *args]
    p = subprocess.run(
        cmd,
        input=data,
        capture_output=True,
        timeout=60,
        cwd=sdd.REPO,
        # Older Git versions ignore GIT_NO_LAZY_FETCH. Deny transports as well.
        env={
            **os.environ,
            "GIT_ALLOW_PROTOCOL": "",
            "GIT_NO_LAZY_FETCH": "1",
            "GIT_OPTIONAL_LOCKS": "0",
            "GIT_TERMINAL_PROMPT": "0",
        },
    )
    if p.returncode or p.stderr:
        raise ValueError("git_unavailable")
    return p.stdout


def _resolve(ref):
    if not ref or ref.startswith("-") or any(ord(c) < 32 or c == ":" for c in ref) or not (sdd.REPO / ".git").exists():
        raise ValueError("invalid_ref")
    try:
        sha = _git("rev-parse", "--verify", ref + "^{commit}").strip().decode("ascii")
    except ValueError:
        raise ValueError("invalid_ref") from None
    if not re.fullmatch(r"[a-f0-9]{40}(?:[a-f0-9]{24})?", sha):
        raise ValueError("invalid_ref")
    return sha


def _committed(sha, dirs):
    entries = {}
    for line in _git("ls-tree", "-rz", sha, "--", *dirs).split(b"\0"):
        if not line:
            continue
        meta, name = line.split(b"\t", 1)
        mode, kind, oid = meta.split()
        if mode not in (b"100644", b"100755") or kind != b"blob" or b"\\" in name:
            raise ValueError("unsupported_path")
        if name.lower().endswith(b".md"):
            entries[name.decode("utf8")] = oid
    stream = io.BytesIO(_git("cat-file", "--batch", data=b"".join(oid + b"\n" for oid in entries.values())))
    result = {}
    for name, oid in entries.items():
        key, kind, size = stream.readline().split()
        if key != oid or kind != b"blob":
            raise ValueError("unreadable_source")
        result[name] = stream.read(int(size))
        if stream.read(1) != b"\n":
            raise ValueError("unreadable_source")
    return result


def _disk(dirs):
    if (sdd.REPO / ".git").exists() and _git("ls-files", "-u", "-z", "--", *dirs):
        raise ValueError("git_conflict")
    files = {}

    def collect(path):
        stat_info = path.lstat()
        if (
            stat.S_ISLNK(stat_info.st_mode)
            or getattr(stat_info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ):
            raise ValueError("unsupported_path")
        if stat.S_ISDIR(stat_info.st_mode):
            for child in path.iterdir():
                collect(child)
        elif path.suffix.lower() == ".md":
            if not stat.S_ISREG(stat_info.st_mode):
                raise ValueError("unsupported_path")
            files[path.relative_to(sdd.REPO).as_posix()] = path.read_bytes()

    if sdd.ROOT.is_symlink() or getattr(sdd.ROOT.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError("unsupported_path")
    for d in dirs:
        path = sdd.REPO / d
        try:
            path.lstat()
        except FileNotFoundError:
            continue
        collect(path)
    return files


def _answer(tool, key, nodes, edges):
    """Project the same relationship sets as the shared impact/why queries."""
    label = nodes.get(key, (None,))[0]
    if label not in ({"Resource"} if tool == "impact" else {"Spec", "Resource", "ADR"}):
        return {"error": "unknown_node"}

    def props(ids):
        return [nodes[x][1] for x in sorted(ids)]

    # Lessons also have RELATES_TO edges. Only an ADR can justify a decision.
    forward, backward = defaultdict(set), defaultdict(set)
    for a, r, b in edges:
        if r == "RELATES_TO" and nodes[a][0] != "ADR":
            continue
        if r == "DEPENDS_ON" and nodes[a][0] != "Resource":
            continue
        if r in {"RELATES_TO", "DEPENDS_ON", "CONCERNS", "ORIGINATES_FROM"}:
            forward[r, a].add(b)
            backward[r, b].add(a)

    def links(rel, ids, reverse=False):
        index = backward if reverse else forward
        return {other for item in ids for other in index.get((rel, item), ())}

    resources = {key}
    if label == "ADR":
        resources = links("CONCERNS", {key})
    elif tool == "impact":
        frontier = {key}
        while frontier:
            frontier = links("DEPENDS_ON", frontier, True) - resources
            resources.update(frontier)
    parent = {b: a for a, r, b in edges if r == "HAS_TASK"}
    uses = defaultdict(set)
    tasks = set()
    for a, r, b in edges:
        if r == "USES" and b in resources:
            uses[parent.get(a, a)].add(b)
            if a in parent and nodes[a][1].get("state_hint") == "open":
                tasks.add(a)
    if tool == "impact":
        return {
            "resource": nodes[key][1],
            "transitive_dependents": props(resources - {key}),
            "specs_using": [nodes[x][1] | {"uses": sorted(uses[x])} for x in sorted(uses)],
            "open_tasks": [nodes[t][1] | {"spec": parent[t]} for t in sorted(tasks)],
            "related_adrs": props(links("CONCERNS", resources, True)),
        }
    if label == "ADR":
        return {
            "adr": nodes[key][1],
            "resources": props(resources),
            "related_specs": props(links("RELATES_TO", {key})),
            "specs_using_resources": props(uses),
        }
    specs = [key] if label == "Spec" else sorted(uses)
    chains = [
        {
            "spec": nodes[x][1],
            "origins": props(links("ORIGINATES_FROM", {x})),
            "adrs": props(links("RELATES_TO", {x}, True)),
        }
        for x in specs
    ]
    result = {"chains": chains}
    if label == "Resource":
        result["adrs_concerning_resource"] = props(links("CONCERNS", {key}, True))
    return result


def query(tool, key, ref=None, worktree=False):
    """One explicit local source. No fallbacks to live files or the shared graph."""
    coverage = {
        "source": "worktree" if worktree else "git",
        "commit": None,
        "requested_fingerprint": None,
        "read_fingerprint": None,
        "complete": False,
        "reason": None,
    }
    try:
        if (ref is not None) == worktree:
            raise ValueError("invalid_source")
        dirs = [(sdd.ROOT.relative_to(sdd.REPO) / d).as_posix() for d in sdd.SOURCE_DIRS]
        if worktree:
            files = _disk(dirs)
        else:
            coverage["commit"] = _resolve(ref)
            files = _committed(coverage["commit"], dirs)
        with sdd.judging(sdd.IndexTree.from_files(sdd.REPO, files)) as tree:
            fp = sdd.fingerprint(sdd.ROOT, tree=tree)
            coverage.update(requested_fingerprint=fp, read_fingerprint=fp)
            if fp == EMPTY_FINGERPRINT:
                raise ValueError("empty_fingerprint")
            model = Model(sdd.ROOT)
            edges = model.build()
            # A new project may have a registry but no PRD yet. Model.core
            # emits one warning in that case. No other warning is waived.
            missing_prd = not sdd.exists(sdd.PRD_CORE)
            if (
                model.broken
                or len(model.warnings) > int(missing_prd)
                or sdd.registry_problems()
                or any(sdd.unparsed_tasks(spec) for spec in sdd.spec_dirs())
                or tree.failure
            ):
                raise ValueError("invalid_model")
            result = _answer(tool, key, model.nodes, edges)
        if worktree and files != _disk(dirs):
            raise ValueError("files_changed")
        if missing_prd:
            coverage["reason"] = "missing_prd"
            return {**result, "coverage": coverage, "stale": "unknown", "ingested_at": None, "note": model.warnings[0]}
        coverage["complete"] = True
        return {**result, "coverage": coverage, "stale": False, "ingested_at": None}
    except (ValueError, OSError, sdd.IndexReadError, subprocess.SubprocessError) as exc:
        known = {
            "invalid_source",
            "invalid_ref",
            "git_conflict",
            "git_unavailable",
            "unsupported_path",
            "empty_fingerprint",
            "invalid_model",
            "files_changed",
        }
        reason = str(exc) if str(exc) in known else "unreadable_source"
        coverage["reason"] = reason
        return {"error": reason, "coverage": coverage, "stale": "unknown", "ingested_at": None}
