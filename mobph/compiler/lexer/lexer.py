"""缩进感知的词法分析器。"""

from .token import Tok, Token, KEYWORDS
from ...diagnostics import Diagnostic, MobphError


PUNCT = {
    ',', '=', '.', '(', ')', '[', ']', '{', '}',
    '+', '-', '*', '/', '%',
    '<', '>', '!', '&', '|', '^', '~', '?', ':',
}

TWO_CHAR_OPS = {'==', '!=', '<=', '>=', '&&', '||', '->', '+=', '-=', '*=', '/='}


class Lexer:
    def __init__(self, source: str, filename: str = '<input>'):
        # 去掉 UTF-8 BOM：Windows 编辑器经常写它，不处理会报"无法识别的字符"
        if source.startswith('\ufeff'):
            source = source[1:]
        self.source = source
        self.filename = filename
        self.lines = source.split('\n')
        self.tokens: list[Token] = []
        self.indent_stack: list[int] = [0]

    def lex(self) -> list[Token]:
        for lineno, raw in enumerate(self.lines, 1):
            self._lex_line(raw, lineno)

        last_line = len(self.lines) + 1
        while len(self.indent_stack) > 1:
            self.indent_stack.pop()
            self.tokens.append(Token(Tok.DEDENT, '', '', last_line, 1, last_line, 1))
        self.tokens.append(Token(Tok.EOF, '', '', last_line, 1, last_line, 1))
        return self.tokens

    # ---------- 内部 ----------

    def _error(self, msg, line, col, end_col=None):
        src = self.lines[line - 1] if 1 <= line <= len(self.lines) else ''
        raise MobphError(Diagnostic(
            severity='error', message=msg,
            line=line, col=col, end_col=end_col,
            filename=self.filename, source_line=src,
        ))

    def _lex_line(self, raw: str, lineno: int):
        if raw.endswith('\r'):
            raw = raw[:-1]

        indent = 0
        for c in raw:
            if c == ' ':
                indent += 1
            elif c == '\t':
                indent += 4
            else:
                break

        content = raw[indent:]

        stripped = content.strip()
        if not stripped or stripped.startswith('//'):
            return

        if indent > self.indent_stack[-1]:
            self.indent_stack.append(indent)
            self.tokens.append(Token(Tok.INDENT, '', '', lineno, 1, lineno, indent + 1))
        elif indent < self.indent_stack[-1]:
            while len(self.indent_stack) > 1 and indent < self.indent_stack[-1]:
                self.indent_stack.pop()
                self.tokens.append(Token(Tok.DEDENT, '', '', lineno, 1, lineno, indent + 1))
            if indent != self.indent_stack[-1]:
                self._error(
                    f'缩进不一致：本行缩进为 {indent} 个空格，'
                    f'但未匹配任何父级块的缩进',
                    lineno, indent + 1,
                )

        self._scan(content, lineno, indent)
        end_col = indent + len(content) + 1
        self.tokens.append(Token(Tok.NEWLINE, '', '', lineno, end_col, lineno, end_col))

    def _scan(self, content: str, lineno: int, base_col: int):
        i, n = 0, len(content)
        while i < n:
            c = content[i]
            col = base_col + i + 1

            if c in ' \t':
                i += 1
                continue

            if content.startswith('//', i):
                break

            if c in ('"', "'"):
                val, end_i = self._scan_string(content, i, lineno, col)
                self.tokens.append(Token(
                    Tok.STRING, val, content[i:end_i],
                    lineno, col, lineno, base_col + end_i + 1,
                ))
                i = end_i
                continue

            if c == '#' and i + 1 < n and self._is_hex(content[i + 1]):
                j = i + 1
                while j < n and self._is_hex(content[j]):
                    j += 1
                if j - i - 1 not in (3, 4, 6, 8):
                    self._error(
                        f'颜色格式错误：{content[i:j]!r}（应为 #RGB / #RRGGBB / #AARRGGBB）',
                        lineno, col, end_col=base_col + j + 1,
                    )
                self.tokens.append(Token(
                    Tok.COLOR, content[i:j], content[i:j],
                    lineno, col, lineno, base_col + j + 1,
                ))
                i = j
                continue

            if c.isdigit():
                j = i
                while j < n and content[j].isdigit():
                    j += 1
                if j < n and content[j] == '.' and j + 1 < n and content[j + 1].isdigit():
                    j += 1
                    while j < n and content[j].isdigit():
                        j += 1
                # 100% 这类百分比：% 后面不能紧跟数字/标识符，避免吃掉取模运算
                if (j < n and content[j] == '%'
                        and (j + 1 >= n
                             or not (content[j + 1].isalnum() or content[j + 1] == '_'))):
                    j += 1
                self.tokens.append(Token(
                    Tok.NUMBER, content[i:j], content[i:j],
                    lineno, col, lineno, base_col + j + 1,
                ))
                i = j
                continue

            if c.isalpha() or c == '_':
                j = i
                while j < n and (content[j].isalnum() or content[j] == '_'):
                    j += 1
                word = content[i:j]
                tok_type = KEYWORDS.get(word, Tok.IDENT)
                self.tokens.append(Token(
                    tok_type, word, word,
                    lineno, col, lineno, base_col + j + 1,
                ))
                i = j
                continue

            two = content[i:i + 2]
            if two in TWO_CHAR_OPS:
                self.tokens.append(Token(
                    Tok.OP, two, two, lineno, col, lineno, col + 2,
                ))
                i += 2
                continue

            if c in PUNCT:
                self.tokens.append(Token(
                    Tok.OP, c, c, lineno, col, lineno, col + 1,
                ))
                i += 1
                continue

            self._error(f'无法识别的字符 {c!r}', lineno, col)

    def _scan_string(self, content: str, start: int, lineno: int, col: int):
        quote = content[start]
        i = start + 1
        buf = []
        escapes = {'n': '\n', 't': '\t', 'r': '\r', '\\': '\\', '"': '"', "'": "'"}
        while i < len(content):
            c = content[i]
            if c == '\\' and i + 1 < len(content):
                nxt = content[i + 1]
                buf.append(escapes.get(nxt, nxt))
                i += 2
                continue
            if c == quote:
                return ''.join(buf), i + 1
            buf.append(c)
            i += 1
        self._error('字符串未闭合', lineno, col)

    @staticmethod
    def _is_hex(ch: str) -> bool:
        return ch.isdigit() or ch.lower() in 'abcdef'