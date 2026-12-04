"""The `todo` command: add, edit, finish, remove and list to-do items."""

import argparse
import os
import sys
from datetime import date
from pathlib import Path

from todo.cache import Cache
from todo.store import PRIORITIES, Item, Store


def folder() -> Path:
    return Path(os.environ.get("TODO_HOME", Path.home() / ".todo"))


def due_date(text: str) -> str:
    # Accepts 2026-7-4 as well as 2026-07-04, and keeps the full form.
    year, month, day = (int(part) for part in text.split("-"))
    return date(year, month, day).isoformat()


def stamp(store: Store) -> str:
    return str(int(store.path.stat().st_mtime))


def fresh_cache(store: Store, cache: Cache) -> Cache:
    # todos.json may be edited by hand or synced from another machine, so
    # the cache is filled again whenever the file is not the one it copied.
    if store.path.exists() and cache.stamp() != stamp(store):
        cache.fill(store.load(), stamp(store))
    return cache


def find(items: list[Item], item_id: int) -> Item:
    for item in items:
        if item.id == item_id:
            return item
    sys.exit(f"todo: there is no item {item_id}")


def add(store: Store, cache: Cache, args: argparse.Namespace) -> None:
    items = store.load()
    item = Item(
        store.next_id(items),
        args.title,
        due_date(args.due) if args.due else None,
        args.priority,
        False,
    )
    items.append(item)
    store.save(items)
    cache.update(item, stamp(store))
    print(item.id)


def edit(store: Store, cache: Cache, args: argparse.Namespace) -> None:
    items = store.load()
    item = find(items, args.id)
    if args.title is not None:
        item.title = args.title
    if args.due is not None:
        item.due = args.due or None
    if args.priority is not None:
        item.priority = args.priority
    store.save(items)
    cache.update(item, stamp(store))


def finish(store: Store, cache: Cache, args: argparse.Namespace) -> None:
    items = store.load()
    item = find(items, args.id)
    item.done = True
    store.save(items)
    cache.update(item, stamp(store))


def remove(store: Store, cache: Cache, args: argparse.Namespace) -> None:
    items = store.load()
    item = find(items, args.id)
    items.remove(item)
    store.save(items)
    cache.remove(item.id, stamp(store))


def show(store: Store, cache: Cache, args: argparse.Namespace) -> None:
    by_id = {item.id: item for item in store.load()}
    for item_id in fresh_cache(store, cache).ordered_ids():
        item = by_id[item_id]
        mark = "x" if item.done else " "
        due = item.due or "-"
        print(f"[{mark}] {item.id:>3}  {due:<10}  {item.priority:<6}  {item.title}")


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(prog="todo")
    commands = top.add_subparsers(dest="command", required=True)
    one = commands.add_parser("add")
    one.add_argument("title")
    one.add_argument("--due")
    one.add_argument("--priority", choices=PRIORITIES, default="medium")
    one.set_defaults(run=add)
    one = commands.add_parser("edit")
    one.add_argument("id", type=int)
    one.add_argument("--title")
    one.add_argument("--due", help="a date, or an empty string for none")
    one.add_argument("--priority", choices=PRIORITIES)
    one.set_defaults(run=edit)
    for name, run in (("done", finish), ("rm", remove)):
        one = commands.add_parser(name)
        one.add_argument("id", type=int)
        one.set_defaults(run=run)
    commands.add_parser("list").set_defaults(run=show)
    return top


def main() -> None:
    args = parser().parse_args()
    home = folder()
    home.mkdir(parents=True, exist_ok=True)
    store = Store(home)
    cache = fresh_cache(store, Cache(home))
    args.run(store, cache, args)


main()
