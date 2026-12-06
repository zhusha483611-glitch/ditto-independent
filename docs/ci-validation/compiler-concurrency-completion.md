# CI 编译并发优化验收

独立仓库：`zhusha483611-glitch/ditto-independent`，分支 `main`。
最终提交：`c156e1efb3be455d18a580daee1638d74c0c2bc8`。

六组测试均成功。同 CPU 型号的两对样本中，/MP4 相比 /MP2 的构建耗时
分别下降 9.35% 和 15.45%。样本来自不同 VM，每对仅一次，不代表普遍收益。
Release x64 主工程采用 /MP4；CI 保持 MSBuild /m:2 和 Debug/Release 常规矩阵。
临时六组矩阵保留在 `perf/windows-compiler-scaling` 实验分支，未合入 main。
测量数据和决策已随最终提交保存到独立仓库 `docs/ci-validation/`。

[最终 CI](https://github.com/zhusha483611-glitch/ditto-independent/actions/runs/47571662241)
已完成且成功：Linux ASan/UBSan、Windows 原生测试、Debug/Release 完整构建、
Release 打包、All tests and builds 总门禁。

下载 `windows-x64-portable` 并独立校验：SHA256、ZIP CRC、66 个条目、
20 个 x64 PE 文件；主程序、插件、运行库、语言、主题、许可证及 portable 标记齐全。

ZIP SHA256：`8b56d0e31f4a69f362b017ee11f84ed4180d9332581691710d6eb3651c5446f4`。

未创建版本标签；未执行交互式 Windows 剪贴板/UI 冒烟测试。

当前旧工作区没有远程，且保留大量既有删除/源码改动。为遵守可写范围，
本次提交在 `/tmp/ditto-ci-finalize` 隔离副本完成并推送，未修改同级
`Ditto-independent` 的本地分支或工作树。该同级目录仍可能停在实验分支。
验收包位于 `/tmp/ditto-ci-verified-47571662241/`。
