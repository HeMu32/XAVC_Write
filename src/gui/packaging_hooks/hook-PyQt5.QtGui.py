"""Collect QtGui for the desktop workbench, without the remote WebGL platform."""
from pathlib import PurePath

from PyInstaller.utils.hooks.qt import add_qt5_dependencies

hiddenimports, binaries, datas = add_qt5_dependencies(__file__)
binaries = [(source, target) for source, target in binaries
            if PurePath(source).name.casefold() != "qwebgl.dll"]
