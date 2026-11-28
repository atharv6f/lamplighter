"""The reading of a shell line into words, and the match of a rule's words."""

import pytest

from lamplighter.core.shell_words import (
    MOST_LINE_CHARS,
    RESERVED_WORDS,
    command_matches,
    shell_words,
)


@pytest.mark.parametrize(
    ("line", "words"),
    [
        ("ls", ("ls",)),
        ("git log -n 5", ("git", "log", "-n", "5")),
        ("  uv   run pytest  ", ("uv", "run", "pytest")),
        ("grep -rn 'two words' .", ("grep", "-rn", "two words", ".")),
        ('echo "a b" c', ("echo", "a b", "c")),
        ("echo a'b'c", ("echo", "abc")),
        ("echo ''", ("echo", "")),
        ('echo "it\'s"', ("echo", "it's")),
        ("git log --format=%h", ("git", "log", "--format=%h")),
        ("ls -la ./notes/a_b-c.md", ("ls", "-la", "./notes/a_b-c.md")),
        ("echo a,b+c@d:e", ("echo", "a,b+c@d:e")),
        ("'git' status", ("git", "status")),
    ],
)
def test_a_plain_line_gives_the_words_bash_passes(
    line: str, words: tuple[str, ...]
) -> None:
    assert shell_words(line) == words


@pytest.mark.parametrize(
    "mark", list("\t\n$`\\!*?[]{}~#;&|<>()^") + ["é", "ο", "\x00", "\r"]
)
def test_a_line_with_any_other_character_is_not_plain(mark: str) -> None:
    assert shell_words(f"echo a{mark}b") is None


@pytest.mark.parametrize(
    "line",
    [
        "",
        " ",
        "echo 'open",
        'echo "open',
    ],
)
def test_a_line_with_no_word_or_an_open_quote_is_not_plain(line: str) -> None:
    assert shell_words(line) is None


def test_the_reserved_words_are_bashs() -> None:
    # From `compgen -k` on bash 5.2, less the marks `!`, `[[`, `]]`, `{`
    # and `}`, which no plain line can hold.
    bashs = "if then else elif fi case esac for select while until do done in"
    assert frozenset(bashs.split(" ") + ["function", "time", "coproc"]) == (
        RESERVED_WORDS
    )


@pytest.mark.parametrize("word", sorted(RESERVED_WORDS))
def test_a_reserved_first_word_is_not_plain(word: str) -> None:
    assert shell_words(f"{word} ls") is None


def test_a_reserved_word_after_the_first_is_only_a_word() -> None:
    assert shell_words("echo if then") == ("echo", "if", "then")


@pytest.mark.parametrize(
    "line", ["A=1 ls", "PATH=/tmp ls", "a=b", "'A=1' ls", "x'='y ls"]
)
def test_a_first_word_with_an_equals_sign_is_not_plain(line: str) -> None:
    assert shell_words(line) is None


@pytest.mark.parametrize("line", ["%1", "%vim", "'%1'", '"%"x', "%"])
def test_a_first_word_that_starts_with_a_percent_sign_is_not_plain(
    line: str,
) -> None:
    assert shell_words(line) is None


def test_a_quoted_reserved_word_is_still_refused_as_written() -> None:
    # bash would run a program named "if" for 'if', but the line is refused
    # all the same: what counts is the first word as written.
    assert shell_words("'if' ls") == ("if", "ls")
    assert shell_words("if ls") is None


def test_only_the_first_word_as_written_is_checked_after_a_quote_closes() -> None:
    assert shell_words("'git' log --format=%h") == ("git", "log", "--format=%h")
    assert shell_words('"ls" if') == ("ls", "if")


def test_the_length_limit() -> None:
    longest = "a" * MOST_LINE_CHARS
    assert MOST_LINE_CHARS == 10_000
    assert shell_words(longest) == (longest,)
    assert shell_words(longest + "a") is None


@pytest.mark.parametrize(
    ("rule", "words", "matches"),
    [
        (("git", "status"), ("git", "status"), True),
        (("git", "status"), ("git", "status", "-s"), False),
        (("git", "status"), ("git",), False),
        (("git", "*"), ("git",), True),
        (("git", "*"), ("git", "log", "-p"), True),
        (("git", "*"), ("gitk",), False),
        (("uv", "run", "pytest", "*"), ("uv", "run", "pytest"), True),
        (("uv", "run", "pytest", "*"), ("uv", "run"), False),
        (("uv", "run", "pytest", "*"), ("uv", "run", "ruff"), False),
    ],
)
def test_a_rule_matches_exactly_or_as_a_front_with_a_star(
    rule: tuple[str, ...], words: tuple[str, ...], matches: bool
) -> None:
    assert command_matches(rule, words) is matches


def test_a_star_in_the_line_is_never_a_match_for_a_rule_star() -> None:
    # A plain line cannot hold `*`, so the mark is never a word of a line.
    assert shell_words("git *") is None
