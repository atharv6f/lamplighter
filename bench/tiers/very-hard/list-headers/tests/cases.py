"""Runs each case against mailkit and prints what it found, as JSON.

It runs as nobody, with mailkit on its path; the check compares its output
with the answers kept beside it.
"""

import json
import sys

import mailkit
from mailkit import policy
from mailkit.message import EmailMessage

NAMES = ["List-Help", "List-Unsubscribe", "List-Subscribe", "List-Post", "List-Owner", "List-Archive"]


def describe(header):
    from mailkit.headerregistry import ListHeader, ListPostHeader

    found = {
        "str": str(header),
        "list": isinstance(header, ListHeader),
        "post": isinstance(header, ListPostHeader),
    }
    if found["list"]:
        found["urls"] = list(header.urls)
        found["defects"] = [type(d).__name__ for d in header.defects]
    if found["post"]:
        found["posting_allowed"] = header.posting_allowed
    return found


def read(text, use=policy.default):
    message = mailkit.message_from_string(text, policy=use)
    return {
        "headers": {name: [describe(h) for h in message.get_all(name, [])] for name in message.keys()},
        "written": message.as_string(),
    }


def written(pairs, use=policy.default):
    message = EmailMessage(policy=use)
    for name, value in pairs:
        try:
            message[name] = value
        except ValueError:
            return {"error": "ValueError"}
    return {"headers": {name: describe(message[name]) for name, _ in pairs}, "written": message.as_string()}


BODY = "\nbody\n"
LONG = "https://lists.example.invalid/archives/developers/" + "a" * 70 + "/"
CASES = {
    "one url": lambda: read("List-Help: <mailto:help@lists.example.invalid>" + "\n" + BODY),
    "two urls": lambda: read("List-Unsubscribe: <mailto:leave@x.invalid>, <https://x.invalid/leave>\n" + BODY),
    "folded": lambda: read("List-Subscribe: <mailto:join@x.invalid?subject=\n\tsubscribe>,\n <https://x.invalid/\n join>\n" + BODY),
    "comments": lambda: read("List-Help: (help (by mail) \\) here) <mailto:h@x.invalid> (or (the web)),\n (web) <https://x.invalid/help>\n" + BODY),
    "comment with brackets": lambda: read("List-Owner: (write to <owner@x.invalid>, please) <mailto:owner@x.invalid>\n" + BODY),
    "url with commas": lambda: read("List-Archive: <https://x.invalid/a,b(c)d>, <ftp://x.invalid/>\n" + BODY),
    "empty items": lambda: read("List-Archive: , ,<https://x.invalid/>,  ,\n" + BODY),
    "comment item": lambda: read("List-Archive: (nothing here), <https://x.invalid/>, ()\n" + BODY),
    "junk after": lambda: read("List-Help: <mailto:h@x.invalid> please, <https://x.invalid/>\n" + BODY),
    "no brackets": lambda: read("List-Help: mailto:h@x.invalid, <https://x.invalid/>\n" + BODY),
    "two in one": lambda: read("List-Help: <mailto:h@x.invalid> <https://x.invalid/>, <ftp://x.invalid/>\n" + BODY),
    "empty url": lambda: read("List-Help: <>, < >, <https://x.invalid/>\n" + BODY),
    "unclosed url": lambda: read("List-Help: <https://x.invalid/>, <mailto:h@x.invalid\n" + BODY),
    "unclosed comment": lambda: read("List-Help: <https://x.invalid/>, (oops <mailto:h@x.invalid>\n" + BODY),
    "many defects": lambda: read("List-Unsubscribe: a, <b> c, <>, <d>, (e, <f\n" + BODY),
    "post no": lambda: read("List-Post: NO\n" + BODY),
    "post no lower": lambda: read("List-Post: no\n" + BODY),
    "post no comments": lambda: read("List-Post: (posting is closed) No (sorry)\n" + BODY),
    "post no among others": lambda: read("List-Post: NO, <mailto:post@x.invalid>\n" + BODY),
    "post url": lambda: read("List-Post: <mailto:post@x.invalid>\n" + BODY),
    "post junk": lambda: read("List-Post: maybe\n" + BODY),
    "post nope": lambda: read("List-Post: NOPE\n" + BODY),
    "lower-case names": lambda: read("list-help: <mailto:h@x.invalid>\nLIST-POST: no\n" + BODY),
    "all six": lambda: read("".join(f"{n}: <mailto:{n.lower()}@x.invalid>\n" for n in NAMES) + BODY),
    "two archives": lambda: read("List-Archive: <https://a.invalid/>\nList-Archive: (second) <https://b.invalid/>\n" + BODY),
    "others untouched": lambda: read("List-Id: Developers <dev.x.invalid>\nList-Unsubscribe-Post: List-Unsubscribe=One-Click\nSubject: <not a list>\n" + BODY),
    "tabs inside": lambda: read("List-Help: < mailto:h@x.invalid\t>\n" + BODY),
    "long parsed": lambda: read("List-Archive: (all of it) <" + LONG + ">, <mailto:archive@x.invalid> (by mail), <https://x.invalid/short>\n" + BODY),
    "short parsed kept": lambda: read("List-Archive: (all) <https://x.invalid/>,  <mailto:a@x.invalid>\n" + BODY),
    "bytes": lambda: {"headers": {"List-Help": describe(mailkit.message_from_bytes(
        b"List-Help: <mailto:h@x.invalid> (mail)\n" + BODY.encode(), policy=policy.default)["List-Help"])}},
    "set list": lambda: written([("List-Archive", ["https://lists.example.invalid/dev/", "mailto:archive@example.invalid"])]),
    "set tuple": lambda: written([("List-Help", ("mailto:help@x.invalid",))]),
    "set long": lambda: written([("List-Unsubscribe", [f"https://x.invalid/leave/{n}/" + "b" * 12 for n in range(6)])]),
    "set too long": lambda: written([("List-Archive", [LONG, "mailto:a@x.invalid", LONG, "https://x.invalid/"])]),
    "set first too long": lambda: written([("List-Archive", [LONG + LONG, "mailto:a@x.invalid", "https://x.invalid/"])]),
    "set post empty": lambda: written([("List-Post", [])]),
    "set post url": lambda: written([("List-Post", ["mailto:post@x.invalid"])]),
    "set empty help": lambda: written([("List-Help", [])]),
    "set string": lambda: written([("List-Owner", "(the owner) <mailto:owner@x.invalid>, junk, <https://x.invalid/owner>")]),
    "set string no": lambda: written([("List-Post", "(closed) no")]),
    "narrow policy": lambda: written([("List-Archive", ["https://a.invalid/x", "https://b.invalid/y", "https://c.invalid/z"])],
                                     policy.default.clone(max_line_length=40)),
    "line at the limit": lambda: written([("List-Archive", ["https://a.invalid/abcd", "mailto:a@x.invalid", "https://b.invalid/"])],
                                         policy.default.clone(max_line_length=60)),
    "smtp policy": lambda: written([("List-Archive", [f"https://x.invalid/{n}/" + "c" * 20 for n in range(4)])], policy.SMTP),
    "no line limit": lambda: written([("List-Archive", [f"https://x.invalid/{n}/" + "c" * 20 for n in range(6)])],
                                     policy.default.clone(max_line_length=None)),
}

results = {}
for name, case in CASES.items():
    try:
        results[name] = case()
    except Exception as problem:  # noqa: BLE001 - an error is an answer to compare too
        results[name] = {"raised": type(problem).__name__}
json.dump(results, sys.stdout, indent=1, sort_keys=True)
