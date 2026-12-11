// The shell's frame: its counts are current only while the service shown is
// up, and the lamp reads the main source whatever source is shown.

@testable import Core
import Foundation
import LinkRecords
import TestKit
import Testing

@MainActor private func source(_ role: LinkRole) -> Source {
    Source(
        role: role, transport: PipeTransport(listeningOn: []),
        clock: HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504)), log: LogList(),
        appVersion: "0.0.1")
}

@MainActor private func frame(
    _ shown: Source, _ shell: ShellSource, _ state: WatcherState, main: Source
)
    -> ShellFrame
{
    ShellFrame(
        source: shown, shell: shell, state: state, main: main, acts: nil, navigation: Navigation(),
        clock: HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504)))
}

@MainActor @Test func theCountsAreCurrentOnlyWhileTheServiceShownIsUp() {
    let main = source(.service)
    for state in [WatcherState.reading, .serving, .safeMode] {
        #expect(frame(main, .main, state, main: main).live)
    }
    for state in [WatcherState.connecting, .starting, .reconnecting, .catchingUp] {
        #expect(!frame(main, .main, state, main: main).live)
    }
    let since = Time(Date(timeIntervalSince1970: 1_796_854_504))
    let reader = source(.reader)
    #expect(!frame(reader, .reader(lastAlive: since), .serving, main: main).live)
    let trial = source(.trial)
    // The trial copy is up by its own store, whatever the main source's state.
    #expect(!frame(trial, .trial, .serving, main: main).live)
    _ = trial.store.applySnapshot(MadeUp.snapshot(head: 1, status: MadeUp.status("serving")))
    trial.store.applyCaughtUp(WatchCaughtUpParams(pos: 1))
    #expect(frame(trial, .trial, .notRunning(since: since), main: main).live)
}

@MainActor @Test func theLampReadsTheMainSourceWhateverIsShown() {
    let main = source(.service)
    let trial = source(.trial)
    _ = main.store.applySnapshot(MadeUp.snapshot(head: 1, status: MadeUp.status("safe_mode")))
    _ = trial.store.applySnapshot(MadeUp.snapshot(head: 1, status: MadeUp.status("serving")))
    #expect(frame(trial, .trial, .safeMode, main: main).lampFacts.status?.state == .safeMode)
}
