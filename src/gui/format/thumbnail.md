# Local JPEG thumbnail and AVC/PCM intermediate

`make_thumbnail(base_mov, dest, ffmpeg)` uses frame zero of the intermediate. FFmpeg
returns exactly 1280 x 720 x 3 RGB bytes (display aspect preserved with black
padding). Pillow 10.4.0 / libjpeg-turbo 3.0.3 encodes both baseline JPEGs at quality
88, with subsampling 4:2:2. The 160 x 120 preview fits the whole main image into
160 x 90 with 15 black rows above and below. It is not stretched or cropped.
The JPEG library versions are checked before generating output.

| Field / order | Encoding and validation |
| --- | --- |
| Main marker sequence | `SOI APP1 DQT+ DHT+ SOF0 SOS ... EOI`. No APP0. Move the generated Huffman table segments before SOF0; retain the table contents, scan header and entropy data. |
| Inner marker sequence | Same as main without APP1; has its own SOI and EOI. |
| SOF0 | Precision 8, height/width big-endian uint16, component count 3; Y, Cb, Cr IDs 1, 2, 3 with sampling bytes `21 11 11` (hex). Both generated frames are checked before publication. |
| APP1 | `FF E1`, big-endian uint16 length **including its two length bytes**, `Exif` + two zero bytes, TIFF header, IFD0, IFD1, complete embedded JPEG. Reject if length exceeds 65535. |
| TIFF header | `II`, little-endian uint16 42, uint32 8 (first IFD offset). All IFD offsets are relative to the `II` byte, not the JPEG SOI. |
| Both directories | uint16 count, sorted 12-byte entries `(tag:u16, type:u16, count:u32, inline value:4 bytes)`, uint32 next-directory offset. SHORT=3; LONG=4. |
| IFD0 tags | `0100/0101` LONG width/height 1280/720; `0112` SHORT orientation 1; `0212` two SHORTs `(2,1)` for YCbCr subsampling. Next offset points to IFD1. |
| IFD1 tags | Same four tags at 160/120; `0103` SHORT compression=6; `0201` LONG preview SOI offset; `0202` LONG complete preview length including SOI/EOI. Next offset zero. Preview ends exactly at the APP1 boundary. |

Tags are hexadecimal. No manufacturer, serial number, timestamps, private data,
reference media, or original EXIF header are inputs. The reference for marker
ordering is `docs/experiments/0012_thumbnail-422-rebuild.md`; the generated IFD
layout is new. `test_thumbnail_local.py` independently walks both JPEGs and TIFF
directories, decodes with Pillow and FFmpeg, and checks pixel positions. This is
a software format check, not evidence of camera thumbnail display.

## Intermediate contract

`encode_local` accepts local standalone media supported by the explicit demuxer
allowlist (no MXF, playlists or network protocol). Pass absolute FFmpeg/ffprobe
executable paths; the library never discovers tools via PATH. The caller must
choose computer-local inputs/jobs and enforce its volume policy. Results are
new files only. Staging is private to the job; publication cannot replace a
pre-existing output. The program does not enumerate or access a camera itself.

The first default non-cover video and first default audio are selected, or the
first eligible stream of each type if none is marked default. Separate audio
programs are not merged. For declared SDR the pixel transform uses the supplied
matrix, primaries, transfer and range. Confirmation only fills missing fields:
Rec.709 primaries/transfer, Rec.709 matrix and limited range for ordinary YUV;
RGB uses its identity matrix and full range, JPEG-range YUV defaults to full.
Unsupported explicit declarations, PQ/HLG, recognized HDR side data, and
wide gamut with missing transfer are refused. A bounded, incremental decoded-
frame check also rejects reported color interpretation changes. Unsignaled HDR
cannot be identified reliably from pixels. The caller must not confirm unknown
material as SDR unless it knows the source.

`bwdif` processes frames marked interlaced. Scaling accounts for sample aspect
ratio, produces square pixels and pads to the target. Audio is aligned to video
start, downmixed/resampled or synthesized as silence. After encoding the video,
read its **actual** sample count N; write exactly `N*48000*1001 // fps_num` stereo
PCM16BE sample frames. Only video stream-copy is performed in the PCM pass.
Read back the two tracks before publishing `base.mov`. This MOV is input for
the separate final AVC timing and XAVC packaging stages, not a camera clip.

| Preset | Dimensions | fps numerator (/1001) | Mbps / Mbit VBV | High level | closed GOP |
| --- | --- | ---: | ---: | ---: | ---: |
| hd25_5994 | 1920 x 1080 | 60000 | 25 | 4.2 | 30 |
| hd50_5994 | 1920 x 1080 | 60000 | 50 | 4.2 | 30 |
| hd16_2997 | 1920 x 1080 | 30000 | 16 | 4.0 | 30 |
| hd50_2997 | 1920 x 1080 | 30000 | 50 | 4.1 | 15 |
| uhd60_2997 | 3840 x 2160 | 30000 | 60 | 5.1 | 15 |

`estimate_bounds(duration, preset_id)` reserves up to four product estimates
(video spool, base, product, verification) plus 64 MiB. Each estimate includes
the configured video rate and one VBV burst, PCM, 1536 bytes/frame for RTMD and
indexes, and 1 MiB headers. Refuse estimates at or above 4 GiB; recheck actual
file sizes and available space during preparation. Final offsets and final file
size must still be checked by the packager. Reported rates are x264 settings,
not an assertion that a short stream's measured mean equals the nominal rate.

Evidence for the five candidate settings: experiments 0026 and 0028. These
historical camera observations do not certify new media. The tests generate
their own local clips and do not require old tools, firmware, or a mounted card.
