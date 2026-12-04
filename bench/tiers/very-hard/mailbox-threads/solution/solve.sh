#!/bin/bash
set -eu
cd /app
python3 - <<'PY'
import json
import mailbox
import re
from collections import Counter, defaultdict
from datetime import timezone
from email import policy
from email.parser import BytesParser
from email.utils import parseaddr, parsedate_to_datetime

ID = re.compile(r"<[^<>\s]+>")


def parse(file):
    return BytesParser(policy=policy.compat32).parse(file)


def ids(value):
    return ID.findall(str(value or ""))


order = []
info = {}
for message in mailbox.mbox("/srv/archive/list.mbox", factory=parse):
    own = ids(message["Message-ID"])[0]
    if own in info:
        continue
    order.append(own)
    info[own] = {
        "sender": parseaddr(str(message["From"]))[1].lower(),
        "when": parsedate_to_datetime(str(message["Date"])).astimezone(timezone.utc),
        "reply": ids(message["In-Reply-To"]),
        "refs": ids(message["References"]),
    }


def parent(own):
    if info[own]["reply"] and info[own]["reply"][0] in info:
        return info[own]["reply"][0]
    named = [name for name in info[own]["refs"] if name in info]
    return named[-1] if named else None


def root_and_depth(own):
    depth = 0
    while (up := parent(own)) is not None:
        own, depth = up, depth + 1
    return own, depth


threads = defaultdict(list)
deepest = 0
for own in order:
    root, depth = root_and_depth(own)
    threads[root].append(own)
    deepest = max(deepest, depth)


def best(counts):
    top = max(counts.values())
    return min(key for key, value in counts.items() if value == top)


sizes = {root: len(members) for root, members in threads.items()}
largest = best(sizes)
spans = {
    root: max(info[m]["when"] for m in members) - min(info[m]["when"] for m in members)
    for root, members in threads.items()
}
starters = Counter(info[root]["sender"] for root in threads)
outside = Counter(
    info[m]["sender"]
    for root, members in threads.items()
    for m in members
    if info[m]["sender"] != info[root]["sender"]
)
days = Counter(info[m]["when"].strftime("%Y-%m-%d") for m in order)
answers = {
    "messages": len(order),
    "threads": len(threads),
    "one_message_threads": sum(1 for size in sizes.values() if size == 1),
    "largest_thread": largest,
    "largest_thread_senders": len({info[m]["sender"] for m in threads[largest]}),
    "longest_thread": best(spans),
    "deepest_reply": deepest,
    "top_starter": best(starters),
    "top_outside_replier": best(outside),
    "busiest_day": best(days),
}
with open("answers.json", "w") as out:
    json.dump(answers, out, indent=2)
print(json.dumps(answers, indent=2))
PY
