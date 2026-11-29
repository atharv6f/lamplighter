"""The wall around a command on macOS: Apple's sandbox, with a fixed profile."""

from lamplighter.adapters.seatbelt.executor import SeatbeltExecutor
from lamplighter.adapters.seatbelt.server_wall import server_wall

__all__ = ["SeatbeltExecutor", "server_wall"]
