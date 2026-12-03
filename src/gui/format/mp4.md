# Compact MP4 candidate

`xavcui.mux.build_candidate(base_mov, job_dir, preset_id, clip, stamp, *,
unallocated=False, bound_volume=False)` requires a complete local AVC +
`pcm_s16be` MOV, an existing staging directory and an offset-aware datetime.
Numbered candidates use `C0001` through `C9999`. The current transfer
workflow starts with `C0000` and `unallocated=True`; the stem is allocated
and published later at commit. It is **not a
source transcoder, MXF reader/writer, catalog writer, or deployer**. MXF is
inventory only. No installed Sony software, camera card, historical Python code,
camera file, or template is used at runtime. Fields are serialized big-endian.

| Top-level box | Fields and source |
|---|---|
| `ftyp` (28 B) | `XAVC`, minor `0x01001fff`, compatible `XAVC/mp42/iso2`. Compact reference, not the `iso6` camera variant with a large `free`. |
| `uuid` PROF (148 B) | User type `50524f46-21d2-4fce-bb88-695cfac9c740`, version/flags 0, 32-bit child count 3. Use the structurally valid descriptor observed in local C6359/C6501, **not** the corrupt VPRF prefix of the C0007 diagnostic reference. |
| `mdat` | `size32=1`, ASCII `mdat`, 64-bit size inclusive of 16-byte header. First sample at offset 192. GOP groups: contiguous metadata, video, then audio. Backpatch length after writing. No alignment assumption between groups. |
| `moov` | Version-0 `mvhd`, three `trak`s. Identity display matrix, rate 1.0, volume 1.0, next ID 4. Header dates are UTC seconds since 1904-01-01, truncated to the same whole second as NRT. |
| `meta` | Full box, `hdlr` type `nrtm` and full `xml ` box containing exactly the sidecar bytes. Neither lens profile nor proprietary sensor records are generated. |

**Profile descriptor.** Offsets below are from the beginning of each child
payload (including its version/flags); they are not absolute file positions.

| Child | Bytes and candidate values |
|---|---|
| FPRF (12 B payload) | `0:u32=0`, `4:u32=0x20000000`, `8:u32=0`. Fixed observed profile flags; not a general supported-flags matrix. |
| VPRF (44 B) | `0:u32=0`, `4:u32=1` video track, `8:4cc=avc1`, `12..15:u8[4]=1,100,0,level_idc`, `16:u16=3`, `18:u16=2` (observed mode pair), `20/24:u32` nominal average/maximum kbps, `28/32:u32` same rate declaration, `36/38:u16` pixel width/height, `40/42:u16=1,1`. Rate declarations are the measured words `0x003bf0a6` or `0x001df853`; these are not timestamps or measured bitrates. |
| APRF (36 B) | `0:u32=0`, `4:u32=2` audio track, `8:4cc=twos`, `12/16:u32=0`, `20/24:u32=1536` kbps, `28:u32=48000`, `32:u32=2`. The data stream is stereo, not two mono tracks. |

`xavcui.encode_options` defines the supported custom combinations in
addition to these built-in presets.

| Built-in preset | Dimensions | Timescale | Nominal kbps | AVC level / XML suffix | Frames/group |
|---|---|---:|---:|---|---:|
| hd25_5994 | 1920x1080 | 60000 | 25000 | 42 / L42 | 30 |
| hd50_5994 | 1920x1080 | 60000 | 50000 | 42 / L42 | 30 |
| hd16_2997 | 1920x1080 | 30000 | 16000 | 40 / **L4** | 30 |
| hd50_2997 | 1920x1080 | 30000 | 50000 | 41 / L41 | 15 |
| uhd60_2997 | 3840x2160 | 30000 | 60000 | 51 / L51 | 15 |

**Tracks and timing.** IDs 1/2/3 have handlers `vide/soun/meta`, media headers
`vmhd/smhd/nmhd`, and one self-contained data reference. Each `stsd` entry
begins with six reserved bytes and a 16-bit data reference index 1. The
78-byte fixed visual entry uses preset dimensions, 72 dpi, frame count 1,
Pascal string `AVC Coding`, 24-bit depth, predefined -1; its sole child is
the **rewritten** `avcC`. `twos` uses version 0, channels 2, 16 bits, 48 kHz
in 16.16 format; every sample is one 4-byte L/R sample frame. `rtmd` has no
extension; `tref/cdsc` on track 3 names the video track (u32 1).
Track-end USMT uses the PROF UUID suffix with fourcc `USMT`. `MTDT` contents:
one u16 count, u16 record length 18, u32 type 10, u16 language `0x55c4`,
u16 binary encoding 0, u32 class 1 (AV) or 16 (metadata), u32 zero.
The wider meaning/necessity of the class bits is not established.

Video and metadata have `stts=(N,1001)`; audio has `(A,1)` at 48000.
For group `[i,j)`, `A(j)-A(i)` stereo samples are written where
`A(x)=floor(x*48000*1001/timescale)`. No independent per-group rounding.
Excess PCM is trimmed; missing samples are zero padded. `stsc` compresses
runs of equal group length; `stco` uses actual write positions; `stsz` uses
rewritten per-AU sizes or constant 4/1024. Positive version-0 composition
offsets and one-based sync indices are parsed from the base and reserialized.
One rate-1 edit per track spans `N*1001` movie ticks; video uses the base
media start offset, other tracks zero. The validator checks the edited
presentation timeline contains every 1001-tick slot exactly once.

**NRT and UMID.** XML uses `urn:schemas-professionalDisc:nonRealTimeMeta:ver.2.00`.
Each invocation creates a 32-byte material ID: the observed UUID-based basic
UMID label/length/instance (`060a2b340101010501010d23 13 000000`) and a
new RFC 4122 variant UUIDv4. It declares frame count, whole-second date with
zone, start/end drop-frame labels, half-step mode, preset video name/layout,
two LPCM16 channel mappings and output Rec.709 encoding. No lens/device
identity is copied. The returned `umid`, `creation_time`, `frames`,
`start_timecode` and `end_timecode` belong to this job. Media paths are
`mp4` and `xml`. Readback also returns `timescale`, `duration_ticks`,
`audio_samples`, `pcm_sha256`, `groups` and independent AVC statistics.

**Validation and limits.** In `test311`, run `python -m unittest discover -s
src/gui/tests -p "test_mux*.py" -v`. The suite synthesizes color bars/motion
and two distinct PCM channels; it needs FFmpeg/libx264 and ffprobe, not private
media. It tests five complete files, nonempty remainder groups, actual packet
layouts, FFprobe stream declarations, full FFmpeg decoded video frame records
and PCM equivalence. It also mutates output fields and tests short/long audio,
identity, no clobber and size rejection. At runtime `validate_candidate`
independently verifies completed tables, groups, elementary streams (including
VCL preservation), sample-index/timecode consistency, masked fields, PCM hash
and XML; full software decode is a **separate** backend step. Input is the
application's local intermediate, not arbitrary MOV dialects. The mmap reader
does not load all `mdat`; sample indices use bounded memory (32 MiB `moov`,
500,000 table rows, 32 MiB maximum AU). Output reaching 4 GiB is rejected;
no splitting, no fragmented MP4, no conversion of signed offsets or edit lists.
Candidates with fewer than two frames are rejected because the supported NRT
form has distinct start and end entries.
Windows job publication uses no-replace rename. The two local names are not
atomic together; a late publication failure can leave a local orphan, not a
successful job or a card operation.

Source trail: `analysis/agent-container-review-0025.md`, local static
`analysis/C6359-reference-0023.MP4` and `analysis/C6501-reference-0028.MP4`
for valid PROF/track fields, `analysis/C0007-reference-0023.MP4` for compact
layout/track conventions, the saved C0010 XML under `backup/snap_20261114T164015`,
and `docs/experiments/0031_repair_codec_name.md`. Historical reader/playback
results are not results for these independently generated files. No Sony
reader, UI listing, hardware playback, seeking, repair or cross-card acceptance
has been tested here.
