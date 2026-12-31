"""Mobph Web 编辑器（pywebview / WebView2 界面）。

旧版 Tkinter 编辑器仍然保留在 :mod:`mobph.editor.app`，当 pywebview 或
WebView2 不可用时由 :mod:`mobph.editor` 自动回退。
"""

from __future__ import annotations

from pathlib import Path


def run_web_editor(path=None, install_if_missing: bool = True):
    """启动 HTML 编辑器，返回退出码；pywebview 不可用时返回 ``None``。"""
    try:
        import webview
    except ImportError:
        return None

    from .api import EditorApi

    api = EditorApi(path, install_if_missing=install_if_missing)
    web_dir = Path(__file__).resolve().parent / 'web'
    html_uri = (web_dir / 'index.html').as_uri()
    icon = web_dir / 'logo.ico'
    width, height, x, y = 1280, 800, None, None
    try:
        screen = webview.screens[0]
        sw, sh = int(screen.width), int(screen.height)
        if sw > 0 and sh > 0:
            width = max(900, min(1360, sw - 80))
            height = max(600, min(860, sh - 100))
            x = max(0, (sw - width) // 2)
            y = max(0, (sh - height) // 2)
    except Exception:                               # noqa: BLE001
        pass
    window = webview.create_window(
        'Mobph 编辑器',
        url=html_uri,
        js_api=api,
        width=width,
        height=height,
        x=x,
        y=y,
        min_size=(900, 600),
        resizable=True,
        background_color='#0d1117',
        text_select=True,
        confirm_close=False,
    )
    api.attach_window(window)
    webview.settings['SHOW_DEFAULT_MENUS'] = False
    webview.start(
        gui='edgechromium',
        private_mode=False,
        storage_path=str(Path.home() / '.mobph' / 'webview'),
        icon=str(icon) if icon.exists() else None,
    )
    return 0
