"""AST 节点定义。"""

from dataclasses import dataclass, field
from .expr import Expr


@dataclass
class Program:
    platform: str = 'android'      # 'android' / 'windows' / 'ios' / 'macos' / 'web'
    app_name: str | None = None
    title: str | None = None
    icon: str | None = None
    functions: list = field(default_factory=list)
    pages: list = field(default_factory=list)
    imports: list = field(default_factory=list)   # [(路径, 别名或 '')]
    aliases: dict = field(default_factory=dict)   # 别名 → 模块绝对路径
    strings: dict = field(default_factory=dict)   # 语言 → {键: 文案}
    types: dict = field(default_factory=dict)     # 类型名 → [(字段名, 类型名)]
    exports: set = field(default_factory=set)     # 被 export 的 fun / type 名
    symbol_file: dict = field(default_factory=dict)   # 符号名 → 定义所在文件
    collisions: list = field(default_factory=list)    # [(名字, 文件a, 文件b)]
    source_map: list = field(default_factory=list)
    line: int = 0
    col: int = 0


@dataclass
class FuncDef:
    name: str = ''
    params: list = field(default_factory=list)
    body: list = field(default_factory=list)
    param_types: dict = field(default_factory=dict)
    return_type: str = 'void'
    line: int = 0
    col: int = 0


@dataclass
class Page:
    name: str = ''
    children: list = field(default_factory=list)
    events: dict = field(default_factory=dict)   # 页面级事件，目前只有 refresh
    line: int = 0
    col: int = 0


@dataclass
class Widget:
    type: str = ''
    text: str | None = None
    props: dict = field(default_factory=dict)
    children: list = field(default_factory=list)
    events: dict = field(default_factory=dict)
    preludes: list = field(default_factory=list)
    line: int = 0
    col: int = 0


@dataclass
class ForWidget:
    var: str = ''
    list_expr: Expr | None = None
    body: list = field(default_factory=list)
    line: int = 0
    col: int = 0


@dataclass
class SetStmt:
    var: str = ''
    expr: Expr | None = None
    field: str = ''          # set o.field = ... 时的字段名
    line: int = 0
    col: int = 0


@dataclass
class ToastStmt:
    expr: Expr | None = None
    line: int = 0
    col: int = 0


@dataclass
class GotoStmt:
    page: str = ''
    line: int = 0
    col: int = 0


@dataclass
class ReturnStmt:
    expr: Expr | None = None
    line: int = 0
    col: int = 0


@dataclass
class ExprStmt:
    expr: Expr | None = None
    line: int = 0
    col: int = 0


@dataclass
class IfStmt:
    cond: Expr | None = None
    then: list = field(default_factory=list)
    else_: list = field(default_factory=list)
    line: int = 0
    col: int = 0


@dataclass
class RepeatStmt:
    count: Expr | None = None
    body: list = field(default_factory=list)
    line: int = 0
    col: int = 0


@dataclass
class ForStmt:
    var: str = ''
    list_expr: Expr | None = None
    body: list = field(default_factory=list)
    line: int = 0
    col: int = 0


@dataclass
class WhileStmt:
    cond: Expr | None = None
    body: list = field(default_factory=list)
    line: int = 0
    col: int = 0


@dataclass
class TryStmt:
    body: list = field(default_factory=list)
    catch_var: str = ''
    catch_body: list = field(default_factory=list)
    line: int = 0
    col: int = 0