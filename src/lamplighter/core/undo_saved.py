"""Turns an undo's plan into the bytes it is saved as, and reads it back.

The plan is saved once, at your yes, and every pass after reads that very
plan. A plan worked out again after a kill would see the paths the first
pass put back, and call them changed.
"""

import hashlib

from lamplighter.core.undo_plan import UndoPlan
from lamplighter.ports import from_stored, read_saved_json, saved_json

PLAN_TYPE = "application/vnd.lamplighter.undo-plan+json"


def plan_bytes(plan: UndoPlan) -> bytes:
    """Give the bytes the plan is saved as: one text for one plan."""
    return saved_json(plan).encode("utf-8")


def plan_hash(plan: UndoPlan) -> str:
    """Give the hash your yes is bound to, the hash of the plan's saved bytes."""
    return hashlib.sha256(plan_bytes(plan)).hexdigest()


def saved_plan(data: bytes) -> UndoPlan:
    """Read a saved plan back. Raises ValueError for bytes that are not one."""
    return from_stored(UndoPlan, read_saved_json(data.decode("utf-8")))
