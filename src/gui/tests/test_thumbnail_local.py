"""Independently inspect marker order, EXIF offsets/lengths and both decoded rasters."""

import hashlib
import io
import os
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from xavcui import thumbnail


FF = Path(os.environ.get("XAVC_TEST_FFMPEG", r"D:\MultiMediaTools\Bin\ffmpeg.exe"))


def segments(jpeg):
    assert jpeg[:2] == b"\xff\xd8" and jpeg[-2:] == b"\xff\xd9"
    i = 2
    items = []
    while True:
        assert jpeg[i] == 255
        code = jpeg[i+1]
        n = int.from_bytes(jpeg[i+2:i+4], "big")
        assert n >= 2 and i+2+n <= len(jpeg)
        items.append((code, jpeg[i+4:i+2+n]))
        if code == 0xda:
            return items
        i += 2+n


def ifd(tiff, offset):
    size, = struct.unpack_from("<H", tiff, offset)
    fields = {}
    for i in range(size):
        tag, kind, n, value = struct.unpack_from("<HHI4s", tiff, offset+2+12*i)
        dtype = {3: "H", 4: "I"}[kind]
        fields[tag] = struct.unpack_from("<"+dtype*n, value)
    return fields, struct.unpack_from("<I", tiff, offset+2+12*size)[0]


class ThumbnailTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.src, self.dest = self.root / "source.mov", self.root / "thumbnail.JPG"

    def test_exif_and_both_images_with_independent_decode(self):
        subprocess.run([FF, "-v", "error", "-f", "lavfi", "-i", "color=red:s=64x64:d=0.1",
                        "-c:v", "libx264", self.src], check=True)
        thumbnail.make_thumbnail(self.src, self.dest, FF)
        main = self.dest.read_bytes()
        self.assertEqual(thumbnail.validate_thumbnail(self.dest),
                         {"size": len(main), "sha256": hashlib.sha256(main).hexdigest()})
        outer = segments(main)
        self.assertEqual(outer[0][0], 0xe1)
        self.assertEqual(outer[0][1][:14], b"Exif\0\0II*\0\x08\0\0\0")
        tiff = outer[0][1][6:]
        fields, next_ifd = ifd(tiff, 8)
        preview, tail = ifd(tiff, next_ifd)
        self.assertEqual((fields[0x100], fields[0x101], fields[0x212]), ((1280,), (720,), (2, 1)))
        self.assertEqual((preview[0x100], preview[0x101], preview[0x103], tail), ((160,), (120,), (6,), 0))
        self.assertFalse({0x10f, 0x110, 0x132, 0x927c} & (fields.keys() | preview.keys()))
        offset, length = preview[0x201][0], preview[0x202][0]
        self.assertEqual(offset + length, len(tiff))
        inner = tiff[offset:offset+length]
        for data, markers, wh in ((main, outer[1:], (1280, 720)), (inner, segments(inner), (160, 120))):
            codes = [m for m, _ in markers]
            self.assertEqual(list(dict.fromkeys(codes)), [0xdb, 0xc4, 0xc0, 0xda])
            self.assertEqual(codes, sorted(codes, key=(0xdb, 0xc4, 0xc0, 0xda).index))
            sof = dict(markers)[0xc0]
            self.assertEqual(struct.unpack_from(">BHHB", sof), (8, wh[1], wh[0], 3))
            self.assertEqual(list(sof[7::3]), [0x21, 0x11, 0x11])
            with Image.open(io.BytesIO(data)) as im:
                im.load()
                self.assertEqual(im.size, wh)
                self.assertGreater(im.getpixel((wh[0]//2, wh[1]//2))[0], 220)
                self.assertLess(max(im.getpixel((0, wh[1]//2))), 12)
                if data == inner:
                    self.assertLess(max(im.getpixel((80, 10))), 12)
                    self.assertGreater(im.getpixel((80, 18))[0], 220)
            frame = subprocess.run([FF, "-v", "error", "-f", "mjpeg", "-i", "-", "-frames:v", "1",
                                    "-pix_fmt", "rgb24", "-f", "rawvideo", "-"],
                                   input=data, capture_output=True, check=True).stdout
            self.assertEqual(len(frame), wh[0]*wh[1]*3)
            self.assertGreater(frame[(wh[1]//2*wh[0]+wh[0]//2)*3], 220)
        with self.assertRaises(FileExistsError):
            thumbnail.make_thumbnail(self.src, self.dest, FF)
        self.assertEqual(self.dest.read_bytes(), main)

    def test_stored_thumbnail_rejects_bad_exif_extent_and_jpeg(self):
        outer = thumbnail._jpeg(Image.new("RGB", (1280, 720)))
        inner = thumbnail._jpeg(Image.new("RGB", (160, 120)))
        app1 = thumbnail._exif(inner)
        broken_inner = b"\0\0" + inner[2:]
        _, ifd1 = ifd(app1[10:], 8)
        entry = app1.index(b"\x02\x02\x04\0\x01\0\0\0", 10 + ifd1 + 2) + 8
        wrong_length = app1[:entry] + struct.pack("<I", len(inner) - 1) + app1[entry+4:]
        for jpeg, expected in (
            (outer, "EXIF directory"),
            (outer[:2] + wrong_length + outer[2:], "preview extent"),
            (outer[:2] + app1[:-len(inner)] + broken_inner + outer[2:], "Incomplete thumbnail"),
            (outer[:2] + thumbnail._exif(inner + b"\0") + outer[2:], "Incomplete thumbnail"),
            (outer[:2] + app1 + outer[2:-2], "Incomplete thumbnail"),
        ):
            with self.subTest(expected=expected):
                self.dest.write_bytes(jpeg)
                with self.assertRaisesRegex(ValueError, expected):
                    thumbnail.validate_thumbnail(self.dest)

    def test_fail_closed(self):
        with self.assertRaises(ValueError):
            thumbnail.make_thumbnail(self.src, self.dest, Path("ffmpeg"))
        with self.assertRaises(FileNotFoundError):
            thumbnail.make_thumbnail(self.src, self.dest, FF)
        self.src.write_bytes(b"not media")
        with patch.object(thumbnail, "pillow_version", "unlocked"), self.assertRaises(RuntimeError):
            thumbnail.make_thumbnail(self.src, self.dest, FF)
        with self.assertRaisesRegex(ValueError, "failed"):
            thumbnail.make_thumbnail(self.src, self.dest, FF)
        with patch.object(thumbnail, "_run", return_value=b""), self.assertRaisesRegex(ValueError, "complete frame"):
            thumbnail.make_thumbnail(self.src, self.dest, FF)
        with self.assertRaisesRegex(ValueError, "APP1"):
            thumbnail._exif(bytes(65535))
        self.assertFalse(self.dest.exists())

    def test_wrong_sampling_is_refused(self):
        im = Image.new("RGB", (160, 120))
        original = Image.Image.save

        def jpeg420(image, file, fmt, **kwargs):
            return original(image, file, fmt, **dict(kwargs, subsampling=2))

        with patch.object(Image.Image, "save", jpeg420), self.assertRaisesRegex(ValueError, "4:2:2"):
            thumbnail._jpeg(im)


if __name__ == "__main__":
    unittest.main()
