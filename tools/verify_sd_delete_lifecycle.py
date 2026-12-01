"""Bind Ghidra lifecycle exports to complete original ELF symbol bytes.

Creates a fresh local evidence index. Does not open a Ghidra project or card.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re

from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM
from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parents[1]
FIRMWARE = ROOT / "firmware/m4-v602/usr/lib/libmpr.so"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify():
    with FIRMWARE.open("rb") as stream:
        elf = ELFFile(stream)
        text = elf.get_section_by_name(".text")
        base, raw = text["sh_addr"], text.data()
        symbols = elf.get_section_by_name(".dynsym")
        names = {s["st_value"]: s.name for s in symbols.iter_symbols() if s["st_value"]}
        sizes = {s["st_value"]: s["st_size"] for s in symbols.iter_symbols()
                 if s["st_value"] and s["st_size"]}
        plt = elf.get_section_by_name(".plt")["sh_addr"]
        plts = {plt + 32 + index * 16: symbols.get_symbol(row["r_info_sym"]).name
                for index, row in enumerate(
                    elf.get_section_by_name(".rela.plt").iter_relocations())}
        pointers = [{"relocation_elf_vma": hex(row["r_offset"]),
                     "target_symbol": symbols.get_symbol(row["r_info_sym"]).name,
                     "target_elf_vma": hex(symbols.get_symbol(row["r_info_sym"])["st_value"])}
                    for row in elf.get_section_by_name(".rela.dyn").iter_relocations()
                    if row["r_info_type"] in (257, 1025) and
                    symbols.get_symbol(row["r_info_sym"]).name in (
                        "_ZN3mpr4EditEPv", "_ZN3mpr9EditMovieEPv", "_ZN3mpr9SidbFlushEPv")]
        relative_pointers = {row["r_offset"]: row["r_addend"]
                             for row in elf.get_section_by_name(".rela.dyn").iter_relocations()
                             if row["r_info_type"] == 1027}
    md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
    exports = []
    for path in sorted((ROOT / "analysis/deletion-0036/static").glob("*.asm")):
        lines = [line.split(" ", 2) for line in path.read_text("utf-8").splitlines()
                 if re.match(r"^[0-9a-f]{8} [0-9a-f]{8} ", line)]
        entry = int(path.name[:8], 16) - 0x100000
        expected_size = sizes[entry]
        exported = b"".join(bytes.fromhex(row[1]) for row in lines)
        contiguous = [int(row[0], 16) - 0x100000 for row in lines] == list(
            range(entry, entry + len(exported), 4))
        original = raw[entry - base:entry - base + expected_size]
        calls = []
        instructions = list(md.disasm(original, entry))
        for index, ins in enumerate(instructions):
            if ins.mnemonic == "bl" and ins.op_str.startswith("#0x"):
                target = int(ins.op_str[1:], 16)
                calls.append({
                    "call_elf_vma": hex(ins.address), "target_elf_vma": hex(target),
                    "symbol": plts.get(target, names.get(target)),
                    "preceding_instruction_window": [
                        {"elf_vma": hex(row.address), "bytes": row.bytes.hex(),
                         "asm": f"{row.mnemonic} {row.op_str}"}
                        for row in instructions[max(0, index - 8):index + 1]]})
        cpath = path.with_suffix(".c")
        exports.append({
            "assembly": str(path.relative_to(ROOT)), "assembly_sha256": sha(path),
            "decompile": str(cpath.relative_to(ROOT)), "decompile_sha256": sha(cpath),
            "elf_vma": hex(entry), "symbol": names[entry], "symbol_size": expected_size,
            "exported_instruction_bytes": len(exported), "contiguous": contiguous,
            "complete_symbol_bytes_equal_original_elf": contiguous and exported == original,
            "original_function_bytes_sha256": hashlib.sha256(original).hexdigest(),
            "resolved_direct_calls": calls})
    lookup = {int(row["elf_vma"], 16): row for row in exports}
    expected_calls = {
        0xad3c4: "_ZN4sidb10GetRootSetEjPjNS_13ROOT_SET_TYPEEbbbPNS_3setE",
        0xad3f8: "_ZN4sidb6SelectEjjPNS_10recordInfoEb",
        0xad400: "_ZN4sidb33ConvDefStructLocalTime2SiDBUInt64ERKN9DefStruct9LocalTimeE",
        0xad410: "_ZN4sidb14SetHeaderParamImEEijNS_9HEADER_IDET_",
    }
    edit_calls = {int(row["call_elf_vma"], 16): row for row in lookup[0xacd98]["resolved_direct_calls"]}
    guards = [{"elf_vma": hex(i.address), "bytes": i.bytes.hex(),
               "asm": f"{i.mnemonic} {i.op_str}"}
              for i in md.disasm(raw[0xad234-base:0xad254-base], 0xad234)]
    replay_path = ROOT / "analysis/0036-original-delete-postlude.json"
    replay = json.loads(replay_path.read_text("utf-8"))
    checks = {
        "fixed_firmware_hash": sha(FIRMWARE) == replay["firmware_sha256"],
        "all_15_exports_complete_and_byte_exact": len(exports) == 15 and all(
            row["complete_symbol_bytes_equal_original_elf"] for row in exports),
        "all_four_postlude_calls_match_original_plt_symbols": all(
            edit_calls[address]["symbol"] == name for address, name in expected_calls.items()),
        "worker_pointers_resolve_to_edit_movie_and_flush": {
            row["target_symbol"] for row in pointers} ==
            {"_ZN3mpr4EditEPv", "_ZN3mpr9EditMovieEPv", "_ZN3mpr9SidbFlushEPv"},
        "native_postlude_replay_all_checks_pass": replay["passed"] and all(replay["checks"].values()),
        "native_reconstruction_has_zero_remaining_differences":
            replay["remaining_database_differences"] == [] and
            replay["observed_after_sha256"] == replay["reconstructed_after_sha256"],
    }
    log = ROOT / "analysis/deletion-0036-ghidra.log"
    text_log = log.read_text("utf-8")
    checks["headless_reported_15_exports_without_errors"] = (
        "SD_LIFECYCLE_EXPORT_COUNT 15" in text_log and "ERROR" not in text_log and
        "Processing read-only project file" in text_log)
    mpro_dir = ROOT / "analysis/deletion-0036/mediapro-static"
    mpro_exports = []
    for path in sorted(mpro_dir.glob("*.asm")):
        lines = [line.split(" ", 2) for line in path.read_text("utf-8").splitlines()
                 if re.match(r"^[0-9a-f]{8} [0-9a-f]{8} ", line)]
        addresses = [int(row[0], 16) - 0x100000 for row in lines]
        entry = int(path.name[:8], 16) - 0x100000
        exact = bool(lines) and all(
            bytes.fromhex(row[1]) == raw[address - base:address - base + 4]
            for address, row in zip(addresses, lines))
        mpro_exports.append({
            "assembly": str(path.relative_to(ROOT)), "assembly_sha256": sha(path),
            "decompile": str(path.with_suffix(".c").relative_to(ROOT)),
            "decompile_sha256": sha(path.with_suffix(".c")),
            "elf_vma": hex(entry), "exported_bytes": len(lines) * 4,
            "all_exported_instruction_bytes_equal_elf": exact,
            "contiguous_recovered_body": addresses == list(range(entry, entry + len(lines)*4, 4)),
            "elf_symbol_size_if_available": sizes.get(entry),
            "complete_symbol_proven": entry in sizes and len(lines)*4 == sizes[entry] and exact,
            "scope": "Recovered Ghidra body; no full-symbol claim when ELF symbol size is unavailable"})
    expected_slots = [
        (0x2fd900, 0x68, 0x18e55c), (0x2fd900, 0xb0, 0x1875c0),
        (0x2fd900, 0xa8, 0x183adc),
        (0x2fdda8, 0x48, 0x18ae50), (0x2fde68, 0x48, 0x18b758),
        (0x2fdfd0, 0x40, 0x18d120),
        (0x2fdda8, 0x58, 0x18af2c), (0x2fde68, 0x58, 0x18b800),
        (0x2fdfd0, 0x50, 0x18d950), (0x2fdfd0, 0xb0, 0x18ce40),
        (0x2fdfd0, 0xc0, 0x18db9c),
    ]
    slots = [{"address_point": hex(table), "slot": hex(slot),
              "entry_elf_vma": hex(table + slot), "expected_target": hex(target),
              "actual_target": hex(relative_pointers.get(table + slot, 0)),
              "matches": relative_pointers.get(table + slot) == target}
             for table, slot, target in expected_slots]
    windows = []
    for first, last in ((0x1873dc, 0x18740c), (0x18d300, 0x18d314),
                        (0x191d64, 0x191dc4), (0x180ebc, 0x180ee0),
                        (0x1940e0, 0x194100)):
        windows.append({"start": hex(first), "instructions": [
            {"elf_vma": hex(i.address), "bytes": i.bytes.hex(),
             "asm": f"{i.mnemonic} {i.op_str}",
             "direct_call_symbol": plts.get(int(i.op_str[1:], 16))
                if i.mnemonic == "bl" and i.op_str.startswith("#0x") else None}
            for i in md.disasm(raw[first-base:last-base], first)]})
    reconstruction_path = ROOT / "analysis/0036-mediapro-reconstruction.json"
    reconstruction = json.loads(reconstruction_path.read_text("utf-8"))
    mpro_log = ROOT / "analysis/deletion-0036-mediapro-ghidra.log"
    mpro_log_text = mpro_log.read_text("utf-8")
    checks.update({
        "all_14_mediapro_recovered_bodies_byte_exact": len(mpro_exports) == 14 and all(
            r["all_exported_instruction_bytes_equal_elf"] and r["contiguous_recovered_body"]
            for r in mpro_exports),
        "all_11_mediapro_virtual_targets_match_relocations": all(r["matches"] for r in slots),
        "mediapro_snapshot_reconstruction_byte_exact":
            reconstruction["passed"] and reconstruction["mismatch_bytes"] == 0,
        "headless_reported_14_mediapro_exports_without_errors":
            "SD_MEDIAPRO_EXPORT_COUNT 14" in mpro_log_text and "ERROR" not in mpro_log_text and
            "Discarding changes to the following read-only file" in mpro_log_text,
    })
    return {
        "firmware": str(FIRMWARE.relative_to(ROOT)), "firmware_sha256": sha(FIRMWARE),
        "card_access": False, "card_writes": False, "project_saved": False,
        "headless_log": str(log.relative_to(ROOT)), "headless_log_sha256": sha(log),
        "native_replay": str(replay_path.relative_to(ROOT)), "native_replay_sha256": sha(replay_path),
        "edit_postlude_guard_instructions": guards,
        "edit_postlude_key_call_sites": [edit_calls[a] for a in expected_calls],
        "relocated_worker_function_pointers": pointers,
        "mediapro_exports": mpro_exports, "mediapro_virtual_targets": slots,
        "mediapro_original_instruction_windows": windows,
        "mediapro_reconstruction": str(reconstruction_path.relative_to(ROOT)),
        "mediapro_reconstruction_sha256": sha(reconstruction_path),
        "mediapro_headless_log": str(mpro_log.relative_to(ROOT)),
        "mediapro_headless_log_sha256": sha(mpro_log),
        "exports": exports, "checks": checks, "passed": all(checks.values()),
        "scope": "Exact static instruction/call/pointer evidence plus separately bounded original replay; no full camera runtime trace"}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output", required=True)
    args = ap.parse_args()
    output = Path(args.output).resolve()
    if not output.is_relative_to(ROOT / "analysis") or output.exists():
        raise ValueError("Use fresh local analysis output")
    report = verify()
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(report, stream, indent=2)
    print(json.dumps({"checks": report["checks"], "passed": report["passed"]}, indent=2))
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
