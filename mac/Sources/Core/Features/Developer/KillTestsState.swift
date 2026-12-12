// The kill tests' page: what the long form showed and what is checked after
// every kill are fixed words, and a short run on the trial copy can be
// started from here. Its run is long work the service keeps.

import LinkRecords

/// What the page draws beyond its fixed words.
public struct KillTestsState: Sendable, Equatable {
    /// The short run started from this page.
    public let run: DeveloperWork<DeveloperTestRun>
}

/// The page, from the work the press started.
@MainActor public func killTestsState(started: LinkOperation?, store: Store) -> KillTestsState {
    let work: DeveloperWork<TestRun> = developerWork(started: started, store: store)
    return KillTestsState(run: work.developerMapped(developerTestRun))
}
