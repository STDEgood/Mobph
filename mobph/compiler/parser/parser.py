"""递归下降解析器。"""

from .ast import (
    Program, FuncDef, Page, Widget, ForWidget,
    SetStmt, ToastStmt, GotoStmt, ReturnStmt, ExprStmt,
    IfStmt, RepeatStmt, ForStmt, WhileStmt, TryStmt,
)
from .expr import parse_expr, CallExpr, GetExpr, AwaitExpr
from ..lexer.token import (Tok, Token, WIDGET_TOKENS,
                            IDENT_VALUED_PROPS, PLATFORMS)
from ...diagnostics import Diagnostic, MobphError


BUILTIN_COMMANDS = {'append', 'remove', 'clear'}


class Parser:
    def __init__(self, tokens: list[Token], source: str, filename: str = '<input>',
                 fragment: bool = False):
        self.tokens = tokens
        self.pos = 0
        self.source = source
        self.filename = filename
        self.lines = source.split('\n')
        self.fragment = fragment      # 被 import 的文件片段：不要求平台前缀

    # ---------- 顶层 ----------

    def parse(self) -> Program:
        program = Program()
        if not self.fragment:
            # 第一个 token 必须是平台前缀
            first = self._peek()
            if first.type != Tok.IDENT or first.value not in PLATFORMS:
                if first.type in (Tok.KW_PAGE, Tok.KW_FUN, Tok.KW_IMPORT,
                                  Tok.KW_EXPORT, Tok.KW_TYPE, Tok.KW_STRINGS):
                    self._error(
                        '这个文件看起来是被 import 的模块（只有 page / fun / import），'
                        '不能单独编译。请编译引用它的主文件。', first)
                self._error(
                    f'文件开头必须指定平台。可用：{", ".join(sorted(PLATFORMS))}。\n'
                    f'例如：android app "我的应用"',
                    first)
            platform_tok = self._advance()
            program.platform = platform_tok.value

        while not self._check(Tok.EOF):
            if self._check(Tok.KW_APP):
                self._parse_app(program)
            elif self._check(Tok.KW_TITLE):
                self._parse_title(program)
            elif self._check(Tok.KW_IMPORT):
                tok = self._advance()
                path = self._expect(Tok.STRING, 'import 后需要字符串路径')
                alias = ''
                nxt = self._peek()
                if nxt and nxt.type == Tok.IDENT and nxt.value == 'as':
                    self._advance()
                    alias = self._expect(Tok.IDENT, 'as 后需要模块别名').value
                program.imports.append((path.value, alias))
                program.line = program.line or tok.line
                self._expect_newline()
            elif self._check(Tok.KW_STRINGS):
                self._parse_strings(program)
            elif self._check(Tok.KW_TYPE):
                self._parse_type(program)
            elif self._check(Tok.KW_EXPORT):
                self._advance()
                if self._check(Tok.KW_FUN):
                    fn = self._parse_func()
                    program.functions.append(fn)
                    program.exports.add(fn.name)
                elif self._check(Tok.KW_TYPE):
                    name = self._parse_type(program)
                    program.exports.add(name)
                else:
                    self._error('export 后面只能是 fun 或 type', self._peek())
            elif self._check(Tok.KW_FUN):
                program.functions.append(self._parse_func())
            elif self._check(Tok.KW_PAGE):
                program.pages.append(self._parse_page())
            else:
                self._error('顶层只能出现 app / title / import / strings / fun / page', self._peek())
        return program

    def _parse_strings(self, program: Program):
        """strings <语言> 块：每行 `键 "文案"`。"""
        self._expect(Tok.KW_STRINGS)
        lang = self._expect(Tok.IDENT, 'strings 后需要语言代码，例如 zh / en')
        self._expect_newline()
        self._expect(Tok.INDENT, 'strings 块必须缩进')
        table = program.strings.setdefault(lang.value, {})
        while not self._check(Tok.DEDENT) and not self._check(Tok.EOF):
            key = self._expect(Tok.IDENT, 'strings 块里每行是：键 "文案"')
            value = self._expect(Tok.STRING, '键后面需要字符串文案')
            self._expect_newline()
            table[key.value] = value.value
        self._expect(Tok.DEDENT)

    def _parse_app(self, program: Program):
        tok = self._expect(Tok.KW_APP)
        name = self._expect(Tok.STRING, 'app 后需要字符串名')
        program.app_name = name.value
        program.line = tok.line
        program.col = tok.col
        self._expect_newline()

        if self._check(Tok.INDENT):
            self._advance()
            while not self._check(Tok.DEDENT) and not self._check(Tok.EOF):
                if self._check(Tok.KW_ICON):
                    self._advance()
                    v = self._expect(Tok.STRING, 'icon 后需要字符串路径')
                    program.icon = v.value
                    self._expect_newline()
                elif self._check(Tok.KW_TITLE):
                    self._advance()
                    v = self._expect(Tok.STRING, 'title 后需要字符串')
                    program.title = v.value
                    self._expect_newline()
                else:
                    self._error('app 块内只能出现 icon / title', self._peek())
            self._expect(Tok.DEDENT)

    def _parse_title(self, program: Program):
        self._expect(Tok.KW_TITLE)
        title = self._expect(Tok.STRING, 'title 后需要字符串')
        program.title = title.value
        self._expect_newline()

    def _parse_func(self) -> FuncDef:
        tok = self._expect(Tok.KW_FUN)
        name = self._expect(Tok.IDENT, 'fun 后需要函数名')
        params = []
        if self._check(Tok.OP) and self._peek().value == '(':
            self._advance()
            if not (self._check(Tok.OP) and self._peek().value == ')'):
                p = self._expect(Tok.IDENT, '参数名')
                params.append(p.value)
                while self._check(Tok.OP) and self._peek().value == ',':
                    self._advance()
                    p = self._expect(Tok.IDENT, '参数名')
                    params.append(p.value)
            if not (self._check(Tok.OP) and self._peek().value == ')'):
                self._error('函数参数列表缺少右括号 )', self._peek())
            self._advance()
        else:
            self._error('fun 后需要参数列表', self._peek())

        self._expect_newline()
        self._expect(Tok.INDENT, 'fun 块必须缩进')

        body = []
        while not self._check(Tok.DEDENT) and not self._check(Tok.EOF):
            body.append(self._parse_stmt())

        self._expect(Tok.DEDENT)
        return FuncDef(name=name.value, params=params, body=body,
                       line=tok.line, col=tok.col)

    def _parse_page(self) -> Page:
        tok = self._expect(Tok.KW_PAGE)
        name = self._expect(Tok.IDENT, 'page 后需要页面标识符')
        self._expect_newline()
        self._expect(Tok.INDENT, 'page 块必须缩进')

        children = []
        events: dict = {}
        while not self._check(Tok.DEDENT) and not self._check(Tok.EOF):
            if self._check(Tok.KW_WHEN):
                ev_name, stmts = self._parse_event()
                events[ev_name] = stmts
            else:
                children.append(self._parse_widget_or_for())

        self._expect(Tok.DEDENT)
        return Page(name=name.value, children=children, events=events,
                    line=tok.line, col=tok.col)

    # ---------- 组件 / for ----------

    def _parse_widget_or_for(self):
        if self._check(Tok.KW_FOR):
            return self._parse_for_widget()
        return self._parse_widget()

    def _parse_for_widget(self) -> ForWidget:
        tok = self._expect(Tok.KW_FOR)
        var = self._expect(Tok.IDENT, 'for 后需要循环变量名')
        self._expect(Tok.KW_IN, "for 需要 'in'")
        src = self._collect_rest_of_line()
        self._expect_newline()
        list_expr = self._parse_expr_src(src, tok)

        self._expect(Tok.INDENT, 'for 块必须缩进')
        body = []
        while not self._check(Tok.DEDENT) and not self._check(Tok.EOF):
            body.append(self._parse_widget_or_for())
        self._expect(Tok.DEDENT)

        return ForWidget(var=var.value, list_expr=list_expr, body=body,
                         line=tok.line, col=tok.col)

    def _parse_widget(self) -> Widget:
        peek = self._peek()
        if peek.type not in WIDGET_TOKENS:
            names = '、'.join(t.name.replace('KW_', '').lower() for t in WIDGET_TOKENS)
            self._error(f'期望组件（{names}），但得到 {peek.raw!r}', peek)

        tok = self._advance()
        wtype = tok.raw.lower()

        text = None
        if self._check(Tok.STRING):
            text = self._advance().value

        props: dict = {}
        while not self._check(Tok.NEWLINE) and not self._check(Tok.EOF):
            key_tok = self._peek()
            if key_tok.type != Tok.IDENT:
                self._error(f'期望属性名，但得到 {key_tok.raw!r}', key_tok)
            self._advance()
            key = key_tok.value

            nxt = self._peek()
            if nxt.type in (Tok.STRING, Tok.NUMBER, Tok.COLOR):
                self._advance()
                props[key] = nxt.value
            elif key in IDENT_VALUED_PROPS and nxt.type == Tok.IDENT:
                self._advance()
                props[key] = nxt.value
            else:
                props[key] = True

        self._expect_newline()

        children: list = []
        events: dict = {}
        preludes: list = []
        if self._check(Tok.INDENT):
            self._advance()
            while not self._check(Tok.DEDENT) and not self._check(Tok.EOF):
                if self._check(Tok.KW_WHEN):
                    ev_name, stmts = self._parse_event()
                    events[ev_name] = stmts
                elif self._check(Tok.KW_SET):
                    preludes.append(self._parse_stmt())
                elif self._check(Tok.KW_FOR):
                    children.append(self._parse_for_widget())
                else:
                    children.append(self._parse_widget())
            self._expect(Tok.DEDENT)

        for c in children:
            # 记录父组件类型：tab 只能出现在 tabbar 里，检查要用
            try:
                c.parent_type = wtype
            except AttributeError:
                pass

        return Widget(type=wtype, text=text, props=props,
                      children=children, events=events, preludes=preludes,
                      line=tok.line, col=tok.col)

    def _parse_type(self, program: Program):
        """type Name 块：每行 `字段名 类型名`。"""
        self._expect(Tok.KW_TYPE)
        name = self._expect(Tok.IDENT, 'type 后需要类型名')
        self._expect_newline()
        self._expect(Tok.INDENT, 'type 块必须缩进')
        fields = []
        while not self._check(Tok.DEDENT) and not self._check(Tok.EOF):
            fname = self._peek()
            if fname.type != Tok.IDENT:
                self._error('type 块里每行是：字段名 类型名', fname)
            self._advance()
            ftype = self._peek()
            if ftype.type != Tok.IDENT:
                self._error(
                    f'{fname.raw!r} 后面需要类型名（int/float/string/bool/'
                    f'list/map/any 或自定义类型）', ftype)
            self._advance()
            self._expect_newline()
            fields.append((fname.value, ftype.value))
        self._expect(Tok.DEDENT)
        program.types[name.value] = fields
        return name.value

    def _parse_event(self):
        self._expect(Tok.KW_WHEN)
        name = self._expect(Tok.IDENT, 'when 后需要事件名')
        self._expect_newline()
        self._expect(Tok.INDENT, 'when 块必须缩进')
        stmts = []
        while not self._check(Tok.DEDENT) and not self._check(Tok.EOF):
            stmts.append(self._parse_stmt())
        self._expect(Tok.DEDENT)
        return name.value, stmts

    # ---------- 语句 ----------

    def _parse_stmt(self):
        if self._check(Tok.KW_SET):
            tok = self._advance()
            var = self._peek()
            if var.type != Tok.IDENT:
                if var.type in WIDGET_TOKENS or var.type.name.startswith('KW_'):
                    self._error(f'{var.raw!r} 是关键字，不能用作变量名', var)
            self._expect(Tok.IDENT, 'set 后需要变量名')
            field = ''
            if self._check(Tok.OP) and self._peek().value == '.':
                self._advance()
                field = self._expect(Tok.IDENT, "'.' 后需要字段名").value
            self._expect(Tok.OP, "set 语句需要 '='")
            src = self._collect_rest_of_line()
            self._expect_newline()
            expr = self._parse_expr_src(src, tok)
            return SetStmt(var=var.value, field=field, expr=expr,
                           line=tok.line, col=tok.col)

        if self._check(Tok.KW_TOAST):
            tok = self._advance()
            src = self._collect_rest_of_line()
            self._expect_newline()
            expr = self._parse_expr_src(src, tok)
            return ToastStmt(expr=expr, line=tok.line, col=tok.col)

        if self._check(Tok.KW_GOTO):
            tok = self._advance()
            page = self._advance()
            self._expect_newline()
            return GotoStmt(page=page.raw, line=tok.line, col=tok.col)

        if self._check(Tok.KW_RETURN):
            tok = self._advance()
            if self._check(Tok.NEWLINE):
                self._advance()
                return ReturnStmt(expr=None, line=tok.line, col=tok.col)
            src = self._collect_rest_of_line()
            self._expect_newline()
            expr = self._parse_expr_src(src, tok)
            return ReturnStmt(expr=expr, line=tok.line, col=tok.col)

        if self._check(Tok.KW_FOR):
            tok = self._advance()
            var = self._expect(Tok.IDENT, 'for 后需要循环变量名')
            self._expect(Tok.KW_IN, "for 需要 'in'")
            src = self._collect_rest_of_line()
            self._expect_newline()
            list_expr = self._parse_expr_src(src, tok)
            self._expect(Tok.INDENT, 'for 块必须缩进')
            body = []
            while not self._check(Tok.DEDENT) and not self._check(Tok.EOF):
                body.append(self._parse_stmt())
            self._expect(Tok.DEDENT)
            return ForStmt(var=var.value, list_expr=list_expr, body=body,
                           line=tok.line, col=tok.col)

        if self._check(Tok.KW_IF):
            tok = self._advance()
            src = self._collect_rest_of_line()
            self._expect_newline()
            cond = self._parse_expr_src(src, tok)
            self._expect(Tok.INDENT, 'if 块必须缩进')

            then_stmts = []
            while not self._check(Tok.DEDENT) and not self._check(Tok.EOF):
                then_stmts.append(self._parse_stmt())
            self._expect(Tok.DEDENT)

            else_stmts = []
            if self._check(Tok.KW_ELSE):
                self._advance()
                self._expect_newline()
                self._expect(Tok.INDENT, 'else 块必须缩进')
                while not self._check(Tok.DEDENT) and not self._check(Tok.EOF):
                    else_stmts.append(self._parse_stmt())
                self._expect(Tok.DEDENT)

            return IfStmt(cond=cond, then=then_stmts, else_=else_stmts,
                          line=tok.line, col=tok.col)

        if self._check(Tok.KW_REPEAT):
            tok = self._advance()
            src = self._collect_rest_of_line()
            self._expect_newline()
            count = self._parse_expr_src(src, tok)
            self._expect(Tok.INDENT, 'repeat 块必须缩进')
            body = []
            while not self._check(Tok.DEDENT) and not self._check(Tok.EOF):
                body.append(self._parse_stmt())
            self._expect(Tok.DEDENT)
            return RepeatStmt(count=count, body=body,
                              line=tok.line, col=tok.col)

        if self._check(Tok.KW_WHILE):
            tok = self._advance()
            src = self._collect_rest_of_line()
            self._expect_newline()
            cond = self._parse_expr_src(src, tok)
            self._expect(Tok.INDENT, 'while 块必须缩进')
            body = []
            while not self._check(Tok.DEDENT) and not self._check(Tok.EOF):
                body.append(self._parse_stmt())
            self._expect(Tok.DEDENT)
            return WhileStmt(cond=cond, body=body,
                             line=tok.line, col=tok.col)

        if self._check(Tok.KW_TRY):
            tok = self._advance()
            self._expect_newline()
            self._expect(Tok.INDENT, 'try 块必须缩进')
            body = []
            while not self._check(Tok.DEDENT) and not self._check(Tok.EOF):
                body.append(self._parse_stmt())
            self._expect(Tok.DEDENT)

            catch_var = ''
            catch_body = []
            if not self._check(Tok.KW_CATCH):
                self._error("try 后面必须跟 catch", tok)
            self._advance()
            if self._check(Tok.IDENT):
                catch_var = self._advance().value
            self._expect_newline()
            self._expect(Tok.INDENT, 'catch 块必须缩进')
            while not self._check(Tok.DEDENT) and not self._check(Tok.EOF):
                catch_body.append(self._parse_stmt())
            self._expect(Tok.DEDENT)
            return TryStmt(body=body, catch_var=catch_var,
                           catch_body=catch_body,
                           line=tok.line, col=tok.col)

        if self._check(Tok.IDENT):
            tok = self._peek()
            next_tok = self._peek(1)
            if (tok.value in BUILTIN_COMMANDS and
                    next_tok and next_tok.type != Tok.OP):
                return self._parse_builtin_command_stmt(tok)

            src = self._collect_rest_of_line()
            self._expect_newline()
            try:
                expr = parse_expr(src)
            except ValueError as e:
                self._error(f'无法识别的语句：{e}', tok)
            return ExprStmt(expr=expr, line=tok.line, col=tok.col)

        self._error(f'不认识的语句：{self._peek().raw!r}', self._peek())

    def _parse_builtin_command_stmt(self, tok: Token):
        self._advance()
        name = tok.value

        all_tokens = []
        while not self._check(Tok.NEWLINE) and not self._check(Tok.EOF):
            all_tokens.append(self._advance())
        self._expect_newline()

        args_src = []
        cur = []
        for t in all_tokens:
            if t.type == Tok.OP and t.value == ',':
                if cur:
                    args_src.append(' '.join(cur))
                    cur = []
            else:
                cur.append(t.raw)
        if cur:
            args_src.append(' '.join(cur))

        args = []
        for s in args_src:
            try:
                args.append(parse_expr(s))
            except ValueError as e:
                self._error(f'参数解析失败：{e}', tok)

        expr = CallExpr(name, args)
        return ExprStmt(expr=expr, line=tok.line, col=tok.col)

    def _collect_rest_of_line(self) -> str:
        parts = []
        while not self._check(Tok.NEWLINE) and not self._check(Tok.EOF):
            parts.append(self._advance().raw)
        return ' '.join(parts)

    def _parse_expr_src(self, src: str, tok: Token):
        try:
            return parse_expr(src)
        except ValueError as e:
            self._error(f'表达式解析失败：{e}', tok)

    # ---------- 底层 ----------

    def _peek(self, offset: int = 0) -> Token:
        i = self.pos + offset
        if i < len(self.tokens):
            return self.tokens[i]
        return self.tokens[-1]

    def _check(self, type_: Tok) -> bool:
        return self._peek().type == type_

    def _advance(self) -> Token:
        tok = self._peek()
        if self.pos < len(self.tokens) - 1:
            self.pos += 1
        return tok

    def _expect(self, type_: Tok, msg: str | None = None) -> Token:
        tok = self._peek()
        if tok.type != type_:
            if msg is None:
                msg = f'期望 {type_.name}，但得到 {tok.raw!r}'
            self._error(msg, tok)
        return self._advance()

    def _expect_newline(self):
        self._expect(Tok.NEWLINE, '行末需要换行')

    def _error(self, msg: str, tok: Token):
        src = self.lines[tok.line - 1] if 1 <= tok.line <= len(self.lines) else ''
        raise MobphError(Diagnostic(
            severity='error', message=msg,
            line=tok.line, col=tok.col, end_col=tok.end_col,
            filename=self.filename, source_line=src))