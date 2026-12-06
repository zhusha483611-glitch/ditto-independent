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
- 先前迁移记录称：为 Windows 编译所需的资源、共享依赖和解决方案子项目在新导出仓库
  补齐，原目录一度补回的 396 个非凭据构建输入已撤销回填。该记录不能推出原目录
  所有原始删除均仍保留：WP0 的 `/tmp/ditto-wp0-refresh-o7__5l6g/git-status-before.txt`
  将 `CP_Main.vcxproj`、`CP_Main.vcxproj.filters`、`CP_Main_10.sln`、`vcpkg.json`
  记为删除，而本轮复核四者在原目录均存在。审计尚未建立这四项历史恢复的授权来源，
  不据此断言恢复未经授权。2026-12-05，用户明确接受当前项目最新版本构建文件作为基线，
  因此保留这四项当前文件已有授权，不再等待当前基线授权；这不追认历史恢复过程。
  接受记录及文件哈希见 `.omx/evidence/final-20261205/accepted-build-baseline.json`。
  本轮只更正文档，不移除这些文件。用户随后明确“接受三项流程偏差，继续最终审查”，
  接受当前实现与回顾性验证；历史串行验收未获证明、WP3 比较为回顾性、未逐包提交
  三项事实永久保留，不再作为最终结项阻塞。具体范围见
  [最终验收范围](refactor-validation/accepted-final-scope.md)，不改写历史或放宽行为不可变项。
- 原目录和导出目录的源码重构没有通过 `reset --hard`、`checkout src` 或旧源码覆盖进行回退。

独立仓库不复制旧 `.git`，因此其历史从新的初始快照开始，不能以新库没有旧提交
来判断重构源码丢失。这样也不会把旧历史中的签名证书带入公开仓库。
原有本地历史仍可在原目录查看。导出时的每个文件 SHA256 及构建输入补齐清单
记录在新库本地 `.git/ditto-export.json` 中。
