# Mobph 语言规范 v1.2

本文是 Mobph 的**规范性**文档：它定义语言是什么，而不是实现怎么做。
`README.md` 面向使用者（教程式），本文面向实现者与需要精确语义的人。

- 规范版本：1.2（对应编译器 `mobph/__init__.__version__`）
- 一致性测试：`tests/conformance/*.mob`（见 §13）
- 关键字、类型名、内置函数名、诊断文案都属于语言表面，改动视为破坏性变更

---

## 1. 概述

Mobph 是一门**为 Android 应用而生**的声明式 UI 语言：

```
.mob 源文件 ──lexer──> token ──parser──> AST ──sema──> 检查通过 ──IR──> Java ──SDK──> APK
```

设计约束（不可违反）：

1. 编译产物必须是**可安装、可签名**的 APK，不允许"只生成伪代码"
2. 运行时是**单个 `MainActivity`**；没有反射、没有动态加载、没有第三方依赖
3. 变量是**全局且持久化**的（除 §7.4 的例外），UI 由变量驱动重渲染
4. 编译期错误必须定位到**真实文件与行号**，模块内联后也一样

## 2. 词法

### 2.1 缩进

- 用缩进表达层级：每个层级固定 **2 个空格**
- 同一层级的缩进必须一致；多余/不足的空格是语法错误
- 空行与纯注释行不影响缩进判定

### 2.2 注释

```
// 行注释，到行尾结束
```

没有块注释。

### 2.3 标识符

`[A-Za-z_][A-Za-z0-9_]*`。以下保留，不能作变量名：

- 关键字（§2.6）
- 组件名（`column` `row` `card` `text` `button` `input` `image` `switch` `checkbox` `divider` `spacer`）
- `value`（事件里的特殊变量，见 §6.6）
- Java 保留字（`class` `int` `new` `static` …）：因为会直接编成 Java 字段名

违反时报 `'{name}' 是关键字，不能用作变量名`。

### 2.4 字面量

| 形式 | 类型 | 说明 |
|---|---|---|
| `123` | `int` | 十进制整数 |
| `1.5` | `float` | 必须带小数点；`1.` 不合法 |
| `"文本"` | `string` | 双引号；转义 `\n \t \r \\ \" \'` |
| `true` / `false` | `bool` | |
| `#RGB` `#ARGB` `#RRGGBB` `#AARRGGBB` | 颜色 | 只在属性位置有效 |
| `100%` | 尺寸 | 只在 `width`/`height` 位置有效，等价于匹配父容器 |

### 2.5 运算符

`+ - * / %` `== != < > <= >=` `&& ||` `not and or` `= ( ) [ ] { } , : .`

`and`/`or`/`not` 与 `&&`/`||` 等价（`not` 是关键字前缀）。

### 2.6 关键字

```
app title icon page fun return for in await get post
column row card text button input image switch checkbox divider spacer
when set toast goto if else repeat while try catch
import strings type export
```

`post`/`header`/`body`/`bind`/`align`/`scale` 在表达式与属性位置有特殊含义（见 §5.7、§8.2）。

## 3. 语法

```ebnf
program      = [ platform "app" STRING { app_prop } ] { top_decl } ;
platform     = "android" | "windows" | "ios" | "macos" | "web" ;   (* 只有 android 可编译 *)
app_prop     = "title" STRING | "icon" STRING ;

top_decl     = import | strings_block | type_decl | func_decl | page ;
import       = "import" STRING NEWLINE ;
strings_block= "strings" IDENT NEWLINE INDENT { IDENT STRING NEWLINE } DEDENT ;
type_decl    = "export"? "type" IDENT NEWLINE INDENT { IDENT type_name NEWLINE } DEDENT ;
func_decl    = "export"? "fun" IDENT "(" [ IDENT { "," IDENT } ] ")" NEWLINE
               INDENT { stmt } DEDENT ;
page         = "page" IDENT NEWLINE INDENT { widget } DEDENT ;

type_name    = "int" | "float" | "string" | "bool" | "list" | "map" | "any" | IDENT ;

widget       = widget_kind [ STRING ] { prop } NEWLINE
               INDENT { set_stmt | event | widget | for_widget } DEDENT ;
prop         = IDENT [ expr_value ] ;
event        = "when" event_name NEWLINE INDENT { stmt } DEDENT ;
for_widget   = "for" IDENT "in" expr NEWLINE INDENT { widget } DEDENT ;

stmt         = set_stmt | toast_stmt | goto_stmt | return_stmt | if_stmt
             | repeat_stmt | while_stmt | for_stmt | try_stmt | expr_stmt ;
set_stmt     = "set" IDENT [ "." IDENT ] "=" expr NEWLINE ;
toast_stmt   = "toast" expr NEWLINE ;
goto_stmt    = "goto" IDENT NEWLINE ;
return_stmt  = "return" [ expr ] NEWLINE ;
if_stmt      = "if" expr NEWLINE INDENT { stmt } DEDENT
               [ "else" NEWLINE INDENT { stmt } DEDENT ] ;
repeat_stmt  = "repeat" expr NEWLINE INDENT { stmt } DEDENT ;
while_stmt   = "while" expr NEWLINE INDENT { stmt } DEDENT ;
for_stmt     = "for" IDENT "in" expr NEWLINE INDENT { stmt } DEDENT ;
try_stmt     = "try" NEWLINE INDENT { stmt } DEDENT
               "catch" IDENT NEWLINE INDENT { stmt } DEDENT ;
expr_stmt    = expr NEWLINE ;          (* 只允许有副作用的内置函数调用 *)

expr         = or_expr ;
or_expr      = and_expr { ( "or" | "||" ) and_expr } ;
and_expr     = not_expr { ( "and" | "&&" ) not_expr } ;
not_expr     = "not" not_expr | cmp_expr ;
cmp_expr     = add_expr { ( "==" | "!=" | "<" | ">" | "<=" | ">=" ) add_expr } ;
add_expr     = mul_expr { ( "+" | "-" ) mul_expr } ;
mul_expr     = unary { ( "*" | "/" | "%" ) unary } ;
unary        = "-" unary | postfix ;
postfix      = primary { "[" expr "]" | "." IDENT } ;
primary      = NUMBER | STRING | "true" | "false"
             | IDENT "(" [ expr { "," expr } ] ")"      (* 函数调用 *)
             | IDENT "{" [ IDENT ":" expr { "," ... } ] "}"   (* 对象字面量 *)
             | IDENT
             | "[" [ expr { "," expr } ] "]"             (* 列表字面量 *)
             | "{" [ expr ":" expr { "," ... } ] "}"     (* 字典字面量 *)
             | "(" expr ")"
             | "await"? ( "get" | "post" ) expr { ... }  (* 网络请求，见 §5.7 *)
             ;
```

`?` 表示可选；`{ }` 表示重复 0 次以上（元语法，不是语言里的花括号）。

### 3.1 语句位置

- 页面里只能出现**组件**（含 `for` 组件）；`set` 只能出现在组件块的**前导区**（第一个事件之前）
- 事件体、函数体、控制流块里可以出现任意语句
- `set` 在页面/组件前导区定义的是**全局变量**；在函数体内定义的是**局部变量**

### 3.2 顶层顺序

`app` 头必须第一行（模块不需要）。`strings`/`type`/`fun`/`page` 顺序任意，可以交错。

## 4. 类型系统

### 4.1 类型集合

`int` `float` `string` `bool` `list` `map` `any` `void`，以及用户定义的 `type`。
没有 `null`：未初始化的变量取类型零值（`0` / `0.0` / `""` / `false` / 空列表 / 空字典）。

### 4.2 推断规则

变量类型由**首次赋值的表达式**决定，之后不做窄化：

| 表达式 | 类型 |
|---|---|
| 整数字面量 | `int` |
| 带小数点字面量 | `float` |
| 字符串字面量、模板字符串、`get`/`post` | `string` |
| 比较、`not`、`regex_match`、`has` | `bool` |
| `[a, b]`、`split`、`keys`、`json_list`、`regex_all` | `list` |
| `{"k": v}` | `map` |
| `x[i]`、`json_get` 的调用结果以外的动态取值 | `any` |
| `Type { ... }` | `Type` |
| `o.field` | 该字段声明的类型 |
| 函数调用 | 被调函数的返回类型（由 `return` 推得） |

算术：`int` 与 `int` 得 `int`；任一侧 `float` 得 `float`；任一侧 `any` 得 `float`（运行时按小数算）。
`+`：任一侧是 `string` 或 `any` 时做字符串拼接，否则数值相加。

### 4.3 `any` 的动态语义

`any` 可能装 int / float / string / bool / list / map / 对象。运算时按运行时实际类型解释：

- 算术：`__toFloat` / `__toInt`，非数值字符串按 `0` 处理
- 比较：`__eq`（数值按数值比，其他按字符串比）
- 条件：`__toBool`（`""`、`0`、`false`、空列表为假）
- 模板插值：`__str`（小数去掉多余的 `.0`）

### 4.4 赋值兼容性

赋值处的类型检查是**宽松**的：任何类型都可以赋给已声明的变量，运行时按目标类型转换
（例如 `set n = 1` 之后 `set n = "3"` 会得到 `int 3`）。
强类型只体现在**字段声明**、**函数参数个数**与**内置函数参数个数**上。

## 5. 语句语义

### 5.1 `set`

- `set x = e`：x 不存在则定义（全局或局部），存在则更新
- `set o.f = e`：只能用于 `type` 变量；字段不存在是编译错误；字段类型决定 `e` 的解释方式
- `set` 之后**不会**自动持久化到磁盘以外的任何地方（持久化是自动的，见 §11.1）

### 5.2 `toast`

`toast expr`：在 UI 线程弹一条短提示。`expr` 是字符串模板时按 §5.6 渲染。

### 5.3 `goto`

`goto PageName`：切到目标页面。目标必须存在，否则编译错误。
切页会清空 `__dirty` 并强制整页重建；返回栈由系统返回键消费（§11.4）。

### 5.4 控制流

- `if cond` 条件按 `__toBool` 求值
- `repeat n`：`n` 按 `int` 解释，为负则 0 次
- `for x in list`：遍历列表；`x` 是**局部变量**，类型为 `any`
- `while cond`：每轮重新求值条件

### 5.5 `try` / `catch`

`try` 块内的运行时异常被捕获，绑定到 `catch` 的变量（`string` 类型，内容是异常消息）。
`catch` 变量名不能与已有变量重名；作用域仅限 catch 块。

### 5.6 字符串模板

带 `{name}` 的字符串在渲染时做插值：`name` 必须是已定义的**全局**变量。
模板只在 `text`/`button`/`input` 的文本、`toast`、`placeholder` 等文本位置生效。
`{name}` 之外的 `{` `}` 原样输出。要在文本里显示 `{`，写成 `\{`（转义在词法层处理）。

### 5.7 网络请求表达式

```
set data = await get "https://example.com"
set r    = await post "https://example.com" body "x=1" header "Content-Type" "text/plain"
```

- 产生 `string`（响应体）
- HTTP 非 2xx、连接失败、超时都会抛异常，可用 `try` 捕获
- `await` 可省略（解析层等价），但阻塞语义不变
- 超时由 `http_timeout(ms)` 控制，默认 10000ms

## 6. 表达式语义

### 6.1 运算符优先级

由低到高：`or` → `and` → `not` → 比较 → `+ -` → `* / %` → 一元 `-` → 下标/字段。

### 6.2 除法

`/` 两侧都是 `int` 时结果是 `int`（截断），否则是 `float`。除零：整数除零抛异常，小数除零得 `Infinity`。

### 6.3 下标

`x[i]`：列表按 `int` 取；字典按 `string` 取；越界或键不存在返回 `""`（不抛异常）。
对象不支持下标（用 `.field`）。

### 6.4 字段

`o.f` 需要能确定 `o` 的类型：

1. `o` 是 `type` 变量或对象字面量 → 直接解析
2. `o` 是 `any`/循环变量 → 按**字段名唯一归属**的类型解析，并插入一次强转；若有多个类型都有该字段，编译报错

### 6.5 对象字面量

`Type { f1: v1, f2: v2 }`：未列出的字段取零值；未知字段编译报错。

### 6.6 事件内的特殊变量

事件处理器内可以使用 `value`：

| 事件 | `value` 的含义 |
|---|---|
| `tapped` / `longpress` | 循环内是当前行的元素；循环外是 `""` |
| `changed`（input/switch/checkbox） | 输入框文本 / 开关状态 / 勾选状态 |

`value` 不是普通变量：不能用 `set value = ...`，也不能声明同名变量。

## 7. 内置函数

调用形式统一为 `name(args...)`；全部是**自由函数**，没有方法调用语法。

### 7.1 列表

| 签名 | 返回 | 说明 |
|---|---|---|
| `len(x)` | int | 列表/字典/字符串长度 |
| `append(list, v)` | void | 追加 |
| `remove(list, i)` | void | 按下标删除 |
| `remove_value(list, v)` | bool | 按值删除第一个匹配 |
| `set_at(list, i, v)` | void | 赋值 |
| `clear(list)` | void | 清空 |
| `sort(list)` | void | 按字符串升序原地排序 |
| `reverse(list)` | void | 原地反转 |
| `index_of_value(list, v)` | int | 找不到返回 `-1` |
| `sum(list)` | float | 数值求和 |

### 7.2 字典

| 签名 | 返回 |
|---|---|
| `put(map, k, v)` | void |
| `keys(map)` | list |
| `has(map, k)` | bool |

### 7.3 字符串

`upper lower trim contains index_of substring replace split join`
`regex_match regex_find regex_all regex_replace`
`url_encode url_decode`

### 7.4 类型转换与杂项

`str int num random now now_ms format_date parse_date date_part`
`json_get json_list`
`log http_timeout`

### 7.5 平台能力

`permission(name) notify(title, text) notify(title, text, page) pick_image() take_photo() is_dark() t(key)`

- 前四个会**阻塞**（等用户操作），所在事件处理器自动在后台线程执行（§11.3）
- `permission` 的参数必须是字面量；编译器据此往 manifest 写 `<uses-permission>`
- `notify` 的第三个参数是点击通知后要跳转的**页面名**（必须是字面量且已存在），
  点击通知会带 `mobph_page` extra 打开 App；App 已在运行时走 `onNewIntent`

### 7.6 设备与存储

| 签名 | 返回 | 说明 |
|---|---|---|
| `save_json(name, value)` | bool | 把列表/字典/对象/标量写成 JSON 文件（应用私有目录） |
| `load_list(name)` | list | 读 JSON 数组；文件不存在或格式错误返回空列表 |
| `load_map(name)` | map | 读 JSON 对象；同上返回空字典 |
| `vibrate(ms)` | void | 震动；自动申请 `VIBRATE` 权限 |
| `clipboard_copy(text)` | void | 写剪贴板 |
| `clipboard_paste()` | string | 读剪贴板，空则 `""` |
| `open_url(url)` | void | 用系统浏览器打开 |
| `share(text)` | void | 弹系统分享面板 |

序列化规则：`type` 对象通过生成的 `toMap()` 展开成字典；列表/字典递归处理；
标量按 JSON 原生类型写出。**读回来时对象变成字典**，用 `cfg["theme"]` 取字段，
而不是 `cfg.theme`。


## 8. 组件

### 8.1 组件集合

容器：`column` `row` `card` `grid`（格子布局）`tabbar`（底部导航，子节点只能是 `tab`）
叶子：`text` `button` `input` `image` `switch` `checkbox` `divider` `spacer` `tab`

`for` 也算容器。

```
grid columns 3
  card
    text "A"
  card
    text "B"

tabbar fill #FFFFFF height 56
  tab "首页" go Home
  tab "待办" go ListPage
```

- `grid`：`columns` 决定列数，子组件按 `weight`（默认 1）分列宽；
  子组件的 `width` 不生效（由列权重决定），`height` 照常
- `tabbar`：横向等分，`fill`/`color`/`textColor` 分别是栏底色、未选中文字色、
  选中文字色；当前页由页面名自动高亮
- `tab`：`go` 必须是已存在的页面名（写错是编译错误），点击直接切页；
  `tab` 只能出现在 `tabbar` 里

### 8.2 属性

通用：`fill` `width` `height` `margin` `padding` `radius` `border` `borderColor`
`weight` `align` `gravity` `bold` `size` `color` `scale` `lines` `hintColor` `visibility`

组件专有：`text`（首参）、`placeholder`、`bind`、`src`、`password`、`checked`、`enabled`、`thickness`、`shadow`

属性白名单在 `compiler/sema/rules.py`（**每个白名单属性都必须真的改变生成的 Java**，
`tests/test_codegen.py` 会逐个校验）。

- `align` ∈ `left | center | right`（`gravity` 同义）
- `scale` ∈ `fit | crop | stretch | center`（仅 `image`）
- `width`/`height`：数字（dp）、`100%`（匹配父）、`-1`/`-2`（match/wrap）
- 颜色：`#RGB` `#ARGB` `#RRGGBB` `#AARRGGBB`

### 8.3 事件

`tapped` `longpress` `changed` `focus` `blur` `appear` `disappear`

事件表同样在 `rules.py`，并有与属性同样的"必须影响生成代码"校验。

### 8.4 `for` 组件

```
for item in items
  card
    text "{item}"
```

- `item` 是行作用域变量，可被该行内的模板与事件使用
- 行内控件的事件通过 `value` 拿到当前行元素
- 渲染是**增量**的：相同前缀就地更新、尾部按需增删（§11.2）

### 8.5 定时器

任何组件都可以挂 `every`（周期，毫秒）或 `after`（延时一次，毫秒），
并用 `when tick` 接收：

```
text "{clock}" every 1000
  when tick
    set clock = now()
```

- `every` 与 `after` 同时写时只有 `every` 生效
- `when tick` **必须**配 `every` 或 `after`，否则编译报错
- 定时器在**切换页面时全部取消**（定时器属于当前页面）
- 处理器里抛出的异常被吞掉，不会中断后续计时
- 用的是主线程 `Handler`，所以处理器可以直接改 UI 变量

### 8.6 下拉刷新

页面可以声明 `when refresh`，此时页面根容器换成手写的手势容器
（不依赖 androidx 的 SwipeRefreshLayout）：从顶部下拉超过约 110dp 触发。

```
page Home
  when refresh
    set items = load_list("feed.json")

  column
    for it in items
      text "{it}"
```

- 页面级事件**只有** `refresh`，写别的事件会编译报错
- 该手势只响应"列表在顶部时继续下拉"，正常滚动不受影响

## 9. 模块系统

- `import "相对路径.mob"`：路径相对**当前文件**目录解析；重复导入自动去重
- 被 import 的文件称为**模块**，不需要平台前缀，不能单独编译
- 模块可用 `page` / `fun` / `type` / `strings` / `import`
- **默认私有**：模块里的 `fun`/`type` 必须用 `export` 导出才能被其它文件使用
- 主文件的符号天然全局可见
- **跨模块重名是编译错误**
- `page` 总是可见（UI 页面没有私有概念）
- 模块里的 `type` 与 `strings` 会合并进主程序；同名 `strings` 键以先定义者为准
- 诊断定位到真实文件与行号

### 9.1 命名空间（别名）

```
import "modules/util.mob" as util

set a = util.greeting("mobph")     // 限定调用
```

- `as` 后是别名，只影响**书写**，不改变可见性（仍然要求 `export`）
- 限定调用会校验两件事：别名存在、该函数确实来自那个模块；
  用 A 模块的别名调 B 模块的函数会报 `'add' 不在模块 'util' 里`
- 解析后限定调用被改写成裸函数名，运行时没有任何额外开销
- 同一模块可以既带别名又直接 `import`（后者不加 `as`）

## 10. 语义检查清单

编译期必须报错的（不完整清单，权威列表见 `checker.py`）：

- 未定义的变量、函数、页面、字段、类型
- 关键字/Java 保留字作变量名
- 内置函数参数个数不符、用户函数参数个数不符
- 把 `void` 表达式赋给变量
- 私有符号跨文件使用、跨模块重名
- 属性/事件不在白名单、`align`/`scale` 取值非法
- `permission` 参数不是字面量
- 模块缺少平台前缀却被当主文件编译

## 11. 运行时语义

### 11.1 持久化

- 所有**全局变量**自动持久化到 `SharedPreferences`（每个变量一个 key，类型化存取）
- 局部变量（函数体、循环、catch）不持久化
- **`type` 对象变量不持久化**（重启回到零值）
- 写入时机：`set` 之后立即写（异步落盘由系统保证）

### 11.2 渲染

- `set` 会让该变量标记为 dirty，随后触发一次文本重渲染
- 文本重渲染只更新内容变化的 `TextView`，不重建视图
- `for` 列表：列表变量没变则完全不碰；变了则算相同前缀，前缀就地刷新、尾部增删
- 切页面：整页重建，滚动位置重置

### 11.3 线程

- 事件处理器默认在 UI 线程同步执行
- 出现阻塞内置函数（`permission` / `pick_image` / `take_photo` / 网络请求）时，
  整个处理器自动改为后台线程执行，UI 更新回到 UI 线程
- 处理器内的未捕获异常被兜住并 `toast` 出来，不崩溃

### 11.4 导航与退出

- 页面栈由 `goto` 与系统返回键维护；返回键在首页时退出 App
- 切页动画不做（保持简单可预测）

### 11.5 目标平台

当前只有 `android` 后端；其它平台前缀会被接受但拒绝编译。

## 12. 版本与兼容

- 语言版本 `MAJOR.MINOR`，与规范同号
- **MAJOR**：破坏性变更（关键字、语义、诊断是否报错的改变）
- **MINOR**：新增内置函数、新增属性/事件、新增平台
- 编译产物 `versionCode`/`versionName` 与应用版本无关，由 CLI 参数控制

## 13. 一致性测试

`tests/conformance/` 下每个 `.mob` 文件是一个用例，首行声明期望：

```
// expect: ok
// expect error: 私有
```

- `expect: ok`：必须通过语义检查，并且能生成 Java
- `expect error: <子串>`：必须产生至少一条包含该子串的错误诊断

运行：

```powershell
python -m unittest mobph.tests.test_conformance
```

一致性用例覆盖**语言行为**（什么该接受、什么该拒绝），与面向实现的单元测试互补。
新增语言特性时必须同时新增一致性用例——这是本文档的"可执行部分"。
