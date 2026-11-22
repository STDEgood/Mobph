# 安全策略

## 报告漏洞

请不要开公开 issue。请通过 GitHub 私信联系维护者（[@STDEgood](https://github.com/STDEgood)），
或使用 GitHub 的 [私密漏洞报告](https://github.com/STDEgood/Mobph/security/advisories/new)。

请附上：复现步骤、受影响的版本、影响面（例如"生成的 App 会泄漏本地文件"）。

## 需要知道的设计事实

Mobph 的设计会把 `.mob` 源码**完整编译进 App 的 Java 代码**，因此：

- 源码里的任何**明文密钥、口令、API token 都会出现在 APK 里**，混淆（`--minify`）不能真正保护它们。
  不要把机密写进 `.mob`。
- 仓库里的 `mobph/debug.keystore` 是**公开的调试签名**（口令 `mobph123`），只能用于本地安装，
  绝不能用于上架或分发。正式发布请用 `--keystore` 传入自己的密钥库。
- 生成的 App 默认只用 `SharedPreferences` 与应用私有目录存数据（其他应用不可读），
  但通过 `open_url` / `share` 交给外部应用的内容等于**公开**。

## 支持范围

安全修复只针对**最新版本**（见 [CHANGELOG.md](CHANGELOG.md)）。
