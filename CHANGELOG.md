# 更新记录

本项目遵循[语义化版本](https://semver.org/lang/zh-CN/)：
破坏语言表面（关键字、语义、原本报错的不再报错）升 **MAJOR**，
新增内置函数/组件/属性升 **MINOR**，纯修复升 **PATCH**。

## 1.10.0

桌面编辑器改为 HTML/WebView2 界面（保留 Tkinter 回退），补齐首次启动、环境补全与构建反馈。

### 编辑器

- **HTML/WebView2 界面**：编辑器前端使用 HTML/CSS/JS + CodeMirror 5，
  桌面壳使用 pywebview / WebView2；Windows 安装包已内置，旧版 Tk 编辑器继续作为回退
  （`MOBPH_EDITOR_TK=1` 可强制使用）
- **首次欢迎页**：最近文件/项目、示例、环境状态；缺少 JDK 17+ / Android SDK 时
  可一键运行 `mobph doctor --install`，安装日志实时显示
- **操作逻辑重做**：多标签页、文件树（懒加载）、菜单栏、编辑器/文件树/标签页右键菜单、
  命令面板（`Ctrl+Shift+P`）、查找/替换、未保存提示、新建/重命名/删除/另存为
- **构建与诊断反馈**：`F5` 检查、`F7` 构建、`F8` 安装；输出实时流式显示；
  问题面板与编辑器行标记联动，点击跳到出错行列；构建成功/失败有明确通知，
  成功通知可直接打开 APK 所在目录或安装到手机
- **界面**：深/浅色主题、简体中文/English、字号缩放；界面可在 900px 宽窗口下使用
- **插件兼容**：保留命令、代码片段、补全词、关键字高亮和保存钩子；
  为旧版 Tk 文本 API 提供常用兼容层（`get` / `insert` / `delete` / `index` 等）
- **子进程修复**：新的编辑器（以及旧版 Tk 回退）启动构建/检查时改用同目录的
  `python.exe`，强制 UTF-8 输出；避免由 `pythonw.exe` 启动时构建日志与 APK 构建异常
- **文件对话框**：使用独立 Tk 进程显示系统打开/保存/选择文件夹对话框，
  避免在 WebView2 的 JS API 线程里直接调用 WinForms 对话框

### 安装与依赖

- `mobph edit` 默认尝试 HTML 编辑器；pywebview 或 WebView2 不可用时自动回退 Tkinter
- 源码安装可执行 `pip install -e ".[editor]"` 安装可选依赖 `pywebview>=6.0`
- Windows Setup 1.10.0 内置 Python、Tk 与 pywebview/pythonnet；WebView2 运行时缺失时回退 Tkinter
- 更新安装包说明与编辑器截图

## 1.9.0

桌面编辑器、环境自动安装、Windows 右键集成。

### 桌面编辑器（`mobph edit`）

零第三方依赖（Python + Tkinter）：

- **语法高亮**：注释/字符串/模板变量/数字/颜色/关键字/组件/属性/事件/类型/运算符，
  关键字表直接取自编译器常量，不维护第二份
- **补全**：`Ctrl+Space`，与 `mobph complete` 同一套上下文推断
- 行号、当前行高亮、自动缩进（回车按块结构缩进）、`Ctrl+/` 切换注释、
  `Ctrl+Alt+L` 按 2 空格规则重新缩进、`Ctrl+F` 查找、字号缩放
- **问题面板**：`F5` 跑 `mobph check`，逐条列出并双击跳到出错行列
- **一键构建**：`F7` 构建 APK、`F8` `adb install` 到手机，输出实时打进日志面板
- 左侧项目 `.mob` 文件树、右键菜单（编辑操作 + 检查/构建/安装 + 插件片段）
- **插件**：`~/.mobph/plugins/*.py` 与 `<项目>/.mobph/plugins/*.py`，
  `setup(api)` 里可 `register_command` / `add_snippet` / `add_keywords` /
  `add_completions` / `on_save`；插件出错只影响自己
- 自带示例插件 `mobph/editor/example_plugin.py`（统计、插入页面骨架）

### 环境自动安装（`mobph doctor`）

- `mobph doctor`：检查 Python / JDK 17+ / Android SDK / build-tools / platform / adb
- `mobph doctor --install`：自动下载 Temurin JDK 与 Android cmdline-tools 到
  `~/.mobph`，再用 `sdkmanager` 装 `platform-tools`、`platforms;android-34`、
  `build-tools;34.0.0`。**不需要管理员权限，不改系统环境变量**
- 路径写入 `~/.mobph/config.json`，编译器的 JDK/SDK 探测会读这个文件
- 编辑器启动时若发现环境缺失，会弹窗询问是否自动安装，进度打在输出面板

### Windows 集成

- `mobph setup-assoc` 现在会注册打开命令（之前只注册了图标和类型，双击没反应）：
  双击 `.mob` 用编辑器打开（`pythonw`，不弹黑框）
- 右键菜单：**用 Mobph 编辑器打开 / 用 Mobph 检查语法 / 用 Mobph 构建 APK**
- 注销：`mobph setup-assoc --uninstall`

### 其它

- 新增 `mobph/editor/screenshot.py`：用 Win32 `PrintWindow` 把编辑器窗口渲染成 PNG
  （只读该窗口自己的绘制结果，不截屏幕，适合写文档）
- 编辑器测试 16 个（高亮规则、偏移换算、插件加载与容错、Tk 界面冒烟）

## 1.8.0

首个公开版本。语言、编译器、工具链与演示 App 一起发布。

### 语言

- 类型：`int` `float` `string` `bool` `list` `map` `any`，编译期自动推导
- 用户自定义类型：`type` + 带类型字段（可嵌套）+ 对象字面量 `Order { id: "A1" }`
  + 字段读写 `o.amount` / `set o.amount = ...` + 自动 `toString`
- 语句：`set` / `toast` / `goto` / `if` `else` / `repeat` / `for` / `while` / `try` `catch` / `return`
- 函数：参数与返回类型自动推导、真 Java 局部变量、递归安全
- 模块：`import` + `export` + 默认私有 + 跨模块重名检测 + `as 别名` 限定调用
- 字符串模板 `"{var}"`；事件内特殊变量 `value`（行元素 / 输入值）

### 标准库（38 个内置函数）

- 列表：`len` `append` `remove` `remove_value` `set_at` `clear` `sort` `reverse` `index_of_value` `sum`
- 字典：`put` `keys` `has`
- 字符串：`upper` `lower` `trim` `contains` `index_of` `substring` `replace` `split` `join` `url_encode` `url_decode`
- 正则：`regex_match` `regex_find` `regex_all` `regex_replace`
- JSON：`json_get` `json_list` `save_json` `load_list` `load_map`（对象自动 `toMap`）
- 文件：`write_file` `read_file` `delete_file`（应用私有目录）
- 日期：`now` `now_ms` `format_date` `parse_date` `date_part`
- 网络：`get` / `post ... body ... header ...`、`await`、`http_timeout`
- 平台：`permission` `notify`（可点击跳页）`pick_image` `take_photo` `is_dark` `t` `vibrate` `clipboard_copy` `clipboard_paste` `open_url` `share` `log` `random` `str` `int` `num`

### UI

- 容器：`column` `row` `card` `grid`（列权重）`scroll` `tabbar`（`tab` 子节点）
- 控件：`text` `button` `input` `image`（网络/本地/动态源）`switch` `checkbox` `divider` `spacer`
- 属性：颜色（`#RGB`/`#ARGB`/`#RRGGBB`/`#AARRGGBB`）、圆角、边框、阴影、内距/外距、
  宽高（含 `100%`）、`weight`、对齐、字号、加粗、行数、`bind`、`placeholder`、`password`、`scale`
- 事件：`tapped` `longpress` `changed` `focus` `blur` `appear` `disappear` `tick`
- 定时器：`every`（周期）/ `after`（一次）+ `when tick`，切页自动取消
- 下拉刷新：页面级 `when refresh`，手写手势容器（不依赖 androidx）
- 渲染：脏标记 + 文本增量更新 + 列表相同前缀复用（追加 O(1)）
- 导航：`goto` + 返回栈 + 底部导航栏自动高亮当前页

### 工程与工具链

- `mobph check` / `parse` / `tokens` / `complete` / `build`
- 发布：`--version-name` `--version-code` `--keystore` `--ks-pass` `--ks-alias` `--key-pass` `--minify`
- `--minify` 使用 SDK 自带 R8（混淆 + 压缩 + 去调试信息，实测 dex 减少约 10%）
- 诊断带文件名/行/列与源码高亮；模块内联后仍定位到真实文件
- 编辑器补全：`mobph complete <file> --line N --col M` 输出 `候选<TAB>类别`
- 文档：`mobph/README.md`（用户手册）、`mobph/SPEC.md`（语言规范）

### 测试

- 152 个单元测试（词法/语法/语义/代码生成/语言特性/补全）
- 30 个语言一致性用例（`mobph/tests/conformance/`）
- 13 个构建测试：全部示例过 `javac`、完整 APK 流水线、R8 + 自建 keystore、`dexdump` 断言
- golden 指纹保护代码生成；白名单属性/事件逐个校验"声明了就必须真的生成代码"
