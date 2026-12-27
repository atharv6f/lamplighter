"""A job's wake test on pages: fetch each one, and compare it with the last good run.

The pages are fetched through the `web_fetch` tool, so each fetch has the
tool's own address checks, redirect rule, size cap and deadline. They are
fetched by the harness outside any run, not by a model's tool call, and
send nothing but the request for a page you named in the job.
"""

import hashlib
from dataclasses import dataclass

from lamplighter.core.interruptible import CutShort, Finished, Raced, interruptible
from lamplighter.core.job_runs import job_of
from lamplighter.core.run_deps import Deps
from lamplighter.core.run_spec import WakePages
from lamplighter.ports import (
    MOST_WAKE_EVIDENCE_CHARS,
    WAKE_CHECKED,
    Event,
    Failure,
    JsonValue,
    ToolResult,
    WakeAnswer,
    WakeResult,
    told_text,
)

# All the pages together, so a job with many pages waits no longer.
PAGES_S = 30.0
_CUT_MARK = " (cut)"
# The last words of web_fetch's note under a page longer than its size cap.
_PAGE_CUT_NOTE = "bytes. This is its start.]"


@dataclass(frozen=True, slots=True)
class PageCheck:
    """What a page test found, and each page with the hash of its text.

    A hash is None for a page that could not be fetched.
    """

    answer: WakeAnswer
    pages: tuple[tuple[str, str | None], ...]

    def saved(self) -> JsonValue:
        """Give the pages as `wake_checked` saves them: each URL and its hash."""
        return [{"url": url, "hash": found} for url, found in self.pages]


async def check_pages(
    session_id: str, pages: WakePages, job_id: str, bound_s: float, deps: Deps
) -> PageCheck | Failure:
    """Fetch the pages in order, then say whether any changed since the last good run.

    The last good run is the job's newest occurrence that ended `ok`, and
    its pages are the ones its own wake check saved. A failed fetch, or
    the time running out, or a stop, is `unclear`. No pages to compare
    with, other pages, or another brief or skill since, is `wake`. The same
    text on every page is `nothing_new`.
    """
    fetched, cut = await _fetched(session_id, pages, bound_s, deps)
    if cut is not None:
        return PageCheck(_answer("unclear", cut), fetched)
    failed = next((url for url, found in fetched if found is None), None)
    if failed is not None:
        return PageCheck(_answer("unclear", f"{failed} could not be fetched."), fetched)
    baseline = await _baseline(job_id, pages, deps)
    if isinstance(baseline, Failure):
        return baseline
    if baseline is None or [url for url, _ in baseline] != list(pages.urls):
        return PageCheck(_answer("wake", "No good run fetched these pages."), fetched)
    changed = next(
        (
            url
            for (url, now), (_, then) in zip(fetched, baseline, strict=True)
            if now != then
        ),
        None,
    )
    if changed is None:
        same = "No page has changed since the last good run."
        return PageCheck(_answer("nothing_new", same), fetched)
    return PageCheck(_answer("wake", f"{changed} has changed."), fetched)


async def _fetched(
    session_id: str, pages: WakePages, bound_s: float, deps: Deps
) -> tuple[tuple[tuple[str, str | None], ...], str | None]:
    # Each page with its hash, and what cut the fetches short, if anything.
    # The hashes are kept outside the task, so the pages fetched before a
    # cut are kept, and a page not reached has none. A stop cuts the
    # fetches too, since it is saved to stop the run they would start.
    hashes: list[str | None] = []

    async def each() -> None:
        for url in pages.urls:
            got = await deps.tools.call("web_fetch", {"url": url})
            if isinstance(got, ToolResult) and _whole_page(got):
                hashes.append(_hash(got.text))
            else:
                hashes.append(None)

    raced = await interruptible(
        each(),
        deps.running.signal_for(session_id),
        deps.clock,
        allowance_s=PAGES_S,
        bound_s=bound_s,
    )
    found = hashes + [None] * (len(pages.urls) - len(hashes))
    return tuple(zip(pages.urls, found, strict=True)), _cut_by(raced)


def _cut_by(raced: Raced[None]) -> str | None:
    if isinstance(raced, Finished):
        return None
    if isinstance(raced, CutShort) and raced.reason == "time":
        return f"The pages took longer than {PAGES_S:.0f} seconds to fetch."
    return "A stop cut the page fetches short."


def _whole_page(got: ToolResult) -> bool:
    # A fetched page's text starts with its address. Any other text that is
    # no error is a notice that nothing was fetched, such as a redirect to
    # another host, and a page cut at the size cap may have changed past
    # the cut. Hashing either would skip the job for ever, so each counts
    # as a failed fetch, and the job runs.
    return (
        not got.is_error
        and got.text.startswith("URL: ")
        and not got.text.endswith(_PAGE_CUT_NOTE)
    )


def _hash(text: str) -> str:
    # The text starts with the address, the status and the type, and holds
    # nothing that changes from one fetch of the same page to the next.
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


async def _baseline(
    job_id: str, wanted: WakePages, deps: Deps
) -> tuple[tuple[str, str | None], ...] | None | Failure:
    if deps.jobs is None:
        # Only a job's spec names pages, and the service, which runs jobs,
        # gives its ledger.
        raise ValueError(f"no job ledger holds the last good run of {job_id}")
    good = await deps.jobs.newest_ok(job_id)
    if isinstance(good, Failure):
        return good
    if good is None or good.session_id is None:
        return None
    then = job_of(good)
    if (told_text(then), then.skill) != (wanted.brief, wanted.skill):
        # It did other work with these pages.
        return None
    events = await deps.log.read(good.session_id, 0)
    if isinstance(events, Failure):
        return events
    return next((_pages_of(event) for event in events if _has_pages(event)), None)


def _has_pages(event: Event) -> bool:
    return event.type == WAKE_CHECKED and "pages" in event.payload


def _pages_of(event: Event) -> tuple[tuple[str, str | None], ...] | None:
    # None for pages saved in a form this code did not write, which then
    # count as other pages: the job runs.
    saved = event.payload.get("pages")
    if not isinstance(saved, list):
        return None
    pages: list[tuple[str, str | None]] = []
    for item in saved:
        if not isinstance(item, dict):
            return None
        url, found = item.get("url"), item.get("hash")
        if not isinstance(url, str) or not (found is None or isinstance(found, str)):
            return None
        pages.append((url, found))
    return tuple(pages)


def _answer(result: WakeResult, text: str) -> WakeAnswer:
    # One line for the log. A page's address can be long.
    line = " ".join(text.split())
    if len(line) > MOST_WAKE_EVIDENCE_CHARS:
        line = line[: MOST_WAKE_EVIDENCE_CHARS - len(_CUT_MARK)] + _CUT_MARK
    return WakeAnswer(result, line)
