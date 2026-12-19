"""The model client for Anthropic's Messages API."""

from lamplighter.adapters.anthropic.blocks import ADAPTER
from lamplighter.adapters.anthropic.client import AnthropicModel

__all__ = ["ADAPTER", "AnthropicModel"]
