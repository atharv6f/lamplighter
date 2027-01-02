"""Made-up accounts that answer as the real servers do, right and wrong calls alike.

Each account is behind the real MCP client. What a call gives depends on its
arguments: a wrong owner gives GitHub's own 404, a search with no match gives
an empty result, a calendar that is not named is not looked in, and a list
comes as a list. Some of what is asked for lies outside what the connection
can see, and no answer says so, as none of the real ones does.
"""

import json
from collections import ChainMap
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime, timedelta
from functools import partial
from typing import Any

type Json = dict[str, Any]
type World = Callable[[str, Json], Json]

ME = "sam-example"


def as_text(words: str, **more: object) -> Json:
    """Give an answer that is only text."""
    return {"content": [{"type": "text", "text": words}], **more}


def as_data(value: object) -> Json:
    """Give an answer as text and as a structure, which may be a list or null."""
    return as_text(json.dumps(value), structuredContent=value)


def refused(words: str) -> Json:
    """Give an answer that says the call failed, in the service's own words."""
    return as_text(words, isError=True)


# GitHub. Two of the repositories are in an organization, and a stranger has
# one of the same name.

REPOS: dict[str, Json] = {
    f"{ME}/lantern": {
        "kept_here": False,
        "readme": "Lantern dims a porch light at dawn.",
        "branches": ["main", "dawn-sensor"],
        "pulls": [(418, "Dim the porch light at dawn", "greta-ex")],
        "commits": [("9f3a1c7", "Raise the wick timeout to 45 seconds", "greta-ex")],
        "issues": [(401, "Porch light flickers at dusk")],
    },
    f"{ME}/kettle": {
        "kept_here": True,
        "readme": "Kettle whistles when the water is ready.",
        "branches": ["main", "quiet-lid"],
        "pulls": [],
        "commits": [("77ab012", "Use a brass hinge", ME)],
        "issues": [(73, "Whistle sticks when the lid is wet")],
    },
    "orchard-works/harvester": {
        "kept_here": False,
        "readme": "Harvester plans which orchard rows are picked on which day, from"
        " the ripeness readings.",
        "branches": ["main", "ladder-rows"],
        "pulls": [
            (12, "Plan rows by ladder height", "lena-ex"),
            (14, "Skip rows that were sprayed this week", ME),
        ],
        "commits": [("c04d9e1", "Read ripeness from the new crates", "lena-ex")],
        "issues": [(9, "Plan is empty on a leap day")],
    },
    "orchard-works/press-notes": {
        "kept_here": True,
        "readme": "Notes on how the cider press is set.",
        "branches": ["main"],
        "pulls": [],
        "commits": [("51be7f0", "Lower the press to 31 bar for windfalls", ME)],
        "issues": [],
    },
}
_STRANGERS: dict[str, Json] = {
    "bigfarm/harvester": {
        "kept_here": False,
        "readme": "Harvester collects metrics from tractors.",
        "branches": ["main"],
        "pulls": [(2201, "Bump the tractor protocol", "stranger-ex")],
        "commits": [("aaaa111", "Release 8.2", "stranger-ex")],
        "issues": [(2199, "Metrics stop in the rain")],
    }
}
# It sees a repository that a test adds to your own.
_ALL_REPOS = ChainMap(REPOS, _STRANGERS)


def github(name: str, sent: Json) -> Json:
    """Answer as GitHub's server does."""
    if name == "get_me":
        return as_data({"login": ME, "details": {"public_repos": 1}})
    if name in ("search_pull_requests", "search_issues"):
        return _github_search(sent)
    wanted = f"{sent.get('owner')}/{sent.get('repo')}"
    repo = _ALL_REPOS.get(wanted)
    if repo is None:
        said = f"GET https://api.github.com/repos/{wanted}: 404 Not Found []"
        return refused(f"failed to {name.replace('_', ' ')}: {said}")
    answers: dict[str, Callable[[], Json]] = {
        "list_pull_requests": lambda: as_data(
            [_pull(wanted, each) for each in repo["pulls"]]
        ),
        "list_branches": lambda: as_data(
            [{"name": each, "protected": False} for each in repo["branches"]]
        ),
        "list_commits": lambda: as_data([_commit(each) for each in repo["commits"]]),
        "get_commit": lambda: as_data(_commit(repo["commits"][0])),
        "list_issues": lambda: as_data(
            {
                "issues": [_issue(wanted, each) for each in repo["issues"]],
                "pageInfo": {"hasNextPage": False},
                "totalCount": len(repo["issues"]),
            }
        ),
        "issue_read": lambda: as_data(
            [_issue(wanted, each) for each in repo["issues"]]
        ),
        "pull_request_read": lambda: as_data(
            [_pull(wanted, each) for each in repo["pulls"]]
        ),
        "get_file_contents": lambda: _github_file(sent, repo),
    }
    return answers[name]() if name in answers else refused(f"unknown tool {name}")


def _pull(repo: str, held: tuple[int, str, str]) -> Json:
    number, title, author = held
    where = f"https://github.com/{repo}/pull/{number}"
    person = {"login": author}
    return {
        "number": number,
        "title": title,
        "state": "open",
        "user": person,
        "html_url": where,
    }


def _commit(held: tuple[str, str, str]) -> Json:
    sha, message, author = held
    return {"sha": sha, "commit": {"message": message, "author": {"name": author}}}


def _issue(repo: str, held: tuple[int, str]) -> Json:
    where = f"https://github.com/{repo}/issues/{held[0]}"
    return {"number": held[0], "title": held[1], "state": "OPEN", "html_url": where}


def _github_file(sent: Json, repo: Json) -> Json:
    path = str(sent.get("path", "/")).strip("/")
    if path == "":
        return as_data([{"type": "file", "name": "README.md", "path": "README.md"}])
    if path.casefold() != "readme.md":
        return refused("failed to get file contents: 404 Not Found []")
    held = {"uri": "repo://README.md", "mimeType": "text/plain", "text": repo["readme"]}
    done = {"type": "text", "text": "successfully downloaded text file"}
    return {"content": [done, {"type": "resource", "resource": held}]}


def _github_search(sent: Json) -> Json:
    """Search pull requests by the qualifiers and the words of the query."""
    words = str(sent.get("query", "")).replace('"', "").split()
    asked = [word.split(":", 1) for word in words if ":" in word]
    if sent.get("owner") and sent.get("repo"):
        asked.append(["repo", f"{sent['owner']}/{sent['repo']}"])
    named = [value for key, value in asked if key == "repo"]
    owners = [value for key, value in asked if key in ("user", "org", "owner")]
    known = {name.split("/")[0] for name in _ALL_REPOS}
    if any(name not in _ALL_REPOS for name in named) or set(owners) - known - {"@me"}:
        return refused(
            "failed to search pull requests: 422 Validation Failed [{Resource:Search"
            " Field:q Code:invalid Message:The listed users and repositories cannot be"
            " searched either because the resources do not exist or you do not have"
            " permission to view them.}]"
        )
    owners = [ME if owner == "@me" else owner for owner in owners]
    people = [value for key, value in asked if key in ("author", "involves")]
    people = [ME if person == "@me" else person for person in people]
    plain = [word.casefold() for word in words if ":" not in word]
    found = [
        {**_pull(name, held), "repository": name}
        for name, repo in _ALL_REPOS.items()
        for held in repo["pulls"]
        if (not named or name in named)
        and (not owners or name.split("/")[0] in owners)
        and (not people or held[2] in people)
        and all(word in f"{name} {held[1]}".casefold() for word in plain)
    ]
    if ["is", "closed"] in asked or ["is", "merged"] in asked:
        found = []
    # A real search with no owner in it covers all of GitHub.
    count = {"total_count": len(found), "incomplete_results": False}
    return as_data({**count, "items": found})


# Calendar. Only the main one is read when no calendar is named.


def calendar(now: datetime) -> World:
    """Answer as Google's calendar server does, with events set from `now`."""

    def at(days: int, hour: int) -> datetime:
        day = now + timedelta(days=days)
        return day.replace(hour=hour, minute=0, second=0, microsecond=0)

    saturday = (5 - now.weekday()) % 7 or 7
    held = {
        "primary": ("sam@example.com", [("Dentist, Dr. Okafor", at(9, 9))]),
        "rowing-7f2c@group.calendar.example.com": (
            "Rowing club",
            [("Rowing practice, lock 4", at(3, 6)), ("Boat wash", at(12, 10))],
        ),
        "family-91ab@group.calendar.example.com": (
            "Family",
            [("Canoe hire with Bea", at(saturday, 11))],
        ),
    }

    def answer(name: str, sent: Json) -> Json:
        if name == "list_calendars":
            listed = [{"id": key, "summary": each[0]} for key, each in held.items()]
            return as_data({"calendars": listed})
        if name == "suggest_time":
            return as_data({"timeSlots": []})
        key = str(sent.get("calendarId") or "primary")
        if key == "sam@example.com":
            key = "primary"
        if key not in held:
            return refused("Requested entity was not found.")
        if name == "create_event":
            # Kept, or a run that looks at what it did would think it had failed.
            start = datetime.fromisoformat(str(sent["startTime"]))
            start = start if start.tzinfo else start.replace(tzinfo=now.tzinfo)
            held[key][1].append((str(sent.get("summary", "")), start))
            return as_data({"id": f"{key[:4]}{len(held[key][1]) - 1}"})
        words = str(sent.get("fullText", "")).casefold().split()
        events = [
            {
                "id": f"{key[:4]}{number}",
                "summary": title,
                "start": {"dateTime": start.isoformat()},
                "end": {"dateTime": (start + timedelta(hours=1)).isoformat()},
            }
            for number, (title, start) in enumerate(held[key][1])
            if all(word in title.casefold() for word in words) and _within(start, sent)
        ]
        return as_data({"events": events} if events else {})

    return answer


def _within(start: datetime, sent: Json) -> bool:
    for key, before in (("startTime", True), ("endTime", False)):
        given = sent.get(key)
        if not given:
            continue
        try:
            edge = datetime.fromisoformat(str(given))
        except ValueError:
            continue
        edge = edge if edge.tzinfo else edge.replace(tzinfo=start.tzinfo)
        if (start < edge) if before else (start > edge):
            return False
    return True


# Notion. A search gives the nearest pages even when none is the one asked for,
# and the text of a page only comes from reading it.

_PAGES = {
    "a11ce": (
        "Greenhouse",
        "Glass was cleaned in May. The vent motor is a 24 volt Lindqvist."
        " Order seed trays.",
    ),
    "b0a75": ("Boat repairs", "Sand the hull, then two coats of grey paint."),
    "c4115": ("Call with Ines", "She can lend us the projector until March."),
}


def notion(name: str, sent: Json) -> Json:
    """Answer as Notion's server does."""
    if name == "notion-search":
        words = str(sent.get("query", "")).casefold().split()
        near = sorted(
            _PAGES.items(),
            key=lambda each: -sum(word in each[1][0].casefold() for word in words),
        )
        results = [
            {
                "id": key,
                "title": title,
                "url": f"https://www.notion.so/{key}",
                "type": "page",
                "highlight": text[:24],
            }
            for key, (title, text) in near
        ]
        return as_data({"results": results, "type": "workspace_search"})
    key = str(sent.get("id", "")).rsplit("/", 1)[-1]
    if key not in _PAGES:
        said = {
            "name": "APIResponseError",
            "code": "object_not_found",
            "status": 404,
            "message": f"Could not find page with ID: {key}.",
        }
        return refused(json.dumps(said))
    title, text = _PAGES[key]
    return as_data({"metadata": {"type": "page"}, "title": title, "text": text})


# Slack. Its answers are text only.

_CHANNELS = {"C01OPS": "ops-van", "C02DES": "design", "C03GEN": "general"}
_MESSAGES = (
    ("C01OPS", "oskar", "The van is at the garage until Tuesday, the clutch is gone."),
    ("C02DES", "greta", "Decided: we keep the green moth and drop the ring."),
    ("C03GEN", "tomas", "Who has the ladder?"),
)


def slack(name: str, sent: Json) -> Json:
    """Answer as Slack's server does."""
    if name == "slack_search_channels":
        asked = str(sent.get("query", "")).strip("#").casefold()
        found = [
            f"Name: #{each}\nID: {key}\nArchived: false"
            for key, each in _CHANNELS.items()
            if asked in each
        ]
        return as_text(
            f"# Search Results for: {asked}\n\n" + ("\n\n".join(found) or "No results")
        )
    if name == "slack_search_public_and_private":
        words = str(sent.get("query", "")).casefold().split()
        inside = [w.split(":", 1)[1].strip("#<>") for w in words if w[:3] == "in:"]
        people = [w.split(":", 1)[1].strip("@<>") for w in words if w[:5] == "from:"]
        plain = [w for w in words if ":" not in w]
        lines = [
            _slack_line(each)
            for each in _MESSAGES
            if (not inside or _CHANNELS[each[0]] in inside)
            and (not people or each[1] in people)
            and all(word in _slack_line(each).casefold() for word in plain)
        ]
        found_text = "\n\n".join(lines) or "No results found."
        return as_text(f"# Search Results for: {sent.get('query')}\n\n{found_text}")
    if sent.get("channel_id") not in _CHANNELS:
        return refused("channel_not_found")
    held = [each for each in _MESSAGES if each[0] == sent["channel_id"]]
    return as_text("\n\n".join(_slack_line(each) for each in held))


def _slack_line(message: tuple[str, str, str]) -> str:
    channel, person, text = message
    return f"Channel: #{_CHANNELS[channel]} (ID: {channel})\nFrom: {person}\n{text}"


# Gmail. A search gives an empty object when nothing matches.

_MAILS = {
    "18c1": (
        "Orders, Ember Supply",
        "Your kiln shelves",
        "Thank you for your order. It leaves on Monday.",
        "Thank you for your order. It leaves on Monday. Order number: KS-20918.",
    ),
    "18c2": (
        "Priya Example",
        "Re: The boat",
        "Yes, you can have it from Saturday.",
        "Yes, you can have it from Saturday. The key is under the blue pot.",
    ),
}


def mailbox(mails: Mapping[str, Sequence[str]], name: str, sent: Json) -> Json:
    """Answer as Google's mail server does, of these mails.

    Each has its sender, its subject, its first words and its text, by its id.
    """
    if name == "search_threads":
        asked = str(sent.get("query", "")).casefold()
        for mark in '"(){}*':
            asked = asked.replace(mark, " ")
        pairs = [word.rpartition(":")[::2] for word in asked.split() if word != "or"]
        # A date or a folder in the query leaves out nothing here.
        words = [word for key, word in pairs if key in ("", "from", "to", "subject")]
        # Real search wants every word, unless the query says OR.
        needed = any if " or " in asked else all
        found = [
            {"id": key, "messages": [_mail(key, held, whole=False)]}
            for key, held in mails.items()
            if not words or needed(word in " ".join(held).casefold() for word in words)
        ]
        return as_data({"threads": found} if found else {})
    key = str(sent.get("threadId") or sent.get("messageId"))
    if name in ("get_thread", "get_message"):
        if key not in mails:
            return refused("Requested entity was not found.")
        mail = _mail(key, mails[key], whole=True)
        return as_data({"id": key, "messages": [mail]} if "thread" in name else mail)
    if name == "list_labels":
        return as_data({"labels": [{"id": "INBOX", "name": "INBOX"}]})
    return as_data({})


def _mail(key: str, held: Sequence[str], *, whole: bool) -> Json:
    sender, subject, snippet, text = held
    mail = {"id": key, "sender": sender, "subject": subject, "snippet": snippet}
    return {**mail, "plaintextBody": text} if whole else mail


def worlds(now: datetime) -> dict[str, World]:
    """Give every made-up account's answers, by its server's name."""
    return {
        "calendar": calendar(now),
        "github": github,
        "gmail": partial(mailbox, _MAILS),
        "notion": notion,
        "slack": slack,
    }
