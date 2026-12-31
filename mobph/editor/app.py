"""Mobph 桌面编辑器（Tkinter，零第三方依赖）。

启动方式：

    mobph edit [文件.mob]

功能：语法高亮、行号、自动缩进、补全（复用 `mobph.complete`）、问题面板、
一键构建 APK / 安装到手机、插件、右键菜单、环境自动安装。
"""

from __future__ import annotations

import os
import queue
import re
import subprocess
import sys
import threading
import traceback
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, font as tkfont, messagebox, ttk

from .. import envsetup
from ..complete import complete_at
from . import highlight, plugin as plugin_mod

APP_TITLE = 'Mobph 编辑器'
DIAG_RE = re.compile(r'^(?P<file>.+?):(?P<line>\d+):(?P<col>\d+): '
                     r'(?P<sev>error|warning):\s*(?P<msg>.*)$')


def _console_python() -> str:
    """编辑器可能由 pythonw.exe 启动，子进程用 python.exe 才更可靠。"""
    exe = Path(sys.executable)
    if exe.name.lower() == 'pythonw.exe':
        cand = exe.with_name('python.exe')
        if cand.exists():
            return str(cand)
    return sys.executable


def _child_env() -> dict[str, str]:
    env = os.environ.copy()
    env['PYTHONUTF8'] = '1'
    env['PYTHONIOENCODING'] = 'utf-8'
    return env

COLORS = {
    'comment': '#6A737D',
    'string': '#C41A16',
    'tpl': '#B7791F',
    'number': '#1C00CF',
    'color': '#0F9D58',
    'keyword': '#A626A4',
    'widget': '#0059B3',
    'event': '#B31D28',
    'prop': '#6F42C1',
    'type': '#2E7D32',
    'op': '#3B3B3B',
}

LINE_BG = '#F2F7FF'
GUTTER_BG = '#F5F5F7'
GUTTER_FG = '#9AA0A6'


class MobphEditor:
    def __init__(self, root: tk.Tk, path: Path | None = None,
                 install_if_missing: bool = True):
        self.root = root
        self.root.title(APP_TITLE)
        self.root.geometry('1180x740')
        self.root.minsize(820, 560)

        self.path: Path | None = None
        self.dirty = False
        self.apk_path: Path | None = None
        self.last_check: list[tuple[str, int, int, str, str]] = []
        self.queue: queue.Queue = queue.Queue()
        self._busy = False
        self.plugins = plugin_mod.PluginAPI()
        self.plugin_infos: list[plugin_mod.PluginInfo] = []

        self._build_fonts()
        self._build_menu()
        self._build_toolbar()
        self._build_layout()
        self._bind_keys()
        self._init_tags()

        self.root.after(80, self._drain_queue)
        self.root.protocol('WM_DELETE_WINDOW', self.on_close)

        if path is not None:
            self.open_file(path)
        self.log('Mobph 编辑器已启动。Ctrl+Space 补全，F5 检查，F7 构建 APK，F8 安装到手机。')
        self.root.after(120, lambda: self._startup_env_check(install_if_missing))

    # ---------------- 外观 ----------------

    def _build_fonts(self):
        families = set(tkfont.families(self.root))
        mono = next((f for f in ('Cascadia Mono', 'Consolas', 'JetBrains Mono',
                                 'Courier New') if f in families), 'Courier New')
        ui = next((f for f in ('Microsoft YaHei UI', 'Microsoft YaHei',
                               'Segoe UI') if f in families), 'TkDefaultFont')
        self.font_editor = tkfont.Font(family=mono, size=11)
        self.font_gutter = tkfont.Font(family=mono, size=10)
        self.font_ui = tkfont.Font(family=ui, size=10)

    def _init_tags(self):
        t = self.text
        t.tag_configure('comment', foreground=COLORS['comment'])
        t.tag_configure('string', foreground=COLORS['string'])
        t.tag_configure('tpl', foreground=COLORS['tpl'], font=('', 0, 'bold'))
        t.tag_configure('number', foreground=COLORS['number'])
        t.tag_configure('color', foreground=COLORS['color'])
        t.tag_configure('keyword', foreground=COLORS['keyword'])
        t.tag_configure('widget', foreground=COLORS['widget'],
                        font=('', 0, 'bold'))
        t.tag_configure('event', foreground=COLORS['event'])
        t.tag_configure('prop', foreground=COLORS['prop'])
        t.tag_configure('type', foreground=COLORS['type'])
        t.tag_configure('op', foreground=COLORS['op'])
        t.tag_configure('current_line', background=LINE_BG)
        t.tag_configure('problem_line', background='#FFF1F0')
        t.tag_configure('plugin_kw', foreground='#8250DF')

    # ---------------- 菜单 ----------------

    def _build_menu(self):
        bar = tk.Menu(self.root)
        m_file = tk.Menu(bar, tearoff=0)
        m_file.add_command(label='新建', accelerator='Ctrl+N', command=self.new_file)
        m_file.add_command(label='打开…', accelerator='Ctrl+O', command=self.open_dialog)
        m_file.add_separator()
        m_file.add_command(label='保存', accelerator='Ctrl+S', command=self.save_file)
        m_file.add_command(label='另存为…', accelerator='Ctrl+Shift+S',
                           command=self.save_as)
        m_file.add_separator()
        m_file.add_command(label='打开示例…', command=self.open_example)
        m_file.add_command(label='最近的文件', command=self.show_recent)
        m_file.add_separator()
        m_file.add_command(label='退出', command=self.on_close)
        bar.add_cascade(label='文件', menu=m_file)

        m_edit = tk.Menu(bar, tearoff=0)
        m_edit.add_command(label='撤销', accelerator='Ctrl+Z',
                           command=lambda: self._event('<<Undo>>'))
        m_edit.add_command(label='重做', accelerator='Ctrl+Y',
                           command=lambda: self._event('<<Redo>>'))
        m_edit.add_separator()
        m_edit.add_command(label='剪切', accelerator='Ctrl+X',
                           command=lambda: self._event('<<Cut>>'))
        m_edit.add_command(label='复制', accelerator='Ctrl+C',
                           command=lambda: self._event('<<Copy>>'))
        m_edit.add_command(label='粘贴', accelerator='Ctrl+V',
                           command=lambda: self._event('<<Paste>>'))
        m_edit.add_separator()
        m_edit.add_command(label='自动补全', accelerator='Ctrl+Space',
                           command=self.show_completion)
        m_edit.add_command(label='切换行注释', accelerator='Ctrl+/',
                           command=self.toggle_comment)
        m_edit.add_command(label='重新缩进', accelerator='Ctrl+Alt+L',
                           command=self.reindent)
        m_edit.add_separator()
        m_edit.add_command(label='查找/替换…', accelerator='Ctrl+F',
                           command=self.find_dialog)
        bar.add_cascade(label='编辑', menu=m_edit)

        m_view = tk.Menu(bar, tearoff=0)
        m_view.add_command(label='放大字号', accelerator='Ctrl+=',
                           command=lambda: self.zoom(1))
        m_view.add_command(label='缩小字号', accelerator='Ctrl+-',
                           command=lambda: self.zoom(-1))
        m_view.add_separator()
        self.var_lines = tk.BooleanVar(value=True)
        m_view.add_checkbutton(label='显示行号', variable=self.var_lines,
                               command=self.update_gutter)
        bar.add_cascade(label='视图', menu=m_view)

        m_build = tk.Menu(bar, tearoff=0)
        m_build.add_command(label='语法检查', accelerator='F5',
                            command=self.run_check)
        m_build.add_command(label='构建 APK', accelerator='F7',
                            command=self.run_build)
        m_build.add_command(label='安装到手机', accelerator='F8',
                            command=self.run_install)
        m_build.add_separator()
        m_build.add_command(label='打开输出目录', command=self.open_output_dir)
        m_build.add_command(label='环境检查 / 自动安装…', command=self.show_env)
        bar.add_cascade(label='构建', menu=m_build)

        self.m_tools = tk.Menu(bar, tearoff=0)
        self.m_tools.add_command(label='重新加载插件', command=self.reload_plugins)
        self.m_tools.add_command(label='插件信息', command=self.show_plugins)
        bar.add_cascade(label='工具', menu=self.m_tools)

        m_help = tk.Menu(bar, tearoff=0)
        m_help.add_command(label='快捷键', command=self.show_shortcuts)
        m_help.add_command(label='关于 Mobph', command=self.show_about)
        bar.add_cascade(label='帮助', menu=m_help)
        self.root.config(menu=bar)

    def _build_toolbar(self):
        bar = ttk.Frame(self.root, padding=(6, 4))
        bar.pack(side='top', fill='x')
        for label, cmd in (('打开', self.open_dialog), ('保存', self.save_file),
                           ('检查', self.run_check), ('构建 APK', self.run_build),
                           ('安装', self.run_install), ('补全', self.show_completion),
                           ('环境', self.show_env)):
            ttk.Button(bar, text=label, command=cmd, width=9).pack(
                side='left', padx=2)
        self.lbl_status_toolbar = ttk.Label(bar, text='', font=self.font_ui)
        self.lbl_status_toolbar.pack(side='right', padx=8)

    def _build_layout(self):
        outer = ttk.PanedWindow(self.root, orient='horizontal')
        outer.pack(fill='both', expand=True)

        # 左侧：项目文件树
        left = ttk.Frame(outer, width=230)
        ttk.Label(left, text='项目文件', font=self.font_ui).pack(
            anchor='w', padx=8, pady=(6, 2))
        self.tree = ttk.Treeview(left, show='tree', selectmode='browse')
        self.tree.pack(fill='both', expand=True, padx=(6, 0), pady=4)
        self.tree.bind('<<TreeviewOpen>>', self._on_tree_open)
        self.tree.bind('<Double-1>', self._on_tree_activate)
        outer.add(left, weight=0)

        # 右侧：编辑器 + 底部面板
        right = ttk.PanedWindow(outer, orient='vertical')
        outer.add(right, weight=1)

        editor_wrap = ttk.Frame(right)
        self.gutter = tk.Text(editor_wrap, width=5, padx=6, pady=6,
                              takefocus=0, border=0, background=GUTTER_BG,
                              foreground=GUTTER_FG, font=self.font_gutter,
                              state='disabled', wrap='none')
        self.gutter.pack(side='left', fill='y')
        self.text = tk.Text(editor_wrap, undo=True, maxundo=-1, wrap='none',
                            font=self.font_editor, padx=8, pady=6,
                            border=0, background='#FFFFFF',
                            insertbackground='#111111',
                            selectbackground='#CFE3FF', tabs=('2c',))
        vsb = ttk.Scrollbar(editor_wrap, orient='vertical',
                            command=self._on_scroll)
        self.text.configure(yscrollcommand=lambda a, b: self._sync_scroll(a, b, vsb))
        self.text.pack(side='left', fill='both', expand=True)
        vsb.pack(side='right', fill='y')
        right.add(editor_wrap, weight=4)

        bottom = ttk.Notebook(right)
        prob = ttk.Frame(bottom)
        self.problems = ttk.Treeview(prob, columns=('loc', 'msg'),
                                     show='headings', height=6)
        self.problems.heading('loc', text='位置')
        self.problems.heading('msg', text='问题')
        self.problems.column('loc', width=150, anchor='w', stretch=False)
        self.problems.column('msg', width=700, anchor='w')
        self.problems.pack(fill='both', expand=True)
        self.problems.bind('<Double-1>', self._jump_to_problem)
        bottom.add(prob, text='问题')

        outf = ttk.Frame(bottom)
        self.output = tk.Text(outf, height=8, font=self.font_gutter, wrap='word',
                              state='disabled', border=0, background='#FBFBFB')
        self.output.pack(fill='both', expand=True)
        bottom.add(outf, text='输出')
        right.add(bottom, weight=1)
        self.notebook = bottom

        status = ttk.Frame(self.root, padding=(8, 3))
        status.pack(side='bottom', fill='x')
        self.lbl_file = ttk.Label(status, text='未打开文件', font=self.font_ui)
        self.lbl_file.pack(side='left')
        self.lbl_pos = ttk.Label(status, text='行 1，列 1', font=self.font_ui)
        self.lbl_pos.pack(side='right', padx=10)
        self.lbl_build = ttk.Label(status, text='', font=self.font_ui)
        self.lbl_build.pack(side='right', padx=10)

        self.text.bind('<KeyRelease>', self._on_key)
        self.text.bind('<ButtonRelease-1>', self._update_cursor)
        self.text.bind('<Button-3>', self._show_context_menu)
        self.text.bind('<<Modified>>', self._on_modified)

    def _bind_keys(self):
        r = self.root
        r.bind('<Control-n>', lambda e: self.new_file())
        r.bind('<Control-o>', lambda e: self.open_dialog())
        r.bind('<Control-s>', lambda e: self.save_file())
        r.bind('<Control-Shift-S>', lambda e: self.save_as())
        r.bind('<Control-f>', lambda e: self.find_dialog())
        r.bind('<Control-space>', lambda e: self.show_completion())
        r.bind('<Control-slash>', lambda e: self.toggle_comment())
        r.bind('<Control-Alt-l>', lambda e: self.reindent())
        r.bind('<Control-plus>', lambda e: self.zoom(1))
        r.bind('<Control-equal>', lambda e: self.zoom(1))
        r.bind('<Control-minus>', lambda e: self.zoom(-1))
        r.bind('<F5>', lambda e: self.run_check())
        r.bind('<F7>', lambda e: self.run_build())
        r.bind('<F8>', lambda e: self.run_install())
        r.bind('<Return>', self._on_return)
        r.bind('<Tab>', self._on_tab)
        r.bind('<Shift-Tab>', self._on_shift_tab)
        r.bind('<Escape>', lambda e: self._hide_completion())

    # ---------------- 事件 ----------------

    def _event(self, name):
        self.text.event_generate(name)

    def _on_scroll(self, *args):
        self.text.yview(*args)
        self.update_gutter()

    def _sync_scroll(self, a, b, vsb):
        vsb.set(a, b)
        self.update_gutter()

    def _on_modified(self, _evt=None):
        if self.text.edit_modified():
            if not getattr(self, '_loading', False):
                self.dirty = True
                self._refresh_title()
            self.text.edit_modified(False)

    def _on_key(self, evt=None):
        self._update_cursor()
        if evt is not None and evt.keysym in ('Up', 'Down', 'Prior', 'Next'):
            self.update_gutter()
        self.schedule_highlight()

    def _on_return(self, evt=None):
        line = self.text.get('insert linestart', 'insert')
        indent = highlight.compute_indent(line)
        self.text.insert('insert', '\n' + ' ' * indent)
        self.schedule_highlight()
        return 'break'

    def _on_tab(self, evt=None):
        self.text.insert('insert', '  ')
        return 'break'

    def _on_shift_tab(self, evt=None):
        start = self.text.index('insert linestart')
        line = self.text.get(start, 'insert')
        drop = min(2, len(line) - len(line.lstrip(' ')))
        if drop:
            self.text.delete(start, f'{start}+{drop}c')
        return 'break'

    def _update_cursor(self, _evt=None):
        pos = self.text.index('insert')
        line, col = pos.split('.')
        self.lbl_pos.config(text=f'行 {line}，列 {int(col) + 1}')
        self.text.tag_remove('current_line', '1.0', 'end')
        self.text.tag_add('current_line', f'{line}.0', f'{line}.end+1c')

    # ---------------- 高亮 ----------------

    def schedule_highlight(self):
        if getattr(self, '_hl_job', None):
            self.root.after_cancel(self._hl_job)
        self._hl_job = self.root.after(120, self.apply_highlight)

    def apply_highlight(self):
        self._hl_job = None
        text = self.text.get('1.0', 'end-1c')
        for tag in highlight.TAGS:
            self.text.tag_remove(tag, '1.0', 'end')
        self.text.tag_remove('plugin_kw', '1.0', 'end')
        try:
            pieces = highlight.spans(text)
            for a, b, tag in highlight.offsets_to_index(text, pieces):
                self.text.tag_add(tag, a, b)
            extra = self.plugins.words_to_highlight()
            if extra:
                for word in extra:
                    start = '1.0'
                    while True:
                        idx = self.text.search(r'\m' + re.escape(word) + r'\M',
                                               start, regexp=True, stopindex='end')
                        if not idx:
                            break
                        self.text.tag_add('plugin_kw', idx, f'{idx}+{len(word)}c')
                        start = f'{idx}+{len(word)}c'
        except Exception:                       # noqa: BLE001 - 高亮绝不能打断编辑
            self.log('高亮失败（已忽略）：' + traceback.format_exc(limit=1))
        self.update_gutter()

    def update_gutter(self):
        if not self.var_lines.get():
            self.gutter.config(state='normal')
            self.gutter.delete('1.0', 'end')
            self.gutter.config(state='disabled')
            return
        first = int(self.text.index('@0,0').split('.')[0])
        height = int(self.text.winfo_height() / max(1, self.font_editor.metrics('linespace'))) + 2
        lines = [str(n) for n in range(first, first + height)]
        self.gutter.config(state='normal')
        self.gutter.delete('1.0', 'end')
        self.gutter.insert('1.0', '\n'.join(lines))
        self.gutter.config(state='disabled')
        try:
            self.gutter.yview_moveto(self.text.yview()[0])
        except tk.TclError:
            pass

    # ---------------- 文件 ----------------

    def _refresh_title(self):
        name = self.path.name if self.path else '未命名.mob'
        mark = ' •' if self.dirty else ''
        self.root.title(f'{name}{mark} — {APP_TITLE}')
        self.lbl_file.config(text=str(self.path) if self.path else '未打开文件')

    def new_file(self):
        self._loading = True
        self.text.delete('1.0', 'end')
        self.text.insert('1.0', 'android app "我的应用"\n  title "我的应用"\n\n'
                               'page Home\n  column fill #F2F2F7 padding 16\n'
                               '    text "你好，Mobph" size 24 bold color #111\n')
        self.text.edit_reset()
        self.text.edit_modified(False)
        self._loading = False
        self.path = None
        self.dirty = False
        self._refresh_title()
        self.apply_highlight()
        self.populate_tree(self._project_dir())

    def open_dialog(self):
        initial = str(self._project_dir() or Path.cwd())
        p = filedialog.askopenfilename(
            title='打开 .mob 文件', initialdir=initial,
            filetypes=[('Mobph 源码', '*.mob'), ('所有文件', '*.*')])
        if p:
            self.open_file(Path(p))

    def open_example(self):
        examples = Path(__file__).resolve().parent.parent / 'examples'
        p = filedialog.askopenfilename(
            title='打开示例', initialdir=str(examples),
            filetypes=[('Mobph 源码', '*.mob')])
        if p:
            self.open_file(Path(p))

    def open_file(self, path: Path):
        path = Path(path)
        if not path.exists():
            messagebox.showerror(APP_TITLE, f'文件不存在：{path}')
            return
        if not self._confirm_discard():
            return
        try:
            text = path.read_text(encoding='utf-8-sig')
        except OSError as e:
            messagebox.showerror(APP_TITLE, f'打不开文件：{e}')
            return
        self._loading = True
        self.text.delete('1.0', 'end')
        self.text.insert('1.0', text)
        self.text.edit_reset()
        self.text.edit_modified(False)
        self._loading = False
        self.path = path
        self.dirty = False
        self._refresh_title()
        self.apply_highlight()
        self.populate_tree(path.parent)
        self.reload_plugins()
        self.log(f'已打开 {path}')

    def _confirm_discard(self) -> bool:
        if not self.dirty:
            return True
        ans = messagebox.askyesnocancel(
            APP_TITLE, '当前文件有未保存的修改，要先保存吗？')
        if ans is None:
            return False
        if ans:
            return self.save_file()
        return True

    def save_file(self) -> bool:
        if self.path is None:
            return self.save_as()
        try:
            self.path.write_text(self.text.get('1.0', 'end-1c'),
                                 encoding='utf-8')
        except OSError as e:
            messagebox.showerror(APP_TITLE, f'保存失败：{e}')
            return False
        self.dirty = False
        self._refresh_title()
        self.log(f'已保存 {self.path}')
        for hook in self.plugins.save_hooks:
            try:
                hook(self.path, self.text.get('1.0', 'end-1c'))
            except Exception:                   # noqa: BLE001
                self.log('插件保存钩子出错：' + traceback.format_exc(limit=1))
        return True

    def save_as(self) -> bool:
        initial = str(self.path or (self._project_dir() / 'main.mob'))
        p = filedialog.asksaveasfilename(
            title='另存为', initialdir=str(Path(initial).parent),
            initialfile=Path(initial).name, defaultextension='.mob',
            filetypes=[('Mobph 源码', '*.mob')])
        if not p:
            return False
        self.path = Path(p)
        return self.save_file()

    def _project_dir(self) -> Path | None:
        if self.path:
            return self.path.parent
        return None

    def show_recent(self):
        recent = envsetup.read_config().get('recent', [])
        if not recent:
            messagebox.showinfo(APP_TITLE, '还没有最近打开的文件。')
            return
        win = tk.Toplevel(self.root)
        win.title('最近的文件')
        lb = tk.Listbox(win, width=80, height=min(12, len(recent)),
                        font=self.font_ui)
        for p in recent:
            lb.insert('end', p)
        lb.pack(fill='both', expand=True, padx=8, pady=8)

        def choose(_e=None):
            sel = lb.curselection()
            if sel:
                win.destroy()
                self.open_file(Path(recent[sel[0]]))
        lb.bind('<Double-1>', choose)
        ttk.Button(win, text='打开', command=choose).pack(pady=(0, 8))

    def _remember_recent(self, path: Path):
        cfg = envsetup.read_config()
        recent = [str(path)] + [p for p in cfg.get('recent', [])
                                if p != str(path)]
        envsetup.write_config(recent=recent[:12])

    # ---------------- 文件树 ----------------

    def populate_tree(self, root_dir: Path | None):
        self.tree.delete(*self.tree.get_children())
        if root_dir is None:
            return
        base = root_dir
        node = self.tree.insert('', 'end', text=base.name or str(base),
                                open=True, values=(str(base),))
        self._fill_tree(node, base, depth=0)

    def _fill_tree(self, parent: str, directory: Path, depth: int):
        if depth > 4:
            return
        try:
            entries = sorted(directory.iterdir(),
                             key=lambda p: (p.is_file(), p.name.lower()))
        except OSError:
            return
        skip = {'__pycache__', '.git', 'build', 'dist', 'node_modules',
                '.mobph-build'}
        for entry in entries:
            if entry.name.startswith('.') or entry.name in skip:
                continue
            if entry.is_dir():
                node = self.tree.insert(parent, 'end', text=entry.name + '/',
                                        values=(str(entry),), open=False)
                self.tree.insert(node, 'end', text='…', values=('',))
            elif entry.suffix == '.mob':
                self.tree.insert(parent, 'end', text=entry.name,
                                 values=(str(entry),))

    def _on_tree_open(self, _evt=None):
        node = self.tree.focus()
        children = self.tree.get_children(node)
        if len(children) == 1 and self.tree.item(children[0], 'text') == '…':
            self.tree.delete(*children)
            vals = self.tree.item(node, 'values')
            if vals and vals[0]:
                self._fill_tree(node, Path(vals[0]), depth=1)

    def _on_tree_activate(self, _evt=None):
        node = self.tree.focus()
        vals = self.tree.item(node, 'values')
        if vals and vals[0]:
            p = Path(vals[0])
            if p.is_file():
                self.open_file(p)

    # ---------------- 补全 ----------------

    def show_completion(self):
        try:
            pos = self.text.index('insert')
            line, col = (int(x) for x in pos.split('.'))
            lines = self.text.get('1.0', 'end-1c').split('\n')
            items = complete_at(lines, line, col)
            extra = [(w, 'builtin') for w in self.plugins.completions]
            items = items + extra
            if not items:
                return 'break'
            self._show_popup(items)
        except Exception:                       # noqa: BLE001
            self.log('补全失败：' + traceback.format_exc(limit=1))
        return 'break'

    def _show_popup(self, items):
        self._hide_completion()
        self.completion = tk.Toplevel(self.root)
        self.completion.wm_overrideredirect(True)
        self.completion.attributes('-topmost', True)
        lb = tk.Listbox(self.completion, height=min(12, len(items)), width=34,
                        font=self.font_editor, activestyle='dotbox')
        for name, kind in items:
            lb.insert('end', f'{name}    {kind}')
        lb.pack()
        lb.selection_set(0)
        x = self.text.winfo_rootx() + 40
        y = self.text.winfo_rooty() + self.text.winfo_height() // 3
        self.completion.geometry(f'+{x}+{y}')
        self.completion_lb = lb
        self.completion_items = items

        def insert(_e=None):
            sel = lb.curselection()
            if sel:
                self.text.insert('insert', items[sel[0]][0])
            self._hide_completion()
            return 'break'

        lb.bind('<Double-1>', insert)
        lb.bind('<Return>', insert)
        lb.bind('<Tab>', insert)
        lb.bind('<Escape>', lambda e: self._hide_completion())
        lb.focus_set()

    def _hide_completion(self):
        if getattr(self, 'completion', None):
            self.completion.destroy()
            self.completion = None

    # ---------------- 右键菜单 ----------------

    def _show_context_menu(self, evt):
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(label='撤销', command=lambda: self._event('<<Undo>>'))
        menu.add_command(label='重做', command=lambda: self._event('<<Redo>>'))
        menu.add_separator()
        menu.add_command(label='剪切', command=lambda: self._event('<<Cut>>'))
        menu.add_command(label='复制', command=lambda: self._event('<<Copy>>'))
        menu.add_command(label='粘贴', command=lambda: self._event('<<Paste>>'))
        menu.add_command(label='全选', command=lambda: self._select_all())
        menu.add_separator()
        menu.add_command(label='补全  Ctrl+Space', command=self.show_completion)
        menu.add_command(label='切换行注释  Ctrl+/', command=self.toggle_comment)
        menu.add_separator()
        menu.add_command(label='语法检查  F5', command=self.run_check)
        menu.add_command(label='构建 APK  F7', command=self.run_build)
        menu.add_command(label='安装到手机  F8', command=self.run_install)
        if self.plugins.snippets:
            sub = tk.Menu(menu, tearoff=0)
            for name, text in self.plugins.snippets.items():
                sub.add_command(
                    label=name,
                    command=lambda t=text: self._insert_snippet(t))
            menu.add_cascade(label='插入代码片段（插件）', menu=sub)
        try:
            menu.tk_popup(evt.x_root, evt.y_root)
        finally:
            menu.grab_release()

    def _select_all(self):
        self.text.tag_add('sel', '1.0', 'end-1c')
        return 'break'

    def _insert_snippet(self, text):
        self.text.insert('insert', text)
        self.apply_highlight()

    # ---------------- 编辑辅助 ----------------

    def toggle_comment(self):
        try:
            first = int(self.text.index('sel.first').split('.')[0])
            last = int(self.text.index('sel.last').split('.')[0])
        except tk.TclError:
            first = last = int(self.text.index('insert').split('.')[0])
        lines = self.text.get(f'{first}.0', f'{last}.end').split('\n')
        all_commented = all(ln.lstrip().startswith('//') or not ln.strip()
                            for ln in lines)
        out = []
        for ln in lines:
            indent = len(ln) - len(ln.lstrip())
            if all_commented:
                out.append(ln.replace('// ', '', 1) if '// ' in ln else ln)
            elif ln.strip():
                out.append(ln[:indent] + '// ' + ln[indent:])
            else:
                out.append(ln)
        self.text.replace(f'{first}.0', f'{last}.end', '\n'.join(out))
        self.apply_highlight()

    def reindent(self):
        """按 `.mob` 的 2 空格规则重排整份文件的缩进。"""
        lines = self.text.get('1.0', 'end-1c').split('\n')
        out, stack, dedent_next = [], [0], False
        for raw in lines:
            stripped = raw.strip()
            if not stripped:
                out.append('')
                continue
            if stripped.startswith('//'):
                out.append(' ' * stack[-1] + stripped)
                continue
            if dedent_next:
                if len(stack) > 1:
                    stack.pop()
                dedent_next = False
            out.append(' ' * stack[-1] + stripped)
            head = stripped.split()[0]
            opens = (head in ('page', 'fun', 'if', 'else', 'repeat', 'while',
                              'for', 'try', 'catch', 'type', 'strings')
                     or stripped.endswith(':'))
            if opens:
                stack.append(stack[-1] + 2)
            elif stripped.startswith(('else', 'catch')):
                dedent_next = True
        self.text.delete('1.0', 'end')
        self.text.insert('1.0', '\n'.join(out))
        self.apply_highlight()

    def zoom(self, delta):
        size = max(7, min(28, self.font_editor.cget('size') + delta))
        self.font_editor.configure(size=size)
        self.font_gutter.configure(size=max(7, size - 1))
        self.apply_highlight()

    def find_dialog(self):
        win = tk.Toplevel(self.root)
        win.title('查找')
        win.transient(self.root)
        var = tk.StringVar()
        row = ttk.Frame(win, padding=8)
        row.pack(fill='both', expand=True)
        ttk.Label(row, text='查找：').pack(side='left')
        entry = ttk.Entry(row, textvariable=var, width=40)
        entry.pack(side='left', padx=4)
        entry.focus_set()

        def find_next(_e=None):
            needle = var.get()
            if not needle:
                return
            start = self.text.index('insert')
            idx = self.text.search(needle, start, stopindex='end')
            if not idx:
                idx = self.text.search(needle, '1.0', stopindex='end')
            if idx:
                end = f'{idx}+{len(needle)}c'
                self.text.tag_remove('sel', '1.0', 'end')
                self.text.tag_add('sel', idx, end)
                self.text.mark_set('insert', end)
                self.text.see(idx)
        entry.bind('<Return>', find_next)
        ttk.Button(row, text='下一个', command=find_next).pack(side='left', padx=4)
        ttk.Button(row, text='关闭', command=win.destroy).pack(side='left')

    # ---------------- 构建 / 安装 ----------------

    def _ensure_saved(self) -> bool:
        if self.path is None:
            if not self.save_as():
                return False
        elif self.dirty:
            if not self.save_file():
                return False
        return True

    def _run_job(self, args, cwd: Path | None, title: str, on_done=None):
        if self._busy:
            messagebox.showinfo(APP_TITLE, '上一个任务还没结束。')
            return
        self._busy = True
        self.lbl_build.config(text=title + '…')
        self.notebook.select(1)
        self.log(f'$ {" ".join(str(a) for a in args)}')

        def worker():
            try:
                proc = subprocess.Popen(
                    args, cwd=str(cwd) if cwd else None,
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, encoding='utf-8', errors='replace',
                    stdin=subprocess.DEVNULL, env=_child_env(),
                    creationflags=(
                        subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0))
                for line in proc.stdout:
                    self.queue.put(('out', line.rstrip()))
                code = proc.wait()
                self.queue.put(('done', (code, title, on_done)))
            except Exception as e:                  # noqa: BLE001
                self.queue.put(('out', f'启动失败：{e}'))
                self.queue.put(('done', (1, title, on_done)))

        threading.Thread(target=worker, daemon=True).start()

    def _drain_queue(self):
        try:
            while True:
                kind, payload = self.queue.get_nowait()
                if kind == 'out':
                    self.log(payload)
                elif kind == 'done':
                    code, title, on_done = payload
                    self._busy = False
                    ok = code == 0
                    self.lbl_build.config(text=f'{title} {"成功" if ok else "失败"}')
                    if on_done:
                        on_done(ok)
                    self.log(f'— {title}结束（退出码 {code}）')
                elif kind == 'env':
                    self.log(payload)
        except queue.Empty:
            pass
        self.root.after(90, self._drain_queue)

    def log(self, line: str):
        self.output.config(state='normal')
        self.output.insert('end', line + '\n')
        self.output.see('end')
        self.output.config(state='disabled')

    def run_check(self):
        if not self._ensure_saved():
            return
        self.problems.delete(*self.problems.get_children())
        args = [_console_python(), '-m', 'mobph', 'check', str(self.path)]
        self._run_job(args, self.path.parent, '检查', self._after_check)

    def _after_check(self, ok: bool):
        text = self.output.get('1.0', 'end')
        self.last_check.clear()
        for line in text.splitlines():
            m = DIAG_RE.match(line.strip())
            if m:
                line_no = int(m.group('line'))
                col = int(m.group('col'))
                sev = m.group('sev')
                msg = m.group('msg')
                self.last_check.append((m.group('file'), line_no, col, sev, msg))
                icon = '✗' if sev == 'error' else '!'
                item = self.problems.insert(
                    '', 'end',
                    values=(f'{Path(m.group("file")).name}:{line_no}:{col}',
                            f'{icon} {msg}'))
                if sev == 'error':
                    self.problems.item(item, tags=('err',))
        self.problems.tag_configure('err', foreground='#C62828')
        if self.last_check:
            self.notebook.select(0)
        self.lbl_build.config(
            text='检查通过' if ok else f'{len(self.last_check)} 个问题')

    def _jump_to_problem(self, _evt=None):
        sel = self.problems.selection()
        if not sel:
            return
        idx = self.problems.index(sel[0])
        if idx < len(self.last_check):
            _f, line, col, _sev, _msg = self.last_check[idx]
            self.text.mark_set('insert', f'{line}.{max(0, col - 1)}')
            self.text.see(f'{line}.0')
            self.text.focus_set()
            self._update_cursor()

    def run_build(self):
        if not self._ensure_saved():
            return
        out_dir = self.path.parent / '.mobph-build'
        out_dir.mkdir(exist_ok=True)
        apk = out_dir / (self.path.stem + '.apk')
        args = [_console_python(), '-m', 'mobph', 'build', 'app', str(self.path),
                '--workdir', str(out_dir), '-o', str(apk)]
        self._run_job(args, self.path.parent, '构建', self._after_build)

    def _after_build(self, ok: bool):
        if ok:
            apk = self.path.parent / '.mobph-build' / (self.path.stem + '.apk')
            if apk.exists():
                self.apk_path = apk
                self.lbl_build.config(
                    text=f'APK {apk.stat().st_size // 1024} KB')
                if messagebox.askyesno(
                        APP_TITLE, f'APK 已生成：\n{apk}\n\n现在安装到手机吗？'):
                    self.run_install()
        else:
            messagebox.showerror(APP_TITLE, '构建失败，看「输出」面板里的日志。')

    def run_install(self):
        adb = envsetup.adb_path()
        if adb is None:
            messagebox.showwarning(
                APP_TITLE, '没找到 adb。可以运行 `mobph doctor --install` 安装 '
                           'platform-tools。')
            return
        apk = self.apk_path
        if apk is None or not apk.exists():
            if self.path:
                candidate = (self.path.parent / '.mobph-build'
                             / (self.path.stem + '.apk'))
                if candidate.exists():
                    apk = candidate
        if apk is None or not apk.exists():
            messagebox.showinfo(APP_TITLE, '还没有 APK，先按 F7 构建。')
            return
        self._run_job([str(adb), 'install', '-r', str(apk)], None, '安装',
                      self._after_install)

    def _after_install(self, ok: bool):
        if ok:
            messagebox.showinfo(APP_TITLE, '已安装到手机。')
            self.lbl_build.config(text='已安装')

    def open_output_dir(self):
        if not self.path:
            return
        target = self.path.parent / '.mobph-build'
        target.mkdir(exist_ok=True)
        try:
            if sys.platform == 'win32':
                os.startfile(str(target))       # noqa: S606
            elif sys.platform == 'darwin':
                subprocess.Popen(['open', str(target)])
            else:
                subprocess.Popen(['xdg-open', str(target)])
        except OSError as e:
            messagebox.showerror(APP_TITLE, f'打不开目录：{e}')

    # ---------------- 环境 ----------------

    def _startup_env_check(self, install_if_missing: bool):
        report = envsetup.check()
        if report.ok:
            self.lbl_status_toolbar.config(text='环境就绪')
            return
        self.lbl_status_toolbar.config(text='环境缺失')
        missing = '\n'.join(f'  ✗ {i.label}' for i in report.missing())
        if not install_if_missing:
            self.log('环境缺失：\n' + missing)
            return
        if messagebox.askyesno(
                APP_TITLE,
                '缺少编译 APK 需要的环境：\n\n' + missing +
                '\n\n要现在自动下载安装吗？\n'
                '（装到 ~/.mobph，约 350MB，不需要管理员权限）'):
            self.install_env()

    def show_env(self):
        report = envsetup.check()
        win = tk.Toplevel(self.root)
        win.title('环境检查')
        win.geometry('720x420')
        tk.Label(win, text='编译 APK 需要下列环境：',
                 font=self.font_ui).pack(anchor='w', padx=12, pady=(12, 4))
        box = tk.Text(win, font=self.font_editor, wrap='word', height=14)
        box.pack(fill='both', expand=True, padx=12)
        box.insert('1.0', report.render())
        box.config(state='disabled')
        row = ttk.Frame(win, padding=8)
        row.pack(fill='x')
        if not report.ok:
            ttk.Button(row, text='自动安装缺失的部分',
                       command=lambda: (win.destroy(), self.install_env())).pack(
                side='left', padx=4)
        ttk.Button(row, text='刷新', command=lambda: (
            win.destroy(), self.show_env())).pack(side='left', padx=4)
        ttk.Button(row, text='关闭', command=win.destroy).pack(side='right', padx=4)

    def install_env(self):
        self.notebook.select(1)
        self.log('开始自动安装环境（下载到 ~/.mobph）…')

        def progress(msg, frac):
            self.queue.put(('env', f'  [{int(frac * 100):>3}%] {msg}'))

        def worker():
            try:
                report = envsetup.install(progress)
                self.queue.put(('env', '安装完成：\n' + report.render()))
            except Exception:                   # noqa: BLE001
                self.queue.put(('env', '安装失败：\n' + traceback.format_exc(limit=3)))

        threading.Thread(target=worker, daemon=True).start()

    # ---------------- 插件 ----------------

    def reload_plugins(self):
        self.plugin_infos = []
        try:
            self.plugins, self.plugin_infos = plugin_mod.load_plugins(
                self._project_dir())
        except Exception:                       # noqa: BLE001
            self.log('加载插件失败：' + traceback.format_exc(limit=2))
            return
        for info in self.plugin_infos:
            if info.ok:
                self.log(f'插件已加载：{info.name}（{info.path}）')
            else:
                self.log(f'插件加载失败：{info.name}\n{info.error}')
        self._rebuild_tools_menu()

    def _rebuild_tools_menu(self):
        self.m_tools.delete(0, 'end')
        for name, callback, shortcut in self.plugins.commands:
            label = f'{name}  {shortcut}' if shortcut else name
            self.m_tools.add_command(
                label=label, command=lambda cb=callback: self._run_plugin(cb))
            if shortcut:
                try:
                    self.root.bind(f'<{shortcut}>',
                                   lambda e, cb=callback: self._run_plugin(cb))
                except tk.TclError:
                    pass
        if self.plugins.commands:
            self.m_tools.add_separator()
        self.m_tools.add_command(label='重新加载插件', command=self.reload_plugins)
        self.m_tools.add_command(label='插件信息', command=self.show_plugins)
        self.apply_highlight()

    def _run_plugin(self, callback):
        try:
            callback(self)
        except Exception:                       # noqa: BLE001
            self.log('插件命令出错：\n' + traceback.format_exc(limit=3))
            messagebox.showerror(APP_TITLE, '插件命令出错，详情见「输出」面板。')

    def show_plugins(self):
        lines = []
        for info in self.plugin_infos:
            if info.ok:
                lines.append(f'✓ {info.name}\n    {info.path}')
            else:
                lines.append(f'✗ {info.name}\n    {info.path}\n{info.error}')
        messagebox.showinfo(
            APP_TITLE,
            '\n\n'.join(lines) or
            '没有加载到插件。\n\n插件目录：\n'
            f'  {Path.home() / ".mobph" / "plugins"}\n'
            '  <项目>/.mobph/plugins')

    # ---------------- 帮助 ----------------

    def show_shortcuts(self):
        messagebox.showinfo(
            APP_TITLE,
            'Ctrl+N 新建    Ctrl+O 打开    Ctrl+S 保存\n'
            'Ctrl+Space 补全    Ctrl+/ 切换注释    Ctrl+F 查找\n'
            'Ctrl+Alt+L 重新缩进    Ctrl+= / Ctrl+- 字号\n'
            'F5 语法检查    F7 构建 APK    F8 安装到手机\n'
            '右键：剪切/复制/粘贴 + 检查/构建/安装 + 插件代码片段')

    def show_about(self):
        from .. import __version__
        messagebox.showinfo(
            APP_TITLE,
            f'Mobph 编辑器 {__version__}\n\n'
            '一门为 Android 而生的声明式语言，写 .mob 直接编译成 APK。\n'
            '零第三方依赖：Python + Tkinter + JDK + Android SDK。\n\n'
            'https://github.com/STDEgood/Mobph')

    def on_close(self):
        if self.dirty and not self._confirm_discard():
            return
        if self.path:
            self._remember_recent(self.path)
        self.root.destroy()


def run_editor(path: Path | None = None, install_if_missing: bool = True) -> int:
    """启动编辑器（没有图形环境时给出清晰提示）。"""
    try:
        root = tk.Tk()
    except tk.TclError as e:
        print(f'error: 无法打开图形界面（{e}）', file=sys.stderr)
        print('  这个环境没有显示器。请在有桌面的机器上运行 `mobph edit`。',
              file=sys.stderr)
        return 2
    try:
        MobphEditor(root, path, install_if_missing)
    except Exception:                           # noqa: BLE001
        traceback.print_exc()
        root.destroy()
        return 1
    root.mainloop()
    return 0
