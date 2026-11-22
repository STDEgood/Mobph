"""AST → IR。"""

import re
from ..parser.ast import (
    Program, FuncDef, Widget, ForWidget,
    SetStmt, ToastStmt, GotoStmt, ReturnStmt, ExprStmt,
    IfStmt, RepeatStmt, ForStmt, WhileStmt, TryStmt,
)
from ..parser.expr import (Expr, CallExpr, VarRef, AwaitExpr, GetExpr,
                           IndexExpr, ListLit, MapLit, ObjectLit, FieldAccess)
from .nodes import (IRProgram, IRPage, IRWidget, IRForWidget,
                     IRStmt, IRVar, IRFunc)


TEMPLATE_VAR_RE = re.compile(r'\{([A-Za-z_]\w*)\}')

BUILTIN_LIST_FIRST_ARG = {'append', 'remove', 'set_at', 'clear'}


def _java_init_for_type(t: str) -> str:
    if t == 'string':
        return '""'
    if t == 'bool':
        return 'false'
    if t == 'list':
        return 'new ArrayList<Object>()'
    if t == 'map':
        return 'new java.util.HashMap<String, Object>()'
    if t == 'float':
        return '0.0'
    if t == 'any':
        return '""'
    if t in BUILTIN_TYPE_NAMES:
        return '0'
    # 自定义类型：生成一个空的嵌套类实例
    return f'new MO_{t}()'


BUILTIN_TYPE_NAMES = {'int', 'float', 'string', 'bool', 'list', 'map', 'any'}


class _Builder:
    def __init__(self, program: Program, filename: str):
        self.program = program
        self.filename = filename
        self.next_id = 1
        self.vars: dict = {}

    def _nid(self) -> int:
        i = self.next_id
        self.next_id += 1
        return i

    def build(self) -> IRProgram:
        for page in self.program.pages:
            for w in page.children:
                self._collect_vars_widget(w)
            for stmts in getattr(page, 'events', {}).values():
                for s in stmts:
                    self._collect_vars_stmt(s)
        for fn in self.program.functions:
            # 函数体里的表达式仍可能引用全局变量（例如 append(items, x)），
            # 但函数内 `set` 出来的名字是局部变量，不能登记成全局。
            for s in fn.body:
                self._collect_only_exprs(s)

        out = IRProgram(
            platform=self.program.platform,
            app_name=self.program.app_name or 'App',
            title=self.program.title or self.program.app_name or 'App',
            icon=self.program.icon,
            permissions=list(getattr(self.program, 'permissions', []) or []),
            strings=dict(getattr(self.program, 'strings', {}) or {}),
            types=dict(getattr(self.program, 'types', {}) or {}),
            filename=self.filename,
        )

        for name, (t, _l, _c) in self.vars.items():
            out.variables.append(IRVar(
                name=name, type=t, init=_java_init_for_type(t),
            ))

        for fn in self.program.functions:
            irf = IRFunc(
                name=fn.name,
                params=list(fn.params),
                param_types=dict(fn.param_types),
                return_type=fn.return_type,
                body=[self._build_stmt(s) for s in fn.body],
            )
            out.functions.append(irf)

        for page in self.program.pages:
            ip = IRPage(name=page.name,
                        events={k: [self._build_stmt(s) for s in v]
                                for k, v in getattr(page, 'events', {}).items()})
            for w in page.children:
                ip.children.append(self._build_widget_or_for(w))
            out.pages.append(ip)

        return out

    def _collect_vars_widget(self, w):
        if isinstance(w, ForWidget):
            # for x in 未定义的列表：按列表自动定义（与语义层的预扫描保持一致）
            if (isinstance(w.list_expr, VarRef)
                    and w.list_expr.name not in self.vars):
                self._register_var(w.list_expr.name, 'list', w.line, w.col)
            self._collect_vars_expr(w.list_expr)
            for c in w.body:
                self._collect_vars_widget(c)
            return
        for s in w.preludes:
            self._collect_vars_stmt(s)
        if 'bind' in w.props and isinstance(w.props['bind'], str):
            t = 'bool' if w.type in ('switch', 'checkbox') else 'string'
            self._register_var(w.props['bind'], t, w.line, w.col)
        for stmts in w.events.values():
            for s in stmts:
                self._collect_vars_stmt(s)
        for c in w.children:
            self._collect_vars_widget(c)

    def _collect_vars_stmt(self, s):
        if isinstance(s, SetStmt):
            if not s.field:
                t = self._expr_type(s.expr)
                self._register_var(s.var, t, s.line, s.col)
            self._collect_vars_expr(s.expr)
        elif isinstance(s, IfStmt):
            for x in s.then: self._collect_vars_stmt(x)
            for x in s.else_: self._collect_vars_stmt(x)
        elif isinstance(s, RepeatStmt):
            for x in s.body: self._collect_vars_stmt(x)
        elif isinstance(s, ForStmt):
            self._collect_vars_expr(s.list_expr)
            for x in s.body: self._collect_vars_stmt(x)
        elif isinstance(s, WhileStmt):
            self._collect_vars_expr(s.cond)
            for x in s.body: self._collect_vars_stmt(x)
        elif isinstance(s, TryStmt):
            for x in s.body: self._collect_vars_stmt(x)
            for x in s.catch_body: self._collect_vars_stmt(x)
        elif isinstance(s, ExprStmt):
            self._collect_vars_expr(s.expr)
        elif isinstance(s, ToastStmt):
            self._collect_vars_expr(s.expr)
        elif isinstance(s, ReturnStmt):
            self._collect_vars_expr(s.expr)

    def _collect_only_exprs(self, s):
        """只收集表达式里引用的全局变量，不把 `set` 目标登记为全局。"""
        if isinstance(s, SetStmt):
            self._collect_vars_expr(s.expr)
        elif isinstance(s, IfStmt):
            self._collect_vars_expr(s.cond)
            for x in s.then: self._collect_only_exprs(x)
            for x in s.else_: self._collect_only_exprs(x)
        elif isinstance(s, RepeatStmt):
            self._collect_vars_expr(s.count)
            for x in s.body: self._collect_only_exprs(x)
        elif isinstance(s, ForStmt):
            self._collect_vars_expr(s.list_expr)
            for x in s.body: self._collect_only_exprs(x)
        elif isinstance(s, WhileStmt):
            self._collect_vars_expr(s.cond)
            for x in s.body: self._collect_only_exprs(x)
        elif isinstance(s, TryStmt):
            for x in s.body: self._collect_only_exprs(x)
            for x in s.catch_body: self._collect_only_exprs(x)
        elif isinstance(s, ExprStmt):
            self._collect_vars_expr(s.expr)
        elif isinstance(s, ToastStmt):
            self._collect_vars_expr(s.expr)
        elif isinstance(s, ReturnStmt):
            self._collect_vars_expr(s.expr)

    def _collect_vars_expr(self, e):
        if e is None:
            return
        if isinstance(e, CallExpr):
            if e.name in BUILTIN_LIST_FIRST_ARG and e.args:
                first = e.args[0]
                if isinstance(first, VarRef):
                    if first.name not in self.vars:
                        self.vars[first.name] = ('list', 0, 0)
            for a in e.args:
                self._collect_vars_expr(a)
        elif isinstance(e, AwaitExpr):
            self._collect_vars_expr(e.inner)
        elif isinstance(e, GetExpr):
            self._collect_vars_expr(e.url)
            self._collect_vars_expr(e.body)
            for k, v in e.headers:
                self._collect_vars_expr(k)
                self._collect_vars_expr(v)
        elif isinstance(e, IndexExpr):
            self._collect_vars_expr(e.obj)
            self._collect_vars_expr(e.index)
        elif isinstance(e, ListLit):
            for a in e.items:
                self._collect_vars_expr(a)
        elif isinstance(e, MapLit):
            for k, v in e.pairs:
                self._collect_vars_expr(k)
                self._collect_vars_expr(v)
        elif isinstance(e, ObjectLit):
            for _k, v in e.pairs:
                self._collect_vars_expr(v)
        elif isinstance(e, FieldAccess):
            self._collect_vars_expr(e.obj)

    def _register_var(self, name, t, line, col):
        if name in self.vars:
            return
        if t == '?':
            t = 'int'
        self.vars[name] = (t, line, col)

    def _expr_type(self, expr: Expr) -> str:
        if expr is None:
            return '?'
        t = getattr(expr, 'type', None)
        if t:
            return t
        cls = type(expr).__name__
        if cls == 'NumberLit': return 'int'
        if cls == 'StringLit': return 'string'
        if cls == 'BoolLit': return 'bool'
        if cls == 'GetExpr': return 'string'
        if cls == 'AwaitExpr': return self._expr_type(expr.inner)
        if cls == 'ObjectLit':
            return getattr(expr, 'type_name', 'any')
        return 'int'

    def _build_widget_or_for(self, w):
        if isinstance(w, ForWidget):
            return self._build_for_widget(w)
        return self._build_widget(w)

    def _build_for_widget(self, fw: ForWidget) -> IRForWidget:
        ir = IRForWidget(
            id=self._nid(),
            var=fw.var,
            list_expr=fw.list_expr,
            line=fw.line, col=fw.col,
        )
        for c in fw.body:
            ir.body.append(self._build_widget_or_for(c))
        return ir

    def _build_widget(self, w: Widget) -> IRWidget:
        iw = IRWidget(
            id=self._nid(),
            type=w.type,
            text=w.text,
            props=dict(w.props),
            line=w.line, col=w.col,
        )
        if w.text and TEMPLATE_VAR_RE.search(w.text):
            iw.text_template = w.text
        iw.preludes = [self._build_stmt(s) for s in w.preludes]
        for c in w.children:
            iw.children.append(self._build_widget_or_for(c))
        for ev, stmts in w.events.items():
            iw.handlers[ev] = [self._build_stmt(s) for s in stmts]
        return iw

    def _build_stmt(self, s) -> IRStmt:
        if isinstance(s, SetStmt):
            return IRStmt(kind='set', args={'var': s.var, 'expr': s.expr,
                                            'field': s.field})
        if isinstance(s, ToastStmt):
            return IRStmt(kind='toast', args={'expr': s.expr})
        if isinstance(s, GotoStmt):
            return IRStmt(kind='goto', args={'page': s.page})
        if isinstance(s, ReturnStmt):
            return IRStmt(kind='return', args={'expr': s.expr})
        if isinstance(s, ExprStmt):
            return IRStmt(kind='expr', args={'expr': s.expr})
        if isinstance(s, IfStmt):
            return IRStmt(kind='if', args={'cond': s.cond},
                          then=[self._build_stmt(x) for x in s.then],
                          else_=[self._build_stmt(x) for x in s.else_])
        if isinstance(s, RepeatStmt):
            return IRStmt(kind='repeat', args={'count': s.count},
                          then=[self._build_stmt(x) for x in s.body])
        if isinstance(s, ForStmt):
            return IRStmt(kind='for',
                          args={'var': s.var, 'list': s.list_expr},
                          then=[self._build_stmt(x) for x in s.body])
        if isinstance(s, WhileStmt):
            return IRStmt(kind='while', args={'cond': s.cond},
                          then=[self._build_stmt(x) for x in s.body])
        if isinstance(s, TryStmt):
            return IRStmt(kind='try', args={'var': s.catch_var},
                          then=[self._build_stmt(x) for x in s.body],
                          else_=[self._build_stmt(x) for x in s.catch_body])
        raise ValueError(f'未知语句: {s!r}')


def build_ir(program: Program, filename: str = '<input>') -> IRProgram:
    return _Builder(program, filename).build()