# r36 发行输入核查

核查对象是 `output/XAVC-S-Writer-win64-r36-compact.zip`：
59,349,940 字节，SHA-256
`e6d7d4d08fe2eb509aa0fff7e2ec7161084aa05a2ba5ed0518b6ba6181639d59`。
核查在本地离线完成，不修改 ZIP。这是文件来源与技术验收清单，
不是上游背书或再分发许可。

## 已核对

- ZIP 的 253 个文件通过完整性检查。用包内清单重新核对全部
  81 个源码文件及归档、25 份声明文件和 Windows wheel 锁。
- 对 67 个原生文件重新计算哈希并解析直接和延迟导入。45 个文件逐字节
  匹配本地已锁定版本 wheel 的安装文件及 `RECORD`，19 个匹配本地
  CPython 构建目录，两个匹配封存的媒体工具；主 EXE 的 `.text`
  与 PyInstaller `runw.exe` 一致，**不是整个 EXE 相同**。
- 随包提供准确归档的自研源码、FFmpeg 8.0.3、x264
  `b35605ace3ddf7c1a5d67a2eb553f034aef41d55` 和 PyQt5 5.15.11
  源码发布包。媒体归档又与离线复建输入逐字节比对。PyQt5 源码
  归档的存在不证明它能重建打包用的 Windows wheel。

## 尚缺证据

| 组件 | 本轮新增线索 | 公开发行前所需证据 |
| --- | --- | --- |
| CPython 3.11.13 | 本地构建标记 `20251007`，离线 uv 索引指向相同标记的 Windows x64 `install_only_stripped` 归档；本地环境报告 OpenSSL 3.5.4、Expat 2.7.1、zlib 1.3.1 | 取得并验证原归档及上游摘要、构建配方和对应组件来源；`libffi-8.dll` 仍只有已匹配的本地字节，未确认其精确源码版本 |
| PyQt5 / Qt / SIP | 本地 Qt 编译及运行版本都是 5.15.2；软件回退的二进制含 `Mesa 12.0.0-rc2`、`LLVM 3.6.2` 及 `llvmpipe` 字符串 | 核对模块、插件及软件回退的确切构建来源、补丁、第三方声明和对应源码；字符串是调查线索，不是源码归属证明 |
| Microsoft DLL | Qt 目录的四个 VC++ DLL 版本为 14.26.28720.3，Python 目录的两个是 14.44.35211.0；Qt wheel 携带的 `d3dcompiler_47.dll` 版本为 6.3.9600.16384 | 对这七份具体文件核对来源和适用的再分发条款；不能仅凭文件资源里的 `for Redistribution` 字样得出结论 |
| Pillow / 其他 wheel / PyInstaller | 已匹配包内实际原生文件及 PyInstaller 引导段；构建环境的 Pillow 报告 libjpeg-turbo 3.0.3、LittleCMS 2.16 等 | 将构建环境的功能探测与确实装进 ZIP 的组件分开；仍需补齐准确来源和适用声明，尤其是原生扩展内嵌的库 |

额外的可验证运行问题：Qt wheel 的 `MSVCP140.dll` 延迟导入
`concrt140.dll`，后者不在 ZIP。既有 `r35` 启动和媒体准备的有限
模块采样没有观察到该 DLL，不能推出所有路径均不需要它，也不能
据此认定程序无法启动。下一次干净 Windows 验收应记录该文件在
OS 基线中是否存在，并检查正常写入和图形回退路径。后续
[全新 Win10 运行验收](gui-writer-verification.md#r36-fresh-offline-windows-10-runtime-control)
确认该环境的 System32 不含它，启动与媒体成功/失败自检仍通过；
[另一块新装系统盘上的交互写入](gui-writer-verification.md#r36-fresh-windows-10-interactive-dual-route-writes)
也通过了两条路径。[软件 OpenGL 对照](gui-writer-verification.md#r36-packaged-software-opengl-on-fresh-windows-10)
在不含该 DLL 的干净 LTSC 上成功加载包内软件渲染器并读回像素；该结果不覆盖
自动后端选择或其他图形路径。PE 清单
也不能代替对动态加载 DLL 的观察。

尺寸方面，`opengl32sw.dll` 和 `d3dcompiler_47.dll` 的压缩数据
合计 9,175,882 字节。即使仅从总大小里扣除这部分，仍约为
50.17 MB；这不是删减方案，两个文件均保留。三份随包第三方
源码归档另占压缩数据 15,367,448 字节，不能把隐藏源码当作
已满足分发条件。

## 源码归档压缩试验

对 r36 内的三份源码归档另做 XZ 高压缩对照。每份解压后的完整
TAR 流均与原档逐字节相同，包括目录、文件模式、顺序和填充；
三个候选也都通过 `xz --test`。对照按文件在原 ZIP 内的实际
压缩字节数计算，不把内层 gzip 大小误作外层 ZIP 占用。

| 归档 | 原 ZIP 占用 | 新 XZ 大小 | 节省 |
| --- | ---: | ---: | ---: |
| FFmpeg | 11,407,656 | 10,868,952 | 538,704 |
| x264 | 750,656 | 744,652 | 6,004 |
| PyQt5 | 3,209,136 | 2,276,240 | 932,896 |

三份合计节省 1,477,604 字节。若采用，预估整包约为
57.87 MB（未计清单及 ZIP 头变更），仍高于 50 MB 软目标。
重新压缩不增加对应源码覆盖范围，也改变了构建工具校验的
上游压缩档哈希。**不替换**原档或 r36 工程 ZIP，保留已验证的
构建输入、运行文件和图形回退。

复跑脚本为 `output/r36-measure-source-recompression.py`（需新的输出目录）。
原始测量见 `output/r36-source-recompression/results.json`，SHA-256
`d2fcacf78029a548bf102151ef1016e1000757d10c3e99a025e259e1b3a0f486`。

## 从随包源码离线复建

`output/r34-offline-rebuild.py --revision r36` 从 r36 精简 ZIP
取出并校验应用源码、构建配方、PyQt5 源码档和封存媒体工具。
同一开发机用新建 CPython 3.11.13 环境和新冻结缓存，仅从本地
wheel 缓存安装全部 13 个带哈希的构建依赖；未使用工作区应用源码，
未重新从 C 源码编译 FFmpeg 或 x264。

重建包的 253 个成员路径一致；只有主 EXE、标准库 ZIP 和清单的
成员字节有变化。155 个标准库条目内容、307 个冻结 Python 条目
（比较代码时去掉文件名字段）、冻结引导项和 66 个原生依赖通过
对照；引导程序 `.text` 相同，不代表整个 EXE 或外层 ZIP 相同。
重建包还通过同机的写入版标志、只读程序目录、媒体准备成功／失败和
控制台观察测试，253 个程序文件保持不变。没有用这个包写实体卡。

证据在 `output/r36-offline-rebuild/`。重建 ZIP 的 SHA-256 是
`b78f925a108adc2d42ea44771a703f35c9181b5761e33c72efc5b6f60052f51b`；
`comparison.json` 是
`e606f38484a5e5f7c5cb897a0adedb1a3599eac53d8db3fd43b0e3b03f5af0cc`；
`host-evidence/acceptance.json` 是
`b061df3de13daa45f41dfe47e99158554864641f4613ff0057ea7edfcbc67706`。
本次没有替换现有工程包，也不把同机复建当成独立主机复建、
完整第三方源码或公开发行许可的证据。

## 干净 Win10 浏览验收

用现有断网 VM 和在 `D:` 新建的一次性系统盘，启动全新 Win10
LTSC（19044）并以 `LabStandard` 登录。未装 VMware Tools、独立
VC++ 运行库或外部 Python / FFmpeg / Qt。测试的是原 r36 精简
ZIP；卡目录是本地 NTFS 上的合成 SD 布局，不需要或访问实体卡。

在原生 96 DPI 下，浏览页清楚区分数据库未记录、文件头声明
25.00 Mbps、实测视频码率 24.78 Mbps。分辨率、帧率、音频和
缩略图也与夹具和包内 ffprobe 对应。真实 Explorer 在带中文的
目录中只选中 `C0001.MP4`；缺文件条目禁用定位，扫描后改变文件
时间的条目被拒绝且没有打开 Explorer。测试结束时 5 份夹具文件
和 253 份包内文件不变，应用正常退出。

验收回执和截图在 `output/r36-clean-system-5/guest-readback/`。
`r36-clean-receipt.json` SHA-256：
`51358cbf83690cc1559882eda6346e9e3ff013b32ca6f79a4afa71b875cf5f94`。
已确认虚拟机关闭、原 VMX 哈希相同，未挂载的原系统盘大小和修改时间未变。
截图底部状态区有裁切；
本节验证浏览功能，不声称初始窗体完整显示，也不覆盖跨屏缩放。

## 复核入口

同一工作区使用 `output/r34-offline-rebuild/fresh-env/Scripts/python.exe`
执行 `-I -B output/r36-audit-distribution-inputs.py r36-distribution-input-audit-recheck.json`，
读取锁定构建输入并新建证据文件；拒绝覆盖原有结果。逐文件报告
`output/r36-distribution-input-audit-v2.json` 的 SHA-256 为
`c5cc3ba2d43ca12402b0567ee116e4703824d0055311197c951afa938e935d3a`。
保留 [r36 运行验收](gui-writer-verification.md#r36-encode-workspace-diagnostics)
作为独立证据。本次文件审计未执行干净 Windows 或实体卡验收。
