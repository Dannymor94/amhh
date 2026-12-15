"""Pure retention planner; no filesystem, network or deletion operations.

Caller must supply a locked, fully verified local inventory and fresh,
independently authenticated vault inventory for this exact deployment.
A plan is NOT proof of remote recoverability or authorization to delete.
"""
from dataclasses import dataclass
from datetime import datetime
import re

CAP = 14
MAX_BYTES = 256 * 1024 * 1024
NAME = re.compile(r"amhh-prod-(\d{8}T\d{6}Z)-([a-f0-9]{16})\.dump")
SHA = re.compile(r"[a-f0-9]{64}")


@dataclass(frozen=True)
class Archive:
    name: str
    sha256: str
    size: int


def _index(rows):
    out = {}
    for row in rows:
        if not isinstance(row, Archive):
            raise ValueError("invalid inventory row")
        match = NAME.fullmatch(row.name)
        if (not match or not SHA.fullmatch(row.sha256)
                or match[2] != row.sha256[:16]
                or type(row.size) is not int or not 0 < row.size <= MAX_BYTES
                or row.name in out):
            raise ValueError("invalid or duplicate archive identity")
        datetime.strptime(match[1], "%Y%m%dT%H%M%SZ")
        out[row.name] = row
    return out


def plan_rotation(local, verified_vault, *, pinned=(), keep=7, minimum_verified=3):
    """Return oldest-first candidates; caller rechecks under the same lock.

    Never pass claimed uploads or stale receipts as verified_vault. Keep the
    newest local copies, every pin, and every copy without exact vault match.
    No rotation if the newest minimum_verified local archives lack a match.
    """
    if (type(keep) is not int or type(minimum_verified) is not int
            or not 3 <= minimum_verified <= keep < CAP):
        raise ValueError("invalid retention limits")
    loc, vault = _index(local), _index(verified_vault)
    pins = set(pinned)
    if not pins <= loc.keys():
        raise ValueError("unknown pinned archive")
    ordered = sorted(loc, reverse=True)
    verified = {name for name in loc if vault.get(name) == loc[name]}
    if len(ordered) < minimum_verified or not set(ordered[:minimum_verified]) <= verified:
        return {"candidates": (), "remaining": len(loc), "room_after_plan": len(loc) < CAP,
                "status": "insufficient_verified_recent_copies"}
    candidates = tuple(name for name in reversed(ordered[keep:])
                       if name in verified and name not in pins)
    remaining = len(loc) - len(candidates)
    return {"candidates": candidates, "remaining": remaining,
            "room_after_plan": remaining < CAP,
            "status": "planned" if remaining < CAP else "capacity_blocked"}
