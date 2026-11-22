"""图标处理：调用 IconScaler.java 把一张图缩成 5 个 Android 密度。"""

import shutil
import subprocess
import sys
from pathlib import Path


def _find_java() -> str:
    p = shutil.which('java')
    if p:
        return p
    # 兜底：从 JAVA_HOME 找
    import os
    jh = os.environ.get('JAVA_HOME')
    if jh:
        p = Path(jh) / 'bin' / 'java.exe'
        if p.exists():
            return str(p)
    raise RuntimeError('找不到 java 命令，请确认 JDK 在 PATH 里')


def _scripter_path() -> Path:
    return Path(__file__).parent.parent / 'tools' / 'IconScaler.java'


def make_android_icons(input_png: str, res_dir: str) -> None:
    """把 input_png 缩放到 res_dir/mipmap-*/ic_launcher.png"""
    java = _find_java()
    scripter = _scripter_path()
    if not scripter.exists():
        raise RuntimeError(f'找不到 {scripter}（Mobph 安装不完整）')

    input_path = Path(input_png).resolve()
    if not input_path.exists():
        raise RuntimeError(f'图标文件不存在: {input_path}')

    res_path = Path(res_dir).resolve()
    res_path.mkdir(parents=True, exist_ok=True)

    proc = subprocess.run(
        [java, str(scripter), str(input_path), str(res_path)],
        capture_output=True, text=True,
        encoding='utf-8', errors='replace',
    )
    if proc.returncode != 0:
        if proc.stdout:
            print(proc.stdout, file=sys.stderr)
        if proc.stderr:
            print(proc.stderr, file=sys.stderr)
        raise RuntimeError(f'IconScaler 失败 (退出码 {proc.returncode})')

    # 打印缩放结果
    for line in proc.stdout.splitlines():
        if line.strip().startswith('mipmap-') or line.startswith('Source:'):
            print(f'    {line}')