# WP7：网络兼容基线与收敛记录

## 代码改动前计划

2026-12-05，以当前工作树（含此前各包与并发工作）为准。开始前将九个范围内网络
文件、CP_Main.vcxproj 与 filters 保存至工作树外
`/tmp/ditto-wp7-baseline-so2ta67f/`；不恢复、覆盖或归入本包其他既有修改/删除。

并行任务：协议夹具与布局测试、实际收发函数的边界测试、独立只读审查；主代理
整合 runner、计划、工程登记与最小产品改动。测试先在旧源码执行，再对照改后源码。

1. 手工核对 Windows LLP64 的 V1/V2 offset、padding、默认字节与解析结果；
   在 tests/fixtures/refactor/network 保存固定输入/输出和 manifest，runner 不生成预期值。
2. 新增 test_network_wire_compat.cpp，直接测试抽取的实际类型声明/AcceptSendInfo，
   链接实际 SendExactSize、recv_to、RecieveExactSize、RecieveCSendInfo 等的边界桩测试。
3. 先冻结短读/写、断连、SOCKET_ERROR、timeout、取消、多密码与 V1/V2 补读门控；
   仅在等价重复确实存在时共享纯 SendAll/RecvAll，不扩大到握手、恢复、字段或日志。
4. 独立审查已确认各只有一个 send/recv 循环；接收有独立的 100ms 轮询、进度消息泵、
   取消和文字恢复，合并需引入策略/回调，收益不足。本包不提取通用 helper。
5. 旧基线测试通过后，仅在 ServerDefines.h 加固定 V1=360/V2=424 的 sizeof 断言，
   保留现有 +64 相对断言，不改变布局或运行时路径。
6. 新测试 CPP 在工程与 filters 登记为 None，保持独立测试入口，避免 main 链入应用。
   无新增产品编译单元。include 删除需要完整产品编译证据，当前不满足，因此不删。
7. 完成便携回归、限定差异核对及可执行检查，分列已通过与未运行的 Windows 门槛。

本包清理分类：重复逻辑已评估，无等价重复可删除；缺失测试是选中的主要改进。
死代码、命名、错误处理行为和跨层抽象不在本轮清理范围；UI/设计 N/A。

## 协议基线

Windows Win32/Win64 使用 4 字节 long/int/enum、2 字节 short，结构对齐 4。
V1=360、V2=424，AES 控制帧长度为 508/572（仅长度由现有源码确认，非真实密文验证）。

| 字段 | offset |
| --- | ---: |
| m_nSize / m_Type / m_nVersion | 0 / 4 / 8 |
| m_cIP / m_cComputerName / m_cDesc | 12 / 32 / 48 |
| m_lParameter1 / m_lParameter2 | 300 / 304 |
| m_md5 / m_manualSend / m_respondPort | 308 / 340 / 342 |
| m_cExtra / m_sha256 | 344 / 359 |

V1 尾 padding 在 359，与 V2 的 m_sha256[0] 重叠。AcceptSendInfo 复制 360 字节，
只有该 padding 为零时 SHA tail 才为空。按当前行为冻结，不借整理修复协议语义。
解析当前只检查声明 size 和实际长度，不验证 version、命令或字符串终止；允许额外尾部。
这些现状必须包含在夹具/边界用例中，不应把兼容测试称为输入安全验证。

## 兼容路径与潜在缺陷分类

- V1 先读 508、失败后仅已有 pending>=64 才补读 V2：明确旧协议兼容与 wrong-password
  fail-fast，保持调用/释放/日志顺序。延迟尾部可能被拒绝是原行为。
- 多密码先试 last-good，再主密码及候选数组；仅成功更新索引：配置兼容路径，原样保留。
- 仅 version>=2 且远端、本地 SHA 都非空时走 SHA；版本较旧或任一 SHA 为空时走 MD5。
  SHA 不匹配不再回退，但仍映射 MD5_MISMATCH。
  FileSend/FileRecieve 在本包范围外，只读记录；真实校验仍需文件传输端到端验证。
- recv_to 的 -1 与 -2、收 0、超时和取消是不同边界，不新增隐式重试。
- 已有风险（不在去重中顺手改）：V1 padding、宽 SOCKET 到 int 参数、timeout<100ms
  零轮询、Client 忽略部分 SendClipFormat/SendExactSize 返回、解密失败日志含配置密码。
  后两项分别是错误传播缺口/敏感日志风险，不能称为有依据的 fail-safe，也不删除证据来掩盖。

## 消息与线程顺序

普通 clip：START → 每格式 DATA_START → 密文数据 → DATA_END → END → CloseConnection 的 EXIT。
服务端每连接 ClientThread 开始 → RunThread → 命令日志/处理 → EXIT →
PostMessage(WM_ADD_TO_DATABASE_FROM_SOCKET) 交接所有权 → 连接线程结束。
文件请求：START → HDROP 格式 → END → REQUEST_FILES → 同连接收文件。
错误展示使用 SendMessage(WM_SEND_RECIEVE_ERROR)，取消时不展示错误。

多连接日志可以交错，验证每连接/每线程偏序，不能要求全局逐行顺序。
本包不修改 Server/Client/线程消息与所有权代码，桩测试也不证明真实调度。

## 验证记录

### 已执行并通过

```sh
python3 tests/run_network_wire_compat.py --source-root /tmp/ditto-wp7-baseline-so2ta67f --sanitize
python3 tests/run_network_wire_compat.py --sanitize
```

- 同一固定夹具对旧/新生产定义均通过。统一入口 test_network_wire_compat.cpp
  链接实际收发函数的临时 TU，同时执行布局、解析、短读写/错误/超时/取消/多密码/
  V1/V2 控制帧门控及 Linux 127.0.0.1 TCP 回环（2 字节适配器、peer shutdown）。
- 两次均开启 AddressSanitizer、UndefinedBehaviorSanitizer；没有诊断。
  新测试代码以 C++17、-Wall -Wextra -Werror -pedantic 编译。仅对原 recv_to 和
  RecieveExactSize 中三个已有未用局部变量，生成的测试 TU 在各函数周围局部 push/pop
  豁免 -Wunused-variable；不修改原函数、不全局关闭警告。
- 10 个固定二进制文件 SHA-256 核对通过；固定明文结构字节/字段解析通过；
  508/572 帧长计算通过。**真实加密密文、CryptoAPI 与 Windows ABI 未验证**。
- 额外编译期反例：将旧/新模拟声明中的两个 m_cDesc 同时增加 4 字节，旧有相对
  +64 断言仍允许编译，新两个绝对尺寸断言均拒绝，证明该护栏能捕获共同前缀漂移。
- XML 补充核对：ClCompile 160、ClInclude 179、None 157 项在 project/filters
  各自集合完全相同，没有重复项；src 顶层 CPP/header 无漏登记。新测试 CPP 仅为
  None，不在 ClCompile 中。此核对不替代原 PowerShell 检查脚本。
- 限定差异：Server/Client/SendSocket/RecieveSocket 的八个文件与本轮快照逐字节相同；
  ServerDefines.h 只新增两个 sizeof 断言和解释注释。include、协议字段、握手、恢复、
  线程消息与运行时日志路径均未改。
- 工程文件本轮只加三个测试/runner 的 None 登记；快照后另一并发任务增加的
  OptionsProfileLongAccessors.inl 登记保留，不算作本包改动。
- Python 语法与空白检查通过；工程保持原 CRLF，使用显式 cr-at-eol 检查选项，
  未以全文件换行转换消除差异。

独立最终复审已核对限定产品/工程 diff、固定夹具、runner、实际 TCP 回环及 CI 边界，
未发现该包有界改动的阻断问题；这不替代 aggregate 最终独立代码/架构质量门。
下列 Windows 项按已接受范围为非门槛项，仍必须保留未运行状态。

### 配置但未执行

新增 .github/workflows/network_wire_compat.yml：Linux 组合 sanitizer 测试，Windows
MSVC 直接包含实际 ServerDefines.h 的布局/解析测试。**本轮没有执行 GitHub Actions**，
Windows 任务即使将来通过，也只证明该独立测试，不等于完整应用构建、Winsock 或文件收发。

### 清理结果

- Dead code：未选中；没有删除源码或依赖。
- Duplicate removal：已完成有界评估，无足够重复，未新增 SendAll/RecvAll 层。
- Naming/error handling：为保持协议与错误行为未改；既有问题已单列，未以 fallback 掩盖。
- Test reinforcement：固定夹具、实际函数测试、编译期护栏及可持续运行入口已实施。
- UI/design：N/A。完整产品警告对照、静态安全扫描、Windows 端到端仍未运行。

## Windows 完整验收矩阵（未运行）

当前无 msbuild/cl/pwsh/wine，EncryptDecrypt/Encryption.h、Shared/TextConvert.h、
两项原 PowerShell 检查脚本与资源输入等既有缺失。工程文件存在不代表产品可完整构建。
不恢复用户删除，不把 Linux 宽度模拟/外部边界桩当作 Windows ABI、CryptoAPI 或端到端通过。

- Release/Debug x64（及使用的 x86/ARM64）构建，警告与旧快照对照；原 project/resource 检查。
- V1→新、V2→新，旧 V1 接收端拒绝 V2 的既有行为；V2 尾部立即/延迟到达。
- 主密码、last-good、其他候选、错误密码；普通 clip 的多格式/多 clip、UTF-8 字段、
  手动/自动发送、CF_HDROP、默认/自定义响应端口。
- 空文件、单 chunk、跨 chunk；SHA 相符、缺失 SHA 的 MD5、完整性检查关闭、
  SHA/MD5 不符的返回码/删除/日志；保持文件字节、路径与错误映射。
- 回环及两进程实际文件收发，短片段、半途断连、超时、取消、两连接并行；
  比较资源释放及消息偏序。

按 `docs/refactor-plan.md` 顶部已接受范围，上述 Windows 项不阻塞有界代码测试范围的
WP7 checkpoint；未运行项仍不构成 Windows 集成、原生网络或文件传输验收证据。
当前 WP7 仅实施兼容基线、实际函数的便携测试和固定布局护栏；未提取新的网络层，
未删除 include。G007 仍处于 in_progress，最终独立代码/架构质量门与持久化 checkpoint
尚未完成，不能宣称 aggregate 总目标已完成。详见 [最终核验记录](final-audit.md)。
