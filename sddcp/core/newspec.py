"""`sdd new <type> <slug> [--owner] [--no-coord]` — новая спека из шаблона.

Идентичность — `<type>-<slug>` + `uid` (uuidv7). При настроенной координации
slug резервируется claim'ом (`slug:<id>`, 7 дней), `seq` выделяется сервисом;
без координации `seq` пуст. Номера сканом папок не выделяются никогда.
"""
from __future__ import annotations

import datetime
import getpass
import os
from pathlib import Path

from . import common as sdd


def create_spec(spec_type: str, slug: str, owner: str, use_coord: bool = True) -> dict:
    """Библиотечная функция (используется CLI и gateway). Возвращает {id, uid, seq, dir} или {error}."""
    if spec_type not in sdd.SPEC_TYPES:
        return {"error": f"тип '{spec_type}' не из {sdd.SPEC_TYPES}"}
    if not sdd.SLUG_RE.match(slug):
        return {"error": f"slug '{slug}': только a-z, 0-9 и дефисы"}
    template_dir = sdd.TEMPLATES_DIR / sdd.TYPE_TO_TEMPLATE[spec_type]
    if not template_dir.exists():
        return {"error": f"шаблон не найден: {template_dir}"}
    spec_id = f"{spec_type}-{slug}"
    target_dir = sdd.SPECS_DIR / spec_id
    if target_dir.exists():
        return {"error": f"specs/{spec_id} уже существует"}
    notes = [f"slug '{slug}' уже используется: {d.name}" for d in sdd.spec_dirs()
             if (sdd.parse_spec_id(d.name) or {}).get("slug") == slug]

    seq = ""
    # Нужна: без координации НЕ делается резерв slug и не выделяется seq, а сам шаг об этом молчит —
    # о недоступности он говорит только в ветке `except` ниже.
    if use_coord and sdd.coord_dsn(warn=True):
        try:
            from ..coord.service import CoordService
            coord = CoordService.from_env()
            claim = coord.claim(f"slug:{spec_id}", ttl_s=7 * 24 * 3600, intent=f"sdd new by {owner}")
            if not claim.get("ok"):
                return {"error": f"slug '{spec_id}' уже зарезервирован: {claim.get('held_by')} "
                                 f"(до {claim.get('expires_at')}) — другой slug или согласуйте"}
            floor = max((int(s) for s in (str((sdd.file_front_matter(sdd.main_doc(d)) or {}).get("seq", ""))
                                          for d in sdd.spec_dirs()) if s.isdigit()), default=0)
            seq = str(coord.allocate("spec", floor=floor).get("seq") or "")
            notes.append(f"координация: slug зарезервирован holder={coord.holder} "
                         f"lease_id={claim.get('lease_id')} (TTL 7 дней; снимается пост-merge половиной — джоб sdd-integrate / "
                         f"sdd integrate — или локальным хуком при попадании спеки в main; отказ от спеки: "
                         f"sdd coord release <lease_id> --outcome abandoned), seq={seq or '—'}")
        except Exception as exc:  # координация — best-effort
            # Текст НЕ утверждает недоступность: `claim` отказывает и при живой координации —
            # например когда в чекауте нет ссылки `<remote>/<default>`, по которой считается след
            # заявки, а хранилище при этом уже ответило (`from_env`/`check_schema` прошли). Причину
            # несёт сам отказ, а не наша догадка.
            notes.append(f"seq не выделен и slug не зарезервирован: {sdd.redact_dsn(exc)} — добавьте "
                         f"remote с default-веткой и сделайте git fetch, либо создайте спеку без "
                         f"координации: sdd new ... --no-coord")

    uid = sdd.uuid7()
    replacements = {"{{ID}}": spec_id, "{{UID}}": uid, "{{SEQ}}": seq, "{{OWNER}}": owner,
                    "{{DATE}}": datetime.date.today().isoformat(),
                    "{{TITLE}}": slug.replace("-", " ").title()}
    target_dir.mkdir(parents=True)
    for src in sorted(template_dir.glob("*.md")):
        text = sdd.read_text(src)
        for k, v in replacements.items():
            text = text.replace(k, v)
        sdd.write_text(target_dir / src.name, text)
    try:
        mode = sdd.gates_mode()
    except Exception:            # sdd.toml не читается — поведение прежнее (draft, индекс переписывается)
        mode = "approvals"
    status = "draft"
    if mode == "mr":
        # В режиме mr главный документ черновика сразу in-review — отдельный MR «draft → in-review»
        # не нужен; plan.md остаётся draft (план — после gate2); плейсхолдеры в in-review validate допускает.
        if sdd.set_front_matter_status(sdd.main_doc(target_dir), "in-review"):
            status = "in-review"
        # Индекс — производный файл main; строку новой спеки добавит пост-merge (sdd-integrate).
        # Переписанный в ветке индекс ссорит два черновика на сервере GitLab, где merge=ours не исполняется.
        notes.append("INDEX.md не переписан: в режиме mr строку добавит пост-merge (sdd-integrate)")
    else:
        sdd.write_indexes()
    return {"id": spec_id, "uid": uid, "seq": seq, "class": sdd.TYPE_TO_CLASS[spec_type],
            "dir": str(target_dir), "notes": notes, "status": status}


def display_dir(directory: str) -> str:
    """Путь для перехода из каталога вызова. На разных дисках Windows общего корня нет."""
    try:
        return Path(os.path.relpath(directory)).as_posix()
    except ValueError:
        return Path(directory).as_posix()


def run(args) -> int:
    sdd.setup_stdout()
    owner = args.owner
    if owner is None:
        try:
            owner = getpass.getuser()
        except (OSError, KeyError, ImportError):
            owner = None
    if not owner or not owner.strip():
        print("[ERROR] Не задан владелец спеки. Укажите --owner <имя>.")
        return 1
    out = create_spec(args.type, args.slug, owner, not args.no_coord)
    if "error" in out:
        print(f"[ERROR] {out['error']}")
        return 1
    for n in out["notes"]:
        print(f"[info] {n}")
    print(f"Создана спека: {display_dir(out['dir'])}/  (класс: {out['class']}, seq: {out['seq'] or '—'})")
    if out.get("status") == "in-review":
        doc = "spec.md" if args.type == "quick" else "requirements.md (plan.md — draft до gate2)"
        print(f"Дальше: главный документ сразу in-review — заполните {doc}, закоммитьте и откройте MR к gate2 "
              f"(push пустой ветки откажет pre-push).")
    elif args.type == "quick":
        print("Дальше: spec.md → gate2 → реализация.")
    else:
        print("Дальше: requirements.md → gate2 → plan.md (resources:) → tasks.md → gate3 → "
              "sdd coord ready/claim → реализация.")
    return 0


def register(sub) -> None:
    p = sub.add_parser("new", help="новая спека <type>-<slug>")
    p.add_argument("type", choices=sdd.SPEC_TYPES)
    p.add_argument("slug")
    p.add_argument("--owner", help="владелец спеки (по умолчанию — имя пользователя ОС)")
    p.add_argument("--no-coord", action="store_true", help="не обращаться к координации")
    p.set_defaults(func=run)
