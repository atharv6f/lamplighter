"""A made-up Mac with Ollama, LM Studio and llama.cpp on their usual ports.

The answers have the shape that Ollama 0.40.23 and llama.cpp b13209 gave for
a tiny model of made-up weights, and that LM Studio's own pages document.
"""

import asyncio
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from lamplighter.adapters.model_servers import Listener, LocalServers
from lamplighter.ports import ServerKind

OLLAMA = "http://127.0.0.1:11434"
LM_STUDIO = "http://127.0.0.1:1234"
LLAMA_CPP = "http://127.0.0.1:9931"
OLD_LLAMA_CPP = "http://127.0.0.1:8080"

PROGRAMS = {
    11434: Listener("/Applications/Ollama.app/Contents/Resources/ollama", False),
    1234: Listener("/Applications/LM Studio.app/Contents/MacOS/LM Studio", False),
    9931: Listener("/opt/homebrew/bin/llama-server", False),
}

TAGS = {
    "models": [
        {
            "name": "tiny:latest",
            "size": 305043,
            "details": {"context_length": 8192},
            "capabilities": ["completion", "tools", "vision"],
        },
        {
            "name": "talker:4b",
            "size": 2000,
            "details": {"context_length": 4096},
            "capabilities": ["completion"],
        },
        {
            "name": "far:cloud",
            "remote_model": "far",
            "remote_host": "https://ollama.com:443",
            "size": 400,
            "details": {"context_length": 262144},
            "capabilities": ["completion", "tools"],
        },
        {"name": "finder", "size": 90, "capabilities": ["embedding"]},
    ]
}
STUDIO = {
    "models": [
        {
            "type": "llm",
            "key": "maker/here-8b",
            "display_name": "Here 8B",
            "size_bytes": 5000,
            "max_context_length": 131072,
            "capabilities": {"vision": True, "trained_for_tool_use": True},
        },
        {
            "type": "llm",
            "key": "maker/there-70b",
            "display_name": "There 70B",
            "size_bytes": 9000,
            "max_context_length": 131072,
            "capabilities": {"vision": False, "trained_for_tool_use": True},
        },
        {"type": "embedding", "key": "maker/finder", "display_name": "Finder"},
    ]
}
LLAMA_LIST = {
    "object": "list",
    "data": [
        {
            "id": "folder/tiny.gguf",
            "owned_by": "llamacpp",
            "meta": {"n_ctx_train": 8192, "size": 297216},
        }
    ],
}
LLAMA_PROPS = {
    "default_generation_settings": {"n_ctx": 4096},
    "chat_template_caps": {"supports_tools": True, "supports_tool_calls": True},
    "modalities": {"vision": True, "audio": False},
}
PAGES = {
    f"{OLLAMA}/api/tags": TAGS,
    f"{LM_STUDIO}/api/v1/models": STUDIO,
    f"{LLAMA_CPP}/v1/models": LLAMA_LIST,
    f"{LLAMA_CPP}/props": LLAMA_PROPS,
}


@dataclass
class MadeUpMac:
    """What runs on each port, what each page answers, and what is installed."""

    programs: dict[int, Listener] = field(default_factory=lambda: dict(PROGRAMS))
    pages: dict[str, object] = field(default_factory=lambda: dict(PAGES))
    installed: dict[ServerKind, Path] = field(
        default_factory=lambda: dict[ServerKind, Path]()
    )
    linked: Mapping[str, bool] | None = field(
        default_factory=lambda: {"maker/here-8b": False, "maker/there-70b": True}
    )
    asked: list[str] = field(default_factory=lambda: list[str]())

    def servers(self) -> LocalServers:
        """Give the adapter that looks at this Mac."""
        return LocalServers(
            Path("/Users/made-up/lamplighter-models"),
            self.installed,
            lambda port, _: self.programs.get(port),
            lambda _: self.linked,
            httpx.MockTransport(self._answer),
        )

    async def _answer(self, request: httpx.Request) -> httpx.Response:
        # A whole number is a status with no words, and text is another
        # address that the caller is sent to. A number with a point is how many
        # seconds pass with no answer, and an error is raised.
        self.asked.append(f"{request.method} {request.url}")
        page = self.pages.get(str(request.url), 404)
        if isinstance(page, int):
            return httpx.Response(page)
        if isinstance(page, float):
            await asyncio.sleep(page)
        if isinstance(page, Exception):
            raise page
        if isinstance(page, str):
            return httpx.Response(302, headers={"location": page})
        if isinstance(page, bytes):
            return httpx.Response(200, content=page)
        return httpx.Response(200, content=json.dumps(page).encode())
