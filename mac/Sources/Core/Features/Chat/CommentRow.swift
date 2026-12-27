// The owner's comments on artifacts, as the chat beside them draws them: what
// they wrote in a bubble that names the part, and the answer under it.

import Foundation
import LinkRecords

/// One thing the owner wrote on an artifact, with its answer.
public struct CommentRow: Sendable, Equatable {
    /// The comment, which a press on the row goes to.
    public let comment: CommentId
    /// The number of the line, since each reply under a comment is a row.
    let line: Int
    /// The artifact it is on.
    public let artifact: ArtifactId
    /// The name of its part. Nil for all of it.
    public let label: RecordText?
    /// What the owner wrote.
    public let words: MessageText
    /// What the owner wrote first under this comment, which names all of it.
    /// Nil until it is saved.
    public let first: MarkedText?
    /// Where it is on its way to the service. Nil once it is saved.
    public let onItsWay: CommentOnItsWay?
    /// The answer. Nil while it is worked on.
    public let answer: MarkedText?
    /// Whether what it changed was taken back.
    public let undone: Bool
    /// When it was written. Nil while it is on its way.
    let at: Time?

    var id: String { "\(comment.rawValue):\(line)" }
}

/// Where a comment is before the service's record holds it.
public enum CommentOnItsWay: Sendable, Equatable {
    /// No answer yet.
    case sending
    /// No answer came, so it may be saved or not.
    case notConfirmed
    /// The service did not take it, or it never left.
    case notSaved
}

/// The rows of a comment, one for each thing the owner wrote.
func commentRows(_ comment: Comment) -> [CommentRow] {
    var rows: [CommentRow] = []
    let lines = comment.lines
    for (place, line) in lines.enumerated() where line.state == .waiting {
        let after = lines[(place + 1)...].prefix { $0.state != .waiting }
        rows.append(
            CommentRow(
                comment: comment.id, line: line.number, artifact: comment.artifact,
                label: comment.label.map { RecordText($0) }, words: .saved(asChatText(line.text)),
                first: lines.first.map(\.text), onItsWay: nil,
                answer: after.first { [.asks, .done].contains($0.state) }.map {
                    asChatText($0.text)
                },
                undone: after.contains { $0.state == .undone }, at: line.at))
    }
    return rows
}

/// A chat's rows with its comments among them, each where it was written. A
/// comment stands before the first message written after it, and never
/// between a message and its answer.
///
/// `times` holds when each message row was written. Comments older than the
/// first row are left out until the pages before it are read: `holdsStart`
/// says whether there are none. A row still on its way from this Mac has no
/// time, and comes after all that is saved.
func withComments(
    _ comments: [CommentRow], in rows: [ChatRow], times: [String: Time], holdsStart: Bool
) -> [ChatRow] {
    guard !comments.isEmpty else { return rows }
    let oldest = rows.lazy.compactMap { times[$0.id] }.first
    var left = comments.filter { comment in
        guard let at = comment.at, let oldest, !holdsStart else { return true }
        return at.date >= oldest.date
    }[...]
    var placed: [ChatRow] = []
    for row in rows {
        if case .message = row {
            let time = times[row.id]?.date ?? .distantFuture
            while let next = left.first, let at = next.at, at.date < time {
                placed.append(.comment(next))
                left.removeFirst()
            }
        }
        placed.append(row)
    }
    return placed + left.map { .comment($0) }
}
