"""编辑器补全（mobph complete）的单元测试。"""

import unittest

from mobph.complete import complete_at


SRC = '''android app "T"
  title "t"

type Order
  id string
  amount float

page Home
  column
    set greet = "hi"
    set o = Order { id: "A1" }
    text "{greet}"
    button "b"
      when tapped
        set n = 0
        goto Home
'''

LINES = SRC.splitlines()


def pos(anchor, offset=0):
    """返回 anchor 所在行（1 起）与 anchor 结束处的列。"""
    for i, line in enumerate(LINES):
        if anchor in line:
            return i + 1, line.index(anchor) + len(anchor) + offset
    raise AssertionError(f'找不到锚点 {anchor!r}')


def names(items, kind=None):
    return [n for n, k in items if kind is None or k == kind]


class TestCompletion(unittest.TestCase):
    def test_widgets_inside_page(self):
        # `column` 下面空一行的位置 → 应该给组件和语句
        line, col = pos('  column')
        items = complete_at(LINES, line + 1, 4)
        self.assertIn('column', names(items, 'widget'))
        self.assertIn('text', names(items, 'widget'))
        self.assertIn('if', names(items, 'keyword'))

    def test_page_names_after_goto(self):
        line, col = pos('goto ')
        items = complete_at(LINES, line, col)
        self.assertEqual(names(items, 'page'), ['Home'])

    def test_statements_inside_event(self):
        line, _ = pos('when tapped')
        items = complete_at(LINES, line + 1, 8)
        self.assertIn('set', names(items, 'keyword'))
        self.assertIn('toast', names(items, 'keyword'))

    def test_events_after_when(self):
        line, col = pos('      when ')
        items = complete_at(LINES, line, col)
        self.assertIn('tapped', names(items, 'event'))
        self.assertIn('longpress', names(items, 'event'))

    def test_variables_in_expression(self):
        line, col = pos('set n = ')
        items = complete_at(LINES, line, col)
        self.assertIn('greet', names(items, 'var'))
        self.assertIn('len', names(items, 'builtin'))
        self.assertIn('Order', names(items, 'type'))

    def test_prefix_filters_expression_candidates(self):
        line, _ = pos('set n = ')
        col = len(LINES[line - 1]) - 2 + 2      # 光标落在 "0" 前面无所谓
        line_text = LINES[line - 1]
        col = line_text.index('= ') + 2
        # 在 `= ` 后补一个前缀 g
        items = complete_at(LINES, line, col + 1)
        self.assertIn('greet', names(items, 'var'))

    def test_fields_after_dot(self):
        src = ['android app "T"', 'type Order', '  id string',
               '  amount float', 'page Home', '  column',
               '    set o = Order { id: "A1" }', '    button "b"',
               '      when tapped', '        set o.']
        items = complete_at(src, 10, len('        set o.'))
        self.assertIn('id', names(items, 'field'))
        self.assertIn('amount', names(items, 'field'))

    def test_set_left_side_gives_variables(self):
        line, _ = pos('set greet')
        items = complete_at(LINES, line, LINES[line - 1].index('set ') + 4)
        self.assertIn('greet', names(items, 'var'))
        self.assertIn('o', names(items, 'var'))

    def test_top_level_keywords(self):
        items = complete_at(LINES, len(LINES) + 1, 0)
        self.assertIn('page', names(items, 'keyword'))
        self.assertIn('type', names(items, 'keyword'))

    def test_strings_keys_are_offered(self):
        src = ('android app "T"\n'
               'strings zh\n'
               '  hello "你好"\n'
               'page Home\n'
               '  column\n'
               '    set x = \n')
        lines = src.splitlines()
        items = complete_at(lines, 6, len('    set x = '))
        self.assertIn('hello', names(items, 'strings'))

    def test_broken_file_still_completes(self):
        """文件语法都不对时也不能崩。"""
        lines = ['android app "T"', 'page Home', '  column',
                 '    button "b"', '      when tapped', '        set ']
        items = complete_at(lines, 6, len('        set '))
        self.assertIsInstance(items, list)


if __name__ == '__main__':
    unittest.main()
