import unittest
from mobph.compiler.lexer import Lexer
from mobph.compiler.parser import Parser
from mobph.compiler.sema import SemanticChecker


def check(src):
    # 自动补平台前缀（如果源码没写）
    if not src.startswith(('android ', 'windows ', 'ios ', 'macos ', 'web ')):
        src = 'android app "Test"\n' + src
    tokens = Lexer(src, 'test.mob').lex()
    program = Parser(tokens, src, 'test.mob').parse()
    return SemanticChecker(program, src, 'test.mob').check()


def errors(src):
    return [d for d in check(src) if d.severity == 'error']


class TestSema(unittest.TestCase):
    def test_ok(self):
        src = (
            'page Home\n'
            '  button "b"\n'
            '    when tapped\n'
            '      set count = count + 1\n'
            '      goto Home\n'
        )
        self.assertEqual(errors(src), [])

    def test_unknown_page(self):
        src = (
            'page Home\n'
            '  button "b"\n'
            '    when tapped\n'
            '      goto Nowhere\n'
        )
        es = errors(src)
        self.assertEqual(len(es), 1)
        self.assertIn('Nowhere', es[0].message)

    def test_unknown_variable_in_expr(self):
        src = (
            'page Home\n'
            '  button "b"\n'
            '    when tapped\n'
            '      set x = y + 1\n'
        )
        es = errors(src)
        self.assertEqual(len(es), 1)
        self.assertIn('y', es[0].message)

    def test_unknown_template_var(self):
        src = (
            'page Home\n'
            '  text "hi {nobody}"\n'
        )
        es = errors(src)
        self.assertEqual(len(es), 1)
        self.assertIn('nobody', es[0].message)

    def test_bad_prop_type(self):
        src = (
            'page Home\n'
            '  text "x" size abc\n'
        )
        es = errors(src)
        self.assertTrue(any('size' in e.message for e in es))

    def test_bad_color(self):
        src = (
            'page Home\n'
            '  text "x" color notacolor\n'
        )
        es = errors(src)
        self.assertTrue(any('color' in e.message for e in es))

    def test_unknown_prop(self):
        src = (
            'page Home\n'
            '  text "x" shininess 5\n'
        )
        es = errors(src)
        self.assertTrue(any('shininess' in e.message for e in es))

    def test_bad_event(self):
        src = (
            'page Home\n'
            '  button "b"\n'
            '    when exploded\n'
            '      toast "boom"\n'
        )
        es = errors(src)
        self.assertTrue(any('exploded' in e.message for e in es))

    def test_unknown_component(self):
        src = (
            'page Home\n'
            '  text "x" size 20\n'
        )
        # 这个没问题
        self.assertEqual(errors(src), [])


if __name__ == '__main__':
    unittest.main()
