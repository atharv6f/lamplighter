"""The browser's tools keep their rules over a made-up Playwright and made-up pages."""

import asyncio
import dataclasses
from collections.abc import Callable
from typing import Any

import pytest

from lamplighter.adapters.browser.provider import (
    KEEPS_OPENING,
    LOST_AT_OPEN,
    NEVER_HELD,
    NO_PAGE,
    STATE_LOST,
    BrowserTools,
)
from lamplighter.adapters.browser.result_text import SIGN_IN_VALUE
from lamplighter.adapters.browser.settings import BrowserSettings, Site
from lamplighter.adapters.mcp_wire import SessionFailure
from lamplighter.ports import Failure, JsonObject, Plan, ToolResult
from tests.fake_clock import FakeClock
from tests.fake_playwright import FakeBrowsers, FakePage, FakePlaywright
from tests.test_browser_run_lines import SETTINGS

SHOP = "http://shop.fixture.invalid/"
SPECS = "http://shop.fixture.invalid/specs.html"
SHOP_YAML = """- heading "Made-up lamps" [level=1] [ref=e2]
- list [ref=e3]:
  - listitem [ref=e4]:
    - text: Desk lamp
    - button "Buy" [ref=e5]
  - listitem [ref=e6]:
    - text: Floor lamp
    - button "Buy" [ref=e7]
- link "Specs" [ref=e8] [cursor=pointer]:
  - /url: /specs.html
- textbox "Note" [ref=e13]<value e13>
- button "Send" [ref=e14]
- link "Script" [ref=e16]:
  - /url: javascript:void(0)
- link "Here" [ref=e17]:
  - /url: "#top"
- button "Again" [ref=e18]
- button "Again" [ref=e19]"""
PAGES = {
    SHOP: FakePage(
        SHOP,
        "Made-up shop",
        SHOP_YAML,
        {
            "e5": ("go", SPECS),
            "e14": ("dialog", "confirm", "Made-up question?"),
            "e7": ("tab", SPECS),
        },
    ),
    SPECS: FakePage(SPECS, "Lamp specs", '- paragraph [ref=e3]: "Power: 40 W"'),
}
SITE = Site("shop", ("https://shop.example",), signed_in=False)
SIGNED_IN = Site("shop", ("https://shop.example",), signed_in=True)
SHOP_HTTPS = "https://shop.example/"
SIGNED_PAGES = {
    SHOP_HTTPS: FakePage(SHOP_HTTPS, "Made-up account", SHOP_YAML, PAGES[SHOP].presses)
}


@dataclasses.dataclass
class Made:
    tools: BrowserTools
    browsers: FakeBrowsers
    clock: FakeClock


def made(
    pages: dict[str, FakePage] = PAGES,
    site: Site | None = None,
    settings: BrowserSettings = SETTINGS,
) -> Made:
    browsers = FakeBrowsers(pages)
    clock = FakeClock()
    return Made(BrowserTools(settings, site, browsers.open, clock), browsers, clock)


def run(coroutine: Any) -> Any:
    return asyncio.run(coroutine)


def text_of(result: object) -> str:
    assert isinstance(result, ToolResult), result
    return result.text


def press(
    ref: str = "e5",
    element: str = "Buy",
    within: str = "Desk lamp",
    page: str = SHOP,
    fields: list[JsonObject] | None = None,
) -> JsonObject:
    return {
        "ref": ref,
        "element": element,
        "within": within,
        "page": page,
        "fields": list(fields or []),
    }


async def opened(m: Made, url: str = SHOP) -> ToolResult:
    result = await m.tools.call("browser_open", {"url": url})
    assert isinstance(result, ToolResult) and not result.is_error, result
    return result


async def pressed(m: Made, arguments: JsonObject) -> ToolResult | Failure:
    plan = await m.tools.plan("browser_press", arguments)
    assert isinstance(plan, Plan), plan
    return await m.tools.apply("browser_press", arguments, plan)


# The tools and their entries.


def test_an_open_reader_has_seven_tools_and_a_signed_in_one_five() -> None:
    open_names = [entry.spec.name for entry in made().tools.list_tools()]
    assert open_names == [
        "browser_back",
        "browser_find",
        "browser_follow",
        "browser_look",
        "browser_open",
        "browser_press",
        "browser_type",
    ]
    signed = made(SIGNED_PAGES, SIGNED_IN).tools.list_tools()
    classes = {entry.spec.name: entry.action_class for entry in signed}
    assert classes == {
        "browser_find": "read",
        "browser_look": "read",
        "browser_open": "external_message",
        "browser_press": "external_message",
        "browser_type": "external_message",
    }


def test_only_a_press_is_checked_against_the_page_before_its_question() -> None:
    # Its question is put only for a part, name and row the page holds.
    for tools in (made().tools, made(SIGNED_PAGES, SIGNED_IN).tools):
        checked = [e.spec.name for e in tools.list_tools() if e.checked_first]
        assert checked == ["browser_press"]


def test_every_result_taints_and_is_outside_text_within_the_cap() -> None:
    for entry in made().tools.list_tools():
        assert entry.taints and entry.outside
        assert entry.output_cap == SETTINGS.result_cap_chars


def test_a_site_reader_is_told_the_origins_it_reaches() -> None:
    entries = {e.spec.name: e for e in made(site=SITE).tools.list_tools()}
    assert entries["browser_open"].spec.description.endswith(
        " This reader reaches only https://shop.example."
    )


def test_a_target_names_the_address_the_ref_or_the_page() -> None:
    tools = made().tools
    assert tools.target("browser_open", {"url": SHOP}) == SHOP
    assert tools.target("browser_follow", {"ref": "e8"}) == "browser:e8"
    assert tools.target("browser_press", press()) == "press:" + SHOP
    assert tools.target("browser_look", {}) == "browser"
    assert tools.target("browser_follow", {"ref": 7}) == "browser"
    signed = made(SIGNED_PAGES, SIGNED_IN).tools
    typing = {"ref": "e13", "field": "Note", "text": "x", "page": SHOP_HTTPS}
    assert signed.target("browser_type", typing) == "type:" + SHOP_HTTPS


# Reads.


def test_an_open_gives_the_page_and_its_refs() -> None:
    m = made()
    text = text_of(run(opened(m)))
    assert text.startswith(f"Page: {SHOP}\nTitle: Made-up shop\nSnapshot:\n")
    assert '- button "Buy" [ref=e5]' in text
    assert m.browsers.session.tool_names() == [
        "browser_tabs",
        "browser_navigate",
        "browser_snapshot",
    ]


def test_a_tool_before_any_open_says_no_page_is_open_and_opens_none() -> None:
    m = made()
    result = run(m.tools.call("browser_look", {}))
    assert text_of(result) == NO_PAGE + NEVER_HELD
    assert isinstance(result, ToolResult) and result.is_error
    assert m.browsers.started == []


def test_a_follow_opens_the_links_address_and_never_clicks() -> None:
    m = made()

    async def scene() -> str:
        await opened(m)
        return text_of(await m.tools.call("browser_follow", {"ref": "e8"}))

    text = run(scene())
    assert text.startswith(f"Followed e8 to {SPECS}\nPage: {SPECS}\n")
    calls = m.browsers.session.calls
    assert ("browser_navigate", {"url": SPECS}) in calls
    assert "browser_click" not in m.browsers.session.tool_names()


@pytest.mark.parametrize(
    ("ref", "said"),
    [
        ("e5", "e5 is a button, not a link to a page. Use browser_press for it."),
        ("e16", "e16 does not lead to another page. Use browser_press for it."),
        ("e17", "e17 does not lead to another page. Use browser_press for it."),
        ("e99", "There is no e99 on this page. Look again with browser_look."),
    ],
)
def test_a_follow_of_what_is_not_a_link_to_a_page_is_refused(
    ref: str, said: str
) -> None:
    m = made()

    async def scene() -> ToolResult | Failure:
        await opened(m)
        return await m.tools.call("browser_follow", {"ref": ref})

    result = run(scene())
    assert text_of(result) == said
    assert m.browsers.session.tool_names().count("browser_navigate") == 1


def test_a_typing_is_recorded_shown_and_dropped_with_its_page() -> None:
    m = made()
    typing: JsonObject = {"ref": "e13", "field": "Note", "text": "made-up words"}

    async def scene() -> tuple[str, str]:
        await opened(m)
        typed = text_of(await m.tools.call("browser_type", typing))
        left = text_of(await m.tools.call("browser_follow", {"ref": "e8"}))
        return typed, left

    typed, left = run(scene())
    assert '- textbox "Note" [ref=e13]: made-up words' in typed
    assert typed.endswith(
        'Typed on this page: [{"field": "Note", "ref": "e13", "text": "made-up words"}]'
    )
    assert "Typed on this page" not in left
    assert (
        "browser_type",
        {"target": "e13", "element": "Note", "text": "made-up words", "submit": False},
    ) in m.browsers.session.calls


def test_a_typing_into_what_is_not_that_field_sends_nothing() -> None:
    m = made()

    async def scene() -> ToolResult | Failure:
        await opened(m)
        return await m.tools.call(
            "browser_type", {"ref": "e13", "field": "Name", "text": "x"}
        )

    assert (
        text_of(run(scene()))
        == 'e13 is not a field named "Name" that you can type into.'
    )
    assert "browser_type" not in m.browsers.session.tool_names()


def test_a_find_gives_its_matches_under_the_page() -> None:
    m = made()

    async def scene() -> str:
        await opened(m)
        return text_of(await m.tools.call("browser_find", {"text": "lamp"}))

    text = run(scene())
    assert text.startswith(f"Page: {SHOP}\nTitle: Made-up shop\nFound 3 matches")
    assert (
        "browser_find",
        {"text": "lamp", "maxResults": 20},
    ) in m.browsers.session.calls


def test_a_back_goes_to_the_page_before() -> None:
    m = made()

    async def scene() -> str:
        await opened(m)
        await m.tools.call("browser_follow", {"ref": "e8"})
        return text_of(await m.tools.call("browser_back", {}))

    assert run(scene()).startswith(f"Page: {SHOP}\n")


def test_an_address_that_fails_to_load_is_an_error_with_the_browsers_words() -> None:
    m = made()
    m.browsers.lines = [
        {"event": "missing", "host": "gone.fixture.invalid", "path": "/"}
    ]
    result = run(m.tools.call("browser_open", {"url": "http://gone.fixture.invalid/"}))
    assert isinstance(result, ToolResult) and result.is_error
    assert "net::ERR_HTTP_RESPONSE_CODE_FAILURE" in result.text
    assert result.text.endswith("Not found: gone.fixture.invalid (1).")


def test_the_network_line_names_the_hosts_the_guard_saw() -> None:
    m = made()
    m.browsers.lines = [{"event": "page", "host": "shop.fixture.invalid", "path": "/"}]
    text = text_of(run(opened(m)))
    assert text.endswith(
        "Network since the last call: 1 connections. Allowed: shop.fixture.invalid (1)."
    )


@pytest.mark.parametrize(
    ("name", "arguments", "said"),
    [
        ("browser_open", {"url": "file:///etc/hosts"}, "url must start with"),
        ("browser_open", {"url": "http://who:pw@shop.example/"}, "no user or password"),
        ("browser_follow", {"ref": "e1;"}, "ref must be 1 to 16 letters"),
        ("browser_look", {"part": 0}, "part must be from 1 to 100"),
        ("browser_look", {"part": True}, "part must be a whole number"),
        ("browser_find", {"text": "a\nb"}, "no control character"),
        (
            "browser_type",
            {"ref": "e13", "field": "Note", "text": "a\x00"},
            "no control",
        ),
        ("browser_type", {"ref": "e13", "field": "Note"}, "takes exactly"),
    ],
)
def test_arguments_the_schema_cannot_hold_are_refused_before_any_browser(
    name: str, arguments: JsonObject, said: str
) -> None:
    m = made()
    result = run(m.tools.call(name, arguments))
    assert isinstance(result, ToolResult) and result.is_error, result
    assert said in result.text
    assert m.browsers.started == []


def test_a_site_reader_opens_and_follows_only_the_sites_addresses() -> None:
    pages = {**SIGNED_PAGES}
    m = made(pages, SITE)
    result = run(m.tools.call("browser_open", {"url": "http://shop.example/"}))
    assert text_of(result) == (
        "This reader may open only the addresses of shop: https://shop.example."
    )
    assert m.browsers.started == []


# The page in parts.


def test_a_long_page_comes_in_parts_that_fit_and_join_to_the_whole() -> None:
    cap = SETTINGS.result_cap_chars
    lines = [
        f'- paragraph [ref=e{n}]: "Made-up line {n} {"x" * 80}"' for n in range(1500)
    ]
    yaml = "\n".join(lines)
    long_page = {SHOP: FakePage(SHOP, "Made-up long page", yaml)}
    m = made(long_page)

    async def scene() -> list[str]:
        first = text_of(await opened(m))
        texts = [first]
        parts = int(first.split("This page has ")[1].split(" ")[0])
        for part in range(2, parts + 1):
            texts.append(text_of(await m.tools.call("browser_look", {"part": part})))
        past = await m.tools.call("browser_look", {"part": parts + 1})
        assert text_of(past) == f"The page has {parts} parts."
        return texts

    texts = run(scene())
    assert len(yaml) > 10 * cap
    assert all(len(text) <= cap for text in texts)
    joined = "".join(
        text.split("Snapshot:\n", 1)[1].split("\nThis page has ")[0] for text in texts
    )
    assert joined == yaml


# The browser lost, and started again.


def test_a_browser_that_ended_is_reported_once_and_only_an_open_starts_another() -> (
    None
):
    m = made()

    async def scene() -> list[str]:
        await opened(m)
        m.browsers.session.fail[len(m.browsers.session.calls)] = SessionFailure(
            "server_ended", "made-up end"
        )
        said = [text_of(await m.tools.call("browser_look", {}))]
        said.append(text_of(await m.tools.call("browser_look", {})))
        said.append(text_of(await m.tools.call("browser_open", {"url": SPECS})))
        return said

    lost, after, again = run(scene())
    assert lost == STATE_LOST
    assert after == NO_PAGE
    assert again.startswith(f"Page: {SPECS}")
    assert m.browsers.closed == 1
    assert len(m.browsers.started) == 2
    for session in m.browsers.started:
        assert ("browser_navigate", {"url": "about:blank"}) not in session.calls


def test_an_open_that_finds_the_loss_says_so_first_and_opens_its_address() -> None:
    m = made()

    async def scene() -> str:
        await opened(m)
        m.browsers.session.gone = True
        return text_of(await m.tools.call("browser_open", {"url": SPECS}))

    text = run(scene())
    assert text.startswith(LOST_AT_OPEN + f"\nPage: {SPECS}")


@pytest.mark.parametrize("how", ["life", "guard"])
def test_a_browser_past_its_life_or_without_its_guard_is_lost(how: str) -> None:
    m = made()

    async def scene() -> str:
        await opened(m)
        if how == "life":
            m.clock.seconds += SETTINGS.life_minutes * 60
        else:
            m.browsers.guard_gone = True
        return text_of(await m.tools.call("browser_look", {}))

    assert run(scene()) == STATE_LOST
    assert m.browsers.closed == 1


def test_a_reader_starts_at_most_restarts_and_one_browsers_failed_ones_counted() -> (
    None
):
    m = made(settings=dataclasses.replace(SETTINGS, restarts=1))
    m.browsers.refuse = [
        Failure(kind="unavailable", effect="none", message="made-up", source="browser")
    ]

    async def scene() -> list[ToolResult | Failure]:
        results = [await m.tools.call("browser_open", {"url": SHOP})]
        results.append(await m.tools.call("browser_open", {"url": SHOP}))
        m.browsers.session.gone = True
        results.append(await m.tools.call("browser_open", {"url": SHOP}))
        return results

    failed, worked, refused = run(scene())
    assert isinstance(failed, Failure)
    assert isinstance(worked, ToolResult) and not worked.is_error
    assert text_of(refused) == (
        "The browser stopped 2 times, so this reader cannot go on."
        " Say so in your report."
    )
    assert len(m.browsers.started) == 1


def test_a_press_the_browser_was_too_slow_for_is_not_refused() -> None:
    m = made()

    async def scene() -> object:
        await opened(m)
        session = m.browsers.session
        session.fail[len(session.calls)] = SessionFailure("timed_out", "made-up wait")
        return await m.tools.plan("browser_press", press())

    result = run(scene())
    assert isinstance(result, ToolResult) and result.is_error
    assert "did not answer" in result.text
    assert result.refused is False


def test_a_read_that_timed_out_drops_the_page_and_keeps_the_browser() -> None:
    m = made()

    async def scene() -> list[str]:
        await opened(m)
        session = m.browsers.session
        session.fail[len(session.calls)] = SessionFailure("timed_out", "made-up wait")
        said = [text_of(await m.tools.call("browser_find", {"text": "lamp"}))]
        said.append(text_of(await m.tools.call("browser_follow", {"ref": "e8"})))
        return said

    timed_out, follow = run(scene())
    assert (
        timed_out
        == "The browser did not answer in 45 seconds, so the call was cancelled."
    )
    assert follow == "There is no e8 on this page. Look again with browser_look."
    assert m.browsers.closed == 0


@pytest.mark.parametrize("kind", ["protocol_error", "bad_reply", "input_required"])
def test_an_answer_that_cannot_be_read_is_a_failure(kind: str) -> None:
    m = made()

    async def scene() -> ToolResult | Failure:
        await opened(m)
        session = m.browsers.session
        session.fail[len(session.calls)] = SessionFailure(kind, "made-up")  # type: ignore[arg-type]
        return await m.tools.call("browser_look", {})

    result = run(scene())
    assert result == Failure(
        kind="unavailable",
        effect="none",
        message="The browser gave an answer this harness cannot read.",
        source="browser",
    )


def test_a_cancelled_read_keeps_the_browser_and_typed_fields_and_drops_the_page() -> (
    None
):
    m = made()
    typing: JsonObject = {"ref": "e13", "field": "Note", "text": "made-up words"}

    async def scene() -> str:
        await opened(m)
        await m.tools.call("browser_type", typing)
        m.browsers.session.waits.add("browser_find")
        task = asyncio.ensure_future(m.tools.call("browser_find", {"text": "x"}))
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        return text_of(await m.tools.call("browser_follow", {"ref": "e8"}))

    assert run(scene()) == "There is no e8 on this page. Look again with browser_look."
    assert m.browsers.closed == 0


# Dialogs, tabs and downloads.


def test_a_dialog_open_before_an_open_is_dismissed_first_and_noted() -> None:
    m = made()

    async def scene() -> str:
        await opened(m)
        m.browsers.session.dialog = ("alert", "Made-up\nnews")
        return text_of(await m.tools.call("browser_open", {"url": SPECS}))

    text = run(scene())
    assert (
        'The page showed an alert dialog, which was dismissed: "Made-up\\nnews"' in text
    )
    assert f"Page: {SPECS}" in text


def test_a_dialog_that_keeps_coming_back_ends_the_call() -> None:
    m = made()

    async def scene() -> ToolResult | Failure:
        await opened(m)
        m.browsers.session.dialog = ("alert", "Made-up")
        m.browsers.session.dialog_comes_back = 10
        return await m.tools.call("browser_look", {})

    result = run(scene())
    assert isinstance(result, ToolResult) and result.is_error
    assert result.text == KEEPS_OPENING
    assert m.browsers.session.tool_names().count("browser_handle_dialog") == 5


def test_a_tab_the_page_opened_is_closed_and_noted() -> None:
    m = made()
    arguments = press("e7", "Buy", "Floor lamp")

    async def scene() -> ToolResult | Failure:
        await opened(m)
        return await pressed(m, arguments)

    result = run(scene())
    assert isinstance(result, ToolResult) and result.effect == "done"
    assert (
        f"The page opened a tab, which was closed: Lamp specs ({SPECS})" in result.text
    )
    assert ("browser_tabs", {"action": "close", "index": 1}) in m.browsers.session.calls


@pytest.mark.parametrize(
    ("name", "data", "said"),
    [
        (
            "list.csv",
            b"lamp,price\ndesk,42\n",
            'Downloaded "list.csv", 19 bytes:\nlamp,price\ndesk,42\n',
        ),
        (
            "photo.png",
            b"\x89PNG made-up",
            'Downloaded "photo.png", 12 bytes. It is not text, so it was dropped.',
        ),
        (
            "bad.csv",
            b"\xff\xfe",
            'Downloaded "bad.csv", 2 bytes. It is not text, so it was dropped.',
        ),
    ],
)
def test_a_download_is_read_back_as_text_or_dropped(
    name: str, data: bytes, said: str
) -> None:
    pages = {
        SHOP: dataclasses.replace(
            PAGES[SHOP], presses={"e5": ("download", name, name, data)}
        )
    }
    m = made(pages)

    async def scene() -> ToolResult | Failure:
        await opened(m)
        return await pressed(m, press())

    result = run(scene())
    assert said in text_of(result)
    assert m.browsers.session.downloads == {}


# Presses.


def test_a_press_that_matches_the_page_clicks_once_and_is_done() -> None:
    m = made()

    async def scene() -> ToolResult | Failure:
        await opened(m)
        return await pressed(m, press())

    result = run(scene())
    assert isinstance(result, ToolResult) and result.effect == "done"
    assert result.text.startswith(f"Page: {SPECS}")
    assert m.browsers.session.pressed == ["e5"]
    assert (
        "browser_click",
        {"target": "e5", "element": "Buy"},
    ) in m.browsers.session.calls


def test_a_press_is_not_a_read() -> None:
    result = run(made().tools.call("browser_press", press()))
    assert isinstance(result, Failure) and result.kind == "invalid_input"


@pytest.mark.parametrize(
    ("arguments", "failed"),
    [
        (press(page=SPECS), f"the page is {SHOP}, not {SPECS}"),
        (press(element="Sell"), 'e5 is a button named "Buy", not "Sell"'),
        (press(within="Floor lamp"), 'e5 is within "Desk lamp", not "Floor lamp"'),
        (
            press("e13", "Note", ""),
            "e13 is a field, which is typed into and not pressed",
        ),
        (
            press("e18", "Again", ""),
            'the page holds more than one button "Again" within "", so the question'
            " could not say which one is pressed",
        ),
        (
            press(fields=[{"ref": "e13", "field": "Note", "text": "x"}]),
            "fields does not hold exactly the fields typed on this page",
        ),
    ],
)
def test_a_press_that_does_not_match_the_page_is_refused_at_its_plan(
    arguments: JsonObject, failed: str
) -> None:
    m = made()

    async def scene() -> object:
        await opened(m)
        return await m.tools.plan("browser_press", arguments)

    result = run(scene())
    assert isinstance(result, ToolResult) and result.effect == "none"
    assert result.text.startswith(f"Nothing was pressed: {failed}. The page now holds ")
    assert m.browsers.session.pressed == []


def test_a_press_whose_typed_field_was_changed_by_the_page_is_refused_at_apply() -> (
    None
):
    m = made()
    typing: JsonObject = {"ref": "e13", "field": "Note", "text": "made-up words"}
    arguments = press(fields=[typing])

    async def scene() -> ToolResult | Failure:
        await opened(m)
        await m.tools.call("browser_type", typing)
        plan = await m.tools.plan("browser_press", arguments)
        assert isinstance(plan, Plan), plan
        m.browsers.session.values["e13"] = "other made-up words"
        return await m.tools.apply("browser_press", arguments, plan)

    result = run(scene())
    assert isinstance(result, ToolResult) and result.effect == "none"
    assert 'the field "Note" at e13 no longer holds what was typed' in result.text
    assert m.browsers.session.pressed == []


def test_a_press_plan_that_finds_a_dialog_leaves_it_and_presses_nothing() -> None:
    m = made()

    async def scene() -> object:
        await opened(m)
        m.browsers.session.dialog = ("confirm", "Made-up?")
        return await m.tools.plan("browser_press", press())

    result = run(scene())
    assert text_of(result) == (
        "Nothing was pressed: the page shows a dialog."
        " Look at it again with browser_look."
    )
    assert "browser_handle_dialog" not in m.browsers.session.tool_names()


def test_a_dialog_that_opened_before_the_click_is_said_and_not_clicked_again() -> None:
    m = made()

    async def scene() -> ToolResult | Failure:
        await opened(m)
        plan = await m.tools.plan("browser_press", press())
        assert isinstance(plan, Plan)
        session = m.browsers.session
        real = session.call_tool

        async def dialog_first(
            name: str, arguments: dict[str, Any], timeout_s: float
        ) -> Any:
            if name == "browser_click":
                session.dialog = ("alert", "Made-up timer")
            return await real(name, arguments, timeout_s)

        session.call_tool = dialog_first  # type: ignore[method-assign]
        return await m.tools.apply("browser_press", press(), plan)

    result = run(scene())
    assert isinstance(result, ToolResult) and result.effect == "none"
    assert result.text.startswith("Nothing was pressed: a dialog opened first.\n")
    assert m.browsers.session.tool_names().count("browser_click") == 1
    assert m.browsers.session.pressed == []


@pytest.mark.parametrize("kind", ["server_ended", "timed_out"])
def test_a_press_the_browser_stopped_during_is_unknown_and_the_browser_lost(
    kind: str,
) -> None:
    m = made()

    async def scene() -> ToolResult | Failure:
        await opened(m)
        plan = await m.tools.plan("browser_press", press())
        assert isinstance(plan, Plan)
        session = m.browsers.session
        # The apply's snapshot, then its click.
        session.fail[len(session.calls) + 1] = SessionFailure(kind, "made-up")  # type: ignore[arg-type]
        return await m.tools.apply("browser_press", press(), plan)

    result = run(scene())
    assert isinstance(result, Failure)
    assert (result.kind, result.effect) == ("unavailable", "unknown")
    assert result.message.startswith(
        "The browser stopped during the press, so whether it reached the site is"
        " not known."
    )
    assert m.browsers.closed == 1


def test_a_press_cancelled_during_its_click_gives_no_value() -> None:
    m = made()

    async def scene() -> None:
        await opened(m)
        plan = await m.tools.plan("browser_press", press())
        assert isinstance(plan, Plan)
        m.browsers.session.waits.add("browser_click")
        task = asyncio.ensure_future(m.tools.apply("browser_press", press(), plan))
        for _ in range(5):
            await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    run(scene())


def test_a_press_after_the_browser_ended_between_calls_sends_nothing() -> None:
    m = made()

    async def scene() -> tuple[object, int]:
        await opened(m)
        m.browsers.session.gone = True
        sent = len(m.browsers.session.calls)
        result = await m.tools.plan("browser_press", press())
        return result, len(m.browsers.session.calls) - sent

    result, sent = run(scene())
    assert isinstance(result, ToolResult) and result.effect == "none"
    assert result.text == STATE_LOST
    # Trouble of the browser's: the press was written well enough.
    assert result.refused is False
    assert sent == 0


# A signed-in reader.


def test_a_signed_in_open_is_planned_without_a_browser_and_opened_at_apply() -> None:
    m = made(SIGNED_PAGES, SIGNED_IN)

    async def scene() -> ToolResult | Failure:
        plan = await m.tools.plan("browser_open", {"url": SHOP_HTTPS})
        assert plan == Plan(target=SHOP_HTTPS, probe=None, undo=None)
        assert isinstance(plan, Plan)
        assert m.browsers.started == []
        return await m.tools.apply("browser_open", {"url": SHOP_HTTPS}, plan)

    result = run(scene())
    assert isinstance(result, ToolResult) and result.effect == "done"
    assert result.text.startswith(f"Page: {SHOP_HTTPS}")


def test_a_signed_in_open_outside_the_site_is_refused_at_its_plan() -> None:
    m = made(SIGNED_PAGES, SIGNED_IN)
    result = run(m.tools.plan("browser_open", {"url": "https://elsewhere.example/"}))
    assert isinstance(result, ToolResult) and result.effect == "none"
    assert (
        result.text
        == "This reader may open only the addresses of shop: https://shop.example."
    )


def test_a_signed_in_open_or_typing_is_not_a_read() -> None:
    m = made(SIGNED_PAGES, SIGNED_IN)
    assert isinstance(run(m.tools.call("browser_open", {"url": SHOP_HTTPS})), Failure)
    follow = run(m.tools.call("browser_follow", {"ref": "e8"}))
    assert isinstance(follow, Failure) and follow.kind == "invalid_input"


def test_a_signed_in_typing_checks_its_page_and_field_then_types_once() -> None:
    m = made(SIGNED_PAGES, SIGNED_IN)
    typing: JsonObject = {
        "ref": "e13",
        "field": "Note",
        "text": "made-up",
        "page": SHOP_HTTPS,
    }
    elsewhere = {**typing, "page": "https://shop.example/other"}

    async def scene() -> tuple[object, object]:
        plan = await m.tools.plan("browser_open", {"url": SHOP_HTTPS})
        assert isinstance(plan, Plan)
        await m.tools.apply("browser_open", {"url": SHOP_HTTPS}, plan)
        refused = await m.tools.plan("browser_type", elsewhere)
        plan = await m.tools.plan("browser_type", typing)
        assert isinstance(plan, Plan), plan
        return refused, await m.tools.apply("browser_type", typing, plan)

    refused, typed = run(scene())
    assert text_of(refused) == (
        f"Nothing was typed: the page is {SHOP_HTTPS}, not https://shop.example/other."
    )
    assert isinstance(typed, ToolResult) and typed.effect == "done"
    assert "Typed on this page" in typed.text
    assert m.browsers.session.tool_names().count("browser_type") == 1


def test_a_sign_in_value_a_page_shows_is_hidden_in_every_result() -> None:
    value = "made-up-cookie-0123456789"
    pages = {
        SHOP_HTTPS: FakePage(
            SHOP_HTTPS,
            f"Hello {value}",
            f'- paragraph [ref=e3]: "Your token: {value}"\n- link "Me" [ref=e4]:\n'
            f"  - /url: /me?t={value}",
        )
    }
    m = made(pages, SIGNED_IN)
    m.browsers.sign_in_values = frozenset({value})

    async def scene() -> list[str]:
        plan = await m.tools.plan("browser_open", {"url": SHOP_HTTPS})
        assert isinstance(plan, Plan)
        texts = [
            text_of(await m.tools.apply("browser_open", {"url": SHOP_HTTPS}, plan))
        ]
        texts.append(text_of(await m.tools.call("browser_find", {"text": "token"})))
        return texts

    for text in run(scene()):
        assert value not in text
        assert SIGN_IN_VALUE in text


def test_a_close_cancelled_part_way_goes_on_to_its_end() -> None:
    m = made()
    m.browsers.close_turns = 10

    async def scene() -> int:
        await opened(m)
        task = asyncio.ensure_future(m.tools.close())
        await asyncio.sleep(0)
        await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        for _ in range(20):
            await asyncio.sleep(0)
        return m.browsers.closed

    assert run(scene()) == 1


def test_a_press_plan_cancelled_during_its_snapshot_drops_the_page() -> None:
    m = made()

    async def scene() -> str:
        await opened(m)
        m.browsers.session.waits.add("browser_snapshot")
        task = asyncio.ensure_future(m.tools.plan("browser_press", press()))
        for _ in range(5):
            await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        m.browsers.session.waits.clear()
        return text_of(await m.tools.call("browser_follow", {"ref": "e8"}))

    assert run(scene()) == "There is no e8 on this page. Look again with browser_look."


# What the review found.


def downloading(*downloads: tuple[str, str, bytes], tab: bool = False) -> Made:
    # A press of e5 goes to the specs, downloads each file and, with
    # `tab`, opens the specs in a tab too.
    each = [("download", *download) for download in downloads]
    press_does = ("all", ("go", SPECS), *each, *([("tab", SPECS)] if tab else []))
    return made(
        {**PAGES, SHOP: dataclasses.replace(PAGES[SHOP], presses={"e5": press_does})}
    )


def test_a_hostile_download_name_is_shown_escaped_and_never_put_into_code() -> None:
    hostile = "a'b`c${x}\"q;(1).txt"
    m = downloading((hostile, "a-b-c-x-q-1.txt", b"made-up text"))

    async def scene() -> ToolResult | Failure:
        await opened(m)
        return await pressed(m, press())

    result = run(scene())
    assert 'Downloaded "a\'b`c${x}\\"q;(1).txt", 12 bytes:\nmade-up text' in text_of(
        result
    )
    (code,) = [
        arguments["code"]
        for tool, arguments in m.browsers.session.calls
        if tool == "browser_run_code_unsafe"
    ]
    assert "'/tmp/out/' + \"a-b-c-x-q-1.txt\"" in code and "${x}" not in code


@pytest.mark.parametrize(
    ("name", "error", "said"),
    [
        (
            "../../etc/made-up.csv",
            None,
            "Its file was not where a download goes, so it was dropped.",
        ),
        (
            "list.csv",
            "Error: made-up failure",
            "It could not be read back, so it was dropped.",
        ),
    ],
)
def test_a_download_that_cannot_be_read_back_is_said_and_dropped(
    name: str, error: str | None, said: str
) -> None:
    m = downloading(("list.csv", name, b"lamp,price\n"))
    if error is not None:
        m.browsers.setup = _and_error(
            m.browsers.setup, "browser_run_code_unsafe", error
        )

    async def scene() -> ToolResult | Failure:
        await opened(m)
        return await pressed(m, press())

    assert f'Downloaded "list.csv". {said}' in text_of(run(scene()))


def _and_error(
    setup: Callable[[FakePlaywright], None], tool: str, error: str
) -> Callable[[FakePlaywright], None]:
    def both(session: FakePlaywright) -> None:
        setup(session)
        session.errors[tool] = error

    return both


def test_a_long_download_leaves_the_tab_note_whole_and_says_how_much_it_shows() -> None:
    long_text = "".join(f"made-up row {n}\n" for n in range(2_000)).encode()
    m = downloading(("list.csv", "list.csv", long_text), tab=True)

    async def scene() -> ToolResult | Failure:
        await opened(m)
        return await pressed(m, press())

    text = text_of(run(scene()))
    assert len(text) <= SETTINGS.result_cap_chars
    assert f"The page opened a tab, which was closed: Lamp specs ({SPECS})\n" in text
    shown = int(text.split("so only its first ")[1].split(" ")[0])
    head = f'Downloaded "list.csv", {len(long_text)} bytes'
    assert f"{head}, so only its first {shown} characters are shown:\n" in text
    assert shown > 100


def test_downloads_past_the_notes_share_are_counted() -> None:
    files = [(f"f{n}.csv", f"f{n}.csv", b"x" * 3_000) for n in range(30)]
    m = downloading(*files)

    async def scene() -> ToolResult | Failure:
        await opened(m)
        return await pressed(m, press())

    text = text_of(run(scene()))
    assert len(text) <= SETTINGS.result_cap_chars
    left_out = int(text.split(" more downloaded files were not shown.")[0].split()[-1])
    shown = text.count('Downloaded "f')
    assert left_out > 0 and shown + left_out == 30


def test_a_press_the_browser_answered_with_an_error_is_done_and_an_error() -> None:
    m = made()
    error = "Error: locator.click: made-up element intercepts pointer events"

    async def scene() -> ToolResult | Failure:
        await opened(m)
        plan = await m.tools.plan("browser_press", press())
        assert isinstance(plan, Plan)
        m.browsers.session.errors["browser_click"] = error
        return await m.tools.apply("browser_press", press(), plan)

    result = run(scene())
    assert isinstance(result, ToolResult)
    assert (result.effect, result.is_error) == ("done", True)
    assert result.text.startswith(
        "The browser gave an error for the press, which may still have reached the"
        f" site: ### Error\n{error}\nPage: {SHOP}"
    )
    assert m.browsers.session.tool_names().count("browser_click") == 1


def test_a_signed_in_typing_the_browser_refused_is_done_an_error_and_not_kept() -> None:
    m = made(SIGNED_PAGES, SIGNED_IN)
    typing: JsonObject = {
        "ref": "e13",
        "field": "Note",
        "text": "made-up",
        "page": SHOP_HTTPS,
    }

    async def scene() -> ToolResult | Failure:
        plan = await m.tools.plan("browser_open", {"url": SHOP_HTTPS})
        assert isinstance(plan, Plan)
        await m.tools.apply("browser_open", {"url": SHOP_HTTPS}, plan)
        plan = await m.tools.plan("browser_type", typing)
        assert isinstance(plan, Plan), plan
        m.browsers.session.errors["browser_type"] = "Error: made-up refusal"
        return await m.tools.apply("browser_type", typing, plan)

    result = run(scene())
    assert isinstance(result, ToolResult)
    assert (result.effect, result.is_error) == ("done", True)
    assert "The browser gave an error for the typing" in result.text
    assert "Typed on this page" not in result.text


def test_a_signed_in_open_that_fails_to_load_is_done_and_an_error() -> None:
    m = made(SIGNED_PAGES, SIGNED_IN)
    missing = "https://shop.example/missing"

    async def scene() -> ToolResult | Failure:
        plan = await m.tools.plan("browser_open", {"url": missing})
        assert isinstance(plan, Plan)
        return await m.tools.apply("browser_open", {"url": missing}, plan)

    result = run(scene())
    assert isinstance(result, ToolResult)
    assert (result.effect, result.is_error) == ("done", True)
    assert "ERR_HTTP_RESPONSE_CODE_FAILURE" in result.text


def test_a_signed_in_open_finding_a_dialog_opens_nothing() -> None:
    m = made(SIGNED_PAGES, SIGNED_IN)

    async def scene() -> ToolResult | Failure:
        plan = await m.tools.plan("browser_open", {"url": SHOP_HTTPS})
        assert isinstance(plan, Plan)
        await m.tools.apply("browser_open", {"url": SHOP_HTTPS}, plan)
        m.browsers.session.dialog = ("alert", "Made-up timer")
        plan = await m.tools.plan("browser_open", {"url": SHOP_HTTPS})
        assert isinstance(plan, Plan)
        return await m.tools.apply("browser_open", {"url": SHOP_HTTPS}, plan)

    result = run(scene())
    assert isinstance(result, ToolResult)
    assert (result.effect, result.is_error) == ("none", True)
    assert result.text.startswith("Nothing was opened: the page shows a dialog.")
    assert m.browsers.session.tool_names().count("browser_navigate") == 1


@pytest.mark.parametrize(
    ("tool", "arguments", "resent"),
    [
        ("browser_look", {}, "browser_snapshot"),
        ("browser_find", {"text": "lamp"}, "browser_find"),
        (
            "browser_type",
            {"ref": "e13", "field": "Note", "text": "made-up"},
            "browser_type",
        ),
    ],
)
def test_a_read_held_by_a_dialog_is_sent_again_once_it_is_cleared(
    tool: str, arguments: JsonObject, resent: str
) -> None:
    m = made()

    async def scene() -> ToolResult | Failure:
        await opened(m)
        m.browsers.session.dialog = ("alert", "Made-up timer")
        return await m.tools.call(tool, arguments)

    result = run(scene())
    assert isinstance(result, ToolResult) and not result.is_error, result
    assert 'dismissed: "Made-up timer"' in result.text
    names = m.browsers.session.tool_names()
    held_at = names.index("browser_handle_dialog")
    assert names[held_at - 1] == resent and resent in names[held_at + 1 :]


def test_a_cancelled_press_drops_the_page() -> None:
    m = made()

    async def scene() -> str:
        await opened(m)
        plan = await m.tools.plan("browser_press", press())
        assert isinstance(plan, Plan)
        m.browsers.session.waits.add("browser_click")
        task = asyncio.ensure_future(m.tools.apply("browser_press", press(), plan))
        for _ in range(5):
            await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        m.browsers.session.waits.clear()
        return text_of(await m.tools.call("browser_follow", {"ref": "e8"}))

    assert run(scene()) == "There is no e8 on this page. Look again with browser_look."


@pytest.mark.parametrize("at", [1_990, 1_995, 2_000])
def test_a_sign_in_value_across_a_cut_is_hidden_whole(at: int) -> None:
    value = "made-up-cookie-0123456789"
    m = made(SIGNED_PAGES, SIGNED_IN)
    m.browsers.sign_in_values = frozenset({value})
    error = "E" * (at - len("### Error\n")) + value + " made-up tail"

    async def scene() -> ToolResult | Failure:
        plan = await m.tools.plan("browser_open", {"url": SHOP_HTTPS})
        assert isinstance(plan, Plan)
        await m.tools.apply("browser_open", {"url": SHOP_HTTPS}, plan)
        m.browsers.session.errors["browser_find"] = error
        return await m.tools.call("browser_find", {"text": "lamp"})

    text = text_of(run(scene()))
    # The mark may itself be cut, but no piece of the value is left.
    assert "made" not in text
    assert text.startswith("### Error\nEEE") and text.endswith("…")


def test_a_sign_in_value_in_a_downloaded_file_is_hidden_whole() -> None:
    value = "made-up-cookie-0123456789"
    rows = "".join(f"row {n} {value}\n" for n in range(500)).encode()
    # The page's name for the file holds the value where the name is cut.
    m = downloading(("n" * 190 + value + ".csv", "export.csv", rows))
    m.browsers.sign_in_values = frozenset({value})

    async def scene() -> ToolResult | Failure:
        await opened(m)
        return await pressed(m, press())

    text = text_of(run(scene()))
    assert "made-up" not in text and SIGN_IN_VALUE in text
