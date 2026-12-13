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

from ..i18n import languages, tr
from . import common as sdd
from . import template


def _spec_template(source: Path) -> str:
    """Смена языка затрагивает стандартные шаблоны. Локальные правки остаются приоритетными."""
    text = sdd.read_text(source)
    rel = Path("SDD/specs/templates") / source.parent.name / source.name
    lang = languages().project
    old = template.localized_file(rel, "ru" if lang == "en" else "en")
    if old.is_file() and text == old.read_text(encoding="utf-8"):
        return template.localized_file(rel, lang).read_text(encoding="utf-8")
    return text


def create_spec(spec_type: str, slug: str, owner: str, use_coord: bool = True) -> dict:
    """Библиотечная функция (используется CLI и gateway). Возвращает {id, uid, seq, dir} или {error}."""
    if spec_type not in sdd.SPEC_TYPES:
        return {
            "error": tr(
                "core.newspec.create_spec.1",
                "тип '{spec_type}' не из {SPEC_TYPES}",
                spec_type=spec_type,
                SPEC_TYPES=sdd.SPEC_TYPES,
            )
        }
    if not sdd.SLUG_RE.match(slug):
        return {"error": tr("core.newspec.create_spec.2", "slug '{slug}': только a-z, 0-9 и дефисы", slug=slug)}
    template_dir = sdd.TEMPLATES_DIR / sdd.TYPE_TO_TEMPLATE[spec_type]
    if not template_dir.exists():
        return {
            "error": tr("core.newspec.create_spec.3", "шаблон не найден: {template_dir}", template_dir=template_dir)
        }
    spec_id = f"{spec_type}-{slug}"
    target_dir = sdd.SPECS_DIR / spec_id
    if target_dir.exists():
        return {"error": tr("core.newspec.create_spec.4", "specs/{spec_id} уже существует", spec_id=spec_id)}
    notes = [
        tr("core.newspec.create_spec.5", "slug '{slug}' уже используется: {name}", slug=slug, name=d.name)
        for d in sdd.spec_dirs()
        if (sdd.parse_spec_id(d.name) or {}).get("slug") == slug
    ]

    seq = ""
    # Нужна: без координации НЕ делается резерв slug и не выделяется seq, а сам шаг об этом молчит —
    # о недоступности он говорит только в ветке `except` ниже.
    if use_coord and sdd.coord_dsn(warn=True):
        try:
            from ..coord.service import CoordService

            coord = CoordService.from_env()
            claim = coord.claim(f"slug:{spec_id}", ttl_s=7 * 24 * 3600, intent=f"sdd new by {owner}")
            if not claim.get("ok"):
                return {
                    "error": tr(
                        "core.newspec.create_spec.6",
                        "slug '{spec_id}' уже зарезервирован: {value2} (до {value3}) — другой slug или согласуйте",
                        spec_id=spec_id,
                        value2=claim.get("held_by"),
                        value3=claim.get("expires_at"),
                    )
                }
            floor = max(
                (
                    int(s)
                    for s in (
                        str((sdd.file_front_matter(sdd.main_doc(d)) or {}).get("seq", "")) for d in sdd.spec_dirs()
                    )
                    if s.isdigit()
                ),
                default=0,
            )
            seq = str(coord.allocate("spec", floor=floor).get("seq") or "")
            notes.append(
                tr(
                    "core.newspec.create_spec.7",
                    "координация: slug зарезервирован holder={holder} lease_id={value2} (TTL 7 дней; снимается "
                    "пост-merge половиной — джоб sdd-integrate / sdd integrate — или локальным хуком при попадании спеки "
                    "в main; отказ от спеки: sdd coord release <lease_id> --outcome abandoned), seq={value3}",
                    holder=coord.holder,
                    value2=claim.get("lease_id"),
                    value3=seq or "—",
                )
            )
        except Exception as exc:  # координация — best-effort
            # Текст НЕ утверждает недоступность: `claim` отказывает и при живой координации —
            # например когда в чекауте нет ссылки `<remote>/<default>`, по которой считается след
            # заявки, а хранилище при этом уже ответило (`from_env`/`check_schema` прошли). Причину
            # несёт сам отказ, а не наша догадка.
            notes.append(
                tr(
                    "core.newspec.create_spec.8",
                    "seq не выделен и slug не зарезервирован: {value1} — добавьте remote с default-веткой и сделайте git "
                    "fetch, либо создайте спеку без координации: sdd new ... --no-coord",
                    value1=sdd.redact_dsn(exc),
                )
            )

    uid = sdd.uuid7()
    replacements = {
        "{{ID}}": spec_id,
        "{{UID}}": uid,
        "{{SEQ}}": seq,
        "{{OWNER}}": owner,
        "{{DATE}}": datetime.date.today().isoformat(),
        "{{TITLE}}": slug.replace("-", " ").title(),
    }
    target_dir.mkdir(parents=True)
    for src in sorted(template_dir.glob("*.md")):
        text = _spec_template(src)
        # Один проход — подставленные данные владельца сами могут выглядеть как слот.
        text = sdd.PLACEHOLDER_RE.sub(lambda m: replacements.get(m[0], m[0]), text)
        sdd.write_text(target_dir / src.name, text)
    try:
        mode = sdd.gates_mode()
    except Exception:  # sdd.toml не читается — поведение прежнее (draft, индекс переписывается)
        mode = "approvals"
    status = "draft"
    if mode == "mr":
        # В режиме mr главный документ черновика сразу in-review — отдельный MR «draft → in-review»
        # не нужен; plan.md остаётся draft (план — после gate2); плейсхолдеры в in-review validate допускает.
        if sdd.set_front_matter_status(sdd.main_doc(target_dir), "in-review"):
            status = "in-review"
        # Индекс — производный файл main; строку новой спеки добавит пост-merge (sdd-integrate).
        # Переписанный в ветке индекс ссорит два черновика на сервере GitLab, где merge=ours не исполняется.
        notes.append(
            tr(
                "core.newspec.create_spec.9",
                "INDEX.md не переписан: в режиме mr строку добавит пост-merge (sdd-integrate)",
            )
        )
    else:
        sdd.write_indexes()
    return {
        "id": spec_id,
        "uid": uid,
        "seq": seq,
        "class": sdd.TYPE_TO_CLASS[spec_type],
        "dir": str(target_dir),
        "notes": notes,
        "status": status,
    }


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
        print(tr("core.newspec.run.1", "[ERROR] Не задан владелец спеки. Укажите --owner <имя>."))
        return 1
    out = create_spec(args.type, args.slug, owner, not args.no_coord)
    if "error" in out:
        print(f"[ERROR] {out['error']}")
        return 1
    for n in out["notes"]:
        print(f"[info] {n}")
    print(
        tr(
            "core.newspec.run.2",
            "Создана спека: {display_dir}/  (класс: {value2}, seq: {value3})",
            display_dir=display_dir(out["dir"]),
            value2=out["class"],
            value3=out["seq"] or "—",
        )
    )
    if out.get("status") == "in-review":
        doc = (
            "spec.md"
            if args.type == "quick"
            else tr("core.newspec.run.3", "requirements.md (plan.md — draft до gate2)")
        )
        print(
            tr(
                "core.newspec.run.4",
                "Дальше: главный документ сразу in-review — заполните {doc}, закоммитьте и откройте MR к gate2 (push "
                "пустой ветки откажет pre-push).",
                doc=doc,
            )
        )
    elif args.type == "quick":
        print(tr("core.newspec.run.5", "Дальше: spec.md → gate2 → реализация."))
    else:
        print(
            tr(
                "core.newspec.run.6",
                "Дальше: requirements.md → gate2 → plan.md (resources:) → tasks.md → gate3 → sdd coord ready/claim → "
                "реализация.",
            )
        )
    return 0


def register(sub) -> None:
    p = sub.add_parser("new", help=tr("core.newspec.register.1", "новая спека <type>-<slug>"))
    p.add_argument("type", choices=sdd.SPEC_TYPES)
    p.add_argument("slug")
    p.add_argument("--owner", help=tr("core.newspec.register.2", "владелец спеки (по умолчанию — имя пользователя ОС)"))
    p.add_argument("--no-coord", action="store_true", help=tr("core.newspec.register.3", "не обращаться к координации"))
    p.set_defaults(func=run)
