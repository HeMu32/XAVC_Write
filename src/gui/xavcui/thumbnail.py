"""Build the standalone local EXIF thumbnail; no reference JPEG or camera tags."""

import hashlib
import io
import struct
import tempfile
from pathlib import Path

from PIL import ExifTags, Image, JpegImagePlugin, __version__ as pillow_version, features

from .encode import INPUT_OPTIONS, _local, _publish, _run, _tool
from .paths import read_local_artifact


def _jpeg(image):
    data = io.BytesIO()
    image.save(data, "JPEG", quality=88, subsampling="4:2:2", optimize=False, progressive=False)
    raw = data.getvalue()
    if not raw.startswith(b"\xff\xd8") or not raw.endswith(b"\xff\xd9"):
        raise ValueError("Incomplete JPEG from encoder")
    parts = {0xdb: [], 0xc4: [], 0xc0: []}
    pos = 2
    while pos + 4 <= len(raw):
        marker, size = struct.unpack_from(">HH", raw, pos)
        code = marker & 255
        end = pos + 2 + size
        if marker >> 8 != 255 or size < 2 or end > len(raw):
            raise ValueError("Invalid JPEG marker bounds")
        if code == 0xda:
            if not (parts[0xdb] and parts[0xc4] and len(parts[0xc0]) == 1):
                raise ValueError("Missing JPEG coding tables/frame")
            return raw[:2] + b"".join(seg for group in parts.values() for seg in group) + raw[pos:]
        if code in parts:
            if code == 0xc0:
                expected = struct.pack(">BHHB", 8, image.height, image.width, 3)
                payload = raw[pos+4:end]
                if (len(payload) != 15 or payload[:6] != expected or
                        payload[6::3] != b"\x01\x02\x03" or payload[7::3] != b"\x21\x11\x11"):
                    raise ValueError("JPEG is not baseline 8-bit YCbCr 4:2:2 at requested size")
            parts[code].append(raw[pos:end])
        elif code != 0xe0 or not raw[pos+4:end].startswith(b"JFIF\0"):
            raise ValueError("Unexpected marker in generated JPEG")
        pos = end
    raise ValueError("Missing JPEG scan")


def _exif(preview):
    def directory(entries, following):
        result = bytearray(struct.pack("<H", len(entries)))
        for tag, kind, values in entries:
            field = struct.pack("<" + ("H" if kind == 3 else "I") * len(values), *values)
            result.extend(struct.pack("<HHI4s", tag, kind, len(values), field))
        return bytes(result) + struct.pack("<I", following)

    def basic(w, h):
        return [(0x100, 4, [w]), (0x101, 4, [h]), (0x112, 3, [1]), (0x212, 3, [2, 1])]

    outer = basic(1280, 720)
    inner = sorted(basic(160, 120) + [(0x103, 3, [6]), (0x201, 4, [0]), (0x202, 4, [len(preview)])])
    ifd1 = 8 + len(directory(outer, 0))
    offset = ifd1 + len(directory(inner, 0))
    inner = [(tag, kind, [offset] if tag == 0x201 else value) for tag, kind, value in inner]
    payload = b"Exif\0\0II" + struct.pack("<HI", 42, 8) + directory(outer, ifd1) + directory(inner, 0) + preview
    if len(payload) + 2 > 65535:
        raise ValueError("Preview exceeds JPEG APP1 length")
    return b"\xff\xe1" + struct.pack(">H", len(payload) + 2) + payload


def make_thumbnail(base_mov: Path, dest: Path, ffmpeg: Path, *, bound_volume=False) -> None:
    """Create a new 1280x720 JPEG with a letterboxed, embedded 160x120 JPEG."""
    tool = _tool(ffmpeg, "ffmpeg")
    source, dest = (_local(path, bound_volume=bound_volume) for path in (base_mov, dest))
    if not source.is_file():
        raise FileNotFoundError(source)
    if dest.exists():
        raise FileExistsError(dest)
    if (pillow_version, features.version_feature("libjpeg_turbo")) != ("10.4.0", "3.0.3"):
        raise RuntimeError("This thumbnail encoder requires Pillow 10.4.0 / libjpeg-turbo 3.0.3")
    size = 1280 * 720 * 3
    frame = _run([tool, "-nostdin", "-hide_banner", "-v", "error", "-xerror", *INPUT_OPTIONS,
                  "-i", source, "-map", "0:V:0", "-frames:v", "1", "-vf",
                  "scale=1280:720:force_original_aspect_ratio=decrease:reset_sar=1:flags=lanczos,"
                  "pad=1280:720:(ow-iw)/2:(oh-ih)/2", "-pix_fmt", "rgb24",
                  "-f", "rawvideo", "pipe:1"], output_limit=size)
    if len(frame) != size:
        raise ValueError("No complete frame for thumbnail")
    main = Image.frombytes("RGB", (1280, 720), frame)
    preview = Image.new("RGB", (160, 120))
    preview.paste(main.resize((160, 90), Image.Resampling.LANCZOS), (0, 15))
    jpeg = _jpeg(main)
    app1 = _exif(_jpeg(preview))
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".thumb-") as tmp:
        staged = Path(tmp) / "complete.jpg"
        staged.write_bytes(jpeg[:2] + app1 + jpeg[2:])
        _publish(staged, dest)


def validate_thumbnail(path: Path) -> dict:
    """Decode the stored outer JPEG and its TIFF-referenced JPEG preview."""
    def open_jpeg(raw):
        if not raw.startswith(b"\xff\xd8") or not raw.endswith(b"\xff\xd9"):
            raise ValueError("Incomplete thumbnail JPEG")
        return Image.open(io.BytesIO(raw), formats=["JPEG"])

    def check_raster(image, size):
        if (image.size != size or image.mode != "RGB" or image.info.get("progressive")
                or JpegImagePlugin.get_sampling(image) != 1):
            raise ValueError("Unexpected thumbnail size or baseline 4:2:2 layout")
        image.load()

    def basic(w, h):
        return {0x100: w, 0x101: h, 0x112: 1, 0x212: (2, 1)}

    raw = read_local_artifact(path, 4 << 20)
    try:
        with open_jpeg(raw) as main:
            check_raster(main, (1280, 720))
            exif = main.getexif()
            if dict(exif) != basic(1280, 720):
                raise ValueError("Unexpected thumbnail EXIF directory")
            inner = dict(exif.get_ifd(ExifTags.IFD.IFD1))
            offset = inner.pop(0x201, None)
            length = inner.pop(0x202, None)
            tagged = main.info.get("exif", b"")
            if (inner != {**basic(160, 120), 0x103: 6}
                    or not tagged.startswith(b"Exif\0\0")
                    or type(offset) is not int or type(length) is not int
                    or offset < 8 or length <= 0 or offset + length != len(tagged) - 6):
                raise ValueError("Invalid thumbnail EXIF preview extent")
            with open_jpeg(tagged[6 + offset:]) as preview:
                check_raster(preview, (160, 120))
                if preview.getexif():
                    raise ValueError("Unexpected metadata in thumbnail preview")
    except (OSError, SyntaxError, struct.error) as exc:
        raise ValueError("Cannot decode stored thumbnail JPEG") from exc
    return {"size": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
