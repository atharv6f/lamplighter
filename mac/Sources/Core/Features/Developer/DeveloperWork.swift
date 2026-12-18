// Long work a developer's page started: asking the model again, a re-run in
// rehearsal, a run of the kill tests or of a connection point's tests. The
// act answers at once with the operation; from then on the store's row,
// which the stream keeps current, says how it goes, and its result is read
// once it is done.

import Foundation
import LinkRecords

/// Where a page's long work stands.
public enum DeveloperWork<Result: Sendable & Equatable>: Sendable, Equatable {
    /// Nothing was started from this page.
    case notStarted
    /// It is going, as its row says.
    case going(LinkOperation)
    /// It is done, with its result.
    case done(Result)
    /// It failed or was stopped, with the service's reason when it gave one.
    case ended(ErrorData?)
    /// It is done, and its result could not be read as the call promised.
    case resultNotReadable
    /// Its row is in a state this app does not know, shown as its own text.
    case stateNotKnown(RecordText)
}

/// The work the act started, from its operation as the act's answer gave it
/// and the store's newer row of it.
@MainActor public func developerWork<Result: Decodable & Sendable & Equatable>(
    started: LinkOperation?, store: Store
) -> DeveloperWork<Result> {
    guard let started else { return .notStarted }
    let now = store.operations[started.id] ?? started
    switch now.state {
    case .running: return .going(now)
    case .done: return decodedResult(now.result).map { .done($0) } ?? .resultNotReadable
    case .failed, .cancelled: return .ended(now.failure)
    default: return .stateNotKnown(RecordText(now.state.rawValue, look: .mono))
    }
}

/// The operation's result, read as the record its starting call names.
private func decodedResult<Result: Decodable>(_ result: Json?) -> Result? {
    guard let result, let data = try? JSONEncoder().encode(result) else { return nil }
    return try? JSONDecoder().decode(Result.self, from: data)
}

extension DeveloperWork {
    /// The same work, with a done result turned into the page's value.
    func developerMapped<Value: Sendable & Equatable>(_ build: (Result) -> Value)
        -> DeveloperWork<Value>
    {
        switch self {
        case .notStarted: .notStarted
        case .going(let operation): .going(operation)
        case .done(let result): .done(build(result))
        case .ended(let failure): .ended(failure)
        case .resultNotReadable: .resultNotReadable
        case .stateNotKnown(let state): .stateNotKnown(state)
        }
    }
}
