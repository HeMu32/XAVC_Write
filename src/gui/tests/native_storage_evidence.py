"""Read synthetic storage-probe TSVs without opening their reported paths."""
from __future__ import annotations

import argparse
import codecs
import json
import re
from pathlib import Path

from identity_evidence import compare_names, observe_placement


CASES = ("same", "cross", "denied", "held_target", "held_stage", "occupied")
ROLES = ("target", "stage", "backup")
MAX_REPORT = 256 * 1024


def need(condition, message):
    if not condition:
        raise ValueError(message)


def number(value, maximum):
    need(re.fullmatch(r"0|[1-9][0-9]{0,9}", value) and int(value) <= maximum,
         "Invalid evidence number")
    return int(value)


def hexdigits(value, count):
    need(len(value) == count and re.fullmatch("[0-9a-f]+", value), "Invalid evidence hexadecimal value")
    return value


def identifier(success, error, serial, identifier_text, *, serial_length, id_length, key):
    state = number(success, 1)
    error = number(error, (1 << 32) - 1)
    serial_number = int(hexdigits(serial, serial_length), 16)
    identifier_text = hexdigits(identifier_text, id_length)
    need(bool(state) != bool(error), "A native identity result needs success or an explicit error")
    raw = {"return": state, "error": error, "serial": serial, "id": identifier_text}
    if error:
        return raw, {"status": "unavailable", "winerror": error}
    return raw, {"status": "ok" if serial_number and int(identifier_text, 16) else "unavailable",
                 "volume_serial": serial_number, key: identifier_text}


def file_sample(fields):
    if fields == ["absent"]:
        return None
    need(len(fields) == 11 and fields[0] == "present", "Invalid file observation")
    _, size, digest, *native = fields
    legacy_raw, legacy = identifier(*native[:4], serial_length=8, id_length=16, key="file_index")
    extended_raw, extended = identifier(*native[4:], serial_length=16, id_length=32, key="file_id")
    undefined = {"status": "unavailable", "device": 0, "inode": 0}
    return {"bytes": number(size, 524288), "sha256": hexdigits(digest, 64),
            "legacy": legacy, "file_id_info": extended, "python_path": undefined,
            "python_handle": undefined, "raw_native": {"legacy": legacy_raw, "file_id_info": extended_raw}}


def parse(text):
    rows = [line.split("\t") for line in text.splitlines()]
    need(rows and rows[0] == ["format", "xavc-synthetic-storage-probe-v2"] and
         rows[-2:] == [["observation_complete", "1"], ["write_authorized", "0"]],
         "Incomplete or unrecognized storage-probe evidence")
    need(len(rows[1]) == 8 and rows[1][0] == "scope", "Missing storage-probe scope")
    _, scope, mode, trial, serial, sector, sectors, flags = rows[1]
    need((scope, mode) in {("host-ntfs", "single-run"), ("guest-exfat", "single-run"),
                           ("guest-exfat", "reopen-only")}, "Unexpected scope or mode")
    nonce = re.search(r"\\XAVC-Probe-([0-9a-f]{32})\Z", trial)
    need(nonce and trial.startswith("\\\\?\\Volume{"), "Invalid recorded fixture path")
    hexdigits(serial, 8)
    read_only = bool(int(hexdigits(flags, 8), 16) & 0x00080000)
    need(mode == "reopen-only" or not read_only, "Unexpected read-only volume during replacement")
    cluster = number(sector, 65536) * number(sectors, 65536)
    need(cluster > 0 and (scope != "guest-exfat" or cluster == 131072), "Unexpected geometry")
    phases = ("reopened",) if mode == "reopen-only" else ("before", "after")
    files, listings, calls = {}, {}, {}
    for row in rows[2:-2]:
        tag, *fields = row
        if tag in ("file", "directory"):
            need(len(fields) >= 3, "Incomplete fixture observation")
            case, phase, role, *payload = fields
            need(phase in phases and (case in CASES or case == "reuse"), "Unexpected case or phase")
            key = (case, phase, role)
            if tag == "file":
                need(key not in files, "Duplicate file observation")
                files[key] = file_sample(payload)
            else:
                need(key not in listings and len(set(payload)) == len(payload), "Duplicate listing observation")
                listings[key] = [] if payload == ["(empty)"] else payload
        elif tag == "replace":
            need(len(fields) == 3 and fields[0] in CASES[:-1] and fields[0] not in calls, "Invalid native call row")
            case, ok, error = fields
            ok, error = number(ok, 1), number(error, (1 << 32) - 1)
            need(bool(ok) != bool(error), "Replacement return and error contradict")
            calls[case] = {"called": True, "return": ok, "error": error}
        elif tag == "replace_skipped":
            need(fields == ["occupied", "backup_exists"] and "occupied" not in calls, "Invalid preflight row")
            calls["occupied"] = {"called": False, "reason": "backup_exists"}
        else:
            raise ValueError("Unknown evidence row")
    expected_files = {(case, phase, role) for case in CASES for phase in phases for role in ROLES}
    expected_files |= {("reuse", phases[-1], role) for role in ("target", "former")}
    if mode == "single-run":
        expected_files.add(("reuse", "before", "target"))
    expected_dirs = {(case, phase, role) for case in CASES for phase in phases
                     for role in (("root", "incoming", "saved") if case in ("cross", "denied") else ("root",))}
    need(files.keys() == expected_files and listings.keys() == expected_dirs and
         calls.keys() == (set(CASES) if mode == "single-run" else set()), "Incomplete or unexpected case set")
    return {"scope": scope, "trial": trial, "nonce": nonce[1], "mode": mode, "serial": serial,
            "cluster_bytes": cluster, "volume_flags": flags, "volume_read_only": read_only,
            "files": files, "listings": listings, "calls": calls}


def assess(report, reopened=None):
    need(report["mode"] == "single-run", "Expected a before/after observation")
    if reopened is not None:
        need(report["scope"] == reopened["scope"] == "guest-exfat" and reopened["mode"] == "reopen-only"
             and all(report[k] == reopened[k] for k in ("nonce", "serial", "cluster_bytes")),
             "Incompatible reopen scope; no identity inference")
    output = {"scope": report["scope"], "cluster_bytes": report["cluster_bytes"], "cases": {},
              "volume_flags": report["volume_flags"], "volume_read_only": report["volume_read_only"],
              "write_authorized": False, "remount_attested": False}
    if reopened is not None:
        output["reopened_volume_flags"] = reopened["volume_flags"]
        output["reopened_volume_read_only"] = reopened["volume_read_only"]
    def placement(data, case, phase):
        return {role: data["files"][case, phase, role] for role in ROLES}

    def listing(data, case, phase):
        return {role: names for (name, when, role), names in data["listings"].items()
                if name == case and when == phase}

    def new_observation(prior, current):
        if prior is None or current is None:
            return {"presence": "unchanged_absent" if prior is current else "changed"}
        return {"presence": "present_in_both", **compare_names(prior, current)}

    for case, outcome in report["calls"].items():
        before, after = (placement(report, case, phase) for phase in ("before", "after"))
        if case != "occupied":
            evidence = observe_placement(before, after)
        else:
            need(all(sample is not None for sample in before.values()), "Missing occupied-backup preflight state")
            evidence = {"unchanged_observations": before == after}
        dirs = {phase: listing(report, case, phase) for phase in ("before", "after")}
        result = {"native_call": outcome, "evidence": evidence, "directories": dirs,
                  "listings_unchanged": dirs["before"] == dirs["after"],
                  "file_observations": {"before": before, "after": after}}
        if reopened is not None:
            again = placement(reopened, case, "reopened")
            dirs["reopened"] = listing(reopened, case, "reopened")
            result["file_observations"]["reopened"] = again
            result["reopened_evidence"] = (observe_placement(before, again) if case != "occupied"
                                           else {"unchanged_observations": before == again})
            result["reopen_relative_to_after"] = {role: new_observation(after[role], again[role]) for role in ROLES}
        output["cases"][case] = result
    first = report["files"]["reuse", "before", "target"]
    reuse = {"before": {"target": first}, "after": {}}
    for role in ("target", "former"):
        later = report["files"]["reuse", "after", role]
        reuse["after"][role] = later
        output.setdefault("name_reuse", {})[role] = compare_names(first, later) if first and later else None
    if reopened is not None:
        reuse["reopened"] = {role: reopened["files"]["reuse", "reopened", role] for role in ("target", "former")}
        output["reopened_name_reuse_relative_to_after"] = {
            role: new_observation(reuse["after"][role], reuse["reopened"][role]) for role in reuse["reopened"]}
    output["name_reuse_observations"] = reuse
    return output


def read_report(path):
    with Path(path).open("rb") as stream:
        data = stream.read(MAX_REPORT + 1)
    need(len(data) <= MAX_REPORT, "Evidence file size exceeded")
    encoding = "utf-16" if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)) else "utf-8-sig"
    return parse(data.decode(encoding))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("report", type=Path)
    cli.add_argument("--reopened", type=Path)
    arguments = cli.parse_args()
    print(json.dumps(assess(read_report(arguments.report),
                           read_report(arguments.reopened) if arguments.reopened else None), indent=2))
