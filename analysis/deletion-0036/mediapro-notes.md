# 0036 Independent MEDIAPRO Delete/Writeback Notes

Date: 2026-11-14 (Asia/Shanghai).

Scope: Sony M4 6.02 `libmpr.so`, MEDIAPRO deletion and writeback only.
Read README, current-status, experiment0035, static-analysis and ghidra-re
skills first. No F: access, card mutation, original-report edits, commit,
Ghidra project open, or new Ghidra export. Only this note was written.
New disassembly below was read directly from ELF with Capstone/pyelftools.
Main-agent deletion scheduling and DATABASE 0x8010 work are outside scope.

## Identity and Address Convention

- Firmware: `firmware/m4-v602/usr/lib/libmpr.so`.
- SHA-256: `1a7a8007828810f948eb4fb95b9a269176355553a69977f6d8f2ae59516f5532`.
- ELF64, little-endian, AArch64, ET_DYN.
- All addresses below are ELF VMA, not file offsets or runtime addresses.
- Existing Ghidra exports have address bias +0x100000.
- All 2,001 instruction rows in `analysis/deletion-0034/static/*.asm`
  were independently compared to original ELF bytes and matched.
- Vtables were resolved from original `.rela.dyn` relocations, not guessed
  from method names. Earlier `analysis/mediapro-vtables-0021.json` provides
  most entries; the state +0xc0 entry was checked directly in this work.

## Main Result

The observed file is reproduced byte-for-byte by the actual indexed-span
deletion rule, not merely equivalent after XML normalization:

1. An indexed Material span begins immediately after the previous
   Material closing tag, or after `<Contents>` for the first Material.
2. Its end is immediately after the target Material closing tag.
   The preceding newline and indentation therefore belong to this span.
3. Move subsequent XML through the closing `</MediaProfile>` left.
4. Append one ASCII space (0x20) per removed byte.
5. Preserve bytes beyond that logical XML end at their existing offsets.
6. Overwrite the root createdAt value, including its closing quote,
   in place. Do not regenerate unrelated XML.

This exactly explains all four observations: removal of target Material,
absence of a leftover empty line, unchanged file size, and larger tail.

## Exact Snapshot Reconstruction

Inputs:

- Before: `backup/snap_20261114T162158/PRIVATE/M4ROOT/MEDIAPRO.XML`
  SHA-256 `bae2366459a97ee9f7f64698432a1997ab4a0cc219163c76abde85599958cb95`.
- After: `backup/snap_20261114T164015/PRIVATE/M4ROOT/MEDIAPRO.XML`
  SHA-256 `ebd85db5393f01b84390009bdb036c68bfa8d86c9b8457a0794f8630ed2fa63c`.
- Both are 22,528 bytes.

Expat start/end events were used to recover the same span boundaries
from the saved before file. Each span is half-open `[start,end)`:

| Target | Start | End | Removed Bytes |
|---|---:|---:|---:|
| C6352 | 7600 | 8190 | 590 |
| C6511 | 17237 | 17614 | 377 |
| C6514 | 18366 | 18742 | 376 |
| C6517 | 19118 | 19494 | 376 |
| C6519 | 19869 | 20244 | 375 |
| C6522 | 20992 | 21367 | 375 |
| Total | | | 2469 |

Each span starts with `\n\t\t<Material uri="./` and ends with
`</Material>`. C6352's whole nested proxy description is inside its span.

The original root closing tag ends at offset 22,523. The five following
bytes are `\r\n   `. Remove the six ranges, move the remainder through
that root closing tag, and append 2,469 spaces before the original five
tail bytes. Change only the first occurrence of
`2026-11-14T01:07:03+08:00` to `2026-11-14T16:39:03+08:00`.
Result: length 22,528, **zero byte differences from the after file**.
Root time starts at byte 121, is 25 bytes, and its following quote is
also included in the firmware's write.

Tail whitespace is consequently 2469 + 5 = 2474 bytes. It is not all
newly generated: the preexisting final CR/LF and three spaces survive.
The calculation does not recover the six real deletion times or order.
For these nonempty Contents spans, the final body follows the same rule
when deletions are applied sequentially.

## Exact Call Chain and Virtual Targets

### Lookup and Delete

- `0xae380` (`mpr::DeleteMediaProfileClip`), existing C+ASM:
  `analysis/deletion-0034/static/001ae380_DeleteMediaProfileClip.*`.
  Filename parsing calls `0xae1ac` at `0xae3a8`.
- At `0xae3c8`, calls API wrapper `0x18223c` with filename clip number
  and an output slot initially 0xffffffff.
- Wrapper callsite `0x1822c4` uses profile virtual +0x68.
  M4 profile address point **0x2fd900** resolves this to **0x18e55c**.
  It returns a **one-based Material table index**, not the filename
  number and not a DATABASE slot.
- `0xae3d8` calls `0x18233c` with that index and count=1.
- Wrapper callsite `0x1823c0` uses profile virtual +0xb0 -> **0x1875c0**.
  This checks count against the current profile count and the bound
  1..100, then calls **0x1872f0**.
- `0x1872f0` converts one-based table indices to zero-based XML spans.
  For associated Metadata entries it can add extra indices; that branch
  must not be reduced to a universal single-Material rule.
- At **0x1873ec** it calls parser virtual +0x48 with `w3=1`
  set at `0x1873dc`: this selects the write-and-flush output path.

Parser virtual chain, resolved using actual relocations:

| Layer | Address Point | Offset | Target |
|---|---:|---:|---:|
| Common parser facade | 0x2fdda8 | 0x48 | 0x18ae50 |
| Parser implementation | 0x2fde68 | 0x48 | 0x18b758 |
| Loaded parser state | 0x2fdfd0 | 0x40 | 0x18d120 |

The facade/implementation delegate using these slots.
`0x18b758` selects the state pointer from implementation
`+0x78 + 8 * state_number`, where state_number is at +0x70.
This is not a static call to a function selected by its name.

### Where the Span Boundaries Come From

- Parser end callback **0x192834** matches `Material`.
- `0x192894..0x1928b4` increments the Material count and writes
  `index[count] = current XML event end`, at table +0x20 + count*4.
- Initial index[0] is set at **0x192fec..0x192ff0**, when the
  `Contents` start tag is recognized by **0x192f30**.
- Wrapper **0x1940d4** calls `XML_GetCurrentByteIndex` at 0x1940e8
  and `XML_GetCurrentByteCount` at 0x1940f4, then adds them.
- Hence index[i] is the previous tag's end, not the next `<Material>`
  start. This is the concrete reason the preceding line break is removed.
- Callback **0x192928**, callsite **0x192960**, records end of
  `MediaProfile` in the index structure at **+0xea7c**.
  The original file length is a separate field; this is logical XML end.
- Expat PLT targets are 0x819f0 (index), 0x7d3a0 (count).
- ELF strings checked: 0x2d7ea3 `Material`, 0x2d8f77 `Contents`,
  0x2d8faa `MediaProfile`.

### Moving XML, Padding, and Write/Flush

Deletion body **0x18d120**:

- Validates ordered span indices through state virtual +0xa0 ->
  **0x18d604** before starting the operation.
- Reads start/end from index[i]/index[i+1], sums deleted byte lengths,
  and subtracts that sum from subsequent offsets.
- **0x18d1ac -> 0x191d44** sets output's initial destination to the
  first deleted span's start.
- It reads each kept intervening range and final range through logical
  XML end using **0x191210 / 0x191228**.
- State virtual +0xb0 -> **0x18ce40** streams kept ranges to output.
  With mode=1 it calls **0x191dfc**.
- **0x18d300..0x18d310** explicitly passes fill byte **0x20** and
  removed length to **0x192008**.
- **0x192008** appends that byte repeatedly; it flushes at full buffer
  via **0x191d4c**. This is deliberate space padding, not truncation.
- **0x18d350** flushes the final buffered data through **0x191d4c**.
- **0x191d74 -> 0x180f68** seeks to the accumulated output offset.
- **0x191db8 -> 0x180e90** writes the buffered range.
- **0x180ed4 -> PLT 0x7bbf0 -> imported `Fsys_WriteAndFlush`**.
  The mode=0 alternative uses 0x191ea8 -> 0x180e1c -> `Fsys_Write`,
  but the observed DeleteMediaProfileClip path explicitly passes mode=1.
- After successful output, it updates in-memory index counts/end offsets
  and calls **0x1917b8** to remove corresponding index/cache entries.
- Output buffer is allocated by **0x191d00**; parser construction
  **0x18bc30** supplies capacity **0xb000**, larger than this 22,528-byte
  file. Thus this snapshot's ordinary single-span compaction fits in one
  buffered write, followed by the separate root-time write.

No FTruncate, rename, temp-file replacement, or BUP replacement appears
in this traced MEDIAPRO deletion/output path. This is a bounded static
statement, not a claim that every firmware operation lacks such paths.

## Root createdAt Is Updated After Body Output

- At **0x187404**, following successful parser deletion, profile
  virtual +0xa8 -> **0x183adc** runs.
- **0x183af8** calls imported `mpr::time::GetLTM`.
- Depending on profile flag +0xafc75, it formats local-offset or UTC time
  via profile +0x348 -> **0x1860fc**, or +0x350 -> **0x1862ec**.
- **0x183b44** calls parser +0x58 -> **0x18af2c** ->
  implementation +0x58 -> **0x18b800** -> state +0x50 ->
  **0x18d950**.
- **0x18d950** reads the saved root start-tag range, searches actual
  `createdAt="` (ELF string **0x2d81e6**), and scans to its closing quote.
  It requires valid date attribute state and the new text length equal
  to the old value length. It does not regenerate the document root.
- It sets destination to that attribute value offset and invokes state
  +0xc0. The original table entry at **0x2fe090** resolves to
  **0x18db9c**, outside the older inspector's bounded +0xb8 dump.
- **0x18db9c** formats the date, appends it with **0x191dfc**, then
  appends the closing double quote; **0x18d950** finally calls
  **0x191d4c**. The same seek/write-and-flush path is used.
- The apparent root "createdAt" is therefore actively rewritten on this
  successful edit path using current time; it is not an immutable
  original media-formatting date or copied target clip timestamp.

There is also a conditional one-time masterVersion update after the
time update and profile cache adjustment:
**0x187538..0x187598**, flag +0xafc74, profile +0x118 -> **0x18e5e8**,
parser +0x50 -> **0x18aec0** -> **0x18b7ac** -> **0x18dc7c**.
Existing masterVersion is unchanged in0035, so snapshots alone cannot
tell whether this optional write ran with the same value.

## Failure Boundaries and What Success Does Not Prove

- Invalid requested indices return 0x67 through the validators.
  Profile deletion can return 0x6c when the expanded index count exceeds
  the available number. No media filename-number arithmetic substitutes
  for these checks.
- A read/copy/output failure in **0x18d120** changes parser state to 2
  via **0x18bc28**, logs and returns the error. Writes already performed
  are not rolled back. Output seek failure maps to5; write-wrapper
  failure maps to8 in **0x191d4c**.
- **0x180e90** treats a negative `Fsys_WriteAndFlush` result as error;
  nonnegative return is stored as byte count. **0x191d4c** does not
  independently compare this count against requested length before
  advancing its offset. Actual Fsys short-write guarantees are unproven
  here; do not infer them from this wrapper alone.
- Root-time update is called only after body deletion returned0.
  Its return is **not checked at 0x187404**; the outer function retains
  the initial parser-delete status in w26 and returns that at0x1875a0.
  A successful body edit can therefore coexist with root-time failure.
- If GetLTM fails, **0x183b60** itself returns0 without updating time.
- Time rewrite can reject a missing/malformed attribute, incompatible
  old/new lengths, invalid parsed date state, or output errors. It is a
  separate write, not atomic with body compaction.
- On the normal **DeleteMovie** branch, the existing export shows
  sidb::Delete at **0xb0d60**, followed by DeleteMediaProfileClip at
  **0xb0d8c**. It presets saved return w19=0 at0xb0d88 and does not
  consume the MEDIAPRO helper result. This proves API call order only;
  DATABASE flush/durability order belongs to the main-agent study.
- No claim about power-loss recovery, whole-delete atomicity, filesystem
  journal behavior, or the NAND durability of WriteAndFlush follows from
  the function name or these static calls. The Fsys implementation was
  not analyzed in this bounded task.

## Evidence Still Missing / Suggested Unified Exports

There is strong static + exact snapshot evidence for this six-clip
normal path, but no live trace of these six operations. Actual per-delete
timestamps/order, whether the optional masterVersion rewrite executed,
and interrupt/error behavior are still unknown.

For canonical new C+ASM exports, the main agent can use its project once,
with the following exact **ELF** entry points (Ghidra = +0x100000):

`0x183adc`, `0x18d120`, `0x18d950`, `0x18db9c`, `0x18ce40`,
`0x191d4c`, `0x191dfc`, `0x192008`, `0x180e90`,
`0x192834`, `0x192f30`, `0x192928`, `0x1940bc`, `0x1940d4`.

Most already have historical C exports; no new Ghidra project/export is
necessary to trust the exact reconstructed snapshot result. New exports
would preserve the currently terminal-only direct Capstone evidence and
make review easier. No same-project Ghidra access was attempted here.
