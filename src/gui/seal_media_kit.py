"""Record a built FFmpeg/x264 engineering kit and its corresponding sources."""
import hashlib
import json
import re
import shlex
import stat
import subprocess
import sys
from pathlib import Path

X264_COMMIT="b35605ace3ddf7c1a5d67a2eb553f034aef41d55"
HERE=Path(__file__).resolve().parent
SOURCE_FILES=("ffmpeg-8.0.3.tar.xz", "x264-b35605ac.tar.xz")
RECIPE_FILES=("build_media_tools.sh", "x264-pkg-config.sh", "media-sources.lock", "seal_media_kit.py")
TOOLS=("ffmpeg.exe", "ffprobe.exe")
LICENSE_FILE="MEDIA-LICENSES.txt"
PROFILE_TOKEN=re.compile(r"--enable-(protocol|indev|demuxer|decoder|encoder|parser|bsf|muxer|filter)"
                         r"=[a-z0-9_]+(?:,[a-z0-9_]+)*")
PROFILE_REQUIRED={"--enable-gpl", "--enable-libx264", "--enable-static", "--disable-everything",
                  "--disable-autodetect", "--disable-network", "--disable-shared"}
PROFILE_FORBIDDEN={"--enable-nonfree", "--enable-network", "--enable-shared", "--enable-version3"}
PROFILE_ENABLE={"--enable-gpl", "--enable-libx264", "--enable-static"}


def sha(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream,"sha256").hexdigest()


def read_source_lock(project):
    values = {}
    for line in (project/"media-sources.lock").read_text(encoding="ascii").splitlines():
        row = re.fullmatch(r"([0-9a-f]{64})  ([A-Za-z0-9.-]+)", line)
        if row is None or row[2] in values:
            raise ValueError("Invalid or duplicate locked media source")
        values[row[2]] = row[1]
    if tuple(values) != SOURCE_FILES:
        raise ValueError("Expected exactly the pinned FFmpeg and x264 archives")
    return values


def recipe_stamp(project):
    return "; ".join(f"{name} sha256:{sha(project/name)}" for name in RECIPE_FILES)


def check_component_profile(config, recipe):
    def profile(tokens):
        choices = {}
        for token in tokens:
            match = PROFILE_TOKEN.fullmatch(token)
            if match:
                category, names = token.split("=", 1)
                if category in choices:
                    raise ValueError("Repeated FFmpeg configure component category")
                choices[category] = set(names.split(","))
            elif token.startswith(("--enable-protocol=", "--enable-demuxer=", "--enable-decoder=",
                                   "--enable-encoder=", "--enable-filter=", "--enable-muxer=",
                                   "--enable-indev=", "--enable-parser=", "--enable-bsf=")):
                raise ValueError("Unknown FFmpeg component profile syntax")
        return choices

    flags = shlex.split(config)
    expected = profile(recipe.split())
    if (len(expected)!=9 or not PROFILE_REQUIRED.issubset(flags) or PROFILE_FORBIDDEN.intersection(flags)
            or any(token.startswith("--enable-") and token not in PROFILE_ENABLE
                   and not PROFILE_TOKEN.fullmatch(token) for token in flags)
            or profile(flags)!=expected):
        raise ValueError("FFmpeg configuration does not match the pinned archive recipe")


def check_tool_profile(executable, project):
    run=subprocess.run([str(executable), "-hide_banner", "-buildconf"], check=True,
                       capture_output=True, timeout=30,
                       creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    check_component_profile((run.stdout+run.stderr).decode("utf-8",errors="strict"),
                            (project/"build_media_tools.sh").read_text(encoding="ascii"))


def regular(path):
    info=path.lstat()
    return stat.S_ISREG(info.st_mode) and not getattr(info,"st_file_attributes",0) & 0x400


def main(directory):
    import win32api

    parent=Path(directory).resolve(strict=True)
    kit=parent/"kit"
    executable_paths=[kit/name for name in TOOLS]
    files=list(kit.iterdir())
    if ({p.name for p in files}!=set((*TOOLS,LICENSE_FILE)) or not all(regular(p) for p in files)
            or not (kit/LICENSE_FILE).stat().st_size):
        raise ValueError("Seal a new kit containing only the two tools and nonempty notices")
    locked=read_source_lock(HERE)
    checkpoint=parent/"build-inputs.sha256"
    if not regular(checkpoint) or checkpoint.read_bytes()!=(HERE/"media-sources.lock").read_bytes():
        raise ValueError("Source-build checkpoint did not match the archive lock")
    if any(not regular(parent/name) or sha(parent/name)!=value for name,value in locked.items()):
        raise ValueError("Source is not the pinned FFmpeg/x264 archive pair")
    objdump=Path(r"C:\MinGW\bin\objdump.exe")
    compiler=Path(r"C:\MinGW\bin\gcc.exe")
    dependencies={}
    system_directory=Path(win32api.GetSystemDirectory())
    for path in executable_paths:
        pe=subprocess.check_output([str(objdump),"-p",str(path)],text=True,timeout=30)
        dlls=[line.split("DLL Name:",1)[1].strip() for line in pe.splitlines() if "DLL Name:" in line]
        if not dlls or any(Path(d).name!=d or not (system_directory/d).is_file() for d in dlls):
            raise ValueError(f"{path.name}: unresolved or non-system direct DLL imports ({dlls!r})")
        check_tool_profile(path, HERE)
        dependencies[path.name]=dlls
    manifest = dict(
        target="windows-amd64-static",
        sha256={p.name:sha(p) for p in executable_paths},
        ffmpeg_source=f"{SOURCE_FILES[0]} sha256:{locked[SOURCE_FILES[0]]}",
        libx264_source=f"{SOURCE_FILES[1]} git:{X264_COMMIT} sha256:{locked[SOURCE_FILES[1]]}",
        build_recipe=recipe_stamp(HERE),
        compiler=subprocess.check_output([str(compiler),"--version"],text=True,timeout=15).splitlines()[0],
        review="Engineering preview; GPL mode and statically linked x264. Not a qualification or release.",
        direct_imports=dependencies)
    with (kit/"media-build.json").open("x",encoding="utf-8") as stream:
        json.dump(manifest,stream,indent=2)


if __name__=="__main__":
    if sys.platform!="win32" or len(sys.argv)!=2:
        raise SystemExit("Usage: python seal_media_kit.py ABSOLUTE_SOURCE_BUILD_DIR (Windows only)")
    main(sys.argv[1])
