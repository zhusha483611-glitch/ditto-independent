# WP6：UI 动作整理与验证记录

## 范围和清理计划（代码改动前）

2026-12-05：以当前工作树为基线，保留已有修改与删除。开始前将
`QPasteWnd.cpp/.h`、`QListCtrl.cpp/.h`、`MainFrm.cpp`、`CP_Main.cpp`、
工程与 filters 文件快照至工作树外 `/tmp/ditto-wp6-baseline-3_h8nx6c/`。
测试和评估由独立子代理执行；生产改动由主代理整合。独立审查在改动前检查计划，
改动后核对限定 diff 与测试覆盖，未发现阻断问题。

1. 先评估 QPasteWnd 七个排序动作与两个粘贴入口，冻结实际函数在外部边界桩下的行为。
2. 仅将七处 comparator 分支提取为 `SortListItems()`；选择恢复、刷新和重绘保留原调用点。
3. 仅将两处 `if (paste.DoPaste())` 成功/错误反馈提取为 `PasteClips(CProcessPaste&)`；
   局部 paste 对象的创建、配置、ID 填充、入口/出口日志与返回保留原处。
4. 再评估 QListCtrl 绘制成员的文件依赖与拆分收益。仅在满足成员移动边界且像素/主题冒烟可执行时保留拆分。
5. 最后检查 MainFrm 与命令行解析；没有独立冻结基线的路径不扩大改动。
6. 先跑旧实现，再跑新实现，最后核对限定差异、工程登记和可运行测试。

本次仅处理重复实现；没有选中死代码删除、命名清理或新抽象。
不新增产品 `.cpp/.h`，不改消息映射、共享样式、资源或工程输入。
新测试使用 Python 提取实际生产函数到临时 C++ 翻译单元，临时文件均在工作树外。

## 排序调用点的副作用差异

共同点：从列表取得选中 ID；在原有数据库/数组同步操作之后，仅当原 `sort`
条件成立时排序。`theApp.m_GroupID > 0` 使用 `GroupSortDesc`，其余（包括 0）
使用 `SortDesc`。保留现有 `std::sort` 和 comparator，不改为稳定排序。

| 调用点 | ID 遍历和更新 | 排序后的选择/刷新 |
| --- | --- | --- |
| `DoMoveClipDown` | 反向；进入选择判断前启用 repeat keys；MoveDown → Modify → Sync | `sort` 内 SelectIds → RefreshVisibleRows → RedrawWindow |
| `DoMoveClipUp` | 正向；进入选择判断前启用 repeat keys；MoveUp → Modify → Sync | 同上 |
| `DoMoveClipLast` | 正向；root/group 的 MakeLast 分开；完整加载时 Sync，否则从缓存 erase | 仅 `sort` 内 SelectIds；只要有选中 ID 就刷新/重绘，即使未排序 |
| `DoMoveClipTOP` | 正向；root/group 的 MakeLatest 分开；Modify → Sync | `sort` 内 SelectIds → 刷新 → 重绘 |
| `OnMakeTopSticky` | 反向；`sort` 初值 forceSort；MakeStickyTop → Modify → Sync | `sort` 内 SelectIds → 刷新 → 重绘 |
| `OnMakeLastSticky` | 反向；MakeStickyLast → Modify → Sync | `sort` 内 SelectIds → 刷新 → 重绘 |
| `OnRemoveStickySetting` | 反向；RemoveStickyInternal 成功时更新相应 sticky 字段并置 sort=true | `sort` 内刷新/重绘，**不恢复选择** |

前六个动作中的 `sort = SyncClipDataToArrayData(clip)` 是赋值，不是 OR 累加；
后一次 Sync 可覆盖前一次结果，forceSort 也可被覆盖。此次不修正此语义。
失败 Load 跳过当前 ID 的后续操作。移除 sticky 的 sort 则只在成功更新时置 true。
排序 helper 不取得/恢复选择、不改焦点、计时器、窗口、锁或线程消息。
`OnReloadClipInUI` 的相似排序分支属于异步刷新路径，本轮不改。

## 粘贴调用点与执行时序

| 入口分支 | 必须保留的差异 |
| --- | --- |
| OpenID，普通组 | 无指定格式时先 EnterGroupID(id, FALSE, FALSE)；成功日志为 Start OpenId → Entered group，直接 TRUE，无 End OpenId、paste 对象或反馈 |
| OpenID，clip/指定格式 | 局部 paste 配置不动，IDs.Add(id)；Start/End OpenId 含 ID 和 options；失败也返回 TRUE |
| OpenSelection，空 | GetSelectionItemData 后 count<=0 返回 FALSE，仅 Start Open Selection |
| OpenSelection，单项 | 直接 return OpenID；包括组进入，且无 End Open Selection |
| OpenSelection，多项 | IDs.Copy 保留选中顺序；不逐项进入组；保留 Start/End Open Selection；失败也返回 TRUE |

反馈 helper 的唯一顺序：

- DoPaste 成功 → OnPasteCompleted → 当 send-paste==FALSE 时 ActivateTarget →
  当 persistent && autoHide 时 MinMaxWindow(FORCE_MIN)。它是收缩，不是 HideQPasteWindow。
- DoPaste 失败 → 格式化 `Paste Error - %s` → popup.Show(原点, true) →
  SetTimer(TIMER_ERROR_MSG, 原 timeout, NULL)。不清除或添加其他计时器。

`CProcessPaste::DoPaste` 内部的 MarkAsPasted 线程启动、设置剪贴板、SendPaste/
ActivateTarget、消息泵顺序全部保留。关闭 send-paste 时内部与外层的两次
ActivateTarget 调用也保留。反馈 helper 不等待线程、不操作 OLE 数据源、不增加消息。
`OnReloadClipInUI` 的 maintain-search 早退、焦点 ID 清除、排序与 SelectFocusID 不动。

## Fallback/兼容路径分类

- 部分缓存的 MoveLast erase：有明确懒加载边界的既有兼容路径；保持刷新仍在 sort 外。
- 指定格式绕过 EnterGroupID、单项直接委派：入口契约；不以统一流程掩盖差异。
- 粘贴失败 popup+timer：保留错误证据的 fail-safe；不改返回值或吞并错误反馈。
- DoPaste 内外 ActivateTarget：既有重复调用，意图未由代码证实；为保持行为原样保留。
- QListCtrl 的 RTF RichEdit 清洗、未就绪缩略图预留空间、棋盘格非正步长回退：
  既有外部格式/异步加载/DPI 防护；本轮不改，未声称这些兼容分支已获运行验证。

没有新增 fallback、默认成功路径、异常吞并或第三方依赖；没有需要跨层设计的提取。

## QListCtrl 评估：本轮不拆分

六个候选成员 `.cpp/.h` 当前存在，但仅移动成员定义无法形成独立翻译单元：

- OnCustomdrawList 使用 TU 私有 static FillRoundedRect。
- DrawCopiedColorCode 使用 static ParseCssValue、OklchToRgb、g_colorNameMap、
  g_colorNameMapMutex，及 InitializeColorNameMap、成员 IsHexString。
- DrawCopiedColorCode 会修改显示文本和 rcText.left；DrawBitMap 也推进文本区域；
  DrawRtfText 惰性创建 formatter 和隐藏 RichEdit 子控件。它们不全是无状态绘制。

将非成员静态依赖一并移动会超出“只移动类成员定义”的本轮边界。
当前无固定 Windows 截图环境，不能执行拆分后保留所需的像素/主题冒烟，故不暂存
未经此验证的拆分，也不为行数指标改变链接可见性。QListCtrl 唯一 message map、
输入/选择/焦点函数和所有绘制定义均留原文件。

## 最后评估：MainFrm / 命令行

已按顺序完成只读检查，两个文件保持不变：

- MainFrm 的 `PasteOrShowGroup` 维护组热键的双击计时器，第二次执行 SendCopy；
  clip 分支临时覆盖并恢复 `m_bUpdateTimeOnPaste`，支持 -1 参数保留默认值，
  且无条件 OnPasteCompleted，没有此处的 popup/收缩。不能合并进新反馈 helper。
- `DoFirstTenPositionsPaste` 的 SQL 先按 bIsGroup、再 sticky 排序，
  ListQueryBuilder 现有主列表 helper 则先 sticky、再 bIsGroup。直接复用会改变
  前十项热键目标，需先独立冻结 SQL 与实际结果。
- `DittoCommandLineInfo::ParseParam` 中普通开关是忽略大小写精确匹配，uacpaste
  是区分大小写前缀，paste/edit/restart 是忽略大小写前缀；三个 ID 分支取最后一个
  冒号后执行 ATOI，当前不做严格数字校验。paste/edit 共享 m_clipID 且按参数顺序
  覆盖，每次解析仍委派基类；启动分发还有固定 else-if 优先级。
  没有这些兼容语义的独立基线，不因大型文件目标而改写解析。

## 验证与未运行项目

- 基线四项便携测试已用 g++ C++17、-Wall -Wextra -Werror 编译并通过：
  clip_row_flags、list_layout_math、list_query_builder、wp2_receive_shell_removal。
- WP6 旧/新动作基线：**通过**。先在改动前快照通过，再在两个 helper 落地后通过：

  ```sh
  python3 tests/test_wp6_ui_actions.py --source-root /tmp/ditto-wp6-baseline-3_h8nx6c
  python3 tests/test_wp6_ui_actions.py
  ```

  测试直接提取生产的七个动作、RemoveStickyInternal、两个粘贴入口、两个 comparator
  和已存在的 helper 定义，临时编译使用 C++17、-Wall -Wextra -Werror -pedantic。
  覆盖 root=-1/0、group=8、单/多选、遍历方向、空/缺失 ID、最后 Sync 覆盖、
  forceSort、部分缓存 erase、sticky 失败/未缓存、另一视图 sticky 字段保持，
  以及粘贴的 64 种选项/结果组合和早退/指定格式/单项委派。
  **仅外层编排已冻结**；SelectIds、DoPaste、焦点/窗口等仍为外部边界桩，
  不能由这些测试证明真实选择效果、内部双激活、消息泵或线程调度。
- 限定差异核对：**通过**。展开两处 PasteClips 调用、七处 SortListItems 调用并
  删除 helper 定义后，QPasteWnd.cpp 与本轮快照逐字节一致；header 只多前置声明和
  两个成员声明。QListCtrl.cpp/.h、MainFrm.cpp、CP_Main.cpp、工程与 filters 与快照
  逐字节一致。三个窗口类均各有且只有一份 BEGIN_MESSAGE_MAP。
- XML 补充工程核对：**通过**。ClCompile 的 160 项及 ClInclude 的 178 项在
  `.vcxproj` 与 `.filters` 集合完全匹配。此核对不替代原 PowerShell consistency 脚本。
- Windows Release/Debug x64、资源 ID、原 PowerShell project consistency：**未运行**。
  当前无 msbuild/cl/pwsh/wine；两项检查脚本、CP_Main.rc、resource.h、vcpkg.json、
  Shared 部分头文件及 Debug/Themes 等既有缺失，不恢复这些用户删除。
- CP_Main_10.sln、CP_Main.vcxproj、CP_Main.vcxproj.filters 当前存在；
  与旧方案中“工程文件缺失”的历史描述区分。此次没有新增需登记的产品源码。
- Windows 冒烟：**未运行**。桩边界测试不能证明 MFC 集成、实际系统焦点、
  剪贴板字节、数据库行为、线程调度或像素级一致。

## Windows 后续冒烟矩阵

旧/新使用同一 DB 快照、窗口客户区尺寸、选中 IDs/焦点、96/144/192 DPI，
逐一固定主题（Fluent Light、Fluent Dark、Classic 等实际可用主题）。记录每次操作前后
截图、窗口显示/收缩状态、焦点 HWND、选中 IDs、列表最终 IDs 和粘贴目标结果。

1. root/group × sticky/non-sticky，七个动作；覆盖首/末边界、空/单/多选、
   缺失 ID、完整/部分缓存、forceSort；核对存储顺序及刷新后最终选中状态。
2. 空/单/多项粘贴；组进入与显式格式；send-paste 开/关；persistent/autoHide
   各组合；成功/失败；maintain-search 与异步刷新开/关；保留日志、错误计时器和消息顺序。
3. 文本、颜色代码（含透明棋盘格）、RTF、未就绪/就绪缩略图及选中态，比较主题截图。

只有这些实际 Windows 门槛通过后，才能宣称完整满足用户给定的 WP6 通过条件。
