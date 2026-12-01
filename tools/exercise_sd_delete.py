"""Exercise file and catalog deletion ONLY on a newly created workspace copy.

Usage: python tools/exercise_sd_delete.py --plan PLAN_DIR --assets-from PACKAGE
    --output output/NEW_SANDBOX.
The sandbox contains snapshot metadata and selected media, NOT all card media.
Original snapshot, media package and physical card are never modified.
"""
import argparse
import hashlib
import json
from pathlib import Path

from compare_sd_snapshots import read_manifest
from deploy_sd_clip import durable_copy_new, durable_write


ROOT = Path(__file__).resolve().parents[1]
CATALOGS = ("PRIVATE/DATABASE/DATABASE.BIN", "PRIVATE/M4ROOT/MEDIAPRO.XML")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def inventory(root):
    return {path.relative_to(root).as_posix(): digest(path)
            for path in root.rglob("*") if path.is_file()}


def exercise(plan_dir, assets_from, output):
    plan_dir, assets_from, output = (Path(path).resolve()
                                     for path in (plan_dir, assets_from, output))
    if (not plan_dir.is_relative_to(ROOT / "output") or
            not assets_from.is_relative_to(ROOT / "output") or
            not output.is_relative_to(ROOT / "output") or output.exists()):
        raise ValueError("Only existing workspace plans/assets and a fresh local sandbox are allowed")
    plan_path = plan_dir / "delete-plan.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    if (plan.get("phase") != "OFFLINE_PREPARED_NOT_APPLIED" or
            plan.get("passed") is not True or not all(plan["checks"].values())):
        raise ValueError("Expected verified offline plan, not permission to touch a card")
    snapshot = Path(plan["snapshot"]).resolve()
    if not snapshot.is_relative_to(ROOT / "backup"):
        raise ValueError("Snapshot must be a saved workspace source")
    target_names = [asset["path"] for asset in plan["file_removal_candidates"]]
    if len(target_names) != len(set(target_names)):
        raise ValueError("Duplicate removal target")
    # Validate every path and input before creating the sandbox.
    sources = {}
    for asset in plan["file_removal_candidates"]:
        name = asset["path"]
        if not (output / "card" / name).resolve().is_relative_to(output / "card"):
            raise ValueError("Target escapes sandbox")
        source = (assets_from / Path(name).name).resolve()
        if not source.is_relative_to(assets_from) or source.stat().st_size != asset["bytes"]:
            raise ValueError("Supplied media differs in size or leaves its package")
        sources[name] = {"path": str(source), "sha256": digest(source)}
    for relative, key, staged in (
            (CATALOGS[0], "database", "DATABASE.BIN"),
            (CATALOGS[1], "mediapro", "MEDIAPRO.XML")):
        if (digest(snapshot / relative) != plan["hashes"][key + "_before"] or
                digest(plan_dir / staged) != plan["hashes"][key + "_after"]):
            raise ValueError("Snapshot or staged catalogs changed")
    output.mkdir(parents=True)
    card = output / "card"
    for name, row in read_manifest(snapshot, "_metadata_manifest.csv").items():
        destination = (card / name).resolve()
        source = (snapshot / name).resolve()
        if (not destination.is_relative_to(card) or
                not source.is_relative_to(snapshot) or digest(source) != row["sha256"]):
            raise ValueError("Unsafe or changed saved metadata")
        destination.parent.mkdir(parents=True, exist_ok=True)
        durable_copy_new(source, destination)
    for name, source in sources.items():
        destination = card / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.is_file():
            if digest(destination) != source["sha256"]:
                raise ValueError("Supplied sidecar differs from snapshot")
        else:
            durable_copy_new(Path(source["path"]), destination)
    before = inventory(card)
    log = {"local_sandbox_only": True, "card_access": False, "real_card_writes": False,
           "snapshot": str(snapshot), "plan_sha256": digest(plan_path),
           "source_assets": sources, "operations": [],
           "scope": "Metadata plus selected-media copy, not a complete card mirror or camera test"}
    audit_path = output / "sandbox-audit.json"

    def save():
        audit_path.write_text(json.dumps(log, indent=2), encoding="utf-8", newline="\n")

    save()
    try:
        for name in target_names:
            destination = (card / name).resolve()
            if not destination.is_relative_to(card) or digest(destination) != sources[name]["sha256"]:
                raise ValueError("Sandbox target changed or escaped")
            destination.unlink()
            log["operations"].append({"operation": "unlink_private_sandbox_file", "path": name})
            save()
        for relative, staged in zip(CATALOGS, ("DATABASE.BIN", "MEDIAPRO.XML")):
            durable_write(card / relative, (plan_dir / staged).read_bytes())
            log["operations"].append({"operation": "write_private_sandbox_catalog", "path": relative})
            save()
        after = inventory(card)
        changed = sorted(name for name in before.keys() & after.keys() if before[name] != after[name])
        log["checks"] = {
            "only_declared_files_removed": before.keys() - after.keys() == set(target_names),
            "no_files_added": not after.keys() - before.keys(),
            "only_two_catalogs_changed": set(changed) == set(CATALOGS),
            "all_original_package_assets_unchanged":
                all(digest(Path(row["path"])) == row["sha256"] for row in sources.values())}
        log["passed"] = all(log["checks"].values())
        log["removed_files"] = sorted(before.keys() - after.keys())
        log["changed_files"] = changed
        save()
    except Exception as error:
        log["passed"], log["error"] = False, str(error)
        save()
        raise
    if not log["passed"]:
        raise ValueError("Local sandbox exercise failed")
    return log


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--assets-from", required=True)
    ap.add_argument("--output", required=True)
    args = ap.parse_args()
    log = exercise(args.plan, args.assets_from, args.output)
    print(json.dumps({"passed": log["passed"], "removed_local_copy_files": log["removed_files"],
                      "changed_local_copy_files": log["changed_files"],
                      "real_card_writes": False}, indent=2))


if __name__ == "__main__":
    main()
