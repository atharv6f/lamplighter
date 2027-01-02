// The bands over a shell's page: the main source's states that have one, the
// reader's and the trial copy's bands whatever the state, and the band of a
// store read again from now.

import Foundation
import LinkRecords
import TestKit
import Testing

@testable import Core

private let alive = Time(Date(timeIntervalSince1970: 1_796_825_760))

@MainActor private func store(_ status: Status? = nil, readAgain: Bool = false) -> Store {
    let store = Store()
    store.status = status
    store.readAgainAfterBreaches = readAgain
    return store
}

@MainActor @Test func theMainSourcesStatesWithABandHaveIt() {
    let working: Json = .array([
        .object([
            "session": .string("a"), "step": .int(1), "since": .string("2026-12-09T14:00:00Z"),
        ]),
        .object([
            "session": .string("b"), "step": .int(2), "since": .string("2026-12-09T14:00:00Z"),
        ]),
    ])
    let reading = store(MadeUp.status(with: ["state": .string("reading"), "working": working]))
    #expect(shellBands(state: .reading, source: .main, store: reading) == [.reading(runs: 2)])
    #expect(shellBands(state: .starting, source: .main, store: store()) == [.starting])
    #expect(shellBands(state: .reconnecting, source: .main, store: store()) == [.reconnecting])
    #expect(shellBands(state: .catchingUp, source: .main, store: store()) == [.catchingUp])
    let unknown = ServiceState(rawValue: "made_up")
    #expect(
        shellBands(state: .notKnown(unknown), source: .main, store: store())
            == [.notKnown(unknown)])
    for state: WatcherState in [
        .serving, .connecting, .notRunning(since: alive), .notSetUp(.neverRan),
        .cannotTalk(.noAnswers),
    ] {
        #expect(shellBands(state: state, source: .main, store: store()) == [], "\(state)")
    }
}

@MainActor @Test func safeModesBandSaysWhatTheStatusTells() {
    let facts: Json = .object(["since": .string("2026-12-09T14:02:00Z"), "kept_messages": .int(3)])
    let status = MadeUp.status(with: ["state": .string("safe_mode"), "safe_mode": facts])
    guard
        case .safeMode(let told) = shellBands(state: .safeMode, source: .main, store: store(status))
            .first
    else {
        Issue.record("No safe mode band")
        return
    }
    #expect(told?.keptMessages == 3)
    #expect(shellBands(state: .safeMode, source: .main, store: store()) == [.safeMode(nil)])
}

@MainActor @Test func theReaderAndTheTrialCopyAlwaysCarryTheirBands() {
    #expect(
        shellBands(
            state: .serving, source: .reader(lastAlive: alive), store: store(readAgain: true))
            == [.reader(lastAlive: alive)])
    let trial = store(MadeUp.status("serving"))
    #expect(
        shellBands(state: .notRunning(since: alive), source: .trial, store: trial) == [
            .trial(cap: 100, capRuns: 10)
        ])
}

@MainActor @Test func aStoreReadAgainFromNowSaysSoUnderTheOtherBands() {
    #expect(
        shellBands(state: .catchingUp, source: .main, store: store(readAgain: true)) == [
            .catchingUp, .readAgain,
        ])
    #expect(
        shellBands(state: .serving, source: .trial, store: store(readAgain: true)) == [.readAgain])
}

@MainActor @Test func aDownModelHasItsBandOnlyWhileTheServiceServes() {
    let down = ModelDown(since: alive, work: .waitsOnThisMac)
    #expect(
        shellBands(state: .serving, source: .main, store: store(), modelDown: down)
            == [.modelDown(down)])
    // Safe mode's band already says nothing runs; the reader's says the
    // service is not there.
    #expect(
        shellBands(state: .safeMode, source: .main, store: store(), modelDown: down)
            == [.safeMode(nil)])
    #expect(
        shellBands(
            state: .serving, source: .reader(lastAlive: alive), store: store(), modelDown: down)
            == [.reader(lastAlive: alive)])
}

@MainActor @Test func whatKeepsAnInstalledAppsServiceOutIsSaidFirst() {
    #expect(
        shellBands(state: .starting, source: .main, store: store(), fault: .turnedOff)
            == [.turnedOff, .starting])
    #expect(
        shellBands(
            state: .notRunning(since: alive), source: .reader(lastAlive: alive), store: store(),
            fault: .doesNotStart) == [.doesNotStart, .reader(lastAlive: alive)])
    // The trial copy runs without it.
    let trial = store(MadeUp.status("serving"))
    #expect(
        shellBands(state: .serving, source: .trial, store: trial, fault: .turnedOff)
            == shellBands(state: .serving, source: .trial, store: trial))
}
