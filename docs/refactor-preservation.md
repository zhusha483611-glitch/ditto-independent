# 迁移期间的重构保留核验

核验时间：2026-12-05。

- 原目录：`Ditto`；原分支 `master` 和原 `HEAD`
  `adc1978478b30ecb000e6bd1bec9efa838b4aa3d` 保留，未重置或改写。
- 对原目录与独立导出目录中的 482 个源码、测试、重构说明及工程清单文件
  逐字节比对，结果无差异。
- `Options.cpp` 的选项访问器提取、`QPasteWnd.cpp` 的选择/动作重构、剪贴板聚合器、
  `Clip.cpp`、`ServerDefines.h` 及相应工程注册改动均保留。
- 新增的 `ClipAggregatorBuffer.h`、`OptionsProfileLongAccessors.inl`、
  网络及剪贴板专用运行器、二进制 golden fixtures 和 WP6/WP7 验证文档均保留。
- 先前删除的 20 个 `src/` 文件继续保持删除，包括 SystemTray、旧 DropTarget、
  SearchEditBox、RecieveFile、httplib、SQLite 的 sqcloud/lz4 等；没有从旧提交补回这些源码。
- 为 Windows 编译所需的资源、共享依赖和解决方案子项目，仅在新导出仓库补齐。
  本次迁移一度在原目录补回的 396 个非凭据构建输入，已经撤销该回填，
  原目录恢复任务进入时的删除状态；副本中保留经验证的构建输入。
- 原目录和导出目录的源码重构没有通过 `reset --hard`、`checkout src` 或旧源码覆盖进行回退。

独立仓库不复制旧 `.git`，因此其历史从新的初始快照开始，不能以新库没有旧提交
来判断重构源码丢失。这样也不会把旧历史中的签名证书带入公开仓库。
原有本地历史仍可在原目录查看。导出时的每个文件 SHA256 及构建输入补齐清单
记录在新库本地 `.git/ditto-export.json` 中。
