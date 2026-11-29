"""Telegram as a channel: your private chat with the bot, and pairing you with it."""

from lamplighter.adapters.telegram.api import BotInfo, has_token_form
from lamplighter.adapters.telegram.channel import TelegramChannel
from lamplighter.adapters.telegram.pairing import Account, NoCode, PairingBot

__all__ = [
    "Account",
    "BotInfo",
    "NoCode",
    "PairingBot",
    "TelegramChannel",
    "has_token_form",
]
