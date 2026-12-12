// A piece of long work a settings page started, as the page draws it: its
// progress while it runs, and once it ended, its result read as the record
// the starting call names, or why it did not finish. The store holds the
// operation; the page never polls it.

import Foundation
import LinkRecords

/// Where one piece of long work stands.
public enum SettingsWork<Result: Decodable & Sendable & Equatable>: Sendable, Equatable {
    /// It runs: the share done, when it counts parts, and what it does now.
    case running(part: Double?, line: MarkedText?)
    /// It finished, with its result.
    case done(Result)
    /// It failed, with the service's reason when there is one.
    case failed(ErrorData?)
    /// It was stopped. What it saved stays.
    case stopped
    /// It finished, and its result could not be read.
    case notReadable

    /// The work as the operation the store holds says it stands.
    init(_ operation: LinkOperation) {
        switch operation.state {
        case .running:
            self = .running(part: part(operation), line: operation.line)
        case .done:
            self = operation.result.flatMap(decoded).map(Self.done) ?? .notReadable
        case .failed:
            self = .failed(operation.failure)
        case .cancelled:
            self = .stopped
        default:
            // A state this app does not know: the work has not said it ended.
            self = .running(part: nil, line: operation.line)
        }
    }
}

/// The share of the parts done, when the work counts parts.
private func part(_ operation: LinkOperation) -> Double? {
    guard let done = operation.done, let of = operation.of, of > 0 else { return nil }
    return min(1, Double(done) / Double(of))
}

/// The result read as the record the call names, or nil when it is not one.
private func decoded<Result: Decodable>(_ result: Json) -> Result? {
    guard let data = try? JSONEncoder().encode(result) else { return nil }
    return try? JSONDecoder().decode(Result.self, from: data)
}
