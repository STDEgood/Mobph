"""编辑器补全雏形。

不依赖编译器前端（哪怕文件还编译不过也要能补全），
用缩进 + 行首关键字 + 正则扫描来判断上下文。

对外只有一个入口：`complete_at(lines, line, col) -> [(名字, 类别)]`
类别取值：widget / prop / event / keyword / builtin / var / page / type /
function / strings / field
"""

import re

from .compiler.sema.rules import WIDGET_PROPS, WIDGET_EVENTS
from .compiler.sema import checker as _checker

WIDGETS = ['column', 'row', 'card', 'text', 'button', 'input', 'image',
           'switch', 'checkbox', 'divider', 'spacer']
CONTAINERS = {'column', 'row', 'card'}

STATEMENTS = ['if', 'else', 'repeat', 'while', 'for', 'try', 'catch',
              'set', 'toast', 'goto', 'return']

TOP_LEVEL = ['app', 'title', 'page', 'fun', 'type', 'strings', 'import',
             'export']

BUILTINS = sorted(_checker.BUILTIN_FUNCS.keys())

RE_SET = re.compile(r'^\s*set\s+([A-Za-z_]\w*)')
RE_PAGE = re.compile(r'^page\s+([A-Za-z_]\w*)')
RE_FUN = re.compile(r'^(?:export\s+)?fun\s+([A-Za-z_]\w*)')
RE_TYPE = re.compile(r'^(?:export\s+)?type\s+([A-Za-z_]\w*)')
RE_FOR = re.compile(r'^\s*for\s+([A-Za-z_]\w*)\s+in\b')
RE_BIND = re.compile(r'\bbind\s+([A-Za-z_]\w*)')
RE_STRINGS = re.compile(r'^strings\s+(\w+)\s*$')
RE_STRING_KEY = re.compile(r'^\s+([A-Za-z_]\w*)\s+"')
RE_FIELD = re.compile(r'^\s{2,}([A-Za-z_]\w*)\s+(\w+)\s*$')
RE_SET_TYPE = re.compile(r'^\s*set\s+([A-Za-z_]\w*)\s*=\s*([A-Za-z_]\w*)\s*\{')


def _scan_symbols(lines):
    """从源码里扫出所有可补全的符号（不要求能编译）。"""
    syms = {'var': [], 'page': [], 'function': [], 'type': [],
            'strings': [], 'fields': {}, 'var_type': {}}
    type_fields = syms['fields']
    var_type = syms['var_type']
    in_strings = None
    cur_type = None
    for raw in lines:
        line = raw.rstrip('\n')
        stripped = line.strip()
        if stripped.startswith('//') or not stripped:
            continue
        indent = len(line) - len(line.lstrip())
        if in_strings is not None:
            m = RE_STRING_KEY.match(line)
            if m and indent > 0:
                syms['strings'].append(m.group(1))
                continue
            if indent == 0:
                in_strings = None
            else:
                continue
        m = RE_STRINGS.match(stripped)
        if m:
            in_strings = m.group(1)
            continue
        m = RE_PAGE.match(stripped)
        if m:
            syms['page'].append(m.group(1)); cur_type = None; continue
        m = RE_FUN.match(stripped)
        if m:
            syms['function'].append(m.group(1)); cur_type = None; continue
        m = RE_TYPE.match(stripped)
        if m:
            cur_type = m.group(1)
            syms['type'].append(cur_type)
            type_fields[cur_type] = []
            continue
        if cur_type and indent > 0:
            m = RE_FIELD.match(line)
            if m:
                type_fields[cur_type].append(m.group(1))
                continue
        if indent == 0:
            cur_type = None
        m = RE_SET.match(line)
        if m:
            syms['var'].append(m.group(1))
        m = RE_SET_TYPE.match(line)
        if m:
            var_type[m.group(1)] = m.group(2)
        m = RE_BIND.search(line)
        if m:
            syms['var'].append(m.group(1))
        m = RE_FOR.match(line)
        if m:
            syms['var'].append(m.group(1))
    for k in ('var', 'page', 'function', 'type', 'strings'):
        seen = set()
        out = []
        for name in syms[k]:
            if name not in seen:
                seen.add(name)
                out.append(name)
        syms[k] = out
    return syms


def _prev_line(lines, idx):
    """idx 之前最近的非空、非注释行（0 基），返回 (行号, 缩进, 内容) 或 None。"""
    for i in range(idx - 1, -1, -1):
        s = lines[i].strip()
        if not s or s.startswith('//'):
            continue
        return i, len(lines[i]) - len(lines[i].lstrip()), s
    return None


def _enclosing_widget(lines, idx, indent):
    for i in range(idx - 1, -1, -1):
        line = lines[i]
        s = line.strip()
        if not s or s.startswith('//'):
            continue
        ind = len(line) - len(line.lstrip())
        if ind < indent:
            first = s.split()[0]
            if first in WIDGETS:
                return first
            return None
    return None


def _const_filter(names, prefix):
    p = prefix.lower()
    return [n for n in names if n.lower().startswith(p)]


def complete_at(lines, line_no, col=None):
    """返回 [(候选, 类别)]，按行号已排序去重。"""
    line_no = max(1, min(line_no, len(lines) + 1))
    idx = line_no - 1
    if idx >= len(lines):
        cur = ''
    else:
        cur = lines[idx][:col] if col is not None else lines[idx]
    indent = len(cur) - len(cur.lstrip())
    body = cur.lstrip()          # 保留尾随空格：刚敲完 "goto " 也能识别
    body_r = body.rstrip()

    syms = _scan_symbols(lines)

    def emit(items, kind):
        return [(n, kind) for n in items]

    # goto 后面 → 页面
    m = re.match(r'^goto\s+(\w*)\s*$', body)
    if m:
        return emit(_const_filter(syms['page'], m.group(1)), 'page')

    # when 后面 → 事件名
    m = re.match(r'^when\s+(\w*)\s*$', body)
    if m:
        widget = _enclosing_widget(lines, idx, indent)
        events = WIDGET_EVENTS.get(widget, set()) if widget else set()
        return emit(_const_filter(sorted(events), m.group(1)), 'event')

    # for x in 后面 → 列表变量
    m = re.match(r'^for\s+\w+\s+in\s+(\w*)\s*$', body)
    if m:
        return emit(_const_filter(syms['var'], m.group(1)), 'var')

    # set 语句
    m = re.match(r'^set\s+(\w*)\s*$', body)
    if m:
        return emit(_const_filter(syms['var'], m.group(1)), 'var')
    m = re.match(r'^set\s+(\w+)\.(\w*)\s*$', body)
    if m:
        tname = syms['var_type'].get(m.group(1))
        if tname:
            fields = syms['fields'].get(tname, [])
        else:
            # 不知道变量类型时把所有类型的字段都给出来
            fields = [f for fs in syms['fields'].values() for f in fs]
        return emit(_const_filter(fields, m.group(2)), 'field')
    m = re.match(r'^set\s+\w+(?:\.\w+)?\s*=\s*(.*)$', body)
    if m:
        return _expr_candidates(lines, idx, cur, syms)

    # 字符串内部（模板）
    if cur.count('"') % 2 == 1:
        return emit(_const_filter(syms['var'], ''), 'var')

    # 行内已有组件名 → 属性 / when
    first = body_r.split()[0] if body_r.split() else ''
    if first in WIDGETS and body.endswith(' '):
        props = sorted(WIDGET_PROPS.get(first, set())) + ['when']
        return emit(('when' if p == 'when' else p for p in props), 'prop')

    # 空行/半截标识符：看上一行决定
    partial = re.match(r'^([A-Za-z_]\w*)$', body_r)
    prefix = partial.group(1) if partial else ''

    if indent == 0:
        ctx = 'top'
    else:
        prev = _prev_line(lines, idx)
        if prev is None:
            ctx = 'widget'
        else:
            _, p_ind, p_body = prev
            p_first = p_body.split()[0]
            if p_first in WIDGETS and indent > p_ind:
                if p_first in CONTAINERS:
                    return (emit(WIDGETS, 'widget')
                            + emit(STATEMENTS, 'keyword'))
                return emit(STATEMENTS, 'keyword')
            if p_body.startswith('when ') or p_body.startswith('page '):
                if p_body.startswith('page '):
                    return emit(['when'] + WIDGETS, 'widget')
                return emit(STATEMENTS, 'keyword')
            if p_first in ('if', 'else', 'repeat', 'while', 'try', 'catch',
                           'for'):
                return emit(STATEMENTS, 'keyword')
            if p_first in CONTAINERS:
                return emit(WIDGETS, 'widget') + emit(STATEMENTS, 'keyword')
            ctx = 'statement'

    if ctx == 'top':
        return emit(TOP_LEVEL, 'keyword')
    return (emit(WIDGETS, 'widget') + emit(STATEMENTS, 'keyword'))


def _expr_candidates(lines, idx, cur, syms):
    """表达式位置：变量 + 函数 + 内置 + 字符串键。"""
    head = cur.rstrip()
    m = re.search(r'[A-Za-z_]\w*$', head)
    prefix = m.group(0) if m else ''
    out = []
    out += [(n, 'var') for n in _const_filter(syms['var'], prefix)]
    out += [(n, 'function') for n in _const_filter(syms['function'], prefix)]
    out += [(n, 'builtin') for n in _const_filter(BUILTINS, prefix)]
    out += [(n, 'type') for n in _const_filter(syms['type'], prefix)]
    out += [(n, 'strings') for n in _const_filter(syms['strings'], prefix)]
    return out
