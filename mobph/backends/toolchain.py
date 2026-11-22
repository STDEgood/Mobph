"""探测 JDK / Android SDK 工具链。"""

import json
import os
import re
import shutil
import sys
from pathlib import Path
from dataclasses import dataclass

MOBPH_HOME = Path.home() / '.mobph'
CONFIG_PATH = MOBPH_HOME / 'config.json'


def _read_cfg() -> dict:
    """读取 mobph doctor / 编辑器写入的路径配置（读不到就返回空）。"""
    try:
        return json.loads(CONFIG_PATH.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


@dataclass
class Toolchain:
    javac: str
    d8: str
    aapt2: str
    zipalign: str
    apksigner: str
    android_jar: str
    keytool: str
    platform_api: int

    def describe(self) -> str:
        return '\n'.join([
            f'  javac:       {self.javac}',
            f'  d8:          {self.d8}',
            f'  aapt2:       {self.aapt2}',
            f'  zipalign:    {self.zipalign}',
            f'  apksigner:   {self.apksigner}',
            f'  android.jar: {self.android_jar}',
            f'  keytool:     {self.keytool}',
            f'  platform:    API {self.platform_api}',
        ])


def _find_sdk_root() -> Path | None:
    candidates = []
    for env in ('ANDROID_HOME', 'ANDROID_SDK_ROOT'):
        v = os.environ.get(env)
        if v:
            candidates.append(Path(v))
    # mobph doctor / 编辑器自动安装的 SDK
    cfg = _read_cfg()
    for key in ('ANDROID_HOME', 'sdk'):
        v = cfg.get(key)
        if v:
            candidates.append(Path(v))
    candidates.append(Path.home() / '.mobph' / 'sdk')
    candidates.append(Path.home() / 'AppData' / 'Local' / 'Android' / 'Sdk')
    for c in candidates:
        if c.exists():
            return c
    return None


def _platform_version_key(name: str) -> tuple | None:
    """
    把 platform 目录名解析为可比较的键。
    支持：
      android-34         → (1, 34, 0, name)
      android-37.0       → (1, 37, 0, name)
      android-Baklava    → (0, 0, 0, name)    非数字的排最后
    """
    if not name.startswith('android-'):
        return None
    rest = name[len('android-'):]
    m = re.match(r'^(\d+)(?:\.(\d+))?', rest)
    if m:
        major = int(m.group(1))
        minor = int(m.group(2)) if m.group(2) else 0
        return (1, major, minor, name)
    return (0, 0, 0, name)


def _latest_build_tools(sdk: Path) -> Path | None:
    bt = sdk / 'build-tools'
    if not bt.exists():
        return None
    versions = []
    for d in bt.iterdir():
        if d.is_dir():
            parts = d.name.split('.')
            key = tuple(int(x) if x.isdigit() else 0 for x in parts)
            versions.append((key, d))
    if not versions:
        return None
    versions.sort(key=lambda t: t[0], reverse=True)
    return versions[0][1]


def _latest_platform(sdk: Path) -> Path | None:
    pf = sdk / 'platforms'
    if not pf.exists():
        return None
    candidates = []
    for d in pf.iterdir():
        if not d.is_dir():
            continue
        key = _platform_version_key(d.name)
        if key is None:
            continue
        candidates.append((key, d))
    if not candidates:
        return None
    candidates.sort(key=lambda t: t[0], reverse=True)
    return candidates[0][1]


def _find_jdk() -> tuple[str, str]:
    java_home = os.environ.get('JAVA_HOME')
    cfg = _read_cfg()
    candidates: list[Path] = []
    if java_home:
        candidates.append(Path(java_home))
    # mobph doctor / 编辑器自动下载的 JDK（~/.mobph/jdk）
    for value in (cfg.get('JAVA_HOME'), cfg.get('jdk')):
        if value:
            candidates.append(Path(value))
    auto_jdk = MOBPH_HOME / 'jdk'
    if auto_jdk.exists():
        candidates.extend(sorted(auto_jdk.glob('*'), reverse=True))
        candidates.append(auto_jdk)

    for base in (
        Path('C:/Program Files/Java'),
        Path('C:/Program Files/Eclipse Adoptium'),
        Path('C:/Program Files/Microsoft'),
        Path('C:/Program Files/Amazon Corretto'),
        Path('C:/Program Files/BellSoft'),
    ):
        if base.exists():
            for d in base.iterdir():
                if d.is_dir() and (d / 'bin' / 'javac.exe').exists():
                    candidates.append(d)

    javac_path = shutil.which('javac')
    keytool_path = shutil.which('keytool')

    for c in candidates:
        jc = c / 'bin' / 'javac.exe'
        kt = c / 'bin' / 'keytool.exe'
        if jc.exists():
            javac_path = str(jc)
            if kt.exists():
                keytool_path = str(kt)
            break

    if not javac_path:
        raise RuntimeError(
            '找不到 javac。请安装 JDK 17 或更高版本，并确保 JDK/bin 在 PATH 里，'
            '或设置环境变量 JAVA_HOME。'
        )
    return javac_path, (keytool_path or '')


def detect_toolchain(sdk_path: str | None = None) -> Toolchain:
    javac, keytool = _find_jdk()

    sdk = Path(sdk_path) if sdk_path else _find_sdk_root()
    if not sdk or not sdk.exists():
        raise RuntimeError(
            '找不到 Android SDK。\n'
            '  请设置环境变量 ANDROID_HOME 指向 SDK 路径，'
            '或用 --sdk 指定。\n'
            '  常见路径: %LOCALAPPDATA%\\Android\\Sdk'
        )

    bt = _latest_build_tools(sdk)
    if not bt:
        raise RuntimeError(
            f'在 {sdk / "build-tools"} 下找不到任何 build-tools。\n'
            '  请在 Android Studio 的 SDK Manager → SDK Tools 里安装 '
            '"Android SDK Build-Tools"。'
        )

    def _which(name: str) -> str:
        for suffix in ('.bat', '.exe', ''):
            p = bt / (name + suffix)
            if p.exists():
                return str(p)
        raise RuntimeError(
            f'在 {bt} 找不到 {name}。\n'
            '  请确认 build-tools 版本完整（d8 / aapt2 / zipalign / apksigner）。'
        )

    platform = _latest_platform(sdk)
    if not platform:
        raise RuntimeError(
            f'在 {sdk / "platforms"} 下找不到任何 android-XX 平台。\n'
            '  请在 Android Studio 的 SDK Manager → SDK Platforms 里'
            '安装一个 Android 平台。'
        )

    android_jar = platform / 'android.jar'
    if not android_jar.exists():
        raise RuntimeError(
            f'找不到 {android_jar}\n'
            f'  {platform} 目录不完整，请在 SDK Manager 里重新安装该平台。'
        )

    # 从目录名解析 API 号: android-37.0 → 37
    m = re.match(r'^android-(\d+)', platform.name)
    platform_api = int(m.group(1)) if m else 34

    return Toolchain(
        javac=javac,
        d8=_which('d8'),
        aapt2=_which('aapt2'),
        zipalign=_which('zipalign'),
        apksigner=_which('apksigner'),
        android_jar=str(android_jar),
        keytool=keytool,
        platform_api=platform_api,
    )
