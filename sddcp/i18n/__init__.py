"""Язык общих документов и личный язык вывода в пределах одного вызова."""

from contextlib import contextmanager
from contextvars import ContextVar
from typing import NamedTuple

from .en import MESSAGES

LANGUAGES = ("ru", "en")


class Languages(NamedTuple):
    project: str
    display: str


_default = Languages("ru", "ru")
_current = ContextVar("sdd_languages", default=_default)


def languages() -> Languages:
    return _current.get()


@contextmanager
def using(selected: Languages):
    token = _current.set(selected)
    try:
        yield
    finally:
        _current.reset(token)


def _render(language, key, ru, values):
    template = ru if language == "ru" else MESSAGES[key]
    return template.format_map(values) if values else template


def tr(key: str, ru: str, /, **values) -> str:
    """Сообщение для участника."""
    return _render(languages().display, key, ru, values)


def doc_text(key: str, ru: str, /, **values) -> str:
    """Текст, сохраняемый в проекте."""
    return _render(languages().project, key, ru, values)


def select(*, existing: bool, configured=None, requested=None, personal=None) -> Languages:
    """Читатель конфигурации передаёт значения, для init они относятся к проекту назначения."""
    default = "ru" if existing else "en"
    valid = configured in LANGUAGES
    display = personal if personal in LANGUAGES else (configured if valid else default)
    with using(Languages(default, display)):
        if configured is not None and not valid:
            raise ValueError(tr("language.config", "sdd.toml [project] lang должен быть ru или en"))
        project = configured or default
        if requested is not None:
            if requested not in LANGUAGES:
                raise ValueError(tr("language.flag", "для --lang укажите ru или en"))
            if existing and requested != project:
                raise ValueError(
                    tr(
                        "language.conflict",
                        "язык проекта {language}. Для смены языка измените [project] lang в sdd.toml",
                        language=project,
                    )
                )
            project = requested
        return Languages(project, personal if personal in LANGUAGES else project)
