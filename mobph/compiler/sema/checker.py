"""语义分析。"""

import re
import struct
from pathlib import Path
from ..parser.ast import (
    Program, FuncDef, Page, Widget, ForWidget,
    SetStmt, ToastStmt, GotoStmt, ReturnStmt, ExprStmt,
    IfStmt, RepeatStmt, ForStmt, WhileStmt, TryStmt,
)
from ..parser.expr import (
    Expr, NumberLit, StringLit, BoolLit, VarRef, CallExpr,
    GetExpr, AwaitExpr, BinaryOp, UnaryOp, IndexExpr, ListLit, MapLit,
    ObjectLit, FieldAccess,
)
from .rules import (
    WIDGET_PROPS, PROP_TYPES, WIDGET_EVENTS, ALLOWED_EVENTS,
    ALLOWED_ALIGN, ALLOWED_SCALE, RESERVED_IDENTS, JAVA_RESERVED_IDENTS,
)
from .scope import SymbolTable
from ...diagnostics import Diagnostic
from ..loader import map_line


TEMPLATE_VAR_RE = re.compile(r'\{([A-Za-z_]\w*)\}')

INT = 'int'
FLOAT = 'float'
STRING = 'string'
BOOL = 'bool'
LIST = 'list'
MAP = 'map'          # 字典：Java HashMap<String, Object>
ANY = 'any'          # 动态值（列表元素、JSON 值…），Java 侧是 Object
VOID = 'void'
UNKNOWN = '?'

BUILTIN_TYPE_NAMES = {INT, FLOAT, STRING, BOOL, LIST, MAP, ANY}

EVENT_SPECIAL_VARS = {'value'}

BUILTIN_FUNCS = {
    # 列表
    'len':       ((1, 1), INT),
    'append':    ((2, 2), VOID),
    'remove':    ((2, 2), VOID),
    'remove_value': ((2, 2), BOOL),
    'set_at':    ((3, 3), VOID),
    'clear':     ((1, 1), VOID),
    # 字典
    'put':       ((3, 3), VOID),
    'keys':      ((1, 1), LIST),
    'has':       ((2, 2), BOOL),
    # JSON
    'json_get':  ((2, 2), STRING),
    'json_list': ((2, 2), LIST),
    # 类型转换
    'str':       ((1, 1), STRING),
    'int':       ((1, 1), INT),
    'num':       ((1, 1), FLOAT),
    # 字符串
    'upper':     ((1, 1), STRING),
    'lower':     ((1, 1), STRING),
    'trim':      ((1, 1), STRING),
    'contains':  ((2, 2), BOOL),
    'index_of':  ((2, 2), INT),
    'substring': ((3, 3), STRING),
    'replace':   ((3, 3), STRING),
    'split':     ((2, 2), LIST),
    'join':      ((2, 2), STRING),
    # 正则
    'regex_match':   ((2, 2), BOOL),
    'regex_find':    ((2, 2), STRING),
    'regex_all':     ((2, 2), LIST),
    'regex_replace': ((3, 3), STRING),
    # 列表算法
    'sort':          ((1, 1), VOID),
    'reverse':       ((1, 1), VOID),
    'index_of_value': ((2, 2), INT),
    'sum':           ((1, 1), FLOAT),
    # 文件（应用私有目录）
    'write_file':    ((2, 2), BOOL),
    'read_file':     ((1, 1), STRING),
    'delete_file':   ((1, 1), BOOL),
    # 结构化持久化（JSON）
    'save_json':     ((2, 2), BOOL),
    'load_list':     ((1, 1), LIST),
    'load_map':      ((1, 1), MAP),
    # 设备能力
    'vibrate':          ((1, 1), VOID),
    'clipboard_copy':   ((1, 1), VOID),
    'clipboard_paste':  ((0, 0), STRING),
    'open_url':         ((1, 1), VOID),
    'share':            ((1, 1), VOID),
    # 日期时间
    'now_ms':        ((0, 0), FLOAT),
    'format_date':   ((2, 2), STRING),
    'parse_date':    ((2, 2), FLOAT),
    'date_part':     ((2, 2), INT),
    # URL / 网络
    'url_encode':    ((1, 1), STRING),
    'url_decode':    ((1, 1), STRING),
    'http_timeout':  ((1, 1), VOID),
    # 杂项
    'random':    ((1, 1), INT),
    'now':       ((0, 0), STRING),
    # Android 平台能力
    'permission':  ((1, 1), BOOL),
    'notify':      ((2, 3), VOID),
    'pick_image':  ((0, 0), STRING),
    'take_photo':  ((0, 0), STRING),
    # 国际化 / 主题
    't':           ((1, 1), STRING),
    'is_dark':     ((0, 0), BOOL),
    'log':         ((1, 1), VOID),
}

# 这些内置函数会阻塞等待（权限弹窗 / 相册选择），所在事件处理器自动异步化
BLOCKING_BUILTINS = {'permission', 'pick_image', 'take_photo'}

# 需要 manifest 声明权限的内置函数参数（第一个参数是字符串字面量）
PERMISSION_NAMES = {'camera', 'storage', 'location', 'microphone', 'notification'}

# 这些内置函数的哪些参数位置可以接受任意值（用于函数参数推导为 any）
BUILTIN_ANY_ARGS = {
    'str': (0,),
}

BUILTIN_LIST_ARG = {'append', 'remove', 'remove_value', 'set_at', 'clear',
                    'join', 'sort', 'reverse', 'index_of_value', 'sum'}

# 这些内置函数的哪些参数位置一定是字符串。
# 只参与函数参数的自动类型推导（fun f(j, p) 里的 j、p 会推成 string），
# 不改动类型系统，也不影响其它内置函数。
BUILTIN_STRING_ARGS = {
    'json_get':  (0, 1),
    'json_list': (0, 1),
    'upper':     (0,),
    'lower':     (0,),
    'trim':      (0,),
    'contains':  (0, 1),
    'index_of':  (0, 1),
    'substring': (0,),
    'replace':   (0, 1, 2),
    'split':     (0, 1),
    'join':      (1,),
}


class SemanticChecker:
    def __init__(self, program: Program, source: str, filename: str = '<input>',
                 source_map: list | None = None):
        self.program = program
        self.source = source
        self.filename = filename
        self.source_map = source_map or getattr(program, 'source_map', []) or []
        self.lines = source.split('\n')
        self.diags: list[Diagnostic] = []
        self.symbols = SymbolTable()
        self.page_names = {p.name for p in program.pages}
        self.functions: dict[str, FuncDef] = {}
        self._in_event = False        # 是否在事件处理器内
        self.permissions: set = set()  # 用到的 Android 权限
        self.obj_types: dict[str, list] = dict(
            getattr(program, 'types', {}) or {})   # 用户定义类型
        self.symbol_file: dict = dict(
            getattr(program, 'symbol_file', {}) or {})
        self.exported: set = set(getattr(program, 'exports', set()) or set())
        self._any_pending: list = []

    def check(self) -> list[Diagnostic]:
        self._check_icon()
        self._check_platform()
        self._check_types()
        self._check_collisions()

        self._prescan_list_vars()

        for page in self.program.pages:
            for w in page.children:
                self._collect_defs_widget(w)

        for fn in self.program.functions:
            if fn.name in self.functions:
                self._error(f'函数 {fn.name!r} 被重复定义', fn.line, fn.col)
            self.functions[fn.name] = fn

        for fn in self.program.functions:
            self._infer_func_types(fn)

        for fn in self.program.functions:
            self._check_func_body(fn)

        for page in self.program.pages:
            for w in page.children:
                self._check_widget_or_for(w)
            self._check_page_events(page)

        # 权限声明传给 IR → manifest
        self.program.permissions = sorted(self.permissions)

        return self.diags

    def _check_platform(self):
        p = self.program.platform
        if p == 'android':
            return
        if p in ('windows', 'ios', 'macos', 'web'):
            self._error(
                f'平台 {p!r} 的后端尚未实现。目前仅支持 android。',
                self.program.line, self.program.col)
        else:
            self._error(f'未知平台 {p!r}', self.program.line, self.program.col)

    # ---------- 预扫描 list 变量 ----------

    def _prescan_list_vars(self):
        for page in self.program.pages:
            for w in page.children:
                self._prescan_widget(w)
        for fn in self.program.functions:
            for s in fn.body:
                self._prescan_stmt(s)

    def _prescan_widget(self, w):
        if isinstance(w, ForWidget):
            for c in w.body:
                self._prescan_widget(c)
            return
        for s in w.preludes:
            self._prescan_stmt(s)
        for stmts in w.events.values():
            for s in stmts:
                self._prescan_stmt(s)
        for c in w.children:
            self._prescan_widget(c)

    def _prescan_stmt(self, s):
        if isinstance(s, ExprStmt):
            self._prescan_expr(s.expr)
        elif isinstance(s, SetStmt):
            self._prescan_expr(s.expr)
        elif isinstance(s, IfStmt):
            self._prescan_expr(s.cond)
            for x in s.then: self._prescan_stmt(x)
            for x in s.else_: self._prescan_stmt(x)
        elif isinstance(s, RepeatStmt):
            self._prescan_expr(s.count)
            for x in s.body: self._prescan_stmt(x)
        elif isinstance(s, ForStmt):
            self._prescan_expr(s.list_expr)
            for x in s.body: self._prescan_stmt(x)
        elif isinstance(s, WhileStmt):
            self._prescan_expr(s.cond)
            for x in s.body: self._prescan_stmt(x)
        elif isinstance(s, TryStmt):
            for x in s.body: self._prescan_stmt(x)
            for x in s.catch_body: self._prescan_stmt(x)

    def _prescan_expr(self, e):
        if e is None:
            return
        if isinstance(e, CallExpr):
            if e.name in BUILTIN_LIST_ARG and e.args:
                first = e.args[0]
                if isinstance(first, VarRef):
                    if not self.symbols.is_defined(first.name):
                        self.symbols.define(first.name, 0, 0, LIST)
            for a in e.args:
                self._prescan_expr(a)
        elif isinstance(e, BinaryOp):
            self._prescan_expr(e.left)
            self._prescan_expr(e.right)
        elif isinstance(e, UnaryOp):
            self._prescan_expr(e.operand)
        elif isinstance(e, AwaitExpr):
            self._prescan_expr(e.inner)
        elif isinstance(e, GetExpr):
            self._prescan_expr(e.url)
            self._prescan_expr(e.body)
            for k, v in e.headers:
                self._prescan_expr(k)
                self._prescan_expr(v)
        elif isinstance(e, IndexExpr):
            self._prescan_expr(e.obj)
            self._prescan_expr(e.index)
        elif isinstance(e, ListLit):
            for a in e.items:
                self._prescan_expr(a)
        elif isinstance(e, MapLit):
            for k, v in e.pairs:
                self._prescan_expr(k)
                self._prescan_expr(v)
        elif isinstance(e, ObjectLit):
            for _k, v in e.pairs:
                self._prescan_expr(v)
        elif isinstance(e, FieldAccess):
            self._prescan_expr(e.obj)

    # ---------- 图标 ----------

    def _file_of_line(self, line: int) -> str:
        for start, end, filename, _off in self.source_map:
            if start <= line <= end:
                return filename
        return self.filename

    def _check_collisions(self):
        for name, a, b in getattr(self.program, 'collisions', []) or []:
            self._error(
                f'符号 {name!r} 在 {Path(a).name} 和 {Path(b).name} 里重复定义，'
                f'请改名或只保留一处', self.program.line or 1, 1)

    def _check_visibility(self, name: str, line: int, col: int):
        """模块里没 export 的 fun / type 不能被别的文件使用。"""
        owner = self.symbol_file.get(name)
        if not owner:
            return
        if owner == self._file_of_line(line):
            return
        if name in self.exported:
            return
        self._error(
            f'{name!r} 在模块 {Path(owner).name} 里是私有的，'
            f'需要在定义处加 export 才能被外部使用', line, col)

    def _check_types(self):
        """校验 type 声明：字段类型合法、字段不重名。"""
        for tname, fields in self.obj_types.items():
            seen = set()
            for fname, ftype in fields:
                if ftype not in BUILTIN_TYPE_NAMES and ftype not in self.obj_types:
                    self._error(
                        f'类型 {tname!r} 的字段 {fname!r} 用了未知类型 {ftype!r}',
                        self.program.line, self.program.col)
                if fname in seen:
                    self._error(
                        f'类型 {tname!r} 里字段 {fname!r} 重复定义',
                        self.program.line, self.program.col)
                seen.add(fname)

    def _check_object_lit(self, e, line, col):
        if e.type_name not in self.obj_types:
            self._error(f'未知类型 {e.type_name!r}（先用 type 声明）', line, col)
            return
        self._check_visibility(e.type_name, line, col)
        names = [fn for fn, _ft in self.obj_types[e.type_name]]
        for key, _v in e.pairs:
            if key not in names:
                self._error(
                    f'类型 {e.type_name!r} 没有字段 {key!r}'
                    f'（可用：{", ".join(names) or "无"}）', line, col)

    def _field_owner(self, obj_expr, field_name):
        """解析字段属于哪个类型；返回 (类型名, 字段类型) 或 None。"""
        t = getattr(obj_expr, 'type', None)
        if t in self.obj_types:
            for fn, ft in self.obj_types[t]:
                if fn == field_name:
                    return t, ft
            return None
        hits = []
        for tn, fields in self.obj_types.items():
            for fn, ft in fields:
                if fn == field_name:
                    hits.append((tn, ft))
        if len(hits) == 1:
            return hits[0]
        return None

    def _check_field_write(self, stmt, line, col):
        info = self.symbols.vars.get(stmt.var)
        tname = info[2] if info else None
        if tname not in self.obj_types:
            self._error(
                f'不能给 {stmt.var!r} 设置字段：它不是已知的 type 变量',
                line, col)
            return
        names = [fn for fn, _ft in self.obj_types[tname]]
        if stmt.field not in names:
            self._error(
                f'类型 {tname!r} 没有字段 {stmt.field!r}'
                f'（可用：{", ".join(names) or "无"}）', line, col)

    def _check_icon(self):
        if not self.program.icon:
            return
        base = Path(self.filename).resolve().parent
        icon_path = (base / self.program.icon).resolve()
        if not icon_path.exists():
            self._warn(
                f'图标文件不存在: {self.program.icon}，将使用系统默认图标',
                self.program.line, self.program.col)
            return
        if icon_path.suffix.lower() != '.png':
            self._warn('图标必须是 PNG 格式，将使用系统默认图标',
                       self.program.line, self.program.col)

    # ---------- 收集全局变量 ----------

    def _collect_defs_widget(self, w):
        if isinstance(w, ForWidget):
            for c in w.body:
                self._collect_defs_widget(c)
            return
        for s in w.preludes:
            self._collect_defs_stmt(s)
        if 'bind' in w.props and isinstance(w.props['bind'], str):
            bind_type = BOOL if w.type in ('switch', 'checkbox') else STRING
            self._check_reserved_name(w.props['bind'], w.line, w.col)
            self.symbols.define(w.props['bind'], w.line, w.col, bind_type)
        for stmts in w.events.values():
            for s in stmts:
                self._collect_defs_stmt(s)
        for c in w.children:
            self._collect_defs_widget(c)

    def _check_reserved_name(self, name, line, col):
        if name in EVENT_SPECIAL_VARS:
            self._error(
                f'不能用 {name!r} 做变量名：它是事件处理器里的内置值'
                f'（when changed 时是新值，when tapped 时是列表行）',
                line, col)
        elif name in JAVA_RESERVED_IDENTS:
            self._error(
                f'{name!r} 是 Java 关键字，不能用作变量名（会生成编译不过的代码）',
                line, col)

    def _check_permission_arg(self, e, line, col):
        if e.name == 'notify' and len(e.args) == 3:
            # notify(title, text, page)：第三个参数必须是已存在的页面名
            arg = e.args[2]
            if not isinstance(arg, StringLit):
                self._error(
                    'notify 的第三个参数（点击后跳转的页面）需要字符串字面量',
                    line, col)
            elif arg.value not in self.page_names:
                self._error(
                    f'notify 指向的页面 {arg.value!r} 不存在'
                    f'（可用：{", ".join(sorted(self.page_names))}）',
                    line, col)
            return
        if e.name == 't':
            if not e.args:
                return
            arg = e.args[0]
            if not isinstance(arg, StringLit):
                self._error('t() 需要字符串字面量，例如 t("hello")', line, col)
            elif not self.program.strings:
                self._error('用了 t() 但没有定义 strings 表', line, col)
            elif not any(arg.value in table
                         for table in self.program.strings.values()):
                self._error(f'strings 表里没有键 {arg.value!r}', line, col)
            return
        if e.name != 'permission' or not e.args:
            return
        arg = e.args[0]
        if not isinstance(arg, StringLit):
            self._error(
                'permission() 需要一个字符串字面量，例如 permission("camera")',
                line, col)
        elif arg.value not in PERMISSION_NAMES:
            self._error(
                f'未知权限 {arg.value!r}（可用：'
                f'{", ".join(sorted(PERMISSION_NAMES))}）', line, col)

    def _collect_defs_stmt(self, stmt):
        if isinstance(stmt, SetStmt):
            t = self._infer_type(stmt.expr, None)
            if t == VOID:
                self._error('不能把没有返回值的表达式赋给变量',
                            stmt.line, stmt.col)
            if stmt.field:
                # set o.field = ... ：不定义新变量，只检查字段
                self._check_field_write(stmt, stmt.line, stmt.col)
            else:
                self._check_reserved_name(stmt.var, stmt.line, stmt.col)
                self.symbols.define(stmt.var, stmt.line, stmt.col, t)
            self._flush_any_pending()
        elif isinstance(stmt, IfStmt):
            for s in stmt.then: self._collect_defs_stmt(s)
            for s in stmt.else_: self._collect_defs_stmt(s)
        elif isinstance(stmt, RepeatStmt):
            for s in stmt.body: self._collect_defs_stmt(s)
        elif isinstance(stmt, ForStmt):
            for s in stmt.body: self._collect_defs_stmt(s)
        elif isinstance(stmt, WhileStmt):
            for s in stmt.body: self._collect_defs_stmt(s)
        elif isinstance(stmt, TryStmt):
            for s in stmt.body: self._collect_defs_stmt(s)
            for s in stmt.catch_body: self._collect_defs_stmt(s)

    # ---------- 类型推断 ----------

    def _infer_func_types(self, fn: FuncDef):
        local = {}
        for p in fn.params:
            self._check_reserved_name(p, fn.line, fn.col)
            local[p] = UNKNOWN
        for _ in range(2):
            self._infer_func_body(fn.body, local)
        self._flush_any_pending()
        for p in fn.params:
            if local[p] == UNKNOWN:
                local[p] = INT
        fn.param_types = {p: local[p] for p in fn.params}
        self._collect_return_types(fn.body, local, fn)
        fn.return_type = getattr(fn, '_ret_type', VOID)

    def _collect_return_types(self, stmts, local, fn):
        for s in stmts:
            if isinstance(s, ReturnStmt):
                if s.expr is None:
                    if not hasattr(fn, '_ret_type'):
                        fn._ret_type = VOID
                else:
                    t = self._infer_type_local(s.expr, local)
                    if not hasattr(fn, '_ret_type'):
                        fn._ret_type = t
            elif isinstance(s, IfStmt):
                self._collect_return_types(s.then, local, fn)
                self._collect_return_types(s.else_, local, fn)
            elif isinstance(s, (RepeatStmt, ForStmt)):
                self._collect_return_types(s.body, local, fn)
            elif isinstance(s, WhileStmt):
                self._collect_return_types(s.body, local, fn)
            elif isinstance(s, TryStmt):
                self._collect_return_types(s.body, local, fn)
                self._collect_return_types(s.catch_body, local, fn)

    def _infer_func_body(self, stmts, local: dict):
        for s in stmts:
            if isinstance(s, SetStmt):
                t = self._infer_type_local(s.expr, local)
                if not s.field and s.var not in local:
                    local[s.var] = t
            elif isinstance(s, ReturnStmt):
                if s.expr:
                    self._infer_type_local(s.expr, local)
            elif isinstance(s, IfStmt):
                self._infer_type_local(s.cond, local)
                self._infer_func_body(s.then, local)
                self._infer_func_body(s.else_, local)
            elif isinstance(s, (RepeatStmt, ForStmt)):
                self._infer_func_body(s.body, local)
                if isinstance(s, ForStmt) and s.list_expr:
                    self._infer_type_local(s.list_expr, local)
                if isinstance(s, RepeatStmt) and s.count:
                    self._infer_type_local(s.count, local)
            elif isinstance(s, WhileStmt):
                self._infer_type_local(s.cond, local)
                self._infer_func_body(s.body, local)
            elif isinstance(s, TryStmt):
                self._infer_func_body(s.body, local)
                inner = dict(local)
                if s.catch_var:
                    inner[s.catch_var] = STRING
                self._infer_func_body(s.catch_body, inner)
            elif isinstance(s, ExprStmt):
                self._infer_type_local(s.expr, local)
            elif isinstance(s, ToastStmt):
                if isinstance(s.expr, StringLit):
                    for m in TEMPLATE_VAR_RE.finditer(s.expr.value):
                        name = m.group(1)
                        if name in local and local[name] == UNKNOWN:
                            local[name] = STRING
                elif s.expr:
                    self._infer_type_local(s.expr, local)

    def _flush_any_pending(self):
        for lst, name in self._any_pending:
            if lst.get(name) == UNKNOWN:
                lst[name] = ANY
        self._any_pending.clear()

    def _infer_type_local(self, e, local: dict) -> str:
        if e is None:
            return VOID
        if isinstance(e, NumberLit):
            t = FLOAT if '.' in e.value else INT
            e.type = t; return t
        if isinstance(e, StringLit):
            e.type = STRING; return STRING
        if isinstance(e, BoolLit):
            e.type = BOOL; return BOOL
        if isinstance(e, VarRef):
            if e.name in local:
                t = local[e.name]; e.type = t; return t
            info = self.symbols.vars.get(e.name)
            t = info[2] if info else UNKNOWN
            e.type = t; return t
        if isinstance(e, GetExpr):
            self._infer_type_local(e.url, local)
            self._infer_type_local(e.body, local)
            for k, v in e.headers:
                self._infer_type_local(k, local)
                self._infer_type_local(v, local)
            e.type = STRING
            return STRING
        if isinstance(e, AwaitExpr):
            t = self._infer_type_local(e.inner, local)
            e.type = t
            return t
        if isinstance(e, IndexExpr):
            self._infer_type_local(e.obj, local)
            self._infer_type_local(e.index, local)
            e.type = ANY
            return ANY
        if isinstance(e, ListLit):
            for a in e.items:
                self._infer_type_local(a, local)
            e.type = LIST
            return LIST
        if isinstance(e, MapLit):
            for k, v in e.pairs:
                self._infer_type_local(k, local)
                self._infer_type_local(v, local)
            e.type = MAP
            return MAP
        if isinstance(e, ObjectLit):
            fields = self.obj_types.get(e.type_name)
            if fields is None:
                e.type = ANY
                return ANY
            defaults = dict(fields)
            for key, value in e.pairs:
                self._infer_type_local(value, local)
                if key not in defaults:
                    defaults[key] = None
            e.type = e.type_name
            return e.type_name
        if isinstance(e, FieldAccess):
            self._infer_type_local(e.obj, local)
            owner = self._field_owner(e.obj, e.name)
            if owner is None:
                e.type = ANY
                return ANY
            e.owner = owner[0]
            e.type = owner[1]
            return owner[1]
        if isinstance(e, CallExpr):
            if e.name in BUILTIN_FUNCS:
                for a in e.args:
                    self._infer_type_local(a, local)
                for i in BUILTIN_STRING_ARGS.get(e.name, ()):
                    if i < len(e.args):
                        self._promote_to_string(e.args[i], local)
                for i in BUILTIN_ANY_ARGS.get(e.name, ()):
                    if i < len(e.args):
                        self._promote_to_any(e.args[i], local)
                e.type = BUILTIN_FUNCS[e.name][1]
                return e.type
            fn = self.functions.get(e.name)
            if fn is None:
                e.type = UNKNOWN; return UNKNOWN
            for a in e.args:
                self._infer_type_local(a, local)
            # 用被调函数的参数类型回填实参（fun add(a, b) 的 a 是 int，
            # 传进来的变量就该定成 int，而不是被后面的 str() 提升成 any）
            for actual, pname in zip(e.args, fn.params):
                pt = (fn.param_types or {}).get(pname, UNKNOWN)
                if pt in BUILTIN_TYPE_NAMES and pt != ANY:
                    if isinstance(actual, VarRef):
                        if local.get(actual.name) == UNKNOWN:
                            local[actual.name] = pt
                            actual.type = pt
            e.type = fn.return_type
            return fn.return_type
        if isinstance(e, UnaryOp):
            if e.op == 'not':
                self._infer_type_local(e.operand, local)
                e.type = BOOL; return BOOL
            if e.op == '-':
                t = self._infer_type_local(e.operand, local)
                r = FLOAT if t == FLOAT else INT
                e.type = r; return r
        if isinstance(e, BinaryOp):
            lt = self._infer_type_local(e.left, local)
            rt = self._infer_type_local(e.right, local)
            if e.op in ('==', '!=', '<', '>', '<=', '>='):
                e.type = BOOL; return BOOL
            if e.op in ('and', 'or'):
                e.type = BOOL; return BOOL
            if e.op == '+':
                # 任何一侧是字符串或动态值 → 字符串拼接
                if lt in (STRING, ANY) or rt in (STRING, ANY):
                    self._promote_to_string(e.left, local)
                    self._promote_to_string(e.right, local)
                    e.type = STRING; return STRING
                if lt == FLOAT or rt == FLOAT:
                    e.type = FLOAT; return FLOAT
                e.type = INT; return INT
            if e.op in ('-', '*', '/', '%'):
                if lt in (FLOAT, ANY) or rt in (FLOAT, ANY):
                    e.type = FLOAT; return FLOAT
                e.type = INT; return INT
        e.type = UNKNOWN
        return UNKNOWN

    def _promote_to_string(self, e, local):
        if isinstance(e, VarRef):
            if e.name in local and local[e.name] == UNKNOWN:
                local[e.name] = STRING
                e.type = STRING

    def _promote_to_any(self, e, local):
        if isinstance(e, VarRef):
            if e.name in local and local[e.name] == UNKNOWN:
                # 延后落地：等整个函数推完，避免把已定成 int 的参数改成 any
                self._any_pending.append((local, e.name))
                e.type = ANY

    # ---------- 函数体检查 ----------

    def _check_func_body(self, fn: FuncDef):
        local = {}
        for p in fn.params:
            local[p] = fn.param_types.get(p, UNKNOWN)
        for s in fn.body:
            self._scan_locals(s, local)
        for s in fn.body:
            self._check_stmt_in_func(s, fn, local)

    def _scan_locals(self, s, local):
        if isinstance(s, SetStmt):
            if not s.field and s.var not in local:
                local[s.var] = UNKNOWN
        elif isinstance(s, IfStmt):
            for x in s.then: self._scan_locals(x, local)
            for x in s.else_: self._scan_locals(x, local)
        elif isinstance(s, (RepeatStmt, ForStmt)):
            if isinstance(s, ForStmt) and s.var not in local:
                local[s.var] = UNKNOWN
            for x in s.body: self._scan_locals(x, local)
        elif isinstance(s, WhileStmt):
            for x in s.body: self._scan_locals(x, local)
        elif isinstance(s, TryStmt):
            for x in s.body: self._scan_locals(x, local)
            for x in s.catch_body: self._scan_locals(x, local)

    def _check_stmt_in_func(self, s, fn, local):
        if isinstance(s, SetStmt):
            if s.field:
                if s.var not in local:
                    self._error(f'变量 {s.var!r} 未定义', s.line, s.col)
                else:
                    tname = local[s.var]
                    names = [fn2 for fn2, _t in self.obj_types.get(tname, [])]
                    if tname not in self.obj_types:
                        self._error(
                            f'不能给 {s.var!r} 设置字段：它不是 type 变量',
                            s.line, s.col)
                    elif s.field not in names:
                        self._error(
                            f'类型 {tname!r} 没有字段 {s.field!r}'
                            f'（可用：{", ".join(names) or "无"}）',
                            s.line, s.col)
            self._check_expr_in_func(s.expr, local, s.line, s.col)
        elif isinstance(s, ReturnStmt):
            if s.expr:
                self._check_expr_in_func(s.expr, local, s.line, s.col)
        elif isinstance(s, ToastStmt):
            if isinstance(s.expr, StringLit):
                for m in TEMPLATE_VAR_RE.finditer(s.expr.value):
                    name = m.group(1)
                    if name in EVENT_SPECIAL_VARS: continue
                    if name not in local and not self.symbols.is_defined(name):
                        self._error(f'模板中的变量 {name!r} 未定义', s.line, s.col)
            else:
                self._check_expr_in_func(s.expr, local, s.line, s.col)
        elif isinstance(s, ExprStmt):
            self._check_expr_in_func(s.expr, local, s.line, s.col)
        elif isinstance(s, GotoStmt):
            if s.page not in self.page_names:
                avail = ', '.join(sorted(self.page_names)) or '(无)'
                self._error(f'goto 目标 {s.page!r} 不存在（可用：{avail}）',
                            s.line, s.col)
        elif isinstance(s, IfStmt):
            self._check_expr_in_func(s.cond, local, s.line, s.col)
            for x in s.then: self._check_stmt_in_func(x, fn, local)
            for x in s.else_: self._check_stmt_in_func(x, fn, local)
        elif isinstance(s, RepeatStmt):
            self._check_expr_in_func(s.count, local, s.line, s.col)
            for x in s.body: self._check_stmt_in_func(x, fn, local)
        elif isinstance(s, ForStmt):
            self._check_expr_in_func(s.list_expr, local, s.line, s.col)
            local[s.var] = UNKNOWN
            for x in s.body: self._check_stmt_in_func(x, fn, local)
        elif isinstance(s, WhileStmt):
            self._check_expr_in_func(s.cond, local, s.line, s.col)
            for x in s.body: self._check_stmt_in_func(x, fn, local)
        elif isinstance(s, TryStmt):
            for x in s.body: self._check_stmt_in_func(x, fn, local)
            if s.catch_var:
                self._check_reserved_name(s.catch_var, s.line, s.col)
                if s.catch_var in local or self.symbols.is_defined(s.catch_var):
                    self._error(
                        f'catch 的变量名 {s.catch_var!r} 与已有变量重名，请换一个名字',
                        s.line, s.col)
            inner = dict(local)
            if s.catch_var:
                inner[s.catch_var] = STRING
            for x in s.catch_body:
                self._check_stmt_in_func(x, fn, inner)

    def _check_expr_in_func(self, e, local, line, col):
        if e is None: return
        if isinstance(e, VarRef):
            if e.name in local: return
            if e.name in EVENT_SPECIAL_VARS: return
            if not self.symbols.is_defined(e.name):
                self._error(f'变量 {e.name!r} 未定义', line, col)
        elif isinstance(e, AwaitExpr):
            self._error(
                f'await 不能用在函数里。请把 await 写在事件处理器（when ...）中。',
                line, col)
        elif isinstance(e, GetExpr):
            self._error(
                f'{e.method.lower()} 需要配合 await 使用，'
                f'例如：set x = await {e.method.lower()} "url"',
                line, col)
        elif isinstance(e, CallExpr):
            if e.name in BUILTIN_FUNCS:
                rng = BUILTIN_FUNCS[e.name][0]
                if not (rng[0] <= len(e.args) <= rng[1]):
                    self._error(
                        f'内置函数 {e.name!r} 需要 {rng[0]}-{rng[1]} 个参数，'
                        f'实际给了 {len(e.args)} 个', line, col)
                self._check_permission_arg(e, line, col)
                skip_first = e.name in BUILTIN_LIST_ARG
                for i, a in enumerate(e.args):
                    if skip_first and i == 0:
                        continue
                    self._check_expr_in_func(a, local, line, col)
                return
            elif e.name not in self.functions:
                self._error(f'函数 {e.name!r} 未定义', line, col)
            else:
                self._check_visibility(e.name, line, col)
                target = self.functions[e.name]
                if len(e.args) != len(target.params):
                    self._error(
                        f'函数 {e.name!r} 期望 {len(target.params)} 个参数，'
                        f'实际给了 {len(e.args)} 个', line, col)
            for a in e.args:
                self._check_expr_in_func(a, local, line, col)
        elif isinstance(e, BinaryOp):
            self._check_expr_in_func(e.left, local, line, col)
            self._check_expr_in_func(e.right, local, line, col)
        elif isinstance(e, UnaryOp):
            self._check_expr_in_func(e.operand, local, line, col)
        elif isinstance(e, IndexExpr):
            self._check_expr_in_func(e.obj, local, line, col)
            self._check_expr_in_func(e.index, local, line, col)
        elif isinstance(e, ListLit):
            for a in e.items:
                self._check_expr_in_func(a, local, line, col)
        elif isinstance(e, MapLit):
            for k, v in e.pairs:
                self._check_expr_in_func(k, local, line, col)
                self._check_expr_in_func(v, local, line, col)
        elif isinstance(e, ObjectLit):
            self._check_object_lit(e, line, col)
            for _k, v in e.pairs:
                self._check_expr_in_func(v, local, line, col)
        elif isinstance(e, FieldAccess):
            self._check_expr_in_func(e.obj, local, line, col)

    # ---------- 全局表达式类型推断 ----------

    def _infer_type(self, expr, local) -> str:
        if expr is None: return UNKNOWN
        if isinstance(expr, NumberLit):
            t = FLOAT if '.' in expr.value else INT
            expr.type = t; return t
        if isinstance(expr, StringLit):
            expr.type = STRING; return STRING
        if isinstance(expr, BoolLit):
            expr.type = BOOL; return BOOL
        if isinstance(expr, VarRef):
            if expr.name == 'value':
                expr.type = UNKNOWN; return UNKNOWN
            info = self.symbols.vars.get(expr.name)
            if info is None:
                expr.type = UNKNOWN; return UNKNOWN
            expr.type = info[2]
            return info[2]
        if isinstance(expr, GetExpr):
            self._infer_type(expr.url, local)
            self._infer_type(expr.body, local)
            for k, v in expr.headers:
                self._infer_type(k, local)
                self._infer_type(v, local)
            expr.type = STRING
            return STRING
        if isinstance(expr, AwaitExpr):
            t = self._infer_type(expr.inner, local)
            expr.type = t
            return t
        if isinstance(expr, IndexExpr):
            self._infer_type(expr.obj, local)
            self._infer_type(expr.index, local)
            expr.type = ANY
            return ANY
        if isinstance(expr, ListLit):
            for a in expr.items:
                self._infer_type(a, local)
            expr.type = LIST
            return LIST
        if isinstance(expr, MapLit):
            for k, v in expr.pairs:
                self._infer_type(k, local)
                self._infer_type(v, local)
            expr.type = MAP
            return MAP
        if isinstance(expr, ObjectLit):
            fields = self.obj_types.get(expr.type_name)
            if fields is None:
                expr.type = ANY
                return ANY
            known = {fn for fn, _ft in fields}
            for key, value in expr.pairs:
                self._infer_type(value, local)
                if key not in known:
                    known.add(key)
            expr.type = expr.type_name
            return expr.type_name
        if isinstance(expr, FieldAccess):
            self._infer_type(expr.obj, local)
            owner = self._field_owner(expr.obj, expr.name)
            if owner is None:
                expr.type = ANY
                return ANY
            expr.owner = owner[0]
            expr.type = owner[1]
            return owner[1]
        if isinstance(expr, CallExpr):
            if expr.name in BUILTIN_FUNCS:
                for a in expr.args:
                    self._infer_type(a, local)
                expr.type = BUILTIN_FUNCS[expr.name][1]
                return expr.type
            fn = self.functions.get(expr.name)
            if fn is None:
                expr.type = UNKNOWN; return UNKNOWN
            for a in expr.args:
                self._infer_type(a, local)
            expr.type = fn.return_type
            return fn.return_type
        if isinstance(expr, UnaryOp):
            if expr.op == 'not':
                self._infer_type(expr.operand, local)
                expr.type = BOOL; return BOOL
            if expr.op == '-':
                t = self._infer_type(expr.operand, local)
                r = FLOAT if t == FLOAT else INT
                expr.type = r; return r
        if isinstance(expr, BinaryOp):
            lt = self._infer_type(expr.left, local)
            rt = self._infer_type(expr.right, local)
            if expr.op in ('==', '!=', '<', '>', '<=', '>='):
                expr.type = BOOL; return BOOL
            if expr.op in ('and', 'or'):
                expr.type = BOOL; return BOOL
            if expr.op == '+':
                if lt in (STRING, ANY) or rt in (STRING, ANY):
                    t = STRING
                elif lt == FLOAT or rt == FLOAT:
                    t = FLOAT
                else:
                    t = INT
                expr.type = t; return t
            if expr.op in ('-', '*', '/', '%'):
                t = FLOAT if (lt in (FLOAT, ANY) or rt in (FLOAT, ANY)) else INT
                expr.type = t; return t
        expr.type = UNKNOWN
        return UNKNOWN

    # ---------- 组件检查 ----------

    def _check_widget_or_for(self, w):
        if isinstance(w, ForWidget):
            self._check_expr_refs(w.list_expr, w.line, w.col)
            for c in w.body:
                self._check_widget_or_for_with_var(c, w.var)
            return
        self._check_widget_or_for_with_var(w, None)

    def _check_widget_or_for_with_var(self, w, loop_var):
        if isinstance(w, ForWidget):
            for c in w.body:
                self._check_widget_or_for_with_var(c, w.var)
            return

        for s in w.preludes:
            self._check_stmt(s, extra_vars={loop_var} if loop_var else None)

        if w.type not in WIDGET_PROPS:
            self._error(f'未知组件类型 {w.type!r}', w.line, w.col)
        else:
            allowed = WIDGET_PROPS[w.type]
            for key in w.props:
                if key not in allowed:
                    self._error(
                        f'{w.type} 不支持属性 {key!r}', w.line, w.col)

        for key, val in w.props.items():
            expected = PROP_TYPES.get(key)
            if expected == 'color':
                if not (isinstance(val, str) and val.startswith('#')
                        and 3 <= len(val) - 1 <= 8):
                    self._error(f'属性 {key!r} 需要颜色值', w.line, w.col)
            elif expected == 'number':
                if not (isinstance(val, str) and val.replace('.', '', 1).isdigit()):
                    self._error(f'属性 {key!r} 需要数字', w.line, w.col)
            elif expected == 'size':
                ok = (isinstance(val, str) and
                      (val.replace('.', '', 1).isdigit() or
                       (val.endswith('%') and val[:-1].replace('.', '', 1).isdigit())))
                if not ok:
                    self._error(f'属性 {key!r} 需要数字或百分比', w.line, w.col)
                elif isinstance(val, str) and val.endswith('%') and val != '100%':
                    self._error(
                        f'属性 {key!r} 目前只支持 100%（填满），'
                        f'按比例分布请用 weight', w.line, w.col)
            elif expected == 'ident':
                if not (isinstance(val, str) and re.match(r'^[A-Za-z_]\w*$', val)):
                    self._error(f'属性 {key!r} 需要合法标识符', w.line, w.col)
                elif key == 'go' and val not in self.page_names:
                    self._error(
                        f'tab 的 go 指向不存在的页面 {val!r}'
                        f'（可用：{", ".join(sorted(self.page_names))}）',
                        w.line, w.col)
            elif expected == 'align':
                if not (isinstance(val, str) and val in ALLOWED_ALIGN):
                    self._error(
                        f'属性 {key!r} 需要 {" / ".join(sorted(ALLOWED_ALIGN))} 之一',
                        w.line, w.col)
            elif expected == 'scale':
                if not (isinstance(val, str) and val in ALLOWED_SCALE):
                    self._error(
                        f'属性 {key!r} 需要 {" / ".join(sorted(ALLOWED_SCALE))} 之一',
                        w.line, w.col)
            elif expected == 'url':
                if not (isinstance(val, str)
                        and val.startswith(('http://', 'https://'))):
                    self._error(
                        f'属性 {key!r} 需要以 http:// 或 https:// 开头的图片地址',
                        w.line, w.col)
            elif expected == 'srcspec':
                ok = (isinstance(val, str) and
                      ('{' in val or
                       val.startswith(('http://', 'https://',
                                       'content://', 'file://'))))
                if not ok:
                    self._error(
                        f'属性 {key!r} 需要 http(s):// 图片地址、content:// 本地图片，'
                        f'或含 {{变量}} 的模板', w.line, w.col)
                elif '{' in val and loop_var:
                    self._error(
                        f'循环里的 image 暂不支持模板 {key!r}，请先赋值再用静态地址',
                        w.line, w.col)

        if w.text:
            for m in TEMPLATE_VAR_RE.finditer(w.text):
                name = m.group(1)
                if name in EVENT_SPECIAL_VARS: continue
                if loop_var and name == loop_var: continue
                if not self.symbols.is_defined(name):
                    self._error(f'模板中的变量 {name!r} 未定义', w.line, w.col)

        for ev, stmts in w.events.items():
            if ev not in ALLOWED_EVENTS:
                self._error(f'未知事件 {ev!r}', w.line, w.col)
            elif w.type in WIDGET_EVENTS and ev not in WIDGET_EVENTS[w.type]:
                supported = ', '.join(sorted(WIDGET_EVENTS[w.type]))
                self._error(
                    f'{w.type} 不支持事件 {ev!r}（支持：{supported}）',
                    w.line, w.col)
            self._in_event = True
            for s in stmts:
                self._check_stmt(s)
            self._in_event = False

        # 定时器：when tick 必须配 every / after
        if ('tick' in w.events and 'every' not in w.props
                and 'after' not in w.props):
            self._error(
                'when tick 需要配合 every（每 N 毫秒）或 after（N 毫秒后一次）属性',
                w.line, w.col)

        if w.type == 'tab' and getattr(w, 'parent_type', '') != 'tabbar':
            self._error('tab 只能放在 tabbar 里', w.line, w.col)

        for c in w.children:
            self._check_widget_or_for_with_var(c, loop_var)

    def _check_page_events(self, page):
        """页面级事件：目前只支持 refresh（下拉刷新）。"""
        for ev, stmts in getattr(page, 'events', {}).items():
            if ev != 'refresh':
                self._error(
                    f'页面级只支持 when refresh（下拉刷新），不支持 {ev!r}',
                    page.line, page.col)
                continue
            self._in_event = True
            for s in stmts:
                self._check_stmt(s)
            self._in_event = False

    def _check_stmt(self, stmt, extra_vars=None):
        ev = extra_vars or set()
        if isinstance(stmt, SetStmt):
            if stmt.field:
                self._check_field_write(stmt, stmt.line, stmt.col)
            self._check_expr_refs(stmt.expr, stmt.line, stmt.col, ev)
        elif isinstance(stmt, ToastStmt):
            if isinstance(stmt.expr, StringLit):
                for m in TEMPLATE_VAR_RE.finditer(stmt.expr.value):
                    name = m.group(1)
                    if name in EVENT_SPECIAL_VARS: continue
                    if name in ev: continue
                    if not self.symbols.is_defined(name):
                        self._error(f'模板中的变量 {name!r} 未定义',
                                    stmt.line, stmt.col)
            elif stmt.expr:
                self._check_expr_refs(stmt.expr, stmt.line, stmt.col, ev)
        elif isinstance(stmt, ExprStmt):
            self._check_expr_refs(stmt.expr, stmt.line, stmt.col, ev)
        elif isinstance(stmt, ReturnStmt):
            if stmt.expr:
                self._check_expr_refs(stmt.expr, stmt.line, stmt.col, ev)
        elif isinstance(stmt, GotoStmt):
            if stmt.page not in self.page_names:
                avail = ', '.join(sorted(self.page_names)) or '(无)'
                self._error(f'goto 目标页面 {stmt.page!r} 不存在（可用：{avail}）',
                            stmt.line, stmt.col)
        elif isinstance(stmt, IfStmt):
            self._check_expr_refs(stmt.cond, stmt.line, stmt.col, ev)
            for s in stmt.then: self._check_stmt(s, ev)
            for s in stmt.else_: self._check_stmt(s, ev)
        elif isinstance(stmt, RepeatStmt):
            self._check_expr_refs(stmt.count, stmt.line, stmt.col, ev)
            for s in stmt.body: self._check_stmt(s, ev)
        elif isinstance(stmt, ForStmt):
            self._check_expr_refs(stmt.list_expr, stmt.line, stmt.col, ev)
            new_ev = set(ev); new_ev.add(stmt.var)
            for s in stmt.body: self._check_stmt(s, new_ev)
        elif isinstance(stmt, WhileStmt):
            self._check_expr_refs(stmt.cond, stmt.line, stmt.col, ev)
            for s in stmt.body: self._check_stmt(s, ev)
        elif isinstance(stmt, TryStmt):
            for s in stmt.body: self._check_stmt(s, ev)
            if stmt.catch_var:
                self._check_reserved_name(stmt.catch_var, stmt.line, stmt.col)
                if self.symbols.is_defined(stmt.catch_var):
                    self._error(
                        f'catch 的变量名 {stmt.catch_var!r} 与已有变量重名，请换一个名字',
                        stmt.line, stmt.col)
            inner_ev = set(ev)
            if stmt.catch_var:
                inner_ev.add(stmt.catch_var)
            for s in stmt.catch_body: self._check_stmt(s, inner_ev)

    def _check_expr_refs(self, expr, line, col, extra_vars=None):
        if expr is None: return
        ev = extra_vars or set()
        for name in self._vars_in_expr(expr):
            if name in EVENT_SPECIAL_VARS: continue
            if name in RESERVED_IDENTS: continue
            if name in ev: continue
            if not self.symbols.is_defined(name):
                self._error(f'变量 {name!r} 未定义', line, col)
        self._check_calls(expr, line, col)
        self._infer_type(expr, None)

    def _check_calls(self, e, line, col):
        if e is None: return
        if isinstance(e, GetExpr):
            # get/post 必须包在 await 里
            if not self._in_event:
                self._error(
                    f'{e.method.lower()} 只能用在事件处理器里', line, col)
            self._check_calls(e.url, line, col)
            self._check_calls(e.body, line, col)
            for k, v in e.headers:
                self._check_calls(k, line, col)
                self._check_calls(v, line, col)
        elif isinstance(e, AwaitExpr):
            if not self._in_event:
                self._error(f'await 只能用在事件处理器里', line, col)
            self._check_calls(e.inner, line, col)
        elif isinstance(e, CallExpr):
            if e.name in BUILTIN_FUNCS:
                rng = BUILTIN_FUNCS[e.name][0]
                if not (rng[0] <= len(e.args) <= rng[1]):
                    self._error(
                        f'内置函数 {e.name!r} 需要 {rng[0]}-{rng[1]} 个参数，'
                        f'实际给了 {len(e.args)} 个', line, col)
                self._check_permission_arg(e, line, col)
                skip_first = e.name in BUILTIN_LIST_ARG
                for i, a in enumerate(e.args):
                    if skip_first and i == 0:
                        continue
                    self._check_calls(a, line, col)
                return
            elif e.name not in self.functions:
                self._error(f'函数 {e.name!r} 未定义', line, col)
            else:
                self._check_visibility(e.name, line, col)
                target = self.functions[e.name]
                if len(e.args) != len(target.params):
                    self._error(
                        f'函数 {e.name!r} 期望 {len(target.params)} 个参数，'
                        f'实际给了 {len(e.args)} 个', line, col)
            for a in e.args:
                self._check_calls(a, line, col)
        elif isinstance(e, BinaryOp):
            self._check_calls(e.left, line, col)
            self._check_calls(e.right, line, col)
        elif isinstance(e, UnaryOp):
            self._check_calls(e.operand, line, col)
        elif isinstance(e, IndexExpr):
            self._check_calls(e.obj, line, col)
            self._check_calls(e.index, line, col)
        elif isinstance(e, ListLit):
            for a in e.items:
                self._check_calls(a, line, col)
        elif isinstance(e, MapLit):
            for k, v in e.pairs:
                self._check_calls(k, line, col)
                self._check_calls(v, line, col)
        elif isinstance(e, ObjectLit):
            self._check_object_lit(e, line, col)
            for _k, v in e.pairs:
                self._check_calls(v, line, col)
        elif isinstance(e, FieldAccess):
            self._check_calls(e.obj, line, col)

    def _vars_in_expr(self, expr) -> set:
        out = set()
        self._walk_expr(expr, out)
        return out

    def _walk_expr(self, e, out):
        if e is None: return
        if isinstance(e, VarRef):
            out.add(e.name)
        elif isinstance(e, BinaryOp):
            self._walk_expr(e.left, out); self._walk_expr(e.right, out)
        elif isinstance(e, UnaryOp):
            self._walk_expr(e.operand, out)
        elif isinstance(e, CallExpr):
            if e.name == 'permission' and e.args and isinstance(e.args[0], StringLit):
                self.permissions.add(e.args[0].value)
            elif e.name == 'notify':
                self.permissions.add('notification')
            elif e.name == 'take_photo':
                self.permissions.add('camera')
            elif e.name == 'vibrate':
                self.permissions.add('vibrate')
            for a in e.args:
                self._walk_expr(a, out)
        elif isinstance(e, AwaitExpr):
            self._walk_expr(e.inner, out)
        elif isinstance(e, GetExpr):
            self._walk_expr(e.url, out)
            self._walk_expr(e.body, out)
            for k, v in e.headers:
                self._walk_expr(k, out)
                self._walk_expr(v, out)
        elif isinstance(e, IndexExpr):
            self._walk_expr(e.obj, out)
            self._walk_expr(e.index, out)
        elif isinstance(e, ListLit):
            for a in e.items:
                self._walk_expr(a, out)
        elif isinstance(e, MapLit):
            for k, v in e.pairs:
                self._walk_expr(k, out)
                self._walk_expr(v, out)
        elif isinstance(e, ObjectLit):
            for _k, v in e.pairs:
                self._walk_expr(v, out)
        elif isinstance(e, FieldAccess):
            self._walk_expr(e.obj, out)

    # ---------- 诊断 ----------

    def _error(self, msg, line, col):
        self.diags.append(self._make_diag('error', msg, line, col))

    def _warn(self, msg, line, col):
        self.diags.append(self._make_diag('warning', msg, line, col))

    def _make_diag(self, severity, msg, line, col):
        src = self.lines[line - 1] if 1 <= line <= len(self.lines) else ''
        filename = self.filename
        local_line = line
        if self.source_map:
            filename, local_line = map_line(self.source_map, line,
                                            self.filename)
        return Diagnostic(
            severity=severity, message=msg, line=local_line, col=col,
            filename=filename, source_line=src)