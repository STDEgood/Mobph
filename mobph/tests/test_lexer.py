import unittest
from mobph.compiler.lexer import Lexer, Tok
from mobph.diagnostics import MobphError


class TestLexer(unittest.TestCase):
    def lex(self, src):
        return Lexer(src, 'test.mob').lex()

    def types(self, src):
        return [t.type for t in self.lex(src) if t.type not in (Tok.NEWLINE, Tok.EOF)]

    def test_empty(self):
        ts = self.lex('')
        self.assertEqual(ts[-1].type, Tok.EOF)

    def test_page_hello(self):
        src = 'page Home\n  text "hi"\n'
        ts = self.lex(src)
        names = [t.type for t in ts]
        self.assertIn(Tok.KW_PAGE, names)
        self.assertIn(Tok.KW_TEXT, names)
        self.assertIn(Tok.STRING, names)
        self.assertIn(Tok.INDENT, names)
        self.assertIn(Tok.DEDENT, names)

    def test_string_escape(self):
        src = 'text "a\\nb"\n'
        ts = self.lex(src)
        s = next(t for t in ts if t.type == Tok.STRING)
        self.assertEqual(s.value, 'a\nb')

    def test_color(self):
        src = 'text "x" color #FF0000\n'
        ts = self.lex(src)
        c = next(t for t in ts if t.type == Tok.COLOR)
        self.assertEqual(c.value, '#FF0000')

    def test_number(self):
        src = 'text "x" size 32\n'
        ts = self.lex(src)
        n = next(t for t in ts if t.type == Tok.NUMBER)
        self.assertEqual(n.value, '32')

    def test_bad_indent(self):
        src = 'page Home\n    text "a"\n  text "b"\n'
        with self.assertRaises(MobphError):
            self.lex(src)

    def test_unclosed_string(self):
        src = 'text "hi\n'
        with self.assertRaises(MobphError):
            self.lex(src)

    def test_comment_skipped(self):
        src = '// only a comment\n'
        ts = self.lex(src)
        self.assertEqual(ts[-1].type, Tok.EOF)
        self.assertTrue(all(t.type in (Tok.EOF,) for t in ts))


if __name__ == '__main__':
    unittest.main()