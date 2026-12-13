"""Дочерний раннер `sdd test unit`: исходы берутся У UNITTEST, а не из текста его вывода.

Разбор текста вывода остаётся угадыванием: докстринг уносит статус на вторую строку, форма id зависит от
версии Python, статус уезжает за печать теста в stderr. Хуже того, тест, НАПЕЧАТАВШИЙ `ok` и затем
упавший, по тексту читается как `passed` — и условие DoD удостоверяло бы прохождение упавшего теста.

Здесь исход сообщает сам `unittest` через `TestResult`. Печать теста на статус не влияет никак:
`print("ok")` — это байты в stdout, а не вызов `addSuccess`. Стриминг сохраняется: раннер печатает
с `verbosity=2`, родитель видит строки по мере появления.

Результат пишется в файл, путь к которому даёт `SDD_TEST_STATUS_FILE`: через stdout его передавать
нельзя — это ровно тот канал, который тест и загрязняет.
"""

from __future__ import annotations

import json
import os
import sys
import unittest

from .i18n import Languages, tr, using

STATUS_ENV = "SDD_TEST_STATUS_FILE"
# Ноль собранных тестов — не «красно» (1) и не «не запустился» (2): свой код, чтобы родитель и читатель
# лога отличали пустой набор от обоих.
NO_TESTS_RC = 3

# Худший исход выигрывает: одно имя живёт в разных классах (наследованные методы), и «последний
# записанный» отдавал бы ответ на откуп порядку. Тот же порядок рангов, что у читателя отчёта.
RANK = {"passed": 0, "skipped": 1, "failed": 2, "error": 3}

# Прогон набора не меняет рабочее дерево проекта. Признак ставит ТОЛЬКО родитель `sdd test unit` своему
# ребёнку, а ребёнок снимает его на старте: тест, зовущий раннер в СВОЁМ процессе, стража не получает —
# хук аудита снять нельзя, и поставленный внутри теста он пережил бы этот тест.
TREE_GUARD_ENV = "SDD_TEST_TREE_GUARD"
GUARD_ALLOWED_PARTS = ("__pycache__",)
_WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC
# Событие аудита → пары (номер аргумента-пути, номер его `dir_fd` или None) для путей, которые оно создаёт,
# меняет или удаляет. `dir_fd` важен: на Linux `shutil.rmtree` удаляет по дескриптору каталога, и событие несёт
# ГОЛОЕ имя — без каталога оно разрешилось бы от текущего, то есть от корня проекта, и уборка временного каталога
# читалась бы как запись в дерево.
_PATH_EVENTS = {
    "os.remove": ((0, 1),),
    "os.rmdir": ((0, 1),),
    "os.truncate": ((0, None),),
    "os.chmod": ((0, 2),),
    "os.rename": ((0, 2), (1, 3)),
    "os.symlink": ((1, 2),),
    "os.link": ((1, 3),),
    "shutil.copyfile": ((1, None),),
    "shutil.copytree": ((1, None),),
    "shutil.rmtree": ((0, 1),),
    "shutil.move": ((0, None), (1, None)),
}


def _resolve(path, dir_fd) -> str | None:
    """Путь события с учётом `dir_fd`: относительный путь при дескрипторе каталога разрешается от этого каталога
    (на Linux — `/proc/self/fd`); не разрешился — None, и событие стражем не судится (стойкую запись всё равно
    увидит сравнение дерева до и после у родителя)."""
    if path is None or isinstance(path, int):
        return None
    text = os.fsdecode(path)
    if dir_fd is None or os.path.isabs(text):
        return text
    try:
        return os.path.join(os.readlink(f"/proc/self/fd/{dir_fd}"), text)
    except (OSError, TypeError, ValueError):
        return None


class TreeGuard:
    """Отказ на записи в дерево проекта во время прогона. Тест, который пишет в `root` (кроме `__pycache__`),
    получает `PermissionError` на самой записи, и записи не происходит; отказ запоминается за тестом, который
    шёл в этот момент. Запись тем же текстом — тоже запись: на дереве только для чтения она падает. Пути
    сравниваются после `realpath` и `normcase`, поэтому ни регистр букв, ни ссылки обхода не дают."""

    def __init__(self, root: str):
        self.root_real = os.path.realpath(root)
        self.root = os.path.normcase(self.root_real)
        self.current = tr("testrun.__init__.1", "<сбор набора>")
        self.refused: list[tuple[str, str]] = []

    def inside(self, path) -> str | None:
        """Путь относительно корня, если он внутри дерева и не в разрешённой части; иначе None. Регистр снимается
        только для сравнения, а путь называется так, как он записан."""
        if path is None or isinstance(path, int):
            return None
        try:
            real = os.path.realpath(os.fsdecode(path))
        except (TypeError, ValueError, OSError):
            return None
        folded = os.path.normcase(real)
        if folded != self.root and not folded.startswith(self.root + os.sep):
            return None
        rel = os.path.relpath(real, self.root_real).replace(os.sep, "/")
        return None if any(part in GUARD_ALLOWED_PARTS for part in rel.split("/")) else rel

    def __call__(self, event: str, args: tuple) -> None:
        if event == "open":
            path, mode, flags = args
            writing = (
                any(c in mode for c in "wax+")
                if isinstance(mode, str)
                else isinstance(flags, int) and bool(flags & _WRITE_FLAGS)
            )
            targets = (path,) if writing else ()
        elif event == "os.mkdir":
            # Каталог, который уже есть, не создаётся: `mkdir(exist_ok=True)` на нём — не запись.
            made = _resolve(args[0], args[2] if len(args) > 2 else None)
            targets = () if made is None or os.path.isdir(made) else (made,)
        else:
            targets = tuple(
                _resolve(args[i], args[fd] if fd is not None and fd < len(args) else None)
                for i, fd in _PATH_EVENTS.get(event, ())
                if i < len(args)
            )
        for target in targets:
            rel = self.inside(target)
            if rel is not None:
                self.refused.append((self.current, rel))
                raise PermissionError(
                    tr(
                        "testrun.__call__.1",
                        "тест пишет в дерево проекта: {rel} — прогон `sdd test unit` не меняет рабочее дерево; пишите во "
                        "временный каталог теста",
                        rel=rel,
                    )
                )


_GUARD: TreeGuard | None = None


def install_tree_guard(root: str) -> TreeGuard:
    """Поставить страж дерева в этом процессе — один раз: хук аудита снять нельзя."""
    global _GUARD
    if _GUARD is None:
        _GUARD = TreeGuard(root)
        sys.addaudithook(_GUARD)
    return _GUARD


def _dump(path: str, body: dict) -> None:
    """Записать состояние прогона по ЯВНО переданному пути. Пустой путь — молча ничего."""
    if not path:
        return
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(body, fh, ensure_ascii=False)


def _iter_tests(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from _iter_tests(item)
        else:
            yield item


def make_result_class(all_ids: list[str], status_path: str = "", guard: TreeGuard | None = None):
    class RecordingResult(unittest.TextTestResult):
        """Исходы по `test.id()`. Ошибка setUpClass/setUpModule приходит не тестом, а `_ErrorHolder`,
        и означает `error` для ВСЕХ тестов класса/модуля: иначе названный тест молча не попал бы в
        отчёт, а его условие покраснело бы «не прогонялся» — причина не про то."""

        def __init__(self, *a, **kw):
            super().__init__(*a, **kw)
            self.statuses: dict[str, str] = {}

        def startTest(self, test):
            if guard is not None:  # отказ записи в дерево приписывается тесту, который идёт
                guard.current = test.id()
            super().startTest(test)

        def startTestRun(self):
            # Состав пишется ДО прогона: если дочерний процесс убьют посередине, родитель обязан
            # увидеть «прогон не завершён», а не вычислить «эти тесты не прогонялись» из отсутствия
            # записей. Отсутствие исхода и исход «не было» — разные вещи, и путать их нельзя.
            super().startTestRun()
            _dump(status_path, {"ids": all_ids, "statuses": {}, "complete": False})

        def _worst(self, tid: str, status: str) -> None:
            old = self.statuses.get(tid)
            if old is None or RANK.get(status, 0) > RANK.get(old, 0):
                self.statuses[tid] = status

        def _record(self, test, status: str) -> None:
            # Держатель ошибки (`setUpClass`/`setUpModule`/сбой импорта) отличается ПО ТИПУ: он не
            # `TestCase`. По ФОРМЕ id («есть скобки, значит держатель») его не отличить: у подтеста id
            # той же формы (`test_x (i=1)`), и пропуск внутри `subTest` ушёл бы в разбор префиксов, ни с
            # чем не совпал и ПОТЕРЯЛСЯ — частично пропущенный тест записался бы как `passed`.
            if not isinstance(test, unittest.TestCase):
                tid = test.id()
                owner = tid[tid.index(" (") + 2 : -1] if " (" in tid and tid.endswith(")") else tid
                for i in all_ids:
                    if i == owner or i.startswith(owner + "."):
                        self._worst(i, status)
                return
            # Подтест — тоже `TestCase` (`_SubTest`), но исход принадлежит РОДИТЕЛЮ: отдельного теста
            # с таким id в составе нет, и без переноса исход некуда записать. Опознаётся ПО ТИПУ, а не по
            # полю: `getattr(test, "test_case")` уронил бы весь прогон AttributeError на любом тесте, у
            # которого есть СВОЁ поле с таким именем (фикстура `test_case = "..."` — обычное дело).
            owner = test.test_case if isinstance(test, unittest.case._SubTest) else test
            self._worst(owner.id(), status)

        def addSuccess(self, test):
            super().addSuccess(test)
            self._record(test, "passed")

        def addFailure(self, test, err):
            super().addFailure(test, err)
            self._record(test, "failed")

        def addError(self, test, err):
            super().addError(test, err)
            self._record(test, "error")

        def addSkip(self, test, reason):
            super().addSkip(test, reason)
            self._record(test, "skipped")

        def addExpectedFailure(self, test, err):
            # Так помечают тест, красный ДО починки: засчитать его прохождением значило бы закрыть
            # условие тестом, который заведомо не проходит.
            super().addExpectedFailure(test, err)
            self._record(test, "failed")

        def addUnexpectedSuccess(self, test):
            super().addUnexpectedSuccess(test)
            self._record(test, "failed")

        def addSubTest(self, test, subtest, outcome):
            super().addSubTest(test, subtest, outcome)
            # Успешный подтест НЕ пишется: родительский тест получит свой `addSuccess` сам, а запись
            # `passed` здесь затирала бы уже известный худший исход (пропуск другого подтеста).
            # Провал подтеста красит ВЕСЬ тест — исход относится к родителю, не к подтесту.
            if outcome is not None:
                self._record(test, "failed")

        def stopTestRun(self):
            super().stopTestRun()
            _dump(
                status_path,
                {
                    "ids": all_ids,
                    "statuses": self.statuses,
                    "complete": True,
                    "tree_writes": [list(w) for w in guard.refused] if guard is not None else [],
                },
            )

    return RecordingResult


def main(argv: list[str]) -> int:
    # Путь забирается из окружения и СНИМАЕТСЯ: иначе вложенный прогон (тест, запускающий раннер)
    # унаследовал бы ту же переменную и переписал файл исходов ВНЕШНЕГО прогона — внешний отчёт
    # получил бы состав и исходы чужого, вложенного набора.
    status_path = os.environ.pop(STATUS_ENV, "")
    start, top, pattern = argv[0], argv[1], argv[2]
    # Страж ставится ДО сбора набора: импорт модуля тестов тоже может писать в дерево.
    guard = install_tree_guard(top) if os.environ.pop(TREE_GUARD_ENV, "") == "1" else None
    # Тесты выбирают язык сами. Личный язык запускающего относится к сообщениям раннера.
    with using(Languages("ru", "ru")):
        suite = unittest.defaultTestLoader.discover(start, pattern=pattern, top_level_dir=top)
    all_ids = [t.id() for t in _iter_tests(suite)]
    if not all_ids:
        # Пустой набор НЕ прогоняется: `wasSuccessful()` на нём истинен, и `Ran 0 tests`, rc 0 неотличим
        # от зелёного прогона (пустым набор выходит, например, с маской `test_x` без `.py` — это маска
        # ФАЙЛОВ). Файл исходов пишется ЗАВЕРШЁННЫМ с пустым составом: родитель отличает «пусто» от «снят
        # посреди прогона».
        _dump(status_path, {"ids": [], "statuses": {}, "complete": True})
        print(
            tr(
                "testrun.main.1", "собрано тестов: 0 (маска `{pattern}`, каталог {start})", pattern=pattern, start=start
            ),
            flush=True,
        )
        return NO_TESTS_RC
    runner = unittest.TextTestRunner(verbosity=2, resultclass=make_result_class(all_ids, status_path, guard))
    with using(Languages("ru", "ru")):
        result = runner.run(suite)
    if guard is not None and guard.refused:
        # Итогом, поимённо: тест мог поймать `PermissionError` и пройти, но запись он пытался сделать —
        # прогон красен независимо от исхода самого теста.
        print(
            tr(
                "testrun.main.2",
                "\n"
                "запись в дерево проекта отказана ({len}): прогон `sdd test unit` не меняет рабочее дерево — перенесите "
                "запись во временный каталог теста",
                len=len(guard.refused),
            ),
            flush=True,
        )
        for test_id, rel in guard.refused:
            print(f"  {test_id} → {rel}", flush=True)
        return 1
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    display = sys.argv[4] if len(sys.argv) > 4 else "ru"
    with using(Languages("ru", display)):
        sys.exit(main(sys.argv[1:]))
