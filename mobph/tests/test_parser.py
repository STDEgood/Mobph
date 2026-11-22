import unittest
from mobph.compiler.lexer import Lexer
from mobph.compiler.parser import Parser
from mobph.compiler.parser.ast import SetStmt, ToastStmt, GotoStmt, IfStmt
from mobph.compiler.parser.expr import BinaryOp, VarRef, NumberLit
from mobph.diagnostics import MobphError


def parse(src):
    # 自动补平台前缀（如果源码没写）
    if not src.startswith(('android ', 'windows ', 'ios ', 'macos ', 'web ')):
        src = 'android app "Test"\n' + src
    tokens = Lexer(src, 'test.mob').lex()
    return Parser(tokens, src, 'test.mob').parse()


class TestParser(unittest.TestCase):
    def test_minimal(self):
        src = 'page Home\n  text "hi"\n'
        prog = parse(src)
        self.assertEqual(len(prog.pages), 1)
        self.assertEqual(prog.pages[0].name, 'Home')
        self.assertEqual(prog.pages[0].children[0].type, 'text')
        self.assertEqual(prog.pages[0].children[0].text, 'hi')

    def test_app_title(self):
        src = 'android app "X"\ntitle "Y"\npage Home\n  text "z"\n'
        prog = parse(src)
        self.assertEqual(prog.app_name, 'X')
        self.assertEqual(prog.title, 'Y')

    def test_props(self):
        src = 'page Home\n  text "x" size 32 bold color #000\n'
        prog = parse(src)
        w = prog.pages[0].children[0]
        self.assertEqual(w.props['size'], '32')
        self.assertEqual(w.props['bold'], True)
        self.assertEqual(w.props['color'], '#000')

    def test_event_and_stmts(self):
        src = (
            'page Home\n'
            '  button "go"\n'
            '    when tapped\n'
            '      toast "hi"\n'
            '      set count = count + 1\n'
            '      goto Detail\n'
        )
        prog = parse(src)
        w = prog.pages[0].children[0]
        stmts = w.events['tapped']
        self.assertIsInstance(stmts[0], ToastStmt)
        self.assertIsInstance(stmts[1], SetStmt)
        self.assertIsInstance(stmts[2], GotoStmt)
        self.assertEqual(stmts[1].var, 'count')
        e = stmts[1].expr
        self.assertIsInstance(e, BinaryOp)
        self.assertEqual(e.op, '+')
        self.assertIsInstance(e.left, VarRef)
        self.assertIsInstance(e.right, NumberLit)
        self.assertEqual(e.left.name, 'count')
        self.assertEqual(e.right.value, '1')

    def test_if_else(self):
        src = (
            'page Home\n'
            '  button "b"\n'
            '    when tapped\n'
            '      if count > 3\n'
            '        toast "big"\n'
            '      else\n'
            '        toast "small"\n'
        )
        prog = parse(src)
        stmt = prog.pages[0].children[0].events['tapped'][0]
        self.assertIsInstance(stmt, IfStmt)
        c = stmt.cond
        self.assertIsInstance(c, BinaryOp)
        self.assertEqual(c.op, '>')
        self.assertIsInstance(c.left, VarRef)
        self.assertIsInstance(c.right, NumberLit)
        self.assertEqual(c.left.name, 'count')
        self.assertEqual(c.right.value, '3')
        self.assertEqual(len(stmt.then), 1)
        self.assertEqual(len(stmt.else_), 1)

    def test_nested_widgets(self):
        src = (
            'page Home\n'
            '  column\n'
            '    text "a"\n'
            '    text "b"\n'
        )
        prog = parse(src)
        col = prog.pages[0].children[0]
        self.assertEqual(col.type, 'column')
        self.assertEqual(len(col.children), 2)

    def test_error_on_bad_toplevel(self):
        src = 'text "hi"\n'
        with self.assertRaises(MobphError):
            parse(src)


if __name__ == '__main__':
    unittest.main()
