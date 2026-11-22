"""环境探测与自动安装。

`mobph doctor` 用它检查本机能不能编译 APK；缺东西时可以用 `--install` 自动装
（下载 Temurin JDK 与 Android cmdline-tools 到 `~/.mobph/`，不需要管理员权限，
也不改系统环境变量——路径写进 `~/.mobph/config.json`，编译器从这里读）。

编辑器启动时也用这里的 `check()`，缺环境就弹"一键安装"。
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

MOBPH_HOME = Path.home() / '.mobph'
CONFIG_PATH = MOBPH_HOME / 'config.json'
DOWNLOADS = MOBPH_HOME / 'downloads'
JDK_DIR = MOBPH_HOME / 'jdk'
SDK_DIR = MOBPH_HOME / 'sdk'

REQUIRED_JAVA = 17
SDK_PACKAGES = ['platform-tools', 'platforms;android-34', 'build-tools;34.0.0']

_OS = 'windows' if sys.platform == 'win32' else (
    'mac' if sys.platform == 'darwin' else 'linux')
_ARCH = 'x64' if platform.machine().lower() in ('amd64', 'x86_64') else 'aarch64'

# Temurin 官方下载入口（latest 路径，不需要指定具体版本号）
JDK_URL = ('https://api.adoptium.net/v3/binary/latest/'
           f'{REQUIRED_JAVA}/ga/{_OS}/{_ARCH}/jdk/hotspot/normal/eclipse'
           '?project=jdk')

# Android 官方命令行工具（固定版本，避免 latest 路径漂移）
_CMDLINE_VERSION = '11076708'
CMDLINE_URL = (
    f'https://dl.google.com/android/repository/'
    f'commandlinetools-{"win" if _OS == "windows" else ("mac" if _OS == "mac" else "linux")}'
    f'-{_CMDLINE_VERSION}_latest.zip')


@dataclass
class Item:
    """一项环境检查的结果。"""
    key: str
    label: str
    ok: bool
    detail: str = ''
    fix: str = ''          # 缺失时的处理建议


@dataclass
class EnvReport:
    items: list[Item] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(i.ok for i in self.items)

    def missing(self) -> list[Item]:
        return [i for i in self.items if not i.ok]

    def by_key(self, key: str) -> Item | None:
        for i in self.items:
            if i.key == key:
                return i
        return None

    def render(self) -> str:
        lines = []
        for i in self.items:
            mark = '✓' if i.ok else '✗'
            detail = f'  {i.detail}' if i.detail else ''
            lines.append(f'  {mark} {i.label}{detail}')
            if not i.ok and i.fix:
                lines.append(f'      → {i.fix}')
        return '\n'.join(lines)


def read_config() -> dict:
    try:
        return json.loads(CONFIG_PATH.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def write_config(**values) -> Path:
    cfg = read_config()
    cfg.update({k: str(v) for k, v in values.items() if v})
    MOBPH_HOME.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(
        json.dumps(cfg, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    return CONFIG_PATH


# ---------------- 探测 ----------------

def _java_version(javac: Path) -> str:
    try:
        out = subprocess.run([str(javac), '-version'],
                             capture_output=True, text=True,
                             stdin=subprocess.DEVNULL, timeout=20)
        text = (out.stdout or '') + (out.stderr or '')
        return text.strip().splitlines()[0] if text.strip() else ''
    except (OSError, subprocess.SubprocessError):
        return ''


def find_jdk() -> tuple[Path | None, str]:
    """返回 (JAVA_HOME, javac -version 文本)。找不到返回 (None, '')。"""
    from .backends.toolchain import _find_jdk as _tc_find_jdk

    try:
        javac, _keytool = _tc_find_jdk()
    except Exception:                       # noqa: BLE001 - 探测失败就是没装
        return None, ''
    if not javac:
        return None, ''
    p = Path(javac)
    # bin/javac → JAVA_HOME
    home = p.parent.parent if p.parent.name == 'bin' else p.parent
    return home, _java_version(p)


def sdk_root() -> Path | None:
    from .backends.toolchain import _find_sdk_root

    try:
        return _find_sdk_root()
    except Exception:                       # noqa: BLE001
        return None


def _sdk_parts(sdk: Path) -> tuple[bool, bool, str]:
    """返回 (build-tools 有, platform 有, 描述)。"""
    bt = sdk / 'build-tools'
    pl = sdk / 'platforms'
    has_bt = bt.is_dir() and any(bt.iterdir())
    has_pl = pl.is_dir() and any(pl.iterdir())
    desc = []
    if has_bt:
        desc.append('build-tools ' + ', '.join(sorted(d.name for d in bt.iterdir())))
    if has_pl:
        desc.append('platforms ' + ', '.join(sorted(d.name for d in pl.iterdir())))
    return has_bt, has_pl, '；'.join(desc)


def adb_path() -> Path | None:
    sdk = sdk_root()
    if sdk:
        cand = sdk / 'platform-tools' / ('adb.exe' if _OS == 'windows' else 'adb')
        if cand.exists():
            return cand
    found = shutil.which('adb')
    return Path(found) if found else None


def check() -> EnvReport:
    """检查全部前置条件。"""
    r = EnvReport()

    py_ok = sys.version_info >= (3, 10)
    r.items.append(Item(
        'python', 'Python 3.10+', py_ok,
        f'{sys.version.split()[0]}',
        '从 https://www.python.org/downloads/ 装 3.10 或更高版本'))

    jdk_home, jdk_ver = find_jdk()
    r.items.append(Item(
        'jdk', f'JDK {REQUIRED_JAVA}+', bool(jdk_home),
        jdk_ver or (str(jdk_home) if jdk_home else '未找到 javac'),
        '运行 `mobph doctor --install` 自动下载，或安装 JDK 17 并设置 JAVA_HOME'))

    sdk = sdk_root()
    if sdk is None:
        r.items.append(Item(
            'sdk', 'Android SDK', False, '未找到 SDK 目录',
            '运行 `mobph doctor --install` 自动下载，或设置 ANDROID_HOME'))
        r.items.append(Item('build_tools', 'build-tools', False, '',
                            '需要 Android SDK build-tools 34.0.0'))
        r.items.append(Item('platform', 'android.jar（platform 34）', False, '',
                            '需要 Android SDK platform android-34'))
    else:
        has_bt, has_pl, desc = _sdk_parts(sdk)
        r.items.append(Item('sdk', 'Android SDK', True, f'{sdk}'))
        r.items.append(Item(
            'build_tools', 'build-tools', has_bt, desc if has_bt else '',
            'sdkmanager "build-tools;34.0.0"'))
        r.items.append(Item(
            'platform', 'android.jar（platform 34）', has_pl,
            '' if has_pl else '',
            'sdkmanager "platforms;android-34"'))

    adb = adb_path()
    r.items.append(Item(
        'adb', 'adb（装到手机用）', bool(adb), str(adb) if adb else '未找到',
        'sdkmanager "platform-tools"——没有也能编译，只是不能自动安装到手机'))
    return r


# ---------------- 安装 ----------------

def _download(url: str, dest: Path, progress=None) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0:
        if progress:
            progress(f'已存在，跳过下载：{dest.name}', 1.0)
        return dest
    tmp = dest.with_suffix(dest.suffix + '.part')
    req = urllib.request.Request(url, headers={'User-Agent': 'mobph-doctor'})
    with urllib.request.urlopen(req, timeout=60) as resp:      # noqa: S310
        total = int(resp.headers.get('Content-Length') or 0)
        done = 0
        with open(tmp, 'wb') as f:
            while True:
                chunk = resp.read(1024 * 256)
                if not chunk:
                    break
                f.write(chunk)
                done += len(chunk)
                if progress and total:
                    progress(f'下载 {dest.name}', done / total)
    tmp.replace(dest)
    return dest


def _extract_zip(zip_path: Path, target: Path) -> Path:
    target.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(target)
    return target


def _jdk_bin(home: Path) -> Path | None:
    exe = 'javac.exe' if _OS == 'windows' else 'javac'
    for cand in [home / 'bin' / exe, *home.glob(f'*/bin/{exe}'),
                 *home.glob(f'*/*/bin/{exe}')]:
        if cand.exists():
            return cand
    return None


def install_jdk(progress=None) -> Path:
    """下载并解压 Temurin JDK 到 ~/.mobph/jdk，返回 JAVA_HOME。"""
    if progress:
        progress('准备下载 JDK 17（约 190MB）…', 0.0)
    zip_path = _download(JDK_URL, DOWNLOADS / f'jdk{REQUIRED_JAVA}.zip', progress)
    if progress:
        progress('解压 JDK…', 0.9)
    _extract_zip(zip_path, JDK_DIR)
    javac = _jdk_bin(JDK_DIR)
    if not javac:
        raise RuntimeError(f'JDK 解压后找不到 javac：{JDK_DIR}')
    home = javac.parent.parent
    write_config(JAVA_HOME=home)
    os.environ['JAVA_HOME'] = str(home)
    if progress:
        progress(f'JDK 就绪：{home}', 1.0)
    return home


def _sdkmanager(sdk: Path) -> Path | None:
    name = 'sdkmanager.bat' if _OS == 'windows' else 'sdkmanager'
    for cand in (sdk / 'cmdline-tools' / 'latest' / 'bin' / name,
                 *sdk.glob(f'cmdline-tools/*/bin/{name}')):
        if cand.exists():
            return cand
    return None


def install_sdk(progress=None) -> Path:
    """下载 Android cmdline-tools 并用 sdkmanager 装 build-tools / platform / adb。"""
    if progress:
        progress('准备下载 Android 命令行工具（约 130MB）…', 0.0)
    zip_path = _download(CMDLINE_URL, DOWNLOADS / 'cmdline-tools.zip', progress)
    if progress:
        progress('解压命令行工具…', 0.8)
    tmp = SDK_DIR / 'cmdline-tools'
    _extract_zip(zip_path, SDK_DIR)
    # 官方 zip 里是 cmdline-tools/...，sdkmanager 要求 cmdline-tools/latest/...
    inner = tmp if (tmp / 'bin').is_dir() else next(
        (d for d in tmp.iterdir() if (d / 'bin').is_dir()), None)
    latest = SDK_DIR / 'cmdline-tools' / 'latest'
    if inner and inner != latest:
        if latest.exists():
            shutil.rmtree(latest, ignore_errors=True)
        inner.rename(latest)

    sm = _sdkmanager(SDK_DIR)
    if sm is None:
        raise RuntimeError('解压后找不到 sdkmanager')
    if progress:
        progress('安装 SDK 组件（platform-tools / platform 34 / build-tools 34）…', 0.85)
    env = dict(os.environ)
    jdk_home = find_jdk()[0] or read_config().get('JAVA_HOME')
    if jdk_home:
        env['JAVA_HOME'] = str(jdk_home)
    cmd = [str(sm), f'--sdk_root={SDK_DIR}', *SDK_PACKAGES]
    proc = subprocess.run(cmd, input='y\n' * 50, capture_output=True, text=True,
                          env=env, timeout=3600)
    if proc.returncode != 0:
        raise RuntimeError(
            'sdkmanager 失败：\n' + ((proc.stdout or '') + (proc.stderr or ''))[-1500:])
    write_config(ANDROID_HOME=SDK_DIR)
    os.environ['ANDROID_HOME'] = str(SDK_DIR)
    if progress:
        progress(f'Android SDK 就绪：{SDK_DIR}', 1.0)
    return SDK_DIR


def install(progress=None, which=('jdk', 'sdk')) -> EnvReport:
    """按需安装缺失的部分，返回安装后的检查报告。"""
    if 'jdk' in which and not find_jdk()[0]:
        install_jdk(progress)
    if 'sdk' in which:
        has_bt, has_pl, _ = _sdk_parts(SDK_DIR) if SDK_DIR.exists() else (False, False, '')
        if not (has_bt and has_pl):
            install_sdk(progress)
    return check()
