"""Minimal Manager.io SQLite/protobuf reader — stdlib only.

Manager desktop stores each business as a SQLite file with an `Objects`
table (Key, ContentType, Content) where Content is a protobuf-encoded blob
using Manager's own field numbering (undocumented; reverse-engineered).
This module gives read-only access for reconciliation and for discovering
fields the REST API doesn't expose or echo back (see SKILL.md "Hard-won
Manager facts", 2026-08-01, re: Balance Sheet section GUIDs).

Do not write to this file directly — always mutate via the REST API
(lib_manager_api.py). This module is for reading/discovery only.
"""
from __future__ import annotations

import uuid
from pathlib import Path


def resolve_manager_db(business_name: str | None = None) -> Path:
    """Find the live Manager .manager business file.

    Defaults to the newest .manager file under the standard macOS
    Businesses folder if there's exactly one obvious candidate; pass
    business_name to disambiguate.
    """
    base = Path.home() / "Documents" / "Manager.io" / "Businesses"
    candidates = sorted(base.glob("*.manager"))
    if business_name:
        for c in candidates:
            if c.stem == business_name:
                return c
        raise FileNotFoundError(f"no business named {business_name!r} in {base}")
    if not candidates:
        raise FileNotFoundError(f"no .manager files found in {base}")
    if len(candidates) == 1:
        return candidates[0]
    # Prefer the most recently modified when multiple businesses exist.
    return max(candidates, key=lambda p: p.stat().st_mtime)


def read_varint(data: bytes, pos: int) -> tuple[int, int]:
    result = 0
    shift = 0
    while True:
        b = data[pos]
        pos += 1
        result |= (b & 0x7F) << shift
        if not (b & 0x80):
            break
        shift += 7
    return result, pos


def fields(data: bytes):
    """Yield (field_number, wire_type, value) for top-level protobuf fields.

    wire_type 0 (varint): value is an int.
    wire_type 1 (fixed64): value is the raw 8 bytes.
    wire_type 2 (length-delimited): value is the raw bytes.
    wire_type 5 (fixed32): value is the raw 4 bytes.
    """
    pos = 0
    n = len(data)
    while pos < n:
        tag, pos = read_varint(data, pos)
        field_no = tag >> 3
        wire = tag & 0x7
        if wire == 0:
            value, pos = read_varint(data, pos)
        elif wire == 1:
            value = data[pos : pos + 8]
            pos += 8
        elif wire == 2:
            length, pos = read_varint(data, pos)
            value = data[pos : pos + length]
            pos += length
        elif wire == 5:
            value = data[pos : pos + 4]
            pos += 4
        else:
            raise ValueError(f"unsupported wire type {wire} at pos {pos}")
        yield field_no, wire, value


def guid_msg(value: bytes) -> str | None:
    """Decode a Manager GUID-reference sub-message (two fixed64 fields)."""
    raw = b"".join(v for _, w, v in fields(value) if w == 1)
    if len(raw) != 16:
        return None
    return str(uuid.UUID(bytes_le=raw))
