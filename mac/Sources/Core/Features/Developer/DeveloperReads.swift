// A read's state carried into a page's own value: the developer's pages
// draw what they built from an answer, and the same waiting or failure as
// the read's.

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
