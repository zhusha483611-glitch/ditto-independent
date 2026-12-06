# Ditto 架构精简与行为保持重构方案

## 2026-12-05 已接受的验收范围（覆盖下文原始 Windows 门槛）

- 用户随后明确“接受当前项目最新版本构建文件作为基线。请继续推进”及“接受三项流程偏差，继续最终审查”。当前实现与回顾性验证按 [最终验收范围](refactor-validation/accepted-final-scope.md) 进入新的独立最终审查；历史串行验收未获证明、WP3 比较为回顾性、未逐包提交三项事实保留，不再作为结项阻塞。下文原始顺序、采用前比较和逐包提交要求保留为历史方案，不据此宣称历史合规。
- 调用方已接受以代码测试作为验收门槛，不要求取得 Windows runner。下文原始方案中要求 Windows 构建/测试/UI 冒烟通过后才能推进的表述保留为原始验证清单，并由本节覆盖；不得继续用这些未运行项目阻塞 WP0。
- Windows Release/Debug、DittoUtil/Addin 构建、Windows 专属测试和 UI 冒烟均为非门槛项；未执行时明确报告“未运行（unrun）”，不得报告通过，也不得推断 Windows 集成或 UI 行为已获验证。
- WP0 仍须核对工作树快照、匹配 overlay 输入、既有可运行代码测试和相关旧/新行为证据。任何后续产品改动必须范围有界、具有独立旧行为基线，并由有意义的可运行代码测试覆盖；覆盖不到的行为仍阻塞对应改动。
- 所有行为不可变项和已有工作树改动保持不变；原定顺序为 WP0 → WP2 → WP3 → WP4 → WP5 → WP6 → WP7，历史执行是否逐包先验收后推进未获证明，该偏差按本节最新接受范围处理。
- 工程输入缺失是独立约束：`CP_Main_10.sln`、`CP_Main.vcxproj`、`CP_Main.vcxproj.filters` 缺失期间，不删除已登记源码、不拆文件，也不新增需工程登记的源文件。WP2 整个删除包仍须在代码改动前停止；Windows 项转为非门槛不解除该限制。
- 已接受的范围变更和各包实际证据以 `.omx/ultragoal/ledger.jsonl` 为审计记录；本节不宣称任何目标或未运行检查已完成。

## 目标与不可变项

在现有 C++17、MFC、SQLite 技术栈内减少重复实现、移除经证明的死代码、明确已有模块职责，并尽量让纯逻辑留在可独立测试的边界。不得改变剪贴板格式和字节、数据库结构与排序结果、配置键和默认值、网络报文布局、Addin/命令行/消息接口、UI 布局与交互、线程归属和消息顺序；不新增产品功能或第三方依赖。

源码行数和文件数是报告指标，不是单独的成功标准。移动代码、增加生成清单或改变统计路径都要计入同一口径，避免靠搬移制造减量。每项工作必须有具体基线、测试和通过条件；未实际运行的验证需标为未验证。

## 原始基线与执行边界

本节描述原方案形成时的工作树，当前四个构建文件已存在并获接受为基线；不得用本节历史缺失描述替代当前状态。

- 按用户选择，以包含已有删除和修改的当前工作树为基线。方案和实现过程中不得执行宽泛的 `restore`、`clean`，也不得覆盖其他已有改动。
- 当前工作树缺少 `CP_Main_10.sln`、`CP_Main.vcxproj`、`.filters`、`Shared/`、`Debug/`、`res/` 和 `scripts/`。因此当前树无法完成 Visual Studio 源文件登记、完整链接、Addin 构建或依赖资源的 UI 冒烟。
- 环境为 Linux，仅有 g++。7 个独立测试里，`test_clip_row_flags`、`test_list_layout_math`、`test_list_query_builder` 可编译并通过；主题/XML 4 个测试需要 Windows SDK 的 `windows.h`，其中 XML parity 还需要 tinyxml2 和语言/主题数据。
- 原生项目文件缺失时，只允许做不新增/删除编译单元、且有独立可运行测试的局部重构。任何需要更新 `.vcxproj`/`.filters` 的删除、拆分或新增源文件均暂停在代码改动前，不通过伪造工程清单绕过。
- 可在隔离副本创建 Windows 验证 overlay：以当前工作树源码为源，只从 `adc1978478b30ecb000e6bd1bec9efa838b4aa3d` 取回验证所需的工程/资源输入；overlay 仅用于编译和对照，不复制回用户工作树。记录恢复文件清单，并让旧/新源码使用完全相同的 overlay。overlay 验证不能替代当前工作树缺失文件的状态说明。

## 架构图谱与边界

| 模块 | 主要文件 | 当前职责与重构边界 |
|---|---|---|
| 应用窗口协调 | `CP_Main.cpp`、`MainFrm.cpp/.h`、`QPasteWnd.cpp/.h` | MFC 消息、窗口生命周期和业务动作入口。保留消息映射、焦点/选中项、计时器和窗口隐藏的现有顺序；不要把它们搬进通用框架。 |
| 列表查询/展示 | `ListQueryBuilder.h`、`QPasteWnd.cpp`、`QListCtrl.cpp`、`ClipRowFlags.h`、`ListLayoutMath.h` | SQL/行标记/几何纯计算逐步与 MFC 调用分离；UI 层仍负责窗口状态及绘制。复用现有纯逻辑 seam，不重复建立相同抽象。 |
| Clip 与持久化 | `Clip.cpp/.h`、`MainTableFunctions.cpp/.h`、`DatabaseUtilities.cpp/.h`、`ClipIds.cpp`、`src/sqlite/` | `CClip` 同时承载数据操作和排序/持久化。只抽取已证明重复且可冻结 SQL/结果顺序的逻辑；数据库 schema 和旧 DB 兼容保持不变。 |
| 剪贴板格式聚合 | `IClipAggregator.h`、`CF_TextAggregator.*`、`CF_UnicodeTextAggregator.*`、`CF_HDropAggregator.*`、`RichTextAggregator.*`、`HTMLFormatAggregator.*`、`ImageFormatAggregator.*` | `IClipAggregator` 是在用的格式边界。仅共用字节级行为完全相同的辅助步骤；保留 ANSI、Unicode、RTF、HTML、图片、HDROP 各自的缓冲区、终止符和格式语义。 |
| 选项与主题 | `Options.cpp/.h`、`Theme.cpp/.h`、`ThemeTokens.h` | 选项访问器连接持久化、缓存和调用方；简单读写与带校验/副作用访问器要区别处理。主题 token 加载顺序和派生计算不变。 |
| 网络/文件传输 | `Server.cpp/.h`、`Client.cpp/.h`、`ServerDefines.h`、`SendSocket.*`、`RecieveSocket.*`、`FileRecieve.*` | Socket 连接/收发流程与 wire 格式分开审查。V1/V2 报文尺寸和字节布局为硬约束；网络抽象只有在不吞并协议差异时才可提取。 |

依赖方向沿用现有结构：窗口层调用现有选项、Clip、数据库和格式组件；可测试的纯计算不依赖 MFC；第三方和 SQLite 实现不反向依赖应用窗口。此方案不新建 service/repository 层，也不为了减少文件数量合并职责不同的模块。

## 已完成的局部重构

### WP1：统一列表视图选择

- **文件**：`src/QPasteWnd.cpp`、现有 `src/ListQueryBuilder.h`。
- **改动**：`CQPasteWnd::FillList` 使用已有 `ListQuery::BaseViewSql` 取得过滤条件、父级限制和排序；组标题更新仍留在窗口层。删除重复的 starred/root/group 分支，净减 18 行。
- **保持项**：starred 优先级、root show-all 组合、group 父级过滤、各视图排序字符串、组标题更新条件。
- **验证**：`tests/test_list_query_builder.cpp` 中 root、starred、group、show-all golden assertions；本轮 g++ 编译并运行通过。Windows overlay 还需在固定 DB 上依次打开 root、starred、group、show-all 组合，比对 filter/sort SQL、列表 ID 顺序、父级边界和组标题；MFC 集成构建尚未验证。

## 后续工作包

WP1 已先行完成，因为它只调用已有、可独立测试的纯逻辑边界。其余工作必须先通过 WP0；之后按 WP2 → WP3 → WP4 → WP5 → WP6 → WP7 执行。每个工作包单独提交并在通过条件满足后再进入下一包。Windows 门槛未满足时，保留已验证的纯逻辑改动，不开展需要改工程清单的阶段。

### WP0：基线与护栏

- **动作**：固定当前工作树快照和 Git 状态；每个工作包开始前，将待改的源码/测试文件快照到工作树之外。Windows overlay 分为旧、新两份：两份均从同一当前源码/用户删除状态构造，只从基线提交补入验证所需工程/资源；旧版只反向应用本包代码差异，不反向应用其他用户改动。WP1 改动前 `src/QPasteWnd.cpp` 在工作树中无修改，可用基线提交中的该文件作为其旧版对照。记录 Release x64、Debug x64、DittoUtil、警告数、七个现有单测和既有 UI/DB 样本结果。只将本工作包实际会触碰的行为做 characterization fixtures。
- **基线工件**：新增夹具统一放在 `tests/fixtures/refactor/`，由手工核对的旧实现输出或冻结样本构成，不得由待改实现自我生成。文本 SQL/配置清单使用 UTF-8 TSV 或 SQL；剪贴板和网络样本存二进制，并附格式、长度和来源说明。建议固定路径为 `options-manifest.tsv`、`schema-snapshot.sql`、`clip-order.sql`、`clipboard/*.bin`、`network/*.bin`，UI 人工步骤记录在 `docs/refactor-validation/ui-smoke.md`。
- **验收**：Windows 构建基线可重复；旧/新版本使用同一依赖快照与输入；当前工作树未被恢复/清理。WP0 未完成前，WP2 及后续高风险包不得开始。无法建立基线的行为标注为阻塞项，不进入相应重构包。

### WP2：死代码与无效依赖

- **候选文件组**：
  - 选项/对话框：`OptionsQuickPaste.cpp/.h`、`OptionsUtilities.cpp/.h`、`SelectDB.cpp/.h`。
  - 旧窗口/工具：`DittoPopupWindow.cpp/.h`、`MagneticWnd.cpp/.h`、`MessagePumpThread.cpp/.h`、`SearchEditBox.cpp/.h`、`SystemTray.cpp/.h`、`DPI.cpp`。
  - 拖放/空壳：`DittoDropTarget.cpp/.h`、`MyDropTarget.cpp/.h`、`RecieveFile.cpp/.h`，以及 `QPasteWnd` 的未使用成员和拖入空处理函数。保留实际使用的拖出代码。
  - 第三方：`src/httplib.h`、`src/sqlite/lz4.c/.h`、`src/sqlite/sqcloud.c/.h`。
- **已知 include 清理点**：若候选删除经验证，检查 `OptionsSheet.cpp` 对 `OptionsQuickPaste.h` 的 include，`MainFrm.h` 与 `DatabaseUtilities.h` 对 `DittoPopupWindow.h` 的 include，以及 `QPasteWnd.h` 对 `SearchEditBox.h` 的 include。`ToolTipEx.h` 的 `SimpleBrowser.h` 是有效依赖，不删除。工程变更必须同时移除 `.vcxproj` 与 `.filters` 中的对应编译/头文件项。
- **必须保留/区分**：`SimpleBrowser` 在 `ToolTipEx` HTML 展示中使用；现用托盘为 `NTray`/`CTrayNotifyIcon`；`CFileRecieve`（`FileRecieve.*`）在网络接收路径使用，不能与 `CRecieveFile` 混淆。
- **动作**：逐文件确认全仓引用、资源/动态注册、宏、include、所有 `.vcxproj`/`.filters` 条目和第三方 amalgamation 引用。每个候选单独删除并同步调用方、工程及 filters。
- **通过条件**：移除后全仓无有效引用；Windows Release/Debug 链接通过；对应托盘、HTML 提示、文件接收、拖出、选项页和数据库工具冒烟均符合基线。若工程输入缺失，整个删除包不执行。

### WP3：选项访问器重复

- **范围**：只处理 `Options.cpp/.h` 中直接调用固定 `GetProfileLong`/`SetProfileLong`、键名静态、默认值固定、无额外缓存/校验/副作用的访问器。带边界校验、静态状态同步、动态键、路径回退、类型转换的接口继续手写。
- **方案选择门槛**：先做 10 个代表访问器原型，比较手写、X-macro `.inl` 和脚本生成对 IDE 导航、诊断信息、声明/定义一致性、维护成本的影响；只有净降低维护复杂度才采用。任何 `.inl` 或生成清单都计入行数和工程输入清单。
- **基线工件/测试**：`tests/fixtures/refactor/options-manifest.tsv`，每行包含 getter/setter、C++ 类型、ini 键、默认值、转换和副作用标记；由 `tests/test_option_manifest.cpp` 对 manifest 结构及冻结值做断言。改前、改后逐行 diff；散列仅作额外完整性校验。
- **通过条件**：公开方法签名完全一致；manifest 无差异；旧 ini 样本读值一致；Release/Debug 及所有调用点编译通过；无新增警告。

### WP4：Clip 持久化和排序

- **范围**：`Clip.cpp/.h` 中 `AddToMainTable`、`ModifyMainTable`、`MoveUp`、`MoveDown`、`GetNewOrder`、`GetNewLastOrder`、`GetNewTopSticky`、`GetNewLastSticky`。先共享确实相同的转义/SQL 构造片段；暂不拆分 `Clip.cpp`，直到工程登记可同步。
- **基线工件/测试**：`tests/fixtures/refactor/clip-order.sql` 冻结各分支的输入 SQL；旧 DB fixture 记录每条 clip 的 parent、sticky 状态、order 值及排序后的 ID 序列。新增 `tests/test_clip_order_sql.cpp` 锁定 SQL 文本，Windows 集成步骤执行旧 DB 移动操作并对照存储值和 ID 序列。
- **覆盖矩阵**：root/group × sticky/non-sticky × 上/下边界；另测空列表、单项、目标项不存在、组内/跨组边界和数据库重排。
- **通过条件**：SQL 参数/文本、事务边界、存储的 order 值和最终 ID 序列与基线一致；schema 快照不变；旧 DB 打开/升级通过。逐字 SQL 相同不是唯一标准，结果集必须相同。

### WP5：聚合器公共步骤

- **范围**：先比较 `CF_TextAggregator.cpp` 与 `CF_UnicodeTextAggregator.cpp` 中分隔符、终止符和 HDROP 展开的共用部分；优先抽纯缓冲区辅助函数。保持 `IClipAggregator` 和格式类数量不变，不把格式实现并成总聚合器。
- **基线工件/测试**：`tests/fixtures/refactor/clipboard/` 的固定输入/输出二进制对及 manifest；新增 `tests/test_clip_aggregators.cpp` 覆盖零输入、一项、多项、空项、ANSI 转换、Unicode NUL、RTF、HTML、DIB/PNG、HDROP 路径顺序及文件名终止符。
- **通过条件**：格式集合、总长度、每字节输出、错误返回和资源释放均与基线一致；编译注册和剪贴板粘贴冒烟通过。

### WP6：大型 UI 源文件整理

- **顺序**：先评估 `QPasteWnd.cpp` 的重复动作（列表排序收尾、粘贴完成处理），再评估 `QListCtrl.cpp` 绘制职责；`MainFrm.cpp` 与命令行解析最后处理。
- **首批候选**：`DoMoveClipDown`、`DoMoveClipUp`、`DoMoveClipLast`、`DoMoveClipTOP`、`OnMakeTopSticky`、`OnMakeLastSticky`、`OnRemoveStickySetting` 中重复的 root/group comparator 选择，可评估抽一个仅负责排序的 helper；选中项恢复、刷新和重绘保留在各调用点，因为 `DoMoveClipLast` 与 sticky 移除分支的副作用并不完全相同。`OpenID` 和 `OpenSelection` 的粘贴成功/错误反馈也有重复实现，但必须保留单项直接委派、多项选择、组进入、日志与窗口自动隐藏的差别。
- **QListCtrl 拆分候选**：绘制簇包括 `OnCustomdrawList`、`HslToRgb`、`DrawCheckerboard`、`DrawCopiedColorCode`、`DrawRtfText`、`DrawBitMap`；消息映射和输入/选择状态函数留在原文件。先抽/移动定义并运行像素级/主题冒烟，再决定是否保留拆分；不为满足某个最大行数而拆。
- **边界**：拆文件只移动类成员定义，不新增类/抽象；每个 MFC message map 仅保留一份定义。对排序/粘贴 helper 逐处列出副作用差异，保持选中 ID、焦点、计时器、窗口显示状态、线程消息时序。
- **工程要求**：每新增 `.cpp/.h` 必须同时登记到 `.vcxproj` 和 `.filters`；当前文件缺失时禁止拆文件。
- **通过条件**：Release/Debug 构建、资源 ID 和 project consistency 检查通过；Windows 冒烟对比固定窗口尺寸/DPI/主题下的布局、焦点、选择项、列表顺序和粘贴结果。最大行数仅作可读性提示，不作硬门槛。

### WP7：网络和 include 收敛

- **网络范围**：`Server.cpp/.h`、`Client.cpp/.h`、`SendSocket.*`、`RecieveSocket.*`、`ServerDefines.h`。先记录 V1/V2 固定报文字节和尺寸断言，再判断是否能共享纯 `SendAll`/`RecvAll` 辅助；不合并握手、错误恢复或协议字段处理。
- **基线工件/测试**：`tests/fixtures/refactor/network/` 保存 V1/V2 输入/输出报文及解析结果；新增 `tests/test_network_wire_compat.cpp` 覆盖结构尺寸、字段偏移、短读、短写、断连和错误路径。文件传输端到端测试仍在 Windows runner 执行。
- **include 清理**：只删除本次改动文件中编译器确认无依赖且完整构建通过的 include，不做全仓机械 IWYU。
- **通过条件**：报文字节、握手、错误码映射和线程日志状态顺序与基线一致；网络回环及文件发送/接收冒烟通过；构建警告不增加。

## 验证命令与总验收

当前 Linux 可重复执行的便携测试：

```sh
for t in clip_row_flags list_layout_math list_query_builder; do
  g++ -std=c++17 -Wall -Wextra -I src "tests/test_${t}.cpp" -o "/tmp/test_${t}" && "/tmp/test_${t}" || exit 1
done
```

Windows runner 上执行：所有 `tests/test_*.cpp`，XML parity（含 tinyxml2 与语言/主题数据），`msbuild CP_Main_10.sln /p:Configuration=Release /p:Platform=x64`、Debug x64、DittoUtil；以及 `scripts/check-vcxproj-consistency.ps1` 和 `scripts/check-resource-ids.ps1`。在工程文件恢复到隔离 overlay 前，这些命令只记录为不可运行，不记为通过。

整体验收要求：

1. 本轮改动触及的行为都有独立基线和逐项对照结果；所有可运行测试全绿。
2. Windows Release/Debug 与 Addin 链接通过，警告不增加；工程和资源检查通过。
3. 配置 manifest、schema 快照、排序结果、剪贴板字节、网络报文逐项一致。
4. 固定 Windows 环境下 UI/线程冒烟结果一致；所有环境缺口明确列出。
5. 最终报告分列“死代码删除、重复逻辑合并、文件职责调整、第三方清理”，同一统计脚本计数 `.cpp/.h/.inl` 并明确排除项；不以单一行数阈值替代可维护性与行为证据。

## 停止与回滚规则

- 任何 golden fixture 或旧 DB 对照不一致，立即回滚当前工作包，不修改预期值去迁就新实现。
- 出现新增警告、project/filter 不一致、资源缺失或 UI/线程差异时，停止后续工作包，先修正本包。
- 当前树缺少必要构建输入时，只继续不需要改工程登记且有可执行测试的工作；其余工作列为“待 Windows overlay/项目输入”，不做未经验证的源码删除或拆分。
- 每个包单独提交，回滚范围为对应提交；不使用整分支回滚覆盖用户已有修改。

## 本轮状态

截至 2026-12-05 的本轮复核，`.omx/ultragoal/goals.json` 已记录 G001–G006 完成，G007 处理中；这表示有界代码测试范围的 checkpoint，不表示完整 Windows 产品验收。最新 Linux 套件为 13 通过、0 失败、4 项 deferred，WP7 旧/新 wire/socket sanitizer 测试通过。WP3 生产宏展开、WP4 抽取的生产移动方法（FakeDB 边界）、WP5 聚合器及 WP6 动作测试已补强；WP3 十组访问器/16 方法的手写、X-macro、脚本生成回顾性比较已通过，预期诊断反例也被拒绝；这不能倒推原始采用前已比较。最终独立质量门仍在收尾。详见 [最终核验记录](refactor-validation/final-audit.md)。

2026-12-05，用户明确接受当前项目最新版本构建文件作为基线，现有 `CP_Main.vcxproj`、`CP_Main.vcxproj.filters`、`CP_Main_10.sln` 和 `vcpkg.json` 的保留已有授权；接受记录及文件哈希见 `.omx/evidence/final-20261205/accepted-build-baseline.json`。该接受不证明历史恢复授权。用户随后明确接受三项流程偏差，当前实现与回顾性验证进入独立最终审查。

Windows 构建、主题/XML、原生剪贴板/UI、数据库升级、CryptoAPI 和文件传输端到端仍未运行；按已接受范围，它们是非门槛项，但不能推断为通过。历史串行验收未获证明、WP3 比较为回顾性、未逐包提交三项审计事实永久保留，已获接受，不再作为最终结项阻塞；不能仅凭后补 checkpoint 宣称原始执行过程已满足。总目标尚未结项，仍待当前实现的独立最终代码/架构审查和质量门。
