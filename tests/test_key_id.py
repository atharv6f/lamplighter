"""A key's id: one spelling of one form of key, hashed."""

import base64
import hashlib

from lamplighter.ports import key_id_of

POINT = b"\x04" + bytes(range(64))
KEY = base64.b64encode(POINT).decode("ascii")


def test_a_key_s_id_is_the_hex_sha_256_of_its_bytes() -> None:
    assert key_id_of(KEY) == hashlib.sha256(POINT).hexdigest()


def test_a_point_of_another_length_has_no_id() -> None:
    assert key_id_of(base64.b64encode(POINT[:33]).decode("ascii")) is None


def test_a_point_not_in_the_uncompressed_form_has_no_id() -> None:
    assert key_id_of(base64.b64encode(b"\x03" + POINT[1:]).decode("ascii")) is None


def test_text_that_is_not_base64_has_no_id() -> None:
    assert key_id_of("not base64 !") is None
    assert key_id_of("ké") is None


def test_a_second_spelling_of_the_same_bytes_has_no_id() -> None:
    # The last character before the padding carries spare bits, which
    # base64 readers ignore. Setting one spells the same bytes again.
    spare = KEY[:-2] + chr(ord(KEY[-2]) + 1) + KEY[-1]
    assert base64.b64decode(spare) == POINT
    assert key_id_of(spare) is None
