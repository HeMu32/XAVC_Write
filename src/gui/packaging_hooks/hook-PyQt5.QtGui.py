"""Collect the full QtGui runtime; compacting the DLLs caused a native crash."""
from pathlib import PurePath

from PyInstaller.utils.hooks.qt import add_qt5_dependencies, get_qt_library_info

hiddenimports, binaries, datas = add_qt5_dependencies(__file__)
# PyInstaller's QtGui hook omits the optional Windows OpenGL fallback binaries.
# The existing clean-Windows graphics path needs opengl32sw.dll, so retain the
# complete Qt wheel fallback set while still dropping the remote WebGL plugin.
binaries += get_qt_library_info("PyQt5").collect_extra_binaries()
binaries = [(source, target) for source, target in binaries
            if PurePath(source).name.casefold() != "qwebgl.dll"]
