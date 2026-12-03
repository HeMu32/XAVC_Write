看到F:\ 这是一个Sony相机的存储卡. 我们需要分析它的视频编录和视频流格式. 并且, 我们需要成功重新编码一个符合相机预期的视频流, 写入存储卡, 更新编录, 并在相机上成功回放. 
除非得到用户的明确许可, 不允许删除存储卡上的文件.

开始工作先读README.md和docs/current-status.md，再读相应实验与原始证据。
当前已具备部分SD格式的编码/封装/编录及实机成功路径，但不是任意输入保证。
图像编码及码率控制使用libx264现有实现；本项目不另写码率控制算法。
当前软件解码、原厂读取、列出、播放、音频/跳转和再次数据库修复结果必须分开记录。

这台电脑上安装了EDIUS,  一个获得Sony授权的编码XAVC格式的软件, 但是现有研究证明它编码的视频流并不总是能在相机上顺利回放, 偶尔在pach视频流后碰巧能在相机上回放 (请自行查看工作区), 还有Sony Catalyst Software, Sony原厂的软件. 还有相机固件的逆向工作, 也作为一种重要参考. 

做任何分析之前请务必查看MCP和工具集合, 选择最合适的工具. 

存储卡中有相机原生和人工构造的视频，不能凭编号判断来源。
例如C6501是原生参考，但C6507以后包含多轮实验，C6520/C6521也被定点修正过。
来源和具体配置应核对媒体哈希、manifest、实验记录及实机反馈，不沿用早期编号/码率猜测。
新增文件用当前快照检查所有文件名、DATABASE及MEDIAPRO后分配空号。
旧快照只能提供依赖完全匹配的模板，不允许将历史整库写回。
未经新的明确授权不修改已有片段；既有定点修正授权不自动扩展到其他文件。

在每次分析之前, 备份/创建snapshot其中的文件到.\backup\, 除了图片, 视频文件外.  对于不备份的文件, 记录其时间信息以便做粗略的差异分析. 备份之前访问既有的Snapshot来了解它应有的格式. 

.\docs\下存有对当前进展的总结. 需要注意文档不等于绝对可靠, 这是纯粹对更改进行分析得出的内容和推断, 随时可能被后续结论推翻. 

path中有ffmpeg和exiftool. 你可能会用得到. 

path中有mingw, 偶尔你可能会需要做精确操作或者比对. 避免用pwsh, 因为它可能有bug或者你不熟练; 复杂批处理任务优先Python. 

\include\ffmpeg\include 下有ffmpeg的头文件. \include\ffmpeg\lib 下有链接文件. 
ffmpeg的二进制 (dlls) 已经在系统path. 

你运行在一个管理员权限的账户上, 被允许使用管理员身份执行应用程序; 被允许下载所需的工具, MCP, 插件; 被允许逆向分析相机固件和以上提到的应用程序.

## 打包为紧凑发行包

当前打包方式、固定输入、已知边界和完整命令以
[`docs/gui-r53-compact-onedir-handoff.md`](docs/gui-r53-compact-onedir-handoff.md)
为准。该文件名保留历史编号，但正文描述当前的 r57 紧凑 onedir 流程；
若正文与脚本冲突，先核对 `tools/build_gui_portable.py`、
`build-inputs/input-manifest.json` 和实际产物，再同步修正文档。

- 可复用打包入口是 `tools/build_gui_portable.py`。首次恢复或核对输入先运行
  `tools/prepare_gui_build_inputs.py`；需要重编媒体工具时使用
  `tools/run_media_build.ps1`。不要绕过这些入口临时拼装 FFmpeg、UPX 或 wheel。
- PyQt5 上游源码、FFmpeg/x264 源码、固定 UPX、锁定 Python 环境和媒体 kit
  均放在 `build-inputs/`。它是持久构建输入，不得随着 `output/` 清理而删除；
  `output/` 只放可重新生成的构建结果和验证证据。
- 构建必须使用 `build-inputs/env/Scripts/python.exe`（Python 3.11.13 且按锁文件
  安装依赖）。环境 `test311` 只能作为准备脚本的启动器；它的版本即使接近锁文件，
  也不能代替经过 `requirements-windows.lock` 校验的构建环境。
- 50 MB 门槛按**完整运行 ZIP 所有成员解包后的总字节数**计算，不能只看
  `_internal`。运行 ZIP 与独立源码 ZIP 必须配对交付；运行 ZIP 不包含
  `source/`，但 manifest 必须记录完整源码清单和哈希。
- 精简不得删除或破坏 UI、Qt 平台插件、软件 OpenGL 回退、JPEG、
  FFmpeg/ffprobe 或写卡功能。任何排除项都必须有明确代码路径依据，并重新通过
  打包专项测试和四个冻结自检：writer edition、媒体成功、媒体失败、离屏媒体。
- 默认构建命令为
  `& build-inputs\env\Scripts\python.exe -B tools\build_gui_portable.py --revision <新编号>`。
  使用新的 revision 和新的输出目录，不覆盖既有产物；具体输入哈希、验证结果及
  未证明边界见上述打包指引。
