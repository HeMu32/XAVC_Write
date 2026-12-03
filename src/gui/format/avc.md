# AVC writer / mux contract

`xavcui.avc.prepare_avc(source_avcc, sample_factory, preset)` receives the
avcC **payload** (not a box), a callable returning a fresh iterable of base
sample bytes on each call, and a built-in or canonical custom encoding
key accepted by `xavcui.encode_options`. Each item is exactly one length-prefixed AVC access
unit in decode order. The result exposes `avcc: bytes`, `frame_count: int`
and `iter_samples()` yielding final four-byte-framed samples in decode order.
Consume each pass through exhaustion, discarding partial mux output on error.
Write final avcC; keep original timing and sync flags, rebuild sample sizes
and offsets from the emitted bytes. No video or PCM file is opened here.

`xavcui.avc_verify.verify_avc(avcc, samples, preset, *, base_avcc, base_samples,
composition_offsets, sync_flags)` reads the completed output independently.
The last three iterables and `samples` must have equal lengths. Offsets are
PTS minus DTS in media ticks (1001 per frame); sync flags correspond to stss.
Pass normalized integer offsets, not seconds or presentation-order indices.
The caller must separately verify the actual DTS cadence, edit list, sample
tables and whole-file software decode.

## Wire fields and whitelist

This is the new encoder's restricted contract, not a validator for arbitrary
AVC inputs. Field identifiers follow H.264 SPS/VUI, HRD and SEI syntax. The
target timing and byte-count conventions are documented in experiments 0017,
0026 and 0028. No external parameter-set template is used.

| Location | Encoding / writer action | Read-back check |
| --- | --- | --- |
| avcC bytes 0..5 | Version 1, High (100), compatibility 0, preset level, `FF E1` | Exactly one SPS; four-byte lengths; matching SPS profile/level |
| avcC byte 6 onwards | 16-bit big-endian SPS length + SPS, one PPS with 16-bit length, optional original High extension | Same PPS, SPS id link and extension; no in-band parameter sets |
| SPS VUI | `num_units_in_tick` and `time_scale` are 32-bit unsigned MSB-first; 2002/240000 at 59.94p, 4004/240000 at 29.97p; fixed-frame-rate bit 1 | Exact values; encoded dimensions, progressive 8-bit 4:2:0, limited Rec.709 and the untouched SPS bits checked |
| HRD | Insert VCL HRD after NAL HRD using its descriptor; one CBR schedule each, low-delay flag 0 | Bit-identical descriptors; rate and capacity match preset. Rate `(value+1) << (6+scale)` bits/s; capacity `(value+1) << (4+scale)` bits |
| Sample | Each escaped NAL including its one-byte header preceded by its byte count as 32-bit big-endian | Parse **every** span; only types 1, 5, 6, 9, 12, forbidden-zero bit clear |
| AUD | `09 10` for I, `09 30` for P, `09 50` for B | One per AU, first except for one optional libx264 UUID user-data SEI at the start of AU 0 |
| SEI | `FF`-extended payload type/length in bytes; write type 0 only, RBSP byte-align and re-escape; type 1 and other payloads preserved | NAL/message order and non-BP contents compared to base; on IDR exactly one BP before PT, including within a shared NAL; one PT before VCL on every AU |
| BP | Unsigned Exp-Golomb SPS id; NAL delay/offset, then VCL delay/offset, all unsigned `initial_cpb_removal_delay_length_minus1 + 1` bits in 90 kHz ticks | Correct SPS id, widths, padding, positive delay and delay + offset = floor(90000 * capacity / rate) for each group |
| VCL / filler | Copied in original order without rebuilding their payloads | All bytes agree; four slices of one progressive picture, first MB zero, strictly increasing in-range starts. IDR NALs must be referenced I slices; other VCL must be P or B. Filler follows the fourth slice |
| PT / container | Base PT copied byte-for-byte | CPB delay matches decode cadence since **previous** BP modulo its field width. DPB delay equals PTS-DTS in VUI clock ticks; IDR/BP matches preset GOP and sync flags |

## CPB model and limits

Both schedules use the escaped NAL-unit conformance point: count header +
escaped payload for *every* in-sample NAL for NAL HRD; only slices **and
filler** for VCL HRD. Never include MP4 length prefixes, Annex B start codes,
avcC, or track overhead. The encoder still owns all image coding/rate control.

At BP `i`, with cumulative earlier group bits `B[i]`, frame rate `F/1001`,
and group input rate `R`, emit `initial + floor(90000*(i*1001/F - B[i]/R))`.
The two initial values are chosen separately. Two source passes establish
total bits, feasible arrival/deadline and capacity bounds. Preflight reserves
32 bytes of potential escaped size change per BP for NAL HRD, none for VCL
HRD, and one rounding tick. Infeasible guarded intervals are rejected; this
conservative bound can reject an otherwise feasible stream. The emission
pass counts its own final sizes and each pass is bound to a length-delimited
SHA-256 of the source. No file-length-sized payload or schedule list is kept.

Independent verification tracks minimum/maximum clock bias over all BP
restart points: earliest removal checks arrival deadlines; latest removal
checks capacity. Overflow is only reported if enough later bits exist to
exceed capacity (including the EOF tail). A later BP must be within floor
or ceiling of every earlier restart's derived delay. Integer arithmetic is
exact. This is not a full DPB, decoder, device, or conformance certification.

`tests/test_avc_retime.py` generates redistributable synthetic inputs locally
with libx264, checks all five presets, covers forbidden mutations applied to
**both** sides of the byte comparison, and compares the streaming CPB
verdict against a quadratic rational-arithmetic oracle. The external software
decode comparison is distinct from the CPB verdict.
