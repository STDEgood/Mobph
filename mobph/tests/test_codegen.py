"""代码生成回归测试。

核心思路：白名单里的每一个属性、每一个事件，都必须真的改变生成的 Java 代码。
一旦有人往 rules.py 里加了属性/事件却没在 java_gen.py 里实现，这里就会失败，
而不是让用户写出"编译通过、运行没反应"的代码。
"""

import hashlib
import unittest
from pathlib import Path

from mobph.compiler.codegen import gen_java
from mobph.compiler.codegen.java_gen import BUILTIN_FUNCS as JAVA_BUILTINS
from mobph.compiler.ir import build_ir
from mobph.compiler.ir.nodes import (IRProgram, IRPage, IRWidget, IRForWidget,
                                     IRStmt, IRVar)
from mobph.compiler.lexer import Lexer
from mobph.compiler.parser import Parser
from mobph.compiler.parser.expr import (StringLit, VarRef, CallExpr)
from mobph.compiler.sema import SemanticChecker
from mobph.compiler.sema.rules import WIDGET_PROPS, WIDGET_EVENTS


TESTS_DIR = Path(__file__).resolve().parent
EXAMPLES = TESTS_DIR.parent / 'examples'
GOLDEN = TESTS_DIR / 'golden' / 'lang.mob.java'
from mobph.compiler.ir.nodes import (IRProgram, IRPage, IRWidget, IRForWidget,
                                     IRStmt, IRVar)
from mobph.compiler.parser.expr import (StringLit, VarRef, CallExpr)
from mobph.compiler.sema.rules import WIDGET_PROPS, WIDGET_EVENTS


# 每个属性用一个能明显改变输出的探测值
PROP_PROBE = {
    'fill':        '#123456',
    'textColor':   '#123456',
    'hintColor':   '#123456',
    'borderColor': '#123456',
    'color':       '#123456',
    'size':        '17',
    'radius':      '7',
    'padding':     '5',
    'margin':      '6',
    'width':       '40',
    'height':      '40',
    'weight':      '2',
    'thickness':   '3',
    'shadow':      '3',
    'border':      '2',
    'lines':       '2',
    'align':       'center',
    'src':         'http://example.com/a.png',
    'scale':       'crop',
    'placeholder': '写点什么',
    'bind':        'field1',
    'bold':        'true',
    'password':    'true',
    'columns':     '3',
    'go':          'Home',
    'every':       '1000',
    'after':       '500',
}


def build(wtype, props=None, text='x', handlers=None, children=None):
    p = IRProgram(app_name='T', title='T')
    p.variables.append(IRVar(name='field1', type='string', init='""'))
    handlers = dict(handlers or {})
    # every/after 只有配 when tick 才会生成定时器
    if props and ('every' in props or 'after' in props) and 'tick' not in handlers:
        handlers['tick'] = [IRStmt(kind='toast', args={'expr': StringLit('hi')})]
    node = IRWidget(id=1, type=wtype, text=text, props=props or {},
                    handlers=handlers, children=children or [])
    if wtype == 'tab':
        # tab 只能出现在 tabbar 里，单独建 tab 生成不出任何东西
        node = IRWidget(id=1, type='tabbar', text=None, props={},
                        children=[IRWidget(id=2, type='tab', text='x',
                                           props=props or {})])
    elif wtype == 'tabbar':
        # 空的 tabbar 没有子控件可画，给一个默认 tab 才能观察到栏属性
        node = IRWidget(id=1, type='tabbar', text=None, props=props or {},
                        children=[IRWidget(id=2, type='tab', text='x',
                                           props={})])
    p.pages.append(IRPage(name='Home', children=[node]))
    return p


def java(wtype, props=None, **kw):
    return gen_java(build(wtype, props, **kw))


def first_diff(a, b):
    """只报告第一处差异，避免把整个 Java 文件塞进断言消息。"""
    al, bl = a.splitlines(), b.splitlines()
    for x, y in zip(al, bl):
        if x != y:
            return f'\n  有属性: {x.strip()}\n  无属性: {y.strip()}'
    return f'\n  行数不同: {len(al)} vs {len(bl)}'


class TestEveryPropIsImplemented(unittest.TestCase):
    """白名单属性 = 已实现属性。声明了就必须真的生成代码。"""

    def test_probe_covers_every_prop(self):
        declared = set()
        for props in WIDGET_PROPS.values():
            declared |= set(props)
        self.assertEqual(declared - set(PROP_PROBE), set(),
                         '这些属性没有探测值，请补 PROP_PROBE')
        self.assertEqual(set(PROP_PROBE) - declared, set(),
                         'PROP_PROBE 里有属性已不在白名单中，请删除')

    def test_every_whitelisted_prop_changes_code(self):
        missing = []
        for wtype in sorted(WIDGET_PROPS):
            base = java(wtype)
            for prop in sorted(WIDGET_PROPS[wtype]):
                if java(wtype, {prop: PROP_PROBE[prop]}) == base:
                    missing.append(f'{wtype}.{prop}')
        self.assertEqual(
            missing, [],
            '这些属性在 rules.py 里声明了，但代码生成完全没用它（用户写了也白写）：'
            + ', '.join(missing))


class TestEveryEventIsWired(unittest.TestCase):
    """白名单事件 = 真的会触发的事件。"""

    def test_every_whitelisted_event_is_wired(self):
        missing = []
        for wtype in sorted(WIDGET_EVENTS):
            for ev in sorted(WIDGET_EVENTS[wtype]):
                stmts = [IRStmt(kind='toast', args={'expr': StringLit('hi')})]
                # tick 必须配 every/after 才有定时器可接
                props = {'every': '1000'} if ev == 'tick' else {}
                src = java(wtype, props, handlers={ev: stmts})
                tag = f'handle_Home_1_{ev[:4]}'
                if 'UNIMPLEMENTED' in src or f'handle_Home_1_' not in src:
                    missing.append(f'{wtype}.{ev}')
        self.assertEqual(missing, [],
                         '这些事件在 rules.py 里声明了，但没有接线：'
                         + ', '.join(missing))


class TestWidgetsGenerateCode(unittest.TestCase):
    def test_every_widget_type_renders(self):
        problems = []
        for wtype in sorted(WIDGET_PROPS):
            src = java(wtype)
            if 'addView' not in src:
                problems.append(f'{wtype}: 没有 addView')
            if '[image]' in src:
                problems.append(f'{wtype}: 出现了占位内容')
        self.assertEqual(problems, [], '; '.join(problems))

    def test_image_uses_imageview_and_loader(self):
        src = java('image', {'src': 'http://example.com/a.png', 'scale': 'crop'})
        self.assertIn('new ImageView(this)', src)
        self.assertIn('__loadImage("http://example.com/a.png"', src)
        self.assertIn('ImageView.ScaleType.CENTER_CROP', src)
        self.assertIn('private void __loadImage(', src)

    def test_nested_and_loop(self):
        p = IRProgram(app_name='T', title='T')
        p.variables.append(IRVar(name='items', type='list',
                                 init='new ArrayList<Object>()'))
        inner = IRWidget(id=2, type='text', text='{it}', props={})
        p.pages.append(IRPage(name='Home', children=[
            IRWidget(id=1, type='column', props={}, children=[
                IRForWidget(id=3, var='it', list_expr=VarRef('items'), body=[inner]),
            ]),
        ]))
        src = gen_java(p)
        self.assertTrue('render_loop_3' in src, '没有生成列表渲染方法')
        self.assertTrue('new java.util.ArrayList<>(items)' in src,
                        '列表数据没有先快照')
        # 增量更新：先算相同前缀，再只追加差异行
        self.assertTrue('int __same3 = 0;' in src, '没有相同前缀计算')
        self.assertTrue('__eq(__rows3.get(__same3), __data3.get(__same3))' in src,
                        '没有比较前缀')
        self.assertTrue('for (int __i3 = __same3;' in src,
                        '没有只遍历差异部分')
        self.assertTrue('__list3.addView(__row, LP(-1, -2, 0));' in src,
                        '行没有被包进独立容器')

    def test_button_in_loop_still_clickable(self):
        """列表里的按钮以前完全收不到点击事件。"""
        p = IRProgram(app_name='T', title='T')
        p.variables.append(IRVar(name='items', type='list',
                                 init='new ArrayList<Object>()'))
        stmts = [IRStmt(kind='toast', args={'expr': StringLit('hi')})]
        btn = IRWidget(id=2, type='button', text='x', props={},
                       handlers={'tapped': stmts})
        p.pages.append(IRPage(name='Home', children=[
            IRForWidget(id=3, var='it', list_expr=VarRef('items'), body=[btn]),
        ]))
        src = gen_java(p)
        self.assertTrue('setOnClickListener' in src, '列表里的按钮没有点击监听')
        # 行复用后必须按索引取当前行，否则事件会拿到过期数据
        self.assertTrue('__eventValue = __rows3.get(__idx3);' in src,
                        '列表内点击没有读当前行')


class TestRuntime(unittest.TestCase):
    def test_sync_handler_has_error_guard(self):
        """同步处理器必须包 try/catch，否则运行时报错直接闪退。"""
        stmts = [IRStmt(kind='toast', args={'expr': StringLit('hi')})]
        src = java('button', {}, handlers={'tapped': stmts})
        start = src.index('private void handle_Home_1_tap()')
        body = src[start:start + 400]
        self.assertIn('try {', body)

    def test_json_get_call_site(self):
        p = IRProgram(app_name='T', title='T')
        call = CallExpr('json_get', [VarRef('data'), StringLit('a.b.0.c')])
        p.pages.append(IRPage(name='Home', children=[
            IRWidget(id=1, type='button', text='b', props={},
                     handlers={'tapped': [IRStmt(kind='toast', args={'expr': call})]}),
        ]))
        src = gen_java(p)
        self.assertIn('__jsonGet(data, "a.b.0.c")', src)

    def test_json_get_has_runtime_method(self):
        src = java('text')
        self.assertIn('private String __jsonGet(String json, String path)', src)

    def test_setvar_runtime(self):
        src = java('text')
        self.assertIn('private void setVar(String __n, Object value)', src)
        self.assertNotIn('setVar(String name, int value)', src)


class TestGoldenSnapshot(unittest.TestCase):
    """整份生成结果的指纹：任何代码生成漂移都会被看见。

    改动 codegen 后如果确认输出仍然正确，把 GOLDEN_SHA 更新为失败信息里给出的新值。
    """

    # examples/lang.mob 生成的 Java 的 sha256
    GOLDEN_SHA = '313eeed4cd735314142bad0aac77f77ccec345f5ba269aa54a0974a51ac5f7de'

    def test_lang_example_fingerprint(self):
        path = EXAMPLES / 'lang.mob'
        self.assertTrue(path.exists(), f'找不到示例 {path}')
        src = path.read_text(encoding='utf-8')
        program = Parser(Lexer(src, str(path)).lex(), src, str(path)).parse()
        errs = [d for d in SemanticChecker(program, src, str(path)).check()
                if d.severity == 'error']
        self.assertEqual(errs, [], '示例本身有语义错误')
        produced = gen_java(build_ir(program, str(path)))
        digest = hashlib.sha256(produced.encode('utf-8')).hexdigest()
        self.assertEqual(
            digest, self.GOLDEN_SHA,
            '代码生成结果发生变化。确认无误后把 GOLDEN_SHA 改成：'
            f"{digest}（当前 {len(produced.splitlines())} 行 Java）")


if __name__ == '__main__':
    unittest.main()
