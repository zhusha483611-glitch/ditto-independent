# Windows 产品下载、版本和发布验收

## 获取程序（不是诊断附件）

在 Actions 成功 CI 的 Artifacts 中选择 `Ditto-<显示版本>-windows-x64-portable`。
下载外层附件后，核验 `SHA256SUMS.txt`，将其中 `Ditto-*-portable.zip` **完整解压**，运行解压目录根部的 `Ditto.exe`。
不要从 ZIP 内直接运行，不要仅拷贝 exe；`*-diagnostics` 只含日志和符号，不能运行。
正式发布通过后相同产品包会出现在 Releases，无须下载源码或安装 Visual Studio。

2026-12-05 核实已有 main CI 47571662241 的 ZIP 含 `Ditto.exe`（5,950,976 字节）。
本改动解决版本追溯、附件辨识和运行验收缺口，不声称此前成功包未生成 exe。

## 本地构建

需要 Windows、VS2022 C++/ATL/MFC、SDK、固定 vcpkg 依赖和 Python 3.10+（命令 `python` 可用）。
`CP_Main.vcxproj` 的资源编译前生成版本头，直接 MSBuild/VS 构建也生效。
正常从 `version.json` 维护版本，不手改 RC 数字或用 vcpkg manifest 版本充当程序版本。
在 x64 Developer PowerShell 中：

```powershell
python scripts/release_version.py --output-json artifacts/version.json
./scripts/build-windows.ps1 -Configuration Release -VcpkgRoot $env:VCPKG_ROOT
./scripts/package-windows.ps1
./scripts/test-windows-package.ps1 -PackageDirectory artifacts/dist -ReportDirectory artifacts/validation
```

`Release64/Ditto.exe` 是编译输出，`artifacts/dist/` 是产品附件；Debug 不对外分发。
CI ZIP 内含 CRT/MFC app-local 可再分发 DLL、vcpkg DLL、ICU、focus、插件与语言主题。
动态加载组件仍需通过实际功能验收，静态 PE 合法不等同于能够正常运行。

## 版本

- `A.B.C.D` 四个数字各 0..65535，按整数元组递增；正式 tag `vA.B.C.D`。
- `channel=stable` 时 `rc=null`；`channel=rc` 时 `rc` 为正整数，tag `vA.B.C.D-rc.N`。
- 每次公开候选/正式发行使用新的数字元组，不能重复/倒退；从候选提升正式版必须增加 D。
- 非 tag 构建显示 `-dev.<run_id>.<attempt>+g<sha>`，不可作为正式产品版本发布。
- `FILEVERSION`/`PRODUCTVERSION` 数字相同；字符串 ProductVersion 保留通道和追溯信息。
- 初始版本 `3.24.238.3` 高于原资源 `3.24.238.2`，未创建标签。各组件共享版本元数据。

## 发布是独立验收步骤

普通 CI 验证构建、PE、实际下载包内容与 Windows runner 上的启动/退出。
runner 有开发运行库，不能替代无开发工具的干净 Windows 交互式测试。
本次不自动创建 tag/Release；版本发布工作流必须合并到默认分支后才可使用。

1. 完成评审并维护 version.json；按版本规则创建匹配 tag（属于真实发布动作，应单独授权）。
2. 等该 tag 的 CI 全部成功，下载对应产品附件并记录 manifest 的完整 commit、run ID/attempt 和 ZIP SHA256。
3. 在没有 VS/vcpkg 的 Windows 10 22H2 x64 与 Windows 11 x64 测试机，标准用户、无其他 Ditto 实例下执行：
   含空格/中文路径完整解压，30 秒内启动且稳定运行至少30秒；无缺 DLL/阻塞对话框/异常；
   复制唯一 Unicode 文本确认进入历史，在独立编辑器粘贴校验一致；切换主题/语言；
   正常退出（10秒内）并重启，确认历史保留。保留 OS build、测试时间、截图/日志证据位置。
4. 按 `acceptance.example.json` 填写**实际**结果，所有 pass 必须显式为 JSON `true`。示例默认 false，不能直接通过。
5. 从默认分支运行 `Publish accepted Windows release`：指定 tag、原 tag CI 的 build_run_id、验收 JSON，先保持 publish=false。
   工作流验证原 CI 仓库/工作流/push事件/tag/commit/attempt，下载同一版本附件，复核 SHA256、版本、包结构和验收报告。
6. dry-run 成功后，使用相同输入 publish=true 发布；不重新编译，只提升原包，并发布验收报告。
   缺项、失败、取消、版本倒退、包不匹配、已存在 Release 均禁止发布。rc 发布为 prerelease。

验收报告是有权限操作者的人工证明，不是脚本能独立证明截图和实际操作真实发生的加密证据。
限制 Actions 写权限，保护默认分支和版本 tags；需要多人审批时可给 publish job 配置仓库 Environment 审批。
ZIP/SHA256 不能代替代码签名；本项目产物目前未签名，不能宣称没有 SmartScreen 提示。

本地可校验报告格式和绑定关系：

```sh
python scripts/verify_windows_package.py --directory downloaded
python scripts/verify_release_acceptance.py --report acceptance.json --manifest downloaded/release-manifest.json
```

详见 [完整设计](windows-version-release-design.md) 和 [方案审核](plan-review.md)。
