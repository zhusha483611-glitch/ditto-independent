# Ditto Windows 版本与发布产物方案

本方案只定义设计、改动范围与验收标准，不修改 CI、工程或现有删除状态。
目标是：每个通过发布门禁的 Windows x64 Release 都提供包含可启动 `Ditto.exe` 的完整便携包，版本、源码提交和附件可以对应核验。

## 1. 现状与问题边界

- 当前工作区的 `.github/workflows/ci.yml:110` 已调用完整解决方案构建；112–124 行已打包和上传便携 ZIP。125 行起单独上传日志/PDB 诊断附件。不能把诊断附件当作可运行产品。
- `scripts/build-windows.ps1:99` 已检查 `Release64/Ditto.exe` 等输出；`scripts/package-windows.ps1:46` 已要求 EXE、ICU、focus 和插件存在，71 行起复制 EXE 与运行库，101 行起检查 PE 架构。因此当前设计已有“必须存在 exe”的静态门禁，但未见启动验证。
- `CP_Main.vcxproj:106` 的有效 Release x64 输出是 `Release64/`，157 行等定义 `TargetName=Ditto`，262 行还硬编码链接器输出 `release64/Ditto.exe`。早期 OutDir 定义被后续配置覆盖；不要只改其中一个路径。
- 本地存在大量未提交删除：包括 `CP_Main.rc`、`resource.h`、解决方案引用的多个子工程、资源与运行资产。`scripts/build-windows.ps1:59` 会在缺少主资源时直接失败；仅改上传路径无法生成主程序。
- `docs/repository-migration.md:31` 说明部分输入仅在独立导出目录补齐，95 行要求在导出目录构建。因此应先确认发生故障的 CI 对应哪个仓库、提交与工作流，不混用原目录和导出目录的状态。
- 没有读取实际失败运行的日志或下载附件，本方案不宣称已确认线上故障根因。必须按“未生成 → 未入包 → 上传/下载选错 → 启动失败”逐段定位。

## 2. 版本规则

### 保留四段数字模型

采用 `A.B.C.D`，每段整数范围 `0..65535`，存储时不补零。四段版本沿用现有 `Major.Minor.Revision.Build`，不强行改为三段 SemVer。

| 层级 | 规则 | 示例（仅示意，不指定实际下一版本） |
| --- | --- | --- |
| 正式产品版本 / Git tag | `A.B.C.D` / `vA.B.C.D` | `3.26.0.8` / `v3.26.0.8` |
| 候选版本 / Git tag | 四段版本加 `-rc.N`，N 从 1 开始 | `v3.26.0.7-rc.1` |
| 普通 CI 显示版本 | 基础四段版本加 `-dev.<run_id>.<attempt>+g<sha>`；不发布正式 Release | `3.26.0.8-dev.12345.1+gabcdef1` |
| Windows 数字资源 | `FILEVERSION` 与 `PRODUCTVERSION` 均为同一组 `A,B,C,D` | `3,26,0,8` |
| Windows 字符串资源 | FileVersion 为数字版本；ProductVersion 为完整显示版本；OriginalFilename 为 `Ditto.exe` | 候选带 `-rc.1`，正式无后缀 |

A 表示重大兼容性变化，B 表示功能发行线，C 表示该发行线的修复版本，D 表示同一 A.B.C 下的候选迭代、重建或小修订。任一高位递增时低位归零；已发布数字版本不重复。正式版本的数字元组必须高于同一发行线此前发布的候选版本，例如候选 `.7` 后正式 `.8`。

- 比较数字版本必须逐段按整数比较，不能使用字符串字典序。开发包不参与正式升级判断；候选仅进入预发布通道。未来更新器也需判断 channel，不能仅凭四段数字推断稳定性。
- 新增根目录 `version.json` 为唯一人工维护来源，包含四段数字、channel、候选序号；构建阶段生成资源头/字符串及 manifest。正式 tag 必须与它严格一致；不一致立即失败。
- `vcpkg.json:4` 当前为 `3.25.0`，应明确作为依赖 manifest 的包版本使用，不再作为另一份应用版本来源；vcpkg baseline 和依赖版本保持独立。
- 当前 `src/Misc.cpp:1760` 从自身 EXE 的 ProductVersion 数字资源读取版本，1748 行格式化四段数字；`src/About.cpp:62` 和 `src/CP_Main.cpp:368` 使用该结果。保留该接口；如要显示候选通道，只增加显示字段，不改变数字结构。关于页现有补零显示允许保留，按数值核对一致性。
- 不使用日期、短 SHA 或无限增长的 CI run ID 填入 16 位资源字段；它们只用于显示版本和追溯元数据。预发布设置 `VS_FF_PRERELEASE`，Debug 设置相应调试标记。
- 若版本段将溢出，发版前提升高位并归零低位。实际首个新版本需高于已有公开版本；不能只参考本地 vcpkg 包版本确定它。

## 3. 发布目录与文件命名

第一阶段交付 Windows x64 便携版；Debug 仅用于验证。x86、ARM64 与安装器按独立矩阵后续接入，不发布未编译验证的架构。

```text
Release64/                         # 原始编译输出，第一阶段保持兼容
  Ditto.exe
  ICU_Loader.dll
  focus.dll
  Addins/DittoUtil.dll
artifacts/
  stage/windows-x64/               # 打包暂存；不直接作为正式附件
    Ditto.exe
    ICU_Loader.dll
    focus.dll
    <应用依赖 DLL、Release CRT/MFC DLL>
    Addins/DittoUtil.dll
    Language/*.xml
    Themes/*.xml
    portable
    LICENSE
    build-info.json
  dist/<display-version>/
    Ditto-<display-version>-windows-x64-portable.zip
    SHA256SUMS.txt
    release-manifest.json
  logs/windows-x64-Release.binlog
  validation/windows-x64/           # 包清单、PE/版本、启动与功能测试报告
```

- ZIP 根目录直接包含 `Ditto.exe`，解压一次即可找到；用户必须先完整解压再运行。若 Actions 附件里包含此 ZIP，下载外层后还需解压内层，文档明确说明。
- 主程序始终叫 `Ditto.exe`。版本、平台、架构写在 ZIP 与附件名上，不重命名主程序，避免影响快捷方式、启动配置和脚本。
- 可选后续安装器名称为 `Ditto-<version>-windows-x64-setup.exe`；它与主程序是两种文件，不能用安装器存在替代主程序验收。安装器直接读取同批已验证 payload，版本同源。
- Actions 产品附件名为 `Ditto-<display-version>-windows-x64-portable`；诊断附件保留明确的 `diagnostics` 后缀，单独保留 7 天；产品附件建议 30 天。GitHub Release 上长期保留正式 ZIP、校验和和 manifest。
- build-info 记录版本、channel、完整 commit、tag、架构、配置、工具集、Windows SDK、vcpkg baseline、run ID/attempt。release-manifest 记录附件名、大小和 SHA256；它位于 ZIP 外，避免自引用哈希。

## 4. CI 阶段与配置调整

| 阶段 | 调整范围与失败条件 |
| --- | --- |
| 版本与输入预检 | 新增 metadata/preflight：解析 version.json、严格校验完整 tag 格式及字段范围，输出统一版本与文件名。检查主资源、子工程、图标、manifest、语言主题、LICENSE、portable 标记等必需输入。缺任何项就失败；不能靠 CI 临时从旧 HEAD 恢复，也不能撤销当前工作区删除。应在后续实施时把获准的输入纳入实际发布仓库。 |
| 测试与工具链 | 保留 Linux 测试、Windows 原生测试、Debug/Release x64 矩阵和项目/资源一致性检查。保留 windows-2022、VS2022 v143、SDK 10.0、x64-windows 与固定 vcpkg baseline。记录实际 SDK/工具集版本；精确锁定 SDK 时同时验证 runner 安装情况。 |
| 版本资源生成 | 编译前由统一 metadata 生成头文件/版本资源，CP_Main.rc 引用；不能只在压缩包上贴版本。验证 tag 与编译输入一致，不依赖安装器事后修改 exe。 |
| 完整构建与输出断言 | 继续构建 CP_Main_10.sln，明确 Release、x64、目标为 Application；核对主程序的 Build.0 映射及依赖。统一主工程 OutDir 与 Link.OutputFile，优先使用 `$(OutDir)$(TargetName)$(TargetExt)`；第一阶段保持 Release64。输出断言增加非空、PE EXE 类型/架构、资源版本与 metadata 一致；日志上传使用 always()，产品上传不能使用 always()。 |
| Release 暂存与打包 | package-windows.ps1 接收构建目录、版本、架构和输出目录参数；不再分别硬编码 ZIP 名。仅从本次干净 Release 输出及相同 triplet 的依赖收集文件；列出必需 DLL/资产清单，避免 Debug DLL 和旧输出混入。沿用工具链可再分发 CRT/MFC 来源，不从 System32 复制。生成 ZIP、manifest 和 SHA256。 |
| 包级验收 | 新增 verify/smoke 阶段：在与源码/编译目录分离的临时路径重新解压最终 ZIP，检查完整清单、哈希、PE、版本和依赖，并启动解压出的 Ditto.exe。结果纳入 quality-gate。静态失败或启动失败均禁止产品上传和 Release。 |
| 产品上传与下载复验 | CI upload 只上传 dist 的明确文件列表，保持 if-no-files-found:error；由于它只检查是否找到文件，仍须分别断言 ZIP、校验和、manifest 三项都存在。新增 consumer 验证 job 下载 Actions 附件，复核 ZIP 内必须有根级 Ditto.exe、关键 DLL/资产以及一致 SHA256。 |
| 发布 | quality-gate 应依赖所有构建、包验收和 consumer 验证。release job 只消费同一 run 的已验证附件，不重建；限定严格版本 tag，rc 使用 prerelease，正式使用 stable。保留仅 release job 的 contents:write，禁止覆盖同名已发布版本。签名如接入，顺序为构建 → 签名 → 打包/最终哈希 → 验收 → 发布，禁止验收后再修改二进制。 |

现有 release 阶段位于 `.github/workflows/ci.yml:153`，目前只按 `v` 前缀触发，下载固定名产品附件并核对固定名 ZIP 校验和。需要同时替换触发校验、动态文件名、版本 manifest 校验、预发布标记与发布门禁，避免只改上传端导致下载端失配。普通 PR 不获得发布权限。

## 5. 可运行 EXE 的验收标准

| 层级 | 可判定标准与证据 |
| --- | --- |
| 生成成功 | 从干净 checkout 构建成功；本次 Release64/Ditto.exe 非空，具有合法 PE 头、AMD64 Machine、可执行且非 DLL 的映像类型、Windows GUI 子系统；资源四段版本与 metadata 一致。所有随包 DLL 同架构，禁止调试运行库。保存构建日志和 PE/版本报告。 |
| 分发完整 | 对上传后下载的实际 ZIP 校验 SHA256，重新解压并逐项核对 EXE、ICU、focus、插件、依赖、语言主题及 portable 标记。静态检查递归导入依赖，区分系统/API-set DLL、app-local DLL 和延迟/动态加载依赖，禁止用 runner 的 PATH 隐式补齐。 |
| 启动成功 | 隔离 Windows 用户/测试目录，无现有 Ditto 实例，非管理员启动解压包 EXE；清除开发目录对 PATH 的影响。30 秒内建立可观察的就绪状态（应用主窗口/托盘对应隐藏窗口与数据库初始化成功），至少持续运行 30 秒；不得出现缺 DLL、Side-by-Side、配置错误、崩溃或阻塞对话框。保存 PID、窗口/初始化证据、日志和异常事件。只看进程存在不算通过。 |
| 核心功能成功 | 在交互式 Windows 会话复制唯一 Unicode 文本，确认进入历史；调用已支持的 /open 显示窗口，在独立测试编辑器验证历史项粘贴内容一致，切换一次主题/语言。正常退出后重新启动，确认历史仍在。每项超时、内容不符或异常退出均失败。 |
| 正常退出 | 使用已存在的 /exit 控制入口或 UI 正常退出，原始主进程 10 秒内结束，无未处理异常、残留进程或数据库损坏。不能只检查第二个控制进程的退出码；强杀只用于失败清理，不能作为成功证据。 |
| 独立系统复验 | 在没有 VS、vcpkg 和开发工具 PATH 的干净 Windows 10 22H2 x64 / Windows 11 x64 交互式测试机上，标准用户完成解压、启动、复制粘贴和重启。含中文/空格路径可通过。保存 OS build、包 SHA256、完整操作结果和截图。 |

Windows 10 22H2 / Windows 11 是本方案拟定的初始兼容性基线，不表示已实测或具有厂商维护承诺。旧 Windows 支持需单独验证；历史安装器的最低系统声明不能代替新工具链测试。

托盘程序不应以“立即返回 0”作为启动成功标准。已有命令行入口见 `src/CP_Main.cpp:72`（/open）和 80 行（/exit）。自动化优先从外部观察现有窗口/初始化结果；若不足，再单独设计最小 readiness 信号，不把测试专用逻辑扩散进业务模块。

GitHub hosted runner 通常带有开发运行库，无法单独证明便携包自包含；非交互 runner 也无法证明全局热键/真实粘贴正常。PR 最少运行包静态检查和可用的启动检查；正式发布必须另有干净交互测试机/隔离 VM 的完整报告，缺此能力应停在候选产物而非宣称“已验证可正常运行”。推荐将该验收接入独立 verify job，门禁等待其结果。

## 6. 实施范围、顺序与风险

1. 先确认故障运行的 repository、SHA、workflow；下载附件并列出 ZIP 内容，对照 build/package/upload 三段日志。若下载的是 diagnostics，修正文档和产品附件入口；若输入缺失，先完成发布仓库的资源/工程归属，不改业务逻辑掩盖失败。
2. 新增 version.json 与生成/校验工具，接入主资源；调整 CP_Main.vcxproj 的输出定义，仅在新增编译文件时同步 filters。统一 about/log 的数值版本，候选显示字段按需增加。
3. 小范围调整 build-windows.ps1 与 package-windows.ps1：参数化路径/名称、输出断言、依赖清单、版本检查及构建信息；新增包验证与启动验证脚本。
4. 修改 ci.yml：metadata 输出、包验收、下载复验、quality-gate 依赖、动态附件命名与 Release 通道；更新 docs/repository-migration.md 的命令和下载说明。
5. 以普通 CI、非法 tag、缺 EXE、缺关键 DLL、版本不一致、错误架构、缺上传文件等负例验证门禁；再用合法 rc tag 验证完整候选链路和干净系统功能，最后启用正式 tag。

不纳入本次：业务功能重构、数据库格式变化、自动更新器实现、恢复所有历史删除、Chocolatey/Appx 重建、全架构支持或完整安装器重写。DittoSetup 的已删除安装脚本如需安装版，应作为后续显式迁移项，而非把旧 DittoU.exe 路径直接接回来。

最小完成条件：同一 SHA 的 Release 编译得到 Ditto.exe；最终上传/下载包内包含它与所需依赖；数字/显示版本可追溯；干净 Windows 上启动、复制粘贴、退出重启通过；任一门禁失败时不能创建正式 Release。

本次验证限于工作区文件与配置的只读核对，未运行 Windows 构建或启动测试；以上测试为实施后的验收要求，不是已取得的通过结论。

## 审核修订：本次执行绑定（2026-12-05）

- 实施仓库固定为用户确认的 https://github.com/zhusha483611-glitch/ditto-independent.git；从 main c156e1efb3be455d18a580daee1638d74c0c2bc8 建 feat/windows-version-release，新副本 /tmp/ditto-release-work。原 Ditto 删除及相邻性能分支不动。
- 最新 main 成功 CI 47571662241 的产品 ZIP 已下载核实，含根级 Ditto.exe（5950976字节），SHA256 8b56d0e31f4a69f362b017ee11f84ed4180d9332581691710d6eb3651c5446f4。故实施目标为加强可辨识产物与可运行性门禁，不能宣称该运行缺少exe。
- 初始 version.json 使用3.24.238.3、stable、rc=null，依据现有资源3.24.238.2且远程尚无Release；不创建版本标签。rc 必须正整数，stable 必须null；CI发布检查所有既有版本tag，防复用和版本倒退。
- 干净机验收使用强制 fail-closed 的手动发布工作流：只有带源tag、完整commit、原构建run ID/attempt和ZIP SHA256的报告，且Windows10/11每项运行测试通过才允许发布；缺失、不一致、失败、跳过或取消均禁止发布。普通CI只产候选附件并明确运行验收pending。
- 本次不创建/推送真实release tag，不实际创建Release。以fixture负例、dry-run和分支CI验证链路；完成代码/自动化与完整干净系统运行验收分开报告。
- 版本头在 vcxproj 的 BeforeTargets=ResourceCompile 生成目标接入，直接 VS/MSBuild 也可生成，按配置/平台隔离，声明 version.json 与生成脚本为输入；所有 Windows 配置安装 Python，本地构建文档注明 Python 3 要求。烟测观测原始 PID 与窗口/数据库，不使用控制进程退出码代替主实例就绪或退出。
