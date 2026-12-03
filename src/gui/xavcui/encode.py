"""Local-only AVC/PCM intermediate. No card discovery, catalog or Sony runtime."""

from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from .encode_options import X264_PRESETS, custom_fields
from .paths import ancestors_on_volume, is_link, volume_path_anchor


@dataclass(frozen=True)
class Preset:
    width: int
    height: int
    fps_num: int
    mbps: int
    level: int
    gop: int


PRESETS = {
    "hd25_5994": Preset(1920, 1080, 60000, 25, 42, 30),
    "hd50_5994": Preset(1920, 1080, 60000, 50, 42, 30),
    "hd16_2997": Preset(1920, 1080, 30000, 16, 40, 30),
    "hd50_2997": Preset(1920, 1080, 30000, 50, 41, 15),
    "uhd60_2997": Preset(3840, 2160, 30000, 60, 51, 15),
}


def resolve_preset(key):
    return PRESETS[key] if key in PRESETS else Preset(*custom_fields(key))


LIMIT = 1 << 32
MIB = 1 << 20
PROBE_PACKETS = 32
UNSPECIFIED_COLOR = (None, "unknown", "unspecified", "reserved")
COLOR_FIELDS = ("color_space", "color_primaries", "color_transfer", "color_range")
COLOR_ASSUMPTIONS = {
    # Matrix, primaries, transfer, range. BT.601 variants match FFmpeg's
    # bt601-6-525 / bt601-6-625 presets, not its separate BT.470BG preset.
    "rec709_tv": ("bt709", "bt709", "bt709", "tv"),
    "rec709_pc": ("bt709", "bt709", "bt709", "pc"),
    "bt601_525_tv": ("smpte170m", "smpte170m", "smpte170m", "tv"),
    "bt601_625_tv": ("bt470bg", "bt470bg", "smpte170m", "tv"),
    "srgb_pc": ("gbr", "bt709", "iec61966-2-1", "pc"),
}
# Native CPU formats accepted by the pinned FFmpeg 8.0.3 bwdif on LE hosts.
BWDIF_FORMATS = frozenset(
    {"yuv410p", "yuv411p", "yuv420p", "yuv422p", "yuv440p", "yuv444p",
     "yuvj411p", "yuvj420p", "yuvj422p", "yuvj440p", "yuvj444p",
     "yuva420p", "yuva422p", "yuva444p", "gbrp", "gbrap", "gbrap16le", "gray", "gray16le"}
    | {f"yuv{subsampling}p{depth}le" for subsampling in (420, 422, 444) for depth in (9, 10, 12, 14, 16)}
    | {f"yuva{subsampling}p{depth}le" for subsampling in (420, 422, 444) for depth in (9, 10, 16)}
    | {f"gbrp{depth}le" for depth in (9, 10, 12, 14, 16)}
)
# Standalone media only: do not allow playlist/concat/image sequence demuxers.
INPUT_OPTIONS = ["-protocol_whitelist", "file", "-format_whitelist",
                 "mov,matroska,webm,avi,mpegts,mpeg,flv,asf", "-max_streams", "64"]


class ColorConfirmationRequired(ValueError):
    """The operator has not yet confirmed the input interpretation."""


@dataclass(frozen=True)
class _InputColor:
    matrix: str
    primaries: str
    transfer: str
    signal_range: str

    @property
    def rgb(self):
        return self.matrix == "gbr"

    def tag_filter(self):
        rng = "full" if self.signal_range == "pc" else "limited"
        return (f"setparams=colorspace={self.matrix}:color_primaries={self.primaries}:"
                f"color_trc={self.transfer}:range={rng}")

    def conversion_filter(self):
        matrix = "bt709" if self.rgb else self.matrix
        rng = "tv" if self.rgb else self.signal_range
        transfer = {"bt470m": "gamma22", "bt470bg": "gamma28"}.get(self.transfer, self.transfer)
        return (f"colorspace=ispace={matrix}:iprimaries={self.primaries}:itrc={transfer}:"
                f"irange={rng}:all=bt709:range=tv:format=yuv420p:dither=fsb")


@dataclass(frozen=True)
class _ColorResolution:
    effective: _InputColor
    assumed_fields: tuple[str, ...]

    def report(self):
        c = self.effective
        return {"effective": dict(zip(COLOR_FIELDS, (c.matrix, c.primaries, c.transfer, c.signal_range))),
                "assumed_fields": list(self.assumed_fields)}


@dataclass(frozen=True)
class _VideoScan:
    color: _ColorResolution
    field_mode: str
    decoded_frames: int
    deinterlace_format: str | None
    first_pts: Fraction | None


@dataclass(frozen=True)
class _AudioSelection:
    mode: str
    tracks: tuple[int, ...]

    def report(self, first_pts):
        return {"mode": self.mode, "source_track_indices": list(self.tracks),
                "first_video_pts_seconds": str(first_pts) if first_pts is not None else None}


@dataclass(frozen=True)
class EncodedLocal:
    path: Path
    source: _VideoScan
    audio: _AudioSelection


def validate_input_color(choice):
    if choice is not None and (type(choice) is not str or choice not in COLOR_ASSUMPTIONS):
        raise ValueError("Unsupported input color assumption")


def _local(path: Path, *, bound_volume=False) -> Path:
    path = Path(path)
    guid = bound_volume and volume_path_anchor(path)
    if str(path).startswith(("\\\\", "//")) and not guid:
        raise ValueError("Network and device paths are not local job files")
    if not guid:
        path = path.absolute()
    if ".." in path.parts or (os.name == "nt" and any(
            ":" in part or Path(part).is_reserved() for part in path.parts[1:])):
        raise ValueError("Invalid local path")
    for parent in ancestors_on_volume(path):
        try:
            if is_link(parent):
                raise ValueError("Reparse points are not local job paths")
        except FileNotFoundError:
            break
    return path


def _tool(path: Path, name: str) -> Path:
    path = Path(path)
    if not path.is_absolute() or path.name.lower() not in {name, name + ".exe"}:
        raise ValueError(f"Pass an absolute path to the locked {name} executable")
    path = _local(path)
    if not path.is_file():
        raise FileNotFoundError(path)
    return path


def _run(argv, *, timeout=60, guard=None, output_limit=MIB, reader=None, spool_dir=None,
         reject_stderr=False):
    """Spool bounded tool output; never accumulate media/packet lists in RAM."""
    with tempfile.TemporaryFile(dir=spool_dir) as out, tempfile.TemporaryFile(dir=spool_dir) as err:
        with subprocess.Popen(argv, shell=False, stdin=subprocess.DEVNULL, stdout=out,
                              stderr=err, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as proc:
            deadline = time.monotonic() + timeout
            try:
                while True:
                    code = proc.poll()
                    if os.fstat(out.fileno()).st_size > output_limit or os.fstat(err.fileno()).st_size > MIB:
                        raise ValueError("Tool output exceeded local job bounds")
                    # A completed failure already has a diagnostic. The guard
                    # still runs before accepting a successful result.
                    if code or (code == 0 and reject_stderr and os.fstat(err.fileno()).st_size):
                        break
                    if guard:
                        guard()
                    if code == 0:
                        break
                    if time.monotonic() > deadline:
                        raise TimeoutError(f"{Path(argv[0]).name} timed out")
                    try:
                        proc.wait(timeout=0.25)
                    except subprocess.TimeoutExpired:
                        pass
                if proc.returncode or (reject_stderr and os.fstat(err.fileno()).st_size):
                    err.seek(max(0, os.fstat(err.fileno()).st_size - 4096))
                    raise ValueError(f"{Path(argv[0]).name} failed: {err.read().decode('utf-8', 'replace')}")
                out.seek(0)
                if reader is not None:
                    if os.fstat(out.fileno()).st_size > output_limit:
                        raise ValueError("Tool output exceeded local job bounds")
                    return reader(out)
                data = out.read(output_limit + 1)
                if len(data) > output_limit:
                    raise ValueError("Tool output exceeded local job bounds")
                return data
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()


def _probe(tool, path):
    return json.loads(_run([tool, "-v", "error", *INPUT_OPTIONS, "-show_entries",
                            "format=duration:stream=index,codec_type,codec_name,profile,level,width,height,"
                            "pix_fmt,color_range,color_space,color_transfer,color_primaries,field_order,"
                            "start_pts,start_time,duration,duration_ts,time_base,nb_frames,avg_frame_rate,"
                            "sample_aspect_ratio,channels,sample_rate:stream_tags=language:"
                            "stream_disposition=attached_pic,default,comment,hearing_impaired,visual_impaired,"
                            "descriptions,captions,karaoke:"
                            "stream_side_data=side_data_type", "-of", "json", path]))


def _pick(streams, kind):
    candidates = [s for s in streams if s["codec_type"] == kind and
                  not s.get("disposition", {}).get("attached_pic")]
    return max(candidates, key=lambda s: s.get("disposition", {}).get("default", 0), default=None)


def _select_audio(streams):
    tracks = [s for s in streams if s["codec_type"] == "audio"]
    if not tracks:
        return _AudioSelection("silent", ())
    if any(type(s.get("index")) is not int or s["index"] < 0 or
           type(s.get("channels")) is not int or s["channels"] < 1 for s in tracks):
        raise ValueError("Audio track information is incomplete")
    ordered = sorted(tracks, key=lambda track: track["index"])
    indices = tuple(s["index"] for s in ordered)
    if len(ordered) == 1:
        return _AudioSelection("single", indices)
    languages = {str(s.get("tags", {}).get("language", "")).casefold() for s in ordered} - {"", "und"}
    alternate = ("comment", "hearing_impaired", "visual_impaired", "descriptions", "captions", "karaoke")
    if (len(ordered) == 2 and len(set(indices)) == 2 and len(languages) <= 1
            and all(s["channels"] == 1 and not any(s.get("disposition", {}).get(key) for key in alternate)
                    for s in ordered)):
        return _AudioSelection("dual_mono", indices)
    raise ValueError("Multiple audio tracks are ambiguous; only one track or two compatible mono tracks are supported")


def _timing(stream, field, default=None):
    ticks = stream.get({"duration": "duration_ts", "start_time": "start_pts"}[field])
    if ticks is not None and stream.get("time_base"):
        return int(ticks) * Fraction(stream["time_base"])
    return Fraction(str(stream[field])) if stream.get(field) not in (None, "N/A") else default


@dataclass(frozen=True)
class Estimate:
    frames: int
    product_bytes: int
    workspace_bytes: int


def estimate_bounds(duration: Fraction, preset_id: str) -> Estimate:
    """Conservative planning bound, not the actual size or duration of an encode."""
    p = resolve_preset(preset_id)
    if duration <= 0:
        raise ValueError("Non-positive video duration")
    frames = math.ceil(duration * p.fps_num / 1001) + 1
    # One full VBV burst, per-frame RTMD + index/packaging allowance, fixed headers.
    size = (math.ceil(Fraction(frames * 1001, p.fps_num) *
                      (p.mbps * 125000 + 48000 * 4)) + p.mbps * 125000
            + frames * 1536 + MIB)
    if size >= LIMIT:
        raise ValueError("Estimated product reaches the 4 GiB limit")
    # Video spool, base MOV, final product and verification scratch + reserve.
    return Estimate(frames, size, 4 * size + 64 * MIB)


def _guard(directory, estimate, files, *, workspace_on_card=False):
    sizes = [f.stat().st_size for f in files if f.exists()]
    if any(n >= LIMIT or n > estimate.product_bytes for n in sizes):
        raise ValueError("Actual output exceeded the local size bound")
    if shutil.disk_usage(directory).free < estimate.workspace_bytes - sum(sizes):
        where = "the target card" if workspace_on_card else "the local workspace"
        raise OSError(f"Insufficient space on {where} for encoding, packaging and verification: {directory}")


def _hdr(side_data):
    return any(t in side_data.lower() for t in
               ("mastering display", "content light", "dolby vision", "dovi", "hdr"))


def _reject_hdr(metadata):
    if metadata.get("color_transfer") in ("smpte2084", "arib-std-b67") or _hdr(
            str(metadata.get("side_data_list", []))):
        raise ValueError("HDR input is not supported")


def _frame_color(stream, frame):
    _reject_hdr(frame)
    metadata = dict(stream)
    if frame.get("pix_fmt"):
        metadata["pix_fmt"] = frame["pix_fmt"]
    for field in COLOR_FIELDS:
        actual, declared = frame.get(field), stream.get(field)
        if actual in UNSPECIFIED_COLOR:
            continue
        if declared not in UNSPECIFIED_COLOR and declared != actual:
            raise ValueError(f"Conflicting stream and frame {field}: {declared} vs {actual}")
        metadata[field] = actual
    return metadata


def _color(stream, assumption):
    _reject_hdr(stream)
    if (stream.get("color_transfer") in UNSPECIFIED_COLOR
            and (str(stream.get("color_space")).startswith("bt2020")
                 or stream.get("color_primaries") in {"bt2020", "smpte431", "smpte432"})):
        raise ValueError("Wide-gamut input with unknown transfer cannot be distinguished from HDR")
    pix = stream.get("pix_fmt", "")
    if pix == "pal8" or pix.startswith("xyz"):
        raise ValueError(f"Unsupported input pixel format for color conversion: {pix}")
    rgb = pix.startswith(("rgb", "bgr", "gbr", "0rgb", "0bgr", "argb", "abgr", "x2rgb", "x2bgr"))
    fallback = COLOR_ASSUMPTIONS[assumption] if assumption is not None else None
    if fallback is not None and (fallback[0] == "gbr") != rgb:
        raise ValueError("Input color assumption does not match the RGB/YUV pixel format")
    allowed = (
        "gbr bt709 fcc bt470bg smpte170m smpte240m bt2020nc",
        "bt709 bt470m bt470bg smpte170m smpte240m bt2020 film smpte431 smpte432",
        "bt709 bt470m bt470bg smpte170m smpte240m iec61966-2-1 bt2020-10 bt2020-12",
        "tv pc",
    )
    values = [stream.get(field) for field in COLOR_FIELDS]
    if values[3] in UNSPECIFIED_COLOR and pix.startswith("yuvj"):
        values[3] = "pc"
    missing = [i for i, value in enumerate(values) if value in UNSPECIFIED_COLOR]
    for field, value, choices in zip(COLOR_FIELDS, values, allowed):
        if value not in UNSPECIFIED_COLOR and value not in choices.split():
            raise ValueError(f"Unsupported {field}: {value}")
    assumed_fields = tuple(COLOR_FIELDS[i] for i in missing)
    if missing:
        if fallback is None:
            raise ColorConfirmationRequired("Select an input color assumption for: " + ", ".join(assumed_fields))
        for i in missing:
            values[i] = fallback[i]
    matrix, primary, transfer, rng = values
    if (matrix == "gbr") != rgb or (rgb and rng != "pc"):
        raise ValueError("Unsupported RGB matrix/range combination")
    return _ColorResolution(_InputColor(matrix, primary, transfer, rng), assumed_fields)


def _frame_field_mode(frame):
    flag = frame.get("interlaced_frame")
    if flag == "0":
        return "progressive"
    parity = frame.get("top_field_first")
    if flag != "1" or parity not in {"0", "1"}:
        raise ValueError("Missing or invalid decoded frame scan flags")
    return "tff" if parity == "1" else "bff"


def _scan_video(probe, source, stream, assumption, work, timeout, guard):
    # Inspect a bounded opening sample for color, field order and the first
    # displayed timestamp. It cannot certify that input flags never change later.
    args = [probe, "-v", "error", *INPUT_OPTIONS, "-threads", "4", "-select_streams",
            str(stream["index"]), "-read_intervals", f"%+#{PROBE_PACKETS}",
            "-show_frames", "-show_entries",
            "frame=pix_fmt,color_space,color_transfer,color_primaries,color_range,"
            "interlaced_frame,top_field_first,best_effort_timestamp:frame_side_data=side_data_type",
            "-of", "compact=p=1:nk=0", source]
    _reject_hdr(stream)
    # FFmpeg's field_order encodes coded-first, displayed-first in that order.
    stream_order = stream.get("field_order")
    declared = {None: None, "unknown": None, "progressive": "progressive",
                "tt": "tff", "bt": "tff", "bb": "bff", "tb": "bff"}
    if stream_order not in declared:
        raise ValueError(f"Unsupported stream field order: {stream_order}")

    def validate(rows):
        expected = None
        assumed = set()
        scan = None
        frames = 0
        deinterlace_format = None
        first_pts = None
        matrix = any(s.get("side_data_type", "").lower() == "display matrix"
                     for s in stream.get("side_data_list", ()))
        for line in rows:
            row = line.decode("utf-8")
            if _hdr(row):
                raise ValueError("HDR frame side data is not supported")
            matrix |= "side_data_type=display matrix" in row.lower()
            if row.startswith("frame|"):
                frame = dict(part.split("=", 1) for part in row.rstrip().split("|") if "=" in part)
                if frames == 0 and stream.get("time_base") and frame.get("best_effort_timestamp") not in (None, "N/A"):
                    first_pts = int(frame["best_effort_timestamp"]) * Fraction(stream["time_base"])
                mode = _frame_field_mode(frame)
                if scan is not None and scan != mode:
                    raise ValueError("Mixed frame scan modes or changing field order are unsupported")
                if declared[stream_order] is not None and declared[stream_order] != mode:
                    raise ValueError(f"Conflicting stream field order and decoded frames: "
                                     f"{stream_order} vs {mode}")
                if mode != "progressive":
                    pixel_format = frame.get("pix_fmt")
                    if pixel_format not in BWDIF_FORMATS:
                        raise ValueError(f"Interlaced pixel format is not native to BWDIF: {pixel_format}")
                    if deinterlace_format is not None and deinterlace_format != pixel_format:
                        raise ValueError("Changing interlaced pixel format is unsupported")
                    deinterlace_format = pixel_format
                scan = mode
                frames += 1
                actual = _color(_frame_color(stream, frame), assumption)
                if expected is None:
                    expected = actual.effective
                elif actual.effective != expected:
                    raise ValueError("Changing color interpretation within a video is unsupported")
                assumed.update(actual.assumed_fields)
        if not frames:
            raise ValueError("No decodable video frames")
        if scan != "progressive" and matrix:
            raise ValueError("Interlaced input with display-matrix orientation is unsupported")
        color = _ColorResolution(expected, tuple(field for field in COLOR_FIELDS if field in assumed))
        return _VideoScan(color, scan, frames, deinterlace_format, first_pts)

    return _run(args, timeout=min(timeout, 15), guard=guard, reader=validate, spool_dir=work,
                output_limit=MIB, reject_stderr=True)


def _filters(p, source):
    color = source.color.effective
    rng = color.signal_range
    w, h = p.width, p.height
    fit = (f"scale={w}:{h}:flags=lanczos:force_original_aspect_ratio=decrease:"
           f"force_divisible_by=2:reset_sar=1:in_range={rng}")
    if color.rgb:
        fit += ":out_color_matrix=bt709:out_range=tv,format=yuv444p"
    else:
        fit += f":out_range={rng}"
    deinterlace = (() if source.field_mode == "progressive" else
                   (f"format=pix_fmts={source.deinterlace_format}",
                    f"bwdif=mode=send_field:parity={source.field_mode}:deint=all"))
    return ",".join(("setpts=PTS-STARTPTS", *deinterlace,
                     color.tag_filter(), fit, color.conversion_filter(),
                     f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2",
                     f"fps={p.fps_num}/1001:round=near"))


def _audio_options(selection, source, first_pts, samples):
    tail = f"apad=whole_len={samples},atrim=end_sample={samples},asetpts=N/SR/TB"
    if selection.mode == "silent":
        return (["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"],
                ["-map", "1:a:0", "-af", tail])
    if first_pts is None:
        raise ValueError("Cannot align audio without the first decoded video timestamp")
    # Preserve a small resampling margin, but never pad to an unbounded timestamp.
    end = (samples * 1_000_000 + 47999) // 48000 + 1_000_000
    align = (f"asetpts=PTS-({first_pts.numerator}/{first_pts.denominator})/TB,"
             f"atrim=start=-1:end={end}us,aresample=48000:async=1:first_pts=0")
    inputs = [*INPUT_OPTIONS, "-i", source]
    if selection.mode == "single":
        filters = f"{align},aformat=channel_layouts=stereo,{tail}"
        return inputs, ["-map", f"1:{selection.tracks[0]}", "-af", filters]
    channels = [f"[1:{index}]{align},aformat=channel_layouts=mono,{tail}[{name}]"
                for index, name in zip(selection.tracks, ("left", "right"))]
    joined = "[left][right]join=inputs=2:channel_layout=stereo:map=0.0-FL|1.0-FR[stereo]"
    return inputs, ["-filter_complex", ";".join((*channels, joined)), "-map", "[stereo]"]


def _publish(staged, dest):
    # The output lives on the same local filesystem. Never replace an existing file.
    if os.name == "nt":
        os.rename(staged, dest)
    else:
        os.link(staged, dest)


def encode_local(input_file: Path, job_dir: Path, preset_id: str, input_color: str | None,
                 ffmpeg: Path, ffprobe: Path, *, x264_preset="slow", guard_storage=None,
                 workspace_on_card=False) -> EncodedLocal:
    """Create job_dir/base.mov in the caller's exclusive staging directory."""
    p = resolve_preset(preset_id)
    if x264_preset not in X264_PRESETS:
        raise ValueError("Unsupported x264 preset")
    validate_input_color(input_color)
    ffmpeg, ffprobe = _tool(ffmpeg, "ffmpeg"), _tool(ffprobe, "ffprobe")
    source = _local(input_file)
    job = _local(job_dir, bound_volume=guard_storage is not None)
    if source.suffix.casefold() == ".mxf":
        raise ValueError("MXF is inventory-only")
    if not source.is_file():
        raise FileNotFoundError(source)
    def source_id():
        stat = source.stat()
        return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns

    identity = source_id()
    dest = job / "base.mov"
    if dest.exists():
        raise FileExistsError(dest)
    info = _probe(ffprobe, source)
    video = _pick(info["streams"], "video")
    if video is None:
        raise ValueError("No primary video stream")
    audio = _select_audio(info["streams"])
    duration = _timing(video, "duration")
    if duration is None:
        duration = Fraction(info.get("format", {}).get("duration", "0"))
    estimate = estimate_bounds(duration, preset_id)
    w, h = p.width, p.height
    rate = f"{p.mbps}M"
    settings = (f"nal-hrd=cbr:filler=1:force-cfr=1:keyint={p.gop}:min-keyint={p.gop}:"
                "scenecut=0:bframes=2:b-adapt=0:b-pyramid=none:ref=2:weightp=0:weightb=0:"
                "open-gop=0:slices=4:aud=1:repeat-headers=0:deblock=0,0:cabac=1:8x8dct=1")
    base = [ffmpeg, "-nostdin", "-hide_banner", "-v", "error", "-xerror", "-n"]
    mov = ["-map_metadata", "-1", "-map_chapters", "-1", "-write_tmcd", "0",
           "-video_track_timescale", str(p.fps_num), "-movie_timescale", "240000", "-f", "mov"]
    job.mkdir(parents=True, exist_ok=True)
    _guard(job, estimate, [], workspace_on_card=workspace_on_card)
    timeout = max(90, int(duration * 60))
    with tempfile.TemporaryDirectory(dir=job, prefix=".encode-") as tmp:
        work = Path(tmp)
        picture, result = work / "picture.mov", work / "complete.mov"

        def guard():
            if guard_storage:
                guard_storage()
            if source_id() != identity:
                raise ValueError("Input changed during the local encode")
            _guard(job, estimate, [picture, result], workspace_on_card=workspace_on_card)

        scan = _scan_video(ffprobe, source, video, input_color, work, timeout, guard)
        if audio.tracks and scan.first_pts is None:
            raise ValueError("Cannot align audio without the first decoded video timestamp")
        _run([*base, "-copyts", *INPUT_OPTIONS, "-threads", "4", "-i", source, "-map", f"0:{video['index']}",
              "-vf", _filters(p, scan), "-filter_threads", "4", "-c:v", "libx264", "-threads:v", "4",
              "-preset", x264_preset, "-profile:v", "high", "-level:v", f"{p.level//10}.{p.level%10}",
              "-b:v", rate, "-minrate", rate, "-maxrate", rate, "-bufsize", rate,
              "-x264-params", settings, "-pix_fmt", "yuv420p", "-color_range", "tv",
              "-colorspace", "bt709", "-color_trc", "bt709", "-color_primaries", "bt709",
              *mov, picture], timeout=timeout, guard=guard)
        track = _pick(_probe(ffprobe, picture)["streams"], "video")
        n = int((track or {}).get("nb_frames", 0))
        if not 0 < n <= estimate.frames:
            raise ValueError("Encoded video frame count is outside planned bounds")
        samples = n * 48000 * 1001 // p.fps_num
        inputs, audio_options = _audio_options(audio, source, scan.first_pts, samples)
        _run([*base, "-copyts", *INPUT_OPTIONS, "-i", picture, *inputs, "-map", "0:v:0", *audio_options,
              "-c:v", "copy", "-c:a", "pcm_s16be", "-ar", "48000", "-ac", "2",
              *mov, result], timeout=timeout, guard=guard)
        streams = _probe(ffprobe, result)["streams"]
        v, a = (_pick(streams, kind) or {} for kind in ("video", "audio"))
        if not (len(streams) == 2 and v.get("index") == 0
                and v.get("codec_name") == "h264" and v.get("profile") == "High"
                and (v.get("width"), v.get("height"), v.get("level")) == (w, h, p.level)
                and v.get("pix_fmt") == "yuv420p" and v.get("color_range") == "tv"
                and all(v.get(k) == "bt709" for k in ("color_space", "color_primaries", "color_transfer"))
                and v.get("sample_aspect_ratio") == "1:1" and v.get("field_order") == "progressive"
                and int(v.get("nb_frames", 0)) == n and _timing(v, "duration") == Fraction(n*1001, p.fps_num)
                and a.get("codec_name") == "pcm_s16be" and a.get("channels") == 2
                and a.get("sample_rate") == "48000" and a.get("time_base") == "1/48000"
                and a.get("duration_ts") == samples and a.get("start_pts") == v.get("start_pts") == 0):
            raise ValueError("Intermediate MOV failed AVC/PCM postflight")
        guard()
        _publish(result, dest)
    return EncodedLocal(dest, scan, audio)
