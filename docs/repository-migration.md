# 独立公开仓库迁移与 CI/CD

## 迁移策略

从当前工作树导出到同级目录 `Ditto-independent/`，在该目录初始化全新的 `main`，
创建一个**没有旧父提交的初始快照**，不复制旧 `.git`，不执行 `git push --mirror`。
原目录、`.git` 和 `master` 分支留在本地。
原目录中进入本次任务时已经存在的源码改动和删除状态均保留；
构建依赖补齐仅应用于导出目录。
这既保留当前源码重构与测试，也避免把历史中的
`DittoSetup/appx/my.pfx` 签名证书文件发布到新公开仓库。
不要删除原 `.git`，也不要通过强制推送改写已有远程仓库。

当前旧远程列表为空，无需断开已有 `origin`。目标仓库在登录账号下独立创建，
默认名称为 `ditto-independent`，可在创建前更改名称。

### 保留与排除

| 分类 | 文件或目录 | 处理 |
| --- | --- | --- |
| 应用及共享源码 | `src/`、`Shared/`、`CP_Main*`、`resource.h` | 保留当前源码重构及工程注册 |
| 解决方案依赖 | `Addins/`、`EncryptDecrypt/`、`focusdll/`、`FocusHighlight/`、`ICU_Loader/` | 保留解决方案引用的子工程和输入 |
| 构建与资源 | `vcpkg.json`、`res/`、manifest、`Debug/Language/`、`Debug/Themes/` | 保留；这些不是可丢弃的生成目录 |
| 测试 | `tests/`，包括 `fixtures/` 中的二进制样本和 SHA256 清单、`support/` | 全部保留，不能按二进制扩展名排除夹具 |
| 发布输入 | `DittoSetup/` 中非凭据的原始输入 | 保留；新流水线只使用便携包标记，不调用旧发布脚本 |
| 归属和说明 | `LICENSE`、`ReadMe.md`、当前项目文档 | 保留上游许可证和作者归属；保留原有支持链接不代表向上游发布 |
| 本地运行状态 | `.omx/`、`.omx-state-locks/`、身份文件、IDE 用户设置 | 忽略，不推送 |
| 生成物 | `.ci/`、`build/`、`artifacts/`、`vcpkg_installed/`、各构建输出目录 | 忽略，由 CI 重新生成 |
| 凭据 | `.env*`、`*.pfx`、`*.p12`、`*.pem`、`*.key` | 忽略；导出时即使原来被跟踪也显式排除 |

导出时通过显式选项 `--restore-build-inputs`，从固定的原本地 `HEAD` 读取
仍为构建、测试、打包或许可证所需的缺失输入，仅写入导出目录，不回写原工作区。
保留了工作区原有的 20 项 `src/` 删除、已删除的旧文档及未被解决方案引用的
`U3Stop/` 删除；未恢复已经通过源码重构移除的组件。
`.gitignore` 不再把整个 `Debug/` 或若干子工程源码目录隐藏。

## 配置文件

- `.github/workflows/ci.yml`：所有分支及标签推送、PR、手动运行的统一入口。
- `.gitattributes`：禁止对冻结测试夹具进行换行转换，确保 Windows/Linux 校验相同字节。
- `scripts/run-tests.py`：发现并执行全部 `tests/test_*.cpp` 和 `tests/test_*.py`，
  对需要专用运行器或另一操作系统的测试明确分类。
- `scripts/build-windows.ps1`：恢复固定 manifest 依赖、检查 MFC、编译完整解决方案并保存 binlog。
- `scripts/package-windows.ps1`：验证 Release 输出及 PE x64 架构，打包运行库、插件、
  语言、主题、许可证及 `portable` 标记，生成 ZIP 和 SHA256。
- `scripts/export-independent-repository.py`：检查工作树，排除凭据，逐文件校验导出副本，
  初始化没有旧历史和远程关联的独立 Git 仓库，并将审核过的清单暂存。
  已跟踪的 IDE 用户设置也显式排除，由 `tests/test_repository_export.py` 防止回归。
  原来被 Git 跟踪的 `*.def`、`*.asm` 等构建输入会保留，不会因通用忽略规则丢失。
  缺失构建输入只能在显式 `--restore-build-inputs` 时从固定提交补入导出目录；
  `src/` 下已经删除的文件和其他既有删除均不会被该选项恢复。
- 两个 `scripts/check-*.ps1`：保留原工程注册和资源 ID 校验。
- 原 `build.yml`、`pull_request.yml` 已被统一入口替代。
  剪贴板和网络专项工作流保留为手动诊断入口，避免每次推送重复执行整套测试。
- 删除旧 `.github/FUNDING.yml`；新工作流不再调用旧 SignPath、Chocolatey、Appx
  签名流程，也不包含旧仓库固定 release tag 或发布目标。

## 流水线与成功条件

| 任务 | 环境 | 成功条件 |
| --- | --- | --- |
| Linux 全量自动化测试 | Ubuntu 24.04、Python 3.12、g++ | 当前 11 项通过，包含可插桩的 C++/专用运行器 ASan 和 UBSan |
| Windows 原生单元测试 | Windows Server 2022、MSVC x64 | 当前 11 项通过，含主题、XML、真实 Windows 类型的 wire 测试 |
| Windows Debug 编译 | 同上 | 完整 `CP_Main_10.sln` 的 Debug x64 构建及输出检查通过 |
| Windows Release 编译及打包 | 同上 | 完整 Release x64 构建、运行库/PE 架构及 ZIP 校验通过 |
| 总门禁 | Ubuntu 24.04 | 所有 Linux/Windows 测试与两个构建配置均成功 |
| 标签发布 | 仅 `v*` 标签的 push | 总门禁通过后，在**当前仓库**创建 release 并上传经 SHA256 检验的便携包 |

当前共发现 15 个测试源：Linux 执行 11 项、明确延后 4 项至 Windows；
Windows 执行 11 项、明确延后 4 项至 Linux。延后的测试不算通过，
两平台的合集覆盖全部测试。Python 专用运行器内部不支持的 sanitizer 参数不会被虚报为已启用。

工程默认工具集为 `v145`；Windows 2022 runner 的 VS2022 构建使用全局
`/p:PlatformToolset=v143 /p:WindowsTargetPlatformVersion=10.0`，不改工程本身的开发默认值。
vcpkg checkout 与 `vcpkg.json` 的 `builtin-baseline` 一致，并获取完整 Git 历史供版本化 port 读取旧 tree；依赖仅为现有的
zlib、tinyxml2。Actions 固定到验证过的提交 SHA。

普通 push/PR 使用只读仓库权限，不需要额外 secrets。标签发布 job 才获得
当前仓库的 `contents: write`，使用 Actions 自动提供的 token。
产物为**未签名便携 ZIP**；新 CI 不声称已经生成安装包、Appx 或发布 Chocolatey 包。
真实剪贴板、GDI、MFC 界面、跨机器传输、升级安装仍需 Windows 人工冒烟测试。

## 本地验证

Linux：

```bash
python3 scripts/run-tests.py --list
python3 scripts/run-tests.py
python3 scripts/run-tests.py --sanitize --build-dir build/tests-sanitized
git -c core.whitespace=cr-at-eol diff --check
```

在包含 x64 MSVC、MFC 和 Windows SDK 的 Visual Studio Developer PowerShell 中：
以下命令应在 `Ditto-independent` 导出目录执行；原工作区继续保留原来的依赖删除状态。

```powershell
./scripts/check-vcxproj-consistency.ps1
./scripts/check-resource-ids.ps1

# VCPKG_ROOT 指向已 bootstrap 的 vcpkg；CI 自动 checkout manifest 中的固定 revision。
./scripts/build-windows.ps1 -Configuration Debug
./scripts/build-windows.ps1 -Configuration Release
python scripts/run-tests.py --vcpkg-installed-dir vcpkg_installed
./scripts/package-windows.ps1
Get-FileHash artifacts/ditto-windows-x64.zip -Algorithm SHA256
```

Windows 构建日志位于 `artifacts/logs/windows-x64-{Debug,Release}.binlog`。
GitHub Actions 的 `windows-x64-portable` artifact 包含 ZIP 和 SHA256；
两个 `windows-x64-*-diagnostics` artifact 包含构建日志和可用的调试符号。

## 认证、首次提交和推送

先在原项目目录预览并导出。目标目录必须不存在，脚本不会覆盖已有目录：

```bash
python3 scripts/export-independent-repository.py --restore-build-inputs --dry-run
python3 scripts/export-independent-repository.py --restore-build-inputs
cd ../Ditto-independent
```

若已由本次迁移创建该目录，直接进入即可，不要重复导出。
导出副本已逐文件校验 SHA256 并暂存，审计清单位于其本地
`.git/ditto-export.json`，不会被提交。
其 `restored_build_inputs` 字段逐项记录仅在副本补入的构建依赖。

先在**执行 Git 命令的同一个环境**确认 GitHub 账号：

```bash
gh api user --jq .login
```

普通终端可使用 `gh auth login --hostname github.com --git-protocol https --web`。
不要把 token 写入仓库、远程 URL、命令行参数或文档。

Prized 的 GitHub 连接器需要绑定到实际执行命令的 box，默认变量名为
`GITHUB_TOKEN`。根据 Prized 官方 Connectors 文档，`gh` 支持该连接器，
但普通 HTTPS Git push 不支持，因为连接器要求凭据原样出现在 HTTPS header 中，
不能转换成 Git Basic auth。只有网页授权而当前终端未获得绑定时，不能据此声称已登录。
不要为了排查此问题读取平台自身的 agent token、系统服务私钥等无关凭据。

账号认证可用后，在导出目录完成首次提交。此时分支已经是新的 `main`，
不要回到原项目推送 `master`：

```bash
git status --short
git remote -v
# 应无签名证书、私钥、环境文件或 agent 状态文件。
git ls-files -- '*.pfx' '*.p12' '*.pem' '*.key' '.env' '.env.*' '.omx/*'
git -c core.whitespace=cr-at-eol diff --cached --check -- \
  .github scripts .gitignore .gitattributes docs/repository-migration.md

# 使用已认证 GitHub 账号的 noreply 身份，不把猜测的个人资料写入提交。
github_login=$(gh api user --jq .login)
github_id=$(gh api user --jq .id)
git -c user.name="$github_login" \
    -c user.email="$github_id+$github_login@users.noreply.github.com" \
    commit -m "chore: initialize independent Ditto repository and CI"

# 新分支应只有一个提交，且没有旧父提交和证书文件。
test "$(git rev-list --count HEAD)" = 1
git rev-list --objects HEAD | grep -E '\.(pfx|p12|pem|key)$' && exit 1

gh repo create "$github_login/ditto-independent" --public \
  --description "Independent Ditto clipboard manager with full Linux tests and Windows builds"
```

首次快照包含上游原有代码，因此空白检查只针对本次迁移配置，
不为满足首次提交检查而批量重排或改写原有源码。

普通 `gh` 登录支持 HTTPS credential helper 时：

```bash
gh auth setup-git
git remote add origin "https://github.com/$github_login/ditto-independent.git"
git push --set-upstream origin main
```

使用 Prized 连接器时，应配置账号/仓库的 SSH 公钥并通过 SSH 推送；
不要对连接器 token 做 Base64 编码再传给 Git。
配置 SSH 后，首次推送为：

```bash
git remote add origin "git@github.com:$github_login/ditto-independent.git"
git push --set-upstream origin main
```

如果 `origin` 已存在，先核对地址，再用 `git remote set-url origin ...` 替代 `add`。
只推送新的 `main`，不要使用 `--all`、`--tags`、`--mirror` 或 `--force`。
上游旧 tags 和旧分支留在本地，不进入公开仓库。

## 远程验收与后续发布

首次 push 自动触发 `CI`，在当前新仓库中查看并跟踪运行：

```bash
gh run list --workflow ci.yml --branch main
gh run watch --exit-status
gh run download --name windows-x64-portable
```

验收必须看到 Linux、Windows Debug、Windows Release 和 `All tests and builds`
全部成功，并下载检查便携 ZIP、校验和及必要日志。首次主程序运行在 Windows
解压目录进行；未签名文件可能触发系统信誉提示。
本地脚本解析或模拟打包通过不代表真实 Windows 编译已经成功。

只有准备对外发布时，创建全新的版本标签并单独推送：

```bash
git tag v0.1.0
git push origin v0.1.0
```

标签将重新跑完整测试和构建，通过后才创建当前仓库的 GitHub release。
账号/组织策略若禁止 Actions 或限制 token 发布权限，需要仓库管理员在新仓库设置中处理。

## 参考

- Prized 官方 Connectors：`https://prized.dev/docs/connectors`
- Windows runner 官方软件清单：`https://github.com/actions/runner-images/blob/main/images/windows/Windows2022-Readme.md`
- GitHub CLI 仓库创建：`https://cli.github.com/manual/gh_repo_create`

## 编译并发测量

Release x64 主工程采用 `/MP4`，CI 保持 MSBuild `/m:2`。
六组测试数据、同 CPU 型号对比和测量限制见
[并发测量记录](ci-validation/compiler-concurrency.md)。
常规流水线保留 Debug/Release 两配置和固定便携包产物名称。

## 版本化产品附件与发布验收

当前构建与下载命令、动态文件名及正式发布门禁以 [Windows 发布说明](release/README.md) 为准。旧固定名 `windows-x64-portable` 和 `ditto-windows-x64.zip` 仅适用于旧 CI；新产品输出在 `artifacts/dist/`，正式 Release 不再由 tag push 直接创建。
