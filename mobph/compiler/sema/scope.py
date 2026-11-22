"""作用域：Mobph 采用扁平作用域——所有变量全局共享。"""


class SymbolTable:
    def __init__(self):
        # name -> (line, col, type)
        self.vars: dict = {}

    def define(self, name: str, line: int, col: int, type_: str = '?'):
        if name not in self.vars:
            self.vars[name] = (line, col, type_)

    def is_defined(self, name: str) -> bool:
        return name in self.vars

    def get(self, name: str):
        return self.vars.get(name)

    def get_type(self, name: str) -> str:
        info = self.vars.get(name)
        return info[2] if info else '?'

    def names(self):
        return self.vars.keys()
