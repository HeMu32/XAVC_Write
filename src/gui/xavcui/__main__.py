"""Launch the two-tab workbench without reading any card at startup."""
import sys

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QGuiApplication
from PyQt5.QtWidgets import QApplication


def _media_error_self_test(backend, ff, folder):
    import subprocess

    bad = folder / "malformed.mov"
    bad.write_bytes(b"Not an ISO base media file.")
    report = backend.prepare_transfer(str(bad), "hd16_2997", "rec709_tv")
    prefix = "ffprobe.exe failed:"
    if (report["status"] != "failed" or report["writable"]
            or not any(message.startswith(prefix) and message[len(prefix):].strip()
                       for message in report["issues"])):
        return False

    video = folder / "video-only.mov"
    subprocess.run([str(ff), "-nostdin", "-hide_banner", "-v", "error", "-f", "lavfi",
                    "-i", "testsrc2=size=160x90:rate=30000/1001", "-an", "-frames:v", "2",
                    "-c:v", "libx264", "-threads", "2", str(video)],
                   check=True, timeout=30, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                   stderr=subprocess.PIPE, creationflags=subprocess.CREATE_NO_WINDOW)
    if not video.is_file() or not video.stat().st_size:
        return False
    digest = folder / "unavailable-audio.framemd5"
    try:
        backend._decode(ff, video, digest)
    except subprocess.CalledProcessError as exc:
        return (exc.returncode != 0 and b"matches no streams" in exc.stderr
                and not digest.exists())
    return False


def main():
    if sys.argv[1:] in (["--self-test-writer-edition"], ["--self-test-preview-edition"]):
        from xavcui.edition import card_write_enabled

        return int(card_write_enabled() != (sys.argv[1] == "--self-test-writer-edition"))
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps)
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName("XAVC Writer")
    app.setOrganizationName("XAVCWriter")
    from xavcui.window import Window
    window = Window()
    window.show()
    if sys.argv[1:] in (["--self-test"], ["--self-test-media"], ["--self-test-media-errors"]):
        from io import BytesIO
        import subprocess
        import tempfile
        from pathlib import Path
        from PIL import Image
        from xavcui import backend
        import win32api
        from defusedxml import ElementTree
        import pythoncom

        app.processEvents()
        buffer = BytesIO()
        Image.new("RGB", (8, 8)).save(buffer, "JPEG")
        buffer.seek(0)
        Image.open(buffer).load()
        ElementTree.fromstring(b"<probe/>", forbid_dtd=True)
        if not (win32api.GetVersion() and pythoncom.CoInitialize
                and window.tabs.count() == 2 and len(backend.PRESETS) == 5
                and not window.transcode_tab._commit_btn.isEnabled()
                and not window.grab().isNull()):
            return 1
        window.hide()
        if sys.argv[1]=="--self-test-media-errors":
            ff, _ = backend.tools()
            with tempfile.TemporaryDirectory(prefix="preview-errors-", dir=backend._confirmed_local()) as temp:
                return 0 if _media_error_self_test(backend, ff, Path(temp)) else 1
        if sys.argv[1]=="--self-test-media":
            ff, _=backend.tools()
            with tempfile.TemporaryDirectory(prefix="preview-smoke-",dir=backend._confirmed_local()) as temp:
                source=Path(temp)/"fixture.mov"
                subprocess.run([str(ff),"-hide_banner","-nostdin","-loglevel","error","-f","lavfi",
                                "-i","testsrc2=size=160x90:rate=30000/1001",
                                "-f","lavfi","-i","sine=f=500:r=48000:d=0.12",
                                "-itsoffset","0.05","-f","lavfi","-i","sine=f=1000:r=48000:d=0.12",
                                "-map","0:v:0","-map","1:a:0","-map","2:a:0","-frames:v","10",
                                "-c:v","libx264","-threads","2","-c:a","pcm_s16le",str(source)],check=True,timeout=30,
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                               stderr=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)
                result=backend.prepare_transfer(str(source),"hd16_2997","rec709_tv")
                if (result["status"]!="media_candidate" or result["writable"]
                        or result["destination"]!="temp" or result["media"]["clip"]!="C0000"
                        or not 0 < result["input_video_sample"]["frames_sampled"]
                        <= result["input_video_sample"]["packet_limit"] == 32
                        or result["input_audio"]["mode"]!="dual_mono"
                        or result["input_audio"]["source_track_indices"]!=[1,2]
                        or result["media"]["audio_samples"]!=16016):
                    return 1
        return 0
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
