# 当前状态与证据索引

2026-12-02：独立 [GUI](../src/gui/README.md) 已在 ILCE-7M4 上取得
SD 和 CFexpress Type A 的实机回放反馈，见[短片双卡验证](gui-writer-verification.md#2026-12-02-gui-append-and-physical-media-trial)
与[双卡长片验证](gui-writer-verification.md#2026-12-02-long-clip-and-seek-trial)。
`r22` 是可写卡工程版，已通过开发机和
[现有 Win10 虚拟机的标准用户验收脚本](gui-writer-verification.md#r22-standard-user-checkpoint)。
来宾已装 VMware Tools 和 VC++ 运行库；尚未证明在无这些组件的 Windows 上的分发兼容性。
[重构版 `r25` 工程 ZIP](gui-writer-verification.md#r25-volume-wide-number-reservations)
已通过开发机的冻结程序验收和[现有 Win10 来宾的离屏标准账户冒烟测试](gui-writer-verification.md#r25-offline-win10-smoke-test)；
来宾交互验收尚未完成，不等同于公开发行资格。
[`r26` 工程 ZIP](gui-writer-verification.md#r26-native-workbench-transfer-control)
加入故障日志并通过开发机冻结程序验收。源码界面在原生 Windows Qt 下走通两条写卡路径，
目标为一次性本地夹具，不是实体卡。
[`r27` 工程 ZIP](gui-writer-verification.md#r27-verified-transfer-results)
显示已核验的最终文件和本地备份路径，补齐提交结果与卷身份检查，并通过开发机冻结程序验收。
[`r28` 工程 ZIP](gui-writer-verification.md#r28-engineering-zip)
补齐可选编录报告及直接写卡的目录预检，已通过 249 项源码测试和开发机冻结程序验收。
[冻结版双路径来宾验证](gui-writer-verification.md#r28-frozen-writes-in-the-existing-win10-guest)
已在现有 Win10 来宾的两块独立虚拟 exFAT 盘通过，并完成只读重挂核对。
[冻结版标准用户写入](gui-writer-verification.md#r28-standard-user-frozen-write)
随后在同一来宾的独立虚拟 SATA exFAT 盘通过 SD 布局本地暂存路径和
[CFexpress 布局直接路径及只读重挂](gui-writer-verification.md#r28-standard-user-direct-and-refusal-controls)。
两次程序目录均禁止写入，每次 300 个文件均未变化。原生界面仍运行于 Session 0，
该结果不等同于干净 Windows 或已登录桌面验收。
[`r30` 工程 ZIP](gui-writer-verification.md#r30-engineering-zip-and-playback-evidence-audit)
沿用 `r28` 的原始媒体工具并修正只读版提前拒绝写入的检查，已通过 250 项源码测试和
本机冻结版验收。随后通过其正常界面写入并核验了
[两类实体卡](gui-writer-verification.md#r30-physical-card-writes-through-the-frozen-gui)。
用户确认 ILCE-7M4 正常识别和回放了 SD `C0016` 与 CFexpress Type A `C0013`，
见[逐片结果](gui-r30-camera-playback-handoff.md)。
尚未在来宾复验该包。
开发机已登录桌面的[浏览和 Explorer 定位验收](gui-writer-verification.md#r30-signed-in-browser-and-explorer-control)
已通过，包含中文路径、缺文件禁用和扫描后文件变化拦截；仅覆盖真实 150% 缩放，
不等同于干净 Windows 标准用户或跨屏验收。
[`r31` 工程 ZIP](gui-writer-verification.md#r31-isolated-packaging-control)
隔离打包搜索路径，排除 43 个意外收集的系统运行库；应用逻辑和媒体工具未变。
通过 251 项源码测试、开发机冻结版验收和
[现有 Win10 来宾的已登录标准用户验收](gui-writer-verification.md#r31-configured-guest-signed-in-standard-user-control)。
来宾在 100% 原生缩放下正常启动，从系统目录加载 UCRT；该系统已装运行库，
不是干净 Windows 验收，也没有在来宾写卡。实卡回放批次仍为 `r30`。
[`r32` 工程 ZIP](gui-writer-verification.md#r32-commit-status-and-packaging-guard)
区分公布正式片段前停止与写入结果未确认，另加打包成品检查防止带入 UCRT/API-set DLL。
通过 257 项源码测试和开发机冻结版验收；写卡后端和媒体工具未变。
[`r32` 已登录来宾双路径写入](gui-writer-verification.md#r32-signed-in-configured-guest-dual-route-writes)
随后在两个虚拟 exFAT 分区通过，并完成各自只读重挂核对；不是实体卡或干净 Windows 验收。
2026-12-03 的 [`r33` 工程 ZIP](gui-writer-verification.md#r33-desktop-qt-packaging-trim)
仅精简打包依赖与调整压缩，约 61.0 MB；保留 Qt 桌面与图形回退、媒体工具和随包源码。
这是 r33 当时的布局，后续 r57 已改为运行 ZIP 与独立源码 ZIP 配对交付。
257 项源码测试和本机冻结版验收通过。
同一 ZIP 也通过了[已配置 Win10 来宾的标准用户双路径写入与只读重挂](gui-writer-verification.md#r33-signed-in-configured-guest-dual-route-writes)；
未重做实体卡测试，不等同于干净 Windows 验收。
在 1024×768 来宾桌面上，[125% 和 200% 原生缩放](gui-writer-verification.md#r33-native-dpi-bounds-on-a-small-guest-display)
均生效，但初始窗口超出工作区；两档的完整视觉与交互验收仍未通过。
[短写与原生 exFAT 空间耗尽](gui-writer-verification.md#late-allocation-short-write-and-native-exfat-disk-full)
已在新写卡后端覆盖：短写用注入测试；虚拟卷空间耗尽由实际写入触发，未改动正式编录。
新增两个回归后共 259 项源码测试通过，不改变 `r33` ZIP。
[五档同媒体双布局对照](gui-writer-verification.md#r33-identical-media-across-both-exfat-layouts)
使用 `r33` 源码在两种虚拟 exFAT 布局各追加五段，逐段核对媒体哈希和编录路径；
不是机身回放验收。
[虚拟 exFAT 实际盘符换绑](gui-writer-verification.md#r33-live-drive-letter-reassignment-on-virtual-exfat)
覆盖媒体复制和首次编录替换前两处，替换卷未改且未报告成功；原卷仍在线，不等同拔卡。
[写入中卸载虚拟 exFAT 卷](gui-writer-verification.md#r33-virtual-exfat-detach-during-transfer)
另覆盖公布媒体前及首次编录替换后两处；两次停止后只读重挂核对实际落盘状态。
这是系统卸载，不等同于实卡意外拔出或断电。
[`r34` 工程 ZIP](gui-writer-verification.md#r34-local-native-input-provenance-guard)
增加 67 个原生文件的本地构建输入核对，60.99 MB；应用源码和原生依赖未变。
261 项源码测试及本机冻结版验收通过，不等同于公开发行许可或重新实测。
[`r42` 紧凑运行包](gui-r42-compact-packaging-handoff.md)改用单文件 EXE，
运行时 ZIP 45,138,723 B，解包 45,825,914 B（43.71 MiB），低于 50 MiB 目标；
完整 Qt、`opengl32sw.dll` 软件渲染回退和固定 FFmpeg/ffprobe 均在 EXE 内。
对应源码单独为 15,699,576 B ZIP，不混入运行时体积。272 项源码测试、
writer edition、媒体成功/失败及离屏 Qt 自检通过。
这是本机打包与软件证据；r42 尚未重做实体卡回放、干净 Windows、跨屏或图形自动回退验收。
[`r57` 紧凑 onedir](gui-r53-compact-onedir-handoff.md)随后以 r36 为基准
保留直接运行的目录结构，删除未用 OpenSSL/Qt 载荷，并只对固定白名单执行
UPX 5.3.1 压缩。`r57` 延续该布局，但把完整源码从运行 ZIP 移到独立
源码 ZIP：运行包为 32,166,903 B，运行 ZIP 完整解包 47,972,198 B，
`_internal` 为 43,785,947 B；源码 ZIP 为 15,706,925 B、解包 16,482,269 B。
运行 ZIP 因此满足用户要求的 50,000,000 B 解包门槛，且不牺牲 UI、Qt 平台插件、
JPEG、软件 OpenGL 或 FFmpeg/ffprobe。持久输入已移到仓库根目录的 `build-inputs/`，
并由 `tools/prepare_gui_build_inputs.py`、`tools/run_media_build.ps1`
与 `tools/build_gui_portable.py` 复用。最终 ZIP 独立解包后的 writer edition、媒体成功、
媒体失败和离屏媒体自检通过，源码全量回归 279 项和打包专项 33 项通过。
较早一次同机 GUI 启动采样工作集约 78 MB、私有提交约 66 MB；这是磁盘
解包体积之外的另一项观测，不是 r57 冻结程序的新测量，也不等于 100 MB、
峰值或跨机器保证。
r57 尚未重做实体卡回放、干净 Windows、跨屏或图形自动回退验收。
[从 `r34` 随包源码离线复建](gui-writer-verification.md#r34-offline-rebuild-from-the-archived-source)
已在本机新建构建环境通过。冻结代码、标准库文件和原生依赖匹配，ZIP 总哈希不同；
尚不是独立主机复建或干净 Windows 验收。
FFmpeg/x264 也已[从随包源码离线重编](gui-writer-verification.md#r34-media-source-rebuild-and-encode-repeatability-control)：
两套工具的五档媒体验证均通过，但原工具和重编工具在同一多线程样本内各自存在重复编码哈希差异；
单线程对照匹配。未替换 `r34` 包内工具。
[阶段 C 同媒体样本](gui-r34-paired-camera-handoff.md)已用 `r34` 归档源码和原包媒体工具本地准备，
并通过两类旧写后快照的编录预检。当时 Windows 未挂载这两卷；
仍需重新连卡并授权追加，没有实机结果。
[r36 同媒体样本](gui-r36-paired-camera-handoff.md)已用 r36 归档源码和随包工具
重新准备，并通过两个旧快照的只读预检及双布局本地提交预演；本轮没有访问实体卡。
接卡后的只读预检入口已完成 5 项本地夹具测试；不创建写入回执。
单卡提交入口已完成 4 项本地夹具测试；事务内核对授权预检的两份编录哈希，
不改变普通 GUI 写卡规则，也不等同于 r36 冻结包实卡验证。
写后的只读复核也通过 4 项本地夹具测试；实卡日志与机身反馈尚未产生。
[虚拟 exFAT 原生对照](gui-r36-paired-camera-handoff.md#原生虚拟卷对照)随后
在既有断网 Win10 来宾用同一组入口走完两种布局，旧预检重试被拒，
相同样本在只读重挂后通过双卡编录、媒体与备份核对。
[60 份历史快照](gui-r36-paired-camera-handoff.md#历史快照批量核对)亦通过内存追加验证；
CFexpress 的 41 份均为文件独有的 `C0001.MXF`，不包含编录引用 MXF 的实证。
[7RM5 备份编录核查](gui-r36-rm5-catalog-evidence.md)确认 SD 中有四段
旁车标明 7RM5 的原生片段，且 r36 离线追加保留这些编录条目；
CFexpress 的同号对照片段来自 7M4，不能算作 7RM5 证据。
[`r34` 三分钟软件跳转](gui-writer-verification.md#r34-three-minute-software-seek-control)
通过全片解码和音视频时长核对；六个视频跳点和四个音频窗口与顺序解码一致。
这是本地软件证据，不是机内跳转结果。
[`r34` 在 1920×1080 的原生缩放](gui-writer-verification.md#r34-native-dpi-bounds-at-1920-by-1080)
中，125% 初始窗口完整放下，200% 初始窗口底部超出工作区 300 像素。
两档的基本可访问性操作通过；不算 200% 布局或跨屏验收通过。
[`r34` 原包媒体工具边缘输入对照](gui-writer-verification.md#r34-edge-inputs-with-the-bundled-media-tools)
通过无音轨、BT.601 矩阵、4:3、顶场优先隔行及四项叠加测试；仍是软件证据。
[`r34` 同内容压缩副本](gui-writer-verification.md#r34-standard-zip-recompression-control)为 59.35 MB：
253 个文件逐一哈希匹配，并通过 Windows 解包与本机验收。
[`r35` 工程包](gui-writer-verification.md#r35-local-claim-staging)修正本地标记刷盘失败后可能残留正式
`.pending` 的问题；263 项源码测试、冻结版虚拟卷双路径及本机压缩包验收通过。
UI 和媒体工具未变；未重做实机或干净 Windows 验收。
[`r35` 来宾运行时来源](gui-writer-verification.md#r35-loaded-runtime-origins-in-the-configured-guest)
四次采样观察到 VC++ 14.x 来自包内，UCRT 来自 `System32`；
这不是未安装运行库的干净系统证明。
[同一 `r35` 的来宾浏览验收](gui-writer-verification.md#r35-signed-in-guest-browser-and-explorer-acceptance)
在已登录标准用户桌面核对了合成 SD 编录的媒体字段、缩略图与缺文件占位，
实际 Explorer 单文件选中，以及文件时间变化后拒绝旧列表项；不涉及实体卡或跨屏缩放。
[`r35` 直接转码空间耗尽](gui-writer-verification.md#r35-direct-encoding-on-a-full-native-exfat-volume)
覆盖工作目录创建、容量预检及 FFmpeg 写入三个检查点；虚拟 exFAT 上均未公布片段、
未改变编录，释放空间后完整提交成功。该无界面测试不覆盖冻结版弹窗或实际拔卡。
[`r36` 编码空间诊断](gui-writer-verification.md#r36-encode-workspace-diagnostics)
区分目标卡和本地暂存，保留已失败退出的工具诊断；265 项源码测试、
原生虚拟 exFAT 故障重跑及开发机冻结包验收通过。精简 ZIP 在现有来宾的
标准用户桌面通过双路径写入及只读重挂，UI 和媒体工具未变。
[冻结版界面容量不足与重试](gui-writer-verification.md#r36-frozen-gui-capacity-refusal-and-retry)
在虚拟 CFexpress 布局上验证了目标卡提示、禁用提交、未改编录，
以及释放空间后在同一界面成功重试、只读重挂核对。
[发行输入核查](gui-r36-distribution-evidence.md)确认 `r36` 的 67 个原生文件
均有本地构建输入记录，已列明尚缺的上游源码、再分发证据和延迟导入验收；
不是公开发行批准或干净 Windows 实测。
[`r36` 全新离线 Win10 运行验收](gui-writer-verification.md#r36-fresh-offline-windows-10-runtime-control)
复用现有 VM 和一块全新临时系统盘，在未另装 VMware Tools 或 VC++ 运行库的
LTSC 上用标准账户通过启动、媒体成功/失败和已观测路径的无控制台窗口检查。
这条记录只覆盖自动化运行自检。
[全新 Win10 标准用户交互写入](gui-writer-verification.md#r36-fresh-windows-10-interactive-dual-route-writes)
随后在另一块新装系统盘上通过 r36 的虚拟 CFexpress 直接写入和虚拟 SD 本地暂存；
两条路径分别通过只读重挂 7 文件核对，不等同于实体卡回放或图形回退验收。
[全新 Win10 片段浏览](gui-r36-distribution-evidence.md#干净-win10-浏览验收)
通过合成 SD 布局的片段字段、缩略图、中文路径实际 Explorer 选中和失效条目拦截；
只覆盖 96 DPI 的功能验证，未通过完整布局或跨屏验收。
[全新 Win10 软件 OpenGL 验收](gui-writer-verification.md#r36-packaged-software-opengl-on-fresh-windows-10)
随后确认独立探针用包内 llvmpipe 渲染并读回预期像素；冻结版 GUI 在软件模式设置下
通过基本操作，但在 GUI 进程中未观察到该 DLL，不等同于自动回退或跨屏验收。
[r36 原生缩放对照](gui-writer-verification.md#r36-native-windows-dpi-matrix-and-writer-reachability)
在 1920×1080 的现有 Win10 来宾覆盖 100%/125%/150%/200%；前两档初始即能看到
转码、写入按钮，后两档初始窗框超出工作区，最大化后还需滚动。未改 UI，未测跨屏。
[本机强制结束进程测试](gui-writer-verification.md#2026-12-02-local-writer-process-termination)
验证了中断日志、备份和后续写入拦截；不等同于真实拔卡或断电验证。
[重构后的 SD 实卡验证](gui-writer-verification.md#late-allocation-physical-sd-trial)（`C0014` / `C0015`）
与 [CFexpress 实卡验证](gui-writer-verification.md#late-allocation-physical-cfexpress-trial)（`C0009` / `C0010`）
各走通卡上直接编码和本地暂存两条路径，四段均已写入并读回，
用户在 ILCE-7M4 上报告本轮播放和音频正常，见[实机反馈和样本清单](gui-camera-playback-handoff.md)。
这是对本轮样本的总体反馈；样本由重构后的源码后端写入，而非 `r28` 冻结版。
[虚拟 exFAT 卷](gui-writer-verification.md#late-allocation-exfat-fixture-trial)
另验证了两次编录替换之间的进程中断；未验证真实拔卡或断电。
下文为 2026-11-14 的旧 SD 研究索引，不是新 GUI 能力或发行范围说明。
后续发现可以推翻推断；以下按观察阶段分别记录。
原厂读取仿真使用7M4固件6.02的库，不代表用户机身已确认安装该版本。

## 1. 现有能力

libx264负责H.264图像编码及码率控制；本项目通过FFmpeg设置参数，
生成Sony MP4、未压缩音频、逐帧附加信息、XML、缩略图和SD编录。
封装前后比较图像编码载荷、PCM、软件解码结果与时间戳，
并检查缓冲调度、采样表、元数据和原厂读取路径。

普通配置注册表仍只有以下五项，均为8-bit 4:2:0：

| 配置键 | 分辨率/帧率 | 视频目标码率 | 已有具体实机证据 |
|---|---|---:|---|
| hd25_5994 | 1080p59.94 | 25M | C6515正常回放 |
| hd50_5994 | 1080p59.94 | 50M | C6517正常回放 |
| uhd60_2997 | 2160p29.97 | 60M | C6518正常回放 |
| hd50_2997 | 1080p29.97 | 50M | C6519正常回放 |
| hd16_2997 | 1080p29.97 | 16M | C6520原文件正常回放；名称修正后已确认列出，另一次修复后数据库记录保留并补全 |

证据分别见实验0025、0026、0028及相应`camera-observations-*-result.json`。
“正常回放”不补写当时未单独报告的完整时长、音频或跳转。
相同配置的其他输入仍需要验证。

## 2. 4M不是新增的已认证普通配置

4M使用独立实验规格入口，记录编码目标、缓冲输入速率/容量和
Sony外层平均/最大码率声明。不能把这些参数混为同一个“码率”。

| 片段 | 帧率 | 实际视频目标 | Sony外层声明 | 实机/编录证据 |
|---|---|---:|---:|---|
| C6521 | 29.97 | 4M | 16M/16M | 首轮可播放；数据库修复后曾不列出；XML修正并重新编录后列出恢复，本次再次修复后记录保留并补全 |
| C6522 | 29.97 | 与C6521同一载荷 | 4M/4M | 首轮不能播放；原厂MP4属性查询状态3；本次旧槽129撤销、新槽132仍有稀疏记录，不代表能播放 |
| C6523 | 59.94 | 4M | 25M/25M | 首轮可播放，用户报告数据库修复后仍正常 |
| C6524 | 59.94 | 与C6523同一载荷 | 4M/4M | 首轮可播放，用户报告数据库修复后仍正常 |

原始A/B载荷比较仍是历史证据。C6521后来只修正了XML及编录，
不能把修正后的整个MP4哈希当作原始配对哈希。
同一视频因外层声明不同而被不同分类，不证明存在最低硬件解码码率。

## 3. XML与数据库修复

数值H.264等级40，在Sony XML中必须写`HP@L4`，不是`HP@L40`。
原生C6501、固件名称表、原厂节点检查及双向单字段对照均支持这一结论。
原厂XML载入返回0不保证基本信息能读取；本案错误名称导致后者返回3。

2026-11-13的修复只改变DATABASE，撤掉C6520/21/22记录，媒体未被删除。
2026-11-14按明确授权修正C6520/21的内嵌及旁路XML、MEDIAPRO目标属性，
并从当时当前库新增127/128号记录。完整媒体数据和索引不变，没有回写旧库。
在0031反馈阶段用户明确确认两段能列出；当时完整播放及再次修复后的保留情况待确认。

新的写前快照`backup/snap_20261114T005737`与上次写后快照相比：
仅DATABASE新增C6522的129号稀疏记录；C6520/21记录未改变，
元数据其余部分与媒体清单未变。这里只记录差异，不推断由哪项机身操作触发。
该差异见`analysis/0032-reconnected-card-diff.json`。

上述是0031/0032时的阶段记录。最新再次执行“修复影像数据库”后的快照为
`backup/snap_20261114T013129`：与C0010写后011354相比，只有DATABASE改变225字节。
78份元数据、155项媒体清单，无新增/删除；MEDIAPRO的58个Material全部不变。
C6520/21的127/128号记录和C0010的130号记录均保留，标志0x18变0x14，
共同引用新增131号视频属性记录（29.97p、标称16M），并补入时码及UMID引用。
这提供了名称修正后两段能经受本次数据库重建的**磁盘编录证据**，
不是修复后界面列出或播放的用户反馈。

C6522旧129号槽撤销，但新132号槽仍对应同一片段，保持0x18稀疏形式；
58个视频编号一个也未减少。不能将槽位撤销归纳为片段消失。
其XML仍为L40，MP4声明仍是4M/4M，本轮不改它，也不据此推断新的播放结果。
详见实验0033及`analysis/0033-repair-observations.json`。

## 4. 当前验证和部署约束

- 验证schema为6，独立名称校验不能复用生成器的名称拼接算法。
- 普通部署仍要求完整当前验证与资源哈希，不能接受媒体单独通过的报告。
- 诊断包须显式准入；预期拒绝只允许指定29.97p/B的原厂属性查询状态3，
  不能掩盖超时、其他错误或损坏媒体。
- 当前分配只能来自新快照。历史稀疏模板须验证当前全部路径/支持依赖。
- 每次写入后读回并快照，下一个写入从新状态重新准备。
- 三份片段资源加两份编录是普通新增路径；0031只修正已有片段的工具不是通用部署入口。

## 5. 长片段与下一步

`mux_playfull_ytb_1080.mp4`约176.043秒，已经编码为1080p29.97、4M、
High4.0、8-bit420和双声道48kHz PCM。编码结果在
`output/mux-0030-29/encode/base.mov`，无需重新编码。

旧`output/mux-0030-29/A/C0000.MP4`也含L40错误，仍禁止原样部署。
已在新目录中从已有编码结果重建正确名称、独立身份及验证证据。
按用户要求从C0007后选择空号：C0008/9已有资源，故使用C0010，
而不是较早本地计划的C6525。C0000仍只是旧本地占位名。

C0010写入时新增三份资源、更新两份编录；124条旧活动记录不变，
未删除或覆盖已有片段。写后快照为`backup/snap_20261114T011354`。
新包55项校验、原厂XML/编录读取和当时302项回归通过。
用户现已明确报告C0010正确播放，见`analysis/camera-observations-0032-result.json`；
这是该长输入的实机成功证据，完整时长、音频及跳转未单独报告。
随后用户再次修复数据库，本轮只读分析确认该记录保留并补全，关键媒体哈希不变。
用户随后明确补充“C0010其实修复后也是正常播放的”，独立记录为
`analysis/camera-observations-0033-result.json`。因此C0010现有本次修复后的
实机播放成功证据，不再只是磁盘编录保留。该反馈不适用于C6520/C6521，
也没有单独确认完整时长、音频、缩略图或跳转。
部署及编号见实验0032与`analysis/camera-test-round-0032.json`。
这不是仅改变编号的对照实验；不能将后续表现差异直接归因于低编号。

最新本地交叉检查：两份快照全部116条视频记录的原厂转换返回0，
9个关键MP4全哈希匹配、所有活动记录校验和及数组引用有效。
转换成功只代表数据库读取；例如C6522也返回0，不抵消其媒体属性查询的状态3。
本轮没有修改或删除卡文件。完整回归308项通过，见`analysis/0033-regression.log`。
卡上证据最后成功审计于2026-11-14 01:36:26（UTC+8）；
回归结束后额外复查时F盘已不可用，没有新的实时卡成功审计。

尚未解决：C6520/C6521本次修复后的实际界面/播放、更多修复循环的稳定性、
更低码率/其他缓冲配置、其他输入的覆盖范围及CFexpress。
不能由当前结果推出所有字段的必要性、通用最低码率或Sony规范认证。

## 6. 产出与交付

完整交付索引见`docs/deliverables.md`，包括操作流程、五项普通配置、
4M诊断与成功媒体、工具及测试、固件/EDIUS研究、快照与归档边界。
机器可读盘点为`analysis/deliverables-inventory-20261114.json`；
它整理本地文件和历史报告，不重新授予任何旧包写卡资格，也不访问实时卡。

## 7. 枚举与删除研究0034

交付整理及C0010补充反馈已提交为`fd22a67`。其后研究见
`docs/sd-clip-management.md`和`docs/experiments/0034_sd_listing_and_deletion.md`。
F盘当时不可用，本轮使用013129等已保存材料，没有新卡快照或真实卡写入/删除。

新增宽松枚举器从文件/快照清单、DATABASE、MEDIAPRO取并集，不因校验或解析失败隐藏候选。
在013129快照列出58段，C6522另有L40重建风险；未把无告警当作机身通过。
枚举、播放、数据库修复风险分开，非标准文件名、无编录和只有编录的条目仍可见。

原厂`sidb::Delete`与主机模型的8个单段样本及4次共享身份数组连续删除，整库字节一致；
3个负对照返回预期状态。C0010、带代理的C6352和不可播C6522的离线删除编录，
剩余57段全部通过原厂记录转换和MEDIAPRO查询。
仅在新建工作区局部副本中实际移除了C0010三资源、更新两编录，原媒体包未动。
完整回归335项通过，见`analysis/0034-regression.log`。

目前真实卡删除未实现/开放，自动清理重复记录、孤立文件、特殊take组合和失败恢复也未完成。
不能将离线预演当作实机删除验证。现有写入流程未改变，未声称普通配置或低码率覆盖扩大。

## 8. 机身随机删除观察0035

删除前快照`backup/snap_20261114T162158`与013129编录内容和媒体大小/修改时间相同。
用户在机身随机删除后接卡，快照`backup/snap_20261114T164015`保存72份元数据、
142项媒体清单，零错误；文件、DATABASE、MEDIAPRO一致减少
C6352/C6511/C6514/C6517/C6519/C6522六段。C6352代理同时消失，共19份资源。
剩余52个候选没有列出结构告警，但本轮没有重新实测其界面或播放。
C6517/C6519等成功证据仍保留于历史包和反馈，不因用户删除而撤销；
相应文件已不在当前卡上，不能继续把旧卡样本当作现存文件。

六次原厂删除指令与主机模型每步整库相等，实卡共享数组104/112/114分别减至30/2/2，
不擦槽位；其余75条内容、路径/视频支持和分配游标均未变。
复算与实卡仍相差头部0x8010的7字节及其4字节校验。
单独采用实测0x8010重算校验后才整库相等，不能写成底层Delete直接完全复现实卡。
该字段精确来自C6353既有的2026-12-14T11:59:55+03:00创建时间；
用户随后明确是逐个删除、没有执行“修复影像数据库”，
见`analysis/0035-camera-delete-user-feedback.json`；具体顺序仍未知。
因此不能以用户主动修复解释头部变化；内部调用路径仍未确认，
也未排除加载或自动一致性处理，不推断实际相机时钟改变。
MEDIAPRO减少六条、更新时间，保留22,528字节文件长度并增加尾部空白，其他条目不变。

原厂查询52段成功，75条内容顶层转换成功且完整输出与删除前相同。
8条照片内部0x406状态在删除前已存在，单独保留；52条电影内部读取均成功。
完整哈希142项媒体，其中137项有历史对照且全部相同，5项缩略图只有本轮新基线。
最终报告`analysis/0035-camera-delete-observations-v3.json`和完整边界见
`docs/experiments/0035_camera_delete_observation.md`。
新增工具`tools/observe_sd_delete.py`只分析保存快照，无写卡入口。
本轮是机身执行删除后的观察，不是主机工具真实卡删除验证。
完整回归343项通过，见`analysis/0035-regression.log`；文档链接检查另行通过。

## 9. 普通删除固件收尾0036

已定位普通删除上层`mpr::Edit`在ELF 0xad3c4..0xad410调用：
GetRootSet类型1→末项Select→日期打包→SetHeaderParam(3)。
普通删除本身会重算0x8010，不需要用户主动修复。
原始排序按记录本地创建日期（不作UTC换算）及后续分类规则，
本案选中C6353/record53；0x8018仍是修改时间。

原指令运行六次底层删除并执行该收尾，不从实测结果代入0x8010，
完整重建9,670,656字节DATABASE，SHA-256与0035删除后完全相同；
此前11字节差异由该普通路径得到完整解释。
这取代0035阶段“具体上层路径尚未定位”的研究状态，
但不冒充机身现场调用跟踪；锁、堆/集合存储和刷新通知等运行时边界明确建模。

MEDIAPRO固件按前一元素结束位置至本元素结束位置删除，
前移剩余正文并补0x20，保留原有逻辑结束后的尾部字节。
根createdAt另取当前时间作单独原位写入；其失败返回不被外层完整传播。
按该规则从删除前文件及最终数据库时间主机复现，22,528字节也与删除后完全相同。
DATABASE是原指令执行，XML是静态证据支持的主机规则复现，不能混称同等仿真。

证据见`docs/experiments/0036_firmware_delete_lifecycle.md`、
`analysis/0036-original-delete-postlude.json`、
`analysis/0036-mediapro-reconstruction.json`及
`analysis/0036-delete-lifecycle-evidence-v2.json`。
15个完整动态符号、14个恢复函数体和11个虚表槽已独立对照原始ELF。
本轮F盘不可用，只读保存材料，没有新快照、写卡或真实卡删除执行器。
最终完整回归355项通过，见`analysis/0036-regression-final.log`；
仿真运行时内存显式清零的补充调整后，另复测11项相关测试通过。
