"""Join 0034 offline deletion evidence without changing its source artifacts."""
import argparse
import hashlib
import json
from pathlib import Path
import re

from elftools.elf.elffile import ELFFile
from inventory_deliverables import write_report


ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def summarize():
    direct = "analysis/0034-original-delete-v2.json"
    enumeration = "analysis/0034-clip-inventory-v2.json"
    sandbox = "output/delete-0034-sandbox-C0010/sandbox-audit.json"
    plans = []
    bound = {name: digest(ROOT / name) for name in (direct, enumeration, sandbox)}
    for directory in ("delete-0034-C0010-v2", "delete-0034-C6352-proxy", "delete-0034-C6522"):
        name = f"output/{directory}/delete-plan.json"
        row = load(name)
        bound[name] = digest(ROOT / name)
        plans.append({
            "plan": name, "clip": row["clip"], "phase": row["phase"],
            "checks": row["checks"], "passed": row["passed"],
            "resource_candidates": [asset["path"] for asset in row["file_removal_candidates"]],
            "remaining_original_conversions": len(row["remaining_original_conversions"]),
            "remaining_original_profile_materials": len(row["remaining_original_profile"]["materials"]),
            "catalog_hashes": row["hashes"], "real_card_writes": row["card_writes"]})
    firmware = ROOT / "firmware/m4-v602/usr/lib/libmpr.so"
    assembly_checks = []
    with firmware.open("rb") as stream:
        elf = ELFFile(stream)
        segments = [(segment["p_vaddr"], segment.data()) for segment in elf.iter_segments()
                    if segment["p_type"] == "PT_LOAD"]
        symbols = {symbol["st_value"]: symbol for symbol in
                   elf.get_section_by_name(".dynsym").iter_symbols() if symbol["st_value"]}
        for path in sorted((ROOT / "analysis/deletion-0034/static").glob("*.asm")):
            instructions = re.findall(r"^([0-9a-f]{8}) ([0-9a-f]{8}) ", path.read_text(), re.M)
            all_match = bool(instructions)
            for address, data in instructions:
                vma = int(address, 16) - 0x100000
                start, raw = next((start, raw) for start, raw in segments
                                  if start <= vma < start + len(raw))
                offset = vma - start
                all_match &= bytes.fromhex(data) == raw[offset:offset + 4]
            entry = int(path.name[:8], 16) - 0x100000
            core = entry in (0x291834, 0x291718, 0x28b7ec, 0xb0b4c)
            assembly_checks.append({
                "path": path.relative_to(ROOT).as_posix(), "elf_vma": hex(entry),
                "instruction_count": len(instructions), "all_instruction_bytes_match_firmware": all_match,
                "critical_core": core,
                "complete_core_symbol_size_matches": (
                    len(instructions) * 4 == symbols[entry]["st_size"]) if core else None})
    exports = {}
    for path in sorted((ROOT / "analysis/deletion-0034/static").iterdir()):
        if path.is_file():
            exports[path.relative_to(ROOT).as_posix()] = digest(path)
    original, listing, local = (load(name) for name in (direct, enumeration, sandbox))
    log = "analysis/0034-regression.log"
    text = (ROOT / log).read_text(encoding="utf-8")
    match = re.search(r"Ran (\d+) tests in ([\d.]+)s\s+OK\s*$", text)
    checks = {
        "original_delete_and_controls_pass": original["passed"],
        "three_post_delete_plans_pass": len(plans) == 3 and all(row["passed"] for row in plans),
        "local_resource_and_catalog_exercise_pass": local["passed"] and all(local["checks"].values()),
        "all_24_assembly_exports_match_original_firmware":
            len(assembly_checks) == 24 and all(row["all_instruction_bytes_match_firmware"]
                                             for row in assembly_checks),
        "all_four_critical_symbols_exported_completely":
            sum(row["critical_core"] for row in assembly_checks) == 4 and
            all(row["complete_core_symbol_size_matches"] for row in assembly_checks if row["critical_core"]),
        "full_regression_completed": match is not None,
        "no_real_card_writes": not any(row["real_card_writes"] for row in plans) and
                              not local["real_card_writes"],
    }
    bound[log] = digest(ROOT / log)
    return {
        "research": "0034", "preceding_requested_commit": "fd22a67",
        "offline_snapshot": "backup/snap_20261114T013129",
        "fresh_card_snapshot_available": False, "card_drive_F_unavailable_at_start": True,
        "card_access": False, "real_card_writes": False, "real_card_files_deleted": [],
        "firmware_sha256": digest(firmware), "checks": checks, "passed": all(checks.values()),
        "enumerated_candidates": listing["clip_count"],
        "rebuild_risk_candidates": [row["clip"] for row in listing["clips"]
                                    if row["repair_rebuild_risks"]],
        "original_delete_positive_cases": len(original["cases"]),
        "original_delete_shared_array_sequence": len(original["shared_array_sequence"]),
        "original_delete_negative_controls": len(original["negative_controls"]),
        "offline_plans": plans, "local_sandbox_exercise": local,
        "static_assembly_checks": assembly_checks, "static_export_hashes": exports,
        "regression": {"tests": int(match[1]) if match else None,
                       "seconds": float(match[2]) if match else None, "passed": match is not None},
        "bound_reports_sha256": bound,
        "limits": [
            "No complete firmware DeleteMovie queue/Fsys execution or real-camera deletion test",
            "No live deletion apply entrypoint, no production interruption recovery",
            "Enumeration diagnostics are not complete hardware admission predictions",
            "Automatic orphan/duplicate/corrupt/grouped-take deletion remains unimplemented",
            "Local sandbox is a partial copy, not a full-card media mirror"],
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output", required=True)
    args = ap.parse_args()
    report = summarize()
    write_report(ROOT, Path(args.output), report)
    print(json.dumps({"passed": report["passed"], "checks": report["checks"],
                      "regression": report["regression"]}, indent=2))
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
