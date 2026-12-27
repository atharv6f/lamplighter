"""The promises of Reminders, checked on every adapter of it.

The Mac's own is run on a program that stands in for its small app, so no
test here touches anyone's reminders.
"""

import asyncio
import dataclasses
from pathlib import Path
from typing import Protocol

import pytest

from lamplighter.adapters import FakeReminders, SystemClock
from lamplighter.ports import Failure, Reminder, Reminders
from tests.made_up_reminders import MadeUpLists

DENTIST = Reminder(
    key="k-1",
    title="Call the dentist",
    day="2026-12-28",
    time="12:30",
    zone="America/Los_Angeles",
    repeats=None,
    stays_here=False,
)


class World(Protocol):
    """One adapter, and what its lists hold."""

    reminders: Reminders

    def keys(self) -> list[str]: ...

    def has_no_list_here(self) -> None: ...


class FakeWorld:
    def __init__(self, folder: Path) -> None:
        del folder
        self.fake = FakeReminders()
        self.reminders: Reminders = self.fake

    def keys(self) -> list[str]:
        return list(self.fake.held)

    def has_no_list_here(self) -> None:
        self.fake.has_list_here = False


class AppleWorld:
    def __init__(self, folder: Path) -> None:
        self.lists = MadeUpLists(folder)
        self.reminders: Reminders = self.lists.reminders(SystemClock())

    def keys(self) -> list[str]:
        return self.lists.held()

    def has_no_list_here(self) -> None:
        self.lists.set(list_here=False)


@pytest.fixture(params=[FakeWorld, AppleWorld])
def world(request: pytest.FixtureRequest, tmp_path: Path) -> World:
    return request.param(tmp_path)


def test_a_reminder_is_added_once_and_found_by_its_key(world: World) -> None:
    async def scenario() -> list[object]:
        reminders = world.reminders
        return [
            await reminders.has("k-1"),
            await reminders.add(DENTIST),
            await reminders.add(DENTIST),
            await reminders.has("k-1"),
            await reminders.has("k-2"),
        ]

    assert asyncio.run(scenario()) == [False, None, None, True, False]
    assert world.keys() == ["k-1"]


def test_only_the_reminder_of_the_key_is_removed(world: World) -> None:
    async def scenario() -> list[object]:
        reminders = world.reminders
        await reminders.add(DENTIST)
        await reminders.add(dataclasses.replace(DENTIST, key="k-2"))
        return [await reminders.remove("k-1"), await reminders.remove("k-1")]

    assert asyncio.run(scenario()) == [True, False]
    assert world.keys() == ["k-2"]


def test_one_that_stays_here_goes_in_no_other_list(world: World) -> None:
    world.has_no_list_here()
    here = dataclasses.replace(DENTIST, stays_here=True)
    got = asyncio.run(world.reminders.add(here))
    assert isinstance(got, Failure)
    assert (got.kind, got.effect) == ("denied", "none")
    assert world.keys() == []
