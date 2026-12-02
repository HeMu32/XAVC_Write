# Minimal Rec.709 RTMD sample

One independently generated 1024-byte metadata sample for each **presentation**
frame. No seed, sensor readings, copied packet, private UUID or compiled Sony
code. All multibyte fields below are big-endian. This is the measured compact
EDIUS subset, not a description of native camera gyro/lens metadata.

| Offset / bytes | Meaning in candidate | Basis |
|---|---|---|
| 0 / 2 | Header length 28 | Observed; first KLV starts at 28 |
| 2 / 1, 3 / 1 | `1,0` | Fixed header discriminants; normative names not established |
| 4 / 2 | KLV section size 80 | Exactly the first set including key and BER length |
| 6 / 2 | Padding size 916 | `1024 - 28 - 80`; all observed padding bytes are zero |
| 8 / 2, 10 / 2 | `0xf001`, payload size 16 | Measured extension identifier and matching extent |
| 12 / 1 | `1` | Fixed observed time header discriminator |
| 13 / 3 | Binary hour, minute, second | Changes agree with packed LTC |
| 16 / 2 | Binary frame within second | 0..29 or 0..59 including field/half-step |
| 18 / 2 | Nominal frame count 30 or 60 | Differs between the two cadences |
| 20 / 4 | Packed drop-frame LTC, little-component order `FF SS MM HH` | Decimal nibbles; FF bit 6 is drop-frame, SS bit 7 is the 59.94p half-step |
| 24 / 4 | Zero user bits/reserved candidate value | Always zero here; no source user bits or sensor data claimed |
| 28 / 16 | Camera metadata local-set UL `060e2b34.02530101.0c020101.02010000` | RDD 18 and both samples |
| 44 / 4 | BER `83 00 00 3c` | Long-form three-byte length, set body 60 |
| 48, 68, 88 / 20 each | u16 local tag, u16 value length 16, 16-byte universal label | Three named Rec.709 declarations below |
| 108 / 916 | Zero fill | Outside the BER length, within the fixed sample |

| Tag | RDD 18 meaning | UL value |
|---|---|---|
| `3210` | Capture gamma equation | `060e2b34.04010101.04010101.01020000` |
| `3219` | Capture color primaries | `060e2b34.04010106.04010101.03030000` |
| `321a` | Coding equations | `060e2b34.04010101.04010101.02020000` |

Public reference: SMPTE RDD 18:2021, *Acquisition Metadata Sets for Video
Camera Parameters*, Camera Unit Metadata Set (pp. 7-9) and color-related
elements (sections 5.4.25-5.4.27, pp. 24-25)
(`https://pub.smpte.org/latest/rdd18/rdd18-2021.pdf`). This identifies the
local set, not the entire surrounding Sony MP4 sample or its acceptance rules.
There is no claim that the private header fields are all required. Header
framing and lengths are an interpretation consistent with these two reference
files, not a standard-derived parser for arbitrary camera RTMD.

At 29.97p each sample has a new 30-count label; 59.94p has two samples per
label and marks the second in `SS`. Skip `;00` and `;01` at the start of each
minute except every tenth. Wrap labels after 24 hours. Candidate start is
zero; source comparison includes the observed nonzero start for one reference.
`inspect_rtmd` separately parses the two clocks, subtracts skipped labels to
recover the frame ordinal, parses set length and local tags, and checks the
padding. It does not invoke the writer or compare against a generated packet.

| Timescale | Frame | Packed bytes hex | Boundary |
|---:|---:|---|---|
| 60000 | 0, 1 | `40000000`, `40800000` | first half-step pair |
| 60000 | 3599, 3600 | `69d90000`, `42000100` | first skipped labels |
| 30000 | 1799, 1800 | `69590000`, `42000100` | first skipped labels |
| 30000 | 17981, 17982 | `69590900`, `40001000` | no skip at tenth minute |
| 30000 | 2589408 | `40000000` | synthetic 24-hour rollover |

Independent static comparison performed from the local reference MP4 sample
tables, reading the entire metadata track only:

| Local sample | Input starting ordinal | Matching packets | Concatenated packet SHA-256 |
|---|---:|---:|---|
| `analysis/C0007-reference-0023.MP4`, 59.94p | 0 | 14,170 / 14,170 | `a05726bdc50ea8f81c448b75aa840c15ff5deee0d872a666a42534054900ad19` |
| `analysis/C0001-reference-0026.MP4`, 29.97p | 2229 (`00:01:14;11`) | 90 / 90 | `d7fc2dd50b4d9648f3fac040f9928602b970f910b9b5d5bd98e63279bd4ee6d5` |

These digests are test oracles, not generator inputs. They match
`analysis/rtmd-reference-0026-hd25_5994.json` and
`analysis/rtmd-reference-0026-uhd60_2997.json`. The 29.97p source does not
itself span a drop-minute boundary; tenth-minute and 24-hour transitions are
synthetic tests. Additional presets reuse the corresponding cadence. Packet
equality does not establish Sony reader acceptance, physical playback, audio,
seeking, database repair or model-specific behavior.
