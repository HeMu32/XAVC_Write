# r42 紧凑运行包交接

**状态：本机正式构建与软件验收完成；未访问实体卡，未重做干净 Windows、跨屏或自动图形回退验收。**

本页接手 r42 的运行时/源码分离交付。目标是把独立程序的解包体积压到
50 MiB 以内，同时不删 UI、Qt 图形回退或媒体工具。r42 是工程构建，
不是公开发行批准。

## 交付物

| 文件 | 字节 | SHA-256 |
| --- | ---: | --- |
| `output/r42-compact-trial/XAVC-S-Writer-win64-r42-runtime.zip` | 45,138,723 | `933c8e3721d40be02481c077fedc1edfcb8ee70646fc2870620e05d5f352b2a6` |
| `output/r42-compact-trial/XAVC-S-Writer-win64-r42-source.zip` | 15,699,576 | `9b3cb981b5f36151dc8a7ceccd3901a58a616d6386c8aaaa3fe76311d13d0578` |

运行时 ZIP 解包为 28 个文件、45,825,914 B（43.71 MiB），距 50 MiB
上限 6,602,886 B。主要文件：

| 文件 | 字节 |
| --- | ---: |
| `XAVCWriter/XAVCWriter.exe` | 45,330,024 |
| `XAVCWriter/BUILD-MANIFEST.json` | 167,765 |
| `XAVCWriter/CARD-WRITER.txt` | 87 |
| `XAVCWriter/licenses/**` | 328,038 |

EXE 是 PyInstaller onefile，启动时在临时目录解包；这不是文件系统压缩。
源码 ZIP 有 82 个成员、16,446,924 B 解包内容，包含应用源码、测试、
打包脚本、两个媒体源码档和 PyQt5 源码档。

## 构建方式

在项目根目录运行：

```powershell
$env:PYTHONPATH = 'C:\Users\HeMu\Desktop\XAVC_Write\src\gui'
& 'C:\Users\HeMu\Desktop\XAVC_Write\output\r36-offline-rebuild\fresh-env\Scripts\python.exe' -B `
  'C:\Users\HeMu\Desktop\XAVC_Write\src\gui\build_portable.py' `
  --output 'C:\Users\HeMu\Desktop\XAVC_Write\output\r42-compact-trial\XAVC-S-Writer-win64-r42-runtime.zip' `
  --source-output 'C:\Users\HeMu\Desktop\XAVC_Write\output\r42-compact-trial\XAVC-S-Writer-win64-r42-source.zip' `
  --compact --enable-card-writing `
  --media-kit 'C:\Users\HeMu\Desktop\XAVC_Write\output\r34-media-source-rebuild\kit' `
  --pyqt5-source 'C:\Users\HeMu\Desktop\XAVC_Write\output\r36-offline-rebuild\source\third-party\PyQt5-5.15.11.tar.gz'
```

构建器生成临时 `.spec`，在 `Analysis()` 后过滤 `ucrtbase.dll` 和
`api-ms-win-*`，再由 PyInstaller 链接 onefile。不要把过滤放在运行时
hook 或 EXE 生成后；前者会让程序启动失败，后者无法安全改已封存归档。

`packaging_hooks/hook-PyQt5.QtGui.py` 显式加入 Qt 的 Windows
额外二进制，保留 `opengl32sw.dll`、ANGLE 和 `d3dcompiler_47.dll`，
只排除未使用的 `qwebgl.dll`。构建后强制要求 `qwindows.dll` 和
`opengl32sw.dll` 存在，缺任何一个都不能产出包。

UPX 已从正式构建器移除。此前 r36 UPX 试验的媒体自检以
`-1073740791` 崩溃；单文件体积不依赖不可靠的原生压缩。

## 已验证

- 正式构建器完成运行时 ZIP、源码 ZIP、manifest、许可文本和成员哈希的读回。
- 运行时清单记录 66 个原生文件；每个均绑定到已锁定 wheel、本地 CPython
  构建树或封存媒体 kit。29 个应用模块与冻结源码匹配。
- 运行时 ZIP 只有 EXE、manifest、notice 和许可文件；媒体工具只内嵌在
  EXE 中一次。
- EXE 内观察到 `qwindows.dll`、`opengl32sw.dll`、`ffmpeg.exe` 和
  `ffprobe.exe`；未观察到 `qwebgl.dll`、`ucrtbase.dll` 或
  `api-ms-win-*` DLL。
- 解包后的 `--self-test-writer-edition`、`--self-test-media`、
  `--self-test-media-errors` 和离屏 `--self-test-media` 均返回 0。
- 最终源码全量回归 272 项通过；打包专项 23 项通过。

构建期 manifest 把 manifest 自身大小也纳入 `runtime_uncompressed_bytes`，
并在超过默认 50 MiB 时拒绝发布。该口径是运行时 ZIP 内文件解包大小，
不含单独源码 ZIP，也不是 ZIP 压缩后大小。

## 仍未证明

- r42 没有实体卡写入或机身回放反馈；r36 的实卡与干净 Win10 结果不能继承。
- 没有重新验证干净 Windows 标准用户、无 VC++ 运行库环境或跨屏/高 DPI 布局。
- 虽然包内包含软件 OpenGL 回退，但没有完成 r42 的自动后端选择或渲染像素验收。
- 构建仍是本机、同一工作区的工程复现；没有证明独立主机复建或公开发行资格。

## 复跑和清理边界

运行时 ZIP 必须解包到新目录后测试，避免同一 `XAVCWriter.exe` 多实例共用
临时解包目录。验证自检时不要选择实体卡目录；这些入口只做本地媒体准备和
能力检查，不是写卡授权。

若清理旧试验，只能删除本轮已明确记录、可再生的 `output/r40-compact-trial`、
`output/r41-compact-trial` 和 `output/r42-validation`；删除前仍须核对绝对路径。
`r42` 的运行时 ZIP、源码 ZIP 及 manifest 是当前交付，不应删除。存储卡 `F:`
和任何实体卡文件均不得由本流程修改或删除。
