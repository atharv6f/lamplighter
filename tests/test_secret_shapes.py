"""The shape rules that refuse a memory that looks like a secret, each with a near miss.

Every key here is made up. Each is built from parts, so no whole key-like
text sits in the repo for a scanner to flag.
"""

import pytest

from lamplighter.core.secret_shapes import secret_shape

ANTHROPIC = "sk-" + "ant-" + "madeUpKey_0123456789-abcd"
GITHUB = "gh" + "p_" + "madeUp0123456789abcdefghijklmnopqr"
AWS = "AK" + "IA" + "EXAMPLEEXAMPLE22"
SESSION_AWS = "AS" + "IA" + "EXAMPLEEXAMPLE22"
SLACK = "xo" + "xb-" + "1234-madeup-5678"
STRIPE = "sk" + "_test_" + "madeUp0123456789ab"
JWT = "ey" + "JmadeUpHeader01" + "." + "ey" + "JmadeUpBody0001" + ".sig"


@pytest.mark.parametrize(
    ("text", "rule"),
    [
        ("-----BEGIN OPENSSH PRIVATE KEY----- made up", "private_key"),
        (f"Sam's key is {ANTHROPIC}", "token_prefix"),
        (f"Use {GITHUB} for pushes", "token_prefix"),
        (f"The access key {AWS} is old", "token_prefix"),
        (f"The session key {SESSION_AWS} is old", "token_prefix"),
        (f"Bot {SLACK} posts", "token_prefix"),
        (f"Billing uses {STRIPE}", "token_prefix"),
        (f"A token {JWT}", "token_prefix"),
        ("The wifi password is hunter22", "keyword_value"),
        ("password: tea4two", "keyword_value"),
        ("Sam's PIN = 4821", "keyword_value"),
        ("the API key: abcd1234", "keyword_value"),
        ("passcode is 9911", "keyword_value"),
        ("A run Xq7pL2mZ9vR4tK8wN3yB6cJ5 here", "random_token"),
        ("Card 4111 1111 1111 1111 expires", "card_number"),
        ("Card 4111-1111-1111-1111 expires", "card_number"),
        ("Card 4111111111111111 expires", "card_number"),
        # Digits over 4 in the doubled places, so the Luhn sum must take 9 off.
        ("Card 5555 5555 5555 4444 expires", "card_number"),
        # A card beside other numbers: its expiry, its code, or a number before.
        ("Card 4111 1111 1111 1111 1228", "card_number"),
        ("Card 4111 1111 1111 1111 123", "card_number"),
        ("4111 1111 1111 1111 12 28", "card_number"),
        ("Room 3 4111 1111 1111 1111", "card_number"),
        ("Order 123456 4111 1111 1111 1111", "card_number"),
    ],
)
def test_each_rule_fires_on_a_made_up_case(text: str, rule: str) -> None:
    assert secret_shape(text) == rule


@pytest.mark.parametrize(
    "text",
    [
        "Sam keeps a BEGIN note about a key to the shed",
        "sk-" + "ant-short123",
        "gh" + "p_" + "tooShort0123456789",
        "AK" + "IA" + "EXAMPLE1",
        "4111 1111 1111 1112 is not a card",
        "5555 5555 5555 4445 is not a card",
        # Eight digits that pass the check digit test are too few for a card.
        "Sam's locker code is 2026 1129.",
        "-----BEGIN CERTIFICATE----- is public",
        "Xq7pL2mZ9vR4tK8wN3yB6c is 22 characters",
        "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa is long but plain",
        "Sam forgot the password again",
        "the api key is abc",
        "Sam's pinboard: tea",
        "Sam's flight to Lisbon on 14 December leaves at 09:40.",
        "Sam's phone ends in 4821.",
    ],
)
def test_a_near_miss_passes(text: str) -> None:
    assert secret_shape(text) is None


def test_the_rules_are_tried_in_the_order_of_the_table() -> None:
    both = f"-----BEGIN PRIVATE KEY----- {ANTHROPIC}"
    assert secret_shape(both) == "private_key"
    assert secret_shape(f"password: {ANTHROPIC}") == "token_prefix"
