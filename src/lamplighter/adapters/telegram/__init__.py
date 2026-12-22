"""Telegram as a channel: your private chat with the bot, and pairing you with it."""

from lamplighter.adapters.telegram.api import BotInfo, has_token_form
from lamplighter.adapters.telegram.channel import TelegramChannel
from lamplighter.adapters.telegram.images import KeepImage
from lamplighter.adapters.telegram.pairing import Account, NoCode, PairingBot
from lamplighter.adapters.telegram.updates import conversation_of

__all__ = [
    "Account",
    "BotInfo",
    "KeepImage",
    "NoCode",
    "PairingBot",
    "TelegramChannel",
    "conversation_of",
    "has_token_form",
]
