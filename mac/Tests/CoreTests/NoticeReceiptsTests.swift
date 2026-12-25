// A notice's row on screen gives its receipt once: each notice's outbox row
// is told to the tracker once, a notice saved without one gives none, and a
// list drawn again around a row already seen does not tell it again.

import Foundation
import LinkRecords
import Ports
import TestKit
import Testing

@testable import Core

/// A notice's row, with its outbox row when it has one.
private func row(_ id: String, outId: String?) -> SavedNoticeRow {
    SavedNoticeRow(
        id: ItemId(rawValue: id), when: "Today 1:21 PM",
        text: MarkedText(text: "made-up notice", source: .harness, unseen: [], cut: false),
        outId: outId.map { OutId(rawValue: $0) }, toPhone: false, opens: nil)
}

@MainActor private func mainSource(_ clock: HandClock) -> Source {
    let source = Source(
        role: .service, transport: PipeTransport(listeningOn: []), clock: clock, log: LogList(),
        appVersion: "0.0.1")
    source.store.applyCaughtUp(WatchCaughtUpParams(pos: 1))
    return source
}

@MainActor @Test func eachNoticeOnScreenIsToldByItsOutboxRowOnce() {
    let source = mainSource(HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504)))
    let rows = noticesOnScreen(
        [
            row("ntc_1", outId: "out_1"), row("ntc_2", outId: nil), row("ntc_3", outId: "out_1"),
            row("ntc_4", outId: "out_4"),
        ],
        from: source)
    #expect(rows.map(\.outId.rawValue) == ["out_1", "out_4"])
    #expect(rows.allSatisfy { $0.place == .mainWindow && $0.source === source })
}

/// The outbox rows the tracker told as seen, in order.
@MainActor private final class Told {
    var outIds: [String] = []
}

@MainActor @Test(.timeLimit(.minutes(1))) func aNoticesRowIsMarkedForItsReceiptOnce() async {
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let source = mainSource(clock)
    let told = Told()
    let tracker = SeenTracker(clock: clock) { outId, _ in told.outIds.append(outId.rawValue) }
    tracker.macEvent(.windowCanBeSeen)
    let first = [row("ntc_1", outId: "out_1"), row("ntc_2", outId: nil)]
    tracker.rowsOnScreen(noticesOnScreen(first, from: source), drawnBy: "notices")
    await settle(clock, waits: 1)
    clock.advance(by: 1)
    await until { told.outIds.count == 1 }
    // A newer notice arrives above: the list is drawn again with both.
    let second = [row("ntc_3", outId: "out_3")] + first
    tracker.rowsOnScreen(noticesOnScreen(second, from: source), drawnBy: "notices")
    await settle(clock, waits: 1)
    clock.advance(by: 1)
    await until { told.outIds.count == 2 }
    clock.advance(by: 5)
    try? await Task.sleep(for: .milliseconds(20))
    #expect(told.outIds == ["out_1", "out_3"])
}

/// Waits until as many waits as given are on the clock.
@MainActor private func settle(_ clock: HandClock, waits count: Int) async {
    for _ in 0..<1000 where clock.waitCount < count && !Task.isCancelled {
        try? await Task.sleep(for: .milliseconds(5))
    }
}

/// Waits until the condition holds; the time limit ends a test that never
/// gets there.
@MainActor private func until(_ condition: () -> Bool) async {
    while !condition(), !Task.isCancelled {
        try? await Task.sleep(for: .milliseconds(5))
    }
}
