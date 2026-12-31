// The owner's comments on artifacts, as the chat beside them draws them. One
// written in the chat is a bubble that names the part, with the answer under
// it. One written at the part has its answer there, and is one line in the chat.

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
    /// Whether it was written in the chat. The row of one written at the part
    /// only says where it stands.
    public let isWrittenInChat: Bool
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
    /// The version of the artifact the answer made. Nil when it changed nothing.
    public let landedIn: Int?
    /// The comment while its newest answer waits for the owner, on the row of
    /// that answer: what Undo and Reply under it are pressed for.
    public let card: CommentCard?
    /// When it was written. Nil while it is on its way.
    let at: Time?

    var id: String { "\(comment.rawValue):\(line)" }

    /// The artifact as the card under the answer shows it, when the answer
    /// changed it and that still stands. One written at the part has none, since
    /// its line leads there already.
    public var changed: ArtifactRow? {
        guard isWrittenInChat, answer != nil, landedIn != nil, !undone else { return nil }
        return ArtifactRow(id: artifact, madeAs: nil, changedBy: .comment(comment))
    }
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

/// The rows of a comment: one for each thing the owner wrote in the chat, or one
/// for all that was said at the part.
func commentRows(_ comment: Comment) -> [CommentRow] {
    guard comment.writtenInChat else { return [rowOfOneAtItsPart(comment)].compactMap { $0 } }
    var rows: [CommentRow] = []
    let lines = comment.lines
    let card = CommentCard(comment).flatMap { $0.state == .working ? nil : $0 }
    for (place, line) in lines.enumerated() where line.state == .waiting {
        let after = lines[(place + 1)...].prefix { $0.state != .waiting }
        let isNewest = place + 1 + after.count == lines.count
        let answer = after.first { [.asks, .done].contains($0.state) }
        rows.append(
            CommentRow(
                comment: comment.id, line: line.number, artifact: comment.artifact,
                label: comment.label.map { RecordText($0) }, isWrittenInChat: true,
                words: .saved(asChatText(line.text)), first: lines.first.map(\.text),
                onItsWay: nil, answer: answer.map { asChatText($0.text) },
                undone: after.contains { $0.state == .undone }, landedIn: answer?.landedIn,
                card: isNewest ? card : nil, at: line.at))
    }
    return rows
}

private func rowOfOneAtItsPart(_ comment: Comment) -> CommentRow? {
    guard let first = comment.lines.first, let newest = comment.lines.last else { return nil }
    let answer = comment.lines.last { [.asks, .done].contains($0.state) }
    return CommentRow(
        comment: comment.id, line: first.number, artifact: comment.artifact,
        label: comment.label.map { RecordText($0) }, isWrittenInChat: false,
        words: .saved(asChatText(first.text)), first: first.text, onItsWay: nil,
        answer: newest.state == .waiting ? nil : answer.map { asChatText($0.text) },
        undone: newest.state == .undone, landedIn: answer?.landedIn, card: CommentCard(comment),
        at: first.at)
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
