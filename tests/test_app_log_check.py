"""The check of the app's lines in the Mac's log."""

import json
from pathlib import Path

from scripts.trial.app_log_check import (
    SOURCES,
    SUBSYSTEM,
    entries_in,
    known_events,
    main,
    problems,
    whole_lines,
)

EVENTS = known_events(SOURCES)
LINES = whole_lines(SOURCES)


def entry(message: str, subsystem: str = SUBSYSTEM) -> dict[str, object]:
    return {
        "subsystem": subsystem,
        "eventMessage": message,
        "timestamp": "made-up time",
    }


def test_the_apps_own_events_and_the_kits_line_are_known() -> None:
    assert {"act_not_taken", "answer_not_decoded", "step_ended"} <= EVENTS
    assert any(line.startswith("Lamplighter Trial started") for line in LINES)


def test_only_the_apps_fixed_events_pass() -> None:
    entries = [
        entry("act_not_taken call=folder.add reason=no_such"),
        entry("step_ended step=service_start ending=ended error_bytes=0"),
        entry(next(iter(LINES)), subsystem=SUBSYSTEM + ".trial"),
        # Not the app's: another program's lines are not read.
        entry("anything at all", subsystem="com.example.other"),
        entry("act_not_taken call=folder.add reason=Dear Sam, see you"),
        entry("made_up_event call=folder.add"),
        entry("act_not_taken call=made-up-7f3a reason=no_such"),
    ]
    assert problems(entries, EVENTS, LINES, ["made-up-7f3a"]) == [
        "made-up time: a line is not one of the app's events",
        "made-up time: a line is not one of the app's events",
        "made-up time: a line holds a typed marker",
    ]


def test_an_exported_log_is_read_past_its_first_line(tmp_path: Path) -> None:
    log = tmp_path / "app-log.ndjson"
    lines = [
        "Filtering the log data using the made-up predicate",
        json.dumps(entry("act_not_taken call=folder.add reason=no_such")),
    ]
    log.write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert len(entries_in(log)) == 1
    assert main([str(log)]) == 0
    assert main([str(log), "--marker", "folder.add"]) == 1
