<div align="center">

# Mobph

**一门为 Android 而生的声明式编程语言：写 `.mob`，直接编译成可安装的 APK。**

[![CI](https://github.com/STDEgood/Mobph/actions/workflows/ci.yml/badge.svg)](https://github.com/STDEgood/Mobph/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)](pyproject.toml)
[![Version](https://img.shields.io/badge/version-1.10.0-blue.svg)](CHANGELOG.md)

</div>

```mobph
android app "记事本"
  title "记事本"

page Home
  column fill #F2F2F7 padding 16
    set note = ""
    set notes = load_list("notes.json")

    text "记事本" size 26 bold color #111 margin 8

    row
      input "写点什么…" bind note fill #FFFFFF radius 8 padding 10 weight 1
      button "保存" fill #007AFF textColor #FFF radius 8 padding 10
        when tapped
          if trim(note) != ""
            append(notes, trim(note))
            save_json("notes.json", notes)
            set note = ""

    for n in notes
      card fill #FFFFFF radius 8 padding 10 margin 4
        text "{n}" size 15 color #333
```

上面这段就是一个完整的、能装到手机上的 App：输入框、按钮、列表、**文件持久化**（重启后数据还在）。
没有 Activity、没有 Layout XML、没有适配器、没有 gradle 配置。

## 为什么

Android 开发的门槛从来不是 Java/Kotlin 语法，而是**脚手架**：一个清单文件、若干 Activity、
一堆 XML、一个 Adapter，才换来"列表 + 点击"。Mobph 把这一层全砍掉，只留三件事：

| 你写的 | 编译器替你做的 |
|---|---|
| `page` + 组件树 | `Activity` + 视图树 + 事件监听 |
| `set x = ...` | 全局状态 + `SharedPreferences` 持久化 + 增量重渲染 |
| `for item in items` | 列表容器 + 行复用 + 增量更新（相同前缀不重建） |

设计取舍（都是刻意的）：

- **单 Activity**：整个 App 编译成一个 `MainActivity`，页面切换在同一个 Activity 内完成
- **变量即状态**：没有 `setState`、没有 `LiveData`，`set` 之后界面自动跟着变
- **零第三方依赖**：不用 androidx / Jetpack Compose / gradle；只用 `javac` + `d8`/`R8` + `aapt2` + `apksigner`
- **只做 Android**：不追求成为通用语言，把力气花在"移动端应用真正需要什么"上

## 快速开始

环境要求：**Python 3.10+**、**JDK 17+**、**Android SDK**（`ANDROID_HOME` 或默认路径）。

```powershell
git clone https://github.com/STDEgood/Mobph.git
cd Mobph
pip install -e .

mobph check  mobph/examples/hello.mob          # 语义检查
mobph tokens mobph/examples/hello.mob          # 打印 token
mobph parse  mobph/examples/hello.mob          # 打印 AST
mobph complete mobph/examples/demo.mob --line 33   # 编辑器补全候选

mobph build app mobph/examples/hello.mob -o dist/hello.apk
adb install -r dist/hello.apk
```

不装包也能用：在仓库根目录 `python -m mobph ...` 等效。

## 能力

**语言**：`int` `float` `string` `bool` `list` `map` `any` + 用户自定义 `type`（带类型字段、嵌套、自动 `toString`）；
`if/else` `repeat` `for` `while` `try/catch`；函数（参数/返回类型自动推导、真局部变量）；
字符串模板 `"{var}"`；模块化 `import` + `export` + 私有符号 + `as` 别名限定调用；
跨文件重名检测与精确定位诊断。

**UI**：`column` `row` `card` `grid` `scroll` `tabbar` `text` `button` `input` `image` `switch` `checkbox` `divider` `spacer`；
30+ 属性（颜色/圆角/边框/阴影/权重/对齐/等比…）；事件 `tapped` `longpress` `changed` `focus` `blur` `appear` `disappear` `tick`；
页面级 `when refresh`（下拉刷新，手写手势，不依赖 androidx）。

**平台**：网络 GET/POST（含 body、header、超时）、JSON 解析、正则、日期格式化、
文件读写、结构化持久化（`save_json` / `load_list` / `load_map`，对象自动 `toMap`）、
相册选图、相机拍照、通知（可点击跳页）、震动、剪贴板、分享、打开链接、多语言、深色模式。

**工具链**：`check` / `parse` / `tokens` / `complete` / `build` / `doctor` / `edit`；
正式发布支持 `--version-name/--version-code/--keystore/--minify`（R8）；
编译期诊断带行列号与源码高亮，模块内联后仍指回真实文件；
**桌面编辑器**（HTML/WebView2 界面，Tkinter 自动回退）与**环境自动安装**见下节。

| 项 | 结果 |
|---|---|
| 测试 | **173 个单元测试 + 13 个构建测试 + 30 个语言一致性用例** |
| CI | Linux/Windows × Python 3.10/3.12 单元测试 + Linux 完整 APK 构建 |
| 依赖 | 编译器是**纯 Python 标准库**；HTML 编辑器使用可选依赖 `pywebview`，缺失时回退到标准库 Tkinter；构建只用 JDK 与 Android SDK 自带工具 |

## 演示 App

`mobph/examples/demo.mob` 是一个 10 页的完整示例，覆盖上面的全部能力：

```powershell
mobph build app mobph/examples/demo.mob -o dist/mobph-demo.apk --version-name 1.10.0 --version-code 10
adb install -r dist/mobph-demo.apk
```

| 页面 | 演示内容 |
|---|---|
| Home | 多语言切换、计数器、长按归零、深色模式检测 |
| 待办列表 | 列表增量更新、按值删除、**下拉刷新从文件重载** |
| 数据与类型 | 小数/字符串/列表/字典/函数/循环 |
| 自定义类型 | `type Order` / `Person`、对象字面量、改字段、对象打印 |
| 网络 | GET 一言、POST、JSON 数组、`try/catch` |
| 系统能力 | 权限、相册、拍照、通知、深色模式 |
| 标准库 | 正则、排序、日期、URL 编码、文件往返 |
| 设备与存储 | 待办存成 JSON、配置存读、震动、剪贴板、分享、开链接 |
| 布局导航 | 3 列网格、4 列按钮网格、**底部导航栏**、每秒刷新的定时器 |
| 设置 | 开关/勾选/密码框/昵称，全部自动持久化 |

## 桌面编辑器

![Mobph 编辑器](docs/editor.png)

```powershell
mobph edit                    # 打开空编辑器
mobph edit examples/demo.mob  # 直接打开某个文件
```

Windows 安装包内置的是 HTML/WebView2 界面。从源码运行时推荐安装可选编辑器依赖：

```powershell
pip install -e ".[editor]"     # pywebview + WebView2 界面
mobph edit
```

如果没装 pywebview 或系统没有 WebView2 运行时，会自动回退到旧版 Tkinter 编辑器；
也可以用 `MOBPH_EDITOR_TK=1` 强制使用旧编辑器。

- **首次欢迎页**：最近文件/最近项目、示例、环境状态；缺少 JDK 17+ / Android SDK 时
  一键补全环境，安装日志实时显示
- **主流编辑器操作**：多标签页、文件树、菜单栏、编辑器/文件树/标签页右键菜单、
  命令面板（`Ctrl+Shift+P`）、查找/替换、未保存提示、新建/重命名/删除/另存为
- **构建反馈**：`F5` 检查、`F7` 构建 APK、`F8` 安装到手机；输出实时流式显示；
  问题面板和行标记联动，点击跳到出错行列；成功后可直接打开 APK 目录或安装
- **界面**：深/浅色主题、简体中文/English、字号缩放；语法高亮的关键字表直接取自编译器常量
- **补全**：`Ctrl+Space`，与命令行 `mobph complete` 同一套上下文推断
- **插件**：`~/.mobph/plugins/*.py` 与 `<项目>/.mobph/plugins/*.py`，
  支持命令、代码片段、补全词、高亮关键字、保存钩子；插件出错只影响自己

### 插件写法

```python
# ~/.mobph/plugins/my.py
KEYWORDS = ['我的关键字']                       # 额外高亮
SNIPPETS = {'网络请求': 'set raw = await get "https://example.com"\n'}

def setup(api):
    api.register_command('统计行数', show_stats)  # 进「插件」菜单
    api.add_completions(['json_get', 'save_json'])
    api.on_save(lambda path, text: print(f'保存了 {path}'))

def show_stats(editor):
    lines = len(editor.text.get('1.0', 'end').splitlines())
    editor.log(f'{lines} 行')
```

仓库里带了一个示例插件：`mobph/editor/example_plugin.py`（统计 + 插入页面骨架）。

### 右键与文件关联（Windows）

```powershell
mobph setup-assoc              # 注册
mobph setup-assoc --uninstall  # 注销
```

注册后：**双击 `.mob` 用编辑器打开**（`pythonw`，不弹黑框）；
右键菜单多出 **用 Mobph 编辑器打开 / 检查语法 / 构建 APK** 三项。

### 环境自动安装

```powershell
mobph doctor            # 检查 Python / JDK / Android SDK / build-tools / platform / adb
mobph doctor --install  # 缺什么自动装（下载到 ~/.mobph，不需要管理员权限）
```

`--install` 会下载 Temurin JDK 17 与 Android cmdline-tools，再用 `sdkmanager`
安装 `platform-tools`、`platforms;android-34`、`build-tools;34.0.0`。
**不改系统环境变量**：路径写进 `~/.mobph/config.json`，编译器与编辑器都从这个文件读。
编辑器欢迎页和右上角环境按钮会显示状态，缺少 JDK/Android SDK 时可以一键补全；
点击构建前也会先检查并引导安装。

## 项目结构

```
Mobph/
├─ mobph/
│  ├─ cli.py                 命令行（check / parse / tokens / complete / build）
│  ├─ complete.py            编辑器补全（按缩进与上文推断上下文）
│  ├─ SPEC.md                语言规范（EBNF、类型规则、运行时语义、版本策略）
│  ├─ README.md              用户手册（教程式，比本文件详细）
│  ├─ compiler/
│  │  ├─ lexer/              缩进感知词法
│  │  ├─ parser/             递归下降语法 + 表达式 AST
│  │  ├─ sema/               语义检查、类型推导、模块可见性
│  │  ├─ ir/                 中间表示
│  │  └─ codegen/            Java 源码 + AndroidManifest 生成
│  ├─ backends/android.py    javac / d8 / R8 / aapt2 / apksigner 流水线
│  ├─ editor/                旧版 Tkinter 编辑器、高亮与插件加载
│  ├─ editor_web/            HTML/WebView2 编辑器（后端 + 前端 + 文件对话框）
│  ├─ examples/              14 个示例（含 10 页演示 App 与模块化示例）
│  └─ tests/                 单元测试 + 一致性用例
├─ pyproject.toml
├─ LICENSE
└─ .github/workflows/ci.yml
```

## 测试

```powershell
pip install -e .
python -m unittest mobph.tests.test_lexer mobph.tests.test_parser `
    mobph.tests.test_sema mobph.tests.test_codegen mobph.tests.test_lang `
    mobph.tests.test_conformance mobph.tests.test_complete `
    mobph.tests.test_editor_web mobph.tests.test_build
```

- **一致性用例**（`mobph/tests/conformance/`）：每个 `.mob` 首行声明 `// expect: ok` 或
  `// expect error: <子串>`，固定语言该接受什么、该拒绝什么
- **golden 指纹**：`examples/lang.mob` 生成的整份 Java 有 sha256 指纹，任何代码生成漂移都会被抓到
- **属性/事件白名单对账**：`rules.py` 里声明的每个属性和事件，都必须真的出现在生成的 Java 里（防"声明了没实现"）
- **构建测试**：全部示例过 `javac`、完整 APK 流水线、R8 + 自建 keystore、用 `dexdump` 断言混淆后代码没被删空

## 文档

- **[mobph/README.md](mobph/README.md)** —— 用户手册：语法总览、组件与属性、事件、多语言、发布
- **[mobph/SPEC.md](mobph/SPEC.md)** —— 语言规范：词法、EBNF、类型系统、内置函数、运行时语义
- **[CHANGELOG.md](CHANGELOG.md)** —— 版本记录

## 已知限制（诚实清单）

- **运行时行为缺少真机回归**：开发过程中 `adb devices` 一直为空，所有平台相关行为
  （权限弹窗、相机、通知、下拉刷新、定时器）都只验证到"生成代码正确 + 编译通过 + 打包签名成功"。
  这是当前最大的空白，欢迎提 issue 报告真机表现。
- 自定义类型的变量**不持久化**（重启回默认值）；`save_json`/`load_list` 读回来是 `map`，用 `["字段"]` 取。
- **只有 Android 一个后端**：`windows` / `web` 等平台前缀会被解析器接受，但语义层拒绝编译。
- 对象没有方法、没有继承/接口/泛型；`import` 是"合并 + 可见性检查"，不是独立编译单元。
- 没有包管理器与第三方库生态；`debug.keystore`（口令 `mobph123`）仅用于本地调试签名，**不可用于上架**。

## 贡献

见 [CONTRIBUTING.md](CONTRIBUTING.md)。提 PR 前请跑一遍上面的测试；
新增语言特性必须**同时**补一致性用例与文档（`SPEC.md`）。

## 许可

[MIT](LICENSE) © 2026 STDEgood
