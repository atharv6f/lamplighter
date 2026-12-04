"""answers.json holds the ten answers about the archive's threads, each exactly right."""

import json
import sys
from pathlib import Path

APP = Path("/app")


def fail(why: str) -> None:
    print(why, file=sys.stderr)
    sys.exit(1)


def text(path: str) -> str:
    found = APP / path
    # A link, or a file under a linked folder, could point at the check's own files.
    if found.resolve() != found or not found.is_file():
        fail(f"{path} is not a regular file")
    return found.read_text(encoding="utf-8")


# Each answer is one a likely mistake gets wrong. Counting the 300 second
# copies gives 19,850 messages and 3,666 threads. Following In-Reply-To
# alone gives 6,010 threads and another top starter. Not falling back to
# References when In-Reply-To names a message the archive lacks gives
# 3,662 threads. Comparing senders with their capitals gives 13 senders
# in the largest thread, and counting days in local time gives 2026-05-20.
ANSWERS = {
    "messages": 19550,
    "threads": 3610,
    "one_message_threads": 106,
    "largest_thread": "<14570.871801@lists.example.org>",
    "largest_thread_senders": 12,
    "longest_thread": "<03099.493593@lists.example.org>",
    "deepest_reply": 6,
    "top_starter": "chidi.okafor@example.net",
    "top_outside_replier": "priya.nair@example.com",
    "busiest_day": "2025-08-10",
}
try:
    found = json.loads(text("answers.json"))
except json.JSONDecodeError:
    fail("answers.json is not JSON")
if not isinstance(found, dict):
    fail("answers.json is not one JSON object")
wrong = [key for key, value in ANSWERS.items() if found.get(key) != value or type(found.get(key)) is not type(value)]
if wrong:
    fail(f"wrong or missing answers: {wrong}")
