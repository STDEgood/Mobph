## 这个 PR 做了什么

<!-- 一两句话说明。关联 issue 请写 Closes #123 -->

## 类型

- [ ] 修 bug
- [ ] 新语言特性（语法 / 类型 / 内置函数 / 组件）
- [ ] 工具链（命令行 / 构建 / 编辑器）
- [ ] 文档
- [ ] 重构 / 测试

## 检查清单

- [ ] 我跑过完整测试，全绿
      ```powershell
      python -m unittest mobph.tests.test_lexer mobph.tests.test_parser `
          mobph.tests.test_sema mobph.tests.test_codegen mobph.tests.test_lang `
          mobph.tests.test_conformance mobph.tests.test_complete mobph.tests.test_build
      ```
- [ ] 改了语言表面 → 同步更新了 `mobph/SPEC.md`
- [ ] 新增语言行为 → 在 `mobph/tests/conformance/` 加了用例
- [ ] 改了代码生成 → 确认输出正确并更新了 `test_codegen.py` 里的 `GOLDEN_SHA`
- [ ] 新增组件/属性/事件 → `rules.py` 白名单与代码生成保持一致（有测试会逐个校验）
- [ ] 面向用户的文字（报错、文档）使用中文，且说清"哪里错、怎么改"

## 有没有影响生成的 APK

<!-- 如果改了运行时（java_gen 里的方法），说明对已有 App 的影响：行为、体积、权限 -->
