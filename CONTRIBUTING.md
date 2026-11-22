# 贡献指南

感谢你考虑为 Mobph 做贡献。这个项目是一个**编译器 + Android 后端**，
所以对"改代码"的要求比对普通脚本类项目更严格：**任何改动都不能让生成的 App 变坏。**

## 环境

- Python 3.10+
- JDK 17+（跑构建测试需要）
- Android SDK（`ANDROID_HOME` 或默认 `%LOCALAPPDATA%\Android\Sdk`；没有则构建测试自动跳过）

```powershell
git clone https://github.com/STDEgood/Mobph.git
cd Mobph
pip install -e .
```

## 提交前必须跑

```powershell
python -m unittest mobph.tests.test_lexer mobph.tests.test_parser `
    mobph.tests.test_sema mobph.tests.test_codegen mobph.tests.test_lang `
    mobph.tests.test_conformance mobph.tests.test_complete mobph.tests.test_build
```

- 没有 SDK 时 `test_build` 会自动跳过（`skipUnless`），其余必须全绿
- 改了代码生成一定要看 `test_codegen` 的 golden 指纹：确认新输出正确后再更新 `GOLDEN_SHA`
- 新增组件/属性/事件时，`rules.py` 的白名单必须有对应实现——有一条测试会逐个校验
  "声明了但代码生成完全没用它"

## 新增语言特性的顺序

1. **先改 `mobph/SPEC.md`**：语言表面（关键字、语法、语义）以规范为准
2. 词法 → 语法 → 语义 → IR → 代码生成，按顺序加，每一层都要能单独跑通
3. 在 `mobph/tests/conformance/` 加至少一个 `// expect: ok` 和（如果是限制）一个
   `// expect error: ...` 用例
4. 在 `mobph/README.md` 补用户文档；必要时在 `mobph/examples/demo.mob` 加演示
5. 如果生成代码变了，更新 golden 指纹并说明原因

## 报告 Bug

请用 issue 模板，并附上：

- 能复现的最小 `.mob` 文件
- `mobph check` 的完整输出（有诊断的话）
- `python --version`、`java -version`、Android SDK 版本、手机型号/Android 版本

真机行为（权限、相机、通知、下拉刷新、定时器）的报告尤其有价值——**这是目前最大的测试空白**。

## 代码风格

- 缩进 4 空格，Python 侧保持无第三方依赖
- 诊断信息、注释、文档一律中文（项目定位是中文优先）
- 面向用户的报错要说清"哪里错、怎么改"，不要只丢一个异常类型

## 提交信息

```
<模块>: <做了什么>

例：
codegen: 列表增量更新改为相同前缀复用
sema: 支持 import ... as 别名限定调用
docs: SPEC 补定时器与下拉刷新
```

## 许可

提交的代码按 [MIT](LICENSE) 授权。
