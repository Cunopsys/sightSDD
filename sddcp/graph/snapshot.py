"""`sdd graph snapshot [--out]` — самодостаточный HTML графа (без БД: данные из файлов SDD)."""

from __future__ import annotations

import datetime
import json
import re
from pathlib import Path

from ..core import common as sdd
from ..i18n import doc_text, languages, tr
from .ingest import Model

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
