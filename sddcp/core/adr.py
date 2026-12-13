"""`sdd adr amend <stem> --spec <id> --title <t> [--text <text>|stdin] [--resources a,b] [--no-emit]` — датированное
уточнение ADR + событие `decision`.

ADR append-only: Y-Statement / Options / Decision / Consequences существующего ADR не меняются. Уточнение —
подраздел `### <дата> — <spec-id>: <title>` в разделе `## Уточнения` (+ строка `- Уточнение: <spec-id>` в
`## Related`); смена решения — новый ADR (Supersedes / Superseded by). `adr_change_violations(old, new)` — чистая
проверка этого правила для `sdd validate` (рабочая копия ↔ HEAD) и `sdd hook commit-range`. Только stdlib;
координация — best-effort (как `approve.emit_status`).
"""

from __future__ import annotations

import datetime
import re
import sys
from pathlib import Path

from ..i18n import languages, tr
from . import common as sdd

AMEND_SECTION = "## Уточнения"
AMEND_SECTIONS = (AMEND_SECTION, "## Clarifications")
RELATED_SECTION = "## Related"
APPEND_ONLY_SECTIONS = (*AMEND_SECTIONS, RELATED_SECTION)
HEADER_MUTABLE_RE = re.compile(r"^>\s*\*\*(Status|Supersedes|Superseded by):\*\*")
SUPERSEDED_RE = re.compile(r"\*\*Status:\*\*\s*Superseded\b", re.IGNORECASE)
SUPERSEDES_RE = re.compile(r"\*\*Supersedes:\*\*\s*([^\u00b7\n]*)")
SUPERSEDED_BY_RE = re.compile(r"\*\*Superseded by:\*\*\s*([^\u00b7\n]*)")
RELATED_LINE = "- Уточнение: {spec}"


# ------------------------------------------------------------------ разбор


def stem_of(ref: str) -> str:
    """`ADR-20260830-x` | `20260830-x` | `adr/20260830-x.md` → `20260830-x`."""
    s = ref.strip().replace("\\", "/").rsplit("/", 1)[-1]
    if s.lower().endswith(".md"):
        s = s[:-3]
    return s[4:] if s.upper().startswith("ADR-") else s


def split_sections(text: str) -> list[tuple[str, list[str]]]:
    """[(heading, lines)] по заголовкам `## …`; первая пара — шапка с heading ''.
    `## ` внутри fenced-блока (```/~~~) заголовком не считается."""
    out: list[tuple[str, list[str]]] = []
    head, buf = "", []
    fence: str | None = None
    for ln in sdd.norm(text).split("\n"):
        if fence is None and ln.startswith("## "):
            out.append((head, buf))
            head, buf = ln.strip(), []
            continue
        buf.append(ln)
        stripped = ln.lstrip()
        if fence is None:
            if stripped.startswith(("```", "~~~")):
                fence = stripped[:3]
        elif stripped.startswith(fence):
            fence = None
    out.append((head, buf))
    return out


def _body(lines: list[str]) -> str:
    return "\n".join(lines).strip("\n")


def adr_change_violations(old: str, new: str) -> list[str]:
    """Чем новый текст ADR нарушает append-only относительно старого. Пусто — изменений нет или они допустимы:
    добавления в конец `## Уточнения` / `## Related`, строки `**Status:**` / `**Supersedes:** … **Superseded by:**` в шапке."""
    if sdd.norm(old) == sdd.norm(new):
        return []
    old_secs, new_secs = split_sections(old), split_sections(new)
    old_map = {h: b for h, b in old_secs}
    new_map = {h: b for h, b in new_secs}
    bad: list[str] = []
    if len(new_map) != len(new_secs) or len(new_map.keys() & AMEND_SECTIONS) > 1:
        bad.append(tr("core.adr.adr_change_violations.1", "дублирующиеся заголовки разделов"))
    # шапка: всё, кроме изменяемых строк статуса/supersede, неизменно
    old_head = [ln for ln in old_map.get("", []) if not HEADER_MUTABLE_RE.match(ln)]
    new_head = [ln for ln in new_map.get("", []) if not HEADER_MUTABLE_RE.match(ln)]
    if _body(old_head) != _body(new_head):
        bad.append(
            tr(
                "core.adr.adr_change_violations.2",
                "шапка (заголовок, дата, автор) изменена — допустимы только строки Status / Superseded by",
            )
        )
    old_sup = m.group(1).strip() if (m := SUPERSEDES_RE.search(old)) else ""
    new_sup = m.group(1).strip() if (m := SUPERSEDES_RE.search(new)) else ""
    if old_sup != new_sup:
        bad.append(
            tr(
                "core.adr.adr_change_violations.3",
                "строка Supersedes изменена — supersede объявляется в новом ADR, старый получает только Superseded by",
            )
        )
    if SUPERSEDED_RE.search(new) and not SUPERSEDED_RE.search(old):
        by = m.group(1).strip() if (m := SUPERSEDED_BY_RE.search(new)) else ""
        if by in ("", "—", "-"):
            bad.append(
                tr(
                    "core.adr.adr_change_violations.4",
                    "осиротевший supersede: Status: Superseded требует заполненного Superseded by",
                )
            )
    old_heads = [h for h, _ in old_secs if h]
    new_heads = [h for h, _ in new_secs if h]
    kept = [h for h in new_heads if h in set(old_heads)]
    if set(kept) == set(old_heads) and kept != old_heads:
        bad.append(
            tr(
                "core.adr.adr_change_violations.5",
                "порядок разделов изменён — ADR append-only, разделы не переставляются",
            )
        )
    for h, lines in old_secs:
        if not h:
            continue
        if h not in new_map:
            bad.append(tr("core.adr.adr_change_violations.6", "раздел {h} удалён", h=h))
            continue
        old_b, new_b = _body(lines), _body(new_map[h])
        if h in APPEND_ONLY_SECTIONS:
            if old_b and not new_b.startswith(old_b):
                bad.append(
                    tr(
                        "core.adr.adr_change_violations.7",
                        "в разделе {h} изменено или удалено написанное ранее — допустимы только добавления в конец",
                        h=h,
                    )
                )
        elif old_b != new_b:
            bad.append(tr("core.adr.adr_change_violations.8", "раздел {h} изменён", h=h))
    for h, _ in new_secs:
        if h and h not in old_map and h not in APPEND_ONLY_SECTIONS:
            bad.append(
                tr(
                    "core.adr.adr_change_violations.9",
                    "добавлен раздел {h} — новые разделы, кроме «Уточнения»/Related, не допускаются",
                    h=h,
                )
            )
    return bad


# ------------------------------------------------------------------ amend


def _section_span(lines: list[str], *headings: str) -> tuple[int, int] | None:
    """(индекс строки заголовка, индекс конца раздела — следующий `## ` вне fenced-блока, или len)."""
    start = None
    fence: str | None = None
    for i, ln in enumerate(lines):
        stripped = ln.lstrip()
        if fence is None and ln.startswith("## "):
            if start is not None:
                return start, i
            if ln.strip() in headings:
                start = i
            continue
        if fence is None:
            if stripped.startswith(("```", "~~~")):
                fence = stripped[:3]
        elif stripped.startswith(fence):
            fence = None
    return (start, len(lines)) if start is not None else None


def _insert_block(lines: list[str], at: int, block: list[str]) -> None:
    """Вставить блок так, чтобы вокруг была ровно одна пустая строка."""
    while at > 0 and lines[at - 1].strip() == "" and (at < len(lines) and lines[at].strip() == ""):
        del lines[at - 1]
        at -= 1
    if at > 0 and lines[at - 1].strip() != "":
        block = [""] + block
    if at < len(lines) and lines[at].strip() != "":
        block = block + [""]
    lines[at:at] = block


def amend(text: str, spec_id: str, title: str, body: str, date: str | None = None) -> str:
    """Новый текст ADR с подразделом уточнения и строкой в Related (чистая функция; ValueError при отказе)."""
    title, body = title.strip(), body.strip()
    if not title or not body:
        raise ValueError(tr("core.adr.amend.1", "нужны непустые --title и текст уточнения (--text или stdin)"))
    for what, val in (("title", title), ("text", body)):
        ph = sdd.PLACEHOLDER_RE.findall(val)
        if ph:
            raise ValueError(
                tr(
                    "core.adr.amend.2",
                    "{what}: незаполненные плейсхолдеры: {value2}",
                    what=what,
                    value2=", ".join(sorted(set(ph))[:5]),
                )
            )
    if SUPERSEDED_RE.search(text):
        raise ValueError(
            tr("core.adr.amend.3", "ADR имеет статус Superseded — уточняйте ADR-преемника (Superseded by)")
        )
    date = date or datetime.date.today().isoformat()
    lines = sdd.norm(text).rstrip("\n").split("\n")
    sub = [f"### {date} — {spec_id}: {title}", ""] + body.split("\n")
    english = languages().project == "en"
    span = _section_span(lines, *AMEND_SECTIONS)
    if span is None:
        rel = _section_span(lines, RELATED_SECTION)
        at = rel[0] if rel else len(lines)
        _insert_block(lines, at, [AMEND_SECTIONS[1] if english else AMEND_SECTION, ""] + sub)
    else:
        _insert_block(lines, span[1], sub)
    aliases = (RELATED_LINE.format(spec=spec_id), f"- Clarification: {spec_id}")
    related_line = aliases[1] if english else aliases[0]
    rel = _section_span(lines, RELATED_SECTION)
    if rel is None:
        _insert_block(lines, len(lines), [RELATED_SECTION, "", related_line])
    elif not any(ln.strip() in aliases for ln in lines[rel[0] : rel[1]]):
        # Append-only требует вставки после последней непустой строки раздела.
        # У пункта могут быть продолжения с отступом или HTML-комментарием, как в TEMPLATE.md.
        # Вставка сразу после первой строки такого пункта разорвала бы его текст.
        last = max((i for i in range(rel[0] + 1, rel[1]) if lines[i].strip()), default=None)
        if last is None:
            _insert_block(lines, rel[0] + 1, [related_line])
        else:
            lines.insert(last + 1, related_line)
    return "\n".join(lines).rstrip("\n") + "\n"


def amend_file(path: Path, spec_id: str, title: str, body: str, date: str | None = None) -> dict:
    if not path.exists():
        return {
            "error": tr(
                "core.adr.amend_file.1",
                "ADR {name} не найден в {value2}/",
                name=path.name,
                value2=sdd.ADR_DIR.relative_to(sdd.REPO).as_posix(),
            )
        }
    try:
        new = amend(sdd.read_text(path), spec_id, title, body, date)
    except ValueError as exc:
        return {"error": str(exc)}
    sdd.write_text(path, new)
    date = date or datetime.date.today().isoformat()
    return {
        "ok": True,
        "adr": sdd.adr_id_of(path),
        "file": path.relative_to(sdd.REPO).as_posix(),
        "section": f"### {date} — {spec_id}: {title.strip()}",
    }


def emit_decision(adr_id: str, spec_id: str, title: str, resources: list[str]) -> dict:
    """Событие `decision` (best-effort): координация недоступна → {"warn": …, "retry": <команда>}."""
    retry = f'python -m sddcp coord emit decision --target {adr_id} --summary "{title}"' + (
        f" --resources {','.join(resources)}" if resources else ""
    )
    if not sdd.coord_dsn():
        return {
            "warn": tr("core.adr.emit_decision.1", "координация не настроена — событие decision не опубликовано"),
            "retry": retry,
        }
    try:
        from ..coord.service import CoordService

        out = CoordService.from_env().emit(
            "decision", adr_id, {"summary": title, "resources": resources, "spec": spec_id}
        )
        return {"ok": True, "cursor": out.get("cursor")}
    except Exception as exc:
        return {
            "warn": tr(
                "core.adr.emit_decision.2", "событие decision не опубликовано ({value1})", value1=sdd.redact_dsn(exc)
            ),
            "retry": retry,
        }


# ------------------------------------------------------------------ CLI


def run(args) -> int:
    sdd.setup_stdout()
    stem = stem_of(args.stem)
    path = sdd.ADR_DIR / f"{stem}.md"
    spec_dir = sdd.SPECS_DIR / args.spec
    if not spec_dir.is_dir():
        print(tr("core.adr.run.1", "[ERROR] спека specs/{spec} не найдена", spec=args.spec))
        return 1
    text = args.text
    if text is None:
        text = "" if sys.stdin is None or sys.stdin.isatty() else sys.stdin.read()
    out = amend_file(path, args.spec, args.title, text)
    if "error" in out:
        print(f"[ERROR] {out['error']}")
        return 1
    print(f"OK. {out['file']}: {out['section']}")
    if args.no_emit:
        return 0
    resources = sdd.list_tokens(args.resources) if args.resources else sdd.spec_resources(spec_dir)
    ev = emit_decision(out["adr"], args.spec, args.title.strip(), resources)
    if ev.get("ok"):
        print(
            tr(
                "core.adr.run.2",
                "Событие decision опубликовано (cursor {value1}, resources: {value2}).",
                value1=ev.get("cursor"),
                value2=", ".join(resources) or "—",
            )
        )
    else:
        print(tr("core.adr.run.3", "[warn] {warn} — повторите: {retry}", warn=ev["warn"], retry=ev["retry"]))
    return 0


def register(sub) -> None:
    p = sub.add_parser(
        "adr",
        help=tr(
            "core.adr.register.1",
            "ADR: amend <stem> --spec <id> --title … [--text …] — датированное уточнение + decision",
        ),
    )
    s = p.add_subparsers(dest="adr_cmd", required=True)
    a = s.add_parser("amend")
    a.add_argument("stem", help="20260830-slug | ADR-20260830-slug | adr/20260830-slug.md")
    a.add_argument(
        "--spec",
        required=True,
        help=tr(
            "core.adr.register.2",
            "спека, от имени которой уточнение (resources для события — из её plan.md)",
        ),
    )
    a.add_argument(
        "--title", required=True, help=tr("core.adr.register.3", "заголовок подраздела «### <дата> — <spec>: <title>»")
    )
    a.add_argument("--text", default=None, help=tr("core.adr.register.4", "текст уточнения (иначе stdin)"))
    a.add_argument(
        "--resources",
        default="",
        help=tr("core.adr.register.5", "resources события через запятую (по умолчанию — из plan.md спеки)"),
    )
    a.add_argument("--no-emit", action="store_true", help=tr("core.adr.register.6", "не публиковать событие decision"))
    a.set_defaults(func=run)
