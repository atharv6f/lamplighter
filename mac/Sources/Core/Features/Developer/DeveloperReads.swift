// What the developer's pages share about reads: a read's state carried into
// a page's own value.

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
