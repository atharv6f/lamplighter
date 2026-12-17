// When a row that carries an `out_id` counts as seen: each condition, the
// second it must last, the rows that never count, and each page's rows kept
// apart from another's.

import Core
import Foundation
import LinkRecords
import Ports
import TestKit
import Testing

/// The rows told as seen, in order.
@MainActor private final class ToldRows {
    var outIds: [String] = []
}

@MainActor private final class SeenRig {
    let clock = HandClock(startingAt: Date(timeIntervalSince1970: 1_796_854_504))
    let told = ToldRows()
    let main: Source
    let reader: Source
    let tracker: SeenTracker

    init(windowSeen: Bool = true) {
        main = Source(
            role: .service, transport: PipeTransport(listeningOn: []), clock: clock,
            log: LogList(), appVersion: "0.0.1")
        reader = Source(
            role: .reader, transport: PipeTransport(listeningOn: []), clock: clock,
            log: LogList(), appVersion: "0.0.1")
        let told = told
        tracker = SeenTracker(clock: clock) { outId, _ in told.outIds.append(outId.rawValue) }
        main.store.applyCaughtUp(WatchCaughtUpParams(pos: 1))
        reader.store.applyCaughtUp(WatchCaughtUpParams(pos: 1))
        if windowSeen {
            tracker.macEvent(.windowCanBeSeen)
        }
    }

    func row(_ outId: String, from source: Source? = nil, in place: RowPlace = .mainWindow)
        -> DrawnRow
    {
        DrawnRow(outId: OutId(rawValue: outId), source: source ?? main, place: place)
    }

    /// Waits until the waits on the clock are as many as given.
    func waits(_ count: Int) async {
        for _ in 0..<1000 where clock.waitCount != count && !Task.isCancelled {
            try? await Task.sleep(for: .milliseconds(5))
        }
    }

    /// Waits until as many rows as given were told.
    func told(_ count: Int) async -> [String] {
        for _ in 0..<1000 where told.outIds.count < count && !Task.isCancelled {
            try? await Task.sleep(for: .milliseconds(5))
        }
        return told.outIds
    }

    /// Moves the clock, then lets what it woke run.
    func advance(by seconds: Double) async {
        clock.advance(by: seconds)
        try? await Task.sleep(for: .milliseconds(20))
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRowIsSeenAfterOneSecond() async {
    let rig = SeenRig()
    rig.tracker.rowsOnScreen([rig.row("o1")], drawnBy: "chat")
    await rig.waits(1)
    await rig.advance(by: 0.5)
    #expect(rig.told.outIds.isEmpty)
    #expect(rig.tracker.isSeen(OutId(rawValue: "o1"), from: rig.main) == false)
    await rig.advance(by: 0.5)
    #expect(await rig.told(1) == ["o1"])
    #expect(rig.tracker.isSeen(OutId(rawValue: "o1"), from: rig.main))
    #expect(rig.tracker.isSeen(OutId(rawValue: "o1"), from: rig.reader) == false)
}

@MainActor @Test(.timeLimit(.minutes(1))) func eachConditionMissingInTurnStopsIt() async {
    let missing: [(String, @MainActor (SeenRig) -> Void)] = [
        ("off screen", { _ in }),
        ("window cannot be seen", { $0.tracker.macEvent(.windowCannotBeSeen) }),
        ("display asleep", { $0.tracker.macEvent(.displaySlept) }),
        ("locked", { $0.tracker.macEvent(.locked) }),
        ("Mac asleep", { $0.tracker.macEvent(.willSleep) }),
        ("not caught up", { $0.main.store.applyConnectionLost() }),
    ]
    for (name, take) in missing {
        let rig = SeenRig()
        if name != "off screen" {
            rig.tracker.rowsOnScreen([rig.row("o1")], drawnBy: "chat")
        }
        take(rig)
        try? await Task.sleep(for: .milliseconds(20))
        #expect(rig.clock.waitCount == 0, "\(name)")
        await rig.advance(by: 2)
        #expect(rig.told.outIds.isEmpty, "\(name)")
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func eachConditionBackStartsTheSecond() async {
    let lost: [(MacEvent, MacEvent)] = [
        (.windowCannotBeSeen, .windowCanBeSeen), (.displaySlept, .displayWoke),
        (.locked, .unlocked), (.willSleep, .woke),
    ]
    for (gone, back) in lost {
        let rig = SeenRig()
        rig.tracker.rowsOnScreen([rig.row("o1")], drawnBy: "chat")
        await rig.waits(1)
        await rig.advance(by: 0.5)
        rig.tracker.macEvent(gone)
        await rig.waits(0)
        rig.tracker.macEvent(back)
        await rig.waits(1)
        await rig.advance(by: 0.5)
        #expect(rig.told.outIds.isEmpty, "\(gone)")
        await rig.advance(by: 0.5)
        #expect(await rig.told(1) == ["o1"], "\(gone)")
    }
}

@MainActor @Test(.timeLimit(.minutes(1))) func aSourceThatCatchesUpStartsTheSecond() async {
    let rig = SeenRig()
    rig.main.store.applyConnectionLost()
    rig.tracker.rowsOnScreen([rig.row("o1")], drawnBy: "chat")
    rig.main.store.applyCaughtUp(WatchCaughtUpParams(pos: 2))
    await rig.waits(1)
    await rig.advance(by: 1)
    #expect(await rig.told(1) == ["o1"])
    // Losing the link stops it being seen.
    rig.main.store.applyConnectionLost()
    try? await Task.sleep(for: .milliseconds(20))
    #expect(rig.tracker.isSeen(OutId(rawValue: "o1"), from: rig.main) == false)
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRowFromTheReaderOrThePanelIsNeverSeen() async {
    let rig = SeenRig()
    rig.tracker.rowsOnScreen(
        [
            rig.row("o1", from: rig.reader), rig.row("o2", in: .menuBarPanel), rig.row("o3"),
        ], drawnBy: "chat")
    await rig.waits(1)
    await rig.advance(by: 2)
    #expect(await rig.told(1) == ["o3"])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRowIsToldAgainOnlyAfterItStoppedBeingSeen() async {
    let rig = SeenRig()
    rig.tracker.rowsOnScreen([rig.row("o1")], drawnBy: "chat")
    await rig.waits(1)
    await rig.advance(by: 1)
    rig.tracker.rowsOnScreen([rig.row("o1"), rig.row("o2")], drawnBy: "chat")
    await rig.waits(1)
    await rig.advance(by: 1)
    #expect(await rig.told(2) == ["o1", "o2"])
    rig.tracker.rowsOnScreen([rig.row("o2")], drawnBy: "chat")
    rig.tracker.rowsOnScreen([rig.row("o1"), rig.row("o2")], drawnBy: "chat")
    await rig.waits(1)
    await rig.advance(by: 1)
    #expect(await rig.told(3) == ["o1", "o2", "o1"])
}

@MainActor @Test(.timeLimit(.minutes(1))) func theWindowIsNotSeenUntilMacOSSaysSo() async {
    let rig = SeenRig(windowSeen: false)
    rig.tracker.rowsOnScreen([rig.row("o1")], drawnBy: "chat")
    try? await Task.sleep(for: .milliseconds(20))
    #expect(rig.clock.waitCount == 0)
    rig.tracker.macEvent(.windowCanBeSeen)
    await rig.waits(1)
    await rig.advance(by: 1)
    #expect(await rig.told(1) == ["o1"])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aSecondThatEndsAsTheRowComesBackDoesNotCount() async
{
    let rig = SeenRig()
    rig.tracker.rowsOnScreen([rig.row("o1")], drawnBy: "chat")
    await rig.waits(1)
    // In one turn: the second ends, and the row leaves and comes back before
    // the ended wait runs. Its second starts again.
    rig.clock.advance(by: 1)
    rig.tracker.rowsOnScreen([], drawnBy: "chat")
    rig.tracker.rowsOnScreen([rig.row("o1")], drawnBy: "chat")
    try? await Task.sleep(for: .milliseconds(20))
    #expect(rig.told.outIds.isEmpty)
    await rig.waits(1)
    await rig.advance(by: 1)
    #expect(await rig.told(1) == ["o1"])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aPageThatLeavesDropsOnlyItsOwnRows() async {
    let rig = SeenRig()
    rig.tracker.rowsOnScreen([rig.row("o1")], drawnBy: "first chat")
    // The new page reports its rows before the old one's leaving runs, in
    // the order SwiftUI may take.
    rig.tracker.rowsOnScreen([rig.row("o2")], drawnBy: "second chat")
    rig.tracker.rowsOnScreen([], drawnBy: "first chat")
    await rig.waits(1)
    await rig.advance(by: 1)
    #expect(await rig.told(1) == ["o2"])
    try? await Task.sleep(for: .milliseconds(20))
    #expect(rig.told.outIds == ["o2"])
}

@MainActor @Test(.timeLimit(.minutes(1))) func aRowTwoPagesDrawStaysUntilBothLeave() async {
    let rig = SeenRig()
    rig.tracker.rowsOnScreen([rig.row("o1")], drawnBy: "chat")
    rig.tracker.rowsOnScreen([rig.row("o1")], drawnBy: "notices")
    await rig.waits(1)
    rig.tracker.rowsOnScreen([], drawnBy: "chat")
    await rig.advance(by: 1)
    #expect(await rig.told(1) == ["o1"])
    rig.tracker.rowsOnScreen([], drawnBy: "notices")
    #expect(!rig.tracker.isSeen(OutId(rawValue: "o1"), from: rig.main))
}

@MainActor @Test(.timeLimit(.minutes(1))) func theRowsOfEveryPageCountTogether() async {
    let rig = SeenRig()
    rig.tracker.rowsOnScreen([rig.row("o1")], drawnBy: "chat")
    rig.tracker.rowsOnScreen([rig.row("o2")], drawnBy: "notices")
    await rig.waits(2)
    await rig.advance(by: 1)
    #expect(await rig.told(2).sorted() == ["o1", "o2"])
}
