"""Run original sidb Delete against an offline database buffer.

Locks, clock supply and dirty-queue notifications are modeled. Original record
selection, bitmap/counter updates, array decrement/reclamation and checksums run.
Does not mount, flush, delete files, invoke camera UI or access a card.
"""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import struct

from elftools.elf.elffile import ELFFile
from unicorn import arm64_const as regs

from emulate_sidb_converter import RecordConverter
from emulate_sidb_readers import ARGUMENTS, DATABASE, EXPECTED, RETURN, SCRATCH, STACK
from sd_delete_model import delete_movie
from sony_db import inventory


class DeleteEngine(RecordConverter):
    def __init__(self, firmware):
        self.runtime_ranges, self.code_sections = [], []
        super().__init__(firmware)
        with Path(firmware).open("rb") as stream:
            elf = ELFFile(stream)
            symbols = elf.get_section_by_name(".dynsym")
            self.ranges.extend((symbol["st_value"], symbol["st_value"] + symbol["st_size"])
                               for symbol in symbols.iter_symbols()
                               if symbol.name.startswith("_ZN3mpr8msidconv") and symbol["st_size"])
            for segment in elf.iter_segments():
                if segment["p_type"] == "PT_LOAD" and segment["p_flags"] & 2:
                    self.runtime_ranges.append((segment["p_vaddr"],
                                                segment["p_vaddr"] + segment["p_memsz"]))
            for section in elf.iter_sections():
                if section["sh_flags"] & 4 and section["sh_type"] != "SHT_NOBITS":
                    self.code_sections.append((section["sh_addr"], section.data()))
            for relocation in elf.get_section_by_name(".rela.dyn").iter_relocations():
                if relocation["r_info_type"] in (257, 1025):
                    symbol = symbols.get_symbol(relocation["r_info_sym"])
                    if symbol["st_value"]:
                        self.uc.mem_write(relocation["r_offset"],
                                          struct.pack("<Q", symbol["st_value"] + relocation["r_addend"]))
        self.ranges.extend([(0x9ad68, 0x9adcc), (0xaa87c, 0xaa8fc)])

    def writable(self, address, size):
        return (RecordConverter.writable(address, size) or
                DATABASE <= address <= address + size <= DATABASE + len(self.data) or
                any(first <= address <= address + size <= last
                    for first, last in self.runtime_ranges))

    def on_write(self, uc, access, address, size, value, user_data):
        if not self.writable(address, size):
            raise RuntimeError(f"Guest write outside local data: {address:#x}")

    def finish(self, name, value=0):
        self.boundaries.append({"kind": "modeled_runtime_only", "symbol": name})
        self.uc.reg_write(regs.UC_ARM64_REG_X0, value)
        self.uc.reg_write(regs.UC_ARM64_REG_PC, self.uc.reg_read(regs.UC_ARM64_REG_X30))

    def on_code(self, uc, address, size, user_data):
        name = self.plt.get(address)
        if name:
            if (name == "osal_thread_id" or
                    ("mpr6thread" in name and ("Lock" in name)) or
                    "SetFlushArea" in name):
                return self.finish(name)
            if "GetLTM" in name:
                destination = uc.reg_read(ARGUMENTS[0])
                stamp = self.stamp
                value = struct.pack("<hh5BxH4x", int(stamp.utcoffset().total_seconds() // 60),
                                    stamp.year, stamp.month, stamp.day, stamp.hour,
                                    stamp.minute, stamp.second, stamp.microsecond // 1000)
                self.write_output(destination, value)
                return self.finish(name)
        return super().on_code(uc, address, size, user_data)

    def delete(self, data, index, stamp, *, protected=False, status=3):
        self.load(data)
        self.stamp = stamp
        self.uc.context_restore(self.initial)
        self.boundaries, self.tail, self.writes = [], [], []
        self.uc.mem_write(STACK, bytes(0x10000))
        self.uc.mem_write(SCRATCH, bytes(0x2000))
        self.uc.mem_write(self.definitions["_ZN4sidb5gp_dbE"], struct.pack("<Q", DATABASE) + bytes(32))
        self.uc.mem_write(self.definitions["_ZN4sidb10g_dbStatusE"], struct.pack("<I", status) + bytes(16))
        self.uc.mem_write(self.definitions["_ZN4sidb12gb_protectedE"], bytes([protected]) + bytes(4))
        self.uc.mem_write(self.definitions["_ZN4sidb15g_usedRecordNumE"],
                          struct.pack("<I", len(inventory(data))) + bytes(16))
        self.uc.mem_write(self.definitions["_ZN4sidb30g_GetRootSetCancelRequestCountE"], bytes(20))
        mapping = bytearray(0x200)
        mapping[0] = ord("A")
        for slot in range(4):
            struct.pack_into("<I", mapping, slot * 0x80 + 0x7c, 1 if slot == 0 else 0xffffffff)
        self.uc.mem_write(self.definitions["_ZN4sidb10g_msidconvE"], bytes(mapping))
        uid = (ord("A") << 24) | index
        for reg, value in zip(ARGUMENTS, (0xffffffff, uid, 0, 0)):
            self.uc.reg_write(reg, value)
        self.uc.emu_start(0x291834, RETURN, count=3000000)
        if self.uc.reg_read(regs.UC_ARM64_REG_PC) != RETURN:
            raise RuntimeError("Delete instruction budget exceeded")
        result = self.uc.reg_read(regs.UC_ARM64_REG_X0) & 0xffffffff
        original = all(bytes(self.uc.mem_read(address, len(code))) == code
                       for address, code in self.code_sections)
        if not original:
            raise RuntimeError("Original executable bytes were changed")
        return bytes(self.uc.mem_read(DATABASE, len(data))), {
            "return_u32": result, "original_executable_sections_unchanged": original,
            "modeled_boundaries": self.boundaries,
            "original_record_mutation_and_checksum_instructions_executed": True,
        }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--snapshot", required=True)
    ap.add_argument("--output", required=True)
    ap.add_argument("--firmware", default="firmware/m4-v602/usr/lib/libmpr.so")
    args = ap.parse_args()
    snapshot, output = Path(args.snapshot).resolve(), Path(args.output).resolve()
    root = Path(__file__).resolve().parents[1]
    if not snapshot.is_relative_to(root / "backup") or not output.is_relative_to(root / "analysis"):
        raise ValueError("Saved local snapshot and local analysis output only")
    data = (snapshot / "PRIVATE/DATABASE/DATABASE.BIN").read_bytes()
    engine = DeleteEngine(args.firmware)
    stamp = datetime(2026, 11, 14, 2, 0, 0, tzinfo=timezone(timedelta(hours=8)))
    cases = []
    rows = {r["clip_number"]: r for r in inventory(data) if r.get("content_type") == 2}
    for clip in (7, 10, 6519, 6520, 6521, 6522, 6523, 6524):
        row = rows[clip]
        expected, details = delete_movie(data, row["index"], stamp)
        actual, result = engine.delete(data, row["index"], stamp)
        cases.append({"clip": f"C{clip:04d}", **details, **result,
                      "host_model_entire_database_equals_original_delete": actual == expected,
                      "result_sha256": hashlib.sha256(actual).hexdigest()})
    working = data
    sequence = []
    for clip in (6524, 6520, 6521, 10):
        row = rows[clip]
        expected, details = delete_movie(working, row["index"], stamp)
        actual, result = engine.delete(working, row["index"], stamp)
        sequence.append({"clip": f"C{clip:04d}", **details, **result,
                         "host_model_entire_database_equals_original_delete": actual == expected})
        working = actual
    controls = []
    target = rows[10]["index"]
    once, _ = engine.delete(data, target, stamp)
    for name, source, options, expected_status in (
            ("already_deleted", once, {}, 0x403),
            ("write_protected_runtime", data, {"protected": True}, 0x408),
            ("not_loaded_runtime", data, {"status": 0}, 0x409)):
        actual, result = engine.delete(source, target, stamp, **options)
        controls.append({"case": name, **result, "expected_status": expected_status,
                         "entire_database_unchanged": actual == source})
    report = {"firmware_sha256": EXPECTED, "snapshot": str(snapshot),
              "database_sha256": hashlib.sha256(data).hexdigest(),
              "entry_elf_vma": "0x291834", "card_access": False, "card_writes": False,
              "clock": stamp.isoformat(), "cases": cases, "shared_array_sequence": sequence,
              "negative_controls": controls,
              "passed": all(r["return_u32"] == 0 and
                            r["host_model_entire_database_equals_original_delete"]
                            for r in cases + sequence) and
                        all(r["return_u32"] == r["expected_status"] and
                            r["entire_database_unchanged"] for r in controls),
              "scope": "Original persisted database mutation only; runtime locks/clock/dirty queues modeled, no filesystem removal or physical camera validation"}
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(report, stream, indent=2)
    print(json.dumps({"passed": report["passed"], "cases": [
        (r["clip"], r["return_u32"], r["host_model_entire_database_equals_original_delete"])
        for r in cases + sequence]}, indent=2))
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
