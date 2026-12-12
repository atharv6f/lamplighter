// When a row that carries an `out_id` counts as seen, so its receipt can tell
// the service the message was shown on this Mac: the row on screen in the main
// window, the window visible, the display awake and the Mac unlocked, and the
// row's source caught up, all for one second.

import LinkRecords
import Observation
import Ports

/// Where a row is drawn.
public enum RowPlace: Sendable, Equatable {
    /// In the main window.
    case mainWindow
    /// In the menu bar's panel, which never gives a receipt.
    case menuBarPanel
}

/// A row that carries an `out_id`, as a view drew it.
@MainActor public struct DrawnRow {
    /// The message's row in the service's outbox.
    public let outId: OutId
    /// The source that drew it, which the receipt goes to.
    public let source: Source
    /// Where it is drawn.
    public let place: RowPlace

    /// Makes the row a view drew.
    public init(outId: OutId, source: Source, place: RowPlace) {
        self.outId = outId
        self.source = source
        self.place = place
    }

    fileprivate var key: SeenKey {
        SeenKey(outId: outId, source: ObjectIdentifier(source))
    }
}

/// Tells when each row drawn counts as seen.
///
/// A row is told each time it starts to count as seen: once it has been, it
/// is told again only after it stopped, so a receipt the service refused can
/// go again the next time the owner sees the row. A row drawn from the reader,
/// or in the menu bar's panel, is never seen.
@MainActor public final class SeenTracker {
    private let clock: any Clock
    private let told: @MainActor (OutId, Source) -> Void
    /// Each page's rows, kept apart, so a page that leaves drops only its
    /// own: SwiftUI promises no order between the old page's leaving and
    /// the new page's first rows.
    private var drawnBy: [AnyHashable: [SeenKey: DrawnRow]] = [:]
    private var windowCanBeSeen = false
    private var displayAwake = true
    private var unlocked = true
    private var macAwake = true
    /// The rows that may be seen now, each with the wait for its second and
    /// that wait's number.
    private var waits: [SeenKey: (number: Int, task: Task<Void, Never>)] = [:]
    private var waitsStarted = 0
    /// The sources whose catching up is watched.
    private var watched: [WatchedSource] = []
    /// The rows told as seen and still seen.
    private var seen: Set<SeenKey> = []

    /// Makes a tracker that tells `seen` of each row once it counts as seen.
    /// The window counts as visible once macOS says so.
    public init(clock: any Clock, seen: @escaping @MainActor (OutId, Source) -> Void) {
        self.clock = clock
        self.told = seen
    }

    /// The rows with an `out_id` that a page has on screen now: every one of
    /// them, each time they change, and none once the page leaves. The key
    /// is the page's own, such as the identity of an object it holds; the
    /// rows of every page count together.
    public func rowsOnScreen(_ rows: [DrawnRow], drawnBy page: AnyHashable) {
        let own = Dictionary(rows.map { ($0.key, $0) }, uniquingKeysWith: { first, _ in first })
        drawnBy[page] = own.isEmpty ? nil : own
        lookAgain()
    }

    /// The rows of every page, a row two pages draw once.
    private var drawn: [SeenKey: DrawnRow] {
        drawnBy.values.reduce(into: [:]) { all, own in
            all.merge(own, uniquingKeysWith: { first, _ in first })
        }
    }

    /// Something happened to the Mac or to the window.
    public func macEvent(_ event: MacEvent) {
        switch event {
        case .windowCanBeSeen: windowCanBeSeen = true
        case .windowCannotBeSeen: windowCanBeSeen = false
        case .displaySlept: displayAwake = false
        case .displayWoke: displayAwake = true
        case .locked: unlocked = false
        case .unlocked: unlocked = true
        case .willSleep: macAwake = false
        case .woke: macAwake = true
        case .windowCameToFront, .windowLeftFront: return
        }
        lookAgain()
    }

    /// Whether the row of this `out_id`, drawn from this source, counts as
    /// seen now.
    public func isSeen(_ outId: OutId, from source: Source) -> Bool {
        seen.contains(SeenKey(outId: outId, source: ObjectIdentifier(source)))
    }

    /// Starts the second of each row that may now be seen, and forgets each
    /// row that may not.
    private func lookAgain() {
        for row in drawn.values {
            watchCatchingUp(of: row.source)
        }
        let open = Set(drawn.values.filter { canBeSeen($0) }.map(\.key))
        for key in waits.keys where !open.contains(key) {
            waits.removeValue(forKey: key)?.task.cancel()
            seen.remove(key)
        }
        for key in open where waits[key] == nil {
            waitsStarted += 1
            let number = waitsStarted
            let task = Task { [weak self, clock] in
                guard await clock.wait(seconds: Limits.seenBeforeReceiptSeconds) else { return }
                self?.secondPassed(key, wait: number)
            }
            waits[key] = (number, task)
        }
    }

    /// Looks again each time the source catches up or stops being caught up,
    /// for as long as the source lives. Each source is watched once.
    private func watchCatchingUp(of source: Source) {
        watched.removeAll { $0.source == nil }
        guard !watched.contains(where: { $0.source === source }) else { return }
        watched.append(WatchedSource(source: source))
        watchNextChange(of: source)
    }

    private func watchNextChange(of source: Source) {
        withObservationTracking {
            _ = source.store.caughtUp
        } onChange: { [weak self, weak source] in
            // The change is told before the value is written, so it is read
            // in a later turn of the main actor, once it is. Neither the
            // tracker nor the source is held by the wait.
            Task { @MainActor in
                guard let self, let source else { return }
                self.watchNextChange(of: source)
                self.lookAgain()
            }
        }
    }

    /// The row's second passed while it could be seen the whole time: any
    /// change that stopped it ended this wait, and a later wait has a new
    /// number.
    private func secondPassed(_ key: SeenKey, wait number: Int) {
        guard waits[key]?.number == number, let row = drawn[key] else { return }
        seen.insert(key)
        told(row.outId, row.source)
    }

    private func canBeSeen(_ row: DrawnRow) -> Bool {
        row.source.store.caughtUp && row.place == .mainWindow && row.source.role != .reader
            && windowCanBeSeen && displayAwake && unlocked && macAwake
    }
}

/// A source whose catching up is watched, held so that the tracker does not
/// keep it.
@MainActor private struct WatchedSource {
    weak var source: Source?
}

/// A row, by its `out_id` and the source that drew it.
private struct SeenKey: Hashable {
    let outId: OutId
    let source: ObjectIdentifier
}
