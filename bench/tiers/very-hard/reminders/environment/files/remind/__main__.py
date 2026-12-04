"""The command line: add, rm, list, zone and tick."""

import argparse
import sys
from datetime import date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import store, ticker

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def clock_time(text: str) -> str:
    return datetime.strptime(text, "%H:%M").strftime("%H:%M")


def rule_from(args: argparse.Namespace) -> dict:
    if (args.every is None) == (args.on_date is None):
        raise ValueError("give either --every or --on-date")
    if args.on_date is not None:
        return {"kind": "once", "date": date.fromisoformat(args.on_date).isoformat()}
    if args.every == "day":
        return {"kind": "day"}
    if args.every == "week":
        days = (args.on or "").split(",")
        if not days or any(day not in DAYS for day in days):
            raise ValueError("--every week needs --on with days mon to sun")
        return {"kind": "week", "on": days}
    if args.day is None or not 1 <= args.day <= 31:
        raise ValueError("--every month needs --day from 1 to 31")
    return {"kind": "month", "day": args.day}


def add(args: argparse.Namespace) -> None:
    state = store.load()
    rule = rule_from(args)
    rule["at"] = clock_time(args.at)
    number = state["next_id"]
    state["reminders"].append({"id": number, "text": args.text, "rule": rule})
    state["next_id"] = number + 1
    store.save(state)
    print(number)


def remove(args: argparse.Namespace) -> None:
    state = store.load()
    kept = [r for r in state["reminders"] if r["id"] != args.id]
    if len(kept) == len(state["reminders"]):
        raise ValueError(f"no reminder {args.id}")
    state["reminders"] = kept
    store.save(state)


def show(args: argparse.Namespace) -> None:
    for reminder in store.load()["reminders"]:
        print(f"#{reminder['id']} {reminder['text']}: {reminder['rule']}")


def set_zone(args: argparse.Namespace) -> None:
    ZoneInfo(args.name)
    state = store.load()
    state["zone"] = args.name
    store.save(state)


def tick(args: argparse.Namespace) -> None:
    state = store.load()
    for line in ticker.tick(state, store.parse_instant(args.now)):
        print(line)
    store.save(state)


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(prog="remind")
    commands = top.add_subparsers(dest="command", required=True)
    one = commands.add_parser("add")
    one.add_argument("text")
    one.add_argument("--at", required=True)
    one.add_argument("--every", choices=["day", "week", "month"])
    one.add_argument("--on")
    one.add_argument("--day", type=int)
    one.add_argument("--on-date")
    one.set_defaults(run=add)
    one = commands.add_parser("rm")
    one.add_argument("id", type=int)
    one.set_defaults(run=remove)
    commands.add_parser("list").set_defaults(run=show)
    one = commands.add_parser("zone")
    one.add_argument("name")
    one.set_defaults(run=set_zone)
    one = commands.add_parser("tick")
    one.add_argument("--now", required=True)
    one.set_defaults(run=tick)
    return top


def main() -> None:
    args = parser().parse_args()
    try:
        args.run(args)
    except (ValueError, ZoneInfoNotFoundError) as problem:
        print(f"remind: {problem}", file=sys.stderr)
        sys.exit(2)


main()
