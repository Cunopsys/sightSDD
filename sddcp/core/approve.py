"""`sdd approve <prd|gate1|<spec-id>> [gate2|gate3|gate4] --by <имя>` — фиксация гейта.

Запись в approvals/: кто, когда, sha256 одобренного содержимого. Статус файла →
approved (gate4 → done), индексы перегенерируются, граф пересобирается (best-effort),
событие `spec_status` публикуется в координацию (best-effort).
"""

from __future__ import annotations

import datetime
import re
import sys
from pathlib import Path

from ..i18n import Languages, languages, tr, using
from . import common as sdd


def rel(path: Path) -> str:
    return path.relative_to(sdd.ROOT).as_posix()


def project_rows(target: str) -> list[dict]:
    """Строки населения документов проекта для цели — один ответчик с `validate` (`common.project_documents`).

    Своего списка целей (`prd`, `gate1`, `registry`) у вызывающего нет: документ, пропущенный в такой копии,
    остался бы без гейта — цель `agents` отвечала бы «спека specs/agents не найдена»."""
    return [row for row in sdd.project_documents() if row["target"] == target]


def resolve_targets(target: str, gate: str | None):
    rows = project_rows(target)
    if rows:  # реестр и инструкции — свои гейты: цена правки одной строки ≠ пере-approve gate1
        return [row["path"] for row in rows], rows[0]["record"], rows[0]["gate"]
    spec_dir = sdd.SPECS_DIR / target
    if not spec_dir.is_dir():
        return {"error": tr("core.approve.resolve_targets.1", "спека specs/{target} не найдена", target=target)}
    if gate not in ORDERED_GATES:
        return {"error": tr("core.approve.resolve_targets.2", "для спеки укажите гейт: gate2, gate3 или gate4")}
    gates, shown = profile_gates(target)
    if gates is None:
        return {"error": shown}
    approval_file = sdd.APPROVALS_DIR / f"{target}.md"
    from . import validate

    # Записи — разобранные заголовки, а не подстрока: «## gate2» в тексте note или в `--by` записью не является.
    recorded = {record.get("gate") for record in validate.approval_records(approval_file)}
    plan = spec_dir / "plan.md"

    def passed(earlier: str):
        """Ранний гейт пройден, если его запись есть И совпадает с документом гейта — та же сверка, что у validate.
        Иначе следующий гейт перехешировал бы изменённый документ, и правку одобренного текста не увидел бы никто."""
        if earlier not in recorded:
            return False
        doc = plan if earlier == "gate3" else sdd.main_doc(spec_dir)
        key = rel(doc)
        if not doc.exists():
            if (
                earlier == "gate3" and gate == "gate4"
            ):  # отсутствие плана перед gate4 судит проверка плана («файла нет»)
                return True
            return tr(
                "core.approve.passed.1",
                "{gate} не ставится: документа гейта {earlier} нет ({key}) — сверять запись не с чем",
                gate=gate,
                earlier=earlier,
                key=key,
            )
        try:
            text = sdd.read_text(doc)
        except OSError:
            return None
        state = validate.record_state(approval_file, earlier, key, text)
        if state is None:
            return True
        if state == validate.RECORD_ABSENT:
            return tr(
                "core.approve.passed.2",
                "{gate} не ставится: последняя запись {earlier} в approvals/{name} не несёт хеша {key} — `{value5}`",
                gate=gate,
                earlier=earlier,
                name=approval_file.name,
                key=key,
                value5=validate.approve_command(approval_file, earlier),
            )
        return tr(
            "core.approve.passed.3",
            "{gate} не ставится: {value2}",
            gate=gate,
            value2=validate.drift_message(key, earlier, approval_file, validate.doc_owner(doc)),
        )

    problem = gate_order_problem(
        target,
        gate,
        gates,
        shown,
        passed=passed,
        plan_status=lambda: sdd.status_of(sdd.read_text(plan)) or "" if plan.exists() else "",
    )
    if problem:
        return {"error": problem}
    doc = plan if gate == "gate3" else sdd.main_doc(spec_dir)
    if gate == "gate3" and not doc.exists():
        return {"error": tr("core.approve.resolve_targets.3", "{rel}/plan.md не существует", rel=rel(spec_dir))}
    return [doc], approval_file, gate


# Гейты спеки, порядок которых судит код. `approval:*` из списка профиля сюда не входят: их запись другая.
ORDERED_GATES = ("gate2", "gate3", "gate4")

# Документы, чей статус СЛЕДУЕТ за документом гейта: у gate3 это `tasks.md`, он наследует статус `plan.md`
# (`validate.doc_status`). Перечень ОТДЕЛЬНЫЙ, а не расширение целей: цели — ещё и то, что гейт ПОДПИСЫВАЕТ (статус и
# sha256 в записи approvals), и `tasks.md` попал бы под запись гейта плана. Судит его та же проверка плейсхолдеров, что
# и цели: шаблонный `tasks.md` при одобренном плане — дерево, которое validate и pre-commit тут же отклоняют, поэтому
# отказ приходит ДО любой записи.
FOLLOWERS = {"gate3": ("tasks.md",)}


def followers_of(gate: str | None, targets: list[Path]) -> list[Path]:
    """Существующие документы, чей статус следует за целями гейта. Отсутствующий файл здесь не судится: его
    обязательность — вопрос `validate`, а не гейта."""
    names = FOLLOWERS.get(gate or "", ())
    return [t.parent / name for t in targets for name in names if (t.parent / name).exists()]


def profile_gates(spec_id: str, read=None) -> tuple[list[str] | None, str]:
    """Гейты спеки из списка `gates` профиля её класса, в порядке списка, и адрес профиля — `(список, адрес)`.

    Профиль — единственный источник порядка: у класса без профиля, у профиля без списка `gates` порядок спросить
    не у кого, и ответ — `(None, причина)`, а не молчаливое «можно». `read(путь от корня репозитория)` отдаёт текст
    профиля, `""` или None — файла нет; по умолчанию читается рабочее дерево, режим mr передаёт читателя ревизии
    базы. Сбой чтения читатель поднимает исключением: «не прочитано» — не то же, что «файла нет»."""
    info = sdd.parse_spec_id(spec_id)
    cls = (info or {}).get("class")
    if not cls:
        return None, tr(
            "core.approve.profile_gates.1",
            "у {spec_id} нет класса задач (тип спеки не распознан) — порядок гейтов спросить не у кого",
            spec_id=spec_id,
        )
    path = sdd.profile_path(cls)
    shown = sdd.rel_to_repo(path)
    text = read(shown) if read else (sdd.read_text(path) if path.exists() else None)
    if not text:
        return None, tr(
            "core.approve.profile_gates.2",
            "профиля класса {cls} нет ({shown}) — порядок гейтов спросить не у кого",
            cls=cls,
            shown=shown,
        )
    raw = (sdd.parse_front_matter(text) or {}).get("gates")
    if raw is None:
        return None, tr(
            "core.approve.profile_gates.3", "{shown}: в профиле нет списка gates — порядок гейтов не задан", shown=shown
        )
    return [g for g in sdd.list_tokens(raw) if g in ORDERED_GATES], shown


def gate_order_problem(spec_id: str, gate: str, gates: list[str], shown: str, passed, plan_status) -> str | None:
    """Причина не ставить `gate` спеке `spec_id` или None — ОДИН ответчик для `sdd approve` и `sdd gates check`.

    Гейт обязан стоять в списке `gates` класса (`shown` — адрес профиля), и каждый гейт списка перед ним обязан
    быть пройден. Где gate3 в списке есть, gate4 требует ещё `plan.md` в `approved`/`done`; где его нет (quick),
    статус плана не судится. Режимы отличаются только читателями: `passed(g)` — True/False, None, если документ
    гейта не прочитан, или текст отказа, если запись есть, но документ с ней разошёлся (такой ответ даёт только
    читатель approvals); `plan_status()` — статус `plan.md`, `""` без файла или None, если не прочитан.
    «Не прочитано» — отказ, а не «пройден»."""
    if gate not in gates:
        return tr(
            "core.approve.gate_order_problem.1",
            "{shown}: гейта {gate} нет в списке gates класса ({value3}) — гейт не ставится",
            shown=shown,
            gate=gate,
            value3=", ".join(gates) or tr("core.approve.gate_order_problem.empty", "пусто"),
        )
    for earlier in gates[: gates.index(gate)]:
        got = passed(earlier)
        if isinstance(got, str):
            return got
        if got is None:
            return tr(
                "core.approve.gate_order_problem.2",
                "у {spec_id} документ гейта {earlier} не прочитан — порядок гейтов не проверен",
                spec_id=spec_id,
                earlier=earlier,
            )
        if not got:
            return tr(
                "core.approve.gate_order_problem.3",
                "у {spec_id} нет записи {earlier} — спека не проходила ревью {earlier}, а {gate} стоит после него в "
                "списке gates класса ({shown})",
                spec_id=spec_id,
                earlier=earlier,
                gate=gate,
                shown=shown,
            )
    if gate == "gate4" and "gate3" in gates:
        status = plan_status()
        if status is None:
            return tr(
                "core.approve.gate_order_problem.4",
                "у {spec_id} статус plan.md не прочитан — порядок гейтов не проверен",
                spec_id=spec_id,
            )
        if status not in ("approved", "done"):
            return tr(
                "core.approve.gate_order_problem.5",
                "у {spec_id} plan.md не утверждён ({value2}) — gate4 класса с gate3 ставится только при плане "
                "approved/done",
                spec_id=spec_id,
                value2=status or tr("core.approve.gate_order_problem.missing", "файла нет"),
            )
    return None


def normalize_person(value: str) -> str:
    """Каноническая форма имени: без кавычек, `@`, хвоста ` #…` и `<email>` — `dev-a`, `Dev-A` и
    `dev-a <dev-a@local>` один человек: точное `==` в канале замечаний делало бы их тремя, и замечание
    одному было бы невидимо другому."""
    v = (value or "").strip()
    if " #" in v:
        v = v.split(" #", 1)[0].strip()
    if "<" in v and v.endswith(">"):
        v = v[: v.index("<")].strip()
    return v.strip("\"'").strip().lstrip("@").lower()


def same_person(a: str | None, b: str | None) -> bool:
    """Единственный ответчик на «это один и тот же человек?» для канала замечаний и владения веткой:
    сравнение через `normalize_person`, пустое имя никому не равно (адресность без адресата не проверить)."""
    na, nb = normalize_person(a or ""), normalize_person(b or "")
    return bool(na) and na == nb


def is_self_approval(by: str, owner: str) -> bool:
    """`--by` совпадает с owner документа (или `owner-<что-то>` — «делегированное» самоодобрение)."""
    b, o = normalize_person(by), normalize_person(owner)
    return bool(o) and (b == o or b.startswith(o + "-"))


def owner_of(doc) -> str:
    """owner документа prd/gate1/registry — тот же ответчик, что у спек (`common.doc_owner`): пустой и шаблонный — «нет»."""
    return sdd.doc_owner(doc) or ""


def owner_for(target: str, gate: str | None) -> str:
    """Владелец, с которым сравнивается --by: владелец гейтуемого документа через `common.doc_owner` — тот же ответ, что у
    gates и validate: gate3 → plan.md спеки, gate2/gate4 → главный документ;
    gate1 → architecture.md; prd → PRD; registry → документ реестра; agents → инструкции агенту.

    Население и порядок предпочтения берутся у общего ответчика (`common.project_documents`): для цели с
    несколькими документами спрашивается первый, у кого владелец есть. Фолбэк на владельца PRD есть
    ТОЛЬКО у `gate1` (архитектура, затем конституция, затем PRD); для остальных целей документ без
    владельца даёт пустой ответ, и расширять этот фолбэк на них значило бы менять защиту самоодобрения.
    Своего списка целей у этой функции нет: копия населения разошлась бы с общей, и документ, не
    попавший в копию, остался бы без владельца."""
    rows = project_rows(target)
    if rows:
        for row in rows:
            owner = owner_of(row["owner_doc"])
            if owner:
                return owner
        # Фолбэк на владельца PRD — ТОЛЬКО у `gate1`. Общий фолбэк для всех целей поменял бы защиту
        # самоодобрения: на безвладельческом документе реестра `owner_for('registry')` отвечает пустым, и
        # владелец PRD может поставить этот гейт, а с общим фолбэком не смог бы. Пустой ответ для документа
        # без владельца не оставляет дыры: гейтуемый документ без своего `owner:` называет
        # `check_gated_doc_owners`.
        return owner_of(sdd.PRD_CORE) if target == "gate1" else ""
    spec_dir = sdd.SPECS_DIR / target
    return sdd.doc_owner(sdd.plan_doc(spec_dir) if gate == "gate3" else sdd.main_doc(spec_dir)) or ""


EVIDENCE_SUITES = ("e2e", "ci-local")


def evidence_required(spec_id: str, src: sdd.DocSource | None = None) -> list[str]:
    """Suites из условий DONE `evidence:<suite>` и `passed:<путь>:<тест>` (требует unit):
    автор назвал условие — приёмка его читает, для любого класса. Пусто — прогон не требуется. Поле `evidence:` профиля
    — описание артефактов класса, и приёмку оно не решает: по нему свежесть требовалась бы только у dev, а условие
    называют спеки любого класса."""
    seen: list[str] = []
    needs_unit = False
    for item in sdd.parse_dod(sdd.SPECS_DIR / spec_id, src):
        cond = item.get("condition") or {}
        arg = (cond.get("arg") or "").strip()
        if cond.get("type") == "evidence" and arg and arg not in seen:
            seen.append(arg)
        if cond.get("type") == "passed":
            needs_unit = True
    if needs_unit and "unit" not in seen:
        seen.append("unit")
    return seen


MUTATIONS_SUITE = "mutations"
# `accepted-by <кто>: <причина>` в деталях строки evidence — принятие выжившей мутации;
# причина читается до закрывающей скобки деталей или до конца строки: хвост строки — дата прогона и штамп `@sha`,
# они в причину не попадают
ACCEPTED_BY_RE = re.compile(r"accepted-by\s+(?P<who>[^:)\n]+?)\s*:\s*(?P<why>[^)\n]+)", re.IGNORECASE)
TRAILING_DATE_RE = re.compile(r"\s*\d{4}-\d{2}-\d{2}\s*$")


def _mutation_numbers(result: str) -> tuple[int | None, int | None]:
    m = re.fullmatch(r"(\d+)/(\d+)", (result or "").strip())
    return (int(m.group(1)), int(m.group(2))) if m else (None, None)


def _accepted_by(detail: str) -> tuple[str, str]:
    """`<кто>` и `<причина>` из деталей строки; штамп `@sha` — последний токен, в причину он не попадает."""
    m = ACCEPTED_BY_RE.search(sdd.EVIDENCE_SHA_RE.sub("", detail or "").rstrip())
    if not m:
        return "", ""
    return m.group("who").strip(), TRAILING_DATE_RE.sub("", m.group("why")).strip(" .;,")


def _acceptance_clash(who: str, spec_dir: Path, src: sdd.DocSource, by: str | None, gater) -> str | None:
    """Принять свою выжившую мутацию нельзя: `<кто>` не владелец спеки и не тот, кто ставит гейт
    (в approvals — `--by`, в mr — автор гейт-коммита).

    Имена сверяются модульным `normalize_person`: он режет `<email>`, `@`, кавычки и хвост ` #…`,
    поэтому `alice` и `alice <alice@test>` — один человек. Локальный импорт `normalize_person` из `gates`
    эту нормализацию затенил бы, и независимость снималась бы одной лишь формой имени с почтой — и у
    `accepted-by` тоже: ответчик один. `gates.same_person` остаётся только для гейт-коммита — он сверяет
    Commit, а не строку."""
    from .gates import same_person

    w = normalize_person(who)
    owner = sdd.doc_owner(sdd.main_doc(spec_dir), src) or ""
    if w and owner and normalize_person(owner) == w:
        return tr("core.approve._acceptance_clash.1", "владельцем спеки '{owner}'", owner=owner)
    if w and by and normalize_person(by) == w:
        return tr("core.approve._acceptance_clash.2", "тем, кто ставит гейт ('{by}')", by=by)
    # `w`, а не `who`: `gates.same_person` нормализует строку своим `normalize_person`, а тот `<email>` не режет —
    # сырое `reviewer <reviewer@test>` против гейт-коммита от `reviewer` дало бы «не тот человек»:
    # same_person(сырое) = False, same_person(каноническое) = True.
    if gater is not None and same_person(w, gater):
        return tr(
            "core.approve._acceptance_clash.3", "автором гейт-коммита ({author_name})", author_name=gater.author_name
        )
    return None


def run_verdict(
    spec_dir: Path, suite: str, src: sdd.DocSource | None = None, by: str | None = None, gater=None
) -> str | None:
    """Вердикт по ПОСЛЕДНЕЙ строке `<suite> K/N` — None — претензий нет.

    Обобщение правила мутаций на ВСЕ прогоны: без сравнения чисел результат прогона был бы только строкой,
    и `e2e 0/5` со свежим `@sha` проходил бы gate4 и зеленил бы условие `evidence:e2e`. Свежесть отвечает
    только на «прогон видел последний код» (`validate.evidence_freshness`), а «прогон был зелёным» — здесь.

    Срабатывает от НАЛИЧИЯ строки, а не от пункта DONE: записал числа — отвечаешь за них. `K == N` — молча
    ок; `N == 0` или `K > N` — отказ всегда (числа не сходятся), `accepted-by` его не снимает: это не
    принятие результата, а испорченная запись; `K < N` требует `accepted-by <кто>: <причина>` от того, кто
    не владелец спеки и не гейтующий.

    ОДНА асимметрия между suites, и она намеренная: форма без чисел (`e2e OK`) у прогонов законна и вердиктом
    не трогается, а у `mutations` числа и есть предмет — там строка без `K/N` остаётся просьбой записать
    числа. Поэтому разбор общий, а две фразы — свои."""
    src = src or sdd.WORKTREE
    row = sdd.latest_evidence(spec_dir, (suite,), src)
    if not row:
        return None
    killed, total = _mutation_numbers(row.get("result", ""))
    mut = suite == MUTATIONS_SUITE
    if killed is None or total is None:
        if not mut:
            return None
        return tr(
            "core.approve.run_verdict.1",
            '{name}: строка mutations без чисел K/N — запишите `sdd task evidence {name_2} "mutations K/N (…)"`',
            name=spec_dir.name,
            name_2=spec_dir.name,
        )
    if total == 0 or killed > total:
        return (
            tr(
                "core.approve.run_verdict.2",
                "{name}: мутации {killed}/{total} — числа не сходятся",
                name=spec_dir.name,
                killed=killed,
                total=total,
            )
            if mut
            else tr(
                "core.approve.run_verdict.3",
                "{name}: прогон {suite} {killed}/{total} — числа не сходятся",
                name=spec_dir.name,
                suite=suite,
                killed=killed,
                total=total,
            )
        )
    if killed == total:
        return None
    who, why = _accepted_by(row.get("detail", ""))
    if not who or not why:
        return (
            tr(
                "core.approve.run_verdict.4",
                "{name}: мутаций убито {killed} из {total}; назовите выживших и причину — `accepted-by <кто>: <почему>` "
                "в строке evidence, или добейте",
                name=spec_dir.name,
                killed=killed,
                total=total,
            )
            if mut
            else tr(
                "core.approve.run_verdict.5",
                "{name}: прогон {suite} {killed}/{total} — прошли не все; назовите принятое и причину — "
                "`accepted-by <кто>: <почему>` в строке evidence, или добейте",
                name=spec_dir.name,
                suite=suite,
                killed=killed,
                total=total,
            )
        )
    clash = _acceptance_clash(who, spec_dir, src, by, gater)
    if clash:
        return (
            tr(
                "core.approve.run_verdict.6",
                "{name}: принять свою выжившую мутацию нельзя — accepted-by '{who}' совпадает с {clash}; принимает "
                "выживших третий (не автор и не гейтующий)",
                name=spec_dir.name,
                who=who,
                clash=clash,
            )
            if mut
            else tr(
                "core.approve.run_verdict.7",
                "{name}: принять свой красный прогон нельзя — accepted-by '{who}' совпадает с {clash}; принимает "
                "красный прогон третий (не автор и не гейтующий)",
                name=spec_dir.name,
                who=who,
                clash=clash,
            )
        )
    return None


def mutations_verdict(
    spec_dir: Path, src: sdd.DocSource | None = None, by: str | None = None, gater=None
) -> str | None:
    """Вердикт по ПОСЛЕДНЕЙ строке `mutations K/N`: None — претензий нет.

    Тонкий проход к `run_verdict`: правило мутаций ОБЩЕЕ для всех прогонов, и второй копии текста у него
    быть не должно — иначе два правила разойдутся на первой же правке. Имя своё: его зовут хук, `validate`
    и тесты."""
    return run_verdict(spec_dir, MUTATIONS_SUITE, src, by, gater)


def mutation_acceptance_note(row: dict | None) -> str:
    """Хвост для `sdd dod`: «, принято: <кто> — <причина>» у принятых выживших, иначе пусто."""
    if not row:
        return ""
    killed, total = _mutation_numbers(row.get("result", ""))
    if killed is None or total is None or killed >= total:
        return ""
    who, why = _accepted_by(row.get("detail", ""))
    return (
        tr("core.approve.mutation_acceptance_note.1", ", принято: {who} — {why}", who=who, why=why)
        if who and why
        else ""
    )


REVIEW_SUITE = "review"
UNKNOWN_REVIEWERS = ("", "unknown", "неизвестно")


def review_verdict(spec_dir: Path, src: sdd.DocSource | None = None, by: str | None = None, gater=None) -> str | None:
    """Вердикт по ПОСЛЕДНЕЙ строке `review`: None — претензий нет.

    В отличие от `mutations_verdict`, правило ждёт пункта DONE `evidence:review` — без него молчит
    (спека сама называет себя «правящей правила или состояние»). Зато при наличии строки ревьюер обязан
    быть третьим лицом: сверка — тот же `_acceptance_clash`, что у принятия выжившей мутации, потому что
    вопрос один и тот же — «не автор и не тот, кто ставит гейт». Второго ответчика не заводим.
    Свежесть («ревью видело последний код») остаётся за `validate.evidence_freshness`."""
    src = src or sdd.WORKTREE
    row = sdd.latest_evidence(spec_dir, (REVIEW_SUITE,), src)
    if not row:
        return None
    who = (row.get("who") or "").strip()
    # по канонической форме, а не по сырой строке: `@unknown` и `unknown <agent@local>` — тот же безымянный
    # ревьюер, и отказ нужен на любую из форм
    if normalize_person(who).lower() in UNKNOWN_REVIEWERS:
        return tr(
            "core.approve.review_verdict.1",
            "{name}: ревью без автора — неизвестный ревьюер независимым не считается; `sdd task evidence {name_2} "
            '"review ok (<чек-лист>, отчёт <путь>)" --who <ревьюер>`',
            name=spec_dir.name,
            name_2=spec_dir.name,
        )
    clash = _acceptance_clash(who, spec_dir, src, by, gater)
    if clash:
        return tr(
            "core.approve.review_verdict.2",
            "{name}: ревью не независимо — '{who}' совпадает с {clash}; чек-лист SDD/skills/independent-review.md "
            "проходит третий (не автор и не гейтующий)",
            name=spec_dir.name,
            who=who,
            clash=clash,
        )
    return None


def bypass_advice(kind: str) -> str:
    """Совет обхода отказа gate4 в ТЕКУЩЕМ режиме гейтов; `kind` — `no-dod` или `no-evidence`.

    В режиме approvals обход — флаг `sdd approve` с пометкой в журнале approvals. В режиме mr журнала approvals
    нет и `sdd approve` отказывает, поэтому обход там — трейлер гейт-коммита, и приёмка читает именно его.
    Совет чужого режима отправил бы человека туда, где обход не читается. Текст режима approvals не
    меняют вместе с режимом mr: его видят проекты, которые гейтов через MR не ведут."""
    if sdd.gates_mode() == "mr":
        return tr("core.approve.bypass_advice.1", "трейлер `Gate-Bypass: {kind}` в гейт-коммите", kind=kind)
    return tr("core.approve.bypass_advice.2", "--{kind} с пометкой в approvals", kind=kind)


def evidence_problem(spec_id: str, src: sdd.DocSource | None = None, by: str | None = None, gater=None) -> str | None:
    """None — gate4 можно ставить; иначе причина отказа.
    Спрашивает единственного ответчика `validate.evidence_freshness_problem` по suites из условий DONE: у приёмки
    проблема — любой вид, кроме `ok` (нет строки, строка без @sha, коммит не в истории ревизии, кодового коммита нет,
    прогон старше кода). Даты нет: сверка дня прогона с днём коммита приняла бы старый прогон того же дня.

    Сверх suites из DONE — вердикт по строке `mutations K/N`: он не ждёт пункта DONE,
    потому что числа в журнале уже сказаны. `by` (режим approvals) и `gater` (коммит гейта в mr) нужны, чтобы
    выжившую мутацию не принимал сам автор или тот, кто ставит гейт."""
    spec_dir = sdd.SPECS_DIR / spec_id
    src = src or sdd.WORKTREE
    if not src.exists(sdd.rel_to_repo(sdd.main_doc(spec_dir))):
        return None
    mut = mutations_verdict(spec_dir, src, by, gater)
    if mut:
        return tr(
            "core.approve.evidence_problem.1",
            "{mut} — GATE 4 (обход: {bypass_advice})",
            mut=mut,
            bypass_advice=bypass_advice("no-evidence"),
        )
    suites = evidence_required(spec_id, src)
    # Независимость ревью — только если спека сама назвала пункт `evidence:review` (без него правило молчит),
    # и до свежести: «ревью сделал автор» — отказ по существу, а не «прогон старше кода».
    if REVIEW_SUITE in suites:
        rev = review_verdict(spec_dir, src, by, gater)
        if rev:
            return tr(
                "core.approve.evidence_problem.2",
                "{rev} — GATE 4 (обход: {bypass_advice})",
                rev=rev,
                bypass_advice=bypass_advice("no-evidence"),
            )
    # Вердикт по ЧИСЛАМ — у всех прогонов, не только у мутаций.
    # Список suites — общий с разбором (`sdd.RUN_SUITES`), иначе новый suite читался бы и не судился.
    # Порядок детерминирован списком, а не словарём: отказ должен быть один и тот же на двух прогонах.
    for suite in sdd.RUN_SUITES:
        if suite == MUTATIONS_SUITE:
            continue  # спрошен выше: у него своя фраза
        bad = run_verdict(spec_dir, suite, src, by, gater)
        if bad:
            return tr(
                "core.approve.evidence_problem.3",
                "{bad} — GATE 4 (обход: {bypass_advice})",
                bad=bad,
                bypass_advice=bypass_advice("no-evidence"),
            )
    if not suites:
        return None
    from .validate import evidence_freshness_problem

    msg = evidence_freshness_problem(spec_dir, suites, src)
    return (
        tr(
            "core.approve.evidence_problem.4",
            "{msg} — GATE 4 требует свежий прогон (или {bypass_advice})",
            msg=msg,
            bypass_advice=bypass_advice("no-evidence"),
        )
        if msg
        else None
    )


def _shown(items: list[str], limit: int = 3) -> str:
    """Первые `limit` пунктов и счётчик остатка: отказ должен называть сами пункты, а не только их число."""
    return "; ".join(items[:limit]) + (
        tr("core.approve._shown.1", " и ещё {value1}", value1=len(items) - limit) if len(items) > limit else ""
    )


def dod_problem(spec_id: str, src: sdd.DocSource | None = None, memo: dict | None = None) -> str | None:
    """None — по DoD gate4 можно ставить; иначе причина отказа.

    Считаются все три вида проблем `validate.dod_problems`: `unchecked` (пункт не отмечен), `failed`
    (условие пункта не выполнено — в том числе у отмеченного: галочка не заменяет проверку) и `unknown`
    (тип условия вне закрытого набора). Чтение одного `unchecked` пропустило бы отмеченный пункт с
    невыполненным условием молча.

    Шов тот же, что у evidence: проверка идёт ДО записи гейта и до `journal_sync`, обход — явным флагом со
    следом. Иначе у ревьюера было бы два разных порядка для двух критериев приёмки. Класс без секции DONE
    (его DoD — класс-чеклист `specs/definition-of-done.md`) правилом не затронут — но «секции нет» и
    «секция есть, а пункты не разобраны» различаются (`empty_section`):
    второе — отказ, потому что чем хуже разобран документ, тем спокойнее был бы ответ."""
    from . import validate

    spec_dir = sdd.SPECS_DIR / spec_id
    src = src or sdd.WORKTREE
    if not src.exists(sdd.rel_to_repo(sdd.main_doc(spec_dir))):
        return None
    # `memo` — память ОДНОГО прогона `validate`, передаётся насквозь: условия
    # `evidence:` внутри пунктов DoD спрашивают ту же свежесть, что и приёмка. `None` здесь норма:
    # `sdd approve` и `sdd task` зовут эту же функцию без памяти прогона.
    problems = validate.dod_problems(spec_dir, src, memo)
    parts = []
    if problems["unchecked"]:
        parts.append(
            tr(
                "core.approve.dod_problem.1",
                "не отмечено — {len} ({value2})",
                len=len(problems["unchecked"]),
                value2=_shown(problems["unchecked"]),
            )
        )
    if problems["failed"]:  # отмеченный пункт с невыполненным условием: галочка не заменяет проверку
        parts.append(
            tr(
                "core.approve.dod_problem.2",
                "условие не выполнено — {len} ({value2})",
                len=len(problems["failed"]),
                value2=_shown(problems["failed"]),
            )
        )
    if problems["unknown"]:  # опечатка в `<!-- check: … -->` не должна выглядеть выполненным требованием
        parts.append(
            tr(
                "core.approve.dod_problem.3",
                "неизвестный тип условия — {len} ({value2})",
                len=len(problems["unknown"]),
                value2=_shown(problems["unknown"]),
            )
        )
    if problems["empty_section"]:  # заголовок есть, пунктов ноль: «правило есть, и я его не прочитал»
        parts.append(problems["empty_section"][0])
    if not parts:
        return None
    return tr(
        "core.approve.dod_problem.4",
        "{spec_id}: DoD не пройден — {value2}. GATE 4 принимает спеку по её собственным критериям: отметьте "
        "выполненные пункты в главном документе и добейтесь выполнения условий (`sdd dod {spec_id}`) — или "
        "{bypass_advice}",
        spec_id=spec_id,
        value2="; ".join(parts),
        bypass_advice=bypass_advice("no-dod"),
    )


def index_dod_problem(spec_id: str) -> str | None:
    """Повторить только файловые условия на том, что попадёт в коммит. Сам DONE остаётся с диска."""
    from . import hooks, validate

    spec_dir = sdd.SPECS_DIR / spec_id
    paths = validate.condition_targets(spec_dir)
    if not paths or not (sdd.REPO / ".git").exists():
        return None

    def failure(reason: str) -> str:
        return tr(
            "core.approve.failure.1",
            "{spec_id}: DoD не пройден в индексе Git ({value2}) — {reason}. Проверьте индекс проекта и добавьте "
            "нужные изменения через git add или {bypass_advice}",
            spec_id=spec_id,
            value2=_shown(sorted(paths)),
            reason=reason,
            bypass_advice=bypass_advice("no-dod"),
        )

    # Список staged отличает пустой файл от git add -N, включая индекс до первого коммита.
    top = hooks.top_answer()
    if isinstance(top, hooks.Refusal):
        return failure(str(top))
    if top != sdd.REPO.resolve():
        return failure(
            tr("core.approve.index_dod_problem.1", "запустите проверку из репозитория {REPO}", REPO=sdd.REPO)
        )
    staged = hooks.staged_answer()
    if isinstance(staged, hooks.Refusal):
        return failure(str(staged))
    items = sdd.parse_dod(spec_dir)
    try:
        with sdd.judging(sdd.load_index_tree(top, staged)) as tree:
            for path in paths:
                if tree.key(top / path) is None:
                    return failure(tr("core.approve.index_dod_problem.2", "путь вне дерева коммита: {path}", path=path))
            for item in items:
                cond = item["condition"]
                if cond and cond["type"] in ("file", "grep", "absent"):
                    ok, detail = validate.check_condition(cond, spec_dir)
                    if not ok:
                        return failure(f"{cond['type']}: {detail}")
    except sdd.IndexReadError as exc:
        return failure(str(exc))
    return None


def open_remarks_note(spec_id: str) -> tuple[str, str] | None:
    """Открытые замечания по спеке — предупреждение на GATE 4.

    Предупреждение, а не отказ: адресатом замечания может быть сам ревьюер, и блокировка дала бы автору
    рычаг останавливать приёмку собственной спеки. Возвращает `(уровень, текст)` либо None.

    Недоступная координация тоже даёт строку: «открытых замечаний нет» здесь означало бы «мы не смотрели»,
    а пустой ответ обязан объяснять себя. По той же причине названо окно истории, если часть событий
    вычищена `gc --days`."""
    try:
        from ..coord.service import CoordService

        state = CoordService.from_env().remarks(spec=spec_id)
    except Exception as exc:
        return (
            "warn",
            tr(
                "core.approve.open_remarks_note.1",
                "замечания по спеке не проверены: координация недоступна ({value1})",
                value1=sdd.redact_dsn(exc),
            ),
        )
    rows = [r for r in state.get("remarks", []) if r.get("state") == "open"]
    lost = state.get("orphan_resolves") or []
    horizon = (
        tr(
            "core.approve.open_remarks_note.2",
            "; часть событий вычищена gc — решения без текста: {value1}",
            value1=", ".join(lost[:3]),
        )
        if lost
        else ""
    )
    if not rows:
        return (
            ("warn", tr("core.approve.open_remarks_note.3", "открытых замечаний нет{horizon}", horizon=horizon))
            if lost
            else None
        )
    listed = ", ".join(f"{r['id']} ({r['doc']}{' ' + r['req'] if r.get('req') else ''} → {r['to']})" for r in rows[:5])
    more = tr("core.approve.open_remarks_note.4", " и ещё {value1}", value1=len(rows) - 5) if len(rows) > 5 else ""
    return (
        "warn",
        tr(
            "core.approve.open_remarks_note.5",
            "открытых замечаний: {len} — {listed}{more}{horizon}. Приёмка не блокируется, но их судьба должна быть "
            "решена: sdd remark resolve <id> --accepted|--rejected --why '…'",
            len=len(rows),
            listed=listed,
            more=more,
            horizon=horizon,
        ),
    )


def line_problem(value: str | None, flag: str, limit: int, bar: bool = False) -> str | None:
    """Одна строка данных для записи approvals: после `strip()` не пустая, не длиннее `limit`,
    без управляющих символов (U+0000–U+001F, U+007F) и, для `--by`, без «|».

    Перевод строки в значении подделал бы заголовок следующей записи (`## <gate> | <at> | <by>`), а «|» у `--by` —
    суффикс заголовка (` | self-approved`, ` | no-evidence`): `GATE_HEADER_RE` читает by как `[^|]+?`."""
    text = value.strip() if isinstance(value, str) else ""
    control = any(ord(ch) < 32 or ord(ch) == 127 for ch in (value if isinstance(value, str) else ""))
    try:  # одиночный суррогат (\ud800) не кодируется в utf-8: без этой
        text.encode("utf-8")  # проверки статус уже переписан, а запись падает на f.write и
    except UnicodeEncodeError:  # в approvals остаётся пустой файл
        control = True
    if text and len(text) <= limit and not control and not (bar and "|" in text):
        return None
    return tr(
        "core.approve.line_problem.1",
        "--{flag}: одна строка до {limit} символов без управляющих символов",
        flag=flag,
        limit=limit,
    ) + (
        tr(
            "core.approve.line_problem.2",
            " и «|»",
        )
        if bar
        else ""
    )


def run(args) -> int:
    sdd.setup_stdout()
    if sdd.gates_mode() == "mr":
        print(
            tr(
                "core.approve.run.1",
                "[ERROR] sdd.toml [gates].mode = mr: гейт — смерженный MR с аппрувом CODEOWNERS; статус approved/done "
                "ставит ревьюер в MR, записи approvals/ не ведутся. Для локальных записей переключите mode = approvals.",
            )
        )
        return 1
    # проверка значений — до любой записи: статус документа, journal.md, approvals/, индексы и событие не трогаются,
    # если значение не годится в строку записи
    note_text = getattr(args, "note", None)
    note_text = note_text if isinstance(note_text, str) else None  # флага нет (или вызов не из argparse) — нет и записи
    for value, flag, limit, bar in ((args.by, "by", 100, True), (note_text, "note", 300, False)):
        if value is None or not isinstance(value, str):
            continue  # --by argparse требует всегда; не строка — проверять нечего
        problem = line_problem(value, flag, limit, bar)
        if problem:
            print(f"[ERROR] {problem}")
            return 1
    if isinstance(args.by, str):  # в заголовок, строку обхода journal и сверку самоодобрения идёт
        args.by = args.by.strip()  # очищенное значение — « bob» и «bob» это один человек
    args.note = note_text.strip() if note_text else None
    resolved = resolve_targets(args.target, args.gate)
    if isinstance(resolved, dict):
        print(f"[ERROR] {resolved['error']}")
        return 1
    targets, approval_file, gate = resolved
    owner = owner_for(args.target, gate)
    if is_self_approval(args.by, owner) and not args.self:
        print(
            tr(
                "core.approve.run.2",
                "[ERROR] самоодобрение: --by '{by}' совпадает с owner '{owner}' документа. Гейт ставит другой "
                "человек/агент; соло-режим — явный флаг --self (запись помечается self-approved и не считается "
                "независимым ревью)",
                by=args.by,
                owner=owner,
            )
        )
        return 1
    following = followers_of(gate, targets)
    for t in targets + following:
        if not t.exists():
            print(tr("core.approve.run.3", "[ERROR] {rel} не существует", rel=rel(t)))
            return 1
        from . import validate

        text = sdd.read_text(t)
        if t in targets and sdd.front_matter_lines(text) is None:
            print(
                tr(
                    "core.approve.run.4",
                    "[ERROR] {rel}: для записи status требуется закрытый блок front matter (---)",
                    rel=rel(t),
                )
            )
            return 1
        ph = validate.unfilled_findings(text)
        ph += [s for s in sdd.slot_findings(t) if s not in ph]
        if ph:
            why = (
                (
                    tr(
                        "core.approve.run.5",
                        " — статус {name} следует за {name_2}, и {gate} сделал бы его approved с ними; заполните {name_2_2} "
                        "до {gate}",
                        name=t.name,
                        name_2=targets[0].name,
                        gate=gate,
                        name_2_2=t.name,
                    )
                )
                if t in following
                else ""
            )
            print(
                tr(
                    "core.approve.run.6",
                    "[ERROR] {rel}: незаполненные плейсхолдеры: {value2}{why}",
                    rel=rel(t),
                    value2=", ".join(sorted(set(ph))[:5]),
                    why=why,
                )
            )
            return 1
    dod = problem = None
    if gate == "gate4":  # evidence как данные: прогон должен быть записан и не старше последней правки кода
        # Причина обхода попадёт в журнал. При отказе текст нужен только участнику.
        current = languages()
        project = Languages(current.project, current.project)
        with using(project if args.no_evidence else current):
            problem = evidence_problem(
                args.target, by=args.by
            )  # приёмщик выжившей мутации — не тот, кто ставит гейт: здесь это --by
        if problem and not args.no_evidence:
            print(f"[ERROR] {problem}")
            return 1
        with using(project if args.no_dod else current):
            dod = dod_problem(args.target) or index_dod_problem(args.target)
        if dod and not args.no_dod:
            print(f"[ERROR] {dod}")
            return 1
    if gate == "gate4":  # замечания ревьюера: приёмка их не блокирует, но и не делает вид, что их нет
        remarks = open_remarks_note(args.target)
        if remarks:
            print(f"[{remarks[0]}] {args.target}: {remarks[1]}")
    if gate == "gate4":  # journal.md — производные данные: хвост коммитов спеки дописывается до фиксации гейта
        try:
            from .taskcmd import journal_sync

            js = journal_sync(args.target)
            if js.get("added"):
                print(f"journal: {js['file']} += {js['added']}")
        except Exception as exc:
            print(
                tr(
                    "core.approve.run.7",
                    "[warn] journal не синхронизирован ({exc}) — sdd task journal {target}",
                    exc=exc,
                    target=args.target,
                )
            )
    new_status = "done" if gate == "gate4" else "approved"
    for t in targets:
        if not sdd.set_front_matter_status(t, new_status):
            print(tr("core.approve.run.8", "[ERROR] не удалось обновить status в {rel}", rel=rel(t)))
            return 1
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    # Обход evidence клеймится по ФАКТУ проблемы — буквально как `dod_bypass` строкой ниже. Предикат
    # `evidence_required` (suites из DONE) ошибся бы в обе стороны следа: у спеки БЕЗ пункта `evidence:`
    # настоящая проблема (выжившая мутация: `evidence_problem` судит её сверх DONE) обходилась бы молча, без
    # следа в approvals и в журнале, а у спеки со свежим прогоном и без проблемы флаг ставил бы пометку о
    # том, чего не обходил.
    bypass = bool(gate == "gate4" and args.no_evidence and problem)
    # обход DoD клеймится по ФАКТУ проблемы, а не по наличию флага: `--no-dod` при полностью отмеченном
    # DoD ничего не обходит и следа не оставляет — то же правило, что у обхода evidence
    dod_bypass = bool(gate == "gate4" and args.no_dod and dod)
    header = (
        f"## {gate} | {stamp} | {args.by}"
        + (" | self-approved" if args.self else "")
        + (" | no-evidence" if bypass else "")
        + (" | no-dod" if dod_bypass else "")
    )
    for flag, reason in ((bypass, f"gate4 --no-evidence: {problem}"), (dod_bypass, f"gate4 --no-dod: {dod}")):
        if not flag:  # обход виден и в approvals, и в журнале спеки
            continue
        try:
            from .taskcmd import journal_append

            # Голова — одним сборщиком: `--by` с трубой не сдвинет поля в «| evidence |»
            journal_append(args.target, sdd.journal_record(args.by, "process", reason, stamp=stamp))
        except Exception as exc:
            print(tr("core.approve.run.9", "[warn] строка об обходе не записана в journal ({exc})", exc=exc))
    note_line = [f"note: {args.note}"] if getattr(args, "note", None) else []  # под заголовком: ключ события — по
    # Перенесённый штамп прогона виден в записи gate4: откуда и куда он переехал и что сказала сверка кода на штампе
    # (`taskcmd.evidence_transfers`). Разбор записей лишние строки пропускает — читатели approvals не меняются.
    moved: list[str] = []
    if gate == "gate4":
        from .taskcmd import evidence_transfers, transfer_line

        transfers = evidence_transfers(args.target)
        with using(project):
            moved = [f"transfer: {transfer_line(t)}" for t in transfers]
        for transfer in transfers:
            print(f"[info] {transfer_line(transfer)}")
    record = (
        [header]
        + note_line
        + moved  # заголовку
        + [f"sha256 {sdd.sha256_of(t)}  {rel(t)}" for t in targets]
        + [""]
    )
    sdd.APPROVALS_DIR.mkdir(exist_ok=True)
    with approval_file.open("a", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(record) + "\n")
    sdd.write_indexes()
    print(
        tr(
            "core.approve.run.10",
            "OK. {gate} зафиксирован ({by}{value3}, {stamp}):",
            gate=gate,
            by=args.by,
            value3=", self-approved" if args.self else "",
            stamp=stamp,
        )
    )
    if getattr(args, "note", None):
        print(f"note: {args.note}")
    for t in targets:
        print(f"  {new_status}: {rel(t)}")
    resync_graph()
    if args.target not in ("prd", "gate1", "registry"):
        emit_status(args.target, new_status, args.by, header)
    elif args.target == "registry":
        emit_status("resources", new_status, args.by, header)
    return 0


def resync_graph() -> None:
    contour = sdd.graph_contour()
    if contour is None:
        kind, reason = sdd.graph_refusal() or ("адрес", sdd.graph_unconfigured_reason())
        if kind == "метка":
            # Копия без включённой записи — штатное состояние: одна строка, без [warn] и без stderr. Строку выбирает
            # ВИД причины, а не её текст.
            print(tr("core.approve.resync_graph.3", "граф не пересобран: {reason}", reason=reason))
            return
        # «не настроен» — не «недоступна»: причина своя
        print(
            tr(
                "core.approve.resync_graph.4",
                "[warn] авто-ingest пропущен: граф не настроен ({reason}) — {value2}",
                reason=reason,
                value2=sdd.graph_hint(),
            )
        )
        return
    try:
        from ..graph.ingest import ingest

        rc = ingest(dry_run=False, quiet=True)
        if rc == 0:
            print(
                tr(
                    "core.approve.resync_graph.5",
                    "Граф знаний '{value1}' пересобран ({value2}:{value3}).",
                    value1=sdd.project_name(),
                    value2=contour[0],
                    value3=contour[1],
                )
            )
        else:
            # Причину знает `ingest` и печатает её строкой ВЫШЕ; здесь известен только `rc`, поэтому
            # причину НЕ называем: отказ достижим из нескольких мест `ingest` — нет корня SDD, HEAD не на
            # default-ветке, не задано имя проекта, — и не все они про FalkorDB. Совет `sdd graph ingest`
            # без `--graph` был бы ПЕТЛЁЙ: та же точка входа даёт тот же отказ.
            print(
                tr(
                    "core.approve.resync_graph.6",
                    "[warn] авто-ingest не удался (код {rc}); причина названа строкой выше. Общий граф пересобирается "
                    "только с default-ветки — повторите с неё, либо соберите свой: sdd graph ingest --graph <имя>",
                    rc=rc,
                )
            )
    except Exception as exc:
        print(
            tr(
                "core.approve.resync_graph.7",
                "[warn] авто-ingest не удался ({value1}) — пересоберите: sdd graph ingest",
                value1=sdd.redact_dsn(exc),
            )
        )


def status_idempotency_key(spec_id: str, header: str) -> str:
    """`spec_status:<commit12>:<spec>`: в approvals коммита у записи нет — берётся
    sha256 ПОЛНОЙ строки заголовка записи, как она записана (`## <gate> | <at> | <by>` плюс суффиксы
    ` | self-approved` / ` | no-evidence` / ` | no-dod`, если есть): у одной записи один ключ."""
    import hashlib

    return f"spec_status:{hashlib.sha256(header.encode('utf-8')).hexdigest()[:12]}:{spec_id}"


def emit_status(spec_id: str, status: str, by: str, header: str | None = None) -> None:
    # Нужна: без координации событие `spec_status` гейта не публикуется, а возврат здесь молчаливый.
    if not sdd.coord_dsn(warn=True):
        return
    sdd.announce_contour(
        tr("core.approve.emit_status.1", "событие spec_status"), stream=sys.stdout
    )  # видно, КУДА ушла запись гейта
    try:
        from ..coord.service import CoordService

        key = status_idempotency_key(spec_id, header) if header else None
        out = CoordService.from_env(holder=f"human/{by}").emit(
            "spec_status", f"spec:{spec_id}", {"status": status, "by": by, "source": "human"}, idempotency_key=key
        )
        if isinstance(out, dict) and out.get("completed_cleared") is not None:
            print(
                tr(
                    "core.approve.emit_status.2",
                    "completed spec:{spec_id}: {value2}",
                    spec_id=spec_id,
                    value2=tr("core.approve.emit_status.cleared", "снята")
                    if out["completed_cleared"]
                    else tr("core.approve.emit_status.kept", "не снята"),
                )
            )
    except Exception as exc:
        print(
            tr(
                "core.approve.emit_status.3",
                "[warn] событие spec_status не опубликовано ({value1})",
                value1=sdd.redact_dsn(exc),
            )
        )


def register(sub) -> None:
    p = sub.add_parser("approve", help=tr("core.approve.register.1", "зафиксировать гейт (запускает человек)"))
    p.add_argument("target", help="prd | gate1 | registry | <spec-id>")
    p.add_argument("gate", nargs="?", help=tr("core.approve.register.2", "gate2 | gate3 | gate4 (для спеки)"))
    p.add_argument(
        "--by", required=True, help=tr("core.approve.register.3", "кто одобряет; не owner документа (иначе --self)")
    )
    p.add_argument(
        "--self",
        action="store_true",
        help=tr("core.approve.register.4", "соло-режим: явное самоодобрение, помечается в approvals"),
    )
    p.add_argument(
        "--note",
        help=tr(
            "core.approve.register.5",
            "откуда пришло одобрение — строка note: <текст> под заголовком записи (одна строка до 300 символов; текст с "
            "дефисов в начале — через --note=--- …)",
        ),
    )
    p.add_argument(
        "--no-evidence",
        action="store_true",
        help=tr(
            "core.approve.register.6",
            "gate4 без записи о прогоне: помечается no-evidence в approvals и строкой в journal.md",
        ),
    )
    p.add_argument(
        "--no-dod",
        action="store_true",
        help=tr(
            "core.approve.register.7",
            "gate4 с неотмеченными пунктами DONE: помечается no-dod в approvals и строкой в journal.md",
        ),
    )
    p.set_defaults(func=run)
