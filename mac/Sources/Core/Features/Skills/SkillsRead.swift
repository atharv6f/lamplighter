// What a page of skills or improvement shows of the reads it is drawn from:
// nothing yet, why they could not be read, or what they gave.

/// What a page shows of its reads.
public enum SkillsRead<Shown: Sendable & Equatable>: Sendable, Equatable {
    /// A read is on its way, or not sent yet.
    case loading
    /// A read failed, and the page says why with "Try again".
    case failed(ReadFailure)
    /// What the reads gave, built into what the page draws.
    case shown(Shown)
}

/// The page's state from one read: loading until it is loaded, then built.
func skillsRead<Answer, Shown>(
    _ read: ReadState<Answer>, _ build: (Answer) -> Shown
) -> SkillsRead<Shown> {
    switch read {
    case .notAsked, .loading: .loading
    case .failed(let failure): .failed(failure)
    case .loaded(let answer): .shown(build(answer))
    }
}

/// The page's state from two reads it needs both of. A failure of either is
/// shown, the first's before the second's.
func skillsRead<First, Second, Shown>(
    _ first: ReadState<First>, _ second: ReadState<Second>, _ build: (First, Second) -> Shown
) -> SkillsRead<Shown> {
    switch (first, second) {
    case (.failed(let failure), _), (_, .failed(let failure)): .failed(failure)
    case (.loaded(let one), .loaded(let two)): .shown(build(one, two))
    default: .loading
    }
}
