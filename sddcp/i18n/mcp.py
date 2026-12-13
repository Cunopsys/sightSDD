"""Описания инструментов на языке текущего запуска. Не требует пакета MCP."""

from inspect import cleandoc

from . import Languages, using


class Tools:
    """Сервер снимает описания при регистрации. Собираем его после выбора языка каждого запуска."""

    def __init__(self, factory, name):
        self.factory, self.name = factory, name
        self.functions = []

    def tool(self):
        def register(fn):
            self.functions.append(fn)
            return fn

        return register

    @staticmethod
    def describe(text):
        def attach(fn):
            # Справка самой Python-функции остаётся прежней и не зависит от того, кто импортировал модуль.
            with using(Languages("ru", "ru")):
                fn.__doc__ = text()
            fn.description = text
            return fn

        return attach

    def server(self):
        server = self.factory(self.name)
        for fn in self.functions:
            server.tool(description=cleandoc(fn.description()))(fn)
        return server
