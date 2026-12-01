"""Execute original mpr::Edit date postlude against saved database buffers.

Runs ELF 0xad3a0..0xad414, original GetRootSet scanning and sorted insertion,
date getter/comparator, Select, time packer and SetHeaderParam. Heap/set storage,
locks and flush notification are modeled, not camera filesystem or worker queues.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct

from unicorn import arm64_const as regs

from analyze_sd_repair import changed_ranges, verify_saved_metadata
from emulate_sidb_delete import DeleteEngine
from emulate_sidb_readers import ARGUMENTS, DATABASE, EXPECTED, RETURN, SCRATCH, STACK
from observe_sd_delete import decoded_stamp
from sd_catalog_evidence import header_time
from sd_delete_model import delete_movie
from sony_db import inventory

ROOT = Path(__file__).resolve().parents[1]
HEAP, HEAP_SIZE = 0x51000000, 0x200000
POST_START, POST_END = 0xad3a0, 0xad414
SET = {
    "clear": "_ZN4sidb3set5clearEv",
    "size": "_ZNK4sidb3set4sizeEv",
    "at": "_ZNK4sidb3set2atEj",
    "push": "_ZN4sidb3set9push_backEj",
    "insert": "_ZN4sidb3set6insertEjj",
    "destroy": "_ZN4sidb3setD1Ev",
}


class PostludeEngine(DeleteEngine):
    def __init__(self, firmware):
        super().__init__(firmware)
        self.uc.mem_map(HEAP, HEAP_SIZE)
        self.ranges.append((0xacd98, 0xadb78))
        self.sets, self.heap_cursor, self.key_calls = {}, HEAP, []

    def writable(self, address, size):
        return (super().writable(address, size) or
                HEAP <= address <= address + size <= HEAP + HEAP_SIZE)

    def allocate(self, size):
        size = max(16, (size + 15) & ~15)
        if self.heap_cursor + size > HEAP + HEAP_SIZE:
            raise RuntimeError("Bounded modeled heap exhausted")
        address = self.heap_cursor
        self.heap_cursor += size
        return address

    def on_code(self, uc, address, size, user_data):
        if address == 0x2896c0:
            return self.finish("sidb_debug_logging_0x2896c0")
        name = self.plt.get(address)
        if name:
            a, b, c, d = [uc.reg_read(reg) for reg in ARGUMENTS[:4]]
            if "GetRootSetEjPj" in name or name == "_ZN4sidb6SelectEjjPNS_10recordInfoEb" or (
                    name == "_ZN4sidb14SetHeaderParamImEEijNS_9HEADER_IDET_"):
                self.key_calls.append({"symbol": name, "call_elf_vma":
                    hex(uc.reg_read(regs.UC_ARM64_REG_X30) - 4),
                    "arguments": [hex(v) for v in (a, b, c, d)]})
            if name in {"_Znwm", "_Znam"}:
                return self.finish(name, self.allocate(a))
            if name in {"_ZdlPv", "_ZdlPvm", "_ZdaPv"} or name.startswith("pthread_mutex"):
                return self.finish(name)
            if name in {"_ZN4sidb7refererD1Ev", "_ZN4sidb7refererD2Ev"}:
                return self.finish(name)
            if name == "_ZN4sidb12EqualToMultiINS_19ContentTypeInternalEE12SetConditionEPS1_j":
                values = bytes(uc.mem_read(b, c * 4))
                destination = self.allocate(len(values))
                self.write_output(destination, values)
                self.write_output(a, struct.pack("<3Q", destination, destination + len(values),
                                                destination + len(values)))
                return self.finish(name)
            if name in SET.values():
                if name == SET["clear"]:
                    self.sets[a] = []
                    return self.finish(name)
                values = self.sets.setdefault(a, [])
                if name == SET["size"]:
                    return self.finish(name, len(values))
                if name == SET["at"]:
                    if b >= len(values):
                        raise RuntimeError("Original set index outside modeled container")
                    return self.finish(name, values[b])
                if name == SET["push"]:
                    values.append(b & 0xffffffff)
                elif name == SET["insert"]:
                    if b > len(values):
                        raise RuntimeError("Original insertion position outside container")
                    values.insert(b, c & 0xffffffff)
                elif name == SET["destroy"]:
                    return self.finish(name)
                return self.finish(name)
        return super().on_code(uc, address, size, user_data)

    def postlude(self, data):
        self.load(data)
        self.uc.context_restore(self.initial)
        self.uc.mem_write(STACK, bytes(0x10000))
        self.uc.mem_write(SCRATCH, bytes(0x2000))
        self.boundaries, self.tail, self.writes, self.visited = [], [], [], set()
        self.reader_pending, self.reader_returns = [], []
        self.sets, self.key_calls, self.heap_cursor = {}, [], HEAP
        self.uc.mem_write(self.definitions["_ZN4sidb5gp_dbE"], struct.pack("<Q", DATABASE) + bytes(32))
        self.uc.mem_write(self.definitions["_ZN4sidb10g_dbStatusE"], struct.pack("<I", 3) + bytes(16))
        self.uc.mem_write(self.definitions["_ZN4sidb30g_GetRootSetCancelRequestCountE"], bytes(20))
        onmem_size = struct.unpack_from("<I", data, 0x44)[0] * 4
        onmem = self.allocate(onmem_size)
        self.uc.mem_write(onmem, bytes(onmem_size))
        self.uc.mem_write(self.definitions["_ZN4sidb8gp_onmemE"], struct.pack("<Q", onmem) + bytes(32))
        mapping = bytearray(0x200)
        mapping[0] = ord("A")
        for slot in range(4):
            struct.pack_into("<I", mapping, slot * 0x80 + 0x7c, 1 if slot == 0 else 0xffffffff)
        self.uc.mem_write(self.definitions["_ZN4sidb10g_msidconvE"], bytes(mapping))
        frame, record, container = STACK + 0x8000, STACK + 0xa000, self.allocate(32)
        self.sets[container] = []
        self.uc.mem_write(SCRATCH + 0x1000, struct.pack("<5I", 1, 0xffff, 0xffff, 0xffff, 0xffff))
        self.uc.mem_write(frame + 0xb8, struct.pack("<Q", SCRATCH + 0x1000))
        self.uc.mem_write(frame + 0x100, struct.pack("<I", 1))
        self.uc.reg_write(regs.UC_ARM64_REG_X29, frame)
        self.uc.reg_write(regs.UC_ARM64_REG_X19, record)
        self.uc.reg_write(regs.UC_ARM64_REG_X20, container)
        self.uc.emu_start(POST_START, POST_END, count=12000000)
        if self.uc.reg_read(regs.UC_ARM64_REG_PC) != POST_END:
            raise RuntimeError("Original Edit postlude did not reach stop boundary")
        updated = bytes(self.uc.mem_read(DATABASE, len(data)))
        original = all(bytes(self.uc.mem_read(address, len(code))) == code
                       for address, code in self.code_sections)
        if not original:
            raise RuntimeError("Original executable bytes changed")
        by_index = {r["index"]: r for r in inventory(data)}
        ordered = [{"unique_id": hex(uid), "record": uid & 0x1ffff,
                    "content_type": by_index[uid & 0x1ffff]["content_type"],
                    "number": by_index[uid & 0x1ffff]["clip_number"]}
                   for uid in self.sets[container]]
        return updated, {
            "entry_elf_vma": hex(POST_START), "stop_elf_vma": hex(POST_END),
            "ordered_remaining_content": ordered, "selected_last": ordered[-1] if ordered else None,
            "header_before": header_time(data, 0x8010),
            "header_after": header_time(updated, 0x8010),
            "original_key_calls": self.key_calls,
            "original_nested_reader_returns": self.reader_returns,
            "original_executable_sections_unchanged": original,
            "executed_original_entrypoints": [
                {"elf_vma": hex(value), "symbol": name}
                for value, name in sorted(self.original_symbols.items()) if value in self.visited],
            "modeled_boundaries": sorted({row["symbol"] for row in self.boundaries
                                         if row["kind"] != "original_internal_plt"}),
            "guest_database_changed_ranges": changed_ranges(data, updated),
            "modeled_set_storage_not_modeled_selection_or_comparator": True,
            "runtime_onmem_flags_initialized_zero": True,
            "header_8010_was_not_copied_from_observed_after_database": True,
        }


def investigate(before, after, firmware):
    integrity = [verify_saved_metadata(path) for path in (before, after)]
    if not all(row["passed"] for row in integrity):
        raise ValueError("Saved snapshot integrity failed")
    old, observed = [(path / "PRIVATE/DATABASE/DATABASE.BIN").read_bytes()
                     for path in (before, after)]
    old_movies, new_movies = [{r["clip_number"]: r for r in inventory(data)
                               if r.get("content_type") == 2} for data in (old, observed)]
    removed = sorted(old_movies.keys() - new_movies.keys())
    stamp = decoded_stamp(observed, 0x8018)
    engine = PostludeEngine(firmware)
    working, steps = old, []
    for number in removed:
        expected, _ = delete_movie(working, old_movies[number]["index"], stamp)
        working, native = engine.delete(working, old_movies[number]["index"], stamp)
        if native["return_u32"] or working != expected:
            raise ValueError("Original deletion failed or disagrees with host model")
        working, post = engine.postlude(working)
        steps.append({"clip": f"C{number:04d}", "original_delete": native,
                      "postlude": post, "database_sha256": hashlib.sha256(working).hexdigest()})
    # Repeat the same original postlude with no movie deleted. This controls
    # whether the header recalculation requires the removed clip to be latest.
    no_delete, no_delete_details = engine.postlude(old)
    after_again, after_details = engine.postlude(observed)
    checks = {
        "entire_database_matches_observed_without_copying_header":
            working == observed,
        "all_original_deletes_return_zero": all(s["original_delete"]["return_u32"] == 0 for s in steps),
        "all_original_code_bytes_unchanged": all(
            s["original_delete"]["original_executable_sections_unchanged"] and
            s["postlude"]["original_executable_sections_unchanged"] for s in steps),
        "all_postludes_select_C6353_record53":
            all(s["postlude"]["selected_last"]["record"] == 53 for s in steps),
        "postlude_without_deletion_also_recomputes_same_header":
            no_delete[0x8010:0x8018] == observed[0x8010:0x8018],
        "postlude_on_observed_after_is_byte_idempotent": after_again == observed,
    }
    return {
        "firmware_sha256": EXPECTED, "before": str(before), "after": str(after),
        "snapshot_integrity": integrity, "card_access": False, "card_writes": False,
        "scope": "Original ordinary-delete date postlude plus original sidb deletion. Not full mpr worker/queue/filesystem/flush execution or a physical trace.",
        "supplied_final_deletion_clock": stamp.isoformat(),
        "actual_order_not_known_replay_order": [f"C{n:04d}" for n in removed],
        "runtime_onmem_flags_not_recovered_from_camera": True,
        "steps": steps, "postlude_without_deletion": no_delete_details,
        "idempotent_postlude_on_observed_after": after_details,
        "observed_after_sha256": hashlib.sha256(observed).hexdigest(),
        "reconstructed_after_sha256": hashlib.sha256(working).hexdigest(),
        "remaining_database_differences": changed_ranges(working, observed),
        "checks": checks, "passed": all(checks.values()),
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--before", required=True)
    ap.add_argument("--after", required=True)
    ap.add_argument("--firmware", default="firmware/m4-v602/usr/lib/libmpr.so")
    ap.add_argument("--output", required=True)
    args = ap.parse_args()
    before, after, firmware, output = [Path(value).resolve() for value in
                                      (args.before, args.after, args.firmware, args.output)]
    if (any(not p.is_relative_to(ROOT / "backup") for p in (before, after)) or
            not firmware.is_relative_to(ROOT / "firmware") or
            not output.is_relative_to(ROOT / "analysis") or output.exists()):
        raise ValueError("Saved workspace snapshots and fresh local output only")
    report = investigate(before, after, firmware)
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(report, stream, indent=2)
    print(json.dumps({"passed": report["passed"], "checks": report["checks"],
                      "reconstructed_after_sha256": report["reconstructed_after_sha256"]}, indent=2))
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
