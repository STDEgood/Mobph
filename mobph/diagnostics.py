"""统一的诊断信息（错误/警告），带行列号与源码高亮。"""

from dataclasses import dataclass


@dataclass
class Diagnostic:
    severity: str          # 'error' / 'warning'
    message: str
    line: int              # 1-based
    col: int               # 1-based
    end_col: int | None = None
    filename: str = '<input>'
    source_line: str = ''

    def render(self) -> str:
        head = f'{self.filename}:{self.line}:{self.col}: {self.severity}: {self.message}'
        if not self.source_line:
            return head
        gutter = f'{self.line:>4}'
        underline_start = self.col - 1
        underline_len = (self.end_col - self.col) if self.end_col and self.end_col > self.col else 1
        underline = ' ' * underline_start + '^' * max(1, underline_len)
        return (
            f'{head}\n'
            f'  {gutter} | {self.source_line}\n'
            f'  {" " * len(gutter)} | {underline}'
        )


class MobphError(Exception):
    """所有编译期错误的统一异常。"""

    def __init__(self, diagnostic: Diagnostic):
        super().__init__(diagnostic.message)
        self.diagnostic = diagnostic