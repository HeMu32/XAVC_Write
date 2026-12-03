"""Avoid the optional win32com ctypes backend pulled by PyQt5 helpers.

The application imports QtCore/QtGui/QtWidgets directly and never uses the
QtAxContainer COM bridge. Excluding this submodule keeps pywin32's unrelated
ctype wrapper out of the compact runtime while preserving the Qt GUI.
"""

excludedimports = ["win32com.client.gen_py"]
