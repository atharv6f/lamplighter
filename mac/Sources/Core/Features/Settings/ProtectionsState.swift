// "What this doesn't stop", as a value: the threat model's own list of what
// the protections are known not to stop, read from the service.

import LinkRecords

/// "What this doesn't stop".
public enum LimitsState: Sendable, Equatable {
    /// The list is on its way.
    case loading
    /// It could not be read.
    case couldNotRead
    /// The threat model's own list, entry by entry, in its words.
    case listed([MarkedText])
}

/// The page from its read.
public func limitsState(_ protections: ReadState<ProtectionListReturns>) -> LimitsState {
    switch protections {
    case .notAsked, .loading: .loading
    case .failed: .couldNotRead
    case .loaded(let answer): .listed(answer.notStopped)
    }
}
