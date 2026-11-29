"""A sign-in kept in Keychain pieces reads back whole, and holds only its site."""

import base64
import hashlib
import json
import random
import re
import subprocess
import tracemalloc
import zlib
from typing import Any, NoReturn, cast

import pytest

from lamplighter.adapters.browser import sign_ins
from lamplighter.adapters.browser.held_browser import HeldBrowser
from lamplighter.adapters.browser.settings import Site
from lamplighter.adapters.browser.sign_ins import (
    MOST_PIECES,
    MOST_STATE_BYTES,
    PIECE_CHARS,
    Saved,
    SignIn,
    decode,
    delete_sign_in,
    encode,
    head_name,
    head_saved,
    keep_for_site,
    piece_name,
    read_sign_in,
    save_commands,
    save_sign_in,
)
from lamplighter.ports import NAME_PATTERN, Failure, JsonObject, Secret
from tests.made_up_keychain import HEX, ONE_LINE, MadeUpKeychain

SITE = Site("shop", ("https://shop.example", "https://cdn.shop.example"), True)
ADD = re.compile(
    r"add-generic-password -U -s lamplighter"
    r" -a (browser_[a-z0-9_]+|browserpiece_[0-9]+_[a-z0-9_]+) -w [A-Za-z0-9_:-]+"
)
DELETE = re.compile(
    r"delete-generic-password -s lamplighter"
    r" -a (browser_[a-z0-9_]+|browserpiece_[0-9]+_[a-z0-9_]+)"
)


def state(seed: int, size: int) -> JsonObject:
    # Cookie values of random letters, so the state hardly compresses.
    chance = random.Random(seed)
    letters = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    cookies: list[JsonObject] = []
    left = size
    while left > 0:
        value = "".join(chance.choice(letters) for _ in range(min(left, 4_000)))
        cookies.append(
            {
                "name": f"made_up_{len(cookies)}",
                "value": value,
                "domain": "shop.example",
            }
        )
        left -= len(value)
    return {
        "cookies": cookies,
        "origins": [
            {
                "origin": "https://shop.example",
                "localStorage": [{"name": "made_up", "value": "stored-made-up"}],
            }
        ],
    }


def written(made: JsonObject) -> bytes:
    return json.dumps(made).encode()


@pytest.mark.parametrize("size", [1, 100, 5_000, 60_000, 180_000])
def test_a_saved_sign_in_reads_back_the_same(size: int) -> None:
    keychain = MadeUpKeychain()
    made = state(size, size)
    saved = save_sign_in(keychain, SITE, written(made), keychain.run)
    assert saved == Saved(-(-size // 4_000), 1)
    read = read_sign_in(keychain, SITE)
    assert isinstance(read, SignIn)
    assert json.loads(read.state) == made
    assert head_saved(SITE, keychain.find)


def test_every_piece_fits_the_keychain_adapter_even_a_short_hex_one() -> None:
    # A text whose last piece is two hex digits is still read.
    text = "A" * PIECE_CHARS + "ab"
    keychain = MadeUpKeychain()
    keychain.run(save_commands(SITE, text, None))
    last = keychain.get(piece_name(SITE, 1))
    assert isinstance(last, Secret) and last.reveal() == "c:ab"
    for value in keychain.items.values():
        assert ONE_LINE.fullmatch(value) and not HEX.fullmatch(value)


def test_a_sign_in_past_the_most_pieces_is_too_large_and_writes_nothing() -> None:
    keychain = MadeUpKeychain()
    made = state(7, 300_000)
    assert len(encode(made)) > MOST_PIECES * PIECE_CHARS
    saved = save_sign_in(keychain, SITE, written(made), keychain.run)
    assert isinstance(saved, Failure)
    assert saved.message.startswith("The sign-in to shop is too large to keep: ")
    assert saved.message.endswith(" characters, and at most 255,872 fit.")
    assert keychain.runs == []


def test_every_line_written_is_one_add_or_delete_with_no_space_in_a_value() -> None:
    text = encode(state(3, 30_000))
    commands = save_commands(SITE, text, None)
    lines = commands.splitlines()
    pieces = -(-len(text) // PIECE_CHARS)
    assert commands.endswith("\n") and pieces > 1
    assert all(ADD.fullmatch(line) or DELETE.fullmatch(line) for line in lines)
    assert [line.split(" ")[5] for line in lines if ADD.fullmatch(line)] == [
        *(piece_name(SITE, k) for k in range(pieces)),
        head_name(SITE),
    ]
    assert len(lines) == 1 + MOST_PIECES


def test_old_pieces_past_the_new_count_are_deleted() -> None:
    keychain = MadeUpKeychain()
    save_sign_in(keychain, SITE, written(state(1, 60_000)), keychain.run)
    old = len(keychain.items)
    save_sign_in(keychain, SITE, written(state(2, 100)), keychain.run)
    assert old > 3
    assert set(keychain.items) == {head_name(SITE), piece_name(SITE, 0)}


def test_with_no_head_that_reads_every_piece_past_the_new_count_is_deleted() -> None:
    keychain = MadeUpKeychain()
    keychain.items[piece_name(SITE, 40)] = "c:left-by-a-lost-head"
    keychain.items[head_name(SITE)] = "broken"
    save_sign_in(keychain, SITE, written(state(2, 100)), keychain.run)
    assert set(keychain.items) == {head_name(SITE), piece_name(SITE, 0)}


def test_the_names_of_two_sites_never_meet() -> None:
    # A site's name may end in `_` and digits, as another's piece would.
    names = [Site(name, ("https://shop.example",), True) for name in ("a", "a_0")]
    accounts = [head_name(site) for site in names] + [
        piece_name(site, k) for site in names for k in range(MOST_PIECES)
    ]
    assert len(set(accounts)) == len(accounts)
    longest = Site("s" * 32, ("https://shop.example",), True)
    assert NAME_PATTERN.fullmatch(piece_name(longest, MOST_PIECES - 1))


def test_a_keychain_that_did_not_take_a_piece_is_said() -> None:
    keychain = MadeUpKeychain(refuse=frozenset({piece_name(SITE, 1)}))
    saved = save_sign_in(keychain, SITE, written(state(4, 30_000)), keychain.run)
    assert saved == Failure(
        "unavailable",
        "none",
        "The Keychain did not take the sign-in (exit 0), so no sign-in to shop can"
        " be read now. Run lamplighter browser sign-in shop again.",
        "ToolProvider/browser",
    )


def test_a_security_that_did_not_end_is_said() -> None:
    keychain = MadeUpKeychain()

    def wrote_but_no_end(commands: str) -> None:
        # Every line was carried out, but the program did not end in time.
        keychain.run(commands)

    saved = save_sign_in(keychain, SITE, written(state(4, 100)), wrote_but_no_end)
    assert isinstance(saved, Failure)
    assert saved.message.startswith("The Keychain did not take the sign-in (exit None)")


@pytest.mark.parametrize(
    ("given", "why"),
    [
        (b"", "Playwright did not write a sign-in this harness can read"),
        (b"[]", "Playwright did not write a sign-in this harness can read"),
        (
            b'{"cookies": []}',
            "Playwright did not write a sign-in this harness can read",
        ),
        (
            b'{"cookies": [{"name": "a", "value": 1, "domain": "shop.example"}],'
            b' "origins": []}',
            "Playwright did not write a sign-in this harness can read",
        ),
        (b'{"cookies": [], "origins": []}', "no cookie or storage of shop was found"),
        (
            b'{"cookies": [{"name": "a", "value": "made-up-value", "domain":'
            b' "other.example"}], "origins": [{"origin": "https://other.example",'
            b' "localStorage": []}]}',
            "no cookie or storage of shop was found",
        ),
    ],
)
def test_nothing_is_saved_without_a_sign_in_of_the_site(given: bytes, why: str) -> None:
    keychain = MadeUpKeychain()
    saved = save_sign_in(keychain, SITE, given, keychain.run)
    assert isinstance(saved, Failure)
    assert saved.message == f"Nothing was saved: {why}. Sign in again."
    assert keychain.runs == []


def test_only_the_cookies_and_storage_of_the_site_are_kept() -> None:
    def cookie(domain: str) -> JsonObject:
        return {"name": domain, "value": "made-up-value", "domain": domain}

    found: JsonObject = {
        "cookies": [
            cookie(".shop.example"),
            cookie("cdn.shop.example"),
            cookie(".example"),
            cookie("SHOP.example"),
            # A host-only cookie of a parent is never sent to the site.
            cookie("example"),
            cookie("other.shop.example"),
            cookie("evilshop.example"),
            cookie("hop.example"),
            cookie("shop.example.other"),
        ],
        "origins": [
            {
                "origin": "https://shop.example",
                "localStorage": [{"name": "a", "value": "made-up-value"}],
                "indexedDB": [{"name": "made-up"}],
            },
            {"origin": "https://other.example", "localStorage": []},
            {"origin": "http://shop.example", "localStorage": []},
        ],
        "credentials": [{"made_up": "key"}],
    }
    kept = keep_for_site(found, SITE)
    assert [
        cast(JsonObject, c)["name"] for c in cast(list[object], kept["cookies"])
    ] == [
        ".shop.example",
        "cdn.shop.example",
        ".example",
        "SHOP.example",
    ]
    assert kept["origins"] == [
        {
            "origin": "https://shop.example",
            "localStorage": [{"name": "a", "value": "made-up-value"}],
        }
    ]
    assert set(kept) == {"cookies", "origins"}


def test_the_values_hidden_are_the_long_cookie_and_stored_values() -> None:
    keychain = MadeUpKeychain()
    made: JsonObject = {
        "cookies": [
            {"name": "a", "value": "short", "domain": "shop.example"},
            {"name": "b", "value": "made-up-1", "domain": "shop.example"},
        ],
        "origins": [
            {
                "origin": "https://shop.example",
                "localStorage": [
                    {"name": "c", "value": "1234567"},
                    {"name": "d", "value": "made-up-stored"},
                ],
            }
        ],
    }
    save_sign_in(keychain, SITE, written(made), keychain.run)
    read = read_sign_in(keychain, SITE)
    assert isinstance(read, SignIn)
    assert read.values == {"made-up-1", "made-up-stored"}
    assert "made-up" not in repr(read)


def pieces_of(text: str) -> tuple[str, list[str]]:
    pieces = [
        "c:" + text[at : at + PIECE_CHARS] for at in range(0, len(text), PIECE_CHARS)
    ]
    return f"v1:{len(pieces)}:{hashlib.sha256(text.encode()).hexdigest()}", pieces


def packed(data: bytes) -> str:
    return base64.urlsafe_b64encode(zlib.compress(data)).decode().rstrip("=")


def good() -> tuple[str, list[str]]:
    return pieces_of(encode(state(5, 100)))


@pytest.mark.parametrize(
    ("head", "pieces", "why"),
    [
        (good()[0].replace("v1:1:", "v1:2:"), good()[1], "the head does not name"),
        (good()[0], [good()[1][0][2:]], "a piece does not start with c:"),
        (good()[0], [good()[1][0] + "A"], "the pieces do not match the head's hash"),
        (*pieces_of("not base64url!"), "the text is not base64url"),
        (*pieces_of("A" * 5), "the text is not base64url"),
        (*pieces_of("AAAA"), "the text does not decompress"),
        (
            *pieces_of(packed(b" " * (MOST_STATE_BYTES + 1))),
            "the text does not decompress to one state within the limit",
        ),
        (
            *pieces_of(packed(b"{}")[:-4]),
            "the text does not decompress to one state within the limit",
        ),
        (*pieces_of(packed(b'{"cookies": []}')), "the text is not a storage state"),
        (*pieces_of(packed(b"\xff")), "the text is not a storage state"),
    ],
)
def test_every_broken_sign_in_gives_why(head: str, pieces: list[str], why: str) -> None:
    said = decode(head, pieces)
    assert isinstance(said, str) and said.startswith(why)


def test_a_broken_sign_in_reads_as_one_to_sign_in_again() -> None:
    keychain = MadeUpKeychain()
    save_sign_in(keychain, SITE, written(state(6, 9_000)), keychain.run)
    del keychain.items[piece_name(SITE, 1)]
    read = read_sign_in(keychain, SITE)
    assert isinstance(read, Failure) and read.kind == "needs_user"
    assert read.message == (
        "The sign-in to shop could not be read. Run lamplighter browser sign-in shop"
        " again."
    )
    assert read_sign_in(MadeUpKeychain(), SITE) == Failure(
        "needs_user",
        "none",
        read.message,
        "ToolProvider/browser",
        detail={"why": "the head item is missing or broken"},
    )
    assert head_saved(SITE, MadeUpKeychain().find) is False


def test_a_sign_out_deletes_the_head_and_every_piece() -> None:
    keychain = MadeUpKeychain()
    save_sign_in(keychain, SITE, written(state(1, 30_000)), keychain.run)
    keychain.items[piece_name(SITE, 63)] = "c:left-by-a-lost-head"
    other = Site("other", ("https://other.example",), True)
    save_sign_in(keychain, other, written(state(1, 100)), keychain.run)
    kept = {name: value for name, value in keychain.items.items() if "other" in name}
    assert delete_sign_in(SITE, keychain.run, keychain.find) is None
    assert keychain.items == kept
    deleted = keychain.runs[-1].splitlines()
    assert deleted[0] == f"delete-generic-password -s lamplighter -a {head_name(SITE)}"
    assert len(deleted) == 1 + MOST_PIECES


def test_a_sign_out_that_left_an_item_is_said() -> None:
    keychain = MadeUpKeychain()
    save_sign_in(keychain, SITE, written(state(1, 100)), keychain.run)
    said = delete_sign_in(SITE, lambda _: 0, keychain.find)
    assert isinstance(said, Failure)
    assert said.message == (
        "The Keychain may still hold part of the sign-in to shop (exit 0). Unlock it"
        " and run lamplighter browser sign-out shop again."
    )


def test_a_sign_out_of_a_locked_keychain_is_not_said_to_have_worked() -> None:
    keychain = MadeUpKeychain()
    save_sign_in(keychain, SITE, written(state(1, 100)), keychain.run)
    keychain.locked = True
    said = delete_sign_in(SITE, keychain.run, keychain.find)
    assert isinstance(said, Failure) and "may still hold" in said.message
    assert head_saved(SITE, keychain.find) is None
    keychain.locked = False
    assert head_saved(SITE, keychain.find) is True


def test_a_sign_in_is_cut_to_the_site_again_when_read() -> None:
    # A site narrowed since its sign-in was kept loads nothing of the hosts
    # it lost.
    keychain = MadeUpKeychain()
    save_sign_in(keychain, SITE, written(state(1, 100)), keychain.run)
    with_cdn = {
        **state(1, 100),
        "cookies": [
            {"name": "a", "value": "made-up-value", "domain": "cdn.shop.example"}
        ],
    }
    keychain.run(save_commands(SITE, encode(with_cdn), 1))
    narrowed = Site("shop", ("https://shop.example",), True)
    read = read_sign_in(keychain, narrowed)
    assert isinstance(read, SignIn)
    assert json.loads(read.state)["cookies"] == []


def test_a_head_naming_more_pieces_than_kept_is_not_read_on() -> None:
    keychain = MadeUpKeychain()
    keychain.items[head_name(SITE)] = "v1:65:" + "a" * 64
    read = read_sign_in(keychain, SITE)
    assert isinstance(read, Failure)
    assert read.detail == {"why": "the head item is missing or broken"}
    assert keychain.asked == [head_name(SITE)]


def test_a_text_that_decompresses_past_the_limit_is_never_held_whole() -> None:
    # Decompressed at once, this would take 128 MiB; within the limit,
    # the output and zlib's buffer for it stay under three times the limit.
    bomb = packed(b"\0" * (16 * MOST_STATE_BYTES))
    head, pieces = pieces_of(bomb)
    tracemalloc.start()
    try:
        said = decode(head, pieces)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert said == "the text does not decompress to one state within the limit"
    assert peak < 3 * MOST_STATE_BYTES


def test_a_text_with_more_after_its_state_is_broken() -> None:
    data = zlib.compress(json.dumps(state(1, 100)).encode()) + b"made-up"
    text = base64.urlsafe_b64encode(data).decode().rstrip("=")
    said = decode(*pieces_of(text))
    assert said == "the text does not decompress to one state within the limit"


def test_security_gets_the_values_on_its_input_and_never_in_its_arguments(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started: list[dict[str, object]] = []

    def made_up_run(
        argv: list[str], **given: object
    ) -> subprocess.CompletedProcess[bytes]:
        started.append({"argv": argv, **given})
        return subprocess.CompletedProcess(argv, 3)

    monkeypatch.setattr(sign_ins.subprocess, "run", made_up_run)
    commands = save_commands(SITE, encode(state(1, 100)), 2)
    assert sign_ins.run_security(commands) == 3
    (run,) = started
    assert run["argv"] == ["/usr/bin/security", "-i"]
    assert run["input"] == commands.encode()
    assert run["stdout"] == run["stderr"] == subprocess.DEVNULL
    assert cast(dict[str, str], run["env"])["PATH"] == "/usr/bin:/bin"


def test_a_security_past_its_time_gives_no_code(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def made_up_run(argv: list[str], **given: object) -> NoReturn:
        raise subprocess.TimeoutExpired(argv, 30)

    monkeypatch.setattr(sign_ins.subprocess, "run", made_up_run)
    assert sign_ins.run_security("") is None


def test_an_item_is_looked_for_with_no_value_printed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started: list[list[str]] = []

    def made_up_run(
        argv: list[str], **given: object
    ) -> subprocess.CompletedProcess[bytes]:
        del given
        started.append(argv)
        return subprocess.CompletedProcess(argv, 44)

    monkeypatch.setattr(sign_ins.subprocess, "run", made_up_run)
    assert sign_ins.find_item(head_name(SITE)) == 44
    assert started == [
        [
            "/usr/bin/security",
            "find-generic-password",
            "-s",
            "lamplighter",
            "-a",
            "browser_shop",
        ]
    ]


def test_a_held_browser_prints_none_of_its_sign_in_values() -> None:
    async def close() -> None:
        return None

    held = HeldBrowser(
        session=cast(Any, None),
        guard_ended=lambda: False,
        guard_lines=list,
        close=close,
        sign_in_values=frozenset({"made-up-value-1"}),
    )
    assert "made-up-value-1" not in repr(held)
