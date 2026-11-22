"""编辑器的测试：语法高亮、插件加载、Tk 界面冒烟。"""

import tkinter as tk
import unittest
from pathlib import Path

from mobph.editor import highlight
from mobph.editor import plugin as plugin_mod


def tags_of(src: str) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for a, b, tag in highlight.spans(src):
        out.setdefault(tag, []).append(src[a:b])
    return out


class TestHighlight(unittest.TestCase):
    def test_comment(self):
        got = tags_of('// 这是注释\npage Home\n')
        self.assertEqual(got['comment'], ['// 这是注释'])

    def test_string_and_template(self):
        got = tags_of('text "你好 {name}！"\n')
        self.assertEqual(got['string'], ['"你好 {name}！"'])
        self.assertEqual(got['tpl'], ['{name}'])

    def test_escaped_quote_inside_string(self):
        got = tags_of('text "a\\"b"\n')
        self.assertEqual(len(got['string'][0]), len('"a\\"b"'))

    def test_color_and_number(self):
        got = tags_of('text "x" fill #FF5500 size 16 margin 100% radius 8\n')
        self.assertEqual(got['color'], ['#FF5500'])
        self.assertEqual(got['number'], ['16', '100%', '8'])

    def test_widget_beats_keyword(self):
        """`text` 在编译器里是关键字，但高亮时按组件上色。"""
        got = tags_of('text "x"\n')
        self.assertEqual(got.get('widget'), ['text'])
        self.assertNotIn('keyword', got)

    def test_keyword_and_prop(self):
        got = tags_of('column padding 8\n  when tapped\n')
        self.assertIn('column', got['widget'])
        self.assertIn('when', got['keyword'])
        self.assertIn('padding', got['prop'])
        self.assertIn('tapped', got['event'])

    def test_type_names(self):
        got = tags_of('type Order\n  id string\n')
        self.assertIn('type', got['keyword'])
        self.assertIn('Order', got['type'])
        self.assertIn('string', got['type'])

    def test_offsets_to_index(self):
        src = 'page Home\n  text "x"\n'
        pieces = [(0, 4, 'keyword')]
        self.assertEqual(highlight.offsets_to_index(src, pieces),
                         [('1.0', '1.4', 'keyword')])
        pieces = [(12, 16, 'widget')]
        self.assertEqual(highlight.offsets_to_index(src, pieces),
                         [('2.2', '2.6', 'widget')])

    def test_compute_indent(self):
        self.assertEqual(highlight.compute_indent('page Home'), 2)
        self.assertEqual(highlight.compute_indent('    set x = 1'), 4)
        self.assertEqual(highlight.compute_indent('      when tapped'), 8)
        self.assertEqual(highlight.compute_indent(''), 0)

    def test_never_raises_on_broken_input(self):
        for src in ('"未闭合', 'text #zz', 'page', '\x00\x01', '}}}'):
            highlight.spans(src)          # 不抛异常即可


class TestPlugins(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = Path(tempfile.mkdtemp(prefix='mobph-plugins-'))

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write(self, name: str, text: str):
        (self.tmp / name).write_text(text, encoding='utf-8')

    def test_loads_good_plugin(self):
        self._write('good.py', (
            "KEYWORDS = ['special']\n"
            "SNIPPETS = {'片段': 'text \"x\"'}\n"
            "COMMANDS = {'统计': lambda editor: None}\n"
            "def setup(api):\n"
            "    api.add_completions(['abc'])\n"))
        api, infos = plugin_mod.load_plugins(None, extra_dirs=[self.tmp])
        self.assertEqual([i.name for i in infos], ['good'])
        self.assertTrue(infos[0].ok)
        self.assertIn('special', api.words_to_highlight())
        self.assertIn('片段', api.snippets)
        self.assertIn('统计', [c[0] for c in api.commands])
        self.assertIn('abc', api.completions)

    def test_broken_plugin_does_not_break_others(self):
        self._write('bad.py', 'raise RuntimeError("boom")\n')
        self._write('good.py', "KEYWORDS = ['ok']\n")
        api, infos = plugin_mod.load_plugins(None, extra_dirs=[self.tmp])
        by_name = {i.name: i for i in infos}
        self.assertFalse(by_name['bad'].ok)
        self.assertIn('boom', by_name['bad'].error)
        self.assertTrue(by_name['good'].ok)
        self.assertIn('ok', api.words_to_highlight())

    def test_underscore_files_are_skipped(self):
        self._write('_private.py', 'raise RuntimeError("不该被加载")\n')
        _, infos = plugin_mod.load_plugins(None, extra_dirs=[self.tmp])
        self.assertEqual(infos, [])

    def test_highlight_words_include_builtin_keywords(self):
        api, _ = plugin_mod.load_plugins(None, extra_dirs=[self.tmp])
        words = plugin_mod.highlight_words(api)
        self.assertIn('page', words)
        self.assertIn('android', words)


def _display_available() -> bool:
    try:
        root = tk.Tk()
        root.destroy()
        return True
    except Exception:                       # noqa: BLE001
        return False


@unittest.skipUnless(_display_available(), '没有图形环境，跳过编辑器界面测试')
class TestEditorUI(unittest.TestCase):
    def test_open_file_and_highlight(self):
        import tempfile
        from mobph.editor.app import MobphEditor

        tmp = Path(tempfile.mkdtemp(prefix='mobph-editor-'))
        p = tmp / 'demo.mob'
        p.write_text('android app "T"\npage Home\n  text "x" size 16\n',
                     encoding='utf-8')
        root = tk.Tk()
        root.withdraw()
        try:
            ed = MobphEditor(root, p, install_if_missing=False)
            root.update()
            self.assertFalse(ed.dirty, '打开文件不应该标记为已修改')
            self.assertIn('demo.mob', root.title())
            ed.apply_highlight()
            ranges = ed.text.tag_ranges('widget')
            self.assertTrue(ranges, '应该给组件名打上高亮标签')
            self.assertEqual(ed.text.get('1.0', '1.4'), 'andr')
            ed.zoom(1)
            ed.zoom(-1)
            ed.toggle_comment()
            root.update()
        finally:
            root.destroy()

    def test_completion_popup_uses_complete_module(self):
        import tempfile
        from mobph.editor.app import MobphEditor

        tmp = Path(tempfile.mkdtemp(prefix='mobph-editor-'))
        p = tmp / 'x.mob'
        p.write_text('android app "T"\npage Home\n  column\n    set a = 1\n'
                     '    goto ', encoding='utf-8')
        root = tk.Tk()
        root.withdraw()
        try:
            ed = MobphEditor(root, p, install_if_missing=False)
            ed.text.mark_set('insert', '5.end')
            ed.show_completion()
            root.update()
            self.assertIsNotNone(getattr(ed, 'completion_items', None))
            names = [n for n, _k in ed.completion_items]
            self.assertIn('Home', names)
            ed._hide_completion()
        finally:
            root.destroy()


if __name__ == '__main__':
    unittest.main()
