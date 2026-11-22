"""编辑器插件系统。

插件是普通的 Python 文件，放在：

- `<项目>/.mobph/plugins/*.py`（跟随项目）
- `~/.mobph/plugins/*.py`（所有项目通用）

模块可以定义 `setup(api)`，也可以直接暴露 `COMMANDS` / `SNIPPETS` / `KEYWORDS`。
插件抛异常只会影响它自己，错误会进编辑器的问题面板。
"""

from __future__ import annotations

import importlib.util
import sys
import traceback
from dataclasses import dataclass, field
from pathlib import Path

from . import highlight

USER_PLUGIN_DIR = Path.home() / '.mobph' / 'plugins'
PROJECT_PLUGIN_DIR = '.mobph/plugins'


@dataclass
class PluginInfo:
    name: str
    path: Path
    ok: bool
    error: str = ''


@dataclass
class PluginAPI:
    """插件能用的全部接口。"""
    commands: list[tuple[str, object, str | None]] = field(default_factory=list)
    snippets: dict[str, str] = field(default_factory=dict)
    extra_keywords: set[str] = field(default_factory=set)
    completions: list[str] = field(default_factory=list)
    save_hooks: list = field(default_factory=list)

    # ---- 给插件调用的方法 ----
    def register_command(self, name: str, callback, shortcut: str | None = None):
        """在「工具」菜单加一条命令，可选绑定快捷键（如 'F6'、'Control-K'）。"""
        self.commands.append((name, callback, shortcut))

    def add_snippet(self, name: str, text: str):
        """加一段代码片段（右键菜单 / 补全里可用）。"""
        self.snippets[name] = text

    def add_keywords(self, words):
        """额外的关键字（会被高亮）。"""
        self.extra_keywords.update(words)

    def add_completions(self, words):
        """额外的补全候选。"""
        self.completions.extend(words)

    def on_save(self, callback):
        """保存文件后回调 `callback(path, text)`。"""
        self.save_hooks.append(callback)

    # ---- 编辑器内部用 ----
    def words_to_highlight(self) -> set[str]:
        return set(self.extra_keywords)


def plugin_dirs(project_dir: Path | None) -> list[Path]:
    dirs = []
    if project_dir is not None:
        dirs.append(Path(project_dir) / PROJECT_PLUGIN_DIR)
    dirs.append(USER_PLUGIN_DIR)
    return dirs


def load_plugins(project_dir: Path | None = None,
                 extra_dirs: list[Path] | None = None):
    """加载所有插件，返回 (api, 每个插件的结果)。"""
    api = PluginAPI()
    infos: list[PluginInfo] = []
    seen: set[str] = set()

    dirs = plugin_dirs(project_dir) + list(extra_dirs or [])
    for directory in dirs:
        if not directory.is_dir():
            continue
        for path in sorted(directory.glob('*.py')):
            if path.name.startswith('_'):
                continue
            name = path.stem
            if f'{directory}:{name}' in seen:
                continue
            seen.add(f'{directory}:{name}')
            try:
                _load_one(path, name, api)
                infos.append(PluginInfo(name=name, path=path, ok=True))
            except Exception:                       # noqa: BLE001 - 插件坏了不能拖垮编辑器
                infos.append(PluginInfo(
                    name=name, path=path, ok=False,
                    error=traceback.format_exc(limit=3)))
    return api, infos


def _load_one(path: Path, name: str, api: PluginAPI):
    spec = importlib.util.spec_from_file_location(f'mobph_plugin_{name}', path)
    if spec is None or spec.loader is None:
        raise ImportError(f'无法加载插件：{path}')
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)

    # 声明式写法
    for cmd_name, callback in getattr(module, 'COMMANDS', {}).items():
        api.register_command(cmd_name, callback)
    for key, value in getattr(module, 'SNIPPETS', {}).items():
        api.add_snippet(key, value)
    if getattr(module, 'KEYWORDS', None):
        api.add_keywords(module.KEYWORDS)

    setup = getattr(module, 'setup', None)
    if callable(setup):
        setup(api)


def highlight_words(api: PluginAPI) -> frozenset[str]:
    """插件新增的关键字 + 内置表，合并成一份高亮词表。"""
    return frozenset(set(highlight.KEYWORDS_SET) | api.words_to_highlight())
