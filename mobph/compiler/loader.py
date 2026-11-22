"""多文件加载：解析主文件，展开 `import`，给出合并坐标与 source map。"""

import dataclasses
from pathlib import Path

from .lexer import Lexer
from .parser import Parser
from ..diagnostics import Diagnostic, MobphError


def _shift_lines(node, offset: int):
    """把 AST 里所有行号整体下移 offset（拼接后的坐标）。"""
    if offset == 0 or node is None:
        return
    if isinstance(node, list):
        for x in node:
            _shift_lines(x, offset)
        return
    if isinstance(node, dict):
        for x in node.values():
            _shift_lines(x, offset)
        return
    if not dataclasses.is_dataclass(node):
        return
    for f in dataclasses.fields(node):
        if f.name == 'col':
            continue
        if f.name == 'line':
            value = getattr(node, 'line', 0)
            if isinstance(value, int) and value > 0:
                setattr(node, 'line', value + offset)
            continue
        _shift_lines(getattr(node, f.name, None), offset)


def _read(path: Path, importer: Path | None, import_line: int) -> str:
    try:
        # 记事本等编辑器会写 UTF-8 BOM，去掉它（否则报"无法识别的字符"）
        return path.read_text(encoding='utf-8-sig')
    except OSError as e:
        raise MobphError(Diagnostic(
            severity='error',
            message=f'无法读取被 import 的文件：{path}（{e.strerror or e}）',
            line=import_line or 1, col=1,
            filename=str(importer or path), source_line=''))


def _record(prog, name: str, path: str, exported: bool):
    """登记符号归属；重名（跨文件）记进 collisions。"""
    prev = prog.symbol_file.get(name)
    if prev is not None and prev != path:
        prog.collisions.append((name, prev, path))
        return
    prog.symbol_file[name] = path
    if exported:
        prog.exports.add(name)


def _resolve_alias_calls(prog, aliases: dict, symbol_file: dict, filename: str):
    """把 `alias.fun(...)` 改写成 `fun(...)`，并校验别名与符号归属。"""
    def fix_expr(e):
        from .parser.expr import (CallExpr, AwaitExpr, GetExpr, IndexExpr,
                                  BinaryOp, UnaryOp, ListLit, MapLit,
                                  ObjectLit, FieldAccess)
        if e is None:
            return
        if isinstance(e, CallExpr):
            if '.' in e.name:
                alias, fn = e.name.split('.', 1)
                target = aliases.get(alias)
                if target is None:
                    raise MobphError(Diagnostic(
                        severity='error',
                        message=f'未知模块别名 {alias!r}；'
                                f'要这样用需要 import "文件" as {alias}',
                        line=1, col=1, filename=filename))
                owner = symbol_file.get(fn)
                if owner != target:
                    raise MobphError(Diagnostic(
                        severity='error',
                        message=f'{fn!r} 不在模块 {alias!r} 里',
                        line=1, col=1, filename=filename))
                e.name = fn
            for a in e.args:
                fix_expr(a)
        elif isinstance(e, AwaitExpr):
            fix_expr(e.inner)
        elif isinstance(e, GetExpr):
            fix_expr(e.url); fix_expr(e.body)
            for k, v in e.headers:
                fix_expr(k); fix_expr(v)
        elif isinstance(e, IndexExpr):
            fix_expr(e.obj); fix_expr(e.index)
        elif isinstance(e, (BinaryOp,)):
            fix_expr(e.left); fix_expr(e.right)
        elif isinstance(e, UnaryOp):
            fix_expr(e.operand)
        elif isinstance(e, ListLit):
            for a in e.items:
                fix_expr(a)
        elif isinstance(e, MapLit):
            for k, v in e.pairs:
                fix_expr(k); fix_expr(v)
        elif isinstance(e, ObjectLit):
            for _k, v in e.pairs:
                fix_expr(v)
        elif isinstance(e, FieldAccess):
            fix_expr(e.obj)

    def fix_stmts(stmts):
        from .parser.ast import (SetStmt, ToastStmt, ReturnStmt, IfStmt,
                                 RepeatStmt, WhileStmt, ForStmt, TryStmt,
                                 ExprStmt)
        for s in stmts:
            if isinstance(s, (SetStmt, ToastStmt, ReturnStmt, ExprStmt)):
                fix_expr(getattr(s, 'expr', None))
            elif isinstance(s, IfStmt):
                fix_expr(s.cond); fix_stmts(s.then); fix_stmts(s.else_)
            elif isinstance(s, (RepeatStmt, WhileStmt, ForStmt)):
                fix_expr(getattr(s, 'cond', None))
                fix_expr(getattr(s, 'count', None))
                fix_expr(getattr(s, 'list_expr', None))
                fix_stmts(s.body)
            elif isinstance(s, TryStmt):
                fix_stmts(s.body); fix_stmts(s.catch_body)

    def fix_widgets(widgets):
        for w in widgets:
            for e in getattr(w, 'props', {}).values():
                fix_expr(e)
            for _name, stmts in getattr(w, 'events', {}).items():
                fix_stmts(stmts)
            fix_stmts(getattr(w, 'preludes', []))
            body = getattr(w, 'body', None)
            if body:
                fix_widgets(body)
            children = getattr(w, 'children', None)
            if children:
                fix_widgets(children)

    for fn in prog.functions:
        fix_stmts(fn.body)
    for page in prog.pages:
        fix_widgets(page.children)


def load_program(path: str):
    """解析主文件并展开所有 import。

    返回 (Program, 合并后的源码, source_map)：
    source_map 每项是 (起始行, 结束行, 文件名, 行偏移)，
    用于把合并坐标还原成"哪个文件第几行"。
    """
    main_path = Path(path).resolve()
    merged_lines: list[str] = []
    source_map: list[tuple] = []
    seen: set[Path] = set()

    def load_one(file_path: Path, fragment: bool, importer: Path | None,
                 import_line: int):
        text = _read(file_path, importer, import_line)
        tokens = Lexer(text, str(file_path)).lex()
        prog = Parser(tokens, text, str(file_path), fragment=fragment).parse()

        offset = len(merged_lines)
        if offset:
            _shift_lines(prog.pages, offset)
            _shift_lines(prog.functions, offset)

        file_lines = text.split('\n')
        if file_lines and file_lines[-1] == '':
            file_lines = file_lines[:-1]
        if not file_lines:
            file_lines = ['']
        source_map.append((offset + 1, offset + len(file_lines),
                           str(file_path), offset))
        merged_lines.extend(file_lines)

        pending = list(prog.imports)
        prog.imports.clear()
        # 记录本文件定义的符号（谁在哪个文件、是否 export）
        is_main = not fragment
        for fn in prog.functions:
            _record(prog, fn.name, str(file_path),
                    is_main or fn.name in prog.exports)
        for tname in prog.types:
            _record(prog, tname, str(file_path),
                    is_main or tname in prog.exports)
        for rel, alias in pending:
            target = (file_path.parent / rel).resolve()
            if alias:
                prog.aliases[alias] = str(target)
            if target in seen:
                continue
            seen.add(target)
            sub = load_one(target, True, file_path, import_line=1)
            prog.pages.extend(sub.pages)
            prog.functions.extend(sub.functions)
            for tname, fields in sub.types.items():
                prog.types.setdefault(tname, fields)
            prog.exports |= sub.exports
            prog.symbol_file.update(sub.symbol_file)
            prog.collisions.extend(sub.collisions)
            prog.aliases.update(sub.aliases)
            for lang, table in sub.strings.items():
                prog.strings.setdefault(lang, {}).update(table)

        # ns.fun(...) → fun(...)：校验别名存在且该符号确实来自那个模块
        _resolve_alias_calls(prog, {a: p for a, p in prog.aliases.items()},
                             prog.symbol_file, str(file_path))
        return prog

    seen.add(main_path)
    program = load_one(main_path, False, None, import_line=0)
    program.source_map = source_map
    merged_source = '\n'.join(merged_lines) + '\n'
    return program, merged_source, source_map


def map_line(source_map: list, line: int, default_file: str):
    """把合并行号还原成 (文件名, 文件内行号)。"""
    for start, end, filename, offset in source_map:
        if start <= line <= end:
            return filename, line - offset
    return default_file, line
