"""The built-in tools a review session lists."""

import dataclasses

from lamplighter.core import review_tools
from tests.test_coding_spec import REVIEW_HANDLE


def test_a_review_of_your_branch_reads_its_copy_the_web_and_your_skills() -> None:
    assert set(review_tools(REVIEW_HANDLE.head_is_own)) == {
        "load_skill",
        "read_file",
        "read_only_shell",
        "read_output",
        "search_files",
        "web_fetch",
        "web_search",
    }


def test_a_review_of_a_fork_s_branch_has_no_shell() -> None:
    fork = dataclasses.replace(REVIEW_HANDLE, head_is_own=False)
    assert "read_only_shell" not in review_tools(fork.head_is_own)
    assert "read_file" in review_tools(fork.head_is_own)
