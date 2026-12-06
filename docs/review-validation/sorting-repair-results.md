# 排序专项修复与验证记录（2026-12-06）

## 范围与基线

续接会话 `01a248a9-b8d6-77e2-bf3b-5bc9458c3aa2` 的排序专项排查。
修复范围、优先级、影响和验收标准见 [sorting-repair-plan.md](sorting-repair-plan.md)。
本次恢复时工作树已包含排序修复及更早的重构、资源删除、构建配置修改；
不将整个 `git diff HEAD` 归为本轮新增修改，也不回退这些已有工作。
`/tmp/ditto-sort-baseline` 是此前保存的专项基线，不是干净的 HEAD。
本轮没有创建提交、推送、修改部署或取消既有 OMX 工作流。

## 根因、修复和影响

| 优先级 | 根因及复现条件 | 修复与影响范围 | 验证依据 |
|---|---|---|---|
| P1 | 已加载子集本地排序后仍按 SQL OFFSET 补页，产生重复和遗漏 | 排序操作重新查询；删除前使旧查询代号失效，删除后按真实 ID 恢复相邻选择 | 查询代号、真实 SQLite 删除/移动、选择恢复测试 |
| P1 | 异步请求、缓存提交及消息没有统一查询身份，窗口隐藏取消页后重开不补齐 | SQL/请求携带 generation，提交和消息均验代；重开补可见页和待选页 | production loader 确定性调度测试、首屏部分加载及跨页恢复 |
| P1 | 后台扩容 vector 时，界面路径无锁读写 | 缓存访问同步；HDROP 写入前在锁内核对 ID，防止更新到已换位条目 | query generation 测试与代码审查；HDROP 写入为静态锁协议检查 |
| P1 | CRC32 被当作内容身份；CRC 对非终止文本先无限扫描再截长度 | 候选 CRC 后核对格式及规范化字节；CRC 扫描按 HGLOBAL 长度限制，UTF-16 按双字节边界检查，CRC 长度以 size_t 保存并分段送入 DWORD API | 真实 CRC 碰撞、无终止符 ANSI/RTF、奇数字节 UTF-16、规范化一致性及 ASan/UBSan |
| P1 | CRC 表 new[] 对应了标量 delete | 改为 delete[]，不改变校验算法 | 实际 Crc32Dynamic 实现在 sanitizer 下执行 |
| P1 | 置顶修复使用错误排序域、遗漏叶组；脚本组置顶更新了全局字段 | 修复按实际域、保序、幂等并支持事务回滚；组置顶更新正确字段，替换保存失败时回滚 | sticky repair、保存事务和脚本调用断言 |
| P2 | 同排序键无唯一决胜项；RANK 并列不等于实际行号 | SQL/C++ 统一追加 lID DESC；完整排序键范围计数定位实际下标 | 比较器和 182 个 SQLite 查询场景 |
| P2 | 邻居查询未复用视图过滤；浮点中点持续耗尽精度 | 用实际过滤寻找相邻可移动项，精确绑定 double 并交换；端点并列时先保序规范化 | 四个排序域、隐藏项、重复移动、并列端点、持久化与回滚 |
| P2 | 首尾多选批次跨越已选邻居，导致内部反转 | 移动接口接收选中 ID 集合，禁止选区内部交换 | SQLite 顶底受阻、连续/分离选区及混合受阻批次 |
| P2 | 重查按行恢复选择，焦点被改为首个选中项 | 按 ID 恢复多页选择，独立记录焦点 ID 和选择锚点；完成后消费请求 | 三页乱序到达、非首项焦点、过滤回退及迟到消息 |
| P2 | 星标沿用旧分组上下文，菜单/快捷键刷新不一致，脚本 Top 错调 Last | 星标动作统一全局域，批次只刷新一次；修正脚本枚举和刷新路径 | UI production-body harness（控件边界由适配器替代） |
| P2 | 管理窗口快速粘贴列缺少升序、方向状态跨窗口共享 | 补齐比较器，方向与列状态归属对话框 | 每列正反排序和窗口隔离测试 |
| P2 | ±1 在 2^53 等大值处停滞，置顶末尾键可能撞 INVALID_STICKY | 通常保留 ±1，必要时 nextafter，跳过未置顶哨兵及保留既有零值规则 | 新增 order_key_extremes：四域、±1e300、哨兵、零值与精确入库 |
| P2 | HideQPasteWindow 用赋值替代 clearSearchData 默认值比较 | 改为 ==，显式 TRUE/FALSE 不再被覆盖 | query generation 条件断言及源码审查 |

## 涉及文件

生产代码集中在 `Clip.cpp/.h`、`QPasteWnd.cpp/.h`、`QPasteWndThread.cpp/.h`、
`ListQueryBuilder.h`、`DatabaseUtilities.cpp`、`DeleteClipData.cpp/.h`、
`DittoChaiScript.cpp`、`sqlite/CppSQLite3.h`，并补修 `Crc32Dynamic.cpp` 的数组释放。
测试集中在 `test_*sort*`、`test_*order*`、`test_clip_duplicates.py`、
`test_clip_save_transaction.py`、`test_query_generation.py`、
`test_selection_restore.py`、`test_sticky_repair.py` 和 `test_wp6_ui_actions.py`。
`scripts/run-tests.py --sanitize` 现在明确向重复判断/CRC harness 传递 sanitizer 参数。
没有添加第三方依赖；没有改动产品 UI 样式、剪贴板格式或网络协议。

## 验证边界

`python3 scripts/run-tests.py --jobs 4`：**29 passed, 0 failed, 4 deferred**（78.9 秒）。
首次整套 `--sanitize` 同样为 **29 passed, 0 failed, 4 deferred**（99.2 秒）。
最后另用独立 build-dir 复跑 sanitizer，以排除并行普通构建共享二进制路径对证据的影响。
`python3 scripts/run-tests.py --sanitize --jobs 4 --build-dir /tmp/ditto-sort-sanitized-final`：
**29 passed, 0 failed, 4 deferred**（54.2 秒）。
四项延后为 theme_colors、theme_tokens、xml_file_load、xml_parity；
另一个 windows_script_paths Python 条目成功退出，但其内部 PowerShell 用例因无 pwsh 跳过，
不能将 runner 的 PASS 当作原生脚本已通过。

production-body harness 抽取实际函数，使用 SQLite 或
控件/Win32 适配器，因此能检验具体排序和状态协议，但不能代替原生 MFC 消息循环。
`--sanitize` 只覆盖 runner 明确支持的 C++/专用 harness，其他 Python harness
并不自动获得 sanitizer。命令 ID 唯一性、资源下一个 ID 下限、顶层源/头文件工程登记、
project/filter 登记使用 Python 等价静态检查均通过。此主机没有 pwsh，未执行原生
PowerShell 检查脚本。限定修改源文件的 `git diff --check` 通过；全工作树仍有先前
工程 CRLF/语言 XML 等空白报告，本轮未为消除这些报告扩大改动。

## 剩余风险与待确认事项

1. **P1，冻结视图与后续分页**：启用 maintainSearchView 或关闭粘贴后刷新时，
   ProcessPaste 仍会修改数据库排序，已有缓存刻意保留旧顺序；后续 OFFSET 页可能与
   旧缓存不一致。该兼容性边界尚未消除。需要单独确定冻结视图是否采用不可变 ID/排名快照，
   再实现和测试；本次没有强制刷新来改变用户选项语义。
2. **P2，极限历史排序值**：±DBL_MAX 没有更远的有限浮点值，分配器保留原值以免写入
   Infinity；要保证此时仍能移到绝对首尾，需要事务内规范化完整排序域。NaN/Infinity/NULL
   历史键也尚未建立完整兼容性保证。普通有限值、2^53 和 ±1e300 已覆盖。
3. **Windows 验收未运行**：需在 Visual Studio Developer PowerShell 执行 Release/x64
   完整构建、四项平台测试、两个项目/资源脚本；实际交互需覆盖分组→星标、多选上下移、
   跨页置顶/取消置顶、焦点后粘贴/删除、隐藏重开、快速切换搜索、重启后顺序与旧库升级。
   当前 Linux 结果不能证明 MSVC/MFC 编译或 GUI 行为通过。
4. **性能未定量验收**：完整域规范化、选择 ID 的排名查询以及刷新重查需要在代表性大库
   测量延迟。没有将静态查询简化或便携测试运行时间当作产品性能证明。
5. **超大 RTF**：超过 CString 的 int 文本长度上限时，CRC 按原始字节计算，重复比较
   拒绝规范化匹配，以避免长度截断造成误判；未实际分配 2 GiB/4 GiB 数据做内存压力测试。

停止标准是已证实且可局部修复的问题具备回归证据，剩余兼容性/平台限制明确保留，
不宣称“所有问题已消除”或“原生产品完整验证通过”。
