"""Java 侧冒烟测试：生成的代码必须真的能编译。

tests/test_codegen.py 只能检查生成的文本长什么样，抓不到"Java 语法／符号错了"。
这里把 examples/ 里每个示例真的生成一遍并交给 javac（对着 android.jar）编译。

本机没有 JDK / Android SDK 时自动跳过，不会阻塞无 SDK 的环境。
"""

import shutil
import subprocess
import unittest
from pathlib import Path

from mobph.compiler.codegen import gen_java
from mobph.compiler.ir import build_ir
from mobph.compiler.lexer import Lexer
from mobph.compiler.loader import load_program
from mobph.compiler.parser import Parser
from mobph.compiler.sema import SemanticChecker

TESTS_DIR = Path(__file__).resolve().parent
EXAMPLES = TESTS_DIR.parent / 'examples'          # mobph/examples
PROJECT = TESTS_DIR.parent.parent                 # 仓库根目录
# 用工作区内的目录：沙箱下系统临时目录不让改权限
OUT = PROJECT / '.test-build-out'
# 这个示例本来就是故意写错的，只要求它有诊断，不要求能编译
INTENTIONALLY_BROKEN = {'bad.mob'}


def _toolchain():
    try:
        from mobph.backends.toolchain import detect_toolchain
        return detect_toolchain()
    except Exception:
        return None


TC = _toolchain()


@unittest.skipUnless(TC is not None, '本机没有 JDK / Android SDK，跳过 Java 编译测试')
class TestGeneratedJavaCompiles(unittest.TestCase):
    def test_every_example_compiles(self):
        files = sorted(EXAMPLES.glob('*.mob'))
        self.assertTrue(files, 'examples/ 下没有 .mob')

        problems = []
        shutil.rmtree(OUT, ignore_errors=True)
        OUT.mkdir(parents=True)
        try:
            tmp = str(OUT)
            for f in files:
                program, src, smap = load_program(str(f))
                errs = [d for d in
                        SemanticChecker(program, src, str(f),
                                        source_map=smap).check()
                        if d.severity == 'error']
                if f.name in INTENTIONALLY_BROKEN:
                    self.assertTrue(errs, f'{f.name} 应该报错，但没有诊断')
                    continue
                if errs:
                    problems.append(
                        f'{f.name}: 有语义错误 {[e.message for e in errs]}')
                    continue

                java = gen_java(build_ir(program, str(f)))
                pkg_dir = Path(tmp) / f.stem / 'com' / 'mobph' / 'app'
                pkg_dir.mkdir(parents=True)
                jf = pkg_dir / 'MainActivity.java'
                jf.write_text(java, encoding='utf-8')
                classes = Path(tmp) / f.stem / 'classes'
                classes.mkdir()
                proc = subprocess.run(
                    [TC.javac, '-encoding', 'utf-8', '-cp', TC.android_jar,
                     '-d', str(classes), str(jf)],
                    capture_output=True, text=True, stdin=subprocess.DEVNULL,
                    encoding='utf-8', errors='replace')
                if proc.returncode != 0:
                    problems.append(
                        f'{f.name}: javac 失败\n{proc.stderr[:1500]}')
        finally:
            shutil.rmtree(OUT, ignore_errors=True)

        self.assertEqual(problems, [], '\n\n'.join(problems))

    def test_full_apk_pipeline(self):
        """完整走一遍 javac → d8 → aapt2 → zipalign → apksigner。"""
        from mobph.backends.android import build_apk

        src_path = EXAMPLES / 'hello.mob'
        src = src_path.read_text(encoding='utf-8')
        program = Parser(Lexer(src, str(src_path)).lex(), src,
                         str(src_path)).parse()
        errs = [d for d in SemanticChecker(program, src, str(src_path)).check()
                if d.severity == 'error']
        self.assertEqual(errs, [])

        shutil.rmtree(OUT, ignore_errors=True)
        OUT.mkdir(parents=True)
        try:
            apk = OUT / 'hello.apk'
            build_apk(build_ir(program, str(src_path)), str(apk), TC,
                      workdir=str(OUT / 'work'), version_name='1.0.0',
                      version_code=1)
            self.assertTrue(apk.exists(), f'没有产出 APK: {apk}')
            self.assertGreater(apk.stat().st_size, 5000, 'APK 大小异常')
            # apksigner verify 能过 = 签名有效
            verify = subprocess.run(
                [TC.apksigner, 'verify', '--print-certs', str(apk)],
                capture_output=True, text=True, stdin=subprocess.DEVNULL,
                encoding='utf-8', errors='replace')
            self.assertEqual(verify.returncode, 0,
                             f'签名校验失败\n{verify.stderr[:1200]}')
            # 不同平台/版本的 apksigner 输出格式不一样：
            # Windows 上是 "Signer #1 certificate DN:"，Linux 上是 "V3.0 Signer: certificate DN:"
            self.assertIn('certificate DN', verify.stdout, '签名信息缺失')
            self.assertIn('CN=Mobph Debug', verify.stdout, '不是用调试证书签的')
        finally:
            shutil.rmtree(OUT, ignore_errors=True)


class TestModules(unittest.TestCase):
    """多文件：import 展开、合并顺序、跨文件诊断定位、循环 import。"""

    def _write(self, root: Path, name: str, text: str) -> None:
        (root / name).write_text(text, encoding='utf-8')

    def test_example_imports_resolve(self):
        program, source, smap = load_program(str(EXAMPLES / 'import_demo.mob'))
        self.assertEqual([p.name for p in program.pages][:2], ['Home', 'Detail'])
        self.assertEqual(len(program.functions), 2)
        self.assertEqual(program.title, '模块化示例')

    def test_diagnostic_points_into_imported_file(self):
        root = OUT / 'mods'
        shutil.rmtree(root, ignore_errors=True)
        root.mkdir(parents=True)
        try:
            self._write(root, 'lib.mob',
                        'fun broken()\n  toast "{nobody}"\n')
            self._write(root, 'main.mob',
                        'android app "M"\nimport "lib.mob"\n'
                        'page Home\n  text "x"\n')
            program, source, smap = load_program(str(root / 'main.mob'))
            diags = [d for d in
                     SemanticChecker(program, source, str(root / 'main.mob'),
                                     source_map=smap).check()
                     if d.severity == 'error']
            self.assertTrue(diags, '模块里的错误没有被报出来')
            self.assertTrue(any(d.filename.endswith('lib.mob') for d in diags),
                            f'诊断没有指向模块文件：{[d.filename for d in diags]}')
            self.assertTrue(any(d.line == 2 for d in diags),
                            f'行号应是模块内的第 2 行：{[d.line for d in diags]}')
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_circular_import_terminates(self):
        root = OUT / 'cycle'
        shutil.rmtree(root, ignore_errors=True)
        root.mkdir(parents=True)
        try:
            self._write(root, 'a.mob', 'page A\n  text "a"\n')
            self._write(root, 'b.mob', 'import "a.mob"\npage B\n  text "b"\n')
            self._write(root, 'main.mob',
                        'android app "C"\nimport "a.mob"\nimport "b.mob"\n'
                        'page Home\n  text "h"\n')
            program, source, smap = load_program(str(root / 'main.mob'))
            names = [p.name for p in program.pages]
            self.assertEqual(names, ['Home', 'A', 'B'])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_module_cannot_compile_alone(self):
        with self.assertRaises(Exception) as ctx:
            load_program(str(EXAMPLES / 'modules' / 'util.mob'))
        self.assertIn('被 import 的模块', str(ctx.exception))

    def test_types_and_strings_merge_from_modules(self):
        root = OUT / 'merge'
        shutil.rmtree(root, ignore_errors=True)
        root.mkdir(parents=True)
        try:
            self._write(root, 'lib.mob',
                        'type Item\n  name string\n'
                        'strings zh\n  hi "你好"\n')
            self._write(root, 'main.mob',
                        'android app "M"\nimport "lib.mob"\n'
                        'page Home\n  text "x"\n')
            program, source, smap = load_program(str(root / 'main.mob'))
            self.assertIn('Item', program.types)
            self.assertEqual(program.types['Item'], [('name', 'string')])
            self.assertEqual(program.strings.get('zh'), {'hi': '你好'})
        finally:
            shutil.rmtree(root, ignore_errors=True)

    # ---------- 模块可见性 ----------

    def _errors_for(self, files: dict, main: str = 'main.mob'):
        root = OUT / 'vis'
        shutil.rmtree(root, ignore_errors=True)
        root.mkdir(parents=True)
        for name, text in files.items():
            self._write(root, name, text)
        program, source, smap = load_program(str(root / main))
        try:
            return [d for d in
                    SemanticChecker(program, source, str(root / main),
                                    source_map=smap).check()
                    if d.severity == 'error']
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_private_function_not_visible_outside_module(self):
        es = self._errors_for({
            'lib.mob': 'fun secret()\n  return "x"\n',
            'main.mob': ('android app "M"\nimport "lib.mob"\npage Home\n'
                         '  button "b"\n    when tapped\n      set a = secret()\n'),
        })
        self.assertTrue(any('私有' in d.message for d in es), es)

    def test_exported_function_visible(self):
        es = self._errors_for({
            'lib.mob': 'export fun secret()\n  return "x"\n',
            'main.mob': ('android app "M"\nimport "lib.mob"\npage Home\n'
                         '  button "b"\n    when tapped\n      set a = secret()\n'),
        })
        self.assertEqual(es, [])

    def test_private_function_usable_inside_module(self):
        es = self._errors_for({
            'lib.mob': ('fun inner()\n  return "i"\n'
                        'export fun outer()\n  return inner()\n'),
            'main.mob': ('android app "M"\nimport "lib.mob"\npage Home\n'
                         '  button "b"\n    when tapped\n      set a = outer()\n'),
        })
        self.assertEqual(es, [])

    def test_cross_module_name_collision(self):
        es = self._errors_for({
            'a.mob': 'export fun dup()\n  return "a"\n',
            'b.mob': 'export fun dup()\n  return "b"\n',
            'main.mob': ('android app "M"\nimport "a.mob"\nimport "b.mob"\n'
                         'page Home\n  text "x"\n'),
        })
        self.assertTrue(any('重复定义' in d.message for d in es), es)

    def test_private_type_not_visible_outside_module(self):
        es = self._errors_for({
            'lib.mob': 'type Secret\n  v string\n',
            'main.mob': ('android app "M"\nimport "lib.mob"\npage Home\n'
                         '  button "b"\n    when tapped\n'
                         '      set o = Secret { v: "x" }\n'),
        })
        self.assertTrue(any('私有' in d.message for d in es), es)


@unittest.skipUnless(TC is not None, '本机没有 JDK / Android SDK，跳过发布构建测试')
class TestReleaseBuild(unittest.TestCase):
    def test_release_build_with_custom_keystore_and_r8(self):
        """正式发布：自己的 keystore + R8 混淆。"""
        from mobph.backends.android import build_apk

        src_path = EXAMPLES / 'showcase.mob'
        program, merged, smap = load_program(str(src_path))
        errs = [d for d in SemanticChecker(program, merged,
                                          str(src_path),
                                          source_map=smap).check()
                if d.severity == 'error']
        self.assertEqual(errs, [])

        shutil.rmtree(OUT, ignore_errors=True)
        OUT.mkdir(parents=True)
        try:
            ks = OUT / 'release.keystore'
            gen = subprocess.run(
                [TC.keytool, '-genkeypair', '-keystore', str(ks),
                 '-alias', 'release', '-keyalg', 'RSA', '-keysize', '2048',
                 '-validity', '365', '-storepass', 'release123',
                 '-keypass', 'release123', '-noprompt',
                 '-dname', 'CN=Mobph Release,O=Mobph,C=CN'],
                capture_output=True, text=True, stdin=subprocess.DEVNULL)
            self.assertEqual(gen.returncode, 0, gen.stderr[:800])

            apk = OUT / 'release.apk'
            build_apk(build_ir(program, str(src_path)), str(apk), TC,
                      workdir=str(OUT / 'work'), version_name='2.0.0',
                      version_code=2, keystore=str(ks),
                      ks_pass='release123', ks_alias='release',
                      key_pass='release123', minify=True)
            self.assertTrue(apk.exists())
            verify = subprocess.run(
                [TC.apksigner, 'verify', '--print-certs', str(apk)],
                capture_output=True, text=True,
                encoding='utf-8', errors='replace')
            self.assertEqual(verify.returncode, 0, verify.stderr[:800])
            self.assertIn('CN=Mobph Release', verify.stdout,
                          '没有用指定的 release keystore 签名')
            self.assertTrue((OUT / 'work' / 'proguard-rules.pro').exists(),
                            'R8 没有生成 keep 规则')

            # 混淆后的 dex 必须仍包含应用代码：keep 规则写错会让 R8 把
            # build_* / 监听器当不可达删掉，编出一个只剩空方法的坏包。
            dex = OUT / 'work' / 'dex' / 'classes.dex'
            dexdump = Path(TC.d8).parent / 'dexdump.exe'
            if not dexdump.exists():
                dexdump = Path(TC.d8).parent / 'dexdump'
            if dexdump.exists() and dex.exists():
                dump = subprocess.run([str(dexdump), '-d', str(dex)],
                                      capture_output=True, text=True,
                                      errors='replace')
                method_count = dump.stdout.count('name          :')
                self.assertGreater(method_count, 20,
                                   f'R8 把应用代码删光了：dex 只剩 {method_count} 个方法')
                self.assertIn('onCreate', dump.stdout)
        finally:
            shutil.rmtree(OUT, ignore_errors=True)


if __name__ == '__main__':
    unittest.main()
