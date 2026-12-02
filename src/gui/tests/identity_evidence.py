"""Compare Windows probe evidence without opening a volume or authorizing a write."""
from __future__ import annotations

import re


CHANNELS = ("python_path", "python_handle", "legacy", "file_id_info")
ROLES = ("target", "stage", "backup")
PLACEMENTS = {
    "unchanged": ("target", "stage", None),
    "old_moved_aside": (None, "stage", "target"),
    "incoming_installed": ("stage", None, "target"),
}


def _nonnegative(value):
    return type(value) is int and value >= 0


def _decode_identity(channel, value):
    if not isinstance(value, dict) or value.get("status") not in ("ok", "unavailable"):
        raise ValueError(f"Missing or invalid identity observation: {channel}")
    available = value["status"] == "ok"
    python = channel.startswith("python")
    if value.keys() == {"status", "winerror"} and not available and not python:
        error = value["winerror"]
        if not _nonnegative(error) or not 0 < error < 1 << 32:
            raise ValueError(f"Invalid identity API error: {channel}")
        return None, error
    if python:
        scope_key, id_key, digits = "device", "inode", None
    else:
        scope_key = "volume_serial"
        id_key, digits = ("file_index", 16) if channel == "legacy" else ("file_id", 32)
    if value.keys() != {"status", scope_key, id_key}:
        raise ValueError(f"Unexpected identity fields: {channel}")
    scope, identifier = value[scope_key], value[id_key]
    if python:
        numeric = identifier if _nonnegative(identifier) else None
    else:
        numeric = (int(identifier, 16) if isinstance(identifier, str) and len(identifier) == digits
                   and re.fullmatch(r"[0-9a-f]+", identifier) else None)
    if not _nonnegative(scope) or numeric is None or available != bool(scope and numeric):
        raise ValueError(f"Invalid {value['status']} identity: {channel}")
    return ((scope, identifier) if available else None), None


def _decode(sample):
    if not isinstance(sample, dict):
        raise ValueError("Expected a complete file observation")
    length, digest = sample.get("bytes"), sample.get("sha256")
    if (type(length) is not int or length < 0 or not isinstance(digest, str)
            or not re.fullmatch(r"[0-9a-f]{64}", digest)):
        raise ValueError("Invalid observed byte fingerprint")
    ids, errors = {}, {}
    for channel in CHANNELS:
        ids[channel], error = _decode_identity(channel, sample.get(channel))
        if error is not None:
            errors[channel] = error
    return (length, digest), ids, errors


def _relation(left, right):
    if left is None or right is None:
        return "unavailable"
    if left[0] != right[0]:
        return "different_scope"
    return "match" if left[1] == right[1] else "different"


def _legacy_family(ids):
    legacy = ids["legacy"]
    legacy = None if legacy is None else (legacy[0], int(legacy[1], 16))
    values = (ids["python_path"], ids["python_handle"], legacy)
    known = {value for value in values if value is not None}
    if len(known) > 1:
        return "disagrees"
    return "incomplete" if None in values else "agrees"


def _compare(left, right):
    left_bytes, left_ids, left_errors = left
    right_bytes, right_ids, right_errors = right
    return {
        "same_bytes": left_bytes == right_bytes,
        "identities": {channel: _relation(left_ids[channel], right_ids[channel]) for channel in CHANNELS},
        "api_errors": {"left": left_errors, "right": right_errors},
        "python_agreement": [_relation(ids["python_path"], ids["python_handle"])
                             for ids in (left_ids, right_ids)],
        "legacy_family": [_legacy_family(ids) for ids in (left_ids, right_ids)],
    }


def compare_names(left, right):
    """Report relationships only, including across observations of a reused name."""
    return _compare(_decode(left), _decode(right))


def observe_placement(before, after):
    """Report replacement-shaped layouts by bytes, then evaluate each ID view separately."""
    if not all(isinstance(sample, dict) and sample.keys() == set(ROLES) for sample in (before, after)):
        raise ValueError("Each phase must explicitly observe all three names")
    old, new = ({role: None if value is None else _decode(value) for role, value in phase.items()}
                for phase in (before, after))
    if old["target"] is None or old["stage"] is None or old["backup"] is not None:
        raise ValueError("Expected initial target and stage with the backup absent")
    actual_bytes = tuple(new[role][0] if new[role] is not None else None for role in ROLES)
    pre = _compare(old["target"], old["stage"])
    for label, origin in PLACEMENTS.items():
        expected_bytes = tuple(old[role][0] if role is not None else None for role in origin)
        if actual_bytes == expected_bytes:
            pairs = {role: _compare(old[source], new[role])
                     for role, source in zip(ROLES, origin) if source is not None}
            results = {}
            for channel, baseline in pre["identities"].items():
                relations = {pair["identities"][channel] for pair in pairs.values()}
                if baseline == "match":
                    results[channel] = "source_collision"
                elif "different_scope" in relations or baseline == "different_scope":
                    results[channel] = "different_scope"
                elif "different" in relations:
                    results[channel] = "contradicts"
                elif baseline == "different" and relations == {"match"}:
                    results[channel] = "consistent"
                else:
                    results[channel] = "unavailable"
            return {"payload_layout": label, "preflight": pre, "role_pairs": pairs, "by_channel": results}
    matrix = {role: {source: _compare(old[source], new[role]) for source in ("target", "stage")}
              for role in ROLES if new[role] is not None}
    return {"payload_layout": "unknown", "preflight": pre, "role_pairs": {}, "by_channel": {},
            "unmatched_comparisons": matrix}
