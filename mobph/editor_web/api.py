"""HTML 编辑器（WebView2）的 Python 后端。

这个模块不直接依赖 pywebview：API 方法由 pywebview 的 JS bridge 调用，
也可以在没有窗口的情况下单独测试。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import traceback
import uuid
import webbrowser
from pathlib import Path

from .. import __version__, envsetup
from ..complete import complete_at
from ..compiler.lexer.token import KEYWORDS, WIDGET_TOKENS, PLATFORMS
from ..compiler.parser.expr import KEYWORDS as EXPR_KEYWORDS
from ..compiler.sema import checker as _checker
from ..compiler.sema.rules import WIDGET_PROPS, PROP_TYPES, ALLOWED_EVENTS
from ..editor import plugin as plugin_mod

APP_TITLE = 'Mobph 编辑器'
SETTINGS_PATH = Path.home() / '.mobph' / 'editor-ui.json'
HELPER_PATH = Path(__file__).with_name('dialog_helper.py')
EXAMPLES_DIR = Path(__file__).resolve().parents[1] / 'examples'
PROJECT_ROOT = Path(__file__).resolve().parents[2]

DEFAULT_SETTINGS = {
    'theme': '',
    'language': '',
    'fontSize': 14,
    'sidebarWidth': 260,
    'panelHeight': 220,
    'panelOpen': False,
    'wordWrap': False,
}

_UI_SETTING_KEYS = set(DEFAULT_SETTINGS)


def _console_python() -> str:
    """编辑器可能由 pythonw.exe 启动；子进程用 python.exe 才能可靠地收集输出。"""
    exe = Path(sys.executable)
    if exe.name.lower() == 'pythonw.exe':
        cand = exe.with_name('python.exe')
        if cand.exists():
            return str(cand)
    return str(exe)


def _creation_flags() -> int:
    if os.name == 'nt':
        return subprocess.CREATE_NO_WINDOW
    return 0


def _child_env() -> dict[str, str]:
    env = os.environ.copy()
    env['PYTHONUTF8'] = '1'
    env['PYTHONIOENCODING'] = 'utf-8'
    # 允许直接运行源码目录（不需要先 pip install）
    old = env.get('PYTHONPATH', '')
    root = str(PROJECT_ROOT)
    env['PYTHONPATH'] = root + (os.pathsep + old if old else '')
    return env


def _load_settings() -> dict:
    data = dict(DEFAULT_SETTINGS)
    try:
        raw = json.loads(SETTINGS_PATH.read_text(encoding='utf-8'))
        if isinstance(raw, dict):
            data.update({k: v for k, v in raw.items() if k in _UI_SETTING_KEYS})
    except (OSError, ValueError):
        pass
    data['recentFiles'] = []
    data['recentProjects'] = []
    try:
        raw = json.loads(SETTINGS_PATH.read_text(encoding='utf-8'))
        if isinstance(raw, dict):
            data['recentFiles'] = [str(x) for x in raw.get('recentFiles', [])][:20]
            data['recentProjects'] = [str(x) for x in raw.get('recentProjects', [])][:12]
    except (OSError, ValueError):
        pass
    return data


def _save_settings_file(data: dict) -> None:
    try:
        SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
        SETTINGS_PATH.write_text(
            json.dumps(data, indent=2, ensure_ascii=False) + '\n',
            encoding='utf-8')
    except OSError:
        pass


class Job:
    def __init__(self, kind: str, title: str):
        self.id = uuid.uuid4().hex
        self.kind = kind
        self.title = title
        self.status = 'running'
        self.exit_code: int | None = None
        self.lines: list[str] = []
        self.error = ''
        self.result: dict = {}
        self.proc: subprocess.Popen | None = None
        self.started_at = time.time()
        self.finished_at: float | None = None

    def snapshot(self) -> dict:
        return {
            'id': self.id,
            'kind': self.kind,
            'title': self.title,
            'status': self.status,
            'exitCode': self.exit_code,
            'lines': list(self.lines),
            'error': self.error,
            'result': dict(self.result),
            'startedAt': self.started_at,
            'finishedAt': self.finished_at,
        }


class _TextProxy:
    """给旧版 Python 插件的最小 Tk 文本控件兼容层。

    只实现插件常用的 ``get / insert / delete / index / mark_set`` 等操作。
    """

    def __init__(self, text: str, cursor: int = 0,
                 sel_start: int = -1, sel_end: int = -1):
        self._text = text
        self.cursor = max(0, min(cursor, len(text)))
        self.sel_start = sel_start
        self.sel_end = sel_end

    def _index_to_offset(self, index: str) -> int:
        if index == 'insert':
            return self.cursor
        if index == 'end':
            return len(self._text)
        if index == 'end-1c':
            return max(0, len(self._text) - 1)
        if index == '1.0':
            return 0
        if index == 'sel.first' and self.sel_start >= 0:
            return max(0, min(self.sel_start, len(self._text)))
        if index == 'sel.last' and self.sel_end >= 0:
            return max(0, min(self.sel_end, len(self._text)))
        m = re.match(r'^(\d+)\.(\d+)$', index)
        if m:
            line, col = int(m.group(1)), int(m.group(2))
            parts = self._text.split('\n')
            line = max(1, min(line, len(parts)))
            off = sum(len(p) + 1 for p in parts[:line - 1]) + max(0, col)
            return max(0, min(off, len(self._text)))
        m = re.match(r'^(\d+)\.(\d+)([+-]\d+)c$', index)
        if m:
            base = self._index_to_offset(f'{m.group(1)}.{m.group(2)}')
            return max(0, min(base + int(m.group(3)), len(self._text)))
        raise ValueError(f'不支持的 Tk 索引：{index}')

    def _offset_to_index(self, off: int) -> str:
        off = max(0, min(off, len(self._text)))
        line = self._text.count('\n', 0, off) + 1
        last = self._text.rfind('\n', 0, off)
        return f'{line}.{off - (last + 1)}'

    def get(self, start: str, end: str | None = None) -> str:
        if end is None:
            end = 'insert'
        if start in ('1.0', '1.0+0c') and end in ('end-1c', 'end'):
            return self._text if end == 'end-1c' else self._text + '\n'
        if start == 'insert' and end == 'end-1c':
            return self._text[self.cursor:]
        a = self._index_to_offset(start)
        b = self._index_to_offset(end)
        return self._text[a:b]

    def insert(self, index: str, text: str) -> None:
        if index == 'insert':
            off = self.cursor
            self._text = self._text[:off] + text + self._text[off:]
            self.cursor = off + len(text)
            return
        if index == 'end':
            self._text += text
            return
        off = self._index_to_offset(index)
        self._text = self._text[:off] + text + self._text[off:]
        if off <= self.cursor:
            self.cursor += len(text)

    def delete(self, start: str, end: str | None = None) -> None:
        if end is None:
            end = start
        a = self._index_to_offset(start)
        b = self._index_to_offset(end)
        if b < a:
            a, b = b, a
        self._text = self._text[:a] + self._text[b:]
        if self.cursor > b:
            self.cursor -= (b - a)
        elif self.cursor > a:
            self.cursor = a

    def index(self, index: str) -> str:
        return self._offset_to_index(self._index_to_offset(index))

    def mark_set(self, mark: str, index: str) -> None:
        if mark == 'insert':
            self.cursor = self._index_to_offset(index)

    # 插件偶尔会调用的无副作用 Tk 方法
    def see(self, *_a, **_k):
        pass

    def focus_set(self, *_a, **_k):
        pass

    def tag_add(self, *_a, **_k):
        pass

    def tag_remove(self, *_a, **_k):
        pass

    def tag_configure(self, *_a, **_k):
        pass

    def configure(self, *_a, **_k):
        pass

    def edit_modified(self, *_a, **_k):
        pass

    def yview(self, *_a, **_k):
        pass

    def xview(self, *_a, **_k):
        pass


class _EditorProxy:
    def __init__(self, text: str, path: Path, cursor: int = 0,
                 sel_start: int = -1, sel_end: int = -1):
        self.text = _TextProxy(text, cursor, sel_start, sel_end)
        self.path = path
        self.dirty = False
        self.logs: list[str] = []

    def log(self, message: str):
        self.logs.append(str(message))

    def apply_highlight(self):
        pass

    def event_generate(self, *_a, **_k):
        pass

    def reindent(self):
        pass


class EditorApi:
    """所有暴露给 Web UI 的 JS API 方法。"""

    def __init__(self, initial_path=None, install_if_missing: bool = True):
        self._window = None
        self._root_dir: Path | None = None
        self._initial_path = (Path(initial_path).expanduser().resolve()
                              if initial_path else None)
        self._allow_install = install_if_missing
        self._settings = _load_settings()
        self._settings_lock = threading.RLock()
        self._jobs: dict[str, Job] = {}
        self._job_lock = threading.RLock()
        self._plugins = plugin_mod.PluginAPI()
        self._plugin_infos: list = []
        self._plugin_error = ''

    # ------------------------------------------------------------------ setup
    def attach_window(self, window):
        self._window = window

    def _remember(self, key: str, value: str | Path, limit: int = 12):
        value = str(Path(value).expanduser().resolve())
        with self._settings_lock:
            items = [x for x in self._settings.get(key, []) if x != value]
            items.insert(0, value)
            self._settings[key] = items[:limit]
            _save_settings_file(self._settings)

    def _remember_file(self, path: Path):
        self._remember('recentFiles', path, 20)

    def _remember_project(self, path: Path):
        self._remember('recentProjects', path, 12)

    def _refresh_plugins(self):
        self._plugin_error = ''
        try:
            self._plugins, self._plugin_infos = plugin_mod.load_plugins(
                self._root_dir)
        except Exception:                           # noqa: BLE001
            self._plugins = plugin_mod.PluginAPI()
            self._plugin_infos = []
            self._plugin_error = traceback.format_exc(limit=3)

    # ------------------------------------------------------------- language
    def _language_data(self) -> dict:
        widgets = sorted(w for w, tok in KEYWORDS.items() if tok in WIDGET_TOKENS)
        keywords = sorted(
            (set(KEYWORDS) - set(widgets))
            | set(EXPR_KEYWORDS) | set(PLATFORMS) | {'null'})
        events = sorted(set(ALLOWED_EVENTS) | {'refresh', 'tick'})
        props = sorted(
            set(PROP_TYPES)
            | {p for values in WIDGET_PROPS.values() for p in values}
            | {'bind', 'align', 'scale', 'go'})
        builtins = sorted(_checker.BUILTIN_FUNCS)
        types = sorted({'int', 'float', 'string', 'bool', 'list', 'map', 'any'})
        extra = sorted(self._plugins.extra_keywords)
        return {
            'widgets': widgets,
            'keywords': keywords,
            'events': events,
            'props': props,
            'builtins': builtins,
            'types': types,
            'platforms': sorted(PLATFORMS),
            'extraKeywords': extra,
        }

    def _plugin_payload(self) -> dict:
        return {
            'plugins': [
                {'name': i.name, 'path': str(i.path), 'ok': i.ok, 'error': i.error}
                for i in self._plugin_infos
            ],
            'error': self._plugin_error,
            'commands': [
                {'name': name, 'shortcut': shortcut or ''}
                for name, _cb, shortcut in self._plugins.commands
            ],
            'snippets': dict(self._plugins.snippets),
            'completions': list(self._plugins.completions),
            'keywords': sorted(self._plugins.extra_keywords),
        }

    # ------------------------------------------------------------- bootstrap
    def get_bootstrap(self) -> dict:
        initial = self._initial_path
        initial_is_dir = False
        if initial is not None:
            if initial.is_dir():
                initial_is_dir = True
                self._root_dir = initial
                self._remember_project(initial)
            elif initial.exists():
                self._root_dir = initial.parent
            else:
                self._root_dir = initial.parent
        self._refresh_plugins()

        recent_files = [p for p in self._settings.get('recentFiles', [])
                        if Path(p).is_file()]
        recent_projects = [p for p in self._settings.get('recentProjects', [])
                           if Path(p).is_dir()]
        examples = []
        if EXAMPLES_DIR.is_dir():
            examples = [{'name': p.name, 'path': str(p)}
                        for p in sorted(EXAMPLES_DIR.glob('*.mob'))]
        return {
            'version': __version__,
            'initialPath': str(initial) if initial else '',
            'initialExists': bool(initial and initial.exists()),
            'initialIsDir': initial_is_dir,
            'projectRoot': str(self._root_dir) if self._root_dir else '',
            'settings': self._settings,
            'allowInstall': self._allow_install,
            'language': self._language_data(),
            'plugins': self._plugin_payload(),
            'recentFiles': recent_files,
            'recentProjects': recent_projects,
            'examples': examples,
        }

    def save_settings(self, values: dict, _=None):
        if not isinstance(values, dict):
            return {'ok': False, 'error': 'invalid settings'}
        with self._settings_lock:
            for key, value in values.items():
                if key in _UI_SETTING_KEYS:
                    self._settings[key] = value
            _save_settings_file(self._settings)
        return {'ok': True}

    # ------------------------------------------------------------------ fs
    def list_dir(self, path: str) -> dict:
        try:
            p = Path(path).expanduser().resolve()
            if not p.is_dir():
                return {'ok': False, 'error': '不是文件夹'}
            entries = []
            skip = {'.git', '.mobph-build', '__pycache__', 'node_modules',
                    '.venv', 'venv'}
            for entry in p.iterdir():
                name = entry.name
                if name in skip or name.startswith('.'):
                    continue
                try:
                    is_dir = entry.is_dir()
                except OSError:
                    continue
                entries.append({
                    'name': name,
                    'path': str(entry),
                    'isDir': is_dir,
                })
            entries.sort(key=lambda e: (not e['isDir'], e['name'].lower()))
            return {'ok': True, 'path': str(p), 'entries': entries}
        except OSError as e:
            return {'ok': False, 'error': str(e)}

    def read_file(self, path: str) -> dict:
        try:
            p = Path(path).expanduser().resolve()
            if not p.is_file():
                return {'ok': False, 'error': '文件不存在'}
            data = p.read_bytes()
            if b'\x00' in data[:4096]:
                return {'ok': False, 'error': '看起来是二进制文件'}
            text = None
            encoding = 'utf-8'
            for enc in ('utf-8-sig', 'utf-8', 'gb18030', 'latin-1'):
                try:
                    text = data.decode(enc)
                    encoding = enc
                    break
                except UnicodeDecodeError:
                    continue
            if text is None:
                return {'ok': False, 'error': '无法识别文件编码'}
            self._remember_file(p)
            return {
                'ok': True, 'path': str(p), 'content': text,
                'encoding': encoding, 'size': len(data),
            }
        except OSError as e:
            return {'ok': False, 'error': str(e)}

    def write_file(self, path: str, content: str) -> dict:
        try:
            p = Path(path).expanduser().resolve()
            p.parent.mkdir(parents=True, exist_ok=True)
            with p.open('w', encoding='utf-8', newline='\n') as fh:
                fh.write(content)
            self._remember_file(p)
            hook_errors = []
            for hook in list(self._plugins.save_hooks):
                try:
                    hook(p, content)
                except Exception:                   # noqa: BLE001
                    hook_errors.append(traceback.format_exc(limit=2))
            return {'ok': True, 'path': str(p), 'hookErrors': hook_errors}
        except OSError as e:
            return {'ok': False, 'error': str(e)}

    def create_file(self, parent: str, name: str) -> dict:
        try:
            parent_p = Path(parent).expanduser().resolve()
            if not name or Path(name).name != name or name in ('.', '..'):
                return {'ok': False, 'error': '文件名无效'}
            p = (parent_p / name).resolve()
            if p.exists():
                return {'ok': False, 'error': '文件已经存在'}
            parent_p.mkdir(parents=True, exist_ok=True)
            p.write_text('', encoding='utf-8')
            return {'ok': True, 'path': str(p)}
        except OSError as e:
            return {'ok': False, 'error': str(e)}

    def create_folder(self, parent: str, name: str) -> dict:
        try:
            parent_p = Path(parent).expanduser().resolve()
            if not name or Path(name).name != name or name in ('.', '..'):
                return {'ok': False, 'error': '文件夹名无效'}
            p = (parent_p / name).resolve()
            if p.exists():
                return {'ok': False, 'error': '文件夹已经存在'}
            p.mkdir(parents=True)
            return {'ok': True, 'path': str(p)}
        except OSError as e:
            return {'ok': False, 'error': str(e)}

    def rename_path(self, old: str, new_name: str) -> dict:
        try:
            src = Path(old).expanduser().resolve()
            if not src.exists():
                return {'ok': False, 'error': '文件不存在'}
            if not new_name or Path(new_name).name != new_name or new_name in ('.', '..'):
                return {'ok': False, 'error': '名称无效'}
            dst = (src.parent / new_name).resolve()
            if dst.exists():
                return {'ok': False, 'error': '目标已经存在'}
            src.rename(dst)
            return {'ok': True, 'path': str(dst)}
        except OSError as e:
            return {'ok': False, 'error': str(e)}

    def delete_path(self, path: str) -> dict:
        try:
            p = Path(path).expanduser().resolve()
            if not p.exists():
                return {'ok': False, 'error': '文件不存在'}
            if self._root_dir and p == self._root_dir.resolve():
                return {'ok': False, 'error': '不能删除项目根目录'}
            if p == Path.home().resolve():
                return {'ok': False, 'error': '不能删除用户目录'}
            if p.is_dir():
                shutil.rmtree(p)
            else:
                p.unlink()
            return {'ok': True}
        except OSError as e:
            return {'ok': False, 'error': str(e)}

    def set_project(self, path: str | None) -> dict:
        if not path:
            self._root_dir = None
            self._refresh_plugins()
            return {'ok': True, 'projectRoot': '', 'language': self._language_data(),
                    'plugins': self._plugin_payload()}
        p = Path(path).expanduser().resolve()
        if not p.is_dir():
            return {'ok': False, 'error': '不是文件夹'}
        self._root_dir = p
        self._remember_project(p)
        self._refresh_plugins()
        return {'ok': True, 'projectRoot': str(p), 'language': self._language_data(),
                'plugins': self._plugin_payload()}

    def get_plugins(self) -> dict:
        return {'ok': True, 'language': self._language_data(),
                'plugins': self._plugin_payload()}

    def reload_plugins(self) -> dict:
        self._refresh_plugins()
        return {'ok': True, 'language': self._language_data(),
                'plugins': self._plugin_payload()}

    def get_examples(self) -> list:
        if not EXAMPLES_DIR.is_dir():
            return []
        return [{'name': p.name, 'path': str(p)}
                for p in sorted(EXAMPLES_DIR.glob('*.mob'))]

    # ------------------------------------------------------------- dialogs
    def _dialog(self, spec: dict) -> dict:
        args = json.dumps(spec, ensure_ascii=True)
        try:
            proc = subprocess.run(
                [_console_python(), str(HELPER_PATH), args],
                capture_output=True, text=True, encoding='utf-8',
                errors='replace', env=_child_env(),
                creationflags=_creation_flags(), timeout=900)
        except (OSError, subprocess.SubprocessError) as e:
            return {'ok': False, 'error': str(e)}
        marker = '@@MOBPH_DIALOG@@'
        found = None
        for line in (proc.stdout or '').splitlines():
            if line.startswith(marker):
                try:
                    found = json.loads(line[len(marker):])
                except ValueError:
                    pass
        if found is None:
            detail = ((proc.stderr or '') + '\n' + (proc.stdout or '')).strip()
            return {'ok': False, 'error': detail[-800:] or '对话框启动失败'}
        return {'ok': True, 'path': found.get('path') or None}

    def open_file_dialog(self, initial_dir: str = '', lang: str = 'zh') -> dict:
        title = '打开 Mobph 文件' if (lang or 'zh').startswith('zh') else 'Open Mobph file'
        types = (
            [['Mobph 文件 (*.mob)', '*.mob'], ['所有文件 (*.*)', '*.*']]
            if (lang or 'zh').startswith('zh')
            else [['Mobph files (*.mob)', '*.mob'], ['All files (*.*)', '*.*']]
        )
        return self._dialog({
            'kind': 'open', 'title': title,
            'initialDir': initial_dir, 'fileTypes': types,
        })

    def open_folder_dialog(self, initial_dir: str = '', lang: str = 'zh') -> dict:
        title = '打开文件夹' if (lang or 'zh').startswith('zh') else 'Open folder'
        return self._dialog({
            'kind': 'folder', 'title': title, 'initialDir': initial_dir,
        })

    def save_file_dialog(self, initial_file: str = '', initial_dir: str = '',
                         lang: str = 'zh') -> dict:
        title = '另存为' if (lang or 'zh').startswith('zh') else 'Save as'
        types = (
            [['Mobph 文件 (*.mob)', '*.mob'], ['所有文件 (*.*)', '*.*']]
            if (lang or 'zh').startswith('zh')
            else [['Mobph files (*.mob)', '*.mob'], ['All files (*.*)', '*.*']]
        )
        return self._dialog({
            'kind': 'save', 'title': title,
            'initialDir': initial_dir, 'initialFile': initial_file,
            'fileTypes': types,
        })

    # --------------------------------------------------------------- jobs
    def _start_job(self, kind: str, title: str, args: list[str],
                   cwd: Path | None = None,
                   result: dict | None = None) -> str:
        job = Job(kind, title)
        with self._job_lock:
            self._jobs[job.id] = job

        def worker():
            try:
                proc = subprocess.Popen(
                    args,
                    cwd=str(cwd) if cwd else None,
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    stdin=subprocess.DEVNULL, text=True, encoding='utf-8',
                    errors='replace', env=_child_env(),
                    creationflags=_creation_flags())
                with self._job_lock:
                    job.proc = proc
                for line in proc.stdout:
                    with self._job_lock:
                        job.lines.append(line.rstrip('\n'))
                code = proc.wait()
                with self._job_lock:
                    job.exit_code = code
                    if result:
                        job.result = dict(result)
                    job.status = 'done'
                    job.finished_at = time.time()
            except Exception as e:                 # noqa: BLE001
                with self._job_lock:
                    job.error = str(e)
                    job.lines.append('启动失败：' + str(e))
                    job.exit_code = -1
                    job.status = 'done'
                    job.finished_at = time.time()

        threading.Thread(target=worker, daemon=True,
                         name=f'mobph-job-{kind}').start()
        return job.id

    def start_check(self, path: str) -> dict:
        source = Path(path).expanduser().resolve()
        if not source.is_file():
            return {'ok': False, 'error': '文件不存在'}
        job_id = self._start_job(
            'check', '语法检查',
            [_console_python(), '-m', 'mobph', 'check', str(source)],
            cwd=source.parent)
        return {'ok': True, 'jobId': job_id}

    def start_build(self, path: str) -> dict:
        source = Path(path).expanduser().resolve()
        if not source.is_file():
            return {'ok': False, 'error': '文件不存在'}
        out_dir = source.parent / '.mobph-build'
        out_dir.mkdir(parents=True, exist_ok=True)
        apk = out_dir / (source.stem + '.apk')
        job_id = self._start_job(
            'build', '构建 APK',
            [_console_python(), '-m', 'mobph', 'build', 'app', str(source),
             '--workdir', str(out_dir), '-o', str(apk)],
            cwd=source.parent,
            result={'apk': str(apk)})
        return {'ok': True, 'jobId': job_id, 'apk': str(apk)}

    def start_install(self, apk_path: str) -> dict:
        apk = Path(apk_path).expanduser().resolve()
        if not apk.is_file():
            return {'ok': False, 'error': 'APK 不存在'}
        adb = envsetup.adb_path()
        if adb is None:
            return {'ok': False, 'error': '没有找到 adb'}
        job_id = self._start_job(
            'install', '安装到手机',
            [str(adb), 'install', '-r', str(apk)],
            cwd=apk.parent)
        return {'ok': True, 'jobId': job_id}

    def start_env_install(self) -> dict:
        job_id = self._start_job(
            'env', '安装编译环境',
            [_console_python(), '-m', 'mobph', 'doctor', '--install'],
            cwd=self._root_dir)
        return {'ok': True, 'jobId': job_id}

    def job_status(self, job_id: str) -> dict:
        with self._job_lock:
            job = self._jobs.get(job_id)
            if job is None:
                return {'ok': False, 'error': '任务不存在'}
            data = job.snapshot()
        data['ok'] = True
        return data

    def cancel_job(self, job_id: str) -> dict:
        with self._job_lock:
            job = self._jobs.get(job_id)
            if job is None:
                return {'ok': False, 'error': '任务不存在'}
            proc = job.proc
        if proc is not None:
            try:
                if os.name == 'nt':
                    subprocess.run(
                        ['taskkill', '/PID', str(proc.pid), '/T', '/F'],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        creationflags=_creation_flags(), timeout=10)
                else:
                    proc.terminate()
            except (OSError, subprocess.SubprocessError):
                try:
                    proc.terminate()
                except OSError:
                    pass
        return {'ok': True}

    # ------------------------------------------------------------- env
    def get_env(self) -> dict:
        report = envsetup.check()
        return {
            'ok': report.ok,
            'items': [
                {'key': i.key, 'label': i.label, 'ok': i.ok,
                 'detail': i.detail, 'fix': i.fix}
                for i in report.items
            ],
        }

    # ------------------------------------------------------------- complete
    def complete(self, text: str, line: int, col: int) -> list:
        try:
            lines = str(text).split('\n')
            items = complete_at(lines, int(line), int(col))
        except Exception:                           # noqa: BLE001
            items = []
        seen = {name for name, _kind in items}
        extra = [(w, 'builtin') for w in self._plugins.completions if w not in seen]
        return [[name, kind] for name, kind in (items + extra)]

    # ------------------------------------------------------------- mics
    def reveal_path(self, path: str) -> dict:
        try:
            p = Path(path).expanduser().resolve()
            if not p.exists():
                return {'ok': False, 'error': '路径不存在'}
            if os.name == 'nt':
                if p.is_dir():
                    os.startfile(str(p))            # type: ignore[attr-defined]
                else:
                    subprocess.Popen(['explorer', '/select,', str(p)])
            elif sys.platform == 'darwin':
                subprocess.Popen(['open', '-R', str(p)])
            else:
                subprocess.Popen(['xdg-open', str(p if p.is_dir() else p.parent)])
            return {'ok': True}
        except OSError as e:
            return {'ok': False, 'error': str(e)}

    def open_path(self, path: str) -> dict:
        try:
            p = Path(path).expanduser().resolve()
            if not p.exists():
                return {'ok': False, 'error': '路径不存在'}
            if os.name == 'nt':
                os.startfile(str(p))                # type: ignore[attr-defined]
            elif sys.platform == 'darwin':
                subprocess.Popen(['open', str(p)])
            else:
                subprocess.Popen(['xdg-open', str(p)])
            return {'ok': True}
        except OSError as e:
            return {'ok': False, 'error': str(e)}

    def open_url(self, url: str) -> dict:
        try:
            webbrowser.open(str(url))
            return {'ok': True}
        except Exception as e:                      # noqa: BLE001
            return {'ok': False, 'error': str(e)}

    def set_title(self, title: str) -> dict:
        if self._window is not None:
            try:
                if hasattr(self._window, 'set_title'):
                    self._window.set_title(str(title))
                else:
                    self._window.title = str(title)
            except Exception:                       # noqa: BLE001
                pass
        return {'ok': True}

    def quit(self) -> dict:
        if self._window is not None:
            try:
                self._window.destroy()
            except Exception:                       # noqa: BLE001
                pass
        return {'ok': True}

    # ------------------------------------------------------------- plugins
    def run_plugin_command(self, name: str, text: str, path: str,
                           cursor: int = 0, sel_start: int = -1,
                           sel_end: int = -1) -> dict:
        command = None
        for cmd_name, callback, _shortcut in self._plugins.commands:
            if cmd_name == name:
                command = callback
                break
        if command is None:
            return {'ok': False, 'error': '插件命令不存在'}

        editor = _EditorProxy(str(text), Path(path).expanduser().resolve(),
                              int(cursor), int(sel_start), int(sel_end))
        dialogs = []
        # 插件里常见的 tkinter 对话框（例如示例插件的“统计”）
        try:
            import tkinter.messagebox as mb
            originals = {
                'showinfo': mb.showinfo, 'showwarning': mb.showwarning,
                'showerror': mb.showerror, 'askyesno': mb.askyesno,
                'askokcancel': mb.askokcancel, 'askquestion': mb.askquestion,
            }

            def capture(kind):
                def _f(title, message, *args, **kwargs):
                    dialogs.append({'kind': kind, 'title': str(title),
                                    'message': str(message)})
                    if kind == 'askquestion':
                        return 'yes'
                    if kind in ('askyesno', 'askokcancel'):
                        return True
                    return 'ok'
                return _f

            for key in originals:
                setattr(mb, key, capture('askquestion' if key == 'askquestion'
                                         else 'askyesno' if key == 'askyesno'
                                         else 'askokcancel' if key == 'askokcancel'
                                         else key))
            try:
                command(editor)
                error = ''
            except Exception:                       # noqa: BLE001
                error = traceback.format_exc(limit=4)
            finally:
                for key, orig in originals.items():
                    setattr(mb, key, orig)
        except ImportError:
            try:
                command(editor)
                error = ''
            except Exception:                       # noqa: BLE001
                error = traceback.format_exc(limit=4)

        result = {
            'ok': not error, 'error': error,
            'text': editor.text._text,
            'cursor': editor.text.cursor,
            'logs': editor.logs,
            'dialogs': dialogs,
        }
        return result
