"""语言一致性测试（conformance suite）。

`conformance/` 下每个 `.mob` 文件都是一个语言行为用例，首行声明期望：

    // expect: ok
    // expect error: <诊断里必须出现的子串>

这些用例面向**语言行为**（什么该被接受、什么该被拒绝），
与面向实现的单元测试互补。新增语言特性时必须同时加用例（见 SPEC.md §13）。
"""

import re
import unittest
from pathlib import Path

from mobph.compiler.loader import load_program
from mobph.compiler.sema import SemanticChecker
from mobph.compiler.ir import build_ir
from mobph.compiler.codegen import gen_java

CASES = Path(__file__).parent / 'conformance'
OK_RE = re.compile(r'^//\s*expect:\s*ok\s*$')
ERR_RE = re.compile(r'^//\s*expect error:\s*(.+?)\s*$')


def discover():
    """返回 [(路径, 'ok'|'error', 期望子串)]。"""
    cases = []
    for path in sorted(CASES.rglob('*.mob')):
        try:
            first = path.read_text(encoding='utf-8').splitlines()[0].strip()
        except (IndexError, OSError):
            continue
        if OK_RE.match(first):
            cases.append((path, 'ok', None))
        else:
            m = ERR_RE.match(first)
            if m:
                cases.append((path, 'error', m.group(1)))
    return cases


class TestConformance(unittest.TestCase):
    def test_enough_cases(self):
        self.assertGreaterEqual(len(discover()), 12,
                                '一致性用例太少，语言行为没有被固定下来')

    def test_every_case(self):
        cases = discover()
        self.assertTrue(cases, '没有找到一致性用例')
        for path, kind, needle in cases:
            with self.subTest(case=str(path.relative_to(CASES))):
                # 词法/语法错误会在 load_program 阶段直接抛异常
                try:
                    program, merged, smap = load_program(str(path))
                except Exception as exc:          # noqa: BLE001
                    if kind == 'ok':
                        self.fail(f'{path.name} 应当通过，却在解析阶段失败：{exc}')
                    self.assertIn(needle, str(exc),
                                  f'{path.name} 期望报错包含 {needle!r}，'
                                  f'实际：{exc}')
                    continue
                diags = SemanticChecker(program, merged, str(path),
                                        source_map=smap).check()
                errors = [d.message for d in diags if d.severity == 'error']
                if kind == 'ok':
                    self.assertEqual(errors, [],
                                     f'{path.name} 应当通过语义检查，实际报错')
                    java = gen_java(build_ir(program, str(path)))
                    self.assertIn('class MainActivity', java,
                                  f'{path.name} 没生成 Activity')
                else:
                    self.assertTrue(
                        any(needle in m for m in errors),
                        f'{path.name} 期望报错包含 {needle!r}，'
                        f'实际诊断：{errors}')


if __name__ == '__main__':
    unittest.main()
