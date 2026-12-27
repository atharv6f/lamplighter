// The lamp's table, row by row: each of the watcher's states, and for a
// service that serves, a part down, then work kept on this Mac, then only
// the model on this Mac, then the day's spend.

import Core
import Foundation
import LinkRecords
import TestKit
import Testing
import Words

private let zone = DrawingZone(ownerZone: "Europe/London", orThisMacs: "UTC")

private func facts(_ status: Status? = nil, onlyThisMac: Bool = false) -> LampFacts {
    LampFacts(status: status, onlyThisMac: onlyThisMac, zone: zone)
}

private func today(spent: Int) -> Json {
    .object([
        "day": .string("2026-12-09"), "runs": .int(3), "spent": .int(spent), "cap": .int(1_000_000),
        "cap_runs": .int(400), "unpriced_calls": .int(0),
        "resets_at": .string("2026-12-09T23:59:59Z"),
    ])
}

private let partDown: Json = .array([
    .object(["name": .string("made-up program"), "down_since": .string("2026-12-09T14:00:00Z")])
])

@Test func eachStateWithoutTheServiceUpHasAnUnlitRing() {
    let since = Time(Date(timeIntervalSince1970: 1_796_825_760))  // 14:16 in London, in December
    let rows: [(WatcherState, AppWordsAndTone)] = [
        (.notSetUp(.neverRan), ("Not set up yet", .quiet)),
        (.starting, ("Starting", .quiet)),
        (.notRunning(since: since), ("Not running since 2:16 PM", .failure)),
        (.connecting, ("Connecting", .quiet)),
        (.reconnecting, ("Reconnecting", .quiet)),
        (.catchingUp, ("Catching up", .quiet)),
        (.cannotTalk(.noAnswers), ("This app cannot talk to this Lamplighter", .quiet)),
        (
            .notKnown(ServiceState(rawValue: "a-state-not-known")),
            ("Lamplighter is in a state this app does not know", .quiet)
        ),
    ]
    for (state, (line, tone)) in rows {
        let lit = lamp(state, facts(MadeUp.status("serving")))
        #expect(lit == Lamp(light: .ring, line: line, tone: tone), "\(state)")
    }
}

@Test func safeModeAndReadingHaveTheirOwnRows() {
    #expect(lamp(.safeMode, facts()) == Lamp(light: .needs, line: "Safe mode", tone: .amber))
    #expect(lamp(.reading, facts()) == Lamp(light: .lit, line: "Checking open runs", tone: .quiet))
}

@Test func aServiceThatServesSaysTheDaysSpend() {
    let status = MadeUp.status(with: ["state": .string("serving"), "today": today(spent: 400_000)])
    #expect(
        lamp(.serving, facts(status))
            == Lamp(light: .lit, line: "Running, $0.40 today", tone: .quiet))
}

@Test func onlyTheModelOnThisMacHasNoSpendToShow() {
    let status = MadeUp.status(with: ["state": .string("serving"), "today": today(spent: 400_000)])
    #expect(
        lamp(.serving, facts(status, onlyThisMac: true))
            == Lamp(light: .lit, line: "Running", tone: .quiet))
}

@Test func workKeptOnThisMacComesBeforeTheModelsRow() {
    let status = MadeUp.status(with: ["state": .string("serving"), "keep_here": .bool(true)])
    #expect(
        lamp(.serving, facts(status, onlyThisMac: true))
            == Lamp(light: .held, line: "Running. Kept on this Mac", tone: .second))
}

@Test func everythingPausedComesBeforeWorkKeptOnThisMac() {
    let status = MadeUp.status(with: [
        "state": .string("serving"), "keep_here": .bool(true),
        "paused_since": .string("2026-12-09T14:00:00Z"),
    ])
    #expect(
        lamp(.serving, facts(status)) == Lamp(light: .held, line: "Paused", tone: .second))
}

@Test func aPartDownComesFirst() {
    let status = MadeUp.status(with: [
        "state": .string("serving"), "keep_here": .bool(true), "programs": partDown,
    ])
    #expect(
        lamp(.serving, facts(status, onlyThisMac: true))
            == Lamp(light: .needs, line: "One part is down", tone: .amber))
}

@Test func aServiceThatServesWithNoStatusYetIsRunning() {
    #expect(lamp(.serving, facts()) == Lamp(light: .lit, line: "Running", tone: .quiet))
}

@Test func inTheMenuBarALitLampNeedsTheOwnerWhileSomethingIsOpen() {
    let spends = MadeUp.status(with: ["state": .string("serving"), "today": today(spent: 400_000)])
    #expect(
        menuBarLamp(.serving, facts(spends), needsYou: 2)
            == Lamp(light: .needs, line: "Running, $0.40 today", tone: .quiet))
    #expect(
        menuBarLamp(.reading, facts(), needsYou: 1)
            == Lamp(light: .needs, line: "Checking open runs", tone: .quiet))
    let held = MadeUp.status(with: ["state": .string("serving"), "keep_here": .bool(true)])
    #expect(
        menuBarLamp(.serving, facts(held), needsYou: 1)
            == Lamp(light: .needs, line: "Running. Kept on this Mac", tone: .second))
}

@Test func inTheMenuBarNothingOpenLeavesTheTablesLamp() {
    let held = MadeUp.status(with: ["state": .string("serving"), "keep_here": .bool(true)])
    for (state, status) in [(WatcherState.serving, held), (.serving, nil), (.reading, nil)] {
        #expect(
            menuBarLamp(state, facts(status), needsYou: 0) == lamp(state, facts(status)),
            "\(state)")
    }
}

@Test func inTheMenuBarARingOrALampAlreadyNeedingTheOwnerStays() {
    for state in [WatcherState.connecting, .starting, .safeMode, .notSetUp(.neverRan)] {
        #expect(menuBarLamp(state, facts(), needsYou: 3) == lamp(state, facts()), "\(state)")
    }
}

private typealias AppWordsAndTone = (AppWords, LampTone)
