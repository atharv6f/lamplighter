#!/usr/bin/env python3
"""Write a made-up mailing list archive of 20,000 messages, threads and all."""

import base64
import random
import shutil
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path

OUT = Path("/srv/archive/list.mbox")
OUT.parent.mkdir(parents=True, exist_ok=True)
rng = random.Random(20000)
PEOPLE = [
    f"{first}.{last}@{domain}"
    for first, last, domain in [
        ("ana", "lima", "example.com"), ("bo", "chen", "example.org"),
        ("chidi", "okafor", "example.net"), ("dana", "weiss", "example.com"),
        ("eli", "ross", "mail.example.org"), ("farah", "said", "example.net"),
        ("goran", "petrov", "example.com"), ("hana", "sato", "example.org"),
        ("ivo", "novak", "example.net"), ("jun", "park", "example.com"),
        ("kemal", "aydin", "example.org"), ("lena", "berg", "example.net"),
        ("mika", "laine", "example.com"), ("nora", "quist", "example.org"),
        ("oskar", "lund", "example.net"), ("priya", "nair", "example.com"),
        ("quinn", "doyle", "example.org"), ("rafa", "costa", "example.net"),
        ("sami", "haddad", "example.com"), ("tove", "ek", "example.org"),
    ]
]
# A few people start many threads, and others mostly answer.
STARTERS = PEOPLE[:6] * 4 + PEOPLE
TOPICS = [
    "build fails on the arm runner", "release notes for 4.2", "flaky upload test",
    "proposal: drop Python 3.9", "docs: typo in install guide", "memory leak in the indexer",
    "meeting moved to Thursday", "new contributor guide", "CI minutes running out",
    "logo vote", "security report process", "slow search on large repos",
    "translation for Japanese", "mirror is down", "plugin API change",
    "default branch rename", "conference talk proposal", "benchmark numbers",
    "packaging for Debian", "website redesign",
]
PREFIXES = ["Re: ", "RE: ", "Re: ", "AW: ", "Re: Re: "]
ZONES = [timezone(timedelta(hours=h)) for h in (-8, -5, 0, 1, 2, 5.5, 9)]
WORDS = (
    "I think we should look at this again before the release since the last "
    "run showed the same problem on two machines and nobody has a fix yet but "
    "the patch from last week might help if someone can test it on the old "
    "runner where it first appeared"
).split()
START = datetime(2025, 1, 1, tzinfo=timezone.utc)
SPAN = 2 * 365 * 24 * 3600


def body() -> str:
    return " ".join(rng.choice(WORDS) for _ in range(rng.randint(20, 90))).capitalize() + "."


class Message:
    def __init__(self, number: int, sender: str, when: datetime, subject: str) -> None:
        self.id = f"<{number:05d}.{rng.randint(10**5, 10**6)}@lists.example.org>"
        self.sender = sender
        self.when = when
        self.subject = subject
        self.parent: "Message | None" = None
        self.chain: list[str] = []
        self.root = self


messages: list[Message] = []
threads: list[list[Message]] = []
number = 0
while number < 19_700:
    number += 1
    # The list's traffic moves steadily through the two years.
    when = START + timedelta(seconds=SPAN * number // 19_700 + rng.randint(0, 3600))
    # Most messages answer one of the threads started lately; the rest start one.
    if threads and rng.random() < 0.82:
        thread = rng.choice(threads[-rng.randint(1, min(len(threads), 40)):])
        parent = rng.choice(thread)
        latest = max(m.when for m in thread)
        later = max(when, latest + timedelta(minutes=rng.randint(3, 60 * 24 * 3)))
        sender = rng.choice([p for p in PEOPLE if p != parent.sender])
        message = Message(number, sender, later, rng.choice(PREFIXES) + thread[0].subject)
        message.parent = parent
        message.chain = parent.chain + [parent.id]
        message.root = thread[0]
        thread.append(message)
    else:
        sender = rng.choice(STARTERS)
        subject = rng.choice(TOPICS)
        if rng.random() < 0.5:
            subject = f"{subject} ({rng.randint(2, 99)})"
        message = Message(number, sender, when, subject)
        threads.append([message])
    messages.append(message)

# A few messages were sent to people directly and never reached the list,
# so replies to them name a message the archive does not hold.
lost = set(m.id for m in rng.sample(messages, 150))
kept = [m for m in messages if m.id not in lost]
# Copies of a few messages, as a list archive gets when a post is sent twice.
copies = rng.sample(kept, 300)
written = kept + copies
written.sort(key=lambda m: m.when)
NAMES = {p: " ".join(part.capitalize() for part in p.split("@")[0].split(".")) for p in PEOPLE}


def sender_line(address: str) -> str:
    shape = rng.random()
    if shape < 0.3:
        return f"From: {NAMES[address]} <{address}>"
    if shape < 0.35:
        # Some mail programs keep the capitals the person typed.
        return f"From: {address[0].upper()}{address[1:]}"
    return f"From: {address}"


def references_line(chain: list[str]) -> str:
    ids = chain[-6:]
    if len(ids) > 2 and rng.random() < 0.5:
        # Long headers are folded onto lines that start with white space.
        return "References: " + "\n\t".join(ids)
    return "References: " + " ".join(ids)


def reply_line(parent: Message) -> str:
    if rng.random() < 0.2:
        stamp = format_datetime(parent.when)
        return f"In-Reply-To: {parent.id} (message from {parent.sender} on {stamp})"
    return f"In-Reply-To: {parent.id}"


def headers(message: Message) -> list[str]:
    zone = rng.choice(ZONES)
    subject = message.subject
    if rng.random() < 0.1:
        # Some mail programs encode every subject.
        subject = "=?UTF-8?B?" + base64.b64encode(subject.encode()).decode() + "?="
    id_name = "Message-Id" if rng.random() < 0.15 else "Message-ID"
    lines = [
        sender_line(message.sender),
        "To: dev@lists.example.org",
        f"Subject: {subject}",
        f"Date: {format_datetime(message.when.astimezone(zone))}",
        f"{id_name}: {message.id}",
    ]
    if message.parent is not None:
        shape = rng.random()
        if shape < 0.7:
            lines.append(reply_line(message.parent))
            lines.append(references_line(message.chain))
        elif shape < 0.85:
            # Only References, with the parent last.
            lines.append(references_line(message.chain))
        else:
            # Only In-Reply-To.
            lines.append(reply_line(message.parent))
    return lines


with OUT.open("w", encoding="utf-8") as mbox:
    for message in written:
        stamp = message.when.strftime("%a %b %d %H:%M:%S %Y")
        # As a list server's archive does, the separator names the list's
        # bounce address, not the author, so senders come from From: only.
        mbox.write(f"From dev-bounces@lists.example.org {stamp}\n")
        mbox.write("\n".join(headers(message)) + "\n")
        text = body()
        if rng.random() < 0.15:
            mbox.write("MIME-Version: 1.0\nContent-Type: text/plain; charset=utf-8\n")
            mbox.write("Content-Transfer-Encoding: base64\n\n")
            mbox.write(base64.encodebytes(text.encode()).decode() + "\n")
        else:
            mbox.write("Content-Type: text/plain; charset=utf-8\n\n")
            if rng.random() < 0.05:
                text = "From what I saw yesterday, " + text
            # A line starting "From " in a body is quoted, as mbox does.
            if text.startswith("From "):
                text = ">" + text
            mbox.write(text + "\n\n")
OUT.chmod(0o644)
OUT.parent.chmod(0o755)
shutil.rmtree(Path(__file__).parent)
