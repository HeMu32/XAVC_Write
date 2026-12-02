"""Calibrated Windows console observation on a new, never activated test desktop."""
from __future__ import annotations

import argparse
from collections import Counter
import ctypes
from ctypes import wintypes
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import time
import uuid

import pywintypes
import win32api
import win32con
import win32event
import win32gui
import win32job
import win32process
import win32service


_EVENT_OBJECT_SHOW = 0x8002
_CONSOLE_CLASSES = {"consolewindowclass", "cascadia_hosting_window_class"}
_STARTUP_INDICATORS = {"UAC_InputIndicatorOverlayWnd", "UAC Input Indicator"}
_CALLBACK = ctypes.WINFUNCTYPE(
    None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND,
    wintypes.LONG, wintypes.LONG, wintypes.DWORD, wintypes.DWORD,
)
_ENUM_CALLBACK = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_USER = ctypes.WinDLL("user32", use_last_error=True)
_USER.SetWinEventHook.argtypes = (wintypes.DWORD, wintypes.DWORD, wintypes.HMODULE,
                                 _CALLBACK, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD)
_USER.SetWinEventHook.restype = wintypes.HANDLE
_USER.UnhookWinEvent.argtypes = (wintypes.HANDLE,)
_USER.UnhookWinEvent.restype = wintypes.BOOL
_USER.EnumDesktopWindows.argtypes = (wintypes.HANDLE, _ENUM_CALLBACK, wintypes.LPARAM)
_USER.EnumDesktopWindows.restype = wintypes.BOOL
_KERNEL = ctypes.WinDLL("kernel32", use_last_error=True)
_KERNEL.GetConsoleWindow.restype = wintypes.HWND


def pe_subsystem(path):
    with path.open("rb") as file:
        dos = file.read(64)
        if len(dos) != 64 or dos[:2] != b"MZ":
            raise ValueError(f"Not a Windows executable: {path.name}")
        pe = struct.unpack_from("<I", dos, 60)[0]
        file.seek(pe)
        header = file.read(94)
    if len(header) != 94 or header[:4] != b"PE\0\0":
        raise ValueError(f"Invalid Windows executable: {path.name}")
    return struct.unpack_from("<H", header, 92)[0]


def object_name(handle):
    return win32service.GetUserObjectInformation(handle, win32con.UOI_NAME)


def input_desktop():
    desktop = win32service.OpenInputDesktop(0, False, win32con.DESKTOP_READOBJECTS)
    try:
        return object_name(desktop)
    finally:
        desktop.CloseDesktop()


def confirmed_preview(executable, *, writer=False):
    mode = "engineering-writer" if writer else "engineering-preview"
    if not executable.is_absolute() or executable.name != "XAVCWriter.exe":
        raise ValueError("Provide the absolute frozen engineering executable")
    for path in (executable, *executable.parents):
        if path.lstat().st_file_attributes & win32con.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("Executable path cannot contain reparse points")
    manifest = json.loads((executable.parent/"BUILD-MANIFEST.json").read_text(encoding="utf-8"))
    if (manifest.get("mode") != mode or manifest.get("card_write") is not writer
            or manifest.get("public_release_ready") is not False or not manifest.get("media")
            or manifest.get("media_failure_self_test") != "--self-test-media-errors"):
        raise ValueError(f"Expected a media-ready {mode} build")
    entry, = [item for item in manifest["runtime_inventory"]["native_binaries"]
              if item["path"] == executable.name]
    with executable.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != entry["sha256"]:
            raise ValueError("Executable does not match the build manifest")
    if pe_subsystem(executable) != 2:
        raise ValueError("Frozen executable must be a Windows GUI-subsystem program")
    return executable


def observe(desktop, desktop_name, args, timeout, *, environment=None):
    seen, unknown = {}, {}

    def record(hwnd, channel):
        try:
            if not win32gui.IsWindow(hwnd):
                raise RuntimeError("Window disappeared before classification")
            if win32gui.GetWindowLong(hwnd, win32con.GWL_STYLE) & win32con.WS_CHILD:
                return
            kind = win32gui.GetClassName(hwnd)
            _, owner = win32process.GetWindowThreadProcessId(hwnd)
            if not kind or not owner:
                raise RuntimeError("Unidentified top-level window")
            title = win32gui.GetWindowText(hwnd)
        except (pywintypes.error, RuntimeError):
            if channel == "show-event" or not any(key[0] == hwnd for key in seen):
                unknown.setdefault(hwnd, set()).add(channel)
        else:
            window = seen.setdefault((hwnd, owner, kind), {"channels": set(), "title": title})
            window["channels"].add(channel)

    @_CALLBACK
    def callback(_hook, _event, hwnd, object_id, child_id, _thread, _time):
        if hwnd and object_id == child_id == 0:
            record(hwnd, "show-event")

    def visible_windows():
        windows = []

        @_ENUM_CALLBACK
        def collect(hwnd, _):
            windows.append(hwnd)
            return True

        ctypes.set_last_error(0)
        if not _USER.EnumDesktopWindows(int(desktop), collect, 0):
            error = ctypes.get_last_error()
            if error:
                raise ctypes.WinError(error)
        return [hwnd for hwnd in windows if win32gui.IsWindowVisible(hwnd)]

    def poll():
        if win32gui.PumpWaitingMessages():
            raise RuntimeError("Console observer received WM_QUIT")
        for hwnd in visible_windows():
            record(hwnd, "poll")

    def wait():
        win32event.MsgWaitForMultipleObjects([], False, 10, win32con.QS_ALLINPUT)

    if visible_windows():
        raise RuntimeError("Private desktop is not empty before this case")
    startup = win32process.STARTUPINFO()
    startup.lpDesktop = f"WinSta0\\{desktop_name}"
    hook = _USER.SetWinEventHook(_EVENT_OBJECT_SHOW, _EVENT_OBJECT_SHOW, None, callback, 0, 0, 0)
    if not hook:
        raise ctypes.WinError(ctypes.get_last_error())
    job = process = thread = None
    resumed = False
    try:
        job = win32job.CreateJobObject(None, "Local\\XavcConsoleJob_" + uuid.uuid4().hex)
        limits = win32job.QueryInformationJobObject(job, win32job.JobObjectExtendedLimitInformation)
        limits["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        win32job.SetInformationJobObject(job, win32job.JobObjectExtendedLimitInformation, limits)
        process, thread, pid, _ = win32process.CreateProcess(
            args[0], subprocess.list2cmdline(args), None, None, False,
            win32con.CREATE_SUSPENDED, environment,
            str(Path(args[0]).parent), startup,
        )
        win32job.AssignProcessToJobObject(job, process)
        win32process.ResumeThread(thread)
        resumed = True
        started = time.monotonic()
        deadline = started + timeout
        while True:
            poll()
            active = win32job.QueryInformationJobObject(job, win32job.JobObjectBasicAccountingInformation)
            if not active["ActiveProcesses"]:
                break
            if time.monotonic() >= deadline:
                raise TimeoutError("Timed out while observing the private desktop")
            wait()
        elapsed_ms = round((time.monotonic() - started) * 1000)
        drain = time.monotonic() + 0.25
        while time.monotonic() < drain:
            poll()
            wait()
        if visible_windows():
            raise RuntimeError("Visible residual windows after the observed job")
        if win32event.WaitForSingleObject(process, 0) != win32con.WAIT_OBJECT_0:
            raise RuntimeError("Observed parent did not exit")
        visible = [{"pid": owner, "class": kind, "title": window["title"],
                    "observed_by": sorted(window["channels"])}
                   for (_hwnd, owner, kind), window in seen.items()]
        return {"exit": win32process.GetExitCodeProcess(process), "parent_pid": pid,
                "processes": active["TotalProcesses"], "job_ms": elapsed_ms, "windows": visible,
                "unidentified": len(unknown),
                "unidentified_show_events": sum("show-event" in events for events in unknown.values())}
    finally:
        if process is not None and not resumed:
            win32process.TerminateProcess(process, 125)
        if job is not None:
            job.Close()
        if thread is not None:
            thread.Close()
        if process is not None:
            process.Close()
        if not _USER.UnhookWinEvent(hook):
            raise ctypes.WinError(ctypes.get_last_error())


def experiment(executable):
    if _KERNEL.GetConsoleWindow():
        raise RuntimeError("Launch the observer using pythonw.exe, without an inherited console")
    if object_name(win32service.GetProcessWindowStation()).casefold() != "winsta0":
        raise RuntimeError("Expected an interactive Windows station")
    original = win32service.GetThreadDesktop(win32api.GetCurrentThreadId())
    active = input_desktop()
    name = "XavcConsole_" + uuid.uuid4().hex
    desktop = win32service.CreateDesktop(name, 0, win32con.MAXIMUM_ALLOWED, None)
    try:
        desktop.SetThreadDesktop()
        if input_desktop() != active or object_name(win32service.GetThreadDesktop(
                win32api.GetCurrentThreadId())) != name:
            raise RuntimeError("The observation desktop is not isolated from the input desktop")

        script = ("import ctypes,subprocess,sys; "
                  "console=ctypes.windll.kernel32.GetConsoleWindow; "
                  "console.restype=ctypes.c_void_p; assert not console(); "
                  "raise SystemExit(subprocess.run(sys.argv[1:],"
                  "stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,"
                  "timeout=10).returncode)")
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        python = pythonw.with_name("python.exe")
        ffprobe = executable.parent/"_internal"/"media-tools"/"ffprobe.exe"
        if pe_subsystem(pythonw) != 2 or pe_subsystem(python) != 3 or pe_subsystem(ffprobe) != 3:
            raise RuntimeError("The positive controls must use real Windows console executables")
        parent = [str(pythonw), "-I", "-B", "-c", script]
        slow = [*parent, str(python), "-I", "-B", "-c", "import time;time.sleep(0.5)"]
        fast = [*parent, str(ffprobe), "-version"]
        environment = dict(os.environ)
        environment["PATH"] = os.pathsep.join((str(Path(win32api.GetSystemDirectory())),
                                               os.environ["SystemRoot"]))
        for variable in ("QT_QPA_PLATFORM", "XAVC_DEV_MEDIA_TOOLS"):
            environment.pop(variable, None)
        def measure(label, args, timeout, *, env=None):
            try:
                return observe(desktop, name, args, timeout, environment=env)
            except Exception as exc:
                raise RuntimeError(f"{label}: {exc}") from exc

        report = {"fast_before": measure("fast_before", fast, 15),
                  "slow_before": measure("slow_before", slow, 15)}
        report["application_baseline"] = measure(
            "application_baseline", [str(executable), "--self-test"], 30, env=environment)
        for label, flag in (("media_success", "--self-test-media"),
                            ("media_errors", "--self-test-media-errors")):
            report[label] = measure(label, [str(executable), flag], 180, env=environment)
        report["fast_after"] = measure("fast_after", fast, 15)
        report["slow_after"] = measure("slow_after", slow, 15)

        if input_desktop() != active:
            raise RuntimeError("Input desktop changed during the experiment")
        for label in ("slow_before", "slow_after"):
            case = report[label]
            # Windows can put the console host itself in the observing job.
            if case["exit"] or case["processes"] < 2 or not any(
                    row["class"].casefold() in _CONSOLE_CLASSES
                    and row["pid"] != case["parent_pid"]
                    and {"show-event", "poll"} <= set(row["observed_by"])
                    for row in case["windows"]):
                raise RuntimeError(f"Console visibility positive control not witnessed: {label}: {case}")
        for label in ("fast_before", "fast_after"):
            case = report[label]
            if case["exit"] or case["processes"] < 2 or not any(
                    row["class"].casefold() in _CONSOLE_CLASSES
                    and "show-event" in row["observed_by"] for row in case["windows"]):
                raise RuntimeError(f"Fast console show event not witnessed: {label}: {case}")
        def signature(label, case):
            startup_main = 0
            for row in case["windows"]:
                if row["pid"] != case["parent_pid"]:
                    raise RuntimeError(f"Unexpected external window: {label}: {case}")
                if "qwindow" in row["class"].lower() and row["title"].startswith("XAVC Writer "):
                    startup_main += 1
                elif row["class"] not in _STARTUP_INDICATORS or row["title"]:
                    raise RuntimeError(f"Unexpected application window: {label}: {case}")
            if case["exit"] or case["unidentified"] or startup_main != 1:
                raise RuntimeError(f"Did not establish window-free child behavior: {label}: {case}")
            return Counter((row["class"], row["title"]) for row in case["windows"])

        baseline = report["application_baseline"]
        expected = signature("application_baseline", baseline)
        if baseline["processes"] != 1:
            raise RuntimeError(f"Startup baseline had child processes: {baseline}")
        for label in ("media_success", "media_errors"):
            case = report[label]
            observed = signature(label, case)
            if case["processes"] < 4 or observed - expected:
                raise RuntimeError(f"Window signature exceeds the startup baseline: {label}: {case}")
        return report
    finally:
        original.SetThreadDesktop()
        desktop.CloseDesktop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("executable", type=Path)
    parser.add_argument("report", type=Path)
    parser.add_argument("--writer-edition", action="store_true")
    arguments = parser.parse_args()
    try:
        executable = confirmed_preview(arguments.executable, writer=arguments.writer_edition)
        with ThreadPoolExecutor(max_workers=1) as pool:
            cases = pool.submit(experiment, executable).result()
        report = {"verified": True, "cases": cases}
    except Exception as exc:
        report = {"verified": False, "failure": str(exc)}
    with arguments.report.open("x", encoding="utf-8") as out:
        json.dump(report, out, indent=2)
    return 0 if report["verified"] else 1


if __name__ == "__main__":
    sys.exit(main())
