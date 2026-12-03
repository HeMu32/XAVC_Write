# r57 紧凑 onedir 交接

**状态：本机正式构建与软件验收完成；未访问实体卡，未重做干净 Windows、
跨屏或自动图形回退验收。**

本页记录以 r36 onedir 为基准的 r57 紧凑运行包，并取代 r52/r53 的产物记录。
目标是让运行 ZIP 中所有需要解包的文件不超过 50,000,000 B (软目标)，同时不牺牲功能。r57 是工程构建，不是公开发行批准。

固定构建输入现在保存在仓库根目录的 `build-inputs/`，不再依赖可清理的
`output/`。`tools/prepare_gui_build_inputs.py` 负责下载、哈希校验、创建锁定
环境、核对已有媒体 kit 与当前 ZIP；`tools/run_media_build.ps1` 负责可复用
编译和封存媒体 kit；`tools/build_gui_portable.py` 负责正式构建。
不要把缺少本地缓存误报成缺少源码定义，也不要用未锁定的环境或随意下载的
FFmpeg/UPX 替代。

## 交付物

| 文件 | 字节 | SHA-256 |
| --- | ---: | --- |
| `output/r57j-compact-onedir/XAVC-S-Writer-win64-r57j-compact-onedir.zip` | 32,166,903 | `f8b2b26f1b35b38d0b164fd1fd4838d4c22be9f7ca602e19a05b529371816bdc` |
| `output/r57j-compact-onedir/XAVC-S-Writer-win64-r57j-source.zip` | 15,706,925 | `067b3a5956a703905ce91e0ebfbc35ed70e31c137f3ccc373dd8d0d31257994f` |

保留的解包候选位于
`output/r57j-compact-onedir/candidate/XAVCWriter`，包含最终 manifest，
也是最终 ZIP 运行目录的逐文件来源。运行时目录的实测体积为：

| 范围 | 文件数 | 解包字节 |
| --- | ---: | ---: |
| 完整运行 ZIP 成员（EXE、manifest、notice、`_internal`） | 82 | 47,972,198 |
| 解包候选运行目录 | 57 | 47,644,160 |
| 运行所需的 `_internal` | 54 | 43,785,947 |
| `_internal` 之外的 EXE、manifest、notice | 3 | 3,858,213 |
| 独立源码 ZIP 成员 | 82 | 16,482,269 |

目标口径现在是**完整运行 ZIP 的解包总字节** 47,972,198 B，小于
50,000,000 B，余量 2,027,802 B。r53 的 `_internal` 虽然已低于门槛，
但其运行 ZIP 仍包含随包源码，解包总字节为 64,479,265 B；r57 把源码移出运行包，
才让用户要求的 50 MB 口径真正成立。运行包与源码包仍须配对归档。

## 技术方案

r57 保留 r36 的 onedir 结构，不改成每次启动都要解包的 onefile。运行包
解压一次后直接启动 `XAVCWriter/XAVCWriter.exe`，运行时不会再复制一份
完整程序目录。独立源码 ZIP 便于归档；r57 的精确源码不再塞进运行 ZIP，
但运行 manifest 仍记录完整源码清单，并把源码 ZIP 作为同一批交付的配套文件。

精简分为四层，每一层都由构建期或四个冻结程序自检把关：

1. **删除未使用的 OpenSSL 网络栈**：去掉 `_hashlib.pyd`、`_ssl.pyd`、
   `libcrypto-3-x64.dll` 和 `libssl-3-x64.dll`。应用所需的 SHA-256 由
   CPython 内置 hashlib 后端提供。
2. **删除未引用的 Qt/Pillow 载荷**：去掉 QtNetwork、QtDBus、QtSvg、
   qminimal、WebP/TIFF/ICO/GIF/SVG/TGA 插件、未使用的 Qt 翻译和
   Pillow WebP。保留 `qwindows`、`qoffscreen`、`qjpeg`、
   Vista 样式、中文翻译和软件 OpenGL。
3. **固定 UPX 5.3.1 白名单压缩**：只压缩已通过媒体、错误和离屏自检的
   Python/PyQt5/Pillow/pywin32/Qt 主 DLL/OpenGL 文件，以及单独的
   `qjpeg.dll`。UPX SHA-256 固定为
   `ec61b675940c2dae13d1fbff06dfce064f189ec046eb80a2319812f0a13956cb`，
   profile revision 为 2。
4. **不压缩危险路径**：`qwindows.dll`、`qoffscreen.dll`、成组 Qt 插件、
   FFmpeg 和 ffprobe 保持原始字节。此前的试验在这些文件被压缩后出现过
   媒体自检卡死，r57 不重复该风险。

构建器在写 ZIP 前执行四个冻结程序自检：writer edition、媒体成功、
媒体失败和 `QT_QPA_PLATFORM=offscreen` 媒体自检。随后重新打开运行 ZIP，
检查全部成员、原生文件哈希，以及 UPX 记录中的原始/压缩双哈希；另外单独
打开源码 ZIP 校验完整源码清单。构建失败不会发布半成品运行包。

## 持久构建输入与恢复

源码和锁文件仍在仓库内：

- `src/gui/requirements-windows.lock` 固定全部构建依赖。
- `src/gui/media-sources.lock` 固定 FFmpeg 8.0.3 和 x264
  `b35605ace3ddf7c1a5d67a2eb553f034aef41d55` 的源码归档哈希。
- `src/gui/build_media_tools.sh` 和 `src/gui/seal_media_kit.py` 固定媒体工具
  的构建和封存步骤。
- PyQt5 源码档的规范文件名和 SHA-256 固定为
  `PyQt5-5.15.11.tar.gz` /
  `fda45743ebb4a27b4b1a51c6d8ef455c4c1b5d610c90d2934c7802b5c1557c52`。

实际固定输入放在 `build-inputs/`，其结构如下：

| 输入 | 当前路径 | 固定 SHA-256 |
| --- | --- | --- |
| PyQt5 上游源码 | `build-inputs/sources/PyQt5-5.15.11.tar.gz` | `fda45743ebb4a27b4b1a51c6d8ef455c4c1b5d610c90d2934c7802b5c1557c52` |
| FFmpeg 源码 | `build-inputs/sources/ffmpeg-8.0.3.tar.xz` | `6136812ea6d4e68bdba27e33c2a94382711cdf4f8602ffef056ff792bd6f9818` |
| x264 源码 | `build-inputs/sources/x264-b35605ac.tar.xz` | `1d97faaff11402671cc05941417b7ef2ffeb902b7b55f4bb0a83cb1a267125eb` |
| UPX 5.3.1 | `build-inputs/tools/upx-5.3.1-win64/upx.exe` | `ec61b675940c2dae13d1fbff06dfce064f189ec046eb80a2319812f0a13956cb` |
| 媒体工具 kit | `build-inputs/media-kit-bundle/kit/` | `ffmpeg.exe` `466958cf58a89f15d5566b99185705f556fef3018dc420b979e58b5111907689`；`ffprobe.exe` `69e643aa5101f23c38c7d0fb310afd3abafa8eeec621d4411cd654ff4b641bfd` |
| 构建环境 | `build-inputs/env/` | Python 3.11.13，锁定的 13 个包 |

`build-inputs/cache/` 只保存下载或生成的中间文件，不作为最终输入依据；
媒体 kit 的最终交付目录是 `build-inputs/media-kit-bundle/kit/`。kit 的父目录
必须同时有 `ffmpeg-8.0.3.tar.xz` 和 `x264-b35605ac.tar.xz`，因为构建器
会从那里核对对应源码。

脚本分工：

- `tools/prepare_gui_build_inputs.py`：下载 PyQt5/FFmpeg，从固定 x264 提交
  生成并重压为锁定归档，解包固定 UPX；可选 `--prepare-env` 用 `uv` 创建
  Python 3.11.13 环境并按哈希锁同步 wheel，最后核对 kit 的工具和源码哈希。
- `tools/run_media_build.ps1`：从 `build-inputs/sources/` 复制两个固定源码档，
  调用 `build_media_tools.sh` 和 `seal_media_kit.py`，生成新 bundle；用
  `-ReplacePersistent -Confirm` 才能显式发布到 `build-inputs/media-kit-bundle/`。
- `tools/build_gui_portable.py`：使用 `build-inputs/` 的固定输入调用正式构建器，
  检查 PyQt5/UPX/媒体工具哈希、ZIP 和 `_internal` 体积。
- `src/gui/build_media_tools.sh` 和 `src/gui/seal_media_kit.py`：编译和封存媒体
  kit；kit 不能靠手写 JSON 伪造。

如果需要在另一台机器恢复，使用：

```powershell
& 'E:\anaconda3\envs\test311\python.exe' -B tools\prepare_gui_build_inputs.py --prepare-env
& tools\run_media_build.ps1 `
  -Work 'build-inputs\media-build-final' `
  -Bundle 'output\media-build-final\media-kit-bundle'
& tools\run_media_build.ps1 -ReplacePersistent -Confirm `
  -Work 'build-inputs\media-build-final' `
  -Bundle 'build-inputs\media-kit-bundle'
& 'build-inputs\env\Scripts\python.exe' -B tools\build_gui_portable.py
```

`test311` 的 `packaging` 是 `26.0`，锁文件要求 `26.4`；准备脚本只把现有
解释器当作启动器，`--prepare-env` 会让 `uv` 选择 Python 3.11.13 并按锁安装
wheel。不要用未锁定的 `test311` 直接构建。

若需要继续追溯 r36/r42 的历史源包证据，优先检查 Git 历史、既有
`docs/gui-writer-verification.md` 和已保留的历史 handoff；不要从被清空的
`output/` 目录推断历史包从未存在。历史 ZIP 只提供归档或哈希证据，不自动
证明当前工作树仍与它逐字节一致。

`test311` 的 Python 版本和各主要包接近锁文件，但当前
`packaging` 是 `26.0`，锁文件要求 `26.4`。因此不要把任意现有
`test311` 直接当成通过锁校验的构建环境。脚本实际执行的等价步骤是：

```powershell
$env = 'C:\Users\HeMu\Desktop\XAVC_Write\build-inputs\env'
& 'C:\ProgramData\miniconda3\Scripts\uv.exe' venv `
  $env --python 3.11.13
& 'C:\ProgramData\miniconda3\Scripts\uv.exe' pip sync `
  --python (Join-Path $env 'Scripts\python.exe') `
  --require-hashes --only-binary :all: `
  'src/gui/requirements-windows.lock'
& (Join-Path $env 'Scripts\python.exe') -c `
  "import importlib.metadata as m; print({k: m.version(k) for k in ['PyQt5','Pillow','PyInstaller','packaging']})"
```

媒体编译还要检查 Git Bash 的 `xz` 和 MinGW 的版本。当前机器上 Git 自带的
`C:\Program Files\Git\usr\bin\xz.exe` 不存在，但
`C:\MinGW\git\mingw64\bin\xz.exe` 存在。本次 r57 媒体构建还发现
MinGW 2.37 的 `windres` 普通 popen 路径会失败；`build_media_tools.sh`
在构建命令的 `WINDRES` 覆盖中使用 `--use-temp-file` 兼容参数，不改变
FFmpeg 源码或归档。`tools/run_media_build.ps1` 会从 `$PSScriptRoot` 推导
工作区路径，因此不依赖某个固定盘符或 checkout 名称。

在 Bash 中验证以下命令都能解析：

```bash
command -v sha256sum
command -v tar
command -v xz
gcc --version | head -1
```

预期 GCC 是 `x86_64-w64-mingw32` 的 11.2.0；不满足就不要启动媒体编译。
这不是要求修改 `build_media_tools.sh` 的固定配方，而是确认本机工具布局。

媒体 kit 的 `media-build.json` 必须由 `seal_media_kit.py` 在成功编译后
生成。它至少绑定两个源码归档、工具哈希、FFmpeg 配置、编译器版本、直接
DLL 导入和工程审查文本；手写一个只有哈希字段的 JSON 不能冒充通过封存。
`MEDIA-LICENSES.txt` 也必须来自同一构建和源码档，不能从任意 FFmpeg
安装目录复制。

如果只是验证程序启动或 UI，而不需要写卡和媒体编码，可以使用显式的
`--preview-no-media-tools`，但这会产生**可运行预览包**，不是完整写卡包。
r57 的正式目标仍然是带媒体 kit 和 `--enable-card-writing` 的完整包；不要把
预览包冒充完整包，也不要用它覆盖 r57 的实机证据边界。

## 运行时内存与磁盘

`_internal` 的 43.79 MB 是**磁盘解包体积**，不是进程占用。r57 的
onedir 模型在运行时不会把 `_internal` 再复制到临时目录。下面沿用同一台
机器上较早一次 GUI 启动 8 秒后的单次采样，不是 r57 冻结程序的新测量：

| 指标 | 数值 |
| --- | ---: |
| 工作集（Working Set） | 78,073,856 B（约 74.5 MiB） |
| 私有提交（Private Bytes） | 66,183,168 B（约 63.1 MiB） |
| 虚拟地址空间 | 约 2.2 TB |

虚拟地址空间是 64 位进程的保留地址，不是物理 RAM 用量。工作集会随
页面缓存、Qt 后端和操作阶段变化，不能把一次采样当作峰值或跨机器保证。
因此“运行时依旧占用约 100 MB”并不准确：当前观测的工作集约 78 MB；
若把私有提交与共享 DLL/文件页相加，口径也会不同，不能直接拿磁盘 ZIP
大小作比较。

r42 的单文件 EXE 是另一条路径：启动时会把内嵌运行时解包到临时目录，
所以会同时存在原始 EXE 和临时解包文件。r57 选择 onedir 是为了避免
这类启动解包复制，同时保留 r36 的直接目录布局。

## 构建方式

在项目根目录运行以下命令。所有输出路径必须是新路径；构建器拒绝覆盖既有
ZIP 或候选目录。先准备输入，再在新路径编译和封存媒体 kit，验证后
显式发布，最后构建：

```powershell
& 'E:\anaconda3\envs\test311\python.exe' -B tools\prepare_gui_build_inputs.py
& tools\run_media_build.ps1 `
  -Work 'build-inputs\media-build-final' `
  -Bundle 'output\media-build-final\media-kit-bundle'
& tools\run_media_build.ps1 -ReplacePersistent -Confirm `
  -Work 'build-inputs\media-build-final' `
  -Bundle 'build-inputs\media-kit-bundle'
& 'build-inputs\env\Scripts\python.exe' -B tools\build_gui_portable.py --revision r57
```

已存在并校验通过的 `build-inputs/` 可以跳过前两步，直接执行最后一条命令。
默认输出根目录是 `output/`；若 `output/` 已被清理或希望保留独立构建，
使用 `--output-root` 指定一个新的父目录。构建器会创建
`<output-root>/<revision>-compact-onedir/`，不会覆盖旧 ZIP。

`--compact-onedir` 是显式可选档；默认构建仍是 r36 风格 onedir。旧的
`--compact` onefile 支持保留。`--source-output` 对两种紧凑档都必需，
`--upx` 只允许和 `--compact-onedir` 一起使用。`--max-onedir-bytes`
默认是 50,000,000 B；构建器同时检查 `_internal` 和完整运行 ZIP 解包总量，
超限时失败。`--retain-onedir-candidate` 只在体积门槛和最终 manifest 都通过后
复制最终候选，不能覆盖已有目录。

## 已验证

- 正式构建器完成冻结、清理、UPX、四个自检、体积门槛、源码 ZIP 和运行
  ZIP 的读回校验。
- 最终 ZIP 解包目录的 `_internal` 为 54 个文件、43,785,947 B。
- 最终运行 ZIP 的完整解包总量为 82 个文件、47,972,198 B，低于
  50,000,000 B；运行 ZIP 不含 `source/`。
- ZIP 中 `qwindows.dll`、`qoffscreen.dll`、`qjpeg.dll`、
  `opengl32sw.dll`、`ffmpeg.exe` 和 `ffprobe.exe` 均存在；
  FFmpeg/ffprobe 和 Qt 平台插件未被 UPX 压缩。
- manifest 的 `compact_onedir.internal_bytes` 为 43,785,947，
  `runtime_zip_uncompressed_bytes` 为 47,972,198，
  `internal_size_limit` 为 50,000,000，UPX profile revision 为 2。
- 从最终 ZIP 独立解包后，writer edition、媒体成功、媒体失败和离屏媒体
  自检均返回成功。
- 源码全量回归 279 项通过；打包专项 33 项通过。
- 持久媒体 kit 由 `tools/run_media_build.ps1` 从两个锁定源码档独立编译并
  封存，工具与源码哈希由 `tools/prepare_gui_build_inputs.py` 重新核验。
- 新编译工具与旧持久工具不是字节相同；构建器按封存清单、源码锁和
  FFmpeg 组件 profile 验证，不宣称跨环境字节级可复现。

## 未证明

- r57 没有实体卡写入或机身回放反馈；r36/r42/r53 的旧实卡结果不能自动继承。
- 没有重新验证干净 Windows 标准用户、无 VC++ 运行库环境或跨屏/高 DPI
  布局。
- 软件 OpenGL DLL 已保留且离屏路径通过，但没有完成 r57 的自动图形后端
  选择和渲染像素验收。
- 本机进程内存是一次采样，不是峰值或跨机器保证；应把磁盘解包大小、
  工作集、私有提交和虚拟地址空间分开记录。
- 构建仍是本机同一工作区的工程复现，不是独立主机复建或公开发行资格。

## 交接边界

不要把 r57 的软件自检当作实体卡授权，也不要修改或删除 `F:` 或任何
实体卡文件。若继续精简，必须先证明新删除的文件确有替代路径，并保持
UI、Qt 平台插件、软件 OpenGL、JPEG、FFmpeg/ffprobe 和四个自检门槛。
若要改打包方式，优先修改 `src/gui/build_portable.py` 的显式档位，
不要把 r42 单文件或 r36 历史结果回写成 r57 的实机证据。
