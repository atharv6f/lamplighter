"""The wall around a command on macOS: Apple's sandbox, with a fixed profile."""

from lamplighter.adapters.seatbelt.coding_wall import CodingWall
from lamplighter.adapters.seatbelt.executor import SeatbeltExecutor

__all__ = ["CodingWall", "SeatbeltExecutor"]
