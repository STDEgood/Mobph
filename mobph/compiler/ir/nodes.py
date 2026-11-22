"""Mobph IR。"""

from dataclasses import dataclass, field


@dataclass
class IRStmt:
    kind: str
    args: dict = field(default_factory=dict)
    then: list = field(default_factory=list)
    else_: list = field(default_factory=list)


@dataclass
class IRWidget:
    id: int
    type: str
    text: str | None = None
    text_template: str | None = None
    props: dict = field(default_factory=dict)
    children: list = field(default_factory=list)
    handlers: dict = field(default_factory=dict)
    preludes: list = field(default_factory=list)
    line: int = 0
    col: int = 0


@dataclass
class IRForWidget:
    id: int
    var: str
    list_expr: object
    body: list = field(default_factory=list)
    line: int = 0
    col: int = 0


@dataclass
class IRPage:
    name: str
    children: list = field(default_factory=list)
    events: dict = field(default_factory=dict)   # 页面级事件（refresh）


@dataclass
class IRVar:
    name: str
    type: str
    init: str


@dataclass
class IRFunc:
    name: str
    params: list = field(default_factory=list)
    param_types: dict = field(default_factory=dict)
    return_type: str = 'void'
    body: list = field(default_factory=list)


@dataclass
class IRProgram:
    package: str = 'com.mobph.app'
    platform: str = 'android'
    app_name: str = 'App'
    title: str = 'App'
    icon: str | None = None
    variables: list = field(default_factory=list)
    functions: list = field(default_factory=list)
    pages: list = field(default_factory=list)
    permissions: list = field(default_factory=list)
    strings: dict = field(default_factory=dict)
    types: dict = field(default_factory=dict)
    filename: str = '<input>'