"""命令行入口。"""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

try:                       # 只有 .mob 文件关联（setup-assoc）需要，且仅 Windows 有
    import winreg
except ImportError:        # pragma: no cover - 非 Windows 平台
    winreg = None

from .compiler.lexer import Lexer
from .compiler.parser import Parser
from .compiler.loader import load_program
from .compiler.sema import SemanticChecker
from .compiler.ir import build_ir
from .diagnostics import MobphError
from . import __version__


PKG_DIR = Path(__file__).parent
PROJECT_DIR = PKG_DIR.parent
TOOLS_DIR = PKG_DIR / 'tools'
ASSETS_DIR = PROJECT_DIR / 'assets'


def _load(path: str) -> str:
    p = Path(path)
    if not p.exists():
        print(f'error: 文件不存在: {path}', file=sys.stderr)
        sys.exit(2)
    return p.read_text(encoding='utf-8')


def _find_java() -> str:
    j = shutil.which('java')
    if j:
        return j
    import os
    jh = os.environ.get('JAVA_HOME')
    if jh:
        p = Path(jh) / 'bin' / 'java.exe'
        if p.exists():
            return str(p)
    raise RuntimeError('找不到 java 命令')


def _png_to_ico(png_path: str, ico_path: str) -> None:
    java = _find_java()
    tool = TOOLS_DIR / 'IconToIco.java'
    if not tool.exists():
        raise RuntimeError(f'找不到 {tool}')
    proc = subprocess.run(
        [java, str(tool), str(png_path), str(ico_path)],
        capture_output=True, text=True,
        encoding='utf-8', errors='replace',
    )
    if proc.returncode != 0:
        if proc.stdout:
            print(proc.stdout, file=sys.stderr)
        if proc.stderr:
            print(proc.stderr, file=sys.stderr)
        raise RuntimeError(f'IconToIco 失败 (退出码 {proc.returncode})')
    for line in proc.stdout.splitlines():
        if line.startswith('Source:') or line.startswith('ICO:'):
            print(f'    {line}')


def _make_default_icon_png(png_path: str) -> None:
    java = _find_java()
    tool = TOOLS_DIR / 'MakeIcon.java'
    if not tool.exists():
        raise RuntimeError(f'找不到 {tool}')
    proc = subprocess.run(
        [java, str(tool), str(png_path)],
        capture_output=True, text=True,
        encoding='utf-8', errors='replace',
    )
    if proc.returncode != 0:
        if proc.stdout:
            print(proc.stdout, file=sys.stderr)
        if proc.stderr:
            print(proc.stderr, file=sys.stderr)
        raise RuntimeError(f'MakeIcon 失败 (退出码 {proc.returncode})')


def _frontend(path: str):
    try:
        program, source, source_map = load_program(path)
    except MobphError as e:
        print(e.diagnostic.render(), file=sys.stderr)
        return None, None, True

    checker = SemanticChecker(program, source, path, source_map=source_map)
    diags = checker.check()
    errors = [d for d in diags if d.severity == 'error']
    for d in diags:
        stream = sys.stderr if d.severity == 'error' else sys.stdout
        print(d.render(), file=stream)
    if errors:
        return None, None, True
    return program, source, False


def _print_program_impl(program):
    def _fmt_props(props: dict) -> str:
        if not props:
            return ''
        items = [k if v is True else f'{k}:{v}' for k, v in props.items()]
        return ' {' + ', '.join(items) + '}'

    def _print_stmt(stmt, prefix):
        name = type(stmt).__name__.replace('Stmt', '')
        if name == 'Set':
            print(f'{prefix}Set {stmt.var} = <expr>')
        elif name == 'Toast':
            print(f'{prefix}Toast <expr>')
        elif name == 'Goto':
            print(f'{prefix}Goto {stmt.page}')
        elif name == 'If':
            print(f'{prefix}If <expr>')
            for s in stmt.then: _print_stmt(s, prefix + '  ')
            if stmt.else_:
                print(f'{prefix}Else')
                for s in stmt.else_: _print_stmt(s, prefix + '  ')
        elif name == 'Repeat':
            print(f'{prefix}Repeat <expr>')
            for s in stmt.body: _print_stmt(s, prefix + '  ')

    def _print_widget(w, prefix, is_last):
        branch = '└─ ' if is_last else '├─ '
        text = f' "{w.text}"' if w.text else ''
        print(f'{prefix}{branch}{w.type}{text}{_fmt_props(w.props)}')
        child_prefix = prefix + ('   ' if is_last else '│  ')
        for ev, stmts in w.events.items():
            print(f'{child_prefix}└─ on {ev}:')
            for s in stmts: _print_stmt(s, child_prefix + '     ')
        for i, c in enumerate(w.children):
            if hasattr(c, 'type'):
                _print_widget(c, child_prefix, i == len(w.children) - 1)
            else:
                print(f'{child_prefix}└─ for {c.var} in <expr>')

    print(f'Program (platform: {program.platform})')
    if program.app_name:
        print(f'  app: "{program.app_name}"')
    if program.title:
        print(f'  title: "{program.title}"')
    if program.icon:
        print(f'  icon:  "{program.icon}"')
    for i, page in enumerate(program.pages):
        last = (i == len(program.pages) - 1)
        branch = '└─ ' if last else '├─ '
        print(f'  {branch}Page {page.name}')
        page_prefix = '  ' + ('   ' if last else '│  ')
        for j, w in enumerate(page.children):
            if hasattr(w, 'type'):
                _print_widget(w, page_prefix, j == len(page.children) - 1)
            else:
                print(f'{page_prefix}└─ for {w.var} in <expr>')


def cmd_tokens(args):
    source = _load(args.file)
    try:
        tokens = Lexer(source, args.file).lex()
    except MobphError as e:
        print(e.diagnostic.render(), file=sys.stderr)
        return 1
    for t in tokens:
        print(f'{t.line:>4}:{t.col:<3}  {t.type.name:<10}  {t.raw!r}')
    return 0


def cmd_check(args):
    program, source, fatal = _frontend(args.file)
    if fatal:
        return 1
    print('OK')
    return 0


def cmd_parse(args):
    program, source, fatal = _frontend(args.file)
    if fatal:
        return 1
    _print_program_impl(program)
    return 0


def cmd_complete(args):
    """输出补全候选（每行 "名字\\t类别"），供编辑器 / LSP 接入。"""
    from .complete import complete_at

    path = Path(args.file)
    try:
        text = path.read_text(encoding='utf-8')
    except OSError as e:
        print(f'读不到文件：{e}', file=sys.stderr)
        return 1
    lines = text.splitlines()
    line_no = args.line if args.line is not None else len(lines)
    for name, kind in complete_at(lines, line_no, args.col):
        print(f'{name}\t{kind}')
    return 0


def cmd_doctor(args):
    """检查 / 自动安装编译 APK 所需的环境。"""
    from . import envsetup

    report = envsetup.check()
    print('[Mobph] 环境检查')
    print(report.render())

    if args.install and report.missing():
        print('\n[Mobph] 开始自动安装（下载到 ~/.mobph，不需要管理员权限）…')

        def progress(msg, frac):
            bar = '#' * int(frac * 20)
            print(f'  [{bar:<20}] {int(frac * 100):>3}%  {msg}')

        try:
            report = envsetup.install(progress)
        except Exception as e:                     # noqa: BLE001
            print(f'\n[Mobph] 自动安装失败：{e}', file=sys.stderr)
            return 1
        print('\n[Mobph] 安装后再检查一次：')
        print(report.render())

    if report.ok:
        print('\n[Mobph] 环境就绪，可以 mobph build 了。')
        return 0
    print('\n[Mobph] 还缺环境。可以运行 `mobph doctor --install` 自动安装，'
          '或按上面的提示手动安装。', file=sys.stderr)
    return 1


def cmd_edit(args):
    """打开桌面编辑器。"""
    from .editor.app import run_editor

    target = Path(args.file).resolve() if args.file else None
    if target is not None and not target.exists() and target.suffix != '.mob':
        print(f'error: 文件不存在: {target}', file=sys.stderr)
        return 2
    return run_editor(target, install_if_missing=not args.no_install)


def cmd_build(args):
    program, source, fatal = _frontend(args.file)
    if fatal:
        return 1

    print(f'[Mobph] 编译 {args.file}')
    ir = build_ir(program, args.file)
    print(f'  平台:    {ir.platform}')
    print(f'  包名:    {ir.package}')
    print(f'  应用:    {ir.app_name}')
    print(f'  标题:    {ir.title}')
    if ir.icon:
        print(f'  图标:    {ir.icon}')
    print(f'  页面:    {", ".join(p.name for p in ir.pages)}')
    if ir.variables:
        var_strs = [f'{v.name}:{v.type}' for v in ir.variables]
        print(f'  变量:    {", ".join(var_strs)}')
    else:
        print(f'  变量:    (无)')

    if ir.platform != 'android':
        print(f'error: 平台 {ir.platform!r} 尚未实现', file=sys.stderr)
        return 1

    try:
        from .backends.toolchain import detect_toolchain
        tc = detect_toolchain(args.sdk)
        print('[Mobph] 工具链:')
        print(tc.describe())
    except RuntimeError as e:
        print(f'error: {e}', file=sys.stderr)
        return 1

    try:
        from .backends.android import build_apk
        out = args.output or f'build/{Path(args.file).stem}.apk'
        build_apk(ir, out, tc, workdir=args.workdir,
                  version_name=args.version_name,
                  version_code=args.version_code,
                  keystore=args.keystore,
                  ks_pass=args.ks_pass,
                  ks_alias=args.ks_alias,
                  key_pass=args.key_pass,
                  minify=args.minify)
    except RuntimeError as e:
        print(f'error: {e}', file=sys.stderr)
        return 1
    return 0


def cmd_setup_icon(args):
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    png = ASSETS_DIR / 'mobph.png'
    ico = ASSETS_DIR / 'mobph.ico'

    print('[Mobph] 生成默认 PNG...')
    try:
        _make_default_icon_png(str(png))
    except RuntimeError as e:
        print(f'error: {e}', file=sys.stderr)
        return 1

    print('[Mobph] 生成多尺寸 ICO...')
    try:
        _png_to_ico(str(png), str(ico))
    except RuntimeError as e:
        print(f'error: {e}', file=sys.stderr)
        return 1

    print()
    print(f'[Mobph] ✅ 完成')
    print(f'         PNG: {png}')
    print(f'         ICO: {ico}')
    return 0


def _delete_reg_tree(root, path: str):
    try:
        key = winreg.OpenKey(root, path, 0, winreg.KEY_ALL_ACCESS)
    except FileNotFoundError:
        return
    while True:
        try:
            sub = winreg.EnumKey(key, 0)
            _delete_reg_tree(root, path + '\\' + sub)
        except OSError:
            break
    winreg.CloseKey(key)
    try:
        winreg.DeleteKey(root, path)
    except OSError:
        pass


def cmd_setup_assoc(args):
    if sys.platform != 'win32':
        print('error: 仅支持 Windows', file=sys.stderr)
        return 1

    if args.uninstall:
        print('[Mobph] 正在注销 .mob 文件关联...')
        _delete_reg_tree(winreg.HKEY_CURRENT_USER, r'Software\Classes\Mobph.Source')
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                 r'Software\Classes\.mob', 0, winreg.KEY_ALL_ACCESS)
            try:
                winreg.DeleteValue(key, '')
            except FileNotFoundError:
                pass
            winreg.CloseKey(key)
        except FileNotFoundError:
            pass
        print('[Mobph] ✅ 已注销')
        try:
            subprocess.run(['ie4uinit.exe', '-show'], timeout=5, capture_output=True)
        except (OSError, subprocess.TimeoutExpired):
            pass
        return 0

    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    default_ico = ASSETS_DIR / 'mobph.ico'

    if args.icon:
        src = Path(args.icon).resolve()
        if not src.exists():
            print(f'error: 找不到文件 {src}', file=sys.stderr)
            return 1
        suffix = src.suffix.lower()
        if suffix == '.ico':
            ico = src
        elif suffix == '.png':
            ico = default_ico
            print(f'[Mobph] PNG → ICO: {src}')
            try:
                _png_to_ico(str(src), str(ico))
            except RuntimeError as e:
                print(f'error: {e}', file=sys.stderr)
                return 1
        else:
            print(f'error: 只支持 PNG 或 ICO', file=sys.stderr)
            return 1
    else:
        if not default_ico.exists():
            print(f'error: 找不到默认图标 {default_ico}', file=sys.stderr)
            print('  请先运行: mobph setup-icon', file=sys.stderr)
            return 1
        ico = default_ico

    print(f'[Mobph] 注册 .mob 文件关联（图标: {ico}）...')
    key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, r'Software\Classes\.mob')
    winreg.SetValueEx(key, '', 0, winreg.REG_SZ, 'Mobph.Source')
    winreg.CloseKey(key)

    key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, r'Software\Classes\Mobph.Source')
    winreg.SetValueEx(key, '', 0, winreg.REG_SZ, 'Mobph Source File')
    winreg.CloseKey(key)

    key = winreg.CreateKey(winreg.HKEY_CURRENT_USER,
                           r'Software\Classes\Mobph.Source\DefaultIcon')
    winreg.SetValueEx(key, '', 0, winreg.REG_SZ, str(ico) + ',0')
    winreg.CloseKey(key)

    # 默认打开方式：双击 .mob 用编辑器打开（pythonw 不弹黑框）
    exe = Path(sys.executable)
    pythonw = exe.with_name('pythonw.exe')
    launcher = pythonw if pythonw.exists() else exe
    key = winreg.CreateKey(winreg.HKEY_CURRENT_USER,
                           r'Software\Classes\Mobph.Source\shell\open\command')
    winreg.SetValueEx(key, '', 0, winreg.REG_SZ,
                      f'"{launcher}" -m mobph edit "%1"')
    winreg.CloseKey(key)

    # 右键菜单
    for verb, label, sub in (
            ('edit', '用 Mobph 编辑器打开', 'edit'),
            ('check', '用 Mobph 检查语法', 'check'),
            ('build', '用 Mobph 构建 APK', 'build app')):
        base = rf'Software\Classes\Mobph.Source\shell\{verb}'
        key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, base)
        winreg.SetValueEx(key, '', 0, winreg.REG_SZ, label)
        winreg.SetValueEx(key, 'Icon', 0, winreg.REG_SZ, str(ico) + ',0')
        winreg.CloseKey(key)
        key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, base + r'\command')
        if verb == 'edit':
            winreg.SetValueEx(key, '', 0, winreg.REG_SZ,
                              f'"{launcher}" -m mobph {sub} "%1"')
        else:
            winreg.SetValueEx(key, '', 0, winreg.REG_SZ,
                              f'cmd /k ""{exe}" -m mobph {sub} "%1""')
        winreg.CloseKey(key)
    print('[Mobph] 已注册：双击打开编辑器，右键可「检查语法 / 构建 APK」')

    try:
        subprocess.run(['ie4uinit.exe', '-show'], timeout=5, capture_output=True)
    except (OSError, subprocess.TimeoutExpired):
        pass

    print('[Mobph] ✅ 已注册')
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog='mobph', description='Mobph — 为移动端而生的编程语言')
    parser.add_argument('--version', action='version', version=f'Mobph {__version__}')
    sub = parser.add_subparsers(dest='command')

    p_parse = sub.add_parser('parse', help='解析 .mob 并打印 AST')
    p_parse.add_argument('file')

    p_tokens = sub.add_parser('tokens', help='打印 token 流')
    p_tokens.add_argument('file')

    p_check = sub.add_parser('check', help='语义检查')
    p_check.add_argument('file')

    p_complete = sub.add_parser('complete', help='输出补全候选（编辑器集成用）')
    p_complete.add_argument('file')
    p_complete.add_argument('--line', type=int, default=None,
                            help='行号（1 起，默认最后一行）')
    p_complete.add_argument('--col', type=int, default=None,
                            help='列号（0 起，默认行尾）')

    p_doctor = sub.add_parser('doctor', help='检查 / 自动安装 JDK 与 Android SDK')
    p_doctor.add_argument('--install', action='store_true',
                          help='缺什么就自动下载安装到 ~/.mobph')

    p_edit = sub.add_parser('edit', help='打开 Mobph 桌面编辑器')
    p_edit.add_argument('file', nargs='?', default=None)
    p_edit.add_argument('--no-install', action='store_true',
                        help='缺环境时不要自动安装')

    p_build = sub.add_parser('build', help='编译为 APK')
    p_build.add_argument('platform', choices=['app'],
                          help='构建目标（暂只支持 app）')
    p_build.add_argument('file')
    p_build.add_argument('-o', '--output', default=None)
    p_build.add_argument('--sdk', default=None)
    p_build.add_argument('--workdir', default='build')
    p_build.add_argument('--version-name', default='1.0',
                         help='Android versionName（默认 1.0）')
    p_build.add_argument('--version-code', type=int, default=1,
                         help='Android versionCode，每次发版必须递增（默认 1）')
    p_build.add_argument('--keystore', default=None,
                         help='签名用的 keystore 路径（默认用内置 debug.keystore）')
    p_build.add_argument('--ks-pass', default=None, help='keystore 口令')
    p_build.add_argument('--ks-alias', default='mobph', help='签名别名（默认 mobph）')
    p_build.add_argument('--key-pass', default=None, help='私钥口令（默认同 keystore）')
    p_build.add_argument('--minify', action='store_true',
                         help='用 R8 混淆压缩（正式发布建议开启）')

    p_setup_icon = sub.add_parser('setup-icon', help='生成 Mobph 默认图标')
    p_setup_assoc = sub.add_parser('setup-assoc', help='注册/注销 .mob 文件关联')
    p_setup_assoc.add_argument('--uninstall', action='store_true')
    p_setup_assoc.add_argument('--icon', default=None)

    args = parser.parse_args(argv)

    if args.command == 'parse':       return cmd_parse(args)
    if args.command == 'tokens':      return cmd_tokens(args)
    if args.command == 'check':       return cmd_check(args)
    if args.command == 'complete':    return cmd_complete(args)
    if args.command == 'doctor':      return cmd_doctor(args)
    if args.command == 'edit':        return cmd_edit(args)
    if args.command == 'build':       return cmd_build(args)
    if args.command == 'setup-icon':  return cmd_setup_icon(args)
    if args.command == 'setup-assoc': return cmd_setup_assoc(args)

    parser.print_help()
    return 0