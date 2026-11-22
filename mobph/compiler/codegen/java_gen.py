"""IR → Java 源码。"""

import re
from ..ir.nodes import (IRProgram, IRPage, IRWidget, IRForWidget,
                          IRStmt, IRFunc)
from ..ir.builder import _java_init_for_type
from ..parser.expr import (
    Expr, NumberLit, StringLit, BoolLit, VarRef, CallExpr,
    GetExpr, AwaitExpr, BinaryOp, UnaryOp, IndexExpr, ListLit, MapLit,
    ObjectLit, FieldAccess,
)


TEMPLATE_VAR_RE = re.compile(r'\{([A-Za-z_]\w*)\}')
MATCH_PARENT = -1
WRAP_CONTENT = -2

BUILTIN_FUNCS = {
    # 列表
    'len':       lambda a: f'__len({a[0]})',
    'append':    lambda a: f'({a[0]}).add({a[1]})',
    'remove':    lambda a: f'({a[0]}).remove(__toInt({a[1]}))',
    'remove_value': lambda a: f'__removeValue({a[0]}, {a[1]})',
    'set_at':    lambda a: f'({a[0]}).set(__toInt({a[1]}), {a[2]})',
    'clear':     lambda a: f'({a[0]}).clear()',
    # 字典
    'put':       lambda a: f'__put({a[0]}, {a[1]}, {a[2]})',
    'keys':      lambda a: f'__keys({a[0]})',
    'has':       lambda a: f'__hasKey({a[0]}, {a[1]})',
    # JSON
    'json_get':  lambda a: f'__jsonGet({a[0]}, {a[1]})',
    'json_list': lambda a: f'__jsonList({a[0]}, {a[1]})',
    # 类型转换
    'str':       lambda a: f'__str({a[0]})',
    'int':       lambda a: f'__toInt({a[0]})',
    'num':       lambda a: f'__toFloat({a[0]})',
    # 字符串
    'upper':     lambda a: f'__str({a[0]}).toUpperCase()',
    'lower':     lambda a: f'__str({a[0]}).toLowerCase()',
    'trim':      lambda a: f'__str({a[0]}).trim()',
    'contains':  lambda a: f'__str({a[0]}).contains(__str({a[1]}))',
    'index_of':  lambda a: f'__str({a[0]}).indexOf(__str({a[1]}))',
    'substring': lambda a: f'__substr({a[0]}, __toInt({a[1]}), __toInt({a[2]}))',
    'replace':   lambda a: f'__str({a[0]}).replace(__str({a[1]}), __str({a[2]}))',
    'split':     lambda a: f'__split(__str({a[0]}), __str({a[1]}))',
    'join':      lambda a: f'__join({a[0]}, __str({a[1]}))',
    # 正则
    'regex_match':   lambda a: f'__regexMatch({a[0]}, {a[1]})',
    'regex_find':    lambda a: f'__regexFind({a[0]}, {a[1]})',
    'regex_all':     lambda a: f'__regexAll({a[0]}, {a[1]})',
    'regex_replace': lambda a: f'__regexReplace({a[0]}, {a[1]}, {a[2]})',
    # 列表算法
    'sort':          lambda a: f'__sort({a[0]})',
    'reverse':       lambda a: f'__reverse({a[0]})',
    'index_of_value': lambda a: f'__indexOfValue({a[0]}, {a[1]})',
    'sum':           lambda a: f'__sum({a[0]})',
    # 文件
    'write_file':    lambda a: f'__writeFile({a[0]}, {a[1]})',
    'read_file':     lambda a: f'__readFile({a[0]})',
    'delete_file':   lambda a: f'__deleteFile({a[0]})',
    # 结构化持久化
    'save_json':     lambda a: f'__saveJson({a[0]}, {a[1]})',
    'load_list':     lambda a: f'__loadJsonList({a[0]})',
    'load_map':      lambda a: f'__loadJsonMap({a[0]})',
    # 设备能力
    'vibrate':          lambda a: f'__vibrate({a[0]})',
    'clipboard_copy':   lambda a: f'__clipboardCopy({a[0]})',
    'clipboard_paste':  lambda a: '__clipboardPaste()',
    'open_url':         lambda a: f'__openUrl({a[0]})',
    'share':            lambda a: f'__shareText({a[0]})',
    # 日期时间
    'now_ms':        lambda a: '__nowMs()',
    'format_date':   lambda a: f'__formatDate({a[0]}, {a[1]})',
    'parse_date':    lambda a: f'__parseDate({a[0]}, {a[1]})',
    'date_part':     lambda a: f'__datePart({a[0]}, {a[1]})',
    # URL / 网络
    'url_encode':    lambda a: f'__urlEncode({a[0]})',
    'url_decode':    lambda a: f'__urlDecode({a[0]})',
    'http_timeout':  lambda a: f'__httpTimeout({a[0]})',
    # 杂项
    'random':    lambda a: f'__randInt(__toInt({a[0]}))',
    'now':       lambda a: '__now()',
    # Android 平台能力
    'permission':  lambda a: f'__askPermission({a[0]})',
    'notify':      lambda a: (f'__notify({a[0]}, {a[1]})' if len(a) == 2
                              else f'__notifyTo({a[0]}, {a[1]}, {a[2]})'),
    'pick_image':  lambda a: '__pickImage()',
    'take_photo':  lambda a: '__takePhoto()',
    # 国际化 / 主题
    't':           lambda a: f'__t({a[0]})',
    'is_dark':     lambda a: '__isDark()',
    'log':         lambda a: f'android.util.Log.d("Mobph", __str({a[0]}))',
}

# 这些内置函数会阻塞（等权限弹窗 / 等相册选择），所在处理器要自动异步化
BLOCKING_BUILTINS = {'permission', 'pick_image', 'take_photo'}

# Java 侧有直接对应的语言内置类型（其余视为用户定义 type）
_BUILTIN_TYPES = {'int', 'float', 'string', 'bool', 'list', 'map', 'any', 'void'}

MUTATING_BUILTINS = {'append', 'remove', 'remove_value', 'set_at', 'clear',
                     'put', 'sort', 'reverse'}

# align 属性 → android.view.Gravity 常量
GRAVITY = {
    'left':   'START',
    'start':  'START',
    'center': 'CENTER_HORIZONTAL',
    'middle': 'CENTER_HORIZONTAL',
    'right':  'END',
    'end':    'END',
    'top':    'TOP',
    'bottom': 'BOTTOM',
}

# image 的 scale 属性 → ImageView.ScaleType
SCALE_TYPES = {
    'fit':    'FIT_CENTER',
    'center': 'CENTER',
    'crop':   'CENTER_CROP',
}


def _color(hex_str: str) -> str:
    s = hex_str.lstrip('#').upper()
    if len(s) == 3:
        s = ''.join(c * 2 for c in s) + 'FF'
        s = s[6:8] + s[0:6]
    elif len(s) == 4:
        s = ''.join(c * 2 for c in s)
    elif len(s) == 6:
        s = 'FF' + s
    elif len(s) == 8:
        pass
    else:
        s = 'FF000000'
    return f'0x{s}'


def _num(v) -> int:
    try:
        return int(float(v))
    except (ValueError, TypeError):
        return 0


def _esc(s: str) -> str:
    return (s.replace('\\', '\\\\').replace('"', '\\"')
             .replace('\n', '\\n').replace('\r', '\\r').replace('\t', '\\t'))


def _java_type(t: str) -> str:
    if t == 'string': return 'String'
    if t == 'bool':   return 'boolean'
    if t == 'void':   return 'void'
    if t == 'list':   return 'ArrayList<Object>'
    if t == 'map':    return 'java.util.HashMap<String, Object>'
    if t == 'float':  return 'double'
    if t == 'any':    return 'Object'
    if t in ('int', '?', None): return 'int'
    # 用户定义类型 → 生成的嵌套类
    return f'MO_{t}'


def _object_field_cast(t: str) -> str:
    """把 Object 值转成字段类型（对象字面量工厂里用）。"""
    if t == 'int':    return '__toInt(v)'
    if t == 'float':  return '__toFloat(v)'
    if t == 'string': return '__str(v)'
    if t == 'bool':   return '__toBool(v)'
    if t == 'list':   return 'asList(v)'
    if t == 'map':    return 'asMap(v)'
    if t == 'any':    return 'v'
    return f'({_java_type(t)}) v'


def _is_string(e: Expr) -> bool:
    return getattr(e, 'type', None) in ('string', 'any', None)


def _is_dynamic(e: Expr) -> bool:
    return getattr(e, 'type', None) in ('any', None)


def has_await_in_stmts(stmts) -> bool:
    for s in stmts:
        if has_await_in_stmt(s):
            return True
    return False


def has_await_in_stmt(s: IRStmt) -> bool:
    if s.kind == 'set':
        return has_await_in_expr(s.args.get('expr'))
    if s.kind == 'toast':
        return has_await_in_expr(s.args.get('expr'))
    if s.kind == 'expr':
        return has_await_in_expr(s.args.get('expr'))
    if s.kind == 'return':
        return has_await_in_expr(s.args.get('expr'))
    if s.kind == 'if':
        if has_await_in_expr(s.args.get('cond')):
            return True
        for x in s.then:
            if has_await_in_stmt(x): return True
        for x in s.else_:
            if has_await_in_stmt(x): return True
    if s.kind == 'repeat':
        if has_await_in_expr(s.args.get('count')):
            return True
        for x in s.then:
            if has_await_in_stmt(x): return True
    if s.kind == 'for':
        if has_await_in_expr(s.args.get('list')):
            return True
        for x in s.then:
            if has_await_in_stmt(x): return True
    if s.kind == 'while':
        if has_await_in_expr(s.args.get('cond')):
            return True
        for x in s.then:
            if has_await_in_stmt(x): return True
    if s.kind == 'try':
        for x in s.then:
            if has_await_in_stmt(x): return True
        for x in s.else_:
            if has_await_in_stmt(x): return True
    return False


def has_await_in_expr(e) -> bool:
    if e is None:
        return False
    if isinstance(e, AwaitExpr):
        return True
    if isinstance(e, GetExpr):
        if has_await_in_expr(e.body):
            return True
        for k, v in e.headers:
            if has_await_in_expr(k) or has_await_in_expr(v):
                return True
    if isinstance(e, BinaryOp):
        return has_await_in_expr(e.left) or has_await_in_expr(e.right)
    if isinstance(e, UnaryOp):
        return has_await_in_expr(e.operand)
    if isinstance(e, CallExpr):
        if e.name in BLOCKING_BUILTINS:
            return True
        for a in e.args:
            if has_await_in_expr(a): return True
    if isinstance(e, IndexExpr):
        return has_await_in_expr(e.obj) or has_await_in_expr(e.index)
    if isinstance(e, ListLit):
        for a in e.items:
            if has_await_in_expr(a): return True
    if isinstance(e, MapLit):
        for k, v in e.pairs:
            if has_await_in_expr(k) or has_await_in_expr(v): return True
    if isinstance(e, ObjectLit):
        for _k, v in e.pairs:
            if has_await_in_expr(v): return True
    if isinstance(e, FieldAccess):
        return has_await_in_expr(e.obj)
    return False


def _num_operand(e: Expr, code: str, want: str = 'int') -> str:
    """动态值参与算术运算时要先转成数字，否则 Java 侧是 Object。"""
    if _is_dynamic(e):
        return f'{"__toFloat" if want == "float" else "__toInt"}({code})'
    return code


def gen_cond(e: Expr) -> str:
    """条件表达式：动态值要先转成 boolean。"""
    code = gen_expr(e)
    if _is_dynamic(e):
        return f'__toBool({code})'
    return code


def gen_expr(e: Expr) -> str:
    if e is None:
        return '0'
    if isinstance(e, NumberLit):
        return e.value
    if isinstance(e, StringLit):
        # 含 {var} 时做插值；否则直接输出字面量
        if TEMPLATE_VAR_RE.search(e.value):
            return _string_template_to_java(e.value)
        return '"' + _esc(e.value) + '"'
    if isinstance(e, BoolLit):
        return 'true' if e.value else 'false'
    if isinstance(e, VarRef):
        # 事件处理器里的内置值 value（见 checker.EVENT_SPECIAL_VARS）
        if e.name == 'value':
            return '__eventValue'
        return e.name
    if isinstance(e, GetExpr):
        url = gen_expr(e.url)
        if e.method == 'GET' and not e.headers and e.body is None:
            return f'__httpGet({url})'
        body = gen_expr(e.body) if e.body is not None else 'null'
        args = [f'"{e.method}"', url, body]
        for k, v in e.headers:
            args.append(gen_expr(k))
            args.append(gen_expr(v))
        return f'__httpSend({", ".join(args)})'
    if isinstance(e, AwaitExpr):
        inner = gen_expr(e.inner)
        return f'__await({inner})'
    if isinstance(e, IndexExpr):
        return f'__getIn({gen_expr(e.obj)}, {gen_expr(e.index)})'
    if isinstance(e, MapLit):
        if not e.pairs:
            return 'new java.util.HashMap<String, Object>()'
        flat = []
        for k, v in e.pairs:
            flat.append(gen_expr(k))
            flat.append(gen_expr(v))
        return f'__mapOf({", ".join(flat)})'
    if isinstance(e, ObjectLit):
        flat = []
        for key, value in e.pairs:
            flat.append('"' + _esc(key) + '"')
            flat.append(gen_expr(value))
        return f'__obj{e.type_name}({", ".join(flat)})'
    if isinstance(e, FieldAccess):
        obj = gen_expr(e.obj)
        owner = getattr(e, 'owner', None)
        obj_type = getattr(e.obj, 'type', None)
        if owner and obj_type != owner:
            # 动态值（列表元素 / any）→ 按字段归属类型强转一次
            return f'(({_java_type(owner)}) {obj}).{e.name}'
        return f'{obj}.{e.name}'
    if isinstance(e, ListLit):
        if not e.items:
            return 'new ArrayList<Object>()'
        items = ', '.join(gen_expr(a) for a in e.items)
        return f'__listOf({items})'
    if isinstance(e, CallExpr):
        if e.name in BUILTIN_FUNCS:
            args = [gen_expr(a) for a in e.args]
            return BUILTIN_FUNCS[e.name](args)
        args = ', '.join(gen_expr(a) for a in e.args)
        return f'{e.name}({args})'
    if isinstance(e, UnaryOp):
        if e.op == 'not':
            code = gen_expr(e.operand)
            if _is_dynamic(e.operand):
                return f'(!__toBool({code}))'
            return f'(!{code})'
        if e.op == '-':
            code = gen_expr(e.operand)
            if _is_dynamic(e.operand):
                return f'(-__toFloat({code}))'
            return f'(-{code})'
    if isinstance(e, BinaryOp):
        l = gen_expr(e.left)
        r = gen_expr(e.right)
        op = e.op
        res = getattr(e, 'type', None)

        if op == 'and': return f'({gen_cond(e.left)} && {gen_cond(e.right)})'
        if op == 'or':  return f'({gen_cond(e.left)} || {gen_cond(e.right)})'

        if op == '==':
            if _is_string(e.left) or _is_string(e.right):
                return f'__eq({l}, {r})'
            return f'({l} == {r})'
        if op == '!=':
            if _is_string(e.left) or _is_string(e.right):
                return f'(!__eq({l}, {r}))'
            return f'({l} != {r})'

        if op in ('<', '>', '<=', '>='):
            if _is_string(e.left) and _is_string(e.right):
                cmp = f'__str({l}).compareTo(__str({r}))'
                return {'<': f'({cmp} < 0)', '>': f'({cmp} > 0)',
                        '<=': f'({cmp} <= 0)', '>=': f'({cmp} >= 0)'}[op]
            l = _num_operand(e.left, l, 'float')
            r = _num_operand(e.right, r, 'float')
            return f'({l} {op} {r})'

        if op == '+':
            if _is_string(e.left) or _is_string(e.right):
                lj = l if _is_string(e.left) else f'__str({l})'
                rj = r if _is_string(e.right) else f'__str({r})'
                return f'({lj} + {rj})'
            if res == 'float':
                return (f'({_num_operand(e.left, l, "float")} + '
                        f'{_num_operand(e.right, r, "float")})')
            return f'({l} + {r})'

        # - * / %
        if res == 'float':
            return (f'({_num_operand(e.left, l, "float")} {op} '
                    f'{_num_operand(e.right, r, "float")})')
        return f'({_num_operand(e.left, l)} {op} {_num_operand(e.right, r)})'
    return '0'


def _string_template_to_java(tpl: str, scope_vars=None) -> str:
    scope_vars = scope_vars or set()
    parts = []
    last = 0
    for m in TEMPLATE_VAR_RE.finditer(tpl):
        if last < m.start():
            parts.append(('str', tpl[last:m.start()]))
        parts.append(('var', m.group(1)))
        last = m.end()
    if last < len(tpl):
        parts.append(('str', tpl[last:]))
    chunks = []
    for kind, v in parts:
        if kind == 'str':
            chunks.append(f'"{_esc(v)}"')
        else:
            if v == 'value':
                chunks.append('__str(__eventValue)')
            elif v in scope_vars:
                chunks.append(f'__str({v})')
            else:
                chunks.append(f'__getVar("{v}")')
    if not chunks:
        return '""'
    return ' + '.join(chunks)


class _JavaGen:
    def __init__(self, program: IRProgram):
        self.p = program
        self.lines: list[str] = []
        self.event_handlers: list[str] = []
        self.loop_renders: list[str] = []
        self.loop_fields: list[str] = []
        self.loop_calls: list[str] = []
        # 生成 for 列表行体时的上下文（行复用用）
        self._row_views_var: str | None = None
        self._row_tpls_var: str | None = None
        self._row_var: str | None = None
        self._row_rows_var: str | None = None
        self._row_index_var: str | None = None
        # 容器变量名 → 'linear' / 'grid'（决定子控件用哪种 LayoutParams）
        self._var_kind: dict[str, str] = {}

    def _emit(self, fmt: str, *args):
        self.lines.append(fmt % args if args else fmt)

    def _prescan_loops(self, widgets):
        for w in widgets:
            if isinstance(w, IRForWidget):
                cvar = f'__list{w.id}'
                self.loop_fields.append(f'    private LinearLayout {cvar};')
                self.loop_fields.append(
                    f'    private final java.util.ArrayList<Object> __rows{w.id}'
                    f' = new java.util.ArrayList<>();')
                self.loop_fields.append(
                    f'    private final java.util.ArrayList<java.util.ArrayList<TextView>>'
                    f' __rowViews{w.id} = new java.util.ArrayList<>();')
                self.loop_fields.append(
                    f'    private final java.util.ArrayList<java.util.ArrayList<String>>'
                    f' __rowTpls{w.id} = new java.util.ArrayList<>();')
                self._prescan_loops(w.body)
            elif isinstance(w, IRWidget):
                self._prescan_loops(w.children)

    def generate(self) -> str:
        p = self.p

        for page in p.pages:
            self._prescan_loops(page.children)

        self._emit('package %s;', p.package)
        self._emit('')
        self._emit('import android.app.Activity;')
        self._emit('import android.content.SharedPreferences;')
        self._emit('import android.os.Bundle;')
        self._emit('import android.view.*;')
        self._emit('import android.widget.*;')
        self._emit('import android.graphics.Color;')
        self._emit('import android.graphics.Typeface;')
        self._emit('import android.graphics.drawable.GradientDrawable;')
        self._emit('import android.graphics.Bitmap;')
        self._emit('import android.graphics.BitmapFactory;')
        self._emit('import android.graphics.Outline;')
        self._emit('import android.content.res.ColorStateList;')
        self._emit('import android.content.Intent;')
        self._emit('import android.content.Context;')
        self._emit('import android.content.pm.PackageManager;')
        self._emit('import android.net.Uri;')
        self._emit('import android.os.Build;')
        self._emit('import android.app.Notification;')
        self._emit('import android.app.NotificationChannel;')
        self._emit('import android.app.NotificationManager;')
        self._emit('import android.app.PendingIntent;')
        self._emit('import android.text.Editable;')
        self._emit('import android.text.TextWatcher;')
        self._emit('import android.util.TypedValue;')
        self._emit('import java.io.BufferedReader;')
        self._emit('import java.io.InputStreamReader;')
        self._emit('import java.net.HttpURLConnection;')
        self._emit('import java.net.URL;')
        self._emit('import java.util.ArrayList;')
        self._emit('import java.util.List;')
        self._emit('import org.json.JSONArray;')
        self._emit('import org.json.JSONObject;')
        self._emit('')
        self._emit('public class MainActivity extends Activity {')
        self._emit('')

        # 用户定义的 type → 嵌套静态类
        for tname, fields in (p.types or {}).items():
            self._emit('    static class MO_%s {', tname)
            for fname, ftype in fields:
                self._emit('        %s %s = %s;', _java_type(ftype), fname,
                           _java_init_for_type(ftype))
            # 序列化用：字段 → Map（save_json 用得到）
            self._emit('        java.util.HashMap<String, Object> toMap() {')
            self._emit('            java.util.HashMap<String, Object> m =')
            self._emit('                new java.util.HashMap<>();')
            for fname, ftype in fields:
                if ftype in _BUILTIN_TYPES:
                    self._emit('            m.put("%s", %s);', _esc(fname), fname)
                else:
                    self._emit('            m.put("%s", %s == null ? "" : %s.toMap());',
                               _esc(fname), fname, fname)
            self._emit('            return m;')
            self._emit('        }')
            self._emit('')
            self._emit('        @Override public String toString() {')
            self._emit('            StringBuilder sb = new StringBuilder("%s{");',
                       _esc(tname))
            first = True
            for fname, _ft in fields:
                sep = '' if first else ', '
                self._emit('            sb.append("%s%s=").append(%s);',
                           _esc(sep), _esc(fname), fname)
                first = False
            self._emit('            return sb.append("}").toString();')
            self._emit('        }')
            self._emit('    }')
            self._emit('')
            # 构造工厂：__objType("字段", 值, ...)
            self._emit('    private MO_%s __obj%s(Object... kv) {', tname, tname)
            self._emit('        MO_%s o = new MO_%s();', tname, tname)
            self._emit('        for (int i = 0; i + 1 < kv.length; i += 2) {')
            self._emit('            String k = __str(kv[i]);')
            self._emit('            Object v = kv[i + 1];')
            for fname, ftype in fields:
                self._emit('            if (k.equals("%s")) o.%s = %s;',
                           _esc(fname), fname,
                           _object_field_cast(ftype))
            self._emit('        }')
            self._emit('        return o;')
            self._emit('    }')
            self._emit('')

        # 结构化持久化：值 → JSON 可序列化形式（自定义类型走 toMap）
        self._emit('    private Object __toJsonValue(Object v) {')
        for tname in p.types:
            self._emit('        if (v instanceof MO_%s) '
                       'return ((MO_%s) v).toMap();', tname, tname)
        self._emit('        if (v instanceof java.util.List) {')
        self._emit('            ArrayList<Object> out = new ArrayList<>();')
        self._emit('            for (Object o : (java.util.List<?>) v) '
                   'out.add(__toJsonValue(o));')
        self._emit('            return out;')
        self._emit('        }')
        self._emit('        if (v instanceof java.util.Map) {')
        self._emit('            java.util.HashMap<String, Object> out = '
                   'new java.util.HashMap<>();')
        self._emit('            for (java.util.Map.Entry<?, ?> en : '
                   '((java.util.Map<?, ?>) v).entrySet()) {')
        self._emit('                out.put(__str(en.getKey()), '
                   '__toJsonValue(en.getValue()));')
        self._emit('            }')
        self._emit('            return out;')
        self._emit('        }')
        self._emit('        return v;')
        self._emit('    }')
        self._emit('')

        for v in p.variables:
            self._emit('    private %s %s = %s;',
                       _java_type(v.type), v.name, v.init)
        for f in self.loop_fields:
            self._emit(f)
        if p.variables or self.loop_fields:
            self._emit('')

        self._emit('    private FrameLayout __root;')
        self._emit('    private String __pageName = "";')
        self._emit('    private final android.os.Handler __handler =')
        self._emit('        new android.os.Handler('
                   'android.os.Looper.getMainLooper());')
        self._emit('    private final java.util.List<Runnable> __timers = '
                   'new ArrayList<>();')
        self._emit('    private final List<TextView> __dynViews = new ArrayList<>();')
        self._emit('    private final List<String> __dynTpls = new ArrayList<>();')
        self._emit('    private Object __eventValue = null;')
        self._emit('    private final java.util.ArrayList<String> __history = new java.util.ArrayList<>();')
        self._emit('    private final java.util.Set<String> __dirty = new java.util.HashSet<>();')
        self._emit('    private boolean __forceRender = true;')
        self._emit('    private final java.util.Map<String, Bitmap> __imgCache = new java.util.HashMap<>();')
        self._emit('    private final java.util.List<ImageView> __dynImages = new ArrayList<>();')
        self._emit('    private final java.util.List<String> __dynImgTpls = new ArrayList<>();')
        self._emit('    private final java.util.Map<Integer, java.util.concurrent.CountDownLatch> __permLatches = new java.util.HashMap<>();')
        self._emit('    private final java.util.Map<Integer, boolean[]> __permResults = new java.util.HashMap<>();')
        self._emit('    private int __permCode = 2000;')
        self._emit('    private int __httpTimeoutMs = 10000;')
        self._emit('    private java.util.concurrent.CountDownLatch __pickLatch;')
        self._emit('    private String[] __pickOut;')
        self._emit('    private SharedPreferences __prefs;')
        self._emit('')

        self._emit('    @Override')
        self._emit('    protected void onCreate(Bundle savedInstanceState) {')
        self._emit('        super.onCreate(savedInstanceState);')
        self._emit('        __root = new FrameLayout(this);')
        self._emit('        setContentView(__root);')
        self._emit('        __prefs = getSharedPreferences("mobph_app", MODE_PRIVATE);')
        self._emit('        __loadAllVars();')
        first = p.pages[0].name if p.pages else 'Home'
        self._emit('        showPage("%s");', first)
        self._emit('        String __open = getIntent() != null')
        self._emit('            ? getIntent().getStringExtra("mobph_page") : null;')
        self._emit('        if (__open != null && !__open.isEmpty()) showPage(__open);')
        self._emit('    }')
        self._emit('')
        self._emit('    @Override')
        self._emit('    protected void onNewIntent(Intent intent) {')
        self._emit('        super.onNewIntent(intent);')
        self._emit('        if (intent == null) return;')
        self._emit('        String p = intent.getStringExtra("mobph_page");')
        self._emit('        if (p != null && !p.isEmpty()) showPage(p);')
        self._emit('    }')
        self._emit('')

        self._emit('    private void showPage(String name) {')
        self._emit('        if (__history.isEmpty() '
                   '|| !__history.get(__history.size() - 1).equals(name)) {')
        self._emit('            __history.add(name);')
        self._emit('        }')
        self._emit('        __renderPage(name);')
        self._emit('    }')
        self._emit('')
        self._emit('    @Override')
        self._emit('    public void onBackPressed() {')
        self._emit('        if (__history.size() > 1) {')
        self._emit('            __history.remove(__history.size() - 1);')
        self._emit('            __renderPage(__history.get(__history.size() - 1));')
        self._emit('        } else {')
        self._emit('            super.onBackPressed();')
        self._emit('        }')
        self._emit('    }')
        self._emit('')
        self._emit('    private void __renderPage(String name) {')
        self._emit('        __clearTimers();')
        self._emit('        __root.removeAllViews();')
        self._emit('        __pageName = name;')
        self._emit('        __dynViews.clear();')
        self._emit('        __dynTpls.clear();')
        self._emit('        switch (name) {')
        for page in p.pages:
            self._emit('            case "%s": build_%s(); break;',
                       page.name, page.name)
        self._emit('        }')
        self._emit('        __forceRender = true;')
        self._emit('        __dirty.clear();')
        self._emit('        updateAllTexts();')
        self._emit('        __forceRender = false;')
        self._emit('    }')
        self._emit('')

        for page in p.pages:
            self._build_page(page)
        for page in p.pages:
            for w in page.children:
                self._gen_loops_in(w, page.name, set())

        # 有页面用 when refresh 就生成下拉刷新的 ScrollView 子类
        if any(getattr(pg, 'events', None) for pg in p.pages):
            self._emit_pull_scroll()

        for fn in p.functions:
            self._build_function(fn)

        # ---------- 工具方法 ----------
        self._emit('    private boolean __eq(Object a, Object b) {')
        self._emit('        if (a == null) return b == null;')
        self._emit('        return a.equals(b);')
        self._emit('    }')
        self._emit('')

        self._emit('    private void __loadAllVars() {')
        for v in p.variables:
            if v.type == 'string':
                self._emit('        %s = __prefs.getString("%s", "");', v.name, v.name)
            elif v.type == 'bool':
                self._emit('        %s = __prefs.getBoolean("%s", false);', v.name, v.name)
            elif v.type == 'list':
                self._emit('        %s = __loadList("%s");', v.name, v.name)
            elif v.type == 'map':
                self._emit('        %s = __loadMap("%s");', v.name, v.name)
            elif v.type == 'float':
                self._emit('        %s = __toFloat(__prefs.getString("%s", "0"));',
                           v.name, v.name)
            elif v.type == 'any':
                self._emit('        %s = __prefs.getString("%s", "");', v.name, v.name)
            elif v.type in _BUILTIN_TYPES:
                self._emit('        %s = __prefs.getInt("%s", 0);', v.name, v.name)
            # 自定义类型的变量不做持久化（保持字段默认值）
        self._emit('    }')
        self._emit('')

        self._emit('    private void __saveVar(String __n) {')
        self._emit('        SharedPreferences.Editor ed = __prefs.edit();')
        self._emit('        switch (__n) {')
        for v in p.variables:
            if v.type == 'string':
                self._emit('            case "%s": ed.putString("%s", %s); break;',
                           v.name, v.name, v.name)
            elif v.type == 'bool':
                self._emit('            case "%s": ed.putBoolean("%s", %s); break;',
                           v.name, v.name, v.name)
            elif v.type == 'list':
                self._emit('            case "%s": ed.putString("%s", __listToJson(%s)); break;',
                           v.name, v.name, v.name)
            elif v.type == 'map':
                self._emit('            case "%s": ed.putString("%s", __mapToJson(%s)); break;',
                           v.name, v.name, v.name)
            elif v.type in ('float', 'any'):
                self._emit('            case "%s": ed.putString("%s", __str(%s)); break;',
                           v.name, v.name, v.name)
            elif v.type in _BUILTIN_TYPES:
                self._emit('            case "%s": ed.putInt("%s", %s); break;',
                           v.name, v.name, v.name)
            # 自定义类型不持久化
        self._emit('        }')
        self._emit('        ed.apply();')
        self._emit('    }')
        self._emit('')

        self._emit('    private String __listToJson(ArrayList<Object> list) {')
        self._emit('        JSONArray arr = new JSONArray();')
        self._emit('        for (Object o : list) {')
        self._emit('            try { arr.put(o); } catch (Exception e) {}')
        self._emit('        }')
        self._emit('        return arr.toString();')
        self._emit('    }')
        self._emit('')

        self._emit('    private ArrayList<Object> __loadList(String key) {')
        self._emit('        ArrayList<Object> out = new ArrayList<>();')
        self._emit('        try {')
        self._emit('            JSONArray arr = new JSONArray(__prefs.getString(key, "[]"));')
        self._emit('            for (int i = 0; i < arr.length(); i++) {')
        self._emit('                out.add(arr.get(i));')
        self._emit('            }')
        self._emit('        } catch (Exception e) {}')
        self._emit('        return out;')
        self._emit('    }')
        self._emit('')

        self._emit('    private void setVar(String __n, Object value) {')
        self._emit('        switch (__n) {')
        for v in p.variables:
            if v.type == 'string':
                self._emit('            case "%s": %s = String.valueOf(value); break;',
                           v.name, v.name)
            elif v.type == 'bool':
                self._emit('            case "%s": %s = asBool(value); break;',
                           v.name, v.name)
            elif v.type == 'list':
                self._emit('            case "%s": %s = asList(value); break;',
                           v.name, v.name)
            elif v.type == 'map':
                self._emit('            case "%s": %s = asMap(value); break;',
                           v.name, v.name)
            elif v.type == 'float':
                self._emit('            case "%s": %s = __toFloat(value); break;',
                           v.name, v.name)
            elif v.type == 'any':
                self._emit('            case "%s": %s = value; break;',
                           v.name, v.name)
            elif v.type in _BUILTIN_TYPES:
                self._emit('            case "%s": %s = asInt(value); break;',
                           v.name, v.name)
            else:
                # 自定义类型：从 Object 强转（类型不符会抛异常，被处理器兜住）
                self._emit('            case "%s": %s = (%s) value; break;',
                           v.name, v.name, _java_type(v.type))
        self._emit('        }')
        self._emit('        __saveVar(__n);')
        self._emit('        __dirty.add(__n);')
        self._emit('        runOnUiThread(this::updateAllTexts);')
        self._emit('    }')
        self._emit('')

        self._emit('    private int asInt(Object o) {')
        self._emit('        if (o == null) return 0;')
        self._emit('        if (o instanceof Number) return ((Number) o).intValue();')
        self._emit('        try { return Integer.parseInt(String.valueOf(o)); }')
        self._emit('        catch (Exception e) { return 0; }')
        self._emit('    }')
        self._emit('')
        self._emit('    private boolean asBool(Object o) {')
        self._emit('        if (o instanceof Boolean) return (Boolean) o;')
        self._emit('        if (o instanceof Number) return ((Number) o).intValue() != 0;')
        self._emit('        if (o == null) return false;')
        self._emit('        return "true".equalsIgnoreCase(String.valueOf(o));')
        self._emit('    }')
        self._emit('')
        self._emit('    @SuppressWarnings("unchecked")')
        self._emit('    private ArrayList<Object> asList(Object o) {')
        self._emit('        if (o instanceof ArrayList) return (ArrayList<Object>) o;')
        self._emit('        return new ArrayList<>();')
        self._emit('    }')
        self._emit('')

        self._emit('    private String __httpGet(String urlStr) {')
        self._emit('        return __httpSend("GET", urlStr, null);')
        self._emit('    }')
        self._emit('')
        self._emit('    private String __httpSend(String method, String urlStr, '
                   'String body, String... headers) {')
        self._emit('        HttpURLConnection conn = null;')
        self._emit('        try {')
        self._emit('            URL url = new URL(urlStr);')
        self._emit('            conn = (HttpURLConnection) url.openConnection();')
        self._emit('            conn.setRequestMethod(method);')
        self._emit('            conn.setConnectTimeout(__httpTimeoutMs);')
        self._emit('            conn.setReadTimeout(__httpTimeoutMs);')
        self._emit('            for (int i = 0; i + 1 < headers.length; i += 2) {')
        self._emit('                conn.setRequestProperty(headers[i], headers[i + 1]);')
        self._emit('            }')
        self._emit('            if (body != null) {')
        self._emit('                conn.setDoOutput(true);')
        self._emit('                if (conn.getRequestProperty("Content-Type") == null) {')
        self._emit('                    conn.setRequestProperty("Content-Type", '
                   '"application/json; charset=utf-8");')
        self._emit('                }')
        self._emit('                byte[] payload = body.getBytes("UTF-8");')
        self._emit('                conn.setFixedLengthStreamingMode(payload.length);')
        self._emit('                java.io.OutputStream os = conn.getOutputStream();')
        self._emit('                os.write(payload);')
        self._emit('                os.flush();')
        self._emit('                os.close();')
        self._emit('            }')
        self._emit('            int code = conn.getResponseCode();')
        self._emit('            String text = __readBody(conn, code);')
        self._emit('            if (code < 200 || code >= 300) {')
        self._emit('                throw new RuntimeException("HTTP " + code'
                   ' + (text.isEmpty() ? "" : ": " + text));')
        self._emit('            }')
        self._emit('            return text;')
        self._emit('        } catch (RuntimeException e) {')
        self._emit('            throw e;')
        self._emit('        } catch (Exception e) {')
        self._emit('            throw new RuntimeException("网络错误: " + e.getMessage(), e);')
        self._emit('        }')
        self._emit('    }')
        self._emit('')
        self._emit('    private String __readBody(HttpURLConnection conn, int code) {')
        self._emit('        try {')
        self._emit('            java.io.InputStream in = (code >= 200 && code < 300)')
        self._emit('                ? conn.getInputStream() : conn.getErrorStream();')
        self._emit('            if (in == null) return "";')
        self._emit('            BufferedReader reader = new BufferedReader(')
        self._emit('                new InputStreamReader(in, "UTF-8"));')
        self._emit('            StringBuilder sb = new StringBuilder();')
        self._emit('            String line;')
        self._emit('            while ((line = reader.readLine()) != null) sb.append(line);')
        self._emit('            reader.close();')
        self._emit('            return sb.toString();')
        self._emit('        } catch (Exception e) {')
        self._emit('            return "";')
        self._emit('        }')
        self._emit('    }')
        self._emit('')
        self._emit('    private String __jsonGet(String json, String path) {')
        self._emit('        try {')
        self._emit('            Object cur = new JSONObject(json);')
        self._emit('            String[] parts = path.split("\\\\.");')
        self._emit('            for (String p : parts) {')
        self._emit('                if (cur instanceof JSONObject) {')
        self._emit('                    cur = ((JSONObject) cur).opt(p);')
        self._emit('                } else if (cur instanceof JSONArray) {')
        self._emit('                    cur = ((JSONArray) cur).opt(Integer.parseInt(p));')
        self._emit('                } else {')
        self._emit('                    return "";')
        self._emit('                }')
        self._emit('                if (cur == null || cur == JSONObject.NULL) return "";')
        self._emit('            }')
        self._emit('            return String.valueOf(cur);')
        self._emit('        } catch (Exception e) {')
        self._emit('            return "";')
        self._emit('        }')
        self._emit('    }')
        self._emit('')
        self._emit('    private Object __await(Object p) {')
        self._emit('        return p;')
        self._emit('    }')
        self._emit('')
        self._emit('    private void __loadImage(final String url, final ImageView view) {')
        self._emit('        Bitmap cached = __imgCache.get(url);')
        self._emit('        if (cached != null) { view.setImageBitmap(cached); return; }')
        self._emit('        new Thread(() -> {')
        self._emit('            try {')
        self._emit('                HttpURLConnection conn = (HttpURLConnection) new URL(url).openConnection();')
        self._emit('                conn.setConnectTimeout(__httpTimeoutMs);')
        self._emit('                conn.setReadTimeout(__httpTimeoutMs);')
        self._emit('                java.io.InputStream in = conn.getInputStream();')
        self._emit('                final Bitmap bmp = BitmapFactory.decodeStream(in);')
        self._emit('                in.close();')
        self._emit('                if (bmp != null) {')
        self._emit('                    __imgCache.put(url, bmp);')
        self._emit('                    runOnUiThread(() -> view.setImageBitmap(bmp));')
        self._emit('                }')
        self._emit('            } catch (Exception e) {')
        self._emit('                runOnUiThread(() -> Toast.makeText(this, "图片加载失败: " + url, Toast.LENGTH_SHORT).show());')
        self._emit('            }')
        self._emit('        }).start();')
        self._emit('    }')
        self._emit('')
        # ---------- Android 平台能力 ----------
        self._emit('    private String __permName(String name) {')
        self._emit('        switch (name) {')
        self._emit('            case "camera": return "android.permission.CAMERA";')
        self._emit('            case "storage": return (Build.VERSION.SDK_INT >= 33)')
        self._emit('                ? "android.permission.READ_MEDIA_IMAGES"')
        self._emit('                : "android.permission.READ_EXTERNAL_STORAGE";')
        self._emit('            case "location": return "android.permission.ACCESS_FINE_LOCATION";')
        self._emit('            case "microphone": return "android.permission.RECORD_AUDIO";')
        self._emit('            case "notification": return (Build.VERSION.SDK_INT >= 33)')
        self._emit('                ? "android.permission.POST_NOTIFICATIONS" : null;')
        self._emit('            default: return null;')
        self._emit('        }')
        self._emit('    }')
        self._emit('')
        self._emit('    private boolean __hasPermission(String name) {')
        self._emit('        String perm = __permName(name);')
        self._emit('        if (perm == null) return true;')
        self._emit('        if (Build.VERSION.SDK_INT < 23) return true;')
        self._emit('        try { return checkSelfPermission(perm) == PackageManager.PERMISSION_GRANTED; }')
        self._emit('        catch (Exception e) { return false; }')
        self._emit('    }')
        self._emit('')
        self._emit('    private boolean __askPermission(String name) {')
        self._emit('        if (__hasPermission(name)) return true;')
        self._emit('        final String perm = __permName(name);')
        self._emit('        if (perm == null) return true;')
        self._emit('        final java.util.concurrent.CountDownLatch latch =')
        self._emit('            new java.util.concurrent.CountDownLatch(1);')
        self._emit('        final boolean[] result = new boolean[1];')
        self._emit('        final int code;')
        self._emit('        synchronized (this) {')
        self._emit('            code = __permCode++;')
        self._emit('            __permLatches.put(code, latch);')
        self._emit('            __permResults.put(code, result);')
        self._emit('        }')
        self._emit('        runOnUiThread(() -> {')
        self._emit('            try { requestPermissions(new String[]{perm}, code); }')
        self._emit('            catch (Exception e) { latch.countDown(); }')
        self._emit('        });')
        self._emit('        try { latch.await(60, java.util.concurrent.TimeUnit.SECONDS); }')
        self._emit('        catch (InterruptedException e) { }')
        self._emit('        return result[0];')
        self._emit('    }')
        self._emit('')
        self._emit('    @Override')
        self._emit('    public void onRequestPermissionsResult(int code, String[] permissions, int[] results) {')
        self._emit('        super.onRequestPermissionsResult(code, permissions, results);')
        self._emit('        java.util.concurrent.CountDownLatch latch = __permLatches.remove(code);')
        self._emit('        boolean[] out = __permResults.remove(code);')
        self._emit('        if (out != null && results.length > 0) {')
        self._emit('            out[0] = results[0] == PackageManager.PERMISSION_GRANTED;')
        self._emit('        }')
        self._emit('        if (latch != null) latch.countDown();')
        self._emit('    }')
        self._emit('')
        self._emit('    private void __notify(String title, String text) {')
        self._emit('        __notifyTo(title, text, null);')
        self._emit('    }')
        self._emit('')
        self._emit('    private void __notifyTo(String title, String text, '
                   'String page) {')
        self._emit('        try {')
        self._emit('            NotificationManager nm = (NotificationManager) getSystemService(NOTIFICATION_SERVICE);')
        self._emit('            if (nm == null) return;')
        self._emit('            if (Build.VERSION.SDK_INT >= 26) {')
        self._emit('                NotificationChannel ch = new NotificationChannel(')
        self._emit('                    "mobph", "Mobph", NotificationManager.IMPORTANCE_DEFAULT);')
        self._emit('                nm.createNotificationChannel(ch);')
        self._emit('            }')
        self._emit('            int id = (int) (System.currentTimeMillis() % 100000);')
        self._emit('            PendingIntent pi = null;')
        self._emit('            if (page != null && !page.isEmpty()) {')
        self._emit('                Intent i = new Intent(this, MainActivity.class);')
        self._emit('                i.putExtra("mobph_page", page);')
        self._emit('                i.addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP')
        self._emit('                    | Intent.FLAG_ACTIVITY_CLEAR_TOP);')
        self._emit('                int piFlags = PendingIntent.FLAG_UPDATE_CURRENT;')
        self._emit('                if (Build.VERSION.SDK_INT >= 23) {')
        self._emit('                    piFlags |= PendingIntent.FLAG_IMMUTABLE;')
        self._emit('                }')
        self._emit('                pi = PendingIntent.getActivity(this, id, i, piFlags);')
        self._emit('            }')
        self._emit('            Notification n;')
        self._emit('            if (Build.VERSION.SDK_INT >= 26) {')
        self._emit('                n = new Notification.Builder(this, "mobph")')
        self._emit('                    .setContentTitle(title).setContentText(text)')
        self._emit('                    .setSmallIcon(android.R.drawable.ic_dialog_info)')
        self._emit('                    .setAutoCancel(true).build();')
        self._emit('            } else {')
        self._emit('                n = new Notification.Builder(this)')
        self._emit('                    .setContentTitle(title).setContentText(text)')
        self._emit('                    .setSmallIcon(android.R.drawable.ic_dialog_info)')
        self._emit('                    .setAutoCancel(true).build();')
        self._emit('            }')
        self._emit('            if (pi != null) n.contentIntent = pi;')
        self._emit('            nm.notify(id, n);')
        self._emit('        } catch (Exception e) {')
        self._emit('            runOnUiThread(() -> Toast.makeText(this, "通知失败: "')
        self._emit('                + e.getMessage(), Toast.LENGTH_SHORT).show());')
        self._emit('        }')
        self._emit('    }')
        self._emit('')
        self._emit('    private String __pickImage() {')
        self._emit('        final java.util.concurrent.CountDownLatch latch =')
        self._emit('            new java.util.concurrent.CountDownLatch(1);')
        self._emit('        final String[] out = new String[]{""};')
        self._emit('        __pickLatch = latch;')
        self._emit('        __pickOut = out;')
        self._emit('        runOnUiThread(() -> {')
        self._emit('            try {')
        self._emit('                Intent i = new Intent(Intent.ACTION_PICK,')
        self._emit('                    android.provider.MediaStore.Images.Media.EXTERNAL_CONTENT_URI);')
        self._emit('                startActivityForResult(i, 4001);')
        self._emit('            } catch (Exception e) {')
        self._emit('                latch.countDown();')
        self._emit('            }')
        self._emit('        });')
        self._emit('        try { latch.await(120, java.util.concurrent.TimeUnit.SECONDS); }')
        self._emit('        catch (InterruptedException e) { }')
        self._emit('        return out[0];')
        self._emit('    }')
        self._emit('')
        self._emit('    private String __takePhoto() {')
        self._emit('        final java.util.concurrent.CountDownLatch latch =')
        self._emit('            new java.util.concurrent.CountDownLatch(1);')
        self._emit('        final String[] out = new String[]{""};')
        self._emit('        __pickLatch = latch;')
        self._emit('        __pickOut = out;')
        self._emit('        runOnUiThread(() -> {')
        self._emit('            try {')
        self._emit('                Intent i = new Intent(')
        self._emit('                    android.provider.MediaStore.ACTION_IMAGE_CAPTURE);')
        self._emit('                startActivityForResult(i, 4002);')
        self._emit('            } catch (Exception e) {')
        self._emit('                latch.countDown();')
        self._emit('            }')
        self._emit('        });')
        self._emit('        try { latch.await(120, java.util.concurrent.TimeUnit.SECONDS); }')
        self._emit('        catch (InterruptedException e) { }')
        self._emit('        return out[0];')
        self._emit('    }')
        self._emit('')
        self._emit('    @Override')
        self._emit('    protected void onActivityResult(int req, int res, Intent data) {')
        self._emit('        super.onActivityResult(req, res, data);')
        self._emit('        if (req == 4001 && __pickLatch != null) {')
        self._emit('            if (res == RESULT_OK && data != null && data.getData() != null) {')
        self._emit('                __pickOut[0] = data.getData().toString();')
        self._emit('            }')
        self._emit('            __pickLatch.countDown();')
        self._emit('            __pickLatch = null;')
        self._emit('        } else if (req == 4002 && __pickLatch != null) {')
        self._emit('            if (res == RESULT_OK && data != null && data.getExtras() != null) {')
        self._emit('                Bitmap bmp = (Bitmap) data.getExtras().get("data");')
        self._emit('                if (bmp != null) {')
        self._emit('                    try {')
        self._emit('                        java.io.File f = new java.io.File(getFilesDir(),')
        self._emit('                            "photo_" + System.currentTimeMillis() + ".png");')
        self._emit('                        java.io.FileOutputStream fos =')
        self._emit('                            new java.io.FileOutputStream(f);')
        self._emit('                        bmp.compress(Bitmap.CompressFormat.PNG, 100, fos);')
        self._emit('                        fos.close();')
        self._emit('                        __pickOut[0] = Uri.fromFile(f).toString();')
        self._emit('                    } catch (Exception e) { }')
        self._emit('                }')
        self._emit('            }')
        self._emit('            __pickLatch.countDown();')
        self._emit('            __pickLatch = null;')
        self._emit('        }')
        self._emit('    }')
        self._emit('')
        self._emit('    private void __applyImage(ImageView view, String src) {')
        self._emit('        if (src == null || src.isEmpty()) { view.setImageDrawable(null); return; }')
        self._emit('        if (src.startsWith("http://") || src.startsWith("https://")) {')
        self._emit('            __loadImage(src, view);')
        self._emit('            return;')
        self._emit('        }')
        self._emit('        try { view.setImageURI(Uri.parse(src)); }')
        self._emit('        catch (Exception e) { }')
        self._emit('    }')
        self._emit('')

        self._emit('    private String __rowRender(String tpl, String varName, Object rowValue) {')
        self._emit('        StringBuilder sb = new StringBuilder();')
        self._emit('        int i = 0;')
        self._emit('        while (i < tpl.length()) {')
        self._emit('            char c = tpl.charAt(i);')
        self._emit("            if (c == '{') {")
        self._emit("                int j = tpl.indexOf('}', i);")
        self._emit('                if (j > 0) {')
        self._emit('                    String name = tpl.substring(i + 1, j);')
        self._emit('                    if (name.equals(varName) || name.equals("value")) {')
        self._emit('                        sb.append(__str(rowValue));')
        self._emit('                    } else {')
        self._emit('                        sb.append(__getVar(name));')
        self._emit('                    }')
        self._emit('                    i = j + 1;')
        self._emit('                    continue;')
        self._emit('                }')
        self._emit('            }')
        self._emit('            sb.append(c);')
        self._emit('            i++;')
        self._emit('        }')
        self._emit('        return sb.toString();')
        self._emit('    }')
        self._emit('')
        self._emit('    private void updateAllTexts() {')
        self._emit('        for (int i = 0; i < __dynViews.size(); i++) {')
        self._emit('            __dynViews.get(i).setText(render(__dynTpls.get(i)));')
        self._emit('        }')
        self._emit('        for (int i = 0; i < __dynImages.size(); i++) {')
        self._emit('            __applyImage(__dynImages.get(i), render(__dynImgTpls.get(i)));')
        self._emit('        }')
        for call in self.loop_calls:
            self._emit('        %s();', call)
        self._emit('        __dirty.clear();')
        self._emit('    }')
        self._emit('')
        self._emit('    private String render(String tpl) {')
        self._emit('        StringBuilder sb = new StringBuilder();')
        self._emit('        int i = 0;')
        self._emit('        while (i < tpl.length()) {')
        self._emit('            char c = tpl.charAt(i);')
        self._emit("            if (c == '{') {")
        self._emit("                int j = tpl.indexOf('}', i);")
        self._emit('                if (j > 0) {')
        self._emit('                    String name = tpl.substring(i + 1, j);')
        self._emit('                    if (name.equals("value")) {')
        self._emit('                        sb.append(__str(__eventValue));')
        self._emit('                    } else {')
        self._emit('                        sb.append(__getVar(name));')
        self._emit('                    }')
        self._emit('                    i = j + 1;')
        self._emit('                    continue;')
        self._emit('                }')
        self._emit('            }')
        self._emit('            sb.append(c);')
        self._emit('            i++;')
        self._emit('        }')
        self._emit('        return sb.toString();')
        self._emit('    }')
        self._emit('')
        self._emit('    private String __getVar(String name) {')
        self._emit('        switch (name) {')
        for v in p.variables:
            if v.type == 'list':
                self._emit('            case "%s": return String.valueOf(%s.size());', v.name, v.name)
            elif v.type == 'map':
                self._emit('            case "%s": return String.valueOf(%s.size());', v.name, v.name)
            elif v.type == 'float':
                self._emit('            case "%s": return __numStr(%s);', v.name, v.name)
            else:
                self._emit('            case "%s": return __str(%s);', v.name, v.name)
        self._emit('            default: return "";')
        self._emit('        }')
        self._emit('    }')
        self._emit('')
        # ---------- 类型转换 / 字符串 / 列表 / 杂项 运行时 ----------
        self._emit('    private String __str(Object o) {')
        self._emit('        if (o == null) return "";')
        self._emit('        if (o instanceof Double || o instanceof Float) {')
        self._emit('            return __numStr(((Number) o).doubleValue());')
        self._emit('        }')
        self._emit('        return String.valueOf(o);')
        self._emit('    }')
        self._emit('')
        self._emit('    private String __numStr(double d) {')
        self._emit('        if (d == Math.rint(d) && !Double.isInfinite(d) && Math.abs(d) < 1e15) {')
        self._emit('            return String.valueOf((long) d);')
        self._emit('        }')
        self._emit('        return String.valueOf(d);')
        self._emit('    }')
        self._emit('')
        self._emit('    private int __toInt(Object o) { return asInt(o); }')
        self._emit('')
        self._emit('    private double __toFloat(Object o) {')
        self._emit('        if (o instanceof Number) return ((Number) o).doubleValue();')
        self._emit('        try { return Double.parseDouble(String.valueOf(o)); }')
        self._emit('        catch (Exception e) { return 0; }')
        self._emit('    }')
        self._emit('')
        self._emit('    private boolean __toBool(Object o) { return asBool(o); }')
        self._emit('')
        self._emit('    private int __len(Object o) {')
        self._emit('        if (o instanceof java.util.List) return ((java.util.List<?>) o).size();')
        self._emit('        if (o instanceof String) return ((String) o).length();')
        self._emit('        return 0;')
        self._emit('    }')
        self._emit('')
        self._emit('    private Object __at(Object o, int index) {')
        self._emit('        if (o instanceof java.util.List) {')
        self._emit('            java.util.List<?> list = (java.util.List<?>) o;')
        self._emit('            if (index < 0 || index >= list.size()) return "";')
        self._emit('            Object v = list.get(index);')
        self._emit('            return v == null ? "" : v;')
        self._emit('        }')
        self._emit('        String s = __str(o);')
        self._emit('        if (index < 0 || index >= s.length()) return "";')
        self._emit('        return String.valueOf(s.charAt(index));')
        self._emit('    }')
        self._emit('')
        self._emit('    private ArrayList<Object> __listOf(Object... items) {')
        self._emit('        ArrayList<Object> out = new ArrayList<>();')
        self._emit('        for (Object o : items) out.add(o);')
        self._emit('        return out;')
        self._emit('    }')
        self._emit('')
        # ---------- 字典 ----------
        self._emit('    private java.util.HashMap<String, Object> __mapOf(Object... kv) {')
        self._emit('        java.util.HashMap<String, Object> out = new java.util.HashMap<>();')
        self._emit('        for (int i = 0; i + 1 < kv.length; i += 2) {')
        self._emit('            out.put(__str(kv[i]), kv[i + 1]);')
        self._emit('        }')
        self._emit('        return out;')
        self._emit('    }')
        self._emit('')
        self._emit('    private Object __getIn(Object o, Object key) {')
        self._emit('        if (o instanceof java.util.Map) {')
        self._emit('            Object v = ((java.util.Map<?, ?>) o).get(__str(key));')
        self._emit('            return v == null ? "" : v;')
        self._emit('        }')
        self._emit('        return __at(o, __toInt(key));')
        self._emit('    }')
        self._emit('')
        self._emit('    @SuppressWarnings("unchecked")')
        self._emit('    private void __put(Object m, Object k, Object v) {')
        self._emit('        if (m instanceof java.util.Map) {')
        self._emit('            ((java.util.Map<String, Object>) m).put(__str(k), v);')
        self._emit('        }')
        self._emit('    }')
        self._emit('')
        self._emit('    @SuppressWarnings("unchecked")')
        self._emit('    private boolean __removeValue(Object list, Object value) {')
        self._emit('        if (list instanceof java.util.List) {')
        self._emit('            java.util.List<Object> l = (java.util.List<Object>) list;')
        self._emit('            for (int i = 0; i < l.size(); i++) {')
        self._emit('                if (__eq(l.get(i), value)) { l.remove(i); return true; }')
        self._emit('            }')
        self._emit('        }')
        self._emit('        return false;')
        self._emit('    }')
        self._emit('')
        self._emit('    private ArrayList<Object> __keys(Object m) {')
        self._emit('        ArrayList<Object> out = new ArrayList<>();')
        self._emit('        if (m instanceof java.util.Map) {')
        self._emit('            for (Object k : ((java.util.Map<?, ?>) m).keySet()) {')
        self._emit('                out.add(__str(k));')
        self._emit('            }')
        self._emit('        }')
        self._emit('        return out;')
        self._emit('    }')
        self._emit('')
        self._emit('    private boolean __hasKey(Object m, Object k) {')
        self._emit('        return (m instanceof java.util.Map)')
        self._emit('            && ((java.util.Map<?, ?>) m).containsKey(__str(k));')
        self._emit('    }')
        self._emit('')
        self._emit('    @SuppressWarnings("unchecked")')
        self._emit('    private java.util.HashMap<String, Object> asMap(Object o) {')
        self._emit('        if (o instanceof java.util.HashMap) {')
        self._emit('            return (java.util.HashMap<String, Object>) o;')
        self._emit('        }')
        self._emit('        return new java.util.HashMap<>();')
        self._emit('    }')
        self._emit('')
        self._emit('    private String __mapToJson(java.util.HashMap<String, Object> m) {')
        self._emit('        JSONObject o = new JSONObject();')
        self._emit('        for (java.util.Map.Entry<String, Object> e : m.entrySet()) {')
        self._emit('            try { o.put(e.getKey(), e.getValue()); } catch (Exception ex) { }')
        self._emit('        }')
        self._emit('        return o.toString();')
        self._emit('    }')
        self._emit('')
        self._emit('    private java.util.HashMap<String, Object> __loadMap(String key) {')
        self._emit('        java.util.HashMap<String, Object> out = new java.util.HashMap<>();')
        self._emit('        try {')
        self._emit('            JSONObject o = new JSONObject(__prefs.getString(key, "{}"));')
        self._emit('            java.util.Iterator<String> it = o.keys();')
        self._emit('            while (it.hasNext()) {')
        self._emit('                String k = it.next();')
        self._emit('                out.put(k, o.opt(k));')
        self._emit('            }')
        self._emit('        } catch (Exception e) { }')
        self._emit('        return out;')
        self._emit('    }')
        self._emit('')
        self._emit('    private String __substr(Object s, int start, int len) {')
        self._emit('        String t = __str(s);')
        self._emit('        if (start < 0) start = 0;')
        self._emit('        if (start >= t.length()) return "";')
        self._emit('        int end = (len < 0) ? t.length() : start + len;')
        self._emit('        if (end > t.length()) end = t.length();')
        self._emit('        if (end <= start) return "";')
        self._emit('        return t.substring(start, end);')
        self._emit('    }')
        self._emit('')
        self._emit('    private ArrayList<Object> __split(Object s, Object sep) {')
        self._emit('        ArrayList<Object> out = new ArrayList<>();')
        self._emit('        String t = __str(s);')
        self._emit('        String d = __str(sep);')
        self._emit('        if (d.isEmpty()) { out.add(t); return out; }')
        self._emit('        int i = 0;')
        self._emit('        while (true) {')
        self._emit('            int j = t.indexOf(d, i);')
        self._emit('            if (j < 0) { out.add(t.substring(i)); break; }')
        self._emit('            out.add(t.substring(i, j));')
        self._emit('            i = j + d.length();')
        self._emit('        }')
        self._emit('        return out;')
        self._emit('    }')
        self._emit('')
        self._emit('    private String __join(Object list, Object sep) {')
        self._emit('        ArrayList<Object> items = asList(list);')
        self._emit('        StringBuilder sb = new StringBuilder();')
        self._emit('        for (int i = 0; i < items.size(); i++) {')
        self._emit('            if (i > 0) sb.append(__str(sep));')
        self._emit('            sb.append(__str(items.get(i)));')
        self._emit('        }')
        self._emit('        return sb.toString();')
        self._emit('    }')
        self._emit('')
        self._emit('    private int __randInt(int n) {')
        self._emit('        if (n <= 0) return 0;')
        self._emit('        return new java.util.Random().nextInt(n);')
        self._emit('    }')
        self._emit('')
        self._emit('    private String __now() {')
        self._emit('        return new java.text.SimpleDateFormat(')
        self._emit('            "yyyy-MM-dd HH:mm:ss", java.util.Locale.US)')
        self._emit('            .format(new java.util.Date());')
        self._emit('    }')
        self._emit('')
        # ---------- 正则 ----------
        self._emit('    private boolean __regexMatch(Object s, Object pat) {')
        self._emit('        try {')
        self._emit('            return java.util.regex.Pattern.compile(__str(pat))')
        self._emit('                .matcher(__str(s)).find();')
        self._emit('        } catch (Exception e) { return false; }')
        self._emit('    }')
        self._emit('')
        self._emit('    private String __regexFind(Object s, Object pat) {')
        self._emit('        try {')
        self._emit('            java.util.regex.Matcher m = java.util.regex.Pattern')
        self._emit('                .compile(__str(pat)).matcher(__str(s));')
        self._emit('            return m.find() ? m.group() : "";')
        self._emit('        } catch (Exception e) { return ""; }')
        self._emit('    }')
        self._emit('')
        self._emit('    private ArrayList<Object> __regexAll(Object s, Object pat) {')
        self._emit('        ArrayList<Object> out = new ArrayList<>();')
        self._emit('        try {')
        self._emit('            java.util.regex.Matcher m = java.util.regex.Pattern')
        self._emit('                .compile(__str(pat)).matcher(__str(s));')
        self._emit('            while (m.find()) out.add(m.group());')
        self._emit('        } catch (Exception e) { }')
        self._emit('        return out;')
        self._emit('    }')
        self._emit('')
        self._emit('    private String __regexReplace(Object s, Object pat, Object repl) {')
        self._emit('        try {')
        self._emit('            return java.util.regex.Pattern.compile(__str(pat))')
        self._emit('                .matcher(__str(s)).replaceAll(__str(repl));')
        self._emit('        } catch (Exception e) { return __str(s); }')
        self._emit('    }')
        self._emit('')
        # ---------- 列表算法 ----------
        self._emit('    @SuppressWarnings("unchecked")')
        self._emit('    private void __sort(Object list) {')
        self._emit('        if (!(list instanceof java.util.List)) return;')
        self._emit('        java.util.Collections.sort((java.util.List<Object>) list,')
        self._emit('            (a, b) -> __str(a).compareTo(__str(b)));')
        self._emit('    }')
        self._emit('')
        self._emit('    @SuppressWarnings("unchecked")')
        self._emit('    private void __reverse(Object list) {')
        self._emit('        if (list instanceof java.util.List) {')
        self._emit('            java.util.Collections.reverse((java.util.List<Object>) list);')
        self._emit('        }')
        self._emit('    }')
        self._emit('')
        self._emit('    private int __indexOfValue(Object list, Object v) {')
        self._emit('        if (!(list instanceof java.util.List)) return -1;')
        self._emit('        java.util.List<?> l = (java.util.List<?>) list;')
        self._emit('        for (int i = 0; i < l.size(); i++) {')
        self._emit('            if (__eq(l.get(i), v)) return i;')
        self._emit('        }')
        self._emit('        return -1;')
        self._emit('    }')
        self._emit('')
        self._emit('    private double __sum(Object list) {')
        self._emit('        double s = 0;')
        self._emit('        if (list instanceof java.util.List) {')
        self._emit('            for (Object o : (java.util.List<?>) list) s += __toFloat(o);')
        self._emit('        }')
        self._emit('        return s;')
        self._emit('    }')
        self._emit('')
        # ---------- 文件（应用私有目录） ----------
        self._emit('    private boolean __writeFile(Object name, Object text) {')
        self._emit('        try {')
        self._emit('            java.io.FileOutputStream f = new java.io.FileOutputStream(')
        self._emit('                new java.io.File(getFilesDir(), __str(name)));')
        self._emit('            f.write(__str(text).getBytes("UTF-8"));')
        self._emit('            f.close();')
        self._emit('            return true;')
        self._emit('        } catch (Exception e) { return false; }')
        self._emit('    }')
        self._emit('')
        self._emit('    private String __readFile(Object name) {')
        self._emit('        try {')
        self._emit('            java.io.File f = new java.io.File(getFilesDir(), __str(name));')
        self._emit('            if (!f.exists()) return "";')
        self._emit('            BufferedReader r = new BufferedReader(')
        self._emit('                new java.io.InputStreamReader(')
        self._emit('                    new java.io.FileInputStream(f), "UTF-8"));')
        self._emit('            StringBuilder sb = new StringBuilder();')
        self._emit('            String line;')
        self._emit('            boolean first = true;')
        self._emit('            while ((line = r.readLine()) != null) {')
        self._emit('                if (!first) sb.append("\\n");')
        self._emit('                sb.append(line);')
        self._emit('                first = false;')
        self._emit('            }')
        self._emit('            r.close();')
        self._emit('            return sb.toString();')
        self._emit('        } catch (Exception e) { return ""; }')
        self._emit('    }')
        self._emit('')
        self._emit('    private boolean __deleteFile(Object name) {')
        self._emit('        try {')
        self._emit('            return new java.io.File(getFilesDir(), __str(name)).delete();')
        self._emit('        } catch (Exception e) { return false; }')
        self._emit('    }')
        self._emit('')
        # ---------- 结构化持久化（JSON 文件） ----------
        self._emit('    private String __jsonText(Object v) {')
        self._emit('        Object j = __toJsonValue(v);')
        self._emit('        if (j instanceof java.util.Map) {')
        self._emit('            return new org.json.JSONObject('
                   '(java.util.Map<?, ?>) j).toString();')
        self._emit('        }')
        self._emit('        if (j instanceof java.util.List) {')
        self._emit('            return new org.json.JSONArray('
                   '(java.util.List<?>) j).toString();')
        self._emit('        }')
        self._emit('        if (j instanceof String) '
                   'return org.json.JSONObject.quote((String) j);')
        self._emit('        return __str(v);')
        self._emit('    }')
        self._emit('')
        self._emit('    private Object __fromJsonValue(Object v) {')
        self._emit('        if (v instanceof org.json.JSONObject) {')
        self._emit('            java.util.HashMap<String, Object> m = '
                   'new java.util.HashMap<>();')
        self._emit('            org.json.JSONObject o = (org.json.JSONObject) v;')
        self._emit('            java.util.Iterator<String> it = o.keys();')
        self._emit('            while (it.hasNext()) {')
        self._emit('                String k = it.next();')
        self._emit('                m.put(k, __fromJsonValue(o.opt(k)));')
        self._emit('            }')
        self._emit('            return m;')
        self._emit('        }')
        self._emit('        if (v instanceof org.json.JSONArray) {')
        self._emit('            org.json.JSONArray a = (org.json.JSONArray) v;')
        self._emit('            ArrayList<Object> l = new ArrayList<>();')
        self._emit('            for (int i = 0; i < a.length(); i++) {')
        self._emit('                l.add(__fromJsonValue(a.opt(i)));')
        self._emit('            }')
        self._emit('            return l;')
        self._emit('        }')
        self._emit('        return v;')
        self._emit('    }')
        self._emit('')
        self._emit('    private boolean __saveJson(Object name, Object value) {')
        self._emit('        try {')
        self._emit('            return __writeFile(name, __jsonText(value));')
        self._emit('        } catch (Exception e) { return false; }')
        self._emit('    }')
        self._emit('')
        self._emit('    @SuppressWarnings("unchecked")')
        self._emit('    private ArrayList<Object> __loadJsonList(Object name) {')
        self._emit('        try {')
        self._emit('            Object v = new org.json.JSONTokener(__readFile(name))')
        self._emit('                .nextValue();')
        self._emit('            Object c = __fromJsonValue(v);')
        self._emit('            if (c instanceof java.util.List) {')
        self._emit('                return new ArrayList<>((java.util.List<Object>) c);')
        self._emit('            }')
        self._emit('        } catch (Exception e) { }')
        self._emit('        return new ArrayList<>();')
        self._emit('    }')
        self._emit('')
        self._emit('    @SuppressWarnings("unchecked")')
        self._emit('    private java.util.HashMap<String, Object> '
                   '__loadJsonMap(Object name) {')
        self._emit('        try {')
        self._emit('            Object v = new org.json.JSONTokener(__readFile(name))')
        self._emit('                .nextValue();')
        self._emit('            Object c = __fromJsonValue(v);')
        self._emit('            if (c instanceof java.util.Map) {')
        self._emit('                return new java.util.HashMap<>('
                   '(java.util.Map<String, Object>) c);')
        self._emit('            }')
        self._emit('        } catch (Exception e) { }')
        self._emit('        return new java.util.HashMap<>();')
        self._emit('    }')
        self._emit('')
        # ---------- 设备能力 ----------
        self._emit('    private void __startTimer(final int ms, final boolean once,')
        self._emit('                            final Runnable body) {')
        self._emit('        final Runnable[] self = new Runnable[1];')
        self._emit('        self[0] = new Runnable() {')
        self._emit('            public void run() {')
        self._emit('                try { body.run(); } catch (Exception e) { }')
        self._emit('                if (!once) __handler.postDelayed(self[0], '
                   'Math.max(1, ms));')
        self._emit('            }')
        self._emit('        };')
        self._emit('        __timers.add(self[0]);')
        self._emit('        __handler.postDelayed(self[0], Math.max(1, ms));')
        self._emit('    }')
        self._emit('')
        self._emit('    private void __clearTimers() {')
        self._emit('        for (Runnable r : __timers) __handler.removeCallbacks(r);')
        self._emit('        __timers.clear();')
        self._emit('    }')
        self._emit('')
        self._emit('    private void __vibrate(Object ms) {')
        self._emit('        try {')
        self._emit('            android.os.Vibrator v = (android.os.Vibrator)')
        self._emit('                getSystemService(android.content.Context.VIBRATOR_SERVICE);')
        self._emit('            if (v != null) v.vibrate(__toInt(ms));')
        self._emit('        } catch (Exception e) { }')
        self._emit('    }')
        self._emit('')
        self._emit('    private void __clipboardCopy(Object text) {')
        self._emit('        try {')
        self._emit('            android.content.ClipboardManager cm = '
                   '(android.content.ClipboardManager)')
        self._emit('                getSystemService(android.content.Context.CLIPBOARD_SERVICE);')
        self._emit('            if (cm != null) cm.setPrimaryClip(')
        self._emit('                android.content.ClipData.newPlainText("mobph", __str(text)));')
        self._emit('        } catch (Exception e) { }')
        self._emit('    }')
        self._emit('')
        self._emit('    private String __clipboardPaste() {')
        self._emit('        try {')
        self._emit('            android.content.ClipboardManager cm = '
                   '(android.content.ClipboardManager)')
        self._emit('                getSystemService(android.content.Context.CLIPBOARD_SERVICE);')
        self._emit('            if (cm != null && cm.hasPrimaryClip()')
        self._emit('                    && cm.getPrimaryClip().getItemCount() > 0) {')
        self._emit('                return __str(cm.getPrimaryClip().getItemAt(0)'
                   '.coerceToText(this));')
        self._emit('            }')
        self._emit('        } catch (Exception e) { }')
        self._emit('        return "";')
        self._emit('    }')
        self._emit('')
        self._emit('    private void __openUrl(Object url) {')
        self._emit('        try {')
        self._emit('            Intent i = new Intent(Intent.ACTION_VIEW, '
                   'Uri.parse(__str(url)));')
        self._emit('            i.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);')
        self._emit('            startActivity(i);')
        self._emit('        } catch (Exception e) {')
        self._emit('            Toast.makeText(this, "打不开这个链接", '
                   'Toast.LENGTH_SHORT).show();')
        self._emit('        }')
        self._emit('    }')
        self._emit('')
        self._emit('    private void __shareText(Object text) {')
        self._emit('        try {')
        self._emit('            Intent i = new Intent(Intent.ACTION_SEND);')
        self._emit('            i.setType("text/plain");')
        self._emit('            i.putExtra(Intent.EXTRA_TEXT, __str(text));')
        self._emit('            startActivity(Intent.createChooser(i, "分享到"));')
        self._emit('        } catch (Exception e) { }')
        self._emit('    }')
        self._emit('')
        # ---------- 日期时间 ----------
        self._emit('    private double __nowMs() { return System.currentTimeMillis(); }')
        self._emit('')
        self._emit('    private String __formatDate(Object ms, Object fmt) {')
        self._emit('        try {')
        self._emit('            return new java.text.SimpleDateFormat(__str(fmt),')
        self._emit('                java.util.Locale.US).format(')
        self._emit('                new java.util.Date((long) __toFloat(ms)));')
        self._emit('        } catch (Exception e) { return ""; }')
        self._emit('    }')
        self._emit('')
        self._emit('    private double __parseDate(Object s, Object fmt) {')
        self._emit('        try {')
        self._emit('            return new java.text.SimpleDateFormat(__str(fmt),')
        self._emit('                java.util.Locale.US).parse(__str(s)).getTime();')
        self._emit('        } catch (Exception e) { return 0; }')
        self._emit('    }')
        self._emit('')
        self._emit('    private int __datePart(Object ms, Object part) {')
        self._emit('        java.util.Calendar c = java.util.Calendar.getInstance();')
        self._emit('        c.setTimeInMillis((long) __toFloat(ms));')
        self._emit('        switch (__str(part)) {')
        self._emit('            case "year": return c.get(java.util.Calendar.YEAR);')
        self._emit('            case "month": return c.get(java.util.Calendar.MONTH) + 1;')
        self._emit('            case "day": return c.get(java.util.Calendar.DAY_OF_MONTH);')
        self._emit('            case "hour": return c.get(java.util.Calendar.HOUR_OF_DAY);')
        self._emit('            case "minute": return c.get(java.util.Calendar.MINUTE);')
        self._emit('            case "second": return c.get(java.util.Calendar.SECOND);')
        self._emit('            case "weekday": return c.get(java.util.Calendar.DAY_OF_WEEK);')
        self._emit('            default: return 0;')
        self._emit('        }')
        self._emit('    }')
        self._emit('')
        # ---------- URL / 网络 ----------
        self._emit('    private String __urlEncode(Object s) {')
        self._emit('        try { return java.net.URLEncoder.encode(__str(s), "UTF-8"); }')
        self._emit('        catch (Exception e) { return __str(s); }')
        self._emit('    }')
        self._emit('')
        self._emit('    private String __urlDecode(Object s) {')
        self._emit('        try { return java.net.URLDecoder.decode(__str(s), "UTF-8"); }')
        self._emit('        catch (Exception e) { return __str(s); }')
        self._emit('    }')
        self._emit('')
        self._emit('    private void __httpTimeout(Object ms) {')
        self._emit('        int v = __toInt(ms);')
        self._emit('        if (v > 0) __httpTimeoutMs = v;')
        self._emit('    }')
        self._emit('')
        # ---------- 国际化 / 主题 ----------
        self._emit('    private java.util.Map<String, String> __stringMap;')
        self._emit('')
        self._emit('    private java.util.Map<String, String> __buildStrings() {')
        self._emit('        java.util.Map<String, String> out = new java.util.HashMap<>();')
        langs = list(p.strings.keys())
        if langs:
            self._emit('        String lang = java.util.Locale.getDefault().getLanguage();')
            for i, lang in enumerate(langs):
                head = 'if' if i == 0 else '} else if'
                self._emit(f'        {head} (lang.equals("{_esc(lang)}")) {{')
                for k, v in p.strings[lang].items():
                    self._emit(f'            out.put("{_esc(k)}", "{_esc(v)}");')
            self._emit('        } else {')
            for k, v in p.strings[langs[0]].items():
                self._emit(f'            out.put("{_esc(k)}", "{_esc(v)}");')
            self._emit('        }')
        self._emit('        return out;')
        self._emit('    }')
        self._emit('')
        self._emit('    private String __t(String key) {')
        self._emit('        if (__stringMap == null) __stringMap = __buildStrings();')
        self._emit('        String v = __stringMap.get(key);')
        self._emit('        return v == null ? key : v;')
        self._emit('    }')
        self._emit('')
        self._emit('    private boolean __isDark() {')
        self._emit('        int mode = getResources().getConfiguration().uiMode')
        self._emit('            & android.content.res.Configuration.UI_MODE_NIGHT_MASK;')
        self._emit('        return mode == android.content.res.Configuration.UI_MODE_NIGHT_YES;')
        self._emit('    }')
        self._emit('')
        self._emit('    private Object __jsonRoot(String json) {')
        self._emit('        try { return new JSONObject(json); } catch (Exception e) { }')
        self._emit('        try { return new JSONArray(json); } catch (Exception e) { }')
        self._emit('        return null;')
        self._emit('    }')
        self._emit('')
        self._emit('    private ArrayList<Object> __jsonList(String json, String path) {')
        self._emit('        ArrayList<Object> out = new ArrayList<>();')
        self._emit('        try {')
        self._emit('            Object cur = __jsonRoot(json);')
        self._emit('            if (cur == null) return out;')
        self._emit('            if (path != null && !path.isEmpty()) {')
        self._emit('                for (String p : path.split("\\\\.")) {')
        self._emit('                    if (cur instanceof JSONObject) {')
        self._emit('                        cur = ((JSONObject) cur).opt(p);')
        self._emit('                    } else if (cur instanceof JSONArray) {')
        self._emit('                        cur = ((JSONArray) cur).opt(Integer.parseInt(p));')
        self._emit('                    } else { cur = null; break; }')
        self._emit('                    if (cur == null || cur == JSONObject.NULL) { cur = null; break; }')
        self._emit('                }')
        self._emit('            }')
        self._emit('            if (cur instanceof JSONArray) {')
        self._emit('                JSONArray arr = (JSONArray) cur;')
        self._emit('                for (int i = 0; i < arr.length(); i++) {')
        self._emit('                    Object v = arr.opt(i);')
        self._emit('                    if (v == null || v == JSONObject.NULL) out.add("");')
        self._emit('                    else if (v instanceof JSONObject || v instanceof JSONArray) out.add(v.toString());')
        self._emit('                    else out.add(String.valueOf(v));')
        self._emit('                }')
        self._emit('            }')
        self._emit('        } catch (Exception e) { }')
        self._emit('        return out;')
        self._emit('    }')
        self._emit('')
        self._emit('    private int dp(int v) {')
        self._emit('        return (int) TypedValue.applyDimension(')
        self._emit('            TypedValue.COMPLEX_UNIT_DIP, v,')
        self._emit('            getResources().getDisplayMetrics());')
        self._emit('    }')
        self._emit('')
        self._emit('    private GradientDrawable roundedBg(int color, int radiusDp) {')
        self._emit('        GradientDrawable bg = new GradientDrawable();')
        self._emit('        bg.setColor(color);')
        self._emit('        if (radiusDp > 0) bg.setCornerRadius(dp(radiusDp));')
        self._emit('        return bg;')
        self._emit('    }')
        self._emit('')
        self._emit('    private GradientDrawable roundedBg(int color, int radiusDp, int strokeDp, int strokeColor) {')
        self._emit('        GradientDrawable bg = roundedBg(color, radiusDp);')
        self._emit('        if (strokeDp > 0) bg.setStroke(dp(strokeDp), strokeColor);')
        self._emit('        return bg;')
        self._emit('    }')
        self._emit('')
        self._emit('    private LinearLayout.LayoutParams LP(int w, int h) {')
        self._emit('        return new LinearLayout.LayoutParams(w, h);')
        self._emit('    }')
        self._emit('    private LinearLayout.LayoutParams LP(int w, int h, int m) {')
        self._emit('        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(w, h);')
        self._emit('        if (m > 0) lp.setMargins(dp(m), dp(m), dp(m), dp(m));')
        self._emit('        return lp;')
        self._emit('    }')
        self._emit('    private LinearLayout.LayoutParams LPW(int w, int h, float weight) {')
        self._emit('        return new LinearLayout.LayoutParams(w, h, weight);')
        self._emit('    }')
        self._emit('    private LinearLayout.LayoutParams LPW(int w, int h, int m, float weight) {')
        self._emit('        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(w, h, weight);')
        self._emit('        if (m > 0) lp.setMargins(dp(m), dp(m), dp(m), dp(m));')
        self._emit('        return lp;')
        self._emit('    }')
        self._emit('')
        # GridLayout 的布局参数：宽度按列权重平分
        self._emit('    private android.widget.GridLayout.LayoutParams GLP('
                   'int h, int m, float weight) {')
        self._emit('        android.widget.GridLayout.LayoutParams p =')
        self._emit('            new android.widget.GridLayout.LayoutParams();')
        self._emit('        p.width = 0;')
        self._emit('        p.height = h;')
        self._emit('        p.columnSpec = android.widget.GridLayout.spec('
                   'android.widget.GridLayout.UNDEFINED, weight);')
        self._emit('        if (m > 0) p.setMargins(dp(m), dp(m), dp(m), dp(m));')
        self._emit('        return p;')
        self._emit('    }')
        self._emit('')

        for h in self.event_handlers:
            self.lines.append(h)

        for r in self.loop_renders:
            self.lines.append(r)

        self._emit('}')
        return '\n'.join(self.lines)

    def _emit_pull_scroll(self):
        """手写的下拉刷新（不依赖 androidx）。"""
        self._emit('    static class PullScroll extends ScrollView {')
        self._emit('        interface OnPull { void onPull(); }')
        self._emit('        private OnPull __cb;')
        self._emit('        private float __startY;')
        self._emit('        private boolean __armed;')
        self._emit('        private final int __threshold;')
        self._emit('        PullScroll(Context c) {')
        self._emit('            super(c);')
        self._emit('            __threshold = (int) (110 * '
                   'c.getResources().getDisplayMetrics().density);')
        self._emit('        }')
        self._emit('        void setOnPull(OnPull cb) { __cb = cb; }')
        self._emit('        @Override public boolean onTouchEvent(MotionEvent e) {')
        self._emit('            switch (e.getActionMasked()) {')
        self._emit('                case MotionEvent.ACTION_DOWN:')
        self._emit('                    __startY = e.getY();')
        self._emit('                    __armed = getScrollY() == 0;')
        self._emit('                    break;')
        self._emit('                case MotionEvent.ACTION_MOVE:')
        self._emit('                    if (__armed && e.getY() - __startY > __threshold) {')
        self._emit('                        __armed = false;')
        self._emit('                        if (__cb != null) __cb.onPull();')
        self._emit('                    }')
        self._emit('                    break;')
        self._emit('                default:')
        self._emit('                    __armed = false;')
        self._emit('                    break;')
        self._emit('            }')
        self._emit('            return super.onTouchEvent(e);')
        self._emit('        }')
        self._emit('    }')
        self._emit('')

    def _build_page(self, page: IRPage):
        events = getattr(page, 'events', {}) or {}
        has_refresh = 'refresh' in events
        self._emit('    private void build_%s() {', page.name)
        if has_refresh:
            self._emit('        PullScroll __sc = new PullScroll(this);')
            self._emit('        __sc.setOnPull(() -> handle_%s_refresh());',
                       page.name)
            self._register_handler_body(events['refresh'],
                                        f'handle_{page.name}_refresh')
        else:
            self._emit('        ScrollView __sc = new ScrollView(this);')
        self._emit('        __sc.setFillViewport(true);')
        self._emit('        LinearLayout __page = new LinearLayout(this);')
        self._emit('        __page.setOrientation(LinearLayout.VERTICAL);')
        self._emit('        __sc.addView(__page, new FrameLayout.LayoutParams(-1, -1));')
        self._emit('        __root.addView(__sc, new FrameLayout.LayoutParams(-1, -1));')
        for w in page.children:
            self._widget_or_for(w, '__page', page.name, is_direct_child=True)
        self._emit('    }')
        self._emit('')

    def _widget_or_for(self, w, parent, page_name, is_direct_child=False,
                       scope_vars=None):
        if isinstance(w, IRForWidget):
            cvar = f'__list{w.id}'
            self._emit('        %s = new LinearLayout(this);', cvar)
            self._emit('        %s.setOrientation(LinearLayout.VERTICAL);', cvar)
            self._emit('        %s.addView(%s, LP(-1, -2, 0));', parent, cvar)
        else:
            self._widget(w, parent, page_name, is_direct_child, scope_vars)

    def _gen_loops_in(self, w, page_name, outer_scope):
        if isinstance(w, IRForWidget):
            self._gen_one_loop(w, page_name, outer_scope)
            for c in w.body:
                self._gen_loops_in(c, page_name, outer_scope | {w.var})
        elif isinstance(w, IRWidget):
            for c in w.children:
                self._gen_loops_in(c, page_name, outer_scope)

    def _child_lines(self, children, parent, page_name, ind, indent, scope_vars,
                     is_loop_body, loop_var):
        """容器里的子节点：for 列表先建容器，其余递归生成。"""
        lines = []
        for c in children:
            if isinstance(c, IRForWidget):
                cvar = f'__list{c.id}'
                lines.append(f'{ind}{cvar} = new LinearLayout(this);')
                lines.append(f'{ind}{cvar}.setOrientation(LinearLayout.VERTICAL);')
                if self._var_kind.get(parent) == 'grid':
                    lines.append(f'{ind}{parent}.addView({cvar}, GLP(-2, 0, 1f));')
                else:
                    lines.append(f'{ind}{parent}.addView({cvar}, LP(-1, -2, 0));')
            else:
                lines.extend(self._gen_widget_lines(
                    c, parent, page_name, indent, scope_vars,
                    is_direct_child=False, is_loop_body=is_loop_body,
                    loop_var=loop_var))
        return lines

    def _gen_one_loop(self, fw: IRForWidget, page_name, outer_scope):
        loop_n = fw.id
        cvar = f'__list{loop_n}'
        rows = f'__rows{loop_n}'
        views = f'__rowViews{loop_n}'
        tpls = f'__rowTpls{loop_n}'
        idx = f'__idx{loop_n}'
        data = f'__data{loop_n}'
        same = f'__same{loop_n}'
        i = f'__i{loop_n}'
        k = f'__k{loop_n}'
        j = f'__j{loop_n}'
        method_name = f'render_loop_{loop_n}'
        self.loop_calls.append(method_name)

        lines = [f'    private void {method_name}() {{']
        lines.append(f'        if ({cvar} == null) return;')
        # 列表数据没变就不重建：输入框不会因为别的变量变化而丢焦点
        if isinstance(fw.list_expr, VarRef):
            lines.append(f'        if (!__forceRender '
                         f'&& !__dirty.contains("{fw.list_expr.name}")) return;')
        lines.append(f'        java.util.ArrayList<Object> {data} = '
                     f'new java.util.ArrayList<>({gen_expr(fw.list_expr)});')

        # 增量更新：算出相同前缀，只删尾部差异行、只加新增行
        lines.append(f'        int {same} = 0;')
        lines.append('        if (!__forceRender) {')
        lines.append(f'            int __c = Math.min({rows}.size(), {data}.size());')
        lines.append(f'            while ({same} < __c && __eq({rows}.get({same}), '
                     f'{data}.get({same}))) {same}++;')
        lines.append(f'            while ({rows}.size() > {same}) {{')
        lines.append(f'                {cvar}.removeViewAt({rows}.size() - 1);')
        lines.append(f'                {rows}.remove({rows}.size() - 1);')
        lines.append(f'                {views}.remove({views}.size() - 1);')
        lines.append(f'                {tpls}.remove({tpls}.size() - 1);')
        lines.append('            }')
        # 前缀里没变的行：复用视图，只刷新文本
        lines.append(f'            for (int {k} = 0; {k} < {same}; {k}++) {{')
        lines.append(f'                Object {fw.var} = {data}.get({k});')
        lines.append(f'                {rows}.set({k}, {fw.var});')
        lines.append(f'                java.util.ArrayList<TextView> __vs = {views}.get({k});')
        lines.append(f'                java.util.ArrayList<String> __ts = {tpls}.get({k});')
        lines.append(f'                for (int {j} = 0; {j} < __vs.size(); {j}++) {{')
        lines.append(f'                    __vs.get({j}).setText('
                     f'__rowRender(__ts.get({j}), "{fw.var}", {fw.var}));')
        lines.append('                }')
        lines.append('            }')
        lines.append('        } else {')
        lines.append(f'            {cvar}.removeAllViews();')
        lines.append(f'            {rows}.clear();')
        lines.append(f'            {views}.clear();')
        lines.append(f'            {tpls}.clear();')
        lines.append(f'            {same} = 0;')
        lines.append('        }')

        # 追加差异部分（只有这一段生成代码）
        lines.append(f'        for (int {i} = {same}; {i} < {data}.size(); {i}++) {{')
        lines.append(f'            Object {fw.var} = {data}.get({i});')
        lines.append(f'            final int {idx} = {i};')
        lines.append('            LinearLayout __row = new LinearLayout(this);')
        lines.append('            __row.setOrientation(LinearLayout.VERTICAL);')
        lines.append(f'            {rows}.add({fw.var});')
        lines.append('            java.util.ArrayList<TextView> __vs = '
                     'new java.util.ArrayList<>();')
        lines.append('            java.util.ArrayList<String> __ts = '
                     'new java.util.ArrayList<>();')

        scope = set(outer_scope); scope.add(fw.var)
        saved = (self._row_views_var, self._row_tpls_var, self._row_var,
                 self._row_rows_var, self._row_index_var)
        self._row_views_var, self._row_tpls_var = '__vs', '__ts'
        self._row_var = fw.var
        self._row_rows_var = rows
        self._row_index_var = idx
        try:
            for c in fw.body:
                lines.extend(self._gen_widget_lines(
                    c, '__row', page_name, indent=3, scope_vars=scope,
                    is_loop_body=True, loop_var=fw.var))
        finally:
            (self._row_views_var, self._row_tpls_var, self._row_var,
             self._row_rows_var, self._row_index_var) = saved

        lines.append(f'            {views}.add(__vs);')
        lines.append(f'            {tpls}.add(__ts);')
        lines.append(f'            {cvar}.addView(__row, LP(-1, -2, 0));')
        lines.append('        }')
        lines.append('    }')
        lines.append('')
        self.loop_renders.append('\n'.join(lines))

    def _widget(self, w, parent, page_name, is_direct_child=False, scope_vars=None):
        for line in self._gen_widget_lines(w, parent, page_name,
                                             indent=2, scope_vars=scope_vars,
                                             is_direct_child=is_direct_child):
            self.lines.append(line)

    def _gen_widget_lines(self, w, parent, page_name, indent, scope_vars,
                           is_direct_child=False, is_loop_body=False, loop_var=None):
        ind = '        ' * (indent - 1)
        prefix = '__w' if is_loop_body else 'w'
        var = f'{prefix}{w.id}'
        t = w.type
        lines = []

        def emit(s, *args):
            lines.append((s % args) if args else s)

        if isinstance(w, IRForWidget):
            cvar = f'__list{w.id}'
            emit(f'{ind}{cvar} = new LinearLayout(this);')
            emit(f'{ind}{cvar}.setOrientation(LinearLayout.VERTICAL);')
            emit(f'{ind}{parent}.addView({cvar}, LP(-1, -2, 0));')
            return lines

        if t in ('column', 'row', 'card'):
            emit(f'{ind}LinearLayout {var} = new LinearLayout(this);')
            self._var_kind[var] = 'linear'
            if t == 'card':
                emit(f'{ind}{var}.setOrientation(LinearLayout.VERTICAL);')
            else:
                orient = 'VERTICAL' if t == 'column' else 'HORIZONTAL'
                emit(f'{ind}{var}.setOrientation(LinearLayout.{orient});')
            if t == 'card':
                fill = _color(w.props.get('fill', '#FFFFFF'))
                radius = _num(w.props.get('radius', 8))
                if 'border' in w.props or 'borderColor' in w.props:
                    stroke = _num(w.props.get('border', 1))
                    stroke_color = _color(w.props.get('borderColor', '#E0E0E0'))
                    emit(f'{ind}{var}.setBackground('
                         f'roundedBg({fill}, {radius}, {stroke}, {stroke_color}));')
                else:
                    emit(f'{ind}{var}.setBackground(roundedBg({fill}, {radius}));')
                if 'shadow' in w.props:
                    emit(f'{ind}{var}.setElevation(dp({_num(w.props["shadow"])}));')
            elif 'fill' in w.props:
                emit(f'{ind}{var}.setBackgroundColor({_color(w.props["fill"])});')
            if 'padding' in w.props:
                n = _num(w.props['padding'])
                emit(f'{ind}{var}.setPadding(dp({n}), dp({n}), dp({n}), dp({n}));')
            if 'align' in w.props:
                emit(f'{ind}{var}.setGravity(Gravity.{GRAVITY[w.props["align"]]});')
            lines.extend(self._emit_events(var, w, page_name, ind, loop_var))
            h_def = MATCH_PARENT if (is_direct_child and not is_loop_body) else WRAP_CONTENT
            emit(f'{ind}' + self._add_view_call(parent, var, w, MATCH_PARENT, h_def) + ';')
            lines.extend(self._child_lines(
                w.children, var, page_name, ind, indent, scope_vars,
                is_loop_body, loop_var))

        elif t == 'grid':
            cols = _num(w.props.get('columns', 2))
            emit(f'{ind}android.widget.GridLayout {var} = '
                 f'new android.widget.GridLayout(this);')
            emit(f'{ind}{var}.setColumnCount({cols});')
            emit(f'{ind}{var}.setUseDefaultMargins(false);')
            self._var_kind[var] = 'grid'
            if 'fill' in w.props:
                emit(f'{ind}{var}.setBackgroundColor({_color(w.props["fill"])});')
            if 'padding' in w.props:
                n = _num(w.props['padding'])
                emit(f'{ind}{var}.setPadding(dp({n}), dp({n}), dp({n}), dp({n}));')
            lines.extend(self._emit_events(var, w, page_name, ind, loop_var))
            h_def = MATCH_PARENT if (is_direct_child and not is_loop_body) else WRAP_CONTENT
            emit(f'{ind}{parent}.addView({var}, '
                 f'{self._lp_call(w, MATCH_PARENT, h_def)});')
            lines.extend(self._child_lines(
                w.children, var, page_name, ind, indent, scope_vars,
                is_loop_body, loop_var))

        elif t == 'tabbar':
            emit(f'{ind}LinearLayout {var} = new LinearLayout(this);')
            emit(f'{ind}{var}.setOrientation(LinearLayout.HORIZONTAL);')
            self._var_kind[var] = 'linear'
            bar_fill = _color(w.props.get('fill', '#FFFFFF'))
            normal = _color(w.props.get('color', '#8E8E93'))
            active = _color(w.props.get('textColor', '#007AFF'))
            if 'borderColor' in w.props:
                emit(f'{ind}{var}.setBackground(roundedBg({bar_fill}, 0, 1, '
                     f'{_color(w.props["borderColor"])}));')
            else:
                emit(f'{ind}{var}.setBackgroundColor({bar_fill});')
            bar_h = self._dim(w.props['height']) if 'height' in w.props else 'dp(56)'
            bar_margin = _num(w.props['margin']) if 'margin' in w.props else 0
            emit(f'{ind}{parent}.addView({var}, LP(-1, {bar_h}, {bar_margin}));')
            size = _num(w.props.get('size', 13))
            bold = 'true' if w.props.get('bold') else 'false'
            for c in w.children:
                if c.type != 'tab':
                    continue
                tvar = f'__tab{c.id}'
                page = c.props.get('go', '')
                tab_normal = _color(c.props.get('color',
                                                w.props.get('color', '#8E8E93')))
                tab_active = _color(c.props.get('textColor',
                                                w.props.get('textColor', '#007AFF')))
                emit(f'{ind}TextView {tvar} = new TextView(this);')
                emit(f'{ind}{tvar}.setText("{_esc(c.text or page)}");')
                emit(f'{ind}{tvar}.setGravity(Gravity.CENTER);')
                emit(f'{ind}{tvar}.setTextSize('
                     f'{_num(c.props.get("size", size))});')
                if c.props.get('bold') or bold == 'true':
                    emit(f'{ind}{tvar}.getPaint().setFakeBoldText(true);')
                emit(f'{ind}{tvar}.setTextColor("{page}".equals(__pageName) '
                     f'? {tab_active} : {tab_normal});')
                emit(f'{ind}{tvar}.setOnClickListener(v -> showPage("{page}"));')
                emit(f'{ind}{var}.addView({tvar}, LPW(0, -1, 0, 1f));')

        elif t == 'scroll':
            # 嵌套滚动容器：外层 ScrollView + 内层线性布局（高度要显式给，否则不会滚）
            inner = f'{var}_inner'
            emit(f'{ind}ScrollView {var} = new ScrollView(this);')
            emit(f'{ind}{var}.setFillViewport(true);')
            if 'fill' in w.props:
                emit(f'{ind}{var}.setBackgroundColor({_color(w.props["fill"])});')
            if 'padding' in w.props:
                n = _num(w.props['padding'])
                emit(f'{ind}{var}.setPadding(dp({n}), dp({n}), dp({n}), dp({n}));')
            lines.extend(self._emit_events(var, w, page_name, ind, loop_var))
            emit(f'{ind}' + self._add_view_call(parent, var, w,
                                                MATCH_PARENT, WRAP_CONTENT) + ';')
            emit(f'{ind}LinearLayout {inner} = new LinearLayout(this);')
            emit(f'{ind}{inner}.setOrientation(LinearLayout.VERTICAL);')
            emit(f'{ind}{var}.addView({inner}, '
                 f'new FrameLayout.LayoutParams(-1, -2));')
            self._var_kind[inner] = 'linear'
            lines.extend(self._child_lines(
                w.children, inner, page_name, ind, indent, scope_vars,
                is_loop_body, loop_var))

        elif t == 'text':
            emit(f'{ind}TextView {var} = new TextView(this);')
            tpl = w.text or ''
            if is_loop_body:
                if self._row_views_var and self._row_tpls_var:
                    # 登记行内文本控件 + 模板，行复用时只重设文本
                    emit(f'{ind}{self._row_views_var}.add({var});')
                    emit(f'{ind}{self._row_tpls_var}.add("{_esc(tpl)}");')
                    emit(f'{ind}{var}.setText(__rowRender("{_esc(tpl)}", '
                         f'"{self._row_var}", {self._row_var}));')
                elif TEMPLATE_VAR_RE.search(tpl):
                    jexpr = _string_template_to_java(tpl, scope_vars or set())
                    emit(f'{ind}{var}.setText({jexpr});')
                else:
                    emit(f'{ind}{var}.setText("{_esc(tpl)}");')
            else:
                emit(f'{ind}__dynViews.add({var});')
                emit(f'{ind}__dynTpls.add("{_esc(tpl)}");')
            if 'size' in w.props:
                emit(f'{ind}{var}.setTextSize({_num(w.props["size"])});')
            if w.props.get('bold'):
                emit(f'{ind}{var}.getPaint().setFakeBoldText(true);')
            if 'color' in w.props:
                emit(f'{ind}{var}.setTextColor({_color(w.props["color"])});')
            if 'padding' in w.props:
                n = _num(w.props['padding'])
                emit(f'{ind}{var}.setPadding(dp({n}), dp({n}), dp({n}), dp({n}));')
            if 'align' in w.props:
                emit(f'{ind}{var}.setGravity(Gravity.{GRAVITY[w.props["align"]]});')
            if 'lines' in w.props:
                emit(f'{ind}{var}.setMaxLines({_num(w.props["lines"])});')
            lines.extend(self._emit_events(var, w, page_name, ind, loop_var))
            emit(f'{ind}' + self._add_view_call(parent, var, w, MATCH_PARENT, WRAP_CONTENT) + ';')

        elif t == 'button':
            emit(f'{ind}Button {var} = new Button(this);')
            btn_text = w.text or "按钮"
            if not is_loop_body and TEMPLATE_VAR_RE.search(btn_text):
                # 按钮文案支持 {变量} 模板（例如多语言）
                emit(f'{ind}__dynViews.add({var});')
                emit(f'{ind}__dynTpls.add("{_esc(btn_text)}");')
                emit(f'{ind}{var}.setText(render("{_esc(btn_text)}"));')
            else:
                emit(f'{ind}{var}.setText("{_esc(btn_text)}");')
            if 'textColor' in w.props:
                emit(f'{ind}{var}.setTextColor({_color(w.props["textColor"])});')
            if 'fill' in w.props or 'radius' in w.props:
                r = _num(w.props.get('radius', 0))
                f = _color(w.props.get('fill', '#CCCCCC'))
                emit(f'{ind}{var}.setBackground(roundedBg({f}, {r}));')
            if 'size' in w.props:
                emit(f'{ind}{var}.setTextSize({_num(w.props["size"])});')
            if w.props.get('bold'):
                emit(f'{ind}{var}.getPaint().setFakeBoldText(true);')
            if 'padding' in w.props:
                n = _num(w.props['padding'])
                emit(f'{ind}{var}.setPadding(dp({n}), dp({n}), dp({n}), dp({n}));')
            if 'align' in w.props:
                emit(f'{ind}{var}.setGravity(Gravity.{GRAVITY[w.props["align"]]});')
            lines.extend(self._emit_events(var, w, page_name, ind, loop_var))
            emit(f'{ind}' + self._add_view_call(parent, var, w, WRAP_CONTENT, WRAP_CONTENT) + ';')

        elif t == 'input':
            emit(f'{ind}EditText {var} = new EditText(this);')
            if w.text:
                emit(f'{ind}{var}.setHint("{_esc(w.text)}");')
            if 'placeholder' in w.props:
                emit(f'{ind}{var}.setHint("{_esc(w.props["placeholder"])}");')
            if 'textColor' in w.props:
                emit(f'{ind}{var}.setTextColor({_color(w.props["textColor"])});')
            if 'hintColor' in w.props:
                emit(f'{ind}{var}.setHintTextColor({_color(w.props["hintColor"])});')
            if 'size' in w.props:
                emit(f'{ind}{var}.setTextSize({_num(w.props["size"])});')
            if 'fill' in w.props or 'radius' in w.props:
                f = _color(w.props.get('fill', '#FFFFFF'))
                r = _num(w.props.get('radius', 4))
                emit(f'{ind}{var}.setBackground(roundedBg({f}, {r}));')
            if 'padding' in w.props:
                n = _num(w.props['padding'])
                emit(f'{ind}{var}.setPadding(dp({n}), dp({n}), dp({n}), dp({n}));')
            if w.props.get('password'):
                emit(f'{ind}{var}.setInputType(android.text.InputType.TYPE_CLASS_TEXT'
                     f' | android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD);')
            if 'bind' in w.props and not is_loop_body:
                emit(f'{ind}{var}.setText(String.valueOf({w.props["bind"]}));')
            lines.extend(self._emit_events(var, w, page_name, ind, loop_var))
            if 'changed' in w.handlers or ('bind' in w.props and not is_loop_body):
                lines.extend(self._emit_changed_listener_lines(
                    var, w, page_name,
                    w.props.get('bind') if not is_loop_body else None,
                    ind, loop_var))
            w_def = MATCH_PARENT if 'weight' not in w.props else 0
            emit(f'{ind}' + self._add_view_call(parent, var, w, w_def, WRAP_CONTENT) + ';')

        elif t == 'switch':
            emit(f'{ind}android.widget.Switch {var} = new android.widget.Switch(this);')
            if w.text:
                emit(f'{ind}{var}.setText("{_esc(w.text)}");')
            if 'color' in w.props:
                emit(f'{ind}{var}.setButtonTintList('
                     f'ColorStateList.valueOf({_color(w.props["color"])}));')
            if 'bind' in w.props and not is_loop_body:
                emit(f'{ind}{var}.setChecked({w.props["bind"]});')
            lines.extend(self._emit_events(var, w, page_name, ind, loop_var))
            if 'changed' in w.handlers or ('bind' in w.props and not is_loop_body):
                lines.extend(self._emit_checked_listener_lines(
                    var, w, page_name, w.props.get('bind'), ind))
            emit(f'{ind}' + self._add_view_call(parent, var, w, MATCH_PARENT, WRAP_CONTENT) + ';')

        elif t == 'checkbox':
            emit(f'{ind}CheckBox {var} = new CheckBox(this);')
            if w.text:
                emit(f'{ind}{var}.setText("{_esc(w.text)}");')
            if 'color' in w.props:
                emit(f'{ind}{var}.setButtonTintList('
                     f'ColorStateList.valueOf({_color(w.props["color"])}));')
            if 'bind' in w.props and not is_loop_body:
                emit(f'{ind}{var}.setChecked({w.props["bind"]});')
            lines.extend(self._emit_events(var, w, page_name, ind, loop_var))
            if 'changed' in w.handlers or ('bind' in w.props and not is_loop_body):
                lines.extend(self._emit_checked_listener_lines(
                    var, w, page_name, w.props.get('bind'), ind))
            emit(f'{ind}' + self._add_view_call(parent, var, w, MATCH_PARENT, WRAP_CONTENT) + ';')

        elif t == 'divider':
            emit(f'{ind}View {var} = new View(this);')
            color = _color(w.props.get('color', '#E0E0E0'))
            emit(f'{ind}{var}.setBackgroundColor({color});')
            thickness = _num(w.props.get('thickness', 1))
            margin = _num(w.props['margin']) if 'margin' in w.props else 0
            wv = self._dim(w.props['width']) if 'width' in w.props else '-1'
            hv = (self._dim(w.props['height'])
                  if 'height' in w.props else f'dp({thickness})')
            lines.extend(self._emit_events(var, w, page_name, ind, loop_var))
            emit(f'{ind}{parent}.addView({var}, LP({wv}, {hv}, {margin}));')

        elif t == 'spacer':
            emit(f'{ind}View {var} = new View(this);')
            wv = self._dim(w.props['width']) if 'width' in w.props else '0'
            hv = self._dim(w.props['height']) if 'height' in w.props else '1'
            weight = _num(w.props['weight']) if 'weight' in w.props else 1
            lines.extend(self._emit_events(var, w, page_name, ind, loop_var))
            emit(f'{ind}{parent}.addView({var}, LPW({wv}, {hv}, {weight}f));')

        elif t == 'image':
            emit(f'{ind}ImageView {var} = new ImageView(this);')
            scale = w.props.get('scale', 'fit')
            emit(f'{ind}{var}.setScaleType(ImageView.ScaleType.{SCALE_TYPES[scale]});')
            if 'padding' in w.props:
                n = _num(w.props['padding'])
                emit(f'{ind}{var}.setPadding(dp({n}), dp({n}), dp({n}), dp({n}));')
            if 'radius' in w.props:
                r = _num(w.props['radius'])
                emit(f'{ind}{var}.setClipToOutline(true);')
                emit(f'{ind}{var}.setOutlineProvider(new ViewOutlineProvider() {{')
                emit(f'{ind}    public void getOutline(View v, Outline o) {{')
                emit(f'{ind}        o.setRoundRect(0, 0, v.getWidth(), v.getHeight(), dp({r}));')
                emit(f'{ind}    }}')
                emit(f'{ind}}});')
            src = w.props.get('src') or ''
            if '{' in src and not is_loop_body:
                # 动态图片源：变量变化时自动重新取图（网络地址或 content:// 都行）
                emit(f'{ind}__dynImages.add({var});')
                emit(f'{ind}__dynImgTpls.add("{_esc(src)}");')
            elif src:
                emit(f'{ind}__loadImage("{_esc(src)}", {var});')
            lines.extend(self._emit_events(var, w, page_name, ind, loop_var))
            emit(f'{ind}' + self._add_view_call(parent, var, w, MATCH_PARENT, WRAP_CONTENT) + ';')

        return lines

    def _emit_events(self, var, w, page_name, ind, loop_var=None):
        """把已声明的事件全部接到视图上（tapped/longpress/focus/blur/appear/disappear）。"""
        lines = []
        if loop_var and self._row_rows_var and self._row_index_var:
            # 行复用后旧闭包里的行值会过期，改成按索引读当前行
            pre = (f'__eventValue = {self._row_rows_var}'
                   f'.get({self._row_index_var}); ')
        elif loop_var:
            pre = f'__eventValue = {loop_var}; '
        else:
            pre = ''
        if 'tapped' in w.handlers:
            lines.append(f'{ind}{var}.setClickable(true);')
            lines.append(f'{ind}{var}.setOnClickListener(v -> {{ {pre}'
                         f'handle_{page_name}_{w.id}_tap(); }});')
            self._register_handler(w, page_name, 'tapped', '_tap')
        if 'longpress' in w.handlers:
            lines.append(f'{ind}{var}.setClickable(true);')
            lines.append(f'{ind}{var}.setOnLongClickListener(v -> {{ {pre}'
                         f'handle_{page_name}_{w.id}_long(); return true; }});')
            self._register_handler(w, page_name, 'longpress', '_long')
        if 'focus' in w.handlers or 'blur' in w.handlers:
            lines.append(f'{ind}{var}.setFocusable(true);')
            lines.append(f'{ind}{var}.setOnFocusChangeListener((v, __hasFocus) -> {{')
            if 'focus' in w.handlers:
                lines.append(f'{ind}    if (__hasFocus) handle_{page_name}_{w.id}_focus();')
                self._register_handler(w, page_name, 'focus', '_focus')
            if 'blur' in w.handlers:
                lines.append(f'{ind}    if (!__hasFocus) handle_{page_name}_{w.id}_blur();')
                self._register_handler(w, page_name, 'blur', '_blur')
            lines.append(f'{ind}}});')
        if 'appear' in w.handlers or 'disappear' in w.handlers:
            on_attach = (f'handle_{page_name}_{w.id}_appear();'
                         if 'appear' in w.handlers else '')
            on_detach = (f'handle_{page_name}_{w.id}_disappear();'
                         if 'disappear' in w.handlers else '')
            lines.append(f'{ind}{var}.addOnAttachStateChangeListener('
                         f'new View.OnAttachStateChangeListener() {{')
            lines.append(f'{ind}    public void onViewAttachedToWindow(View v) {{ {on_attach} }}')
            lines.append(f'{ind}    public void onViewDetachedFromWindow(View v) {{ {on_detach} }}')
            lines.append(f'{ind}}});')
            if 'appear' in w.handlers:
                self._register_handler(w, page_name, 'appear', '_appear')
            if 'disappear' in w.handlers:
                self._register_handler(w, page_name, 'disappear', '_disappear')
        # 定时器：every（周期）/ after（一次）都触发 when tick
        if 'tick' in w.handlers and ('every' in w.props or 'after' in w.props):
            if 'every' in w.props:
                ms, once = _num(w.props['every']), 'false'
            else:
                ms, once = _num(w.props['after']), 'true'
            self._register_handler(w, page_name, 'tick', '_tick')
            lines.append(f'{ind}__startTimer({max(1, ms)}, {once}, '
                         f'() -> handle_{page_name}_{w.id}_tick());')
        return lines

    def _emit_changed_listener_lines(self, var, w, page_name, bind_name, ind,
                                     loop_var=None):
        has_changed = 'changed' in w.handlers
        has_bind = bool(bind_name)
        if not has_changed and not has_bind:
            return []
        pre = f'__eventValue = {loop_var}; ' if loop_var else ''
        lines = []
        lines.append(f'{ind}{var}.addTextChangedListener(new TextWatcher() {{')
        lines.append(f'{ind}    public void afterTextChanged(Editable s) {{')
        if has_bind:
            lines.append(f'{ind}        {bind_name} = s.toString();')
        if has_changed:
            lines.append(f'{ind}        {pre}__eventValue = s.toString();')
            lines.append(f'{ind}        handle_{page_name}_{w.id}_chg();')
        lines.append(f'{ind}    }}')
        lines.append(f'{ind}    public void beforeTextChanged(CharSequence s, int a, int b, int c) {{}}')
        lines.append(f'{ind}    public void onTextChanged(CharSequence s, int a, int b, int c) {{}}')
        lines.append(f'{ind}}});')
        if has_changed:
            self._register_handler(w, page_name, 'changed', '_chg')
        return lines

    def _emit_checked_listener_lines(self, var, w, page_name, bind_name, ind):
        has_changed = 'changed' in w.handlers
        has_bind = bool(bind_name)
        if not has_changed and not has_bind:
            return []
        lines = []
        lines.append(f'{ind}{var}.setOnCheckedChangeListener((btn, checked) -> {{')
        if has_bind:
            lines.append(f'{ind}    {bind_name} = checked;')
        if has_changed:
            lines.append(f'{ind}    __eventValue = checked;')
            lines.append(f'{ind}    handle_{page_name}_{w.id}_chg();')
        lines.append(f'{ind}}});')
        if has_changed:
            self._register_handler(w, page_name, 'changed', '_chg')
        return lines

    def _register_handler(self, w, page_name, ev_name, suffix):
        stmts = w.handlers[ev_name]
        self._register_handler_body(stmts, f'handle_{page_name}_{w.id}{suffix}')

    def _register_handler_body(self, stmts, name):
        """生成一个事件处理器方法（页面级事件也走这里）。"""
        need_thread = has_await_in_stmts(stmts)

        header = [f'    private void {name}() {{']
        if need_thread:
            header.append('        new Thread(() -> {')
            header.append('            try {')
            for s in stmts:
                header.extend(self._stmt_lines(s, '                ', None, set()))
            header.append('            } catch (Exception __e) {')
            header.append('                runOnUiThread(() -> Toast.makeText(this, '
                          '"错误: " + __e.getMessage(), Toast.LENGTH_SHORT).show());')
            header.append('            }')
            header.append('        }).start();')
        else:
            # 同步处理器同样要兜底：否则任何运行时异常都会直接闪退
            header.append('        try {')
            for s in stmts:
                header.extend(self._stmt_lines(s, '            ', None, set()))
            header.append('        } catch (Exception __e) {')
            header.append('            Toast.makeText(this, "错误: " + __e.getMessage(), '
                          'Toast.LENGTH_SHORT).show();')
            header.append('        }')
        header.append('    }')
        header.append('')
        self.event_handlers.append('\n'.join(header))

    def _build_function(self, fn: IRFunc):
        ret = _java_type(fn.return_type)
        params = ', '.join(
            f'{_java_type(fn.param_types.get(p, "int"))} {p}'
            for p in fn.params
        )
        # 函数里 `set` 出来的名字：不是全局变量的都当真正的局部变量
        global_names = {v.name for v in self.p.variables}
        local_types: dict[str, str] = {}
        self._collect_local_types(fn.body, local_types, global_names)
        self._emit('    private %s %s(%s) {', ret, fn.name, params)
        for name, t in local_types.items():
            jt = _java_type(t if t not in (None, '?', 'void') else 'int')
            self._emit('        %s %s = %s;', jt, name, _java_init_for_type(t))
        local_scope = set(fn.params) | set(local_types)
        if not fn.body:
            if fn.return_type == 'string': self._emit('        return "";')
            elif fn.return_type == 'bool': self._emit('        return false;')
            elif fn.return_type != 'void': self._emit('        return 0;')
        else:
            for s in fn.body:
                for line in self._stmt_lines(s, '        ', fn.return_type, local_scope):
                    self.lines.append(line)
            if fn.return_type != 'void' and not self._has_top_level_return(fn.body):
                if fn.return_type == 'string': self._emit('        return "";')
                elif fn.return_type == 'bool': self._emit('        return false;')
                else: self._emit('        return 0;')
        self._emit('    }')
        self._emit('')

    def _collect_local_types(self, stmts, out: dict, global_names):
        for s in stmts:
            if s.kind == 'set':
                if s.args.get('field'):
                    continue      # set o.field = ... 不引入新变量
                name = s.args['var']
                if name in global_names or name in out:
                    continue
                expr = s.args.get('expr')
                out[name] = getattr(expr, 'type', None) or 'int'
            elif s.kind == 'if':
                self._collect_local_types(s.then, out, global_names)
                self._collect_local_types(s.else_, out, global_names)
            elif s.kind in ('repeat', 'while', 'for', 'try'):
                self._collect_local_types(s.then, out, global_names)
                self._collect_local_types(s.else_, out, global_names)

    def _has_top_level_return(self, stmts):
        for s in stmts:
            if s.kind == 'return': return True
        return False

    def _stmt_lines(self, s: IRStmt, indent: str, fn_ret, scope_vars):
        out = []
        if s.kind == 'set':
            var = s.args['var']
            expr = s.args['expr']
            field = s.args.get('field') or ''
            jexpr = gen_expr(expr)
            if field:
                # set o.field = ... ：直接改字段，不需要写 SharedPreferences
                out.append(f'{indent}{var}.{field} = {jexpr};')
                out.append(f'{indent}runOnUiThread(this::updateAllTexts);')
            elif var in scope_vars:
                # 函数局部变量：纯 Java 局部变量，不进 SharedPreferences
                out.append(f'{indent}{var} = {jexpr};')
            else:
                out.append(f'{indent}setVar("{var}", {jexpr});')
        elif s.kind == 'toast':
            expr = s.args['expr']
            if isinstance(expr, StringLit):
                if TEMPLATE_VAR_RE.search(expr.value):
                    jexpr = _string_template_to_java(expr.value, scope_vars)
                    out.append(f'{indent}runOnUiThread(() -> Toast.makeText(this, '
                               f'{jexpr}, Toast.LENGTH_SHORT).show());')
                else:
                    out.append(f'{indent}runOnUiThread(() -> Toast.makeText(this, '
                               f'"{_esc(expr.value)}", Toast.LENGTH_SHORT).show());')
            else:
                jexpr = gen_expr(expr)
                conv = ('__str' if getattr(expr, 'type', None) in ('float', 'any')
                        else 'String.valueOf')
                out.append(f'{indent}runOnUiThread(() -> Toast.makeText(this, '
                           f'{conv}({jexpr}), Toast.LENGTH_SHORT).show());')
        elif s.kind == 'goto':
            out.append(f'{indent}runOnUiThread(() -> showPage("{s.args["page"]}"));')
        elif s.kind == 'return':
            e = s.args.get('expr')
            out.append(f'{indent}return ' + (gen_expr(e) if e else '') + ';')
        elif s.kind == 'expr':
            expr = s.args['expr']
            jexpr = gen_expr(expr)
            out.append(f'{indent}{jexpr};')
            if isinstance(expr, CallExpr) and expr.name in MUTATING_BUILTINS:
                if expr.args and isinstance(expr.args[0], VarRef):
                    out.append(f'{indent}__saveVar("{expr.args[0].name}");')
                    out.append(f'{indent}__dirty.add("{expr.args[0].name}");')
                out.append(f'{indent}runOnUiThread(this::updateAllTexts);')
        elif s.kind == 'if':
            jcond = gen_cond(s.args['cond'])
            out.append(f'{indent}if ({jcond}) {{')
            for x in s.then:
                out.extend(self._stmt_lines(x, indent + '    ', fn_ret, scope_vars))
            out.append(f'{indent}}}')
            if s.else_:
                out.append(f'{indent}else {{')
                for x in s.else_:
                    out.extend(self._stmt_lines(x, indent + '    ', fn_ret, scope_vars))
                out.append(f'{indent}}}')
        elif s.kind == 'repeat':
            jcount = gen_expr(s.args['count'])
            out.append(f'{indent}for (int _i = 0; _i < {jcount}; _i++) {{')
            for x in s.then:
                out.extend(self._stmt_lines(x, indent + '    ', fn_ret, scope_vars))
            out.append(f'{indent}}}')
        elif s.kind == 'for':
            var = s.args['var']
            lst = gen_expr(s.args['list'])
            new_scope = set(scope_vars); new_scope.add(var)
            out.append(f'{indent}for (Object {var} : {lst}) {{')
            for x in s.then:
                out.extend(self._stmt_lines(x, indent + '    ', fn_ret, new_scope))
            out.append(f'{indent}}}')
        elif s.kind == 'while':
            jcond = gen_cond(s.args['cond'])
            out.append(f'{indent}while ({jcond}) {{')
            for x in s.then:
                out.extend(self._stmt_lines(x, indent + '    ', fn_ret, scope_vars))
            out.append(f'{indent}}}')
        elif s.kind == 'try':
            var = s.args.get('var') or ''
            out.append(f'{indent}try {{')
            for x in s.then:
                out.extend(self._stmt_lines(x, indent + '    ', fn_ret, scope_vars))
            out.append(f'{indent}}} catch (Exception __err) {{')
            catch_scope = set(scope_vars)
            if var:
                out.append(f'{indent}    String {var} = __err.getMessage() == null'
                           f' ? "" : __err.getMessage();')
                catch_scope.add(var)
            for x in s.else_:
                out.extend(self._stmt_lines(x, indent + '    ', fn_ret,
                                            catch_scope))
            out.append(f'{indent}}}')
        return out

    def _lp_call(self, w, w_def, h_def):
        wv = w.props.get('width')
        hv = w.props.get('height')
        margin = _num(w.props['margin']) if 'margin' in w.props else 0
        if 'weight' in w.props:
            weight = _num(w.props['weight'])
            h_str = self._dim(hv) if hv else str(h_def)
            return f'LPW(0, {h_str}, {margin}, {weight}f)'
        w_str = self._dim(wv) if wv else str(w_def)
        h_str = self._dim(hv) if hv else str(h_def)
        return f'LP({w_str}, {h_str}, {margin})'

    def _add_view_call(self, parent: str, var: str, w,
                       w_def=MATCH_PARENT, h_def=WRAP_CONTENT) -> str:
        """按父容器类型选布局参数（grid 要用 GridLayout.LayoutParams）。"""
        if self._var_kind.get(parent) == 'grid':
            hv = w.props.get('height')
            margin = _num(w.props['margin']) if 'margin' in w.props else 0
            h_str = self._dim(hv) if hv else str(WRAP_CONTENT)
            weight = _num(w.props.get('weight', 1))
            return (f'{parent}.addView({var}, '
                    f'GLP({h_str}, {margin}, {weight}f))')
        return f'{parent}.addView({var}, {self._lp_call(w, w_def, h_def)})'

    def _dim(self, v) -> str:
        if isinstance(v, str) and v.endswith('%'):
            return '-1'
        return f'dp({_num(v)})'


def gen_java(program: IRProgram) -> str:
    return _JavaGen(program).generate()