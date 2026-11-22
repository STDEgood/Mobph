"""Token 定义。"""

from enum import Enum, auto
from dataclasses import dataclass


class Tok(Enum):
    NEWLINE = auto()
    INDENT  = auto()
    DEDENT  = auto()
    EOF     = auto()

    IDENT   = auto()
    STRING  = auto()
    NUMBER  = auto()
    COLOR   = auto()
    OP      = auto()

    KW_APP      = auto()
    KW_TITLE    = auto()
    KW_ICON     = auto()
    KW_PAGE     = auto()
    KW_FUN      = auto()
    KW_RETURN   = auto()
    KW_FOR      = auto()
    KW_IN       = auto()
    KW_AWAIT    = auto()
    KW_GET      = auto()
    KW_COLUMN   = auto()
    KW_ROW      = auto()
    KW_CARD     = auto()
    KW_TEXT     = auto()
    KW_BUTTON   = auto()
    KW_INPUT    = auto()
    KW_IMAGE    = auto()
    KW_SWITCH   = auto()
    KW_CHECKBOX = auto()
    KW_DIVIDER  = auto()
    KW_SPACER   = auto()
    KW_GRID     = auto()
    KW_TABBAR   = auto()
    KW_TAB      = auto()
    KW_SCROLL   = auto()
    KW_WHEN     = auto()
    KW_SET      = auto()
    KW_TOAST    = auto()
    KW_GOTO     = auto()
    KW_IF       = auto()
    KW_ELSE     = auto()
    KW_REPEAT   = auto()
    KW_WHILE    = auto()
    KW_TRY      = auto()
    KW_CATCH    = auto()
    KW_IMPORT   = auto()
    KW_STRINGS  = auto()
    KW_TYPE     = auto()
    KW_EXPORT   = auto()


KEYWORDS = {
    'app':      Tok.KW_APP,
    'title':    Tok.KW_TITLE,
    'icon':     Tok.KW_ICON,
    'page':     Tok.KW_PAGE,
    'fun':      Tok.KW_FUN,
    'return':   Tok.KW_RETURN,
    'for':      Tok.KW_FOR,
    'in':       Tok.KW_IN,
    'await':    Tok.KW_AWAIT,
    'get':      Tok.KW_GET,
    'column':   Tok.KW_COLUMN,
    'row':      Tok.KW_ROW,
    'card':     Tok.KW_CARD,
    'text':     Tok.KW_TEXT,
    'button':   Tok.KW_BUTTON,
    'input':    Tok.KW_INPUT,
    'image':    Tok.KW_IMAGE,
    'switch':   Tok.KW_SWITCH,
    'checkbox': Tok.KW_CHECKBOX,
    'divider':  Tok.KW_DIVIDER,
    'spacer':   Tok.KW_SPACER,
    'grid':     Tok.KW_GRID,
    'tabbar':   Tok.KW_TABBAR,
    'tab':      Tok.KW_TAB,
    'scroll':   Tok.KW_SCROLL,
    'when':     Tok.KW_WHEN,
    'set':      Tok.KW_SET,
    'toast':    Tok.KW_TOAST,
    'goto':     Tok.KW_GOTO,
    'if':       Tok.KW_IF,
    'else':     Tok.KW_ELSE,
    'repeat':   Tok.KW_REPEAT,
    'while':    Tok.KW_WHILE,
    'try':      Tok.KW_TRY,
    'catch':    Tok.KW_CATCH,
    'import':   Tok.KW_IMPORT,
    'strings':  Tok.KW_STRINGS,
    'type':     Tok.KW_TYPE,
    'export':   Tok.KW_EXPORT,
}

WIDGET_TOKENS = {
    Tok.KW_COLUMN, Tok.KW_ROW, Tok.KW_CARD,
    Tok.KW_TEXT, Tok.KW_BUTTON, Tok.KW_INPUT,
    Tok.KW_IMAGE, Tok.KW_SWITCH, Tok.KW_CHECKBOX,
    Tok.KW_DIVIDER, Tok.KW_SPACER,
    Tok.KW_GRID, Tok.KW_TABBAR, Tok.KW_TAB, Tok.KW_SCROLL,
}

IDENT_VALUED_PROPS = {'bind', 'align', 'scale', 'go'}

# 支持的平台前缀
PLATFORMS = {'android', 'windows', 'ios', 'macos', 'web'}


@dataclass
class Token:
    type: Tok
    value: str
    raw: str
    line: int
    col: int
    end_line: int
    end_col: int

    def __repr__(self):
        return f'Token({self.type.name}, {self.raw!r}, @{self.line}:{self.col})'