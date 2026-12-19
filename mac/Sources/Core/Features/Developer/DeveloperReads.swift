// What the developer's pages share about reads: a read's state carried into
// a page's own value, and the day a day's report is asked for.

import Foundation
import LinkRecords

extension ReadState {
    /// The same state, with a loaded answer turned into the page's value.
    public func developerMapped<Value>(_ build: (Answer) -> Value) -> ReadState<Value> {
        switch self {
        case .notAsked: .notAsked
        case .loading: .loading
        case .loaded(let answer): .loaded(build(answer))
        case .failed(let failure): .failed(failure)
        }
    }
}

/// The UTC day a developer's page asks the day's report for: the contract
/// counts a report by the UTC day, whatever the owner's zone.
public func developerToday(_ now: Date) -> Day {
    ownerDay(now, in: DrawingZone(ownerZone: "UTC", orThisMacs: "UTC"))
}
