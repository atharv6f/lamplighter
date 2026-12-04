"""A sign-in kept in Keychain pieces reads back whole, and holds only its site."""

import base64
import hashlib
import json
import random
import tracemalloc
import zlib
from typing import Any, cast

import pytest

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
    keep_for_site,
    piece_name,
    read_sign_in,
    save_sign_in,
    sign_in_items,
    sign_in_kept,
)
from lamplighter.ports import NAME_PATTERN, Failure, JsonObject, Secret
from tests.made_up_keychain import HEX, ONE_LINE, MadeUpKeychain

SITE = Site("shop", ("https://shop.example", "https://cdn.shop.example"), True)


def plant(keychain: MadeUpKeychain, site: Site, text: str) -> None:
    # Write a sign-in's items as they are, with no cut to the site.
    for name, value in sign_in_items(site, text):
        keychain.items[name] = value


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
    saved = save_sign_in(keychain, SITE, written(made))
    assert saved == Saved(-(-size // 4_000), 1)
    read = read_sign_in(keychain, SITE)
    assert isinstance(read, SignIn)
    assert json.loads(read.state) == made


def test_every_piece_fits_the_keychain_adapter_even_a_short_hex_one() -> None:
    # A text whose last piece is two hex digits is still read.
    text = "A" * PIECE_CHARS + "ab"
    keychain = MadeUpKeychain()
    plant(keychain, SITE, text)
    last = keychain.get(piece_name(SITE, 1))
    assert isinstance(last, Secret) and last.reveal() == "c:ab"
    for value in keychain.items.values():
        assert ONE_LINE.fullmatch(value) and not HEX.fullmatch(value)


def test_a_sign_in_past_the_most_pieces_is_too_large_and_writes_nothing() -> None:
    keychain = MadeUpKeychain()
    made = state(7, 300_000)
    assert len(encode(made)) > MOST_PIECES * PIECE_CHARS
    saved = save_sign_in(keychain, SITE, written(made))
    assert isinstance(saved, Failure)
    assert saved.message.startswith("The sign-in to shop is too large to keep: ")
    assert saved.message.endswith(" characters, and at most 255,872 fit.")
    assert keychain.changed == []


def test_the_pieces_go_in_before_the_head_and_the_old_pieces_go_first() -> None:
    keychain = MadeUpKeychain()
    text = encode(state(3, 30_000))
    pieces = len(sign_in_items(SITE, text)) - 1
    assert pieces > 1
    assert save_sign_in(keychain, SITE, written(state(3, 30_000))) == Saved(8, 1)
    # With no old head, every piece past the new count is deleted, then the
    # pieces and the head are written, the head last.
    assert keychain.changed == [
        *(piece_name(SITE, k) for k in range(pieces, MOST_PIECES)),
        *(piece_name(SITE, k) for k in range(pieces)),
        head_name(SITE),
    ]


def test_every_item_fits_one_line_of_security_for_the_longest_site_name() -> None:
    # The Keychain adapter runs each write as one line of `security -i`,
    # which reads at most 4,095 bytes, newline included.
    longest = Site("s" * 32, ("https://shop.example",), True)
    items = sign_in_items(longest, "A" * MOST_PIECES * PIECE_CHARS)
    assert len(items) == MOST_PIECES + 1
    for name, value in items:
        words = ["add-generic-password", "-U", "-s", "lamplighter", "-a", name]
        line = " ".join([*words, "-w", value]) + "\n"
        assert len(line) <= 4_095, name


def test_old_pieces_past_the_new_count_are_deleted() -> None:
    keychain = MadeUpKeychain()
    save_sign_in(keychain, SITE, written(state(1, 60_000)))
    old = len(keychain.items)
    save_sign_in(keychain, SITE, written(state(2, 100)))
    assert old > 3
    assert set(keychain.items) == {head_name(SITE), piece_name(SITE, 0)}


def test_with_no_head_that_reads_every_piece_past_the_new_count_is_deleted() -> None:
    keychain = MadeUpKeychain()
    keychain.items[piece_name(SITE, 40)] = "c:left-by-a-lost-head"
    keychain.items[head_name(SITE)] = "broken"
    save_sign_in(keychain, SITE, written(state(2, 100)))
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
    keychain = MadeUpKeychain()
    save_sign_in(keychain, SITE, written(state(9, 30_000)))
    keychain.refuse = frozenset({piece_name(SITE, 1)})
    saved = save_sign_in(keychain, SITE, written(state(4, 30_000)))
    assert saved == Failure(
        "unavailable",
        "unknown",
        "The Keychain did not keep the sign-in to shop, so no sign-in to it can be"
        " read now. Did not read back. Run lamplighter browser sign-in shop again.",
        "ToolProvider/browser",
    )
    # The old sign-in's first piece was written over, so it no longer reads,
    # as the failure says.
    assert isinstance(read_sign_in(keychain, SITE), Failure)
    assert head_name(SITE) not in keychain.changed[-2:]


def test_an_old_piece_that_was_not_deleted_stops_the_save() -> None:
    keychain = MadeUpKeychain()
    save_sign_in(keychain, SITE, written(state(1, 60_000)))
    keychain.refuse = frozenset({piece_name(SITE, 5)})
    keychain.changed.clear()
    saved = save_sign_in(keychain, SITE, written(state(2, 100)))
    assert isinstance(saved, Failure)
    assert saved.message.startswith("The Keychain did not keep the sign-in to shop")
    assert keychain.changed == [piece_name(SITE, k) for k in range(1, 6)]


def test_a_save_whose_first_change_fails_keeps_the_old_sign_in() -> None:
    keychain = MadeUpKeychain()
    save_sign_in(keychain, SITE, written(state(1, 100)))
    kept = read_sign_in(keychain, SITE)
    keychain.refuse = frozenset({piece_name(SITE, 0)})
    saved = save_sign_in(keychain, SITE, written(state(2, 100)))
    assert isinstance(saved, Failure) and saved.effect == "none"
    assert saved.message.startswith(
        "The Keychain did not take the sign-in to shop, and nothing was changed."
    )
    # As the failure says, the old sign-in still reads.
    assert read_sign_in(keychain, SITE) == kept


def test_a_locked_keychain_keeps_no_sign_in_and_says_so() -> None:
    keychain = MadeUpKeychain()
    keychain.locked = True
    saved = save_sign_in(keychain, SITE, written(state(4, 100)))
    assert isinstance(saved, Failure) and saved.kind == "needs_user"
    assert saved.effect == "none"
    assert saved.message == (
        "The Keychain did not take the sign-in to shop, and nothing was changed."
        " The Keychain is locked. Run lamplighter browser sign-in shop again."
    )
    assert keychain.changed == []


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
    saved = save_sign_in(keychain, SITE, given)
    assert isinstance(saved, Failure)
    assert saved.message == f"Nothing was saved: {why}. Sign in again."
    assert keychain.changed == []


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
    save_sign_in(keychain, SITE, written(made))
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
    save_sign_in(keychain, SITE, written(state(6, 9_000)))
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


def test_a_sign_out_deletes_the_head_and_every_piece() -> None:
    keychain = MadeUpKeychain()
    save_sign_in(keychain, SITE, written(state(1, 30_000)))
    keychain.items[piece_name(SITE, 63)] = "c:left-by-a-lost-head"
    other = Site("other", ("https://other.example",), True)
    save_sign_in(keychain, other, written(state(1, 100)))
    kept = {name: value for name, value in keychain.items.items() if "other" in name}
    keychain.changed.clear()
    assert delete_sign_in(keychain, SITE) is None
    assert keychain.items == kept
    assert keychain.changed == [
        head_name(SITE),
        *(piece_name(SITE, k) for k in range(MOST_PIECES)),
    ]


def test_a_sign_out_of_a_locked_keychain_is_not_said_to_have_worked() -> None:
    keychain = MadeUpKeychain()
    save_sign_in(keychain, SITE, written(state(1, 100)))
    keychain.locked = True
    said = delete_sign_in(keychain, SITE)
    assert said == Failure(
        "needs_user",
        "unknown",
        "The Keychain may still hold part of the sign-in to shop. The Keychain is"
        " locked. Run lamplighter browser sign-out shop again.",
        "ToolProvider/browser",
    )
    keychain.locked = False
    assert isinstance(read_sign_in(keychain, SITE), SignIn)


def test_a_sign_in_is_cut_to_the_site_again_when_read() -> None:
    # A site narrowed since its sign-in was kept loads nothing of the hosts
    # it lost.
    keychain = MadeUpKeychain()
    save_sign_in(keychain, SITE, written(state(1, 100)))
    with_cdn = {
        **state(1, 100),
        "cookies": [
            {"name": "a", "value": "made-up-value", "domain": "cdn.shop.example"}
        ],
    }
    plant(keychain, SITE, encode(with_cdn))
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


def test_a_sign_in_is_kept_only_when_its_head_reads() -> None:
    keychain = MadeUpKeychain()
    assert not sign_in_kept(keychain, SITE)
    keychain.items[head_name(SITE)] = "v1:broken"
    assert not sign_in_kept(keychain, SITE)
    save_sign_in(keychain, SITE, written(state(5, 100)))
    assert sign_in_kept(keychain, SITE)
    keychain.locked = True
    assert not sign_in_kept(keychain, SITE)
