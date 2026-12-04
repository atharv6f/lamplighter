"""The trace store Phoenix, on this Mac: its sink and its health check."""

from lamplighter.adapters.phoenix.health import PhoenixHealth
from lamplighter.adapters.phoenix.sink import PhoenixSink

__all__ = ["PhoenixHealth", "PhoenixSink"]
