"""Mobph 桌面编辑器。

优先启动 WebView2 版本（:mod:`mobph.editor_web`）；如果 pywebview / WebView2
不可用，则回退到旧版 Tkinter 编辑器。设置环境变量 ``MOBPH_EDITOR_TK=1``
可以强制使用旧版编辑器。
"""

from __future__ import annotations

import os
import traceback


def run_tk_editor(path=None, install_if_missing: bool = True):
    from .app import run_editor

    return run_editor(path, install_if_missing)


def run_editor(path=None, install_if_missing: bool = True):
    if os.environ.get('MOBPH_EDITOR_TK') == '1':
        return run_tk_editor(path, install_if_missing)
    try:
        from ..editor_web import run_web_editor
    except Exception:                               # noqa: BLE001
        return run_tk_editor(path, install_if_missing)
    try:
        result = run_web_editor(path, install_if_missing)
    except Exception:                               # noqa: BLE001
        # WebView2 运行时缺失、窗口创建失败等：静默回退旧编辑器。
        traceback.print_exc()
        result = None
    if result is not None:
        return result
    return run_tk_editor(path, install_if_missing)


def __getattr__(name):
    if name == 'MobphEditor':
        from .app import MobphEditor

        return MobphEditor
    raise AttributeError(name)


__all__ = ['MobphEditor', 'run_editor']
