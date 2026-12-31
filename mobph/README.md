# Mobph

一门为 Android 而生的极简编程语言：写 `.mob`，直接编译成可安装的 APK。
编译器纯 Python，零第三方依赖。

## 快速开始

```powershell
# 环境：JDK 17+、Android SDK（ANDROID_HOME 或默认 %LOCALAPPDATA%\Android\Sdk）
python -m mobph check  examples/hello.mob          # 语义检查
python -m mobph parse  examples/hello.mob          # 打印 AST
python -m mobph tokens examples/hello.mob          # 打印 token
python -m mobph build app examples/hello.mob `
    -o dist/hello.apk --version-name 1.0.0 --version-code 1
```

想看全部能力就编译 `examples/demo.mob`：多文件（`demo/helpers.mob` + `demo/pages.mob`）、
6 个页面、覆盖所有组件 / 属性 / 事件 / 内置函数。

```powershell
python -m mobph build app examples/demo.mob -o dist/mobph-demo.apk
adb install -r dist/mobph-demo.apk
```

## 语法总览

文件第一行必须是平台前缀 + app 定义（目前只有 android 后端可用）：

```
android app "MyApp"
  title "我的应用"
  icon  "assets/icon.png"
```

```
page Home
  column fill #F2F2F7 padding 16
    text "你好" size 24 bold color #111 align center
    button "点我" fill #007AFF textColor #FFF radius 8 padding 12
      when tapped
        toast "被点了"
```

### 语句

| 语句 | 例子 |
|---|---|
| 赋值 | `set count = count + 1` |
| 提示 | `toast "共 {count} 条"` |
| 跳转 | `goto Detail` |
| 条件 | `if count > 3` / `else` |
| 计数循环 | `repeat 3` |
| 遍历 | `for item in items` |
| 条件循环 | `while i < 10` |
| 异常处理 | `try` / `catch err` |

### 错误处理

```
try
  set data = await get "https://example.com/a.json"
  set quote = json_get(data, "hitokoto")
  toast "拿到：{quote}"
catch err
  toast "失败了：{err}"
```

- `err` 是错误信息（字符串），只在 `catch` 块内可见；不能与已有变量重名
- 网络请求失败（连不上、HTTP 非 2xx）现在会**抛异常**，所以可以用 `catch` 捕获；
  不捕获时由事件处理器统一兜底，弹「错误: …」而不是闪退
- 除零、越界等运行时错误同样可以被 `catch` 接住

### 页面与返回键

`goto Detail` 会压入页面历史；系统返回键回到上一页，历史为空时才退出 App。
同一页面重复 `goto` 不会重复压栈。

### 类型

`int` / `float` / `string` / `bool` / `list` / `map` / `any`（动态值），
外加**用户自定义类型**（见下节）。

- 带小数点的字面量是 `float`：`set price = 9.9`
- `int` 与 `int` 相除仍是 `int`（`7 / 2` 得 `3`）；要小数请写 `7 / 2.0` 或用 `num()`
- 任一侧是 `float` 的算术运算结果是 `float`；任一侧是 `string` 的 `+` 是字符串拼接
- 显示 `float` 时会去掉多余的 `.0`（`9.899999` 显示为 `9.899999`，`3.0` 显示为 `3`）
- 变量类型自动推导，不需要声明

### 自定义类型

```
type Order
  id string
  amount float
  paid bool

page Home
  column
    text "{line}"
    button "下单"
      when tapped
        set o = Order { id: "A1001", amount: 99.5, paid: false }
        set o.amount = o.amount * 2      // 改字段
        set line = o.id + " / " + str(o.amount)
```

- 字段必须声明类型：内置类型，或另一个已声明的 type（可以嵌套）
- 对象字面量 `Type { 字段: 值, ... }`，没写的字段用类型默认值
- `o.field` 读、`set o.field = ...` 写；字段类型参与推导
  （`o.amount` 是 float，`o.amount * 2` 也是 float）
- 对象可以放进列表：`for od in orders` 之后 `od.id` 会自动按字段归属做类型转换
- 打印对象得到 `Order{id=A1001, amount=199.0, paid=true}`
- 编译结果是 `MainActivity` 里的嵌套静态类 `MO_Order` + `__objOrder("id", 值, ...)` 工厂
- **对象变量不做持久化**（重启回到默认值）；要存就拆成字段存


### 列表

```
set items = [1, 2, 3]          // 列表字面量
set first = items[0]           // 下标（越界返回 ""）
set_at(items, 0, 9)            // 按下标写
set n = len(items)
```

`items[0]` 的类型是 `any`：它能赋值、能拼进字符串、能参与算术（自动转数字）。

### 字典

```
set person = {"name": "小明", "age": 18}
set name = person["name"]        // 取值（键不存在返回 ""）
put(person, "city", "北京")       // 写入
set has_city = has(person, "city")
set ks = keys(person)            // 键列表
```

- 字典字面量用 `{ "键": 值 }`，键统一按字符串处理
- `m["键"]` 和 `l[0]` 是同一套下标语法，运行时按数据类型分派
- 字典按 JSON 持久化，键值都是字符串/数字等简单类型

### 多语言

```
strings zh
  hello "你好"
strings en
  hello "Hello"

page Home
  column
    text "{greeting}"
      set greeting = t("hello")
```

- 按系统语言取文案；没有对应语言时用**第一个声明的语言**，再没有就返回键名本身
- 键必须存在于至少一种语言里（否则编译报错）
- `button "{label}"` 支持模板，按钮文案也能跟着语言变

### 暗色模式

`is_dark()` 跟随系统深色/浅色模式：

```
if is_dark()
  set bg = "#1C1C1E"
else
  set bg = "#FFFFFF"
```

配合 `image src "{photo}"` 这类动态属性，可以做出跟随主题的界面。

### 内置函数

| 函数 | 返回 | 说明 |
|---|---|---|
| `len(x)` | int | 列表元素个数 / 字符串长度 |
| `append(list, x)` | void | 追加 |
| `remove(list, i)` | void | 按下标删除 |
| `set_at(list, i, x)` | void | 按下标写入 |
| `clear(list)` | void | 清空 |
| `json_get(json, "a.b.0.c")` | string | 取 JSON 字段；路径不存在或 JSON 非法返回 `""` |
| `json_list(json, "a.0.b")` | list | 取 JSON 数组；路径为 `""` 表示取整个文档。每个元素转成字符串 |
| `str(x)` | string | 转字符串（`float` 去掉多余 `.0`） |
| `int(x)` | int | 转整数（截断） |
| `num(x)` | float | 转小数 |
| `upper(s)` / `lower(s)` | string | 大小写 |
| `trim(s)` | string | 去首尾空白 |
| `contains(s, sub)` | bool | 是否包含 |
| `index_of(s, sub)` | int | 子串位置，找不到返回 `-1` |
| `substring(s, start, len)` | string | 截取（越界自动收敛） |
| `replace(s, a, b)` | string | 替换全部 |
| `split(s, sep)` | list | 按分隔符切分（`sep` 是纯文本，不是正则） |
| `join(list, sep)` | string | 拼接 |
| `regex_match(s, pat)` | bool | 是否有匹配（`java.util.regex` 语法） |
| `regex_find(s, pat)` | string | 第一个匹配，没有返回 `""` |
| `regex_all(s, pat)` | list | 所有匹配 |
| `regex_replace(s, pat, r)` | string | 正则替换（`$1` 引用分组） |
| `sort(list)` | void | 按字符串升序排序（原地） |
| `reverse(list)` | void | 反转（原地） |
| `index_of_value(list, x)` | int | 查找元素位置，没有返回 `-1` |
| `sum(list)` | float | 数值求和 |
| `write_file(name, text)` | bool | 写应用私有文件 |
| `read_file(name)` | string | 读应用私有文件（不存在返回 `""`） |
| `delete_file(name)` | bool | 删除文件 |
| `now_ms()` | float | 当前时间戳（毫秒） |
| `format_date(ms, "yyyy-MM-dd")` | string | 格式化时间戳 |
| `parse_date(s, fmt)` | float | 解析时间，失败返回 `0` |
| `date_part(ms, "year")` | int | 取年/月/日/时/分/秒/星期 |
| `url_encode(s)` / `url_decode(s)` | string | URL 转义 |
| `http_timeout(ms)` | void | 设置网络超时（默认 10000ms） |
| `save_json(name, value)` | bool | 把列表/字典/对象写成 JSON 文件（结构化持久化） |
| `load_list(name)` | list | 读 JSON 数组，失败返回空列表 |
| `load_map(name)` | map | 读 JSON 对象，失败返回空字典 |
| `vibrate(ms)` | void | 震动（自动加 VIBRATE 权限） |
| `clipboard_copy(text)` | void | 写剪贴板 |
| `clipboard_paste()` | string | 读剪贴板 |
| `open_url(url)` | void | 系统浏览器打开 |
| `share(text)` | void | 系统分享面板 |
| `random(n)` | int | `0` 到 `n-1` 的随机整数 |
| `now()` | string | 当前时间 `yyyy-MM-dd HH:mm:ss` |
| `permission("camera")` | bool | 检查/申请权限，返回是否拿到 |
| `notify(title, text)` | void | 发一条系统通知 |
| `pick_image()` | string | 打开相册选图，返回 `content://` 地址（取消返回 `""`） |
| `take_photo()` | string | 调相机拍一张，返回应用私有目录的 `file://` 地址（取消返回 `""`） |
| `put(map, k, v)` | void | 字典写入 |
| `keys(map)` | list | 字典的所有键 |
| `has(map, k)` | bool | 字典是否有这个键 |
| `t("key")` | string | 按系统语言取文案 |
| `is_dark()` | bool | 系统是否深色模式 |
| `log(x)` | void | 输出调试日志（logcat 标签 `Mobph`） |

### 系统能力

```
set ok = permission("camera")        // camera / storage / location / microphone / notification
if ok
  set photo = pick_image()           // 相册
  set shot  = take_photo()           // 相机
  notify("Mobph", "选好了")
```

- `permission(...)`、`pick_image()`、`take_photo()` 会阻塞等用户操作，
  所在事件处理器**自动跑在后台线程**，不会卡 UI
- 参数必须是字符串字面量（编译器据此往 `AndroidManifest.xml` 里自动写 `<uses-permission>`）
- `notify(...)` 在 Android 8+ 自动建通知渠道；13+ 需要 `permission("notification")`
- `image src "{photo}"` 支持动态图片源：变量变化时自动按 URL、`content://` 或 `file://` 重新取图
- `take_photo()` 返回的是**缩略图**（存到应用私有目录的 PNG）。完整原图需要
  FileProvider 或第三方依赖，目前不做——这一点是已知限制

### 函数

参数与返回类型自动推导，不需要写类型：

```
fun add(a, b)
  return a + b

fun sum_to(n)
  set total = 0        // 局部变量：只在这个函数里存在
  set i = 0
  while i < n
    set i = i + 1
    set total = total + i
  return total
```

- 函数里 `set` 出来的名字是**真正的局部变量**（Java 局部变量），不写 SharedPreferences，递归安全
- 只有页面上定义的变量才是全局变量，函数里给它赋值仍然会走持久化

### 网络

`await get "url"` / `await post "url" body ...` 只能写在事件处理器里，处理器会自动异步化：

```
button "查天气"
  when tapped
    set data = await get "https://v1.hitokoto.cn/"
    set quote = json_get(data, "hitokoto")
    toast "{quote}"
```

带请求体与请求头：

```
set payload = "{\"user\":\"a\"}"
set resp = await post "https://example.com/login" body payload
  header "Content-Type" "application/json"
  header "Authorization" "Bearer xxx"
```

（实际书写时整条语句在同一行，`header` 可重复多次。）

- `post` 默认 `Content-Type: application/json; charset=utf-8`（自己写 `header` 可覆盖）
- 非 2xx 响应会抛异常，可用 `try/catch` 接住；异常信息里带 HTTP 状态码和响应体片段
- 请求体是字符串；要发 JSON 就自己拼好或用 `json_get` 之外的方式构造

### 模块化

主文件用 `import` 拆分成多个文件，被 import 的文件**不需要平台前缀**，
只能放 `page` / `fun` / `type` / `strings` / `import`，且不能单独编译：

```
// main.mob
android app "Shop"
  title "商店"

import "modules/util.mob"

page Home
  column
    text "{message}"
```

```
// modules/util.mob
export fun greeting(name)
  return "你好，" + name
```

- **默认私有**：模块里的 `fun` / `type` 不写 `export` 时只有本模块能用，
  外部调用会得到明确报错（`'stars' 在模块 helpers.mob 里是私有的…`）
- `export fun` / `export type` 导出后外部才能用；主文件里的符号天然全局可见
- 导出的函数可以调用本模块的私有函数（这是常用的模块内部封装）
- **跨模块重名会报错**（`符号 'dup' 在 a.mob 和 b.mob 里重复定义`）
- 可以起别名做限定调用，编译器会校验函数真的来自那个模块：

```
import "modules/util.mob" as util

set msg = util.greeting("mobph")
```

- 路径相对**当前文件**所在目录解析；循环 import 自动去重
- 诊断信息会指回真正出错的文件与行号（不是主文件的行号）
- `examples/import_demo.mob` + `examples/modules/` 是可直接编译的例子

### 变量

所有变量自动持久化（SharedPreferences），**不需要写任何存取代码**；
文本里写 `{变量名}` 会自动刷新。列表按 JSON 存储。

`value` 是事件处理器里的内置值：`when changed` 时是输入框的新内容，
`when tapped` 且控件在 `for` 循环里时是当前行。它不能用作变量名。

变量名不能是 Mobph 关键字（`text`、`button`…）或 Java 关键字（`class`、`int`…），
否则拿到的是一条明确的编译错误，而不是 Java 编译失败。

### 刷新行为

每次 `set` 只重渲染文本和**数据真的变了的** `for` 列表：

- 列表变量没变 → 完全不碰（别的变量更新不会让输入框丢焦点）
- 列表变了 → **增量更新**：先算出与旧数据的相同前缀，前缀内的行就地更新文本，
  尾部多出来的行删掉，只给新增的元素创建视图（追加一条 = O(1) 而不是 O(n)）
- 切页面 → 整块重建

行内控件的事件按索引读当前行数据，所以复用后点到的仍是正确的那一行。

## 组件与属性

| 组件 | 属性 |
|---|---|
| `column` / `row` | fill padding margin width height weight align |
| `card` | fill padding margin width height weight radius shadow border borderColor |
| `text` | color size bold margin padding width height weight align lines |
| `button` | fill textColor radius padding margin width height size weight align bold |
| `input` | fill textColor hintColor radius padding margin width height size placeholder bind password weight |
| `image` | src width height radius margin padding scale weight |
| `switch` / `checkbox` | bind color margin width height weight |
| `divider` | color thickness margin width height |
| `spacer` | weight width height |
| `grid` | columns fill padding margin width height weight align |
| `tabbar` | fill color textColor height margin borderColor size bold |
| `tab` | go color textColor size bold |

网格与底部导航：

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

- `grid` 的列宽由子组件 `weight`（默认 1）分配；`tab` 的 `go` 必须是已存在页面，写错会编译报错
- `tabbar` 会自动高亮当前页（按页面名匹配）

## 定时器与下拉刷新

任何组件都能挂定时器（`every` 周期 / `after` 一次），`when tick` 接收：

```
text "{clock}" every 1000
  when tick
    set clock = now()

text "两秒后提示" size 1 after 2000
  when tick
    toast "两秒到了"
```

页面可以声明下拉刷新（手写手势，不依赖 androidx）：

```
page Home
  when refresh
    set items = load_list("feed.json")

  column
    for it in items
      text "{it}"
```

通知点击跳页：`notify("标题", "内容", "Second")` —— 点通知直接打开 Second 页面。

- 颜色：`#RGB` / `#RRGGBB` / `#AARRGGBB`
- `width` / `height`：数字（dp）或 `100%`（填满）。要按比例分配请用 `weight`
- `align`：`left` `start` `center` `middle` `right` `end` `top` `bottom`
- `image` 的 `src` 必须是 `http://` 或 `https://` 地址（后台下载 + 内存缓存），`scale` 为 `fit` / `center` / `crop`

## 事件

每个组件只能用自己支持的事件（用错会编译报错，不会静默失效）：

| 组件 | 事件 |
|---|---|
| `button` | tapped longpress focus blur appear disappear |
| `input` | changed focus blur appear disappear |
| `switch` / `checkbox` | changed focus blur appear disappear |
| `column` / `row` / `card` / `text` / `image` | tapped longpress appear disappear |
| `divider` / `spacer` | appear disappear |

`appear` / `disappear` 依赖视图的挂载生命周期，列表重建时也会触发。

## 版本与发布

```powershell
# 日常调试（用仓库内的 debug.keystore）
python -m mobph build app examples/hello.mob -o build/hello.apk

# 正式发布：自己的 keystore + R8 混淆压缩
python -m mobph build app examples/hello.mob -o build/hello-release.apk `
    --version-name 1.2.0 --version-code 3 `
    --keystore C:\keys\release.jks --ks-pass 你的口令 `
    --ks-alias release --key-pass 私钥口令 --minify
```

- `versionCode` 每次发版必须递增（Android 用它在覆盖安装时判断新旧）
- 不传 `--keystore` 时会用内置 `debug.keystore` 并在日志里提示
- `--minify` 用 R8（Android SDK 里 d8.jar 自带）做混淆 + 优化 + 去调试信息，
  自动生成 keep 规则保住 `MainActivity`；实测 dex 体积约减少 10%
  （注意：keep 规则必须整体保留 `MainActivity` 的成员。只保留生命周期方法时，
  R8 会把 `build_*`、监听器当成不可达删掉，编出一个只剩 4 个空方法的坏包——
  `tests/test_build.py` 里有 dexdump 断言守着这条线）
- 运行时日志用 `log(x)`，在 `adb logcat -s Mobph` 里看

## 测试

```powershell
$env:PYTHONPATH='C:\Mobph'
python -m unittest mobph.tests.test_lexer mobph.tests.test_parser `
    mobph.tests.test_sema mobph.tests.test_codegen mobph.tests.test_lang `
    mobph.tests.test_conformance mobph.tests.test_complete `
    mobph.tests.test_editor_web mobph.tests.test_build
```

- **`SPEC.md`** 是语言的规范性文档（语法 EBNF、类型规则、内置函数、运行时语义、
  版本策略）。README 面向使用，SPEC 面向实现与精确语义
- `test_conformance.py`：**语言一致性测试**——`tests/conformance/*.mob` 里每个
  用例首行声明 `// expect: ok` 或 `// expect error: <诊断子串>`，覆盖"什么该接受、
  什么该拒绝"。新增语言特性必须同时加用例（SPEC §13）
- `test_complete.py`：编辑器补全的行为测试（组件/属性/事件/变量/页面/字段/字符串键）

- `test_codegen.py`：**每个白名单属性 / 事件都必须真的改变生成的 Java**，
  抓"声明了但没实现"的静默失效；另有一条**指纹测试**比对 `examples/lang.mob`
  生成的整份 Java（改动 codegen 后确认无误再把测试里的 `GOLDEN_SHA` 更新为新值）
- `test_lang.py`：每个内置函数、每种表达式/语句都必须生成预期 Java；
  语义层与代码生成层的内置函数表必须完全一致
- `test_build.py`：把 `examples/` 里每个示例真的交给 javac 编译（无 SDK 自动跳过），
  抓"生成的 Java 编译不过"；另有模块可见性测试（私有符号不能跨文件用、
  跨模块重名要报错）和发布构建测试（R8 + 自建 keystore + dexdump 验证 dex 没被删空）

当前规模：**173 个单元测试 + 13 个构建测试**，全部通过。

## 编辑器集成

```powershell
python -m mobph complete examples/demo.mob --line 33 --col 12
# column	widget
# text	widget
# set	keyword
```

输出每行 `候选<TAB>类别`（`widget` / `prop` / `event` / `keyword` / `var` /
`page` / `type` / `function` / `builtin` / `strings` / `field`），
按当前行的缩进与上文推断上下文（`goto ` 给页面、`when ` 给事件、
`set o.` 给该类型的字段、表达式位置给变量+函数+内置）。
补全不依赖编译成功，语法没写完的文件也能用。

## 目录结构

```
mobph/
├─ cli.py                命令行入口
├─ compiler/
│  ├─ lexer/             缩进感知词法分析
│  ├─ parser/            递归下降语法 + 表达式 AST
│  ├─ sema/              语义检查（rules.py 是声明式规则表）
│  ├─ ir/                AST → IR
│  └─ codegen/           IR → Java / AndroidManifest.xml
├─ backends/             javac / d8 / aapt2 / apksigner 流水线
├─ examples/             可编译的示例
└─ tests/                单元测试 + 生成代码回归 + Java 编译冒烟
```
