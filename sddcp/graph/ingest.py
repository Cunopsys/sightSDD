"""`sdd graph ingest [--dry-run]` — SDD → граф знаний (FalkorDB). Полная пересборка,
детерминированный парсинг явного синтаксиса. Схема: docs/graph-schema.md.

Источник истины — файлы SDD; граф пересобирается с нуля (DROP + rebuild).

Битая ссылка рёбром не становится и **валит прогон** (код ≠ 0) — как `ruff` или `validate`: проверка, которая
печатает находки и возвращает 0, проверкой не является. `quiet`
скрывает сводку, но не причину отказа и не вердикт: иначе pre-commit отклонял бы коммит, не назвав ссылку.
Ссылка на требование, у которого нет узла (спека пишет требования прозой, а не таблицей), — граница разбора,
а не ошибка автора: она сообщается с источником и вердикт не держит.

`scope` — население коммита (`validate.Population`), только для dry-run: так судит pre-commit. Узлы собираются со
всего корпуса — есть ли цель ссылки, знает только весь корпус, — а вердикт держат битые ссылки, которые коммит мог
внести: написанные staged-документом и ведущие к узлу, который коммит мог отнять. Битая ссылка вне населения — дело
CI, как ошибка validate в объекте, которого коммит не трогает: pre-commit о ней молчит. Без `scope` судится весь граф.
"""

from __future__ import annotations

import datetime
import hashlib
import os
import posixpath
import re
import uuid
from pathlib import Path

from ..core import common as sdd
from ..i18n import tr

SCHEMA_VERSION = 1
EMPTY_FINGERPRINT = hashlib.sha256().hexdigest()
CORE_LABELS = {
    "KPI": "KPI",
    "PS": "Persona",
    "NG": "NonGoal",
    "AP": "Principle",
    "CON": "Constraint",
    "RISK": "Risk",
    "OQ": "OpenQuestion",
}
REQ_ROW_RE = sdd.REQ_ROW_RE  # общий вид строки требования, с AIQ: иначе строки AIQ узлами не становились бы
ADR_FILE_REF_RE = re.compile(r"\badr/([\w-]+)\.md\b")
# Форма id ADR. По ней НЕЛЬЗЯ решать, что это ссылка: в реестре платформы есть оборот «ADR-операции», который от
# id неотличим. Стем всегда сверяется со списком файлов `adr_files()` — id, которого разбор не создаёт, ребром
# не становится (как и ссылка на требование без узла).
ADR_ID_RE = re.compile(r"\bADR-([\w-]+)")
RESOURCE_REF_RE = re.compile(rf"\b(?:{'|'.join(sdd.RESOURCE_KINDS)}):[a-z0-9][a-z0-9-]*\b")
LESSON_HEAD_RE = re.compile(r"^## \[(\d{4}-\d{2}-\d{2})\]\s+(.+)$", re.M)
LESSON_ID_RE = re.compile(r"^L-\d{4}-\d{2}-\d{2}-[0-9a-f]{6}$")  # id урока, который строит `lessons()`


class Model:
    """Узлы и рёбра, собранные из файлов SDD (используется ingest и snapshot).

    `scope` — население коммита: вердикт держат только битые ссылки, которые коммит мог внести (`judged`), а ссылки
    на требования разбираются только у документов, чьи ссылки он мог сломать (`refers`). Узлы и прочие рёбра
    собираются со всего корпуса и под населением: они дёшевы, а без них не узнать, есть ли цель ссылки."""

    def __init__(self, root: Path, scope=None):
        self.root = root
        self.nodes: dict[str, tuple[str, dict]] = {}
        self.rels: list[tuple[str, str, str]] = []
        self.warnings: list[str] = []
        self.broken: list[str] = []  # ссылки на несуществующие узлы — вердикт проверки
        self.unresolved: list[str] = []  # несостоявшиеся ссылки на требования: сообщаются, но не валят
        self.xref_source: dict[tuple[str, str, str], str] = {}  # ребро → документ, который его написал
        # Все документы, написавшие ребро: под населением ребро судится, если его написал хоть один staged-документ,
        # а первый написавший может быть и не staged.
        self.sources: dict[tuple[str, str, str], set[str]] = {}
        self.xref_docs: list[str] = []  # документы, чьи ссылки на требования разобраны, — мера цены разбора
        self.spec_ref = sdd.spec_ref_regex()
        # Хвост ссылки СОБИРАЕТСЯ из общего ответчика, а не переписывает перечисление своей строкой: иначе
        # ссылка вида `<spec>#AIQ-NN` не разрешалась бы даже при корректной строке таблицы.
        self.xref = re.compile(self.spec_ref.pattern + sdd.REQ_REF_SUFFIX) if self.spec_ref else None
        self.staged: frozenset[str] | None = None  # ключи (`rel`) staged-путей любого статуса; None — судится всё
        self.reshaped: frozenset[str] = frozenset()  # имена спек, чьи узлы коммит мог изменить
        if scope is not None:
            from ..core.validate import staged_keys

            self.staged = frozenset(staged_keys(scope))
            gone = staged_keys(scope, deleted=True)
            # Узлы спеки строятся из её главного документа (спека и требования) и tasks.md (задачи), а исчезает спека
            # только удалением. Строка журнала или правка плана узлов не меняет: спека, у которой staged только они,
            # чужих ссылок сломать не может, и ссылки на неё судить не за что.
            self.reshaped = frozenset(
                posixpath.basename(s)
                for s in scope.specs
                if {self.rel(sdd.main_doc(root / s)), self.rel(root / s / "tasks.md")} & self.staged
                or any(k.startswith(f"{s}/") for k in gone)
            )

    # утилиты ---------------------------------------------------------------
    def rel(self, p: Path) -> str:
        return p.relative_to(self.root).as_posix()

    def link(self, edge: tuple[str, str, str], source: str) -> None:
        """Ребро и документ, который его написал."""
        self.rels.append(edge)
        self.sources.setdefault(edge, set()).add(source)

    def refers(self, src: str, prose: str) -> bool:
        """Разбирать ли ссылки документа на требования. Цель такой ссылки — всегда `<спека>#<ID>`, и ссылка
        документа вне коммита ломается, только если коммит изменил узлы её спеки, — тогда проза называет эту спеку.
        Проверка по прозе, а не по сырому тексту: вырезанный код может склеить имя спеки из двух кусков строки."""
        return self.staged is None or src in self.staged or any(name in prose for name in self.reshaped)

    def taken(self, node: str) -> bool:
        """Мог ли коммит отнять узел — или сделать ссылкой упоминание, которое ссылкой не было: staged документ, из
        которого узел строится. Владелец выводится так же, как узел строят парсеры ниже."""
        spec, sep, _ = node.partition("#")
        if sep:
            return spec in self.reshaped
        if sdd.CORE_ID_RE.match(node):
            return self.rel(sdd.PRD_CORE) in self.staged
        if node.startswith("ADR-"):
            return self.rel(sdd.ADR_DIR / f"{node[len('ADR-') :]}.md") in self.staged
        if sdd.is_resource_id(node):
            return self.rel(sdd.registry_doc()) in self.staged
        if LESSON_ID_RE.match(node):
            return self.rel(self.root / "memory" / "lessons.md") in self.staged
        if sdd.parse_spec_id(node):
            return node in self.reshaped
        return node in self.staged  # инициатива: её id — путь документа от корня

    def judged(self, edge: tuple[str, str, str], missing: list[str]) -> bool:
        """Держит ли битое ребро вердикт: без населения — всегда; под населением — если его написал staged-документ
        или коммит мог отнять узел, которого нет. Остальное коммит не вносит — это ошибка, уже лежащая в HEAD."""
        if self.staged is None:
            return True
        return bool(self.sources.get(edge, set()) & self.staged) or any(self.taken(node) for node in missing)

    def add(self, node_id: str, label: str, **props) -> None:
        if node_id in self.nodes:
            self.warnings.append(
                tr(
                    "graph.ingest.add.1",
                    "дубль ID '{node_id}' ({value2} и {label})",
                    node_id=node_id,
                    value2=self.nodes[node_id][0],
                    label=label,
                )
            )
        props = {k: v for k, v in props.items() if v not in (None, "")}
        props["id"] = node_id
        self.nodes[node_id] = (label, props)

    @staticmethod
    def cells(line: str) -> list[str] | None:
        """Ячейки строки таблицы — тем же разборщиком, что у реестра и ядра (`common.table_cells`, `\\|` внутри ячейки
        не делит её); строки с незаполненным шаблоном и короче двух ячеек — не строки."""
        c = sdd.table_cells(line)
        if c is None or sdd.is_unfilled(line.strip()):
            return None
        return c if len(c) >= 2 else None

    @staticmethod
    def h1(text: str) -> str:
        return next((ln[2:].strip() for ln in text.split("\n") if ln.startswith("# ")), "")

    # парсеры ---------------------------------------------------------------
    def core(self) -> None:
        if not sdd.exists(sdd.PRD_CORE):
            self.warnings.append(tr("graph.ingest.core.1", "prd/core.md не найден — узлы ядра не созданы"))
            return
        src = self.rel(sdd.PRD_CORE)
        # Строки — через общий `table_rows`: строка с числом ячеек ≠ шапке узлом
        # не становится — её ячейки нельзя читать по позиции, — а попадает в предупреждения с файлом, строкой
        # и обоими числами; иначе сдвинутая ячейка молча становилась бы текстом узла.
        rows, _ = sdd.table_rows(sdd.read_text(sdd.PRD_CORE), src)
        # Статус узла — ответ того же читателя, что у `validate` (`read_core_status`): второго разбора статуса
        # в графе нет, поэтому граф и `validate` не могут ответить про один ID по-разному. Его же отказы
        # (число ячеек ≠ шапке, слово вне словаря) — предупреждения графа.
        statuses, problems = sdd.read_core_status()
        for p in problems:
            shown = p._replace(path=src)  # адрес — в системе путей графа, как у узлов (`source`)
            self.warnings.append(
                tr(
                    "graph.ingest.core.2",
                    "{shown} — узел графа не создан",
                    shown=shown,
                )
                if isinstance(p, sdd.TableProblem)
                else str(shown)
            )
        for row in rows:
            c = row["cells"]
            if len(c) < 2 or sdd.is_unfilled(row["raw"]) or not sdd.CORE_ID_RE.match(c[0]):
                continue
            self.add(c[0], CORE_LABELS[c[0].split("-")[0]], text=c[1], status=statuses.get(c[0], ""), source=src)

    def initiatives(self) -> None:
        d = self.root / "prd" / "initiatives"
        for p in sorted(sdd.glob(d, "*.md")) if sdd.exists(d) else []:
            if "TEMPLATE" in p.name:
                continue
            fm = sdd.file_front_matter(p) or {}
            self.add(
                self.rel(p),
                "Initiative",
                title=self.h1(sdd.norm(sdd.read_text(p))),
                status=fm.get("status", ""),
                source=self.rel(p),
            )

    def resources(self) -> None:
        doc = sdd.registry_doc()
        src = self.rel(doc) if sdd.exists(doc) else ""
        for rid, info in sdd.resource_registry().items():
            self.add(
                rid,
                "Resource",
                kind=info["kind"],
                name=info["name"],
                responsibility=info["responsibility"],
                owner=info["owner"],
                status=info["status"],
                source=src,
            )
            for dep in info["depends_on"]:
                self.link((rid, "DEPENDS_ON", dep), src)
        # CONCERNS и из строк реестра: ADR, названный в строке ресурса, касается этого ресурса. Иначе рёбра
        # строились бы только по тексту самих ADR, и ADR без явных id ресурсов оставались бы без связей.
        if not sdd.exists(doc):
            return
        stems = {p.stem for p in sdd.adr_files()}
        for line in sdd.prose_of(sdd.norm(sdd.read_text(doc))).split("\n"):
            c = self.cells(line)
            if not c or not sdd.is_resource_id(c[0]):
                continue
            named = [m.group(1) for m in ADR_ID_RE.finditer(line)] + [
                m.group(1) for m in ADR_FILE_REF_RE.finditer(line)
            ]
            for stem in named:
                if stem in stems:
                    self.link((f"ADR-{stem}", "CONCERNS", c[0]), src)

    def specs(self) -> None:
        for d in sdd.spec_dirs():
            info = sdd.parse_spec_id(d.name)
            if not info:
                self.warnings.append(
                    tr("graph.ingest.specs.1", "specs/{name}: имя не по схеме — пропущена", name=d.name)
                )
                continue
            main = sdd.main_doc(d)
            fm = sdd.file_front_matter(main) or {}
            plan_fm = sdd.file_front_matter(sdd.plan_doc(d)) or {}
            text = sdd.norm(sdd.read_text(main)) if sdd.exists(main) else ""
            self.add(
                d.name,
                "Spec",
                type=info["type"],
                **{"class": info["class"]},
                status=fm.get("status", ""),
                plan_status=plan_fm.get("status", ""),
                owner=fm.get("owner", ""),
                uid=fm.get("uid", ""),
                seq=fm.get("seq", ""),
                created=fm.get("created", ""),
                title=self.h1(text),
                source=self.rel(main),
            )
            psrc = self.rel(sdd.plan_doc(d))
            for token in sdd.list_tokens(fm.get("origin")):
                if token.startswith("incident:") and token not in self.nodes:
                    self.add(token, "Incident", source=self.rel(main))
                self.link((d.name, "ORIGINATES_FROM", token), self.rel(main))
            for token in sdd.spec_resources(d):
                self.link((d.name, "USES", token), psrc)
            for doc in sorted(sdd.glob(d, "*.md")):
                src = self.rel(doc)
                # Требования — только строки главного документа, его разбор нужен при любом населении. Прочий
                # документ вне коммита, когда коммит не меняет узлов ни одной спеки, дать судимое ребро не может:
                # его незачем и читать.
                if doc != main and self.staged is not None and src not in self.staged and not self.reshaped:
                    continue
                text_doc = sdd.norm(sdd.read_text(doc))
                if doc == main:
                    for line in text_doc.split("\n"):
                        c = self.cells(line)
                        if c and REQ_ROW_RE.match(c[0]):
                            req_id = f"{d.name}#{c[0]}"
                            prio = next((x for x in c[2:] if re.fullmatch(r"P\d", x)), "")
                            self.add(
                                req_id,
                                "Requirement",
                                local_id=c[0],
                                kind=c[0].split("-")[0],
                                text=c[1],
                                priority=prio,
                                source=src,
                            )
                            self.link((d.name, "CONTAINS", req_id), src)
                if not self.xref:
                    continue
                # Ссылки — по прозе без кода: упоминание в примере не ссылка. Ответчик на «что здесь код» один
                # на весь процесс (common.prose_of); узлы и их свойства читаются по сырому тексту. Комментарий
                # `<!-- … -->` тоже не текст документа: ссылка из него ребром не становится.
                prose = sdd.prose_of(text_doc)
                if not self.refers(src, prose):
                    continue
                self.xref_docs.append(src)
                for line in prose.split("\n"):
                    c = self.cells(line)
                    holder = f"{d.name}#{c[0]}" if c and REQ_ROW_RE.match(c[0]) and doc == main else d.name
                    for x in self.xref.finditer(line):
                        if x.group(1) != d.name:
                            edge = (holder, "REFERENCES", f"{x.group(1)}#{x.group(2)}")
                            self.link(edge, src)
                            self.xref_source.setdefault(edge, src)
            if info["type"] == "quick":
                continue
            tsrc = self.rel(d / "tasks.md") if sdd.exists(d / "tasks.md") else ""
            spec_res = sdd.spec_resources(d)
            for t in sdd.parse_tasks(d):
                tid = f"{d.name}#{t['id']}"
                self.add(
                    tid,
                    "Task",
                    local_id=t["id"],
                    priority=t["priority"],
                    text=t["text"],
                    state_hint="done" if t["done"] else "open",
                    parallel=t["parallel"],
                    source=tsrc,
                )
                self.link((d.name, "HAS_TASK", tid), tsrc)
                for dep in t["deps"]:
                    self.link((tid, "DEPENDS_ON", f"{d.name}#{dep}"), tsrc)
                # ресурс задачи без своих `resources:` берётся из плана — его и пишет план
                for r in t["resources"] or spec_res:
                    self.link((tid, "USES", r), tsrc if t["resources"] else psrc)
                for r in t["reqs"]:
                    self.link((tid, "SATISFIES", f"{d.name}#{r}"), tsrc)

    def adrs(self) -> None:
        # Файлы каталога adr/, которые ADR не являются: INDEX.md и TEMPLATE.md исключает `adr_files()`,
        # а `ADR_FILE_REF_RE` матчит их упоминания в прозе — узла ADR-INDEX не существует
        # и не должно, поэтому ребро не строится. Ссылка на ОТСУТСТВУЮЩИЙ файл ребром остаётся и остаётся
        # битой: это ошибка автора, а не граница списка.
        not_adr = (
            {p.stem for p in sdd.glob(sdd.ADR_DIR, "*.md")} - {p.stem for p in sdd.adr_files()}
            if sdd.exists(sdd.ADR_DIR)
            else set()
        )
        for p in sdd.adr_files():
            text = sdd.norm(sdd.read_text(p))
            prose = sdd.prose_of(text)
            adr_id = sdd.adr_id_of(p)
            src = self.rel(p)
            title = re.sub(r"^ADR-[\w-]+:\s*", "", self.h1(text))
            sm = re.search(r"\*\*Status:\*\*\s*([A-Za-z]+)", text)
            dm = re.search(r"\*\*Date:\*\*\s*([0-9]{4}-[0-9]{2}-[0-9]{2})", text)
            ys = re.search(r"## Y-Statement\s*\n((?:\s*>.*\n)+)", text)
            decision = " ".join(ln.strip().lstrip("> ").strip() for ln in ys.group(1).strip().split("\n")) if ys else ""
            self.add(
                adr_id,
                "ADR",
                title=title,
                status=(sm.group(1).lower() if sm else ""),
                date=(dm.group(1) if dm else ""),
                decision=decision,
                source=src,
            )
            sup = re.search(r"\*\*Supersedes:\*\*\s*([^·\n]*)", prose)
            if sup:
                for ref in ADR_FILE_REF_RE.finditer(sup.group(1)):
                    if ref.group(1) not in not_adr:
                        self.link((adr_id, "SUPERSEDES", f"ADR-{ref.group(1)}"), src)
            if self.spec_ref:
                for ref in self.spec_ref.finditer(prose):
                    self.link((adr_id, "RELATES_TO", ref.group(1)), src)
            for ref in RESOURCE_REF_RE.finditer(prose):
                self.link((adr_id, "CONCERNS", ref.group(0)), src)
        for d in sdd.spec_dirs():
            plan = d / "plan.md"
            if sdd.exists(plan):
                for ref in ADR_FILE_REF_RE.finditer(sdd.prose_of(sdd.norm(sdd.read_text(plan)))):
                    if ref.group(1) not in not_adr:
                        self.link((f"ADR-{ref.group(1)}", "RELATES_TO", d.name), self.rel(plan))

    def lessons(self) -> None:
        path = self.root / "memory" / "lessons.md"
        if not sdd.exists(path):
            return
        text = sdd.norm(sdd.read_text(path))
        heads = list(LESSON_HEAD_RE.finditer(text))
        for i, m in enumerate(heads):
            date, title = m.group(1), m.group(2).strip()
            body = text[m.end() : heads[i + 1].start() if i + 1 < len(heads) else len(text)].strip()
            lid = f"L-{date}-{hashlib.sha1(title.encode('utf-8')).hexdigest()[:6]}"
            km = re.search(r"\*\*(?:Тип|Type):\*\*\s*(\w+)", body)
            kw = re.search(r"\*\*(?:Ключевые слова|Keywords):\*\*\s*(.+)", body)
            self.add(
                lid,
                "Lesson",
                date=date,
                title=title,
                kind=(km.group(1) if km else ""),
                keywords=(kw.group(1).strip() if kw else ""),
                text=body,
                source=self.rel(path),
            )
            prose = sdd.prose_of(body)  # пример в блоке кода и ссылка в HTML-комментарии — не ссылки
            if self.spec_ref:
                for ref in self.spec_ref.finditer(prose):
                    self.link((lid, "RELATES_TO", ref.group(1)), self.rel(path))
            for ref in RESOURCE_REF_RE.finditer(prose):
                self.link((lid, "RELATES_TO", ref.group(0)), self.rel(path))

    def has_requirements(self, req_id: str) -> bool:
        """Есть ли у спеки-цели хоть одно табличное требование (узел `Requirement`).

        Отвечает на вопрос «спека пишет требования таблицей или прозой»: `<spec>#REQ-NN` → смотрим, построил ли
        разбор для `<spec>` хоть один Requirement. Если да — ссылка на отсутствующий номер это опечатка автора,
        а не граница разбора."""
        spec = req_id.split("#", 1)[0]
        prefix = f"{spec}#"
        return any(nid.startswith(prefix) and label == "Requirement" for nid, (label, _) in self.nodes.items())

    def build(self) -> list[tuple[str, str, str]]:
        for step in (self.core, self.initiatives, self.resources, self.specs, self.adrs, self.lessons):
            step()
        good, seen = [], set()
        for edge in self.rels:
            if edge in seen:
                continue
            seen.add(edge)
            src, rel, dst = edge
            missing = [x for x in (src, dst) if x not in self.nodes]
            if not missing:
                good.append(edge)
                continue
            if not self.judged(edge, missing):
                # Ошибка, которую коммит не вносит, — дело CI; pre-commit о ней молчит, как validate о нетронутом объекте.
                continue
            source = self.xref_source.get(edge)
            if source and missing == [dst] and not self.has_requirements(dst):
                # Требования спеки-цели записаны прозой, а не таблицей `REQ_ROW_RE`: узла нет и ребра не будет.
                # Это граница разбора, а не ошибка автора, — сообщаем с источником, но вердикт не валим: иначе
                # каждый новый текст, цитирующий такую спеку, красит main, и счёт растёт от одного упоминания.
                #
                # Граница именно по «у спеки-цели нет НИ ОДНОГО табличного требования», а не по «нет этого узла»:
                # иначе опечатка в НОМЕРЕ у табличной спеки (`#REQ-NN` с номером, которого у неё нет) проходила бы
                # молча с кодом 0.
                self.unresolved.append(
                    tr(
                        "graph.ingest.build.1",
                        "ссылка на несуществующее требование {dst} — источник: {source}",
                        dst=dst,
                        source=source,
                    )
                )
                continue
            self.broken.append(
                tr(
                    "graph.ingest.build.2",
                    "битая ссылка: ({src})-[:{rel}]->({dst}) — нет узла: {value4}",
                    src=src,
                    rel=rel,
                    dst=dst,
                    value4=", ".join(missing),
                )
            )
            self.warnings.append(self.broken[-1])
        return good


def summary(model: Model, resolved) -> str:
    by_label: dict[str, int] = {}
    for label, _ in model.nodes.values():
        by_label[label] = by_label.get(label, 0) + 1
    by_rel: dict[str, int] = {}
    for _, rel, _ in resolved:
        by_rel[rel] = by_rel.get(rel, 0) + 1
    lines = [
        tr("graph.ingest.summary.1", "SDD-корень: {root}", root=model.root),
        tr("graph.ingest.summary.2", "Узлы: {len}  ", len=len(model.nodes))
        + " ".join(f"{k}={v}" for k, v in sorted(by_label.items())),
        tr("graph.ingest.summary.3", "Рёбра: {len}  ", len=len(resolved))
        + " ".join(f"{k}={v}" for k, v in sorted(by_rel.items())),
    ]
    lines += [f"[warn] {w}" for w in model.warnings]
    lines += [f"[warn] {w}" for w in model.unresolved]  # сообщаются наравне, но вердикт держат только битые ссылки
    return "\n".join(lines)


# Свойства прежней сборки, которые ПЕРЕЖИВАЮТ заливку. `fingerprint` сюда НЕ входит намеренно, и это
# не экономия: `freshness()` в mcp.py и `graph_status` считают `stale` сравнением отпечатка
# дерева с `Meta.fingerprint`. Перенос старого отпечатка на флаговый узел заставил бы прочие тулы
# отвечать `stale: false` по НЕДОСТРОЕННОМУ графу — в том числе после падения посреди заливки, когда
# граф пуст, а ответ уверенный. Без отпечатка `stale` выходит true ПО ПОСТРОЕНИЮ: сравнивать не с чем,
# значит «граф старше файлов», и это верный ответ для графа, который ещё строится.
_KEEP_WHILE_BUILDING = ("ingested_at", "schema_version", "root")


def _meta_props(db, name: str) -> dict:
    """Свойства свежести прежнего `Meta`, ПЕРЕЖИВАЮЩИЕ заливку: читатель видит последнюю известную
    отметку времени, но не отпечаток. Недоступность графа и отсутствие узла одинаково дают {}."""
    fields = ", ".join("m." + f for f in _KEEP_WHILE_BUILDING)
    try:
        rows = db.select_graph(name).query(f"MATCH (m:Meta {{id: '_meta'}}) RETURN {fields}").result_set
    except Exception:
        return {}
    if not rows:
        return {}
    got = dict(zip(_KEEP_WHILE_BUILDING, rows[0], strict=False))
    return {k: v for k, v in got.items() if v is not None}


def write_graph(
    model: Model,
    resolved,
    host: str,
    port: int,
    name: str,
    password: str | None = None,
    *,
    verified_fingerprint: str | None = None,
) -> None:
    """Пересборка: строим `<name>__build`, затем GRAPH.COPY поверх (миллисекундное окно вместо секунд);
    без GRAPH.COPY — delete → rebuild с флагом Meta.building на время сборки."""
    from falkordb import FalkorDB

    db = FalkorDB(host=host, port=port, password=password)
    db.connection.ping()
    # Имя строящегося графа УНИКАЛЬНО для процесса: общий `<name>__build` при двух писателях означал бы,
    # что один сносит незаконченную сборку другого. Правила разводят писателей, но имя — вторая линия:
    # она держит и случай, когда правила разойдутся.
    build = f"{name}__build_{os.getpid()}"
    # Свежесть ПРЕДЫДУЩЕЙ сборки снимается до любых удалений: медленный путь ниже начинается уже ПОСЛЕ того,
    # как быстрый успел снести целевой граф (внутри try), и там читать было бы нечего. Нужна она
    # только медленному пути; цена на быстром — один запрос.
    keep = _meta_props(db, name)
    try:
        db.select_graph(build).delete()
    except Exception:
        pass
    _fill_graph(db.select_graph(build), model, resolved, verified_fingerprint)
    try:
        try:
            db.select_graph(name).delete()
        except Exception:
            pass
        db.connection.execute_command("GRAPH.COPY", build, name)
        db.select_graph(build).delete()
    except Exception:  # старый FalkorDB без GRAPH.COPY: обычная пересборка с флагом building
        try:
            db.select_graph(build).delete()
        except Exception:
            pass
        g = db.select_graph(name)
        try:
            g.delete()
        except Exception:
            pass
        g = db.select_graph(name)
        # Флаг живёт ВСЁ время заливки: `CREATE` с немедленным `DELETE` оставлял бы граф вообще без
        # `Meta`, и `graph_status` отвечал бы «граф пуст» — ответ про несуществующий граф вместо строящегося.
        flag = dict(keep)
        flag.update({"id": "_meta", "building": True})
        g.query("MERGE (m:Meta {id: '_meta'}) SET m = $props", {"props": flag})
        _fill_graph(g, model, resolved, verified_fingerprint)


def _fill_graph(g, model: Model, resolved, verified_fingerprint: str | None) -> None:
    by_label: dict[str, list[dict]] = {}
    for label, props in model.nodes.values():
        by_label.setdefault(label, []).append(props)
    for label, rows in by_label.items():
        g.query(f"UNWIND $rows AS r CREATE (n:{label}) SET n = r", {"rows": rows})
        try:
            g.query(f"CREATE INDEX FOR (n:{label}) ON (n.id)")
        except Exception:
            pass
    by_rel: dict[tuple[str, str, str], list[dict]] = {}
    for src, rel, dst in resolved:  # группировка по меткам: MATCH с метками использует индекс id
        key = (model.nodes[src][0], rel, model.nodes[dst][0])
        by_rel.setdefault(key, []).append({"src": src, "dst": dst})
    for (ls, rel, ld), rows in by_rel.items():
        g.query(
            f"UNWIND $rows AS r MATCH (a:{ls} {{id: r.src}}), (b:{ld} {{id: r.dst}}) CREATE (a)-[:{rel}]->(b)",
            {"rows": rows},
        )
    # MERGE, а не CREATE: на медленном пути узел `Meta` уже существует с `building: True` всё время
    # заливки, и CREATE завёл бы ВТОРОЙ — читатели получали бы который придётся. На быстром пути
    # (`<name>__build`) узла ещё нет, и MERGE его создаёт.
    g.query(
        "MERGE (m:Meta {id: '_meta'}) SET m = $props",
        {
            "props": {
                "id": "_meta",
                "schema_version": SCHEMA_VERSION,
                "building": False,
                "ingested_at": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
                "root": str(model.root),
                "fingerprint": verified_fingerprint or sdd.fingerprint(model.root),
                # Прямой вызов без сверки совместим со старым графом, но не подтверждает покрытие.
                **(
                    {"build_id": uuid.uuid4().hex}
                    if verified_fingerprint and verified_fingerprint != EMPTY_FINGERPRINT
                    else {}
                ),
            }
        },
    )


def _branch_write_refusal(name: str | None) -> str | None:
    """Причина, по которой писать в ОБЩИЙ граф нельзя, либо None.

    Явное имя (`--graph`) — свой граф: ветка ему безразлична. Ветка берётся из переменных CI, иначе у git.
    Когда ответить нечем — разрешаем: в образе джобы `graph-sync` git не установлен (`.with-git` она не
    расширяет), и отказ «на всякий случай» убил бы ту самую пересборку, ради которой джоба существует;
    её правило и так пускает только default-ветку.
    """
    if name:
        return None
    branch, default = os.environ.get("CI_COMMIT_BRANCH"), os.environ.get("CI_DEFAULT_BRANCH")
    if branch and default:
        return (
            None
            if branch == default
            else tr(
                "graph.ingest._branch_write_refusal.1",
                "ветка '{branch}' — не default ('{default}')",
                branch=branch,
                default=default,
            )
        )
    try:
        from ..core import hooks

        if hooks.on_default_branch():
            return None
        return tr(
            "graph.ingest._branch_write_refusal.2",
            "HEAD не на default-ветке ('{value1}')",
            value1=hooks.default_branch(),
        )
    except Exception:
        return None


def _no_project_name_refusal(name: str | None) -> str | None:
    """Причина отказа писать в общий граф без заданного имени проекта, либо None.

    Молчаливое умолчание `project_name()` записало бы граф под именем по умолчанию (`sdd`) — например, при сборке
    из временного клона без `sdd.toml`, — и он лежал бы мусором рядом с рабочими графами. Явное `--graph <имя>` —
    свой граф, ему имя проекта не нужно."""
    if name or sdd.configured_project_name():
        return None
    return tr(
        "graph.ingest._no_project_name_refusal.1",
        "имя проекта не задано (`SDD_PROJECT` или `[project] name` в sdd.toml) — запись в общий граф отказана, иначе "
        "он соберётся под именем по умолчанию и станет мусором рядом с рабочими; свой граф: sdd graph ingest --graph "
        "<имя>",
    )


def ingest(
    dry_run: bool = False,
    quiet: bool = False,
    host: str | None = None,
    port: int | None = None,
    name: str | None = None,
    scope=None,
) -> int:
    """`scope` — население коммита (`validate.Population`): судятся только битые ссылки, которые он мог внести.
    Только с `dry_run`: граф, собранный под населением, — не весь граф, и записать его значило бы потерять рёбра."""
    if scope is not None and not dry_run:
        raise ValueError(
            tr(
                "graph.ingest.ingest.1",
                "ingest: scope (население коммита) допустим только с dry_run — граф из части рёбер не пишется",
            )
        )
    root = sdd.ROOT
    if not sdd.exists(root / "AGENTS.md"):
        print(tr("graph.ingest.ingest.2", "SDD-корень не найден (SDD_ROOT)."))
        return 1
    fingerprint = None if dry_run else sdd.fingerprint(root)
    model = Model(root, scope)
    resolved = model.build()
    if not quiet:
        print(summary(model, resolved))
    if model.broken:
        # Печатается и под quiet: по этому коду pre-commit (hooks.py) отклоняет коммит, а самой ссылки не знает —
        # отказ без причины заставлял бы запускать проверку второй раз, чтобы узнать, что именно сломано.
        print(
            tr(
                "graph.ingest.ingest.3",
                "[ERROR] битых ссылок: {len}; первая — {value2}",
                len=len(model.broken),
                value2=model.broken[0],
            )
        )
        return 1
    if dry_run:
        return 0
    # `--host` — разрешение одной команды: адрес со стороны чтения, метка не спрашивается. Без него — сторона
    # записи, и вызов без аргументов: так его зовут и тестовые двойники.
    contour = sdd.graph_contour(for_write=False) if host else sdd.graph_contour()
    if contour is None and not host:
        # «не настроен» — не повод уйти в стенд; парсинг выше уже прошёл. Причина метки — своей строкой, без подсказки
        # про адрес: адрес в порядке, не включена запись.
        kind, reason = sdd.graph_refusal() or ("адрес", sdd.graph_unconfigured_reason())
        if kind == "метка":
            print(tr("graph.ingest.ingest.6", "граф не пересобран: {reason}", reason=reason))
        else:
            print(
                tr(
                    "graph.ingest.ingest.7",
                    "граф не настроен ({reason}) — граф не пересобран; {GRAPH_HINT}",
                    reason=reason,
                    GRAPH_HINT=sdd.graph_hint(),
                )
            )
        return 1
    # Ветка проверяется ПОСЛЕ конфигурации: «граф не настроен» — причина более основательная и действеннее для
    # того, кто читает. Отказ по ветке впереди подменял бы её собой.
    refusal = _branch_write_refusal(name)
    if refusal:
        print(
            tr(
                "graph.ingest.ingest.8",
                "{refusal} — общий граф пересобирается только с default-ветки, иначе он показывал бы содержимое чужой "
                "ветки как main; свой граф: sdd graph ingest --graph <имя>",
                refusal=refusal,
            )
        )
        return 1
    # Имя проекта проверяется ДО подстановки умолчания: подстановка и есть то, что создаёт мусорный граф `sdd`
    # на сервере. Порядок после ветки: «не с default-ветки» — причина более общая.
    nameless = _no_project_name_refusal(name)
    if nameless:
        print(nameless)
        return 1
    h, p, password = contour if contour else (host, port or sdd.STAND_GRAPH[1], None)
    host, port, name = host or h, port or p, name or sdd.project_name()
    if fingerprint != sdd.fingerprint(root):
        print(tr("graph.ingest.files_changed", "Файлы SDD изменились во время разбора. Граф не перезаписан."))
        return 1
    try:
        write_graph(model, resolved, host, port, name, password, verified_fingerprint=fingerprint)
    except Exception as exc:
        print(
            tr(
                "graph.ingest.ingest.9",
                "FalkorDB недоступна ({host}:{port}): {exc} — docker compose up -d",
                host=host,
                port=port,
                exc=exc,
            )
        )
        return 1
    if not quiet:
        print(
            tr("graph.ingest.ingest.10", "Граф '{name}' пересобран ({host}:{port}).", name=name, host=host, port=port)
        )
    return 0
