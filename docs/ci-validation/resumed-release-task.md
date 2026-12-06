# 恢复 Windows 版本与发布任务

## 历史提取

- 用户指定任务：`01a24844-1e3f-7562-8088-29e29484d492`。
- 该任务实际是代码审查子任务 `/root/review_code`，父任务为 `01a24835-9c1a-7822-a0c3-43eab0aaa381`。
- 原始目标：设计 Windows 程序版本与发布方案，核实 CI 产物缺少可运行 exe 的原因。
- 后续明确授权：审核方案，通过后实施、代码审核、修复、提交、推送并验收；用户选择 `zhusha483611-glitch/ditto-independent` 作为目标远程。
- 实施分支：`feat/windows-version-release`；副本：`/tmp/ditto-release-work`；基线：`c156e1efb3be455d18a580daee1638d74c0c2bc8`。
- 范围不含真实版本标签、GitHub Release、合并默认分支或原 Ditto 工作区既有删除的恢复。

## 中断前结果

方案通过审核，统一版本资源、版本化便携包、最终 ZIP 校验、Windows 启动/退出烟测和独立发布门禁已实现。
既有成功包实际包含根目录 `Ditto.exe`，约 5.95 MB；“此前没有生成 exe”并未得到证据支持。

首轮修复提交 `881e265` 处理开发版本文件名中的 `+`、验收报告与三文件产品目录混用、JSON BOM 兼容及候选版本元组复用检查。
其 Windows CI `47576069264` 在打包阶段失败：误要求 `zlib1.dll`，固定依赖和实际程序导入的是 `z.dll`。
中断时尚有未提交的 PE 普通/延迟导入依赖闭包及调试运行库检查。

## 本次续作

- `e2a26b3`：完成中断的依赖检查，修正打包和验证器中的 `z.dll` 名称。
- `2caf3f8e5cd13aa37644360ba3b5c41659ac551b`：根据两路独立复审收紧 DLL 搜索规则，要求非系统依赖位于可执行程序根目录；补齐 build-info 的 `architecture=x64`、`configuration=Release` 和负例测试。
- 两项修复均已推送到上述功能分支。
- 本地发布相关测试 30 个通过；完整 Linux 测试执行曾取得 15 passed、0 failed、4 deferred。
- PowerShell 语法、工程源文件注册、资源 ID、actionlint、空白检查通过。
- 使用真实既有便携包的 20 个 PE 文件检查普通/延迟导入及根目录依赖闭包，通过。

## 验收边界

两路独立复审完成：代码审查 APPROVE，架构审查 CLEAR，均无未解决问题，绑定代码提交 `2caf3f8` 的 21 个文件哈希。报告已在 `05a42f89495a16601a68faa9185f1b71309c87e0` 提交并推送；该提交只增加两份报告，复核的 21 个源文件和需求哈希全部保持一致。

独立仓库报告：`/tmp/ditto-release-work/docs/release/code-review.md` 和 `architecture-review.md`。
最终提交 CI：https://github.com/zhusha483611-glitch/ditto-independent/actions/runs/47577951118 。全部通过：Linux ASan/UBSan、版本元数据、Windows Debug/Release、最终 ZIP 启动/退出、上传后下载复验、All tests and builds 总门禁。

独立下载原批产品附件后，再次验证完整源码提交、run/attempt、SHA256、ZIP CRC、PE 架构/版本、普通与延迟 DLL 依赖及调试运行库排除，全部通过。包含 67 个条目、20 个 PE 文件，根目录 `Ditto.exe` 为 5,950,976 字节，目标为 x64 Release。

烟测报告绑定相同源码/run/attempt/ZIP SHA256：原始 PID 7944 就绪、响应持续 30 秒、正常退出，status=passed。下载后的烟测 JSON 与产品 manifest 已独立核对一致。

- 验收包：`/tmp/ditto-release-verified-47577951118/`。
- 诊断及烟测证据：`/tmp/ditto-release-diagnostics-47577951118/`。
- 独立校验记录：`/tmp/ditto-release-verification-47577951118.json`（在三文件产品目录之外）。
- ZIP SHA256：`6c3fc3a1541767c12a9e25f0f282518336621dc54b63157e5c4341f32ba0d3fe`。
- 目标分支远程 HEAD：`05a42f89495a16601a68faa9185f1b71309c87e0`；实施副本工作树干净。

授权范围内的实施、独立审核、修复、提交推送及自动化验收已完成；未创建真实标签、Release 或合并默认分支。

干净 Windows 10/11 标准用户的复制/粘贴、主题语言、退出和重启持久化交互验收仍需真实操作者完成；CI 不能替代。发布工作流要求绑定 tag、源码、run/attempt 和 ZIP SHA256 的全部通过报告，缺失时禁止发布。
