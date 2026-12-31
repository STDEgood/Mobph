"""独立的文件对话框辅助进程。

在 WebView2 的 JS API 线程里直接调用 WinForms 对话框并不可靠，
这里用当前 Python 的 Tkinter 开一个独立进程显示系统文件对话框，
把用户选择的路径以 JSON 打印回主进程。
"""

from __future__ import annotations

import json
import sys


def main() -> int:
    spec = json.loads(sys.argv[1]) if len(sys.argv) > 1 else {}
    kind = spec.get('kind', 'open')
    title = spec.get('title', 'Mobph')
    initial_dir = spec.get('initialDir') or ''
    initial_file = spec.get('initialFile') or ''
    file_types = spec.get('fileTypes') or []

    import tkinter as tk
    from tkinter import filedialog

    root = tk.Tk()
    root.withdraw()
    root.title(title)
    try:
        root.attributes('-topmost', True)
    except Exception:
        pass
    root.update()

    accepted = []
    for pair in file_types:
        if isinstance(pair, (list, tuple)) and len(pair) >= 2:
            accepted.append((str(pair[0]), str(pair[1])))
    filetypes = tuple(accepted) if accepted else ()

    result = ''
    try:
        if kind == 'folder':
            result = filedialog.askdirectory(
                parent=root, title=title, initialdir=initial_dir or None,
                mustexist=True)
        elif kind == 'save':
            result = filedialog.asksaveasfilename(
                parent=root, title=title, initialdir=initial_dir or None,
                initialfile=initial_file or None, defaultextension='.mob',
                filetypes=filetypes or (('All files (*.*)', '*.*'),))
        else:
            result = filedialog.askopenfilename(
                parent=root, title=title, initialdir=initial_dir or None,
                filetypes=filetypes or (('All files (*.*)', '*.*'),))
        path = str(result or '')
    except Exception as exc:                     # noqa: BLE001
        path = ''
        print(f'dialog helper error: {exc}', file=sys.stderr)
    finally:
        try:
            root.destroy()
        except Exception:
            pass
    print('@@MOBPH_DIALOG@@' + json.dumps({'path': path}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
