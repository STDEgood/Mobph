"""语法高亮：把 `.mob` 源码切成 `(起始偏移, 结束偏移, 标签)` 片段。

**不使用编译器词法器**：正在编辑的代码几乎总是不完整的，词法器会直接抛异常，
编辑器就会闪成一片白。这里用独立的轻量扫描器，但关键字 / 组件名 / 属性名
全部取自编译器的常量表，保证只有一份真相。
"""

from __future__ import annotations

from ..compiler.lexer.token import KEYWORDS, WIDGET_TOKENS, PLATFORMS
from ..compiler.sema.rules import WIDGET_PROPS, PROP_TYPES, ALLOWED_EVENTS

# 词法分析看到的关键字名（`app` `page` `fun` ...），不含组件名
KEYWORDS_SET = frozenset(KEYWORDS) | frozenset(PLATFORMS)
WIDGETS_SET = frozenset(t.name.replace('KW_', '').lower() for t in WIDGET_TOKENS)
PROPS_SET = frozenset(
    set(PROP_TYPES) | {p for v in WIDGET_PROPS.values() for p in v}
    | {'bind', 'align', 'scale', 'go'})
EVENTS_SET = frozenset(ALLOWED_EVENTS)
BUILTIN_TYPES = frozenset({'int', 'float', 'string', 'bool', 'list', 'map', 'any'})

TAGS = ('comment', 'string', 'tpl', 'number', 'color', 'keyword', 'widget',
        'event', 'prop', 'type', 'op')


def _classify_word(word: str, prev: str) -> str | None:
    # 组件名优先于关键字：`text` / `button` 等在编译器里是关键字，但在这里要按组件上色
    if word in WIDGETS_SET:
        return 'widget'
    if word in KEYWORDS_SET:
        return 'keyword'
    if word in EVENTS_SET:
        return 'event'
    if word in BUILTIN_TYPES:
        return 'type'
    if word in PROPS_SET:
        return 'prop'
    if prev in ('page', 'fun', 'type', 'import'):
        return 'type'
    return None


def spans(text: str) -> list[tuple[int, int, str]]:
    """返回按起始位置排序的高亮片段（偏移基于 `text`）。"""
    out: list[tuple[int, int, str]] = []
    i, n = 0, len(text)
    prev_word = ''

    while i < n:
        c = text[i]

        # 行注释
        if c == '/' and i + 1 < n and text[i + 1] == '/':
            j = text.find('\n', i)
            j = n if j < 0 else j
            out.append((i, j, 'comment'))
            i = j
            continue

        # 字符串（内部的 {var} 单独标成模板变量）
        if c == '"':
            j = i + 1
            while j < n:
                if text[j] == '\\' and j + 1 < n:
                    j += 2
                    continue
                if text[j] == '"':
                    j += 1
                    break
                if text[j] == '\n':
                    break
                j += 1
            out.append((i, j, 'string'))
            k = text.find('{', i, j)
            while k >= 0 and k < j:
                end = text.find('}', k, j)
                if end < 0:
                    break
                out.append((k, end + 1, 'tpl'))
                k = text.find('{', end + 1, j)
            i = j
            continue

        # 颜色 #RGB / #RRGGBB / #AARRGGBB
        if c == '#':
            j = i + 1
            while j < n and text[j] in '0123456789abcdefABCDEF':
                j += 1
            if j - i - 1 in (3, 4, 6, 8):
                out.append((i, j, 'color'))
                i = j
                continue
            i += 1
            continue

        # 数字（Mobph 里 `100%` 也算尺寸）
        if c.isdigit():
            j = i
            while j < n and (text[j].isdigit() or text[j] == '.'):
                j += 1
            if j < n and text[j] == '%':
                j += 1
            out.append((i, j, 'number'))
            i = j
            continue

        # 标识符 / 关键字
        if c.isalpha() or c == '_':
            j = i
            while j < n and (text[j].isalnum() or text[j] == '_'):
                j += 1
            word = text[i:j]
            tag = _classify_word(word, prev_word)
            if tag:
                out.append((i, j, tag))
            prev_word = word
            i = j
            continue

        # 运算符
        if c in '+-*/%<>=!&|.,:[](){}':
            out.append((i, i + 1, 'op'))
            i += 1
            continue

        if c == '\n':
            prev_word = ''
        i += 1

    return out


def offsets_to_index(text: str, spans_: list[tuple[int, int, str]]):
    """把偏移片段转成 Tk 的 (行.列) 索引（行从 1 开始）。"""
    starts = [0]
    for i, ch in enumerate(text):
        if ch == '\n':
            starts.append(i + 1)

    def index(pos: int) -> str:
        lo, hi = 0, len(starts) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if starts[mid] <= pos:
                lo = mid
            else:
                hi = mid - 1
        return f'{lo + 1}.{pos - starts[lo]}'

    return [(index(a), index(b), tag) for a, b, tag in spans_]


def compute_indent(prev_line: str) -> int:
    """回车后的缩进：上一行以冒号/块关键字结束就多缩进 2 格。"""
    stripped = prev_line.rstrip()
    if not stripped:
        return 0
    indent = len(prev_line) - len(prev_line.lstrip())
    head = stripped.split()[0] if stripped.split() else ''
    opens = head in ('page', 'fun', 'if', 'else', 'when', 'repeat', 'while',
                     'for', 'try', 'catch', 'type', 'strings') \
        or stripped.endswith(':')
    return indent + 2 if opens else indent
