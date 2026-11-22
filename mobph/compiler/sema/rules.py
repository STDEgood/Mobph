"""Mobph 语义规则的声明式定义。改这里就能改规则。

铁律：这里声明的每一个属性、每一个事件，都必须在 codegen 里真的生成代码。
tests/test_codegen.py 会逐个验证，声明了却不实现会直接测试失败。
"""

# 组件类型 → 允许的属性
WIDGET_PROPS = {
    'column':   {'fill', 'padding', 'margin', 'width', 'height', 'weight', 'align'},
    'row':      {'fill', 'padding', 'margin', 'width', 'height', 'weight', 'align'},
    'card':     {'fill', 'padding', 'margin', 'width', 'height', 'weight',
                 'radius', 'shadow', 'border', 'borderColor'},
    'text':     {'color', 'size', 'bold', 'margin', 'padding', 'width', 'height',
                 'weight', 'align', 'lines'},
    'button':   {'fill', 'textColor', 'radius', 'padding', 'margin', 'width', 'height',
                 'size', 'weight', 'align', 'bold'},
    'input':    {'fill', 'textColor', 'radius', 'padding', 'margin', 'width', 'height',
                 'size', 'placeholder', 'bind', 'password', 'hintColor', 'weight'},
    'image':    {'src', 'width', 'height', 'radius', 'margin', 'padding',
                 'scale', 'weight'},
    'switch':   {'bind', 'color', 'margin', 'width', 'height', 'weight'},
    'checkbox': {'bind', 'color', 'margin', 'width', 'height', 'weight'},
    'divider':  {'color', 'thickness', 'margin', 'width', 'height'},
    'spacer':   {'weight', 'width', 'height'},
    'grid':     {'columns', 'fill', 'padding', 'margin', 'width', 'height',
                 'weight'},
    'tabbar':   {'fill', 'color', 'textColor', 'height', 'margin',
                 'borderColor', 'size', 'bold'},
    'tab':      {'go', 'color', 'textColor', 'size', 'bold'},
    'scroll':   {'fill', 'padding', 'margin', 'width', 'height', 'weight'},
}

# 组件类型 → 允许的事件（每个控件只能用自己真的支持的事件）
WIDGET_EVENTS = {
    'column':   {'tapped', 'longpress', 'appear', 'disappear'},
    'row':      {'tapped', 'longpress', 'appear', 'disappear'},
    'card':     {'tapped', 'longpress', 'appear', 'disappear'},
    'text':     {'tapped', 'longpress', 'appear', 'disappear'},
    'button':   {'tapped', 'longpress', 'focus', 'blur', 'appear', 'disappear'},
    'input':    {'changed', 'focus', 'blur', 'appear', 'disappear'},
    'image':    {'tapped', 'longpress', 'appear', 'disappear'},
    'switch':   {'changed', 'focus', 'blur', 'appear', 'disappear'},
    'checkbox': {'changed', 'focus', 'blur', 'appear', 'disappear'},
    'divider':  {'appear', 'disappear'},
    'spacer':   {'appear', 'disappear'},
    'grid':     {'tapped', 'longpress', 'appear', 'disappear'},
    'tabbar':   set(),
    'tab':      set(),
    'scroll':   {'tapped', 'longpress', 'appear', 'disappear'},
}

# 定时器：任何组件都可以挂 every / after 并配 when tick
# （tab / tabbar 是导航壳子，不渲染成普通控件，所以不参与）
TIMER_PROPS = {'every', 'after'}
for _w in list(WIDGET_PROPS):
    if _w in ('tab', 'tabbar'):
        continue
    WIDGET_PROPS[_w] |= TIMER_PROPS
for _w in list(WIDGET_EVENTS):
    if _w in ('tab', 'tabbar'):
        continue
    WIDGET_EVENTS[_w] |= {'tick'}

# 所有事件名（供诊断提示用）
ALLOWED_EVENTS = set().union(*WIDGET_EVENTS.values())

# 属性名 → 值类型
PROP_TYPES = {
    'color':       'color',
    'textColor':   'color',
    'hintColor':   'color',
    'borderColor': 'color',
    'fill':        'color',
    'size':        'number',
    'radius':      'number',
    'padding':     'number',
    'margin':      'number',
    'width':       'size',
    'height':      'size',
    'weight':      'number',
    'align':       'align',
    'src':         'srcspec',
    'placeholder': 'string',
    'bind':        'ident',
    'scale':       'scale',
    'shadow':      'number',
    'border':      'number',
    'thickness':   'number',
    'lines':       'number',
    'columns':     'number',
    'go':          'ident',
    'every':       'number',
    'after':       'number',
    'bold':        'bool',
    'password':    'bool',
}

# align 的合法值
ALLOWED_ALIGN = {'left', 'start', 'center', 'middle', 'right', 'end', 'top', 'bottom'}

# scale 的合法值（image 用）
ALLOWED_SCALE = {'fit', 'center', 'crop'}

# 表达式中不算变量的保留字
RESERVED_IDENTS = {'true', 'false', 'null', 'and', 'or', 'not', 'value'}

# Java 关键字：用作标识符会生成编译不过的 Java，提前报错
JAVA_RESERVED_IDENTS = {
    'abstract', 'assert', 'boolean', 'break', 'byte', 'case', 'catch', 'char',
    'class', 'const', 'continue', 'default', 'do', 'double', 'enum', 'extends',
    'final', 'finally', 'float', 'goto', 'implements', 'import', 'instanceof',
    'int', 'interface', 'long', 'native', 'new', 'package', 'private',
    'protected', 'public', 'short', 'static', 'strictfp', 'super', 'switch',
    'synchronized', 'this', 'throw', 'throws', 'transient', 'void', 'volatile',
}
