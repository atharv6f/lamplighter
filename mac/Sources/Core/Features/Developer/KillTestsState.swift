// The kill tests' page: what the long form showed and what is checked after
// every kill are fixed words, and a short run on the trial copy can be
// started from here. Its run is long work the service keeps, so the page
// shows the newest run the service lists, wherever it was started from, and
// it is there again after the page was left.

import LinkRecords

/// What the page draws beyond its fixed words.
public struct KillTestsState: Sendable, Equatable {
    /// The short run started from this page.
    public let run: DeveloperWork<DeveloperTestRun>
}

/// The page, from the work the press started, else the newest the store holds.
@MainActor public func killTestsState(started: LinkOperation?, store: Store) -> KillTestsState {
    let shown = started ?? newestKillTests(store.operations)
    let work: DeveloperWork<TestRun> = developerWork(started: shown, store: store)
    return KillTestsState(run: work.developerMapped(developerTestRun))
}

/// The newest run of the kill tests among the work the service lists.
private func newestKillTests(_ operations: [OperationId: LinkOperation]) -> LinkOperation? {
    operations.values
        .filter { $0.startedBy == Calls.selftestKill.row.name }
        .max { ($0.startedAt, $0.id.rawValue) < ($1.startedAt, $1.id.rawValue) }
}
