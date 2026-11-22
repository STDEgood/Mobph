"""Android 后端：IR → APK。"""

import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from ..compiler.ir.nodes import IRProgram
from ..compiler.codegen import gen_java, gen_manifest
from .toolchain import Toolchain
from .icon import make_android_icons


TARGET_SDK = 34
MIN_SDK = 21


def _run(cmd: list[str], cwd: Path | None = None, desc: str = ''):
    if desc:
        print(f'  [android] {desc}')
    short = ' '.join(str(c) for c in cmd[:4]) + (' ...' if len(cmd) > 4 else '')
    print(f'           $ {short}')
    proc = subprocess.run(
        cmd, cwd=cwd, capture_output=True, text=True,
        encoding='utf-8', errors='replace',
        # 绝不让孩子进程继承 stdin：keytool 之类的工具在等输入时会永久卡住
        stdin=subprocess.DEVNULL,
    )
    if proc.returncode != 0:
        if proc.stdout:
            print(proc.stdout, file=sys.stderr)
        if proc.stderr:
            print(proc.stderr, file=sys.stderr)
        raise RuntimeError(f'命令失败 (退出码 {proc.returncode}): {cmd[0]}')
    return proc


def _ensure_keystore(keytool: str, path: Path) -> None:
    if path.exists():
        return
    if not keytool:
        raise RuntimeError(
            '需要生成签名密钥库，但找不到 keytool。\n'
            '  请确认 JDK 安装完整。')
    print(f'  [android] 生成签名密钥库: {path}')
    _run([
        keytool, '-genkeypair',
        '-keystore', str(path),
        '-alias', 'mobph',
        '-keyalg', 'RSA', '-keysize', '2048',
        '-validity', '10000',
        '-storepass', 'mobph123',
        '-keypass', 'mobph123',
        '-dname', 'CN=Mobph Debug,O=Mobph,C=CN',
    ])


def build_apk(program: IRProgram, out_path: str, tc: Toolchain,
              workdir: str = 'build', version_name: str = '1.0',
              version_code: int = 1, keystore: str | None = None,
              ks_pass: str | None = None, ks_alias: str = 'mobph',
              key_pass: str | None = None, minify: bool = False) -> str:
    work = Path(workdir).resolve()
    out_path = Path(out_path).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    if work.exists():
        shutil.rmtree(work)
    (work / 'java').mkdir(parents=True)
    (work / 'classes').mkdir()
    (work / 'dex').mkdir()
    (work / 'res').mkdir()

    # 1. Java
    print('[1/7] 生成 Java 源码')
    pkg_dir = work / 'java' / Path(program.package.replace('.', '/'))
    pkg_dir.mkdir(parents=True, exist_ok=True)
    java_src = gen_java(program)
    (pkg_dir / 'MainActivity.java').write_text(java_src, encoding='utf-8')

    # 2. 图标
    print('[2/7] 处理图标')
    icon_used = False
    if program.icon:
        base = Path(program.filename).resolve().parent
        icon_abs = (base / program.icon).resolve()
        if icon_abs.exists() and icon_abs.suffix.lower() == '.png':
            print(f'       源图: {icon_abs}')
            try:
                make_android_icons(str(icon_abs), str(work / 'res'))
                icon_used = True
            except Exception as e:
                print(f'       [警告] 图标处理失败: {e}')
                print(f'       将使用系统默认图标')
        else:
            print(f'       [警告] 图标不存在或格式不对: {icon_abs}')
            print(f'       将使用系统默认图标')
    if not icon_used:
        print('       （使用系统默认图标）')

    # 3. Manifest
    print(f'[3/7] 生成 AndroidManifest.xml (targetSdk={TARGET_SDK}, icon={"自定义" if icon_used else "默认"})')
    manifest = gen_manifest(program, min_sdk=MIN_SDK, target_sdk=TARGET_SDK,
                            has_icon=icon_used,
                            version_name=version_name,
                            version_code=version_code)
    (work / 'AndroidManifest.xml').write_text(manifest, encoding='utf-8')

    # 4. javac —— 去掉 -source/-target，让 JDK 用默认
    print('[4/7] 编译 Java → class')
    java_files = list(pkg_dir.glob('*.java'))
    _run([
        tc.javac,
        '-encoding', 'utf-8',
        '-cp', tc.android_jar,
        '-d', str(work / 'classes'),
        *[str(f) for f in java_files],
    ], desc='javac')

    # 5. d8 / R8
    class_files = list((work / 'classes').rglob('*.class'))
    if not class_files:
        raise RuntimeError('javac 没有产生任何 .class 文件')
    if minify:
        print('[5/7] R8: 混淆 + 压缩 class → dex')
        r8_jar = Path(tc.d8).parent / 'lib' / 'd8.jar'
        jdk = Path(tc.javac)
        java = str(jdk.with_name('java' + jdk.suffix))
        if r8_jar.exists():
            rules = work / 'proguard-rules.pro'
            # 注意：必须整体 keep MainActivity 的所有成员。
            # 试过只 keep 生命周期方法，R8 会把 build_* / 监听器等当作不可达删掉，
            # 编出一个只有 4 个空方法的坏包（dex 只剩 1.5KB）。
            # tests/test_build.py 里有 dexdump 断言防止这种回归。
            rules.write_text(
                f'-keep class {program.package}.MainActivity {{ *; }}\n'
                f'-dontwarn **\n', encoding='utf-8')
            _run([
                java, '-cp', str(r8_jar), 'com.android.tools.r8.R8',
                '--release',
                '--min-api', str(MIN_SDK),
                '--lib', tc.android_jar,
                '--pg-conf', str(rules),
                '--output', str(work / 'dex'),
                *[str(f) for f in class_files],
            ], desc='R8')
        else:
            print('       [警告] 找不到 r8（d8.jar），退回 d8 --release')
            _run([
                tc.d8, '--release',
                '--lib', tc.android_jar,
                '--output', str(work / 'dex'),
                '--min-api', str(MIN_SDK),
                *[str(f) for f in class_files],
            ], desc='d8 --release')
    else:
        print('[5/7] d8: class → dex')
        _run([
            tc.d8,
            '--lib', tc.android_jar,
            '--output', str(work / 'dex'),
            '--min-api', str(MIN_SDK),
            *[str(f) for f in class_files],
        ], desc='d8')

    # 6. aapt2
    print('[6/7] aapt2 compile + link')
    res_zip = work / 'res.zip'
    has_res = icon_used and any((work / 'res').iterdir())
    if has_res:
        _run([
            tc.aapt2, 'compile',
            '--dir', str(work / 'res'),
            '-o', str(res_zip),
        ], desc='aapt2 compile')

    unsigned = work / 'unsigned.apk'
    link_cmd = [
        tc.aapt2, 'link',
        '-o', str(unsigned),
        '-I', tc.android_jar,
        '--manifest', str(work / 'AndroidManifest.xml'),
        '--min-sdk-version', str(MIN_SDK),
        '--target-sdk-version', str(TARGET_SDK),
    ]
    if has_res:
        link_cmd.append(str(res_zip))
    _run(link_cmd, desc='aapt2 link')

    print('      合并 classes.dex 到 APK')
    with zipfile.ZipFile(unsigned, 'a') as z:
        z.write(work / 'dex' / 'classes.dex', 'classes.dex')

    # 7. zipalign + apksigner
    print('[7/7] zipalign + apksigner')
    aligned = work / 'aligned.apk'
    _run([tc.zipalign, '-f', '4', str(unsigned), str(aligned)],
         desc='zipalign')

    # 签名：默认用仓库里的 debug.keystore；正式发布传自己的 keystore
    if keystore:
        ks_path = Path(keystore).resolve()
        if not ks_path.exists():
            raise RuntimeError(f'找不到 keystore：{ks_path}')
    else:
        ks_path = Path(__file__).parent.parent / 'debug.keystore'
        _ensure_keystore(tc.keytool, ks_path)
        print('       [提示] 正在用 debug.keystore 签名，正式发布请传 '
              '--keystore/--ks-pass')
    store_pass = ks_pass or 'mobph123'
    signing_pass = key_pass or store_pass

    _run([
        tc.apksigner, 'sign',
        '--ks', str(ks_path),
        '--ks-key-alias', ks_alias,
        '--ks-pass', f'pass:{store_pass}',
        '--key-pass', f'pass:{signing_pass}',
        '--v1-signing-enabled', 'true',
        '--v2-signing-enabled', 'true',
        '--v3-signing-enabled', 'true',
        '--out', str(out_path),
        str(aligned),
    ], desc='apksigner')

    size = out_path.stat().st_size
    print(f'\n[Mobph] ✅ APK: {out_path}')
    print(f'         大小: {size} 字节')
    return str(out_path)
