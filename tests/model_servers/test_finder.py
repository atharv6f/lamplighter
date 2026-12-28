"""Tests of what is found on the usual ports, and of what is passed over."""

import asyncio
import copy
from pathlib import Path
from typing import cast

import httpx
import pytest

from lamplighter.adapters.model_servers import Listener, LocalServers
from lamplighter.ports import Effort, EffortRange, FoundModel, FoundServer
from tests.made_up_servers import (
    LLAMA_CPP,
    LLAMA_PROPS,
    LM_STUDIO,
    OLD_LLAMA_CPP,
    OLLAMA,
    PROGRAMS,
    STUDIO,
    TAGS,
    MadeUpMac,
)

ON_OFF: tuple[Effort, ...] = ("none", "high")


def look(mac: MadeUpMac) -> dict[str, FoundServer]:
    """Give what is found on the made-up Mac, by address."""

    async def looked() -> tuple[FoundServer, ...]:
        servers = mac.servers()
        try:
            return await servers.look()
        finally:
            await servers.aclose()

    return {server.address: server for server in asyncio.run(looked())}


def test_ollama_tells_what_each_model_can_do_and_where_it_runs() -> None:
    assert look(MadeUpMac())[OLLAMA] == FoundServer(
        "ollama",
        OLLAMA,
        "ready",
        (
            FoundModel("tiny:latest", "Tiny", 305043, 8192, True, True, True),
            FoundModel("talker:4b", "Talker 4B", 2000, 4096, False, True, False),
            FoundModel("far:cloud", "Far Cloud", None, 262144, True, False, False),
        ),
    )


@pytest.mark.parametrize("field", ["remote_host", "remote_model"])
def test_either_sign_of_a_cloud_model_is_enough(field: str) -> None:
    mac = MadeUpMac()
    mac.pages[f"{OLLAMA}/api/tags"] = {"models": [{"name": "far", field: "made-up"}]}
    (model,) = look(mac)[OLLAMA].models
    assert not model.on_this_mac


@pytest.mark.parametrize(
    ("said", "found"),
    [
        (
            {"values": ["high", "low", "medium"], "default": "medium"},
            EffortRange(("low", "medium", "high"), "medium"),
        ),
        ({"values": [False, True], "default": True}, EffortRange(ON_OFF, "high")),
        # It thinks only when told to, and nothing says how hard that is.
        ({"values": [False, True], "default": False}, EffortRange()),
        ({"values": "high"}, EffortRange()),
        (None, EffortRange()),
    ],
)
def test_ollama_is_asked_how_hard_each_model_here_can_think(
    said: object, found: EffortRange
) -> None:
    mac = MadeUpMac()
    mac.pages[f"{OLLAMA}/api/show"] = {"thinking": said}
    models = look(mac)[OLLAMA].models
    here = [model for model in models if model.on_this_mac]
    assert [model.thinking for model in here] == [found, found]
    # The one that runs elsewhere is not asked about.
    assert mac.asked.count(f"POST {OLLAMA}/api/show") == len(here)


@pytest.mark.parametrize(
    "page",
    [
        404,
        500,
        b"not json",
        "http://made-up.example/",
        httpx.ReadError("made-up: the line was cut"),
        # Longer than the whole look at an app may take.
        60.0,
    ],
)
def test_an_ollama_that_cannot_say_still_has_its_models(page: object) -> None:
    mac = MadeUpMac()
    mac.pages[f"{OLLAMA}/api/show"] = page
    found = look(mac)[OLLAMA]
    assert (found.state, len(found.models)) == ("ready", 3)
    assert all(model.thinking == EffortRange() for model in found.models)


def test_lm_studio_says_how_hard_a_model_can_think() -> None:
    mac = MadeUpMac()
    studio = copy.deepcopy(STUDIO)
    can = cast(dict[str, object], studio["models"][0]["capabilities"])
    can["reasoning"] = {"allowed_options": ["off", "low", "high"], "default": "low"}
    mac.pages[f"{LM_STUDIO}/api/v1/models"] = studio
    here, there = look(mac)[LM_STUDIO].models
    assert here.thinking == EffortRange(("none", "low", "high"), "low")
    assert there.thinking == EffortRange()


def test_llama_cpp_says_the_levels_and_not_the_usual_one() -> None:
    mac = MadeUpMac()
    caps = {"supports_tools": True, "reasoning_effort_levels": ["low", "high"]}
    mac.pages[f"{LLAMA_CPP}/props"] = {**LLAMA_PROPS, "chat_template_caps": caps}
    (model,) = look(mac)[LLAMA_CPP].models
    assert model.thinking == EffortRange(("low", "high"), None)


def test_an_old_ollama_says_nothing_of_what_a_model_can_do() -> None:
    mac = MadeUpMac()
    mac.pages[f"{OLLAMA}/api/tags"] = {"models": [{"name": "old:1b", "size": 7}]}
    assert look(mac)[OLLAMA].models == (
        FoundModel("old:1b", "Old 1B", 7, None, None, True),
    )


def test_a_linked_lm_studio_model_is_not_on_this_mac() -> None:
    assert look(MadeUpMac())[LM_STUDIO].models == (
        FoundModel("maker/here-8b", "Here 8B", 5000, 131072, True, True, True),
        FoundModel("maker/there-70b", "There 70B", 9000, 131072, True, False, False),
    )


def test_lm_studio_with_no_window_is_found_by_its_folder() -> None:
    mac = MadeUpMac()
    mac.programs[1234] = Listener("/Users/made-up/.lmstudio/bin/llmster", False)
    assert look(mac)[LM_STUDIO].state == "ready"


@pytest.mark.parametrize("linked", [None, {}])
def test_an_lm_studio_model_nothing_vouches_for_is_not_on_this_mac(
    linked: dict[str, bool] | None,
) -> None:
    models = look(MadeUpMac(linked=linked))[LM_STUDIO].models
    assert [model.on_this_mac for model in models] == [False, False]


def test_llama_cpp_gives_the_window_it_runs_with() -> None:
    assert look(MadeUpMac())[LLAMA_CPP].models == (
        FoundModel("folder/tiny.gguf", "Tiny", 297216, 4096, True, True, True),
    )


@pytest.mark.parametrize(
    ("called", "file", "shown"),
    [
        # One started with `--alias local` answers to that word only.
        (
            "local",
            "/made/up/Qwen4-35B-A3B-UD-Q4_K_M-00001-of-00002.gguf",
            "Qwen4 35B A3B",
        ),
        ("folder/Tiny-1B-Q8_0.gguf", None, "Tiny 1B"),
        ("maker/Tiny2.5-7B", None, "Tiny2.5 7B"),
    ],
)
def test_llama_cpp_shows_a_model_by_its_file_and_asks_for_it_by_its_own_word(
    called: str, file: str | None, shown: str
) -> None:
    mac = MadeUpMac()
    mac.pages[f"{LLAMA_CPP}/v1/models"] = {"data": [{"id": called}]}
    mac.pages[f"{LLAMA_CPP}/props"] = {} if file is None else {"model_path": file}
    (model,) = look(mac)[LLAMA_CPP].models
    assert (model.name, model.label) == (called, shown)


@pytest.mark.parametrize("calls_out", [True, None])
def test_llama_cpp_that_may_send_its_work_away_is_not_on_this_mac(
    calls_out: bool | None,
) -> None:
    mac = MadeUpMac()
    mac.programs[9931] = Listener(PROGRAMS[9931].program, calls_out)
    (model,) = look(mac)[LLAMA_CPP].models
    assert not model.on_this_mac


def test_llama_cpp_on_a_folder_of_models_leaves_window_and_tools_open() -> None:
    mac = MadeUpMac()
    mac.pages[f"{LLAMA_CPP}/v1/models"] = {"data": [{"id": "a"}, {"id": "b"}]}
    mac.pages[f"{LLAMA_CPP}/props"] = {
        "role": "router",
        "default_generation_settings": {"n_ctx": 0},
        "modalities": {"vision": False},
    }
    assert look(mac)[LLAMA_CPP].models == (
        FoundModel("a", "A", None, None, None, True),
        FoundModel("b", "B", None, None, None, True),
    )


def test_llama_cpp_is_found_on_its_old_port_too() -> None:
    mac = MadeUpMac(programs={8080: PROGRAMS[9931]})
    mac.pages[f"{OLD_LLAMA_CPP}/v1/models"] = mac.pages[f"{LLAMA_CPP}/v1/models"]
    mac.pages[f"{OLD_LLAMA_CPP}/props"] = mac.pages[f"{LLAMA_CPP}/props"]
    assert [server.kind for server in look(mac).values()] == ["llama_cpp"]


@pytest.mark.parametrize(
    "program",
    [
        "/usr/bin/ssh",
        "/opt/homebrew/bin/ollama-proxy",
        "/Users/made-up/lamplighter-models/llama.cpp/llama-server",
    ],
)
def test_any_other_program_on_a_port_is_passed_over_and_not_asked(program: str) -> None:
    others = {port: Listener(program, False) for port in (11434, 1234, 9931, 8080)}
    mac = MadeUpMac(programs=others)
    assert look(mac) == {}
    assert mac.asked == []


def test_looking_only_reads() -> None:
    mac = MadeUpMac()
    look(mac)
    # Ollama takes the name of a model it is asked about as a POST.
    asked = [each for each in mac.asked if each != f"POST {OLLAMA}/api/show"]
    assert asked and all(each.startswith("GET http://127.") for each in asked)


@pytest.mark.parametrize(
    ("page", "state"),
    [
        (401, "needs_token"),
        (403, "needs_token"),
        (503, "loading"),
        (404, "unreadable"),
        (b"not json", "unreadable"),
        ({"models": "none"}, "unreadable"),
        ({"models": [{"size": 3}]}, "unreadable"),
    ],
)
def test_a_server_that_does_not_give_its_models(page: object, state: str) -> None:
    mac = MadeUpMac()
    mac.pages[f"{OLLAMA}/api/tags"] = page
    server = look(mac)[OLLAMA]
    assert (server.state, server.models) == (state, ())


def test_a_server_that_sends_the_caller_elsewhere_is_not_followed() -> None:
    mac = MadeUpMac()
    elsewhere = "http://models.example/api/tags"
    mac.pages[f"{OLLAMA}/api/tags"] = elsewhere
    mac.pages[elsewhere] = TAGS
    assert look(mac)[OLLAMA].state == "unreadable"
    assert f"GET {elsewhere}" not in mac.asked


def test_a_server_that_never_answers_is_given_up(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("lamplighter.adapters.model_servers.finder._ANSWER_S", 0.01)

    async def hang(request: httpx.Request) -> httpx.Response:
        await asyncio.Event().wait()
        raise AssertionError(request)

    servers = LocalServers(
        Path("/made-up"),
        {},
        lambda port, _: PROGRAMS.get(port),
        lambda _: None,
        httpx.MockTransport(hang),
    )
    found = asyncio.run(servers.look())
    assert [server.state for server in found] == ["unreadable"] * 3


def test_an_app_that_is_installed_and_shut_is_closed(tmp_path: Path) -> None:
    mac = MadeUpMac(programs={9931: PROGRAMS[9931]})
    mac.installed = {"ollama": tmp_path, "lm_studio": tmp_path / "not there"}
    found = look(mac)
    assert list(found) == [LLAMA_CPP, OLLAMA]
    assert found[OLLAMA] == FoundServer("ollama", OLLAMA, "closed", ())


def test_an_open_app_is_not_closed_too(tmp_path: Path) -> None:
    mac = MadeUpMac(installed={"ollama": tmp_path})
    assert look(mac)[OLLAMA].state == "ready"
