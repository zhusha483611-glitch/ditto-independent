# WP3：固定键选项访问器方案比较

## 范围和时间边界

2026-12-05 补充核验：这是在既有 X-macro 实现之后执行的**回顾性比较**，
不是原改动前已经执行过十项原型的证据。它补充方案选择依据，不证明历史执行顺序。
未修改 Options 产品源码、公开接口或 21 行固定键清单；动态键、缓存同步、校验、
副作用和类型转换访问器继续手写。

脚本 `tests/support/compare_option_accessors.py` 比较十组实际访问器，共 16 个方法：

| 清单项 | 键/默认值 | 覆盖区别 |
| --- | --- | --- |
| GetLinesPerRow | LinesPerRow / 2 | 只生成 getter；带缓存副作用的 setter 不纳入 |
| Get/SetQuickPastePosition | ShowQuickPastePosition / POS_AT_CARET | BOOL 返回 setter、枚举式默认值 |
| Get/SetCopyGap | CopyGap / 150 | void setter |
| SetMaxEntries | MaxEntries | 只生成 setter；动态默认值的 getter 不纳入 |
| Get/SetExpiredEntries | ExpiredEntries / 5 | 固定默认值、void setter |
| Get/SetMainHWND | MainhWnd / 0 | 大小写敏感的已有键名、long 参数 |
| Get/SetCaptionPos | CaptionPos / CAPTION_RIGHT | 另一个符号默认值 |
| GetPort | SendRecvPort / 23443 | 方法名与持久化键名不同 |
| Get/SetDittoRestoreClipboardDelay | RestoreClipboardDelay / 750 | 长方法名、void setter |
| GetToolTipTimeout | ToolTipTimeout / -1 | 负默认值；带缓存 setter 不纳入 |

## 可复现比较

```sh
python3 tests/support/compare_option_accessors.py
# 可选：保留三份 C++ 原型和故意错误的编译诊断到新的外部目录
python3 tests/support/compare_option_accessors.py --output-dir /tmp/ditto-wp3-comparison-final
```

脚本中的手写声明/定义和十项期望清单为显式、人工可核对的比较样本。
从当前 `.inl` 选择的十项必须逐项等于该期望清单，完整产品清单仍须为 21 项。
三种实现共用既有 `test_option_production_macros.py` 的调用检查和 Profile 桩：

- 手写：显式声明和显式函数体，未通过生成器产生。
- X-macro：抽取 `Options.h` 和 `Options.cpp` 的真实宏块，使用选中的十项 `.inl`。
- 脚本生成：从选中清单生成普通 C++ 声明/定义，并逐字与手写原型对照。

每种实际以 `g++ -std=c++17 -Wall -Wextra -Werror -pedantic` 编译并运行；
检查 16 个函数指针类型、9 次 getter 的键/默认值、7 次 setter 的键/值和 BOOL 成功返回。
这检验的是访问器到 Profile 边界的参数和类型，不是注册表/INI 的实际读写。
未纳入的副作用 setter 和动态 getter 不由这些原型模拟。

另外分别把 `GetLinesPerRow` 的默认值改为未定义标识符 `WP3_INVALID_DEFAULT`，
要求三次编译均失败且诊断包含该符号。X-macro 错误还必须定位到
`OptionsProfileLongAccessors.inl:1`；保存原型前恢复正常内容。
临时目录自动清理，只有显式 `--output-dir` 时保留产物，不改产品文件。

## 实际结果和选择

本轮 GCC 13.3.0：三份正常原型编译及运行全部通过，三次故意错误均被拒绝。
外部运行产物位于 `/tmp/ditto-wp3-comparison-final/`，可用上述命令在新目录重建；
仓库内脚本和本记录为持久化证据，不依赖该临时目录继续存在。

| 维度 | 手写 | X-macro | 脚本生成 |
| --- | --- | --- | --- |
| 十项表示量 | 16 声明 + 16 定义 | 10 清单行 + 共用生产宏块 | 10 输入行 + 生成器 + 16 声明 + 16 定义 |
| 已运行的诊断试验 | 直接指向函数体 | 指向清单行，并显示宏定义展开说明 | 直接指向生成的函数体 |
| 声明/定义一致性 | 两处人工维护；本原型通过类型检查 | 两处从同一清单展开；本原型通过类型检查 | 同一生成器产出；本原型通过类型检查 |
| 导航推断 | 普通显式 C++ 符号，源文本可直接搜索 | 方法名在清单中可搜索；跳转表现取决于 IDE 宏索引 | 普通 C++ 符号可搜索，但还需追溯生成输入 |
| 维护代价推断 | 无工具步骤，但重复类型/键/默认值 | 小型封闭清单和现有宏，无生成步骤 | 需维护生成逻辑、重生成和漂移检查策略 |

表示量只比较本原型，不是产品净减行数；宏定义、清单、测试和生成器均有维护成本，
不可只计生成输出或把搬移视为减量。IDE 导航行是结构推断，未在 Visual Studio 实测。

对当前仅 21 项、语义单一且无副作用的固定清单，保留既有 X-macro：它统一声明/定义，
同时省去生成器及重生成流程。测试表明 GCC 诊断仍保留清单位置；不宣称其诊断或
IDE 体验普遍优于手写。若以后出现复杂表达式、状态同步或调用副作用，继续使用
现有手写边界，不扩展宏框架来吞并差异。本比较脚本是测试工具，不是产品生成步骤。

## 限制

- 这是回顾性选型证据，不能倒推实施前完成了比较，也不改变原审计日志。
- Profile 为桩，BOOL 是 host `int`；符号默认值使用既有便携宏测试的固定定义。
  旧 INI 样本另由 `test_option_manifest.cpp` 检查，不在本三原型试验中重做。
- 未运行 Visual Studio 导航、MSVC/MFC 全部调用点编译、Windows ABI、注册表或真实 INI。
- 诊断反例只证明这类未定义默认值会被拒绝，不代表所有宏错误都容易定位。
- 无产品行为改动；本记录不替代包门槛和最终独立复审。
