# Sony XAVC-S 写卡研究

当前状态：2026-12-03。独立 [GUI](src/gui/README.md) 可向已初始化的
SD 和 CFexpress Type A 卡追加 XAVC-S MP4。用户已在 ILCE-7M4 上确认
[上一版流程](docs/gui-writer-verification.md#2026-12-02-gui-append-and-physical-media-trial)的双卡测试片段可回放。
[重构版](docs/gui-camera-playback-handoff.md)在两类实卡上分别走通卡上直接编码和本地暂存，
用户在 ILCE-7M4 上报告本轮播放与音频正常；该批样本不是由 `r28` 冻结版写入。
`r30` 冻结版另行写入两张实体卡；用户确认 SD `C0016`、CFexpress Type A `C0013`
均在 ILCE-7M4 上[正常识别和回放](docs/gui-r30-camera-playback-handoff.md)。
当前 [`r36` 免安装工程包](docs/gui-writer-verification.md#r36-encode-workspace-diagnostics)
区分目标卡与本地编码空间不足，并保留已退出的编码工具的错误；
同内容压缩版约 59.35 MB，仍不是公开发行版。
[`r42` 紧凑运行包](docs/gui-r42-compact-packaging-handoff.md)把程序本体
改成单文件 EXE，解包后 45,825,914 B（43.71 MiB），低于 50 MiB 目标；
对应源码另放一个 ZIP。它保留完整 Qt、软件 OpenGL 回退和媒体工具，
已通过 272 项源码测试及本机启动、媒体成功/失败、离屏自检，但尚未
重新做实机、干净 Windows 或跨屏验收。
[`r57` 紧凑 onedir](docs/gui-r53-compact-onedir-handoff.md)以 r36 为基准，
保留解压一次后直接运行、不会在启动时复制完整目录的布局；运行
`_internal` 为 43,785,947 B，完整运行 ZIP 解包总量为 47,972,198 B，
两者都低于 50,000,000 B 的磁盘目标。随包源码改为独立 ZIP，解包为
16,482,269 B，并与运行 ZIP 配对交付。持久构建输入放在仓库根目录的 `build-inputs/`，
不再依赖会被清理的 `output/`。它保留 Qt 软件 OpenGL、离屏平台、JPEG 和
FFmpeg/ffprobe，通过 279 项源码测试及四个冻结程序自检。较早一次同机
GUI 采样工作集约 78 MB，不能把该数值和 50 MB 磁盘预算混为一谈；
尚未重做实机、干净 Windows 或跨屏验收。
ILCE-7RM5 尚未验证；更老的 BIONZ X 和更新的 BIONZ XR2 未测试。
下面的 11 月研究、工具和复现手册针对旧 SD 流程。

## 从哪里开始

- 全部产出、可复用工具、成功样本和交付边界：`docs/deliverables.md`。
- 宽松片段枚举、删除原理及离线预演：`docs/sd-clip-management.md`。
  已有枚举与本地副本删除验证；没有开放真实卡删除执行入口。
- 机身随机删除六段后的文件/编录/原厂函数交叉核对：
  `docs/experiments/0035_camera_delete_observation.md`。当前卡剩余52段，
  不代表本轮已重新确认全部机身播放。
- 普通删除为何重算头部日期、XML如何原位移动和填空：
  `docs/experiments/0036_firmware_delete_lifecycle.md`，两份编录均已逐字节重建。
- 当前结论、各配置实机结果和未解决问题：`docs/current-status.md`。
- 一个新片段需要的全部文件与编录操作：`docs/sd-xavcs-reproduction.md`。
- 码率控制的职责划分：`docs/bitrate-control-explained.md`。
- 4M配对实验：`docs/experiments/0029_4m_prof_diagnostic.md`。
- 修复数据库时撤记录、XML名称错误及修正：`docs/experiments/0031_repair_codec_name.md`。
- 最新列出反馈：`analysis/camera-observations-0031-result.json`。
- 长片段复用已有编码、接续C0007空号写为C0010：
  `docs/experiments/0032_mux_low_number_sd.md`，用户已确认正确播放。
  后续用户明确补充修复数据库后也正常播放：
  `analysis/camera-observations-0033-result.json`。
- 再次修复数据库后的只读观察：
  `docs/experiments/0033_second_repair_observation.md`；58个视频编号全部保留，
  C0010、C6520、C6521记录得到补全，C6522迁移到新的稀疏槽位。

## 必须保留的区别

图像压缩和码率分配使用**libx264原有机制**，本项目没有另写码率控制算法。
本项目负责参数选择、Sony封装/时序调整、SD编录和验证。

软件能解码、原厂库能读取、机身能列出、机身能播放是不同证据。
C6520/C6521修正后曾确认“能列出”；本次再次修复后，其数据库记录仍在且已补全。
C0010已另外获得本次数据库修复后仍正常播放的明确反馈。
该反馈不扩展到C6520/C6521；各阶段未单独报告的完整时长/音频/跳转不能补填。

`docs/experiments/`中的早期字段表保留研究历史，不是当前写卡规范。
记录起点、UMID、时间和校验等旧推断须以当前工具及后续固件证据为准。
不能凭片段编号判断它是否相机原生录制。

## 文件安全

卡接回电脑后先确认盘符、做新快照，再分析或写入。
新片段编号必须从当前文件、DATABASE和MEDIAPRO共同检查，示例编号不保留。
历史快照只能提供经依赖核验的模板，不能整库回写。
普通部署不覆盖已有片段；定点修正需要单独授权。未经明确许可不删除卡文件。
旧验证报告、原始媒体和原始实机反馈不追改为新的结果。

最近完整回归记录：`analysis/0036-regression-final.log`，355项通过。
这是当时版本的回归记录，不是所有未来改动的测试结论。
