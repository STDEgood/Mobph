"""表达式 AST 和解析器。"""


class Expr:
    def __init__(self):
        self.type = None


class NumberLit(Expr):
    def __init__(self, value: str):
        super().__init__()
        self.value = value


class StringLit(Expr):
    def __init__(self, value: str):
        super().__init__()
        self.value = value


class BoolLit(Expr):
    def __init__(self, value: bool):
        super().__init__()
        self.value = value


class VarRef(Expr):
    def __init__(self, name: str):
        super().__init__()
        self.name = name


class CallExpr(Expr):
    def __init__(self, name: str, args: list):
        super().__init__()
        self.name = name
        self.args = args


class GetExpr(Expr):
    """get "url" —— 一次 HTTP GET 请求"""
    def __init__(self, url: Expr, method: str = 'GET',
                 body: Expr | None = None, headers: list | None = None):
        super().__init__()
        self.url = url
        self.method = method
        self.body = body
        self.headers = headers or []


class AwaitExpr(Expr):
    """await <expr> —— 等待异步结果"""
    def __init__(self, inner: Expr):
        super().__init__()
        self.inner = inner


class BinaryOp(Expr):
    def __init__(self, op: str, left: Expr, right: Expr):
        super().__init__()
        self.op = op
        self.left = left
        self.right = right


class IndexExpr(Expr):
    """obj[index] —— 列表取下标"""
    def __init__(self, obj: Expr, index: Expr):
        super().__init__()
        self.obj = obj
        self.index = index


class ListLit(Expr):
    """[a, b, c] —— 列表字面量"""
    def __init__(self, items: list):
        super().__init__()
        self.items = items


class MapLit(Expr):
    """{"k": v} —— 字典字面量"""
    def __init__(self, pairs: list):
        super().__init__()
        self.pairs = pairs


class ObjectLit(Expr):
    """Order { id: "A1" } —— 用户定义类型的对象字面量"""
    def __init__(self, type_name: str, pairs: list):
        super().__init__()
        self.type_name = type_name
        self.pairs = pairs          # [(字段名 str, 值 Expr)]


class FieldAccess(Expr):
    """obj.field —— 取字段"""
    def __init__(self, obj: Expr, name: str):
        super().__init__()
        self.obj = obj
        self.name = name


class UnaryOp(Expr):
    def __init__(self, op: str, operand: Expr):
        super().__init__()
        self.op = op
        self.operand = operand


KEYWORDS = {'and', 'or', 'not', 'true', 'false', 'await', 'get', 'post'}


def tokenize_expr(s: str):
    tokens = []
    i, n = 0, len(s)
    while i < n:
        c = s[i]
        if c.isspace():
            i += 1
            continue

        if c in ('"', "'"):
            quote = c
            i += 1
            buf = []
            escapes = {'n': '\n', 't': '\t', 'r': '\r',
                       '\\': '\\', '"': '"', "'": "'"}
            while i < n and s[i] != quote:
                if s[i] == '\\' and i + 1 < n:
                    buf.append(escapes.get(s[i + 1], s[i + 1]))
                    i += 2
                else:
                    buf.append(s[i])
                    i += 1
            if i >= n:
                raise ValueError(f'字符串未闭合：{s!r}')
            i += 1
            tokens.append(('str', ''.join(buf)))
            continue

        if c.isdigit():
            j = i
            while j < n and (s[j].isdigit() or s[j] == '.'):
                j += 1
            tokens.append(('num', s[i:j]))
            i = j
            continue

        if c.isalpha() or c == '_':
            j = i
            while j < n and (s[j].isalnum() or s[j] == '_'):
                j += 1
            w = s[i:j]
            if w in KEYWORDS:
                tokens.append(('kw', w))
            else:
                tokens.append(('ident', w))
            i = j
            continue

        two = s[i:i + 2]
        if two in ('==', '!=', '<=', '>=', '&&', '||'):
            tokens.append(('op', two))
            i += 2
            continue

        if c in '+-*/%<>=(),[]{}:.':
            tokens.append(('op', c))
            i += 1
            continue

        raise ValueError(f'无法识别的字符 {c!r}')

    return tokens


class ExprParser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0

    def _peek(self):
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def _advance(self):
        tok = self._peek()
        if tok:
            self.pos += 1
        return tok

    def _match_op(self, *ops):
        tok = self._peek()
        if tok and tok[0] == 'op' and tok[1] in ops:
            return self._advance()[1]
        return None

    def _match_kw(self, *kws):
        tok = self._peek()
        if tok and tok[0] == 'kw' and tok[1] in kws:
            return self._advance()[1]
        return None

    def parse(self):
        if not self.tokens:
            raise ValueError('空表达式')
        expr = self._parse_or()
        if self.pos < len(self.tokens):
            raise ValueError(f'表达式解析后有多余内容：{self.tokens[self.pos:]}')
        return expr

    def _parse_or(self):
        left = self._parse_and()
        while True:
            op = self._match_kw('or') or self._match_op('||')
            if not op:
                break
            left = BinaryOp('or', left, self._parse_and())
        return left

    def _parse_and(self):
        left = self._parse_not()
        while True:
            op = self._match_kw('and') or self._match_op('&&')
            if not op:
                break
            left = BinaryOp('and', left, self._parse_not())
        return left

    def _parse_not(self):
        if self._match_kw('not'):
            return UnaryOp('not', self._parse_not())
        return self._parse_cmp()

    def _parse_cmp(self):
        left = self._parse_add()
        while True:
            op = self._match_op('==', '!=', '<', '>', '<=', '>=')
            if not op:
                break
            left = BinaryOp(op, left, self._parse_add())
        return left

    def _parse_add(self):
        left = self._parse_mul()
        while True:
            op = self._match_op('+', '-')
            if not op:
                break
            left = BinaryOp(op, left, self._parse_mul())
        return left

    def _parse_mul(self):
        left = self._parse_unary()
        while True:
            op = self._match_op('*', '/', '%')
            if not op:
                break
            left = BinaryOp(op, left, self._parse_unary())
        return left

    def _parse_unary(self):
        if self._match_op('-'):
            return UnaryOp('-', self._parse_unary())
        if self._match_kw('await'):
            inner = self._parse_unary()
            return AwaitExpr(inner)
        return self._parse_postfix()

    def _parse_postfix(self):
        e = self._parse_primary()
        while True:
            if self._match_op('['):
                index = self._parse_or()
                if not self._match_op(']'):
                    raise ValueError('下标缺少右方括号 ]')
                e = IndexExpr(e, index)
                continue
            if self._match_op('.'):
                name = self._advance()
                if not name or name[0] != 'ident':
                    raise ValueError('点号后面需要字段名')
                e = FieldAccess(e, name[1])
                continue
            nxt = self._peek()
            if (nxt and nxt[0] == 'op' and nxt[1] == '('
                    and isinstance(e, FieldAccess) and isinstance(e.obj, VarRef)):
                # ns.fun(...)：限定调用（由 loader 校验别名并解析成裸名）
                self._advance()
                args = []
                if not self._match_op(')'):
                    args.append(self._parse_or())
                    while self._match_op(','):
                        args.append(self._parse_or())
                    if not self._match_op(')'):
                        raise ValueError('函数调用缺少右括号')
                e = CallExpr(f'{e.obj.name}.{e.name}', args)
                continue
            break
        return e

    def _parse_primary(self):
        tok = self._peek()
        if not tok:
            raise ValueError('表达式意外结束')
        kind, val = tok

        if kind == 'num':
            self._advance()
            return NumberLit(val)
        if kind == 'str':
            self._advance()
            return StringLit(val)
        if kind == 'ident':
            self._advance()
            if self._match_op('('):
                args = []
                if not self._match_op(')'):
                    args.append(self._parse_or())
                    while self._match_op(','):
                        args.append(self._parse_or())
                    if not self._match_op(')'):
                        raise ValueError('函数调用缺少右括号')
                return CallExpr(val, args)
            if self._peek() and self._peek()[0] == 'op' and self._peek()[1] == '{':
                # 对象字面量：TypeName { 字段: 值, ... }
                self._advance()          # {
                pairs = []
                if not self._match_op('}'):
                    while True:
                        key_tok = self._advance()
                        if not key_tok:
                            raise ValueError('对象字面量：缺少字段名')
                        if key_tok[0] == 'ident':
                            key = key_tok[1]
                        elif key_tok[0] == 'str':
                            key = key_tok[1]
                        else:
                            raise ValueError(
                                '对象字面量的字段名要用标识符或字符串')
                        if not self._match_op(':'):
                            raise ValueError(
                                '对象字面量缺少冒号，格式：Type { 字段: 值 }')
                        value = self._parse_or()
                        pairs.append((key, value))
                        if self._match_op(','):
                            continue
                        break
                    if not self._match_op('}'):
                        raise ValueError('对象字面量缺少右花括号 }')
                return ObjectLit(val, pairs)
            return VarRef(val)
        if kind == 'kw' and val in ('get', 'post'):
            self._advance()
            url = self._parse_unary()
            body = None
            headers = []
            # post url body <expr> header "k" "v" ...
            while True:
                nxt = self._peek()
                if not nxt or nxt[0] != 'ident':
                    break
                if nxt[1] == 'body' and val == 'post':
                    self._advance()
                    body = self._parse_or()
                    continue
                if nxt[1] == 'header':
                    self._advance()
                    key = self._parse_unary()
                    value = self._parse_unary()
                    headers.append((key, value))
                    continue
                break
            return GetExpr(url, method=val.upper(), body=body, headers=headers)
        if kind == 'kw' and val in ('true', 'false'):
            self._advance()
            return BoolLit(val == 'true')
        if kind == 'op' and val == '(':
            self._advance()
            e = self._parse_or()
            if not self._match_op(')'):
                raise ValueError('缺少右括号')
            return e
        if kind == 'op' and val == '[':
            self._advance()
            items = []
            if not self._match_op(']'):
                items.append(self._parse_or())
                while self._match_op(','):
                    items.append(self._parse_or())
                if not self._match_op(']'):
                    raise ValueError('列表缺少右方括号 ]')
            return ListLit(items)
        if kind == 'op' and val == '{':
            self._advance()
            pairs = []
            if not self._match_op('}'):
                while True:
                    key = self._parse_or()
                    if not self._match_op(':'):
                        raise ValueError('字典缺少冒号，格式 {"键": 值}')
                    value = self._parse_or()
                    pairs.append((key, value))
                    if self._match_op(','):
                        continue
                    break
                if not self._match_op('}'):
                    raise ValueError('字典缺少右花括号 }')
            return MapLit(pairs)

        raise ValueError(f'表达式中的意外内容：{tok}')


def parse_expr(s: str) -> Expr:
    return ExprParser(tokenize_expr(s)).parse()